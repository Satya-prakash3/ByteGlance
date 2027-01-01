from PySide6.QtCore import QEvent, QPoint, QRect, QSettings, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QSystemTrayIcon,
    QWidget,
)

from byte_glance.monitoring.network import Rates, Sampler, read_interfaces
from byte_glance.monitoring.system import SystemMetrics
from byte_glance.ui.charts import TrafficGraph
from byte_glance.ui.history import HISTORY_CAPACITY, TrafficWindow
from byte_glance.ui.overlay import MonitorWindow


def test_system_network_counters_are_available():
    assert read_interfaces()


def test_monitor_updates_rates_and_closes(qtbot, tmp_path):
    snapshots = iter([{"eth0": (0, 0)}, {"eth0": (2500, 1000)}])
    times = iter([0, 1])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MonitorWindow(Sampler(snapshots.__next__, times.__next__), settings)
    qtbot.addWidget(window)
    window.show()

    assert window._download.text() == "—"
    assert window._upload.text() == "—"

    qtbot.waitUntil(
        lambda: " ".join(window._download.text().split()) == "2.50 KB/s",
        timeout=5000,
    )
    assert " ".join(window._upload.text().split()) == "1.00 KB/s"
    assert window._interface_label.text() == "Ethernet"
    assert "eth0" in window._interface_label.toolTip()
    assert window.close()
    assert not window.isVisible()


def test_adapter_selection_persists_and_recovers(qtbot, tmp_path):
    path = str(tmp_path / "settings.ini")
    settings = QSettings(path, QSettings.Format.IniFormat)
    counters = {"eth0": (50, 40), "wifi": (5000, 2000)}
    times = iter(range(20))
    window = MonitorWindow(Sampler(counters.copy, times.__next__, lambda _: None), settings)
    qtbot.addWidget(window)
    window._timer.stop()

    assert window._interfaces.currentText() == "Automatic"
    counters["eth0"] = (60, 40)
    window._refresh()

    window._interfaces.setCurrentIndex(window._interfaces.findData("wifi"))
    assert window._download.text() == "—"
    counters["wifi"] = (5100, 2050)
    window._refresh()
    assert " ".join(window._download.text().split()) == "100.00 B/s"
    assert " ".join(window._upload.text().split()) == "50.00 B/s"
    window.close()
    settings.sync()

    del counters["wifi"]
    restored = MonitorWindow(
        Sampler(lambda: counters.copy(), times.__next__),
        QSettings(path, QSettings.Format.IniFormat),
    )
    qtbot.addWidget(restored)
    restored._timer.stop()
    assert restored._interfaces.currentText() == "wifi (unavailable)"
    assert restored._download.text() == "—"

    counters["wifi"] = (100, 100)
    restored._refresh()
    assert restored._interfaces.currentText() == "wifi"
    assert restored._download.text() == "—"
    counters["wifi"] = (120, 100)
    restored._refresh()
    assert " ".join(restored._download.text().split()) == "20.00 B/s"

    counters["wifi"] = None
    restored._refresh()
    assert restored._interfaces.currentText() == "wifi (unavailable)"
    assert restored._download.text() == "—"


def test_overlay_restores_appearance(qtbot, tmp_path, monkeypatch):
    path = str(tmp_path / "settings.ini")
    settings = QSettings(path, QSettings.Format.IniFormat)
    window = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(window)
    window.show()
    window._menu.actions()[0].trigger()
    assert window._settings_dialog.isVisible()

    window._opacity.setValue(55)
    settings.setValue("metrics", "upload")
    monkeypatch.setattr(
        "byte_glance.ui.overlay.QColorDialog.getColor", lambda *args: QColor("#aabbcc")
    )
    window._color_button.click()
    settings.sync()
    window.close()

    restored = MonitorWindow(
        Sampler(dict), QSettings(path, QSettings.Format.IniFormat)
    )
    qtbot.addWidget(restored)
    restored.show()
    assert restored.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert restored.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert restored.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert restored.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert restored._opacity_label.text() == "55%"
    assert restored._color_button.text() == "#AABBCC"
    assert restored._download.isVisible()
    assert restored._upload.isVisible()


