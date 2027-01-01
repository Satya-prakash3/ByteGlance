"""Read process resource usage and calculate rates from consecutive snapshots."""

import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from enum import Enum
from os import getpid
from time import monotonic

import psutil

type ProcessIdentity = tuple[int, float | None]


@dataclass(frozen=True, slots=True)
class ProcessUsage:
    pid: int
    name: str
    cpu: float | None
    memory: int | None
    disk_read: float | None
    disk_write: float | None
    started: float | None = None
    status: str | None = None
    threads: int | None = None
    parent_pid: int | None = None
    process_count: int = 1
    icon: str | None = None
    members: tuple[ProcessIdentity, ...] = ()
    window: int | None = None
    icon_image: bytes | None = None

    @property
    def identity(self) -> ProcessIdentity:
        return self.pid, self.started


@dataclass(frozen=True, slots=True)
class ProcessCounters:
    stamp: float
    cpu: float | None
    read: int | None
    written: int | None


type Snapshot = dict[tuple[int, float], ProcessCounters]


def _rate(
    current: float | None, previous: float | None, elapsed: float
) -> float | None:
    if current is None or previous is None or previous < 0 or current < previous:
        return None
    return (current - previous) / elapsed


def _read_psutil_processes() -> Iterator[tuple[ProcessUsage, ProcessCounters]]:
    for pid in psutil.pids():
        try:
            process = psutil.Process(pid)
            attributes = process.as_dict(
                (
                    "name",
                    "cpu_times",
                    "memory_info",
                    "create_time",
                    "status",
                    "num_threads",
                    "ppid",
                )
            )
            io = None
            if hasattr(process, "io_counters"):
                try:
                    io = process.io_counters()
                except (
                    psutil.AccessDenied,
                    psutil.ZombieProcess,
                    NotImplementedError,
                    OSError,
                ):
                    pass
        except psutil.Error, OSError:
            continue

        cpu = attributes["cpu_times"]
        memory = attributes["memory_info"]
        counters = ProcessCounters(
            monotonic(),
            cpu.user + cpu.system if cpu is not None else None,
            io.read_bytes if io is not None else None,
            io.write_bytes if io is not None else None,
        )
        yield (
            ProcessUsage(
                pid,
                attributes["name"] or "—",
                None,
                memory.rss if memory is not None else None,
                None,
                None,
                attributes["create_time"],
                attributes.get("status"),
                attributes.get("num_threads"),
                attributes.get("ppid"),
            ),
            counters,
        )


def _read_processes() -> Iterable[tuple[ProcessUsage, ProcessCounters]]:
    if sys.platform == "win32":
        from .windows_processes import read_windows_processes

        try:
            return read_windows_processes()
        except AttributeError, OSError:
            # Keep the supported psutil path if the native API is unavailable.
            pass
    return _read_psutil_processes()


def sample_processes(previous: Snapshot) -> tuple[Snapshot, list[ProcessUsage]]:
    current: Snapshot = {}
    rows = []
    for usage, counters in _read_processes():
        prior = None
        if usage.started is not None:
            identity = (usage.pid, usage.started)
            prior = previous.get(identity)
            current[identity] = counters

        cpu_percent = disk_read = disk_write = None
        if prior is not None and counters.stamp > prior.stamp:
            elapsed = counters.stamp - prior.stamp
            cpu_percent = _rate(counters.cpu, prior.cpu, elapsed)
            if cpu_percent is not None:
                cpu_percent *= 100
            disk_read = _rate(counters.read, prior.read, elapsed)
            disk_write = _rate(counters.written, prior.written, elapsed)

        rows.append(
            replace(usage, cpu=cpu_percent, disk_read=disk_read, disk_write=disk_write)
        )

    return current, rows


@dataclass(frozen=True, slots=True)
class ProcessActionResult:
    requested: int
    unavailable: int
    failed: int


def protected_process(pid: int) -> bool:
    return pid <= 1 or pid == getpid()


class ProcessAction(Enum):
    END = "terminate"
    KILL = "kill"
    HALT = "suspend"
    CONTINUE = "resume"


def control_processes(
    targets: Iterable[ProcessIdentity], action: ProcessAction
) -> ProcessActionResult:
    """Act only on the process identities captured by the selected row."""
    requested = unavailable = failed = 0
    for pid, started in dict.fromkeys(targets):
        if protected_process(pid) or started is None:
            unavailable += 1
            continue
        try:
            process = psutil.Process(pid)
            if process.create_time() != started:
                unavailable += 1
                continue
            getattr(process, action.value)()
            requested += 1
        except psutil.NoSuchProcess:
            unavailable += 1
        except psutil.Error, OSError:
            failed += 1
    return ProcessActionResult(requested, unavailable, failed)
