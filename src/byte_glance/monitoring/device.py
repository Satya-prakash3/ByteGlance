"""Read lightweight system and network details for the device overview."""

import json
import os
import platform
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from socket import AF_INET, AF_INET6
from time import time

import psutil


def _read[T](lookup: Callable[[], T]) -> T | None:
    try:
        return lookup()
    except OSError, RuntimeError, NotImplementedError, psutil.Error:
        return None


@dataclass(frozen=True, slots=True)
class SystemDetails:
    os: str
    kernel: str
    architecture: str
    uptime: int | None
    memory_total: int | None
    memory_available: int | None
    swap_total: int | None
    swap_used: int | None
    storage_total: int | None
    storage_free: int | None


@cache
def _system_identity() -> tuple[str, str, str]:
    os_name = platform.system()
    if os_name == "Linux":
        try:
            os_name = platform.freedesktop_os_release().get("PRETTY_NAME", os_name)
        except OSError:
            pass
    return os_name, platform.release(), platform.machine()


def read_system_details() -> SystemDetails:
    memory = _read(psutil.virtual_memory)
    swap = _read(psutil.swap_memory)
    storage = _read(lambda: psutil.disk_usage(Path.home().anchor))
    boot = _read(psutil.boot_time)
    return SystemDetails(
        *_system_identity(),
        max(0, int(time() - boot)) if boot is not None else None,
        memory.total if memory is not None else None,
        memory.available if memory is not None else None,
        swap.total if swap is not None else None,
        swap.used if swap is not None else None,
        storage.total if storage is not None else None,
        storage.free if storage is not None else None,
    )


@dataclass(frozen=True, slots=True)
class NetworkDetails:
    name: str
    ipv4: tuple[str, ...]
    ipv6: tuple[str, ...]
    connected: bool | None
    speed: int | None
    mtu: int | None
    received: int | None
    sent: int | None


def read_network_details() -> tuple[NetworkDetails, ...]:
    addresses = _read(psutil.net_if_addrs) or {}
    stats = _read(psutil.net_if_stats) or {}
    counters = _read(lambda: psutil.net_io_counters(pernic=True, nowrap=False)) or {}
    rows = []
    for name in sorted(
        addresses.keys() | stats.keys() | counters.keys(), key=str.casefold
    ):
        link = stats.get(name)
        io = counters.get(name)
        if name in ("lo", "lo0") or (link and "loopback" in link.flags.split(",")):
            continue
        assigned = addresses.get(name, ())
        rows.append(
            NetworkDetails(
                name,
                tuple(
                    address.address for address in assigned if address.family == AF_INET
                ),
                tuple(
                    address.address
                    for address in assigned
                    if address.family == AF_INET6
                ),
                link.isup if link else None,
                link.speed if link and link.speed > 0 else None,
                link.mtu if link and link.mtu > 0 else None,
                io.bytes_recv if io else None,
                io.bytes_sent if io else None,
            )
        )
    return tuple(sorted(rows, key=lambda row: row.connected is not True))


@dataclass(frozen=True, slots=True)
class CpuDetails:
    model: str | None
    vendor: str | None
    physical_cores: int | None
    logical_cpus: int | None
    min_mhz: float | None
    max_mhz: float | None


@cache
def read_cpu_details() -> CpuDetails:
    model = vendor = None
    if platform.system() == "Linux":
        try:
            with Path("/proc/cpuinfo").open(errors="replace") as info:
                for line in info:
                    key, _, value = line.partition(":")
                    match key.strip():
                        case "model name" | "Hardware":
                            model = model or value.strip()
                        case "vendor_id":
                            vendor = vendor or value.strip()
                    if model and vendor:
                        break
        except OSError:
            pass
    elif platform.system() == "Windows":
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                model = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
                vendor = winreg.QueryValueEx(key, "VendorIdentifier")[0].strip()
        except OSError:
            model = model or platform.processor() or None
    else:
        model = platform.processor() or None
    frequency = (
        _read(read_frequency)
        if (read_frequency := getattr(psutil, "cpu_freq", None))
        else None
    )
    return CpuDetails(
        model,
        vendor,
        _read(lambda: psutil.cpu_count(logical=False)),
        _read(psutil.cpu_count),
        frequency.min if frequency and frequency.min > 0 else None,
        frequency.max if frequency and frequency.max > 0 else None,
    )