def test_overlay_resizes_fonts_and_fades_only_the_background(qtbot, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(window)
    window.show()

    size = window.size()
    font_size = window._download.font().pixelSize()
    window.resize(size.width() * 2, size.height() * 2)
    assert window.width() == size.width() * 2
    assert window._download.font().pixelSize() > font_size

    def capture_at(opacity):
        window._opacity.setValue(opacity)
        return window.grab().toImage()

    full = capture_at(100)
    faded = capture_at(25)
    assert full.hasAlphaChannel() and faded.hasAlphaChannel()
    assert full.pixelColor(full.width() // 2, 5).alpha() > 200
    assert faded.pixelColor(faded.width() // 2, 5).alpha() < 70
    metric = window._download
    metric_origin = metric.mapTo(window, metric.rect().topLeft())
    assert any(
        faded.pixelColor(metric_origin.x() + x, metric_origin.y() + y).alpha() == 255
        for x in range(metric.width())
        for y in range(metric.height())
    )


def test_overlay_restores_geometry_and_recovers_offscreen_position(qtbot, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(window)
    window.show()
    window.setGeometry(QRect(75, 90, 240, 110))
    saved = window.geometry()
    window.close()

    restored = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(restored)
    restored.show()
    assert restored.geometry() == saved

    restored.move(-10000, -10000)
    restored.close()
    recovered = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(recovered)
    recovered.show()
    assert recovered.screen().availableGeometry().contains(recovered.geometry())
    assert recovered.size() == saved.size()


def test_tray_can_unlock_and_recovers_if_tray_disappears(qtbot, tmp_path, monkeypatch):
    available = True
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: available)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(window)
    window.show()
    geometry = window.geometry()

    action = window._click_through
    assert action in window._tray.contextMenu().actions()
    action.trigger()
    assert window.windowFlags() & Qt.WindowType.WindowTransparentForInput
    assert window.isVisible()
    assert window.geometry() == geometry

    action.trigger()
    assert not window.windowFlags() & Qt.WindowType.WindowTransparentForInput

    action.trigger()
    available = False
    window._refresh()
    assert not action.isEnabled()
    assert not action.isChecked()
    assert not window.windowFlags() & Qt.WindowType.WindowTransparentForInput


def test_speed_display_smooths_samples_and_labels_wifi(qtbot, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    counters = {"wlp2s0": (0, 0), "lo": (0, 0)}
    times = iter(range(10))
    window = MonitorWindow(Sampler(counters.copy, times.__next__), settings)
    qtbot.addWidget(window)
    window.show()
    window._timer.stop()

    assert window._interface_label.text() == "Wi-Fi"
    assert "wlp2s0" in window._interface_label.toolTip()
    counters["wlp2s0"] = (100, 100)
    window._refresh()
    assert window._download.text().split()[0] == "100.00"

    counters["wlp2s0"] = (400, 100)
    window._refresh()
    assert window._download.text().split()[0] == "220.00"
    assert window._upload.text().split()[0] == "40.00"
    font = window._download.fontMetrics()
    assert font.horizontalAdvance("1") == font.horizontalAdvance("8")


def test_automatic_interface_follows_route_and_manual_selection_overrides(qtbot, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    counters = {"eth0": (0, 0), "wlan0": (0, 0)}
    active = "wlan0"
    times = iter(range(10))
    sampler = Sampler(counters.copy, times.__next__, lambda candidates: active)
    window = MonitorWindow(sampler, settings)
    qtbot.addWidget(window)
    window._timer.stop()

    assert window._interface_label.text() == "Wi-Fi"
    counters.update(wlan0=(100, 50), eth0=(900, 900))
    window._refresh()
    assert window._download.text().split()[0] == "100.00"

    active = "eth0"
    window._refresh()
    assert window._interface_label.text() == "Ethernet"
    assert window._download.text() == "—"
    counters.update(wlan0=(900, 900), eth0=(1100, 950))
    window._refresh()
    assert window._download.text().split()[0] == "200.00"

    window._interfaces.setCurrentIndex(window._interfaces.findData("wlan0"))
    assert window._interface_label.text() == "Wi-Fi"
    assert not settings.value("automaticInterface", type=bool)


def test_launch_at_login_toggle_manages_desktop_entry(qtbot, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    command = tmp_path / "Byte Glance 100%" / "byte-glance"
    entry = tmp_path / "autostart" / "byte-glance.desktop"
    window = MonitorWindow(Sampler(dict), settings, login_command=command)
    qtbot.addWidget(window)
    checkbox = window._settings_dialog.findChild(QCheckBox)
    assert not checkbox.isChecked()

    checkbox.click()
    escaped_command = str(command).replace("%", "%%")
    assert f'Exec="{escaped_command}"' in entry.read_text()

    reopened = MonitorWindow(Sampler(dict), settings, login_command=command)
    qtbot.addWidget(reopened)
    checkbox = reopened._settings_dialog.findChild(QCheckBox)
    assert checkbox.isChecked()
    checkbox.click()
    assert not entry.exists()


def test_overlay_snaps_to_screen_edges_after_moving(qtbot, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(window)
    window.show()

    bounds = window.screen().availableGeometry()
    window.move(bounds.bottomRight() - QPoint(window.width() + 5, window.height() + 7))
    qtbot.waitUntil(lambda: window.frameGeometry().bottomRight() == bounds.bottomRight())


def test_traffic_history_uses_raw_rates_and_reset_rebaselines_totals(qtbot, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    counters = {"eth0": (1000, 2000)}
    times = iter(range(12))
    window = MonitorWindow(Sampler(counters.copy, times.__next__), settings)
    qtbot.addWidget(window)
    window.show()
    window._timer.stop()

    counters["eth0"] = (1500, 2500)
    window._refresh()
    counters["eth0"] = (2500, 2600)
    window._refresh()

    action = next(action for action in window._menu.actions() if action.text() == "Traffic history")
    action.trigger()
    traffic = window._traffic
    assert traffic.isVisible()
    stamp, network = traffic.graph._samples[-1]
    assert network == (1000, 100)
    assert traffic._system_graph._samples[-1][0] == stamp
    assert traffic._disk_graph._samples[-1][0] == stamp
    traffic.findChild(QComboBox).setCurrentIndex(0)
    for graph in (traffic.graph, traffic._system_graph, traffic._disk_graph):
        assert graph._range_seconds == 30
        assert not graph.grab().isNull()
    assert "1.50 KB" in traffic._totals.text()
    assert "600 B" in traffic._totals.text()

    counters["eth0"] = (2600, 2800)
    traffic.reset_button.click()
    assert traffic._totals.text().count("0 B") == 2
    assert len(traffic.graph._samples) == 3

    counters["eth0"] = (2620, 2840)
    window._refresh()
    assert "20 B" in traffic._totals.text()
    assert "40 B" in traffic._totals.text()
    window.close()
    assert not traffic.isVisible()


def test_traffic_trend_suppresses_short_bursts_and_recovers_after_gaps(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    graph = TrafficGraph(parent, "Network", ("#71ccff", "#ffc172"), capacity=HISTORY_CAPACITY)
    for stamp, value in enumerate((10, 10, 1000, 10, 100, 100), start=1):
        graph.append(stamp, (value, 0))

    assert graph._samples[2][1] == (1000, 0)
    assert graph._trend[2][1] == (10, 0)
    assert 10 < graph._trend[-1][1][0] < 100

    graph.append(20, (50, None))
    assert graph._trend[-2][1] == (None, None)
    assert graph._trend[-1][1] == (50, None)


def test_traffic_hover_links_charts_and_restores_live_values(qtbot, monkeypatch):
    monkeypatch.setattr("byte_glance.ui.charts.monotonic", lambda: 100.0)
    monkeypatch.setattr("byte_glance.ui.history.monotonic", lambda: 100.0)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = TrafficWindow(parent)
    dialog.append(85, Rates(1200, 2), SystemMetrics(25, 40, 800, 9))
    dialog.append(100, Rates(3000, 4), SystemMetrics(50, 60, 900, 12))
    dialog._set_range(30)
    dialog.show()

    qtbot.mouseMove(dialog.graph, dialog.graph._plot_rect().center().toPoint())
    qtbot.waitUntil(lambda: dialog._cursor_time == 85)
    assert all(graph._cursor_time == 85 for graph in dialog._graphs)
    assert "1.20 KB/s" in dialog._readouts[0][0].text()
    assert "25.0%" in dialog._readouts[1][0].text()
    assert "800 B/s" in dialog._readouts[2][0].text()

    QApplication.sendEvent(dialog.graph, QEvent(QEvent.Type.Leave))
    assert all(graph._cursor_time is None for graph in dialog._graphs)
    assert "3.00 KB/s" in dialog._readouts[0][0].text()


def test_traffic_individual_hover_keeps_other_charts_live(qtbot, monkeypatch):
    monkeypatch.setattr("byte_glance.ui.charts.monotonic", lambda: 100.0)
    monkeypatch.setattr("byte_glance.ui.history.monotonic", lambda: 100.0)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = TrafficWindow(parent)
    dialog.append(85, Rates(1200, 2), SystemMetrics(25, 40, 800, 9))
    dialog.append(100, Rates(3000, 4), SystemMetrics(50, 60, 900, 12))
    dialog._hover_mode.setCurrentIndex(1)
    dialog._display_mode.setCurrentIndex(1)
    assert all(graph._show_raw for graph in dialog._graphs)

    dialog._system_graph.time_hovered.emit(85.0)
    assert dialog._system_graph._cursor_time == 85
    assert dialog.graph._cursor_time is None
    assert dialog._disk_graph._cursor_time is None
    assert "25.0%" in dialog._readouts[1][0].text()
    assert "3.00 KB/s" in dialog._readouts[0][0].text()
    assert "900 B/s" in dialog._readouts[2][0].text()


def test_traffic_choices_survive_dialog_and_app_reopen(qtbot, tmp_path):
    filename = str(tmp_path / "settings.ini")
    settings = QSettings(filename, QSettings.Format.IniFormat)
    window = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(window)
    window._open_traffic()
    traffic = window._traffic
    assert window._timer.interval() == 1000
    ranges = traffic.findChild(QComboBox)
    assert ranges.currentData() == 300
    ranges.setCurrentIndex(ranges.findData(900))
    traffic._display_mode.setCurrentIndex(1)
    traffic._hover_mode.setCurrentIndex(1)
    traffic.refresh_interval.setValue(250)
    assert window._timer.interval() == 250

    traffic.close()
    window._open_traffic()
    assert ranges.currentData() == 900
    assert traffic._display_mode.currentData() is True
    assert traffic._hover_mode.currentData() is False
    window.close()
    settings.sync()

    restored_settings = QSettings(filename, QSettings.Format.IniFormat)
    restored = MonitorWindow(Sampler(dict), restored_settings)
    qtbot.addWidget(restored)
    traffic = restored._traffic
    assert restored._timer.interval() == 250
    assert traffic.refresh_interval.value() == 250
    assert traffic.findChild(QComboBox).currentData() == 900
    assert traffic._hover_mode.currentData() is False
    assert all(graph._range_seconds == 900 and graph._show_raw for graph in traffic._graphs)


def test_traffic_keeps_an_hour_and_browses_all_charts_together(qtbot, monkeypatch):
    monkeypatch.setattr("byte_glance.ui.charts.monotonic", lambda: 3601.0)
    monkeypatch.setattr("byte_glance.ui.history.monotonic", lambda: 3601.0)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = TrafficWindow(parent)
    for stamp in range(3602):
        dialog.append(stamp, Rates(stamp, 0), SystemMetrics(25, 40, 800, 9))

    assert all(graph._samples[0][0] == 1 for graph in dialog._graphs)
    ranges = dialog.findChild(QComboBox)
    assert ranges.findData(900) >= 0
    ranges.setCurrentIndex(ranges.findData(3600))
    assert not dialog._history_slider.isEnabled()

    ranges.setCurrentIndex(ranges.findData(300))
    assert dialog._history_slider.maximum() == 3300
    dialog._history_slider.setValue(3000)
    assert all(graph._history_offset == 3000 for graph in dialog._graphs)
    assert "601 B/s" in dialog._readouts[0][0].text()
    dialog._live_button.click()
    assert all(graph._history_offset == 0 for graph in dialog._graphs)
    assert "3.60 KB/s" in dialog._readouts[0][0].text()


def test_fastest_refresh_keeps_a_full_hour_of_samples(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    graph = TrafficGraph(parent, "Network", ("#71ccff", "#ffc172"), capacity=HISTORY_CAPACITY)
    for index in range(14402):
        graph.append(index / 4, (10, 1))

    assert graph._samples[0][0] == graph._trend[0][0] == 0.25
    assert graph._samples[-1][0] == 3600.25


def test_hidden_timeline_loads_latest_readings_on_show(qtbot, monkeypatch):
    monkeypatch.setattr("byte_glance.ui.history.monotonic", lambda: 100.0)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = TrafficWindow(parent)
    dialog.append(100, Rates(3000, 4), SystemMetrics(50, 60, 900, 12))

    assert "3.00 KB/s" not in dialog._readouts[0][0].text()
    dialog.show()
    assert "3.00 KB/s" in dialog._readouts[0][0].text()


def test_packed_history_search_preserves_missing_readings_and_earlier_ties(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    graph = TrafficGraph(parent, "Network", ("#71ccff", "#ffc172"), capacity=3)
    for stamp in range(1, 5):
        graph.append(stamp, (None, stamp))

    assert list(graph._samples.between(1, 3)) == [(2, (None, 2)), (3, (None, 3))]
    assert graph.nearest_sample(2.5) == (2, (None, 2))
    assert graph.nearest_sample(3.75) == (4, (None, 4))
    assert graph.nearest_sample(6) is None


def test_theme_switch_updates_charts_and_is_restored(qtbot, tmp_path):
    from byte_glance.ui.theme import GRAPHITE

    filename = str(tmp_path / "settings.ini")
    settings = QSettings(filename, QSettings.Format.IniFormat)
    window = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(window)

    choices = window._theme_choice
    choices.setCurrentIndex(choices.findData("graphite"))
    assert window._theme is GRAPHITE
    assert window._traffic.graph._colors == GRAPHITE.series[0]
    assert GRAPHITE.series[0][0] in window._traffic._readouts[0][0].text()
    assert GRAPHITE.background in window._settings_dialog.styleSheet()
    assert GRAPHITE.surface in window._menu.styleSheet()
    settings.sync()

    restored = MonitorWindow(Sampler(dict), QSettings(filename, QSettings.Format.IniFormat))
    qtbot.addWidget(restored)
    assert restored._theme_choice.currentData() == "graphite"
    assert restored._traffic._disk_graph._colors == GRAPHITE.series[2]


def test_theme_text_and_chart_colors_remain_readable_on_contrasting_desktops():
    from byte_glance.ui.theme import THEMES, blend, contrast_ratio, readable_color

    for theme in THEMES.values():
        background = QColor(theme.background)
        surface = QColor(theme.surface)
        worst_case = blend(background, QColor("white"), 0.1)
        assert contrast_ratio(QColor(theme.text), worst_case) >= 4.5
        assert contrast_ratio(QColor(theme.muted), worst_case) >= 4.5
        assert contrast_ratio(QColor(theme.metric), worst_case) >= 4.5
        assert all(
            contrast_ratio(QColor(color), surface) >= 4.5
            for pair in theme.series
            for color in pair
        )
        adjusted = readable_color(worst_case, worst_case, QColor(theme.text))
        assert contrast_ratio(QColor(adjusted), worst_case) >= 4.5


def test_overlay_and_dialogs_stay_windowed_and_bounded(qtbot, tmp_path):
    from byte_glance.ui.overlay import OVERLAY_MAXIMUM

    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(window)
    window.show()
    window.resize(4000, 4000)
    assert window.size() == OVERLAY_MAXIMUM.boundedTo(window.maximumSize())
    for widget in (window, window._traffic, window._settings_dialog):
        widget.showMaximized()
        assert not widget.isMaximized()
        widget.showFullScreen()
        assert not widget.isFullScreen()
        assert widget.width() <= widget.maximumWidth()
        assert widget.height() <= widget.maximumHeight()
    for dialog in (window._traffic, window._settings_dialog):
        assert not dialog.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint


def test_legacy_light_setting_migrates_to_graphite(qtbot, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("theme", "light")
    window = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(window)
    assert window._theme_choice.findData("light") == -1
    assert window._theme_choice.currentText() == "Graphite"
    assert settings.value("theme") == "graphite"


def test_overlay_reopens_large_saved_geometry_in_normal_state(qtbot, tmp_path):
    from byte_glance.ui.overlay import OVERLAY_MAXIMUM

    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    old_window = QWidget()
    qtbot.addWidget(old_window)
    old_window.resize(800, 600)
    old_window.showFullScreen()
    settings.setValue("overlayGeometry", old_window.saveGeometry())
    old_window.close()

    window = MonitorWindow(Sampler(dict), settings)
    qtbot.addWidget(window)
    window.show()
    assert not window.isFullScreen()
    assert not window.isMaximized()
    assert window.width() <= OVERLAY_MAXIMUM.width()
    assert window.height() <= OVERLAY_MAXIMUM.height()
    assert window.screen().availableGeometry().contains(window.geometry())
