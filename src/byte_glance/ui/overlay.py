"""Floating monitor, tray controls, and application settings."""

from html import escape
from pathlib import Path
from time import monotonic

from PySide6.QtCore import (
    QByteArray,
    QPoint,
    QRectF,
    QSettings,
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QContextMenuEvent,
    QFontDatabase,
    QIcon,
    QMouseEvent,
    QMoveEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizeGrip,
    QSizePolicy,
    QSlider,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from ..autostart import linux_autostart_path, set_autostart
from ..monitoring.network import Rates, Sampler, interface_medium
from ..monitoring.system import SystemSampler
from .history import TrafficWindow

DEFAULT_COLOR = "#7be7d6"
OVERLAY_WIDTH = 144
OVERLAY_HEIGHT = 66
RATE_SAMPLE_WEIGHT = 0.6
AUTOMATIC_INTERFACE = 0
SNAP_DISTANCE = 14
SNAP_DELAY_MS = 250


def format_rate(bytes_per_second: float) -> str:
    for unit in ("B/s", "KB/s", "MB/s"):
        if bytes_per_second < 1000:
            return f"{bytes_per_second:6.2f} {unit:>4}"
        bytes_per_second /= 1000
    return f"{bytes_per_second:6.2f} GB/s"


class OverlayPanel(QFrame):
    _background_opacity = 1.0

    def set_background_opacity(self, opacity: int) -> None:
        self._background_opacity = opacity / 100
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(self._background_opacity)
        painter.setBrush(QColor(12, 20, 34, 215))
        painter.setPen(QColor(166, 204, 228, 115))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 9, 9
        )
        painter.end()