@dataclass(frozen=True, slots=True)
class DriveDetails:
    name: str
    kind: str | None
    model: str | None
    capacity: int
    firmware: str | None
    sector_size: int | None
    removable: bool


@dataclass(frozen=True, slots=True)
class VolumeDetails:
    mount: str
    device: str
    filesystem: str
    capacity: int | None
    free: int | None


def _field(path: Path) -> str | None:
    try:
        return path.read_text(errors="replace").strip() or None
    except OSError:
        return None


def _integer_field(path: Path) -> int | None:
    value = _field(path)
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def _windows_drives() -> tuple[DriveDetails, ...]:
    powershell = (
        Path(os.environ.get("SystemRoot", r"C:\Windows"))
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    command = (
        "$ErrorActionPreference='Stop'; "
        "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
        "$disks=@(Get-PhysicalDisk | ForEach-Object { [pscustomobject]@{ "
        "Id=[string]$_.DeviceId; Model=$_.FriendlyName; Media=[string]$_.MediaType; "
        "Bus=[string]$_.BusType; Size=$_.Size; Firmware=$_.FirmwareVersion; "
        "Sector=$_.LogicalSectorSize } }); ConvertTo-Json -InputObject $disks -Compress"
    )
    try:
        result = subprocess.run(
            [
                str(powershell),
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                command,
            ],
            capture_output=True,
            check=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        rows = json.loads(result.stdout.lstrip("\ufeff"))
    except OSError, subprocess.SubprocessError, ValueError:
        return ()
    return tuple(
        DriveDetails(
            name=f"Disk {row['Id']}",
            kind="NVMe SSD"
            if row["Bus"] == "NVMe"
            else (
                row["Media"] if row["Media"] in {"SSD", "HDD", "SCM"} else row["Bus"]
            ),
            model=row["Model"],
            capacity=row["Size"],
            firmware=row["Firmware"],
            sector_size=row["Sector"],
            removable=False,
        )
        for row in rows
        if row["Size"]
    )


def read_drives(root: Path = Path("/sys/block")) -> tuple[DriveDetails, ...]:
    if platform.system() == "Windows":
        return _windows_drives()
    try:
        devices = sorted(root.iterdir())
    except OSError:
        return ()
    drives = []
    for path in devices:
        if not (path / "device").exists():
            continue
        sectors = _integer_field(path / "size")
        if sectors is None or sectors <= 0:
            continue
        rotational = _integer_field(path / "queue/rotational")
        if _field(path / "device/type") == "5":
            kind = "Optical drive"
        elif rotational == 1:
            kind = "HDD"
        elif path.name.startswith("nvme"):
            kind = "NVMe SSD"
        elif path.name.startswith("mmcblk"):
            kind = "Flash storage"
        elif rotational == 0:
            kind = "Non-rotating storage"
            if any(
                part.startswith("ata") and part[3:].isdigit()
                for part in path.resolve().parts
            ):
                kind = "ATA SSD"
        else:
            kind = None
        drives.append(
            DriveDetails(
                name=path.name,
                kind=kind,
                model=_field(path / "device/model") or _field(path / "device/name"),
                capacity=sectors * 512,
                firmware=_field(path / "device/firmware_rev")
                or _field(path / "device/rev"),
                sector_size=_integer_field(path / "queue/logical_block_size"),
                removable=_field(path / "removable") == "1",
            )
        )
    return tuple(drives)


def read_volumes() -> tuple[VolumeDetails, ...]:
    partitions = _read(psutil.disk_partitions) or ()
    volumes = []
    windows = platform.system() == "Windows"
    for entry in partitions:
        local = (
            "fixed" in entry.opts.split(",")
            if windows
            else entry.device.startswith("/dev/")
        )
        if not local:
            continue
        usage = _read(lambda mount=entry.mountpoint: psutil.disk_usage(mount))
        volumes.append(
            VolumeDetails(
                entry.mountpoint,
                entry.device,
                entry.fstype,
                usage.total if usage is not None else None,
                usage.free if usage is not None else None,
            )
        )
    return tuple(volumes)
