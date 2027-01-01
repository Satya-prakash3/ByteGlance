"""Traffic History dialog and cross-chart controls."""

from datetime import datetime, timedelta
from time import monotonic

from PySide6.QtCore import QSettings, QSize, Qt, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..monitoring.network import Rates, Totals
from ..monitoring.system import SystemMetrics
from .charts import DEFAULT_RANGE_SECONDS, HISTORY_SECONDS, TrafficGraph, format_bytes
from .info import InfoView
from .processes import ProcessesView
from .theme import DARK, Theme, dialog_style
from .window_bounds import DIALOG_FLAGS, WindowBounds

MIN_REFRESH_MS = 100
MAX_REFRESH_MS = 2000
DEFAULT_REFRESH_MS = 1000
HISTORY_CAPACITY = HISTORY_SECONDS * 1000 // MIN_REFRESH_MS + 1


class TrafficWindow(QDialog):
    refresh_interval_changed = Signal(int)

    def __init__(
        self, parent: QWidget, *, settings: QSettings | None = None, theme: Theme = DARK
    ) -> None:
        super().__init__(parent, DIALOG_FLAGS)
        self._bounds = WindowBounds(self, maximum=QSize(1000, 780), margin=34)
        self.setWindowTitle("Byte Glance Traffic History")
        self.setObjectName("trafficHistory")
        self._theme: Theme | None = None
        self.resize(740, 700)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        tabs = QTabWidget()
        root.addWidget(tabs)
        timeline = QWidget()
        timeline.setObjectName("timelinePage")
        timeline_scroll = QScrollArea()
        timeline_scroll.setObjectName("timelineScroll")
        timeline_scroll.setFrameShape(QFrame.Shape.NoFrame)
        timeline_scroll.setWidgetResizable(True)
        timeline_scroll.setWidget(timeline)
        timeline_scroll.viewport().setObjectName("timelineViewport")
        tabs.addTab(timeline_scroll, "Timeline")
        tabs.addTab(ProcessesView(tabs), "Top Processes")
        tabs.addTab(InfoView(tabs), "Info")
        tabs.addTab(ProcessesView(tabs, applications=True), "Running Applications")
        layout = QVBoxLayout(timeline)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(12)

        ranges = QComboBox()
        ranges.setAccessibleName("Time range")
        for label, seconds in (
            ("30 seconds", 30),
            ("1 minute", 60),
            ("5 minutes", DEFAULT_RANGE_SECONDS),
            ("15 minutes", 900),
            ("1 hour", HISTORY_SECONDS),
        ):
            ranges.addItem(label, seconds)
        ranges.setCurrentIndex(ranges.findData(DEFAULT_RANGE_SECONDS))
        toolbar = QHBoxLayout()
        title = QLabel("Traffic History")
        title.setObjectName("historyTitle")
        toolbar.addWidget(title, 1)
        self._trend_label = QLabel("Live readings")
        self._trend_label.setObjectName("muted")
        self._trend_label.setToolTip("Hover over a chart to inspect recorded readings.")
        toolbar.addWidget(self._trend_label)
        toolbar.addWidget(ranges)
        layout.addLayout(toolbar)
        options = QHBoxLayout()
        options.addWidget(QLabel("Refresh"))
        self.refresh_interval = QSpinBox()
        self.refresh_interval.setAccessibleName("Refresh interval")
        self.refresh_interval.setRange(MIN_REFRESH_MS, MAX_REFRESH_MS)
        self.refresh_interval.setSingleStep(50)
        self.refresh_interval.setSuffix(" ms")
        self.refresh_interval.setKeyboardTracking(False)
        self.refresh_interval.setValue(DEFAULT_REFRESH_MS)
        self.refresh_interval.valueChanged.connect(self.refresh_interval_changed)
        options.addWidget(self.refresh_interval)
        options.addStretch()
        self._display_mode = QComboBox()
        self._display_mode.setAccessibleName("Chart display")
        self._display_mode.addItem("Smoothed trend", False)
        self._display_mode.addItem("Live samples", True)
        options.addWidget(self._display_mode)
        self._hover_mode = QComboBox()
        self._hover_mode.setAccessibleName("Hover mode")
        self._hover_mode.addItem("Shared hover", True)
        self._hover_mode.addItem("Individual hover", False)
        options.addWidget(self._hover_mode)
        layout.addLayout(options)

        self._readouts: list[tuple[QLabel, QLabel]] = []
        self.graph = self._add_chart(
            layout, "Network", ("Download", "Upload"), theme.series[0]
        )
        self._system_graph = self._add_chart(
            layout,
            "CPU & Memory",
            ("CPU", "Memory"),
            theme.series[1],
            percentage=True,
        )
        self._disk_graph = self._add_chart(
            layout, "Disk Activity", ("Read", "Write"), theme.series[2]
        )

        self._graphs = (self.graph, self._system_graph, self._disk_graph)
        self._cursor_time: float | None = None
        self._hovered_graph: TrafficGraph | None = None
        for graph in self._graphs:
            graph.time_hovered.connect(
                lambda stamp, source=graph: self._inspect_time(source, stamp)
            )

        self._range_seconds = DEFAULT_RANGE_SECONDS
        self._history_slider = QSlider(Qt.Orientation.Horizontal)
        self._history_slider.setAccessibleName("Seconds back from live")
        self._history_slider.setInvertedAppearance(True)
        self._history_slider.setInvertedControls(True)
        self._history_slider.setSingleStep(5)
        self._history_slider.setPageStep(60)
        self._history_slider.setRange(0, 0)
        self._history_slider.setEnabled(False)
        self._history_slider.valueChanged.connect(self._browse_history)
        self._live_button = QPushButton("Live")
        self._live_button.setEnabled(False)
        self._live_button.clicked.connect(lambda: self._history_slider.setValue(0))
        navigation = QHBoxLayout()
        navigation.addWidget(QLabel("Browse history"))
        navigation.addWidget(self._history_slider, 1)
        navigation.addWidget(self._live_button)
        layout.addLayout(navigation)

        footer = QFrame()
        footer.setObjectName("historyCard")
        controls = QHBoxLayout(footer)
        controls.setContentsMargins(14, 8, 10, 8)
        caption = QLabel("Session totals")
        caption.setObjectName("muted")
        controls.addWidget(caption)
        self._totals = QLabel()
        self.update_totals((0, 0))
        controls.addWidget(self._totals, 1)
        self.reset_button = QPushButton("Reset totals")
        controls.addWidget(self.reset_button)
        layout.addWidget(footer)

        if settings is not None:
            self._restore_choices(settings, ranges)
        ranges.currentIndexChanged.connect(
            lambda: self._set_range(ranges.currentData())
        )
        self._display_mode.currentIndexChanged.connect(self._set_display_mode)
        self._hover_mode.currentIndexChanged.connect(lambda: self._set_cursor(None))
        self._set_range(ranges.currentData())
        self._set_display_mode()
        tabs.currentChanged.connect(self._sync_timeline)
        self.set_theme(theme)

    def set_theme(self, theme: Theme) -> None:
        if theme is self._theme:
            return
        self._theme = theme
        self.setPalette(theme.palette())
        self.setStyleSheet(dialog_style(theme))
        for graph, readings, colors in zip(self._graphs, self._readouts, theme.series):
            graph.set_theme(theme, colors)
            for label, color in zip(readings, colors):
                label.setProperty("metricColor", color)
        self._update_readouts()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._sync_timeline()

    def _sync_timeline(self) -> None:
        if self.graph.isVisible():
            self._update_timeline(monotonic())

    def _restore_choices(self, settings: QSettings, ranges: QComboBox) -> None:
        self.refresh_interval.setValue(
            settings.value("refreshIntervalMs", DEFAULT_REFRESH_MS, type=int)
        )
        self.refresh_interval.valueChanged.connect(
            lambda milliseconds: settings.setValue("refreshIntervalMs", milliseconds)
        )
        for combo, key, default in (
            (ranges, "trafficHistory/rangeSeconds", DEFAULT_RANGE_SECONDS),
            (self._display_mode, "trafficHistory/showRaw", False),
            (self._hover_mode, "trafficHistory/sharedHover", True),
        ):
            value = settings.value(key, default, type=type(default))
            index = combo.findData(value)
            if index >= 0:
                combo.setCurrentIndex(index)
            combo.currentIndexChanged.connect(
                lambda _, control=combo, setting=key: settings.setValue(
                    setting, control.currentData()
                )
            )

    def _add_chart(
        self,
        layout: QVBoxLayout,
        title: str,
        names: tuple[str, str],
        colors: tuple[str, str],
        *,
        percentage: bool = False,
    ) -> TrafficGraph:
        card = QFrame()
        card.setObjectName("historyCard")
        content = QVBoxLayout(card)
        content.setContentsMargins(14, 10, 14, 9)
        content.setSpacing(6)
        header = QHBoxLayout()
        header.setSpacing(14)
        heading = QLabel(title)
        heading.setObjectName("cardTitle")
        header.addWidget(heading, 1)
        readings = []
        for name, color in zip(names, colors):
            reading = QLabel()
            reading.setTextFormat(Qt.TextFormat.RichText)
            reading.setProperty("metricName", name)
            reading.setProperty("metricColor", color)
            self._set_reading(reading, None, percentage)
            header.addWidget(reading)
            readings.append(reading)
        self._readouts.append((readings[0], readings[1]))
        content.addLayout(header)
        graph = TrafficGraph(
            card, title, colors, percentage=percentage, capacity=HISTORY_CAPACITY
        )
        content.addWidget(graph, 1)
        layout.addWidget(card, 1)
        return graph

    @staticmethod
    def _set_reading(label: QLabel, value: float | None, percentage: bool) -> None:
        name = label.property("metricName")
        color = label.property("metricColor")
        text = "—"
        if value is not None:
            text = f"{value:.1f}%" if percentage else f"{format_bytes(value)}/s"
        rendered = f'<span style="color:{color}">{name}</span> &nbsp;<b>{text}</b>'
        if label.text() != rendered:
            label.setText(rendered)

    def _set_range(self, seconds: int) -> None:
        self._range_seconds = seconds
        for graph in self._graphs:
            graph.set_range(seconds)
        self._update_history_limit(monotonic())
        self._set_cursor(None)

    def _update_history_limit(self, now: float) -> None:
        if not self.graph._samples:
            return
        oldest = self.graph._samples[0][0]
        limit = max(0, int(now - oldest) - self._range_seconds)
        self._history_slider.setMaximum(limit)
        self._history_slider.setEnabled(limit > 0)

    def _browse_history(self, seconds: int) -> None:
        for graph in self._graphs:
            graph.set_history_offset(seconds)
        self._live_button.setEnabled(seconds > 0)
        self._set_cursor(None)

    def _set_display_mode(self) -> None:
        for graph in self._graphs:
            graph.set_show_raw(self._display_mode.currentData())
        self._set_cursor(None)

    def _inspect_time(self, graph: TrafficGraph, stamp: float | None) -> None:
        sample = graph.nearest_sample(stamp) if stamp is not None else None
        selected = sample[0] if sample is not None else None
        source = (
            graph
            if selected is not None and not self._hover_mode.currentData()
            else None
        )
        if (selected, source) != (self._cursor_time, self._hovered_graph):
            self._set_cursor(selected, source)

    def _set_cursor(
        self, stamp: float | None, source: TrafficGraph | None = None
    ) -> None:
        self._cursor_time = stamp
        self._hovered_graph = (
            source if stamp is not None and not self._hover_mode.currentData() else None
        )
        for graph in self._graphs:
            graph.set_cursor(stamp if self._hovered_graph in (None, graph) else None)
        if stamp is None:
            if self._history_slider.value():
                status = "Browsing history"
            else:
                status = "Live readings"
            self._trend_label.setText(status)
        else:
            selected = datetime.now() - timedelta(seconds=monotonic() - stamp)
            self._trend_label.setText(f"Recorded · {selected:%H:%M:%S.%f}"[:-3])
        self._update_readouts()

    def _update_readouts(self) -> None:
        offset = self._history_slider.value()
        edge = monotonic() - offset if offset else None
        for readings, graph, percentage in zip(
            self._readouts, self._graphs, (False, True, False)
        ):
            stamp = self._cursor_time if self._hovered_graph in (None, graph) else None
            for label, value in zip(
                readings, graph.values_at(stamp if stamp is not None else edge)
            ):
                self._set_reading(label, value, percentage)

    def append(self, now: float, rates: Rates | None, metrics: SystemMetrics) -> None:
        network = (rates.download, rates.upload) if rates is not None else (None, None)
        self.graph.append(now, network)
        self._system_graph.append(now, (metrics.cpu, metrics.memory))
        self._disk_graph.append(now, (metrics.disk_read, metrics.disk_write))
        if self.graph.isVisible():
            self._update_timeline(now)

    def _update_timeline(self, now: float) -> None:
        self._update_history_limit(now)
        if (
            self._cursor_time is not None
            and now - self._history_slider.value() - self._cursor_time
            > self._range_seconds
        ):
            self._set_cursor(None)
        else:
            self._update_readouts()

    def update_totals(self, totals: Totals) -> None:
        downloaded, uploaded = totals
        text = f"↓ {format_bytes(downloaded)}   ↑ {format_bytes(uploaded)}"
        if self._totals.text() != text:
            self._totals.setText(text)