class MonitorWindow(QWidget):
    def __init__(
        self,
        sampler: Sampler,
        settings: QSettings,
        *,
        login_command: Path | None = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("Byte Glance")
        icon = QIcon(
            str(Path(__file__).resolve().parent.parent / "assets" / "byte-glance.png")
        )
        self.setWindowIcon(icon)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._sampler = sampler
        self._system_sampler = SystemSampler()
        self._settings = settings
        self._selected = settings.value("interface", "", type=str) or None
        self._automatic = settings.value(
            "automaticInterface", not settings.contains("interface"), type=bool
        )
        self._sampler.select_interface(self._selected, automatic=self._automatic)
        self._choices: list[tuple[str, str | int | None]] = []
        self._displayed_rates: Rates | None = None
        self._snap_timer = QTimer(self)
        self._snap_timer.setSingleShot(True)
        self._snap_timer.setInterval(SNAP_DELAY_MS)
        self._snap_timer.timeout.connect(self._snap_to_edges)

        self._panel = OverlayPanel()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._panel)
        panel = QGridLayout(self._panel)
        panel.setContentsMargins(8, 6, 4, 4)
        panel.setHorizontalSpacing(4)
        panel.setVerticalSpacing(1)
        panel.setColumnStretch(1, 1)

        self._interface_label = QLabel()
        self._interface_label.setObjectName("interface")
        self._interface_label.setTextFormat(Qt.TextFormat.PlainText)
        self._interface_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self._interface_name = ""
        self._interface_tooltip = ""
        self._caption_interface: str | None = None
        logo = QLabel()
        logo.setPixmap(icon.pixmap(QSize(16, 16), self.devicePixelRatioF()))
        logo.setToolTip("Byte Glance")
        header = QHBoxLayout()
        header.setSpacing(4)
        header.addWidget(logo)
        header.addWidget(self._interface_label, 1)
        panel.addLayout(header, 0, 0, 1, 2)

        self._download = QLabel()
        self._upload = QLabel()
        metric_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        for row, symbol, name, value in (
            (1, "↓", "Download", self._download),
            (2, "↑", "Upload", self._upload),
        ):
            direction = QLabel(symbol)
            direction.setToolTip(name)
            value.setObjectName("metricValue")
            value.setAccessibleName(name)
            value.setFont(metric_font)
            value.setTextFormat(Qt.TextFormat.PlainText)
            panel.addWidget(direction, row, 0)
            panel.addWidget(value, row, 1)

        grip = QSizeGrip(self._panel)
        grip.setFixedSize(10, 10)
        grip.setToolTip("Drag to resize Byte Glance")
        grip.setAccessibleName("Resize Byte Glance")
        panel.addWidget(grip, 2, 2, Qt.AlignmentFlag.AlignBottom)
        self.setMinimumSize(OVERLAY_WIDTH, OVERLAY_HEIGHT)

        self._menu = QMenu(self)
        self._menu.addAction("Settings", self._open_settings)
        self._traffic = TrafficWindow(self, settings=settings)
        self._traffic.reset_button.clicked.connect(self._reset_totals)
        self._menu.addAction("Traffic history", self._open_traffic)
        self._click_through = self._menu.addAction("Click-through")
        self._click_through.setCheckable(True)
        self._click_through.toggled.connect(self._set_click_through)
        self._click_through.setEnabled(QSystemTrayIcon.isSystemTrayAvailable())
        self._menu.addAction("Close", self.close)
        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip("Byte Glance")
        self._tray.setContextMenu(self._menu)
        if self._click_through.isEnabled():
            self._tray.show()

        self._settings_dialog = QDialog(self)
        self._settings_dialog.setWindowTitle("Byte Glance Settings")
        self._settings_dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        form = QFormLayout(self._settings_dialog)
        self._interfaces = QComboBox()
        self._interfaces.currentIndexChanged.connect(self._select_interface)
        form.addRow("Interface", self._interfaces)
        self._opacity = QSlider(Qt.Orientation.Horizontal)
        self._opacity.setRange(10, 100)
        self._opacity.setValue(settings.value("overlayOpacity", 48, type=int))
        self._opacity.valueChanged.connect(self._apply_appearance)
        self._opacity_label = QLabel()
        opacity_row = QHBoxLayout()
        opacity_row.addWidget(self._opacity, 1)
        opacity_row.addWidget(self._opacity_label)
        form.addRow("Background opacity", opacity_row)
        self._color = QColor(settings.value("color", DEFAULT_COLOR, type=str))
        if not self._color.isValid():
            self._color = QColor(DEFAULT_COLOR)
        self._color_button = QPushButton()
        self._color_button.clicked.connect(self._choose_color)
        form.addRow("Metric color", self._color_button)
        if login_command is not None:
            launch_at_login = QCheckBox("Launch at login")
            autostart_path = linux_autostart_path()
            launch_at_login.setChecked(autostart_path.is_file())
            launch_at_login.toggled.connect(
                lambda enabled: self._update_autostart(
                    launch_at_login, autostart_path, login_command, enabled
                )
            )
            form.addRow(launch_at_login)
        done = QPushButton("Done")
        done.clicked.connect(self._settings_dialog.accept)
        form.addRow(done)
        self.resize(OVERLAY_WIDTH, OVERLAY_HEIGHT)
        geometry = settings.value("overlayGeometry", QByteArray(), type=QByteArray)
        if not geometry.isEmpty():
            self.restoreGeometry(geometry)
        self._apply_appearance()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(self._traffic.refresh_interval.value())
        self._traffic.refresh_interval_changed.connect(self._timer.setInterval)
        self._timer.timeout.connect(self._refresh)
        self._refresh()
        self._timer.start()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self._menu.popup(event.globalPos())
        event.accept()

    def _set_click_through(self, enabled: bool) -> None:
        if enabled and not self._tray.isVisible():
            self._click_through.setChecked(False)
            return
        geometry = self.geometry()
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, enabled)
        self.setGeometry(geometry)
        if was_visible:
            self.show()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._snap_timer.stop()
        self._settings.setValue("overlayGeometry", self.saveGeometry())
        self._settings_dialog.close()
        self._traffic.close()
        self._tray.hide()
        super().closeEvent(event)

    def _open_settings(self) -> None:
        self._settings_dialog.show()
        self._settings_dialog.raise_()
        self._settings_dialog.activateWindow()

    def _open_traffic(self) -> None:
        self._traffic.update_totals(self._sampler.session_totals)
        self._traffic.show()
        self._traffic.raise_()
        self._traffic.activateWindow()

    def _reset_totals(self) -> None:
        self._sampler.reset_session_totals()
        self._traffic.update_totals(self._sampler.session_totals)

    def _update_autostart(
        self, checkbox: QCheckBox, path: Path, executable: Path, enabled: bool
    ) -> None:
        try:
            set_autostart(path, executable, enabled)
        except (OSError, ValueError) as error:
            with QSignalBlocker(checkbox):
                checkbox.setChecked(not enabled)
            QMessageBox.warning(self._settings_dialog, "Launch at login", str(error))

    def _choose_color(self) -> None:
        color = QColorDialog.getColor(
            self._color, self._settings_dialog, "Metric color"
        )
        if color.isValid():
            self._color = color
            self._apply_appearance()

    def _apply_appearance(self) -> None:
        color = self._color.name()
        opacity = self._opacity.value()
        self._opacity_label.setText(f"{opacity}%")
        self._color_button.setText(color.upper())
        self._settings.setValue("color", color)
        self._settings.setValue("overlayOpacity", opacity)
        self._panel.set_background_opacity(opacity)
        self._scale_controls()

    def _scale_controls(self) -> None:
        scale = min(self.width() / OVERLAY_WIDTH, self.height() / OVERLAY_HEIGHT)
        caption_size = round(11 * scale)
        metric_size = round(13 * scale)
        color = self._color.name()
        self._panel.setStyleSheet(f"""
            QLabel {{ color: #f1f6fb; font-size: {metric_size}px; }}
            QLabel#interface {{ color: #c4d4e6; font-size: {caption_size}px; }}
            QLabel#metricValue {{ color: {color}; font-weight: 700; }}
        """)
        self._update_interface_caption()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._scale_controls()

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        if self.isVisible():
            self._snap_timer.start()

    def _snap_to_edges(self) -> None:
        bounds = self.screen().availableGeometry()
        frame = self.frameGeometry()
        offset = QPoint()
        for distance in (bounds.left() - frame.left(), bounds.right() - frame.right()):
            if abs(distance) <= SNAP_DISTANCE:
                offset.setX(distance)
                break
        for distance in (bounds.top() - frame.top(), bounds.bottom() - frame.bottom()):
            if abs(distance) <= SNAP_DISTANCE:
                offset.setY(distance)
                break
        if not offset.isNull():
            self.move(self.pos() + offset)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
        super().mousePressEvent(event)

    def _refresh(self) -> None:
        tray_available = QSystemTrayIcon.isSystemTrayAvailable()
        if self.isVisible() and tray_available != self._tray.isVisible():
            self._tray.setVisible(tray_available)
            self._click_through.setEnabled(tray_available)
            if not tray_available:
                self._click_through.setChecked(False)

        rates = self._sampler.sample()
        now = monotonic()
        self._traffic.append(now, rates, self._system_sampler.sample(now))
        if self._traffic.isVisible():
            self._traffic.update_totals(self._sampler.session_totals)
        self._refresh_interfaces()
        previous = self._displayed_rates
        if rates is not None and previous is not None:
            rates = Rates(
                previous.download
                + RATE_SAMPLE_WEIGHT * (rates.download - previous.download),
                previous.upload + RATE_SAMPLE_WEIGHT * (rates.upload - previous.upload),
            )
        self._displayed_rates = rates
        self._download.setText("—" if rates is None else format_rate(rates.download))
        self._upload.setText("—" if rates is None else format_rate(rates.upload))

    def _refresh_interfaces(self) -> None:
        interfaces = self._sampler.interfaces
        names = set(interfaces)
        if self._selected is not None:
            names.add(self._selected)
        choices = [("Automatic", AUTOMATIC_INTERFACE), ("All interfaces", None)] + [
            (
                name if interfaces.get(name) is not None else f"{name} (unavailable)",
                name,
            )
            for name in sorted(names, key=lambda name: (name.casefold(), name))
        ]
        interface = self._sampler.active_interface
        if interface is None:
            active = [name for name, totals in interfaces.items() if totals is not None]
            external = [name for name in active if name not in ("lo", "lo0")]
            candidates = external or active
            if len(candidates) == 1:
                interface = candidates[0]
        if choices != self._choices or interface != self._caption_interface:
            self._caption_interface = interface
            self._interface_tooltip = next(
                label for label, name in choices if name == interface
            )
            if (
                self._sampler.active_interface is None
                and interface is not None
                and len(active) > 1
            ):
                self._interface_tooltip += " (All interfaces)"
            medium = interface_medium(interface) if interface is not None else None
            unavailable = interface is not None and interfaces.get(interface) is None
            self._interface_name = (
                medium + (" (unavailable)" if unavailable else "")
                if medium
                else self._interface_tooltip
            )
            self._update_interface_caption()

        if choices == self._choices:
            return
        self._choices = choices
        with QSignalBlocker(self._interfaces):
            self._interfaces.clear()
            for label, name in choices:
                self._interfaces.addItem(label, name)
            selection = AUTOMATIC_INTERFACE if self._automatic else self._selected
            self._interfaces.setCurrentIndex(self._interfaces.findData(selection))

    def _update_interface_caption(self) -> None:
        caption = self._interface_label
        caption.setText(
            caption.fontMetrics().elidedText(
                self._interface_name, Qt.TextElideMode.ElideRight, caption.width()
            )
        )
        caption.setToolTip(f"<qt>{escape(self._interface_tooltip)}</qt>")

    def _select_interface(self, index: int) -> None:
        selection = self._interfaces.itemData(index)
        self._automatic = selection == AUTOMATIC_INTERFACE
        self._selected = selection if isinstance(selection, str) else None
        self._sampler.select_interface(self._selected, automatic=self._automatic)
        self._settings.setValue("automaticInterface", self._automatic)
        self._settings.setValue("interface", self._selected or "")
        self._refresh()
