"""Read battery telemetry without depending on the desktop UI."""

import sys
from dataclasses import dataclass
from pathlib import Path

import psutil

POWER_SUPPLIES = Path("/sys/class/power_supply")
BATTERY_STATES = {
    "Charging",
    "Discharging",
    "Full",
    "Not charging",
}


@dataclass(frozen=True, slots=True)
class BatteryReading:
    name: str
    percent: float | None = None
    status: str | None = None
    seconds: int | None = None
    watts: float | None = None
    volts: float | None = None
    amps: float | None = None
    design_volts: float | None = None
    energy: float | None = None
    full_energy: float | None = None
    design_energy: float | None = None
    health: float | None = None
    cycles: int | None = None
    temperature: float | None = None
    technology: str | None = None


def _read_linux_battery(path: Path) -> BatteryReading | None:
    try:
        lines = (path / "uevent").read_text(errors="replace").splitlines()
    except OSError:
        return None
    fields = dict(
        line.removeprefix("POWER_SUPPLY_").split("=", 1)
        for line in lines
        if line.startswith("POWER_SUPPLY_") and "=" in line
    )
    if (
        fields.get("TYPE") != "Battery"
        or fields.get("PRESENT") == "0"
        or fields.get("SCOPE") == "Device"
    ):
        return None

    def number(key: str) -> int | None:
        try:
            return int(fields.get(key, ""))
        except ValueError:
            return None

    def scaled(key: str, divisor: int = 1_000_000) -> float | None:
        value = number(key)
        return value / divisor if value is not None else None

    status = fields.get("STATUS")
    if status not in BATTERY_STATES:
        status = None
    voltage = scaled("VOLTAGE_NOW")
    watts = scaled("POWER_NOW")
    current = scaled("CURRENT_NOW")
    if watts is None and voltage is not None and current is not None:
        watts = voltage * current
    if watts is not None:
        watts = abs(watts)

    energy, full, design = (
        scaled(f"ENERGY_{kind}") for kind in ("NOW", "FULL", "FULL_DESIGN")
    )
    charge, full_charge, design_charge = (
        scaled(f"CHARGE_{kind}") for kind in ("NOW", "FULL", "FULL_DESIGN")
    )
    health = None
    if full is not None and design and design > 0:
        health = 100 * full / design
    elif full_charge is not None and design_charge and design_charge > 0:
        health = 100 * full_charge / design_charge

    seconds = None
    if status in ("Charging", "Discharging"):
        charging = status == "Charging"
        edge = "FULL" if charging else "EMPTY"
        seconds = number(f"TIME_TO_{edge}_AVG") or number(f"TIME_TO_{edge}_NOW")
        if seconds is None or seconds <= 0:
            seconds = None
            if energy is not None and watts and (not charging or full is not None):
                remaining = full - energy if charging else energy
                seconds = round(3600 * max(0, remaining) / watts)
            elif (
                charge is not None
                and current
                and (not charging or full_charge is not None)
            ):
                remaining = full_charge - charge if charging else charge
                seconds = round(3600 * max(0, remaining) / abs(current))

    percent = number("CAPACITY")
    if percent is None:
        if energy is not None and full and full > 0:
            percent = 100 * energy / full
        elif charge is not None and full_charge and full_charge > 0:
            percent = 100 * charge / full_charge
    if percent is not None:
        percent = min(100, max(0, percent))
    cycles = number("CYCLE_COUNT")
    model = " ".join(
        fields[key] for key in ("MANUFACTURER", "MODEL_NAME") if fields.get(key)
    )
    return BatteryReading(
        name=f"{model} ({path.name})" if model else path.name,
        percent=percent,
        status=status,
        seconds=seconds,
        watts=watts,
        volts=voltage,
        amps=abs(current) if current is not None else None,
        design_volts=scaled("VOLTAGE_MIN_DESIGN"),
        energy=energy,
        full_energy=full,
        design_energy=design,
        health=health,
        cycles=cycles if cycles is not None and cycles >= 0 else None,
        temperature=scaled("TEMP", 10),
        technology=fields.get("TECHNOLOGY"),
    )


def _windows_battery() -> BatteryReading | None:
    from ctypes import WinDLL, c_int32, c_uint32, c_void_p, create_string_buffer
    from struct import Struct

    # SYSTEM_BATTERY_STATE uses eight single-byte fields followed by six
    # 32-bit values. Rate is documented as signed even though declared ULONG.
    state = Struct("<8BIIiIII")
    buffer = create_string_buffer(state.size)
    try:
        query = WinDLL("powrprof.dll", use_last_error=True).CallNtPowerInformation
    except OSError, AttributeError:
        return None
    query.argtypes = (c_int32, c_void_p, c_uint32, c_void_p, c_uint32)
    query.restype = c_int32
    if query(5, None, 0, buffer, state.size) != 0:  # SystemBatteryState
        return None
    values = state.unpack(buffer)
    ac, present, charging, discharging = values[:4]
    maximum, remaining, rate, seconds = values[8:12]
    if not present:
        return None

    try:
        basic = psutil.sensors_battery()
    except OSError, psutil.Error:
        basic = None
    status = (
        "Charging"
        if charging
        else "Discharging"
        if discharging
        else "Plugged in"
        if ac
        else "On battery"
    )
    return BatteryReading(
        name="System battery",
        percent=basic.percent if basic is not None else None,
        status=status,
        seconds=seconds if discharging and 0 < seconds < 0xFFFFFFFF else None,
        watts=abs(rate) / 1000 if rate not in (0, -1, -0x80000000) else None,
        energy=remaining / 1000 if remaining < 0xFFFFFFFF else None,
        design_energy=maximum / 1000 if 0 < maximum < 0xFFFFFFFF else None,
    )


def read_batteries() -> tuple[BatteryReading, ...]:
    if sys.platform.startswith("linux"):
        try:
            supplies = sorted(POWER_SUPPLIES.iterdir())
        except OSError:
            supplies = ()
        readings = tuple(
            battery
            for path in supplies
            if (battery := _read_linux_battery(path)) is not None
        )
        if readings:
            return readings
    if sys.platform == "win32" and (reading := _windows_battery()) is not None:
        return (reading,)

    try:
        battery = psutil.sensors_battery()
    except AttributeError, NotImplementedError, OSError, psutil.Error:
        return ()
    if battery is None:
        return ()
    status = None
    if battery.power_plugged is True:
        status = "Plugged in"
    elif battery.power_plugged is False:
        status = "On battery"
    return (
        BatteryReading(
            name="System battery",
            percent=battery.percent,
            status=status,
            seconds=battery.secsleft if battery.secsleft >= 0 else None,
        ),
    )
