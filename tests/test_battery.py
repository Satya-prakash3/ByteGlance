from types import SimpleNamespace

from PySide6.QtWidgets import QTabWidget, QWidget

from byte_glance.monitoring import battery
from byte_glance.ui.history import TrafficWindow
from byte_glance.ui.info import InfoView


def test_linux_battery_power_health_and_time(tmp_path, monkeypatch):
    monkeypatch.setattr(battery.sys, "platform", "linux")
    monkeypatch.setattr(battery, "POWER_SUPPLIES", tmp_path)
    for name, scope in (("BAT0", "System"), ("mouse", "Device")):
        path = tmp_path / name
        path.mkdir()
        (path / "uevent").write_text(
            f"POWER_SUPPLY_TYPE=Battery\nPOWER_SUPPLY_SCOPE={scope}\n"
            "POWER_SUPPLY_STATUS=Discharging\nPOWER_SUPPLY_CAPACITY=50\n"
            "POWER_SUPPLY_VOLTAGE_NOW=12000000\nPOWER_SUPPLY_CURRENT_NOW=-1000000\n"
            "POWER_SUPPLY_ENERGY_NOW=24000000\nPOWER_SUPPLY_ENERGY_FULL=48000000\n"
            "POWER_SUPPLY_ENERGY_FULL_DESIGN=60000000\nPOWER_SUPPLY_CYCLE_COUNT=0\n"
        )
    (reading,) = battery.read_batteries()
    assert reading.name == "BAT0"
    assert reading.percent == 50
    assert reading.watts == 12
    assert reading.amps == 1
    assert reading.seconds == 7200
    assert reading.health == 80
    assert reading.cycles == 0


def test_psutil_fallback_keeps_unknown_watts_and_time_unavailable(monkeypatch):
    monkeypatch.setattr(battery.sys, "platform", "win32")
    monkeypatch.setattr(battery, "_windows_battery", lambda: None)
    monkeypatch.setattr(
        battery.psutil,
        "sensors_battery",
        lambda: SimpleNamespace(percent=99, power_plugged=True, secsleft=-2),
    )
    (reading,) = battery.read_batteries()
    assert reading.percent == 99
    assert reading.status == "Plugged in"
    assert reading.watts is reading.seconds is None


def test_info_tab_only_polls_while_visible(qtbot, monkeypatch):
    calls = []

    def read():
        calls.append(None)
        return (
            battery.BatteryReading("BAT0", percent=50, watts=3.25, status="Charging"),
        )

    monkeypatch.setattr("byte_glance.ui.info.read_batteries", read)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = TrafficWindow(parent)
    dialog.show()
    tabs = dialog.findChild(QTabWidget)
    view = dialog.findChild(InfoView)
    assert not calls
    tabs.setCurrentWidget(view)
    assert len(calls) == 1
    assert view._timer.isActive()
    assert "50% remaining" in view._readings.text()
    assert "Charging power  3.25 W" in view._readings.text()
    assert tabs.tabText(tabs.indexOf(view)) == "Info"
    assert "Logical CPUs" in view._cpu.text()
    assert view._storage.text()
    assert view._network.text()
    tabs.setCurrentIndex(0)
    assert not view._timer.isActive()
    tabs.setCurrentWidget(view)
    dialog.close()
    assert not view._timer.isActive()


def test_info_drive_details_distinguish_nvme_and_hdd(tmp_path, monkeypatch):
    from byte_glance.monitoring import device

    monkeypatch.setattr(device.platform, "system", lambda: "Linux")

    for name, rotational in (("nvme0n1", "0"), ("sda", "1")):
        drive = tmp_path / name
        (drive / "device").mkdir(parents=True)
        (drive / "queue").mkdir()
        (drive / "device/model").write_text(f"{name} model\n")
        (drive / "queue/rotational").write_text(rotational)
        (drive / "queue/logical_block_size").write_text("4096")
        (drive / "size").write_text("8192")
    (tmp_path / "loop0").mkdir()

    nvme, hdd = device.read_drives(tmp_path)
    assert (nvme.kind, hdd.kind) == ("NVMe SSD", "HDD")
    assert nvme.model == "nvme0n1 model"
    assert nvme.sector_size == 4096
    assert nvme.capacity == 8192 * 512


def test_windows_native_battery_reports_signed_power(monkeypatch):
    import ctypes
    import struct

    state = struct.pack(
        "<8BIIiIII", 0, 1, 0, 1, 0, 0, 0, 0, 50000, 20000, -6250, 7200, 0, 0
    )

    def query(level, _input, _input_size, buffer, output_size):
        assert level == 5 and output_size == len(state)
        ctypes.memmove(buffer, state, output_size)
        return 0

    monkeypatch.setattr(
        ctypes,
        "WinDLL",
        lambda *_args, **_kwargs: SimpleNamespace(CallNtPowerInformation=query),
        raising=False,
    )
    monkeypatch.setattr(
        battery.psutil,
        "sensors_battery",
        lambda: SimpleNamespace(percent=40),
    )
    reading = battery._windows_battery()
    assert (reading.percent, reading.status, reading.watts, reading.seconds) == (
        40,
        "Discharging",
        6.25,
        7200,
    )
    assert (reading.energy, reading.design_energy) == (20, 50)


def test_windows_storage_provider_reports_nvme_and_rotating_drives(monkeypatch):
    from byte_glance.monitoring import device

    output = (
        '[{"Id":"0","Model":"Example NVMe","Media":"SSD","Bus":"NVMe",'
        '"Size":1024000000000,"Firmware":"1.2","Sector":4096},'
        '{"Id":"1","Model":"Example HDD","Media":"HDD","Bus":"SATA",'
        '"Size":2000000000000,"Firmware":"3.4","Sector":512}]'
    )
    monkeypatch.setattr(
        device.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(stdout=output),
    )
    nvme, hdd = device._windows_drives()
    assert (nvme.kind, nvme.capacity, nvme.sector_size) == (
        "NVMe SSD",
        1024000000000,
        4096,
    )
    assert (hdd.kind, hdd.model) == ("HDD", "Example HDD")


def test_info_still_reports_system_when_performance_counters_are_disabled(monkeypatch):
    from byte_glance.monitoring import device

    def disabled():
        raise RuntimeError("Performance counters may be disabled")

    monkeypatch.setattr(device.psutil, "swap_memory", disabled)
    details = device.read_system_details()
    assert details.os
    assert details.swap_total is details.swap_used is None
