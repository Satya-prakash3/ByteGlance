"""Show hardware identity and live device readings in the Info tab."""

import sys
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import timedelta

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QHideEvent, QShowEvent
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

from .. import __CODE_NAME__, __VERSION__
from ..monitoring.battery import BatteryReading, read_batteries
from ..monitoring.device import (
    CpuDetails,
    DriveDetails,
    NetworkDetails,
    SystemDetails,
    VolumeDetails,
    read_cpu_details,
    read_drives,
    read_network_details,
    read_system_details,
    read_volumes,
)
from .charts import format_bytes

INFO_REFRESH_MS = 5000
_DRIVE_EXECUTOR = ThreadPoolExecutor(
    max_workers=1, thread_name_prefix="byte-glance-drives"
)


def _describe(reading: BatteryReading) -> str:
    lines = [reading.name]
    charge = (
        f"{reading.percent:.0f}% remaining" if reading.percent is not None else None
    )
    summary = " · ".join(value for value in (charge, reading.status) if value)
    if summary:
        lines.append(summary)
    if reading.seconds is not None:
        hours, minutes = divmod(reading.seconds // 60, 60)
        duration = f"{hours} h {minutes} min" if hours else f"{minutes} min"
        if reading.seconds < 60:
            duration = "Less than 1 min"
        suffix = "until full" if reading.status == "Charging" else "remaining"
        lines.append(f"{duration} {suffix} (estimated)")

    if reading.watts is None:
        lines.append("Battery power unavailable")
    else:
        label = {
            "Charging": "Charging power",
            "Discharging": "Discharge power",
        }.get(reading.status, "Battery power")
        lines.append(f"{label}  {reading.watts:.2f} W")

    for label, value, unit in (
        ("Voltage", reading.volts, "V"),
        ("Design voltage", reading.design_volts, "V"),
        ("Current", reading.amps, "A"),
        ("Energy remaining", reading.energy, "Wh"),
        ("Full charge capacity", reading.full_energy, "Wh"),
        ("Design capacity", reading.design_energy, "Wh"),
        ("Battery health", reading.health, "%"),
        ("Temperature", reading.temperature, "°C"),
    ):
        if value is not None:
            lines.append(f"{label}  {value:.1f}{' ' if unit != '%' else ''}{unit}")
    if reading.cycles is not None:
        lines.append(f"Charge cycles  {reading.cycles}")
    if reading.technology:
        lines.append(f"Chemistry  {reading.technology}")
    return "\n".join(lines)


def _describe_network(reading: NetworkDetails) -> str:
    state = {True: "Up", False: "Down", None: "Status unavailable"}[reading.connected]
    lines = [f"{reading.name} · {state}"]
    if reading.speed is not None:
        lines.append(f"Link speed  {reading.speed} Mbps")
    if reading.mtu is not None:
        lines.append(f"MTU  {reading.mtu} B")
    if reading.ipv4:
        lines.append(f"IPv4  {', '.join(reading.ipv4)}")
    if reading.ipv6:
        lines.append(f"IPv6  {', '.join(reading.ipv6)}")
    if reading.received is not None and reading.sent is not None:
        lines.append(
            f"Interface totals  ↓ {format_bytes(reading.received)}   ↑ {format_bytes(reading.sent)}"
        )
    return "\n".join(lines)


def _describe_system(reading: SystemDetails) -> str:
    lines = [f"{reading.os} · {reading.architecture}", f"OS release  {reading.kernel}"]
    if reading.uptime is not None:
        lines.append(f"Uptime  {timedelta(seconds=reading.uptime)}")
    if reading.memory_total is not None and reading.memory_available is not None:
        lines.append(
            f"Memory  {format_bytes(reading.memory_available)} available of "
            f"{format_bytes(reading.memory_total)}"
        )
    if reading.swap_total is not None and reading.swap_used is not None:
        lines.append(
            f"Swap  {format_bytes(reading.swap_used)} used of {format_bytes(reading.swap_total)}"
        )
    if reading.storage_total is not None and reading.storage_free is not None:
        lines.append(
            f"System drive  {format_bytes(reading.storage_free)} free of "
            f"{format_bytes(reading.storage_total)}"
        )
    return "\n".join(lines)


def _describe_cpu(reading: CpuDetails) -> str:
    lines = []
    if reading.model:
        lines.append(reading.model)
    for label, value in (
        ("Vendor", reading.vendor),
        ("Physical cores", reading.physical_cores),
        ("Logical CPUs", reading.logical_cpus),
        (
            "Minimum reported frequency",
            f"{reading.min_mhz:,.0f} MHz" if reading.min_mhz else None,
        ),
        (
            "Maximum reported frequency",
            f"{reading.max_mhz:,.0f} MHz" if reading.max_mhz else None,
        ),
    ):
        if value is not None:
            lines.append(f"{label}  {value}")
    return "\n".join(lines)


def _describe_drive(drive: DriveDetails) -> str:
    lines = [" · ".join(part for part in (drive.name, drive.model, drive.kind) if part)]
    lines.append(f"Capacity  {format_bytes(drive.capacity)}")
    if drive.firmware:
        lines.append(f"Firmware  {drive.firmware}")
    if drive.sector_size:
        lines.append(f"Logical sector size  {drive.sector_size} B")
    if drive.removable:
        lines.append("Removable media")
    return "\n".join(lines)


def _describe_volume(volume: VolumeDetails) -> str:
    lines = [" · ".join(filter(None, (volume.mount, volume.device, volume.filesystem)))]
    if volume.capacity is not None and volume.free is not None:
        lines.append(
            f"{format_bytes(volume.free)} free of {format_bytes(volume.capacity)}"
        )
    return "\n".join(lines)


class InfoView(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 0)
        heading = QLabel("Device information")
        heading.setObjectName("historyTitle")
        layout.addWidget(heading)
        release = QLabel(f"Byte Glance {__VERSION__} · {__CODE_NAME__}")
        release.setObjectName("releaseIdentity")
        layout.addWidget(release)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        layout.addWidget(scroll, 1)
        body = QWidget()
        sections = QVBoxLayout(body)
        sections.setContentsMargins(0, 0, 8, 0)
        sections.setSpacing(12)
        self._system = self._add_section(sections, "System")
        self._cpu = self._add_section(sections, "CPU")
        self._storage = self._add_section(sections, "Storage devices")
        self._volumes = self._add_section(sections, "Mounted local volumes")
        self._readings = self._add_section(sections, "Battery")
        self._network = self._add_section(sections, "Network")
        sections.addStretch()
        scroll.setWidget(body)

        self._drives_pending: Future[tuple[DriveDetails, ...]] | None = None
        self._drive_timer = QTimer(self)
        self._drive_timer.setInterval(150)
        self._drive_timer.timeout.connect(self._finish_drives)
        self._timer = QTimer(self)
        self._timer.setInterval(INFO_REFRESH_MS)
        self._timer.timeout.connect(self._refresh)

    @staticmethod
    def _add_section(layout: QVBoxLayout, title: str) -> QLabel:
        card = QFrame()
        card.setObjectName("historyCard")
        section = QVBoxLayout(card)
        heading = QLabel(title)
        heading.setObjectName("cardTitle")
        section.addWidget(heading)
        readings = QLabel()
        readings.setTextFormat(Qt.TextFormat.PlainText)
        readings.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        readings.setWordWrap(True)
        section.addWidget(readings)
        layout.addWidget(card)
        return readings

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._cpu.setText(
            _describe_cpu(read_cpu_details()) or "No CPU details available."
        )
        if sys.platform == "win32":
            if self._drives_pending is None:
                self._storage.setText("Reading physical drive details…")
                self._drives_pending = _DRIVE_EXECUTOR.submit(read_drives)
            self._drive_timer.start()
        else:
            self._set_drives(read_drives())
        volumes = "\n\n".join(map(_describe_volume, read_volumes()))
        self._volumes.setText(volumes or "No local volumes available.")
        self._refresh()
        self._timer.start()

    def hideEvent(self, event: QHideEvent) -> None:
        self._timer.stop()
        self._drive_timer.stop()
        super().hideEvent(event)

    def _set_drives(self, drives: tuple[DriveDetails, ...]) -> None:
        text = "\n\n".join(map(_describe_drive, drives))
        self._storage.setText(text or "No physical drive details available.")

    def _finish_drives(self) -> None:
        if self._drives_pending is None or not self._drives_pending.done():
            return
        self._drive_timer.stop()
        pending, self._drives_pending = self._drives_pending, None
        self._set_drives(pending.result())

    def _refresh(self) -> None:
        battery = "\n\n".join(map(_describe, read_batteries()))
        network = "\n\n".join(map(_describe_network, read_network_details()))
        system = _describe_system(read_system_details())
        for label, text in (
            (self._readings, battery or "No battery readings available."),
            (self._network, network or "No network interface readings available."),
            (self._system, system),
        ):
            if text != label.text():
                label.setText(text)
