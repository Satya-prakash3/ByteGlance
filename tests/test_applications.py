from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QMenu, QPushButton, QTableView, QTabWidget, QWidget

from byte_glance.monitoring import applications
from byte_glance.monitoring.processes import ProcessUsage
from byte_glance.ui.history import TrafficWindow


def test_desktop_aliases_respect_overrides_and_ignore_terminal_apps(
    tmp_path, monkeypatch
):
    user, system = (tmp_path / "user", tmp_path / "system")
    for root in (user, system):
        (root / "applications").mkdir(parents=True)
    monkeypatch.setenv("XDG_DATA_HOME", str(user))
    monkeypatch.setenv("XDG_DATA_DIRS", str(system))
    (system / "applications" / "org.example.Editor.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Editor\n"
        'Exec=env MODE=desktop "/usr/bin/example-editor" %F\n'
        "StartupWMClass=ExampleEditor\nIcon=example-editor\n"
    )
    (system / "applications" / "tool.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Tool\nExec=tool\nTerminal=true\n"
    )
    (system / "applications" / "old.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Old\nExec=old\n"
    )
    (user / "applications" / "old.desktop").write_text("[Desktop Entry]\nHidden=true\n")
    applications._desktop_launchers.cache_clear()
    try:
        aliases = applications._desktop_launchers(0)
        assert (
            aliases["example-editor"]
            == aliases["exampleeditor"]
            == applications.Application(
                "org.example.Editor", "Editor", "example-editor"
            )
        )
        assert "tool" not in aliases
        assert "old" not in aliases
    finally:
        applications._desktop_launchers.cache_clear()


def test_grouping_totals_follow_app_ancestry_and_handle_pid_reuse():
    rows = [
        ProcessUsage(1, "editor", 3, 1000, None, 2, started=10),
        ProcessUsage(2, "helper", 4, 2000, None, None, started=12, parent_pid=1),
        ProcessUsage(3, "worker", None, None, None, 6, started=13, parent_pid=2),
        ProcessUsage(4, "other", 99, 9000, 50, 50, started=9, parent_pid=1),
        ProcessUsage(5, "unrelated", 100, 9000, 50, 50),
    ]
    (app,) = applications._group_applications(
        rows, {1: applications.Application("editor", "Editor")}
    )
    assert (app.name, app.pid, app.process_count) == ("Editor", 1, 3)
    assert (app.cpu, app.memory, app.disk_read, app.disk_write) == (7, 3000, None, 8)


def test_running_applications_samples_only_when_visible(qtbot, monkeypatch):
    calls = []

    def sample(_previous):
        calls.append(None)
        return {}, [ProcessUsage(20, "Editor", 10, 2000, None, None, process_count=3)]

    monkeypatch.setattr("byte_glance.ui.processes.sample_applications", sample)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = TrafficWindow(parent)
    dialog.show()
    tabs = dialog.findChild(QTabWidget)
    index = next(
        i for i in range(tabs.count()) if tabs.tabText(i) == "Running Applications"
    )
    view = tabs.widget(index)
    table = view.findChild(QTableView)
    assert not view._timer.isActive()
    assert not calls
    tabs.setCurrentIndex(index)
    qtbot.waitUntil(lambda: table.model().rowCount() == 1)
    index = table.model().index(0, 0)
    assert index.data() == "Editor"
    assert not index.data(Qt.ItemDataRole.DecorationRole).isNull()
    table.setCurrentIndex(table.model().index(0, 0))
    assert "Processes  3" in view._details.text()
    tabs.setCurrentIndex(0)
    assert table.model().rowCount() == 0
    assert not view._timer.isActive()


def test_applications_table_loads_installed_icon(qtbot, tmp_path):
    from byte_glance.ui.processes import ProcessTableModel

    icon_path = tmp_path / "editor.png"
    pixmap = QPixmap(20, 20)
    pixmap.fill(QColor("red"))
    assert pixmap.save(str(icon_path))
    parent = QWidget()
    qtbot.addWidget(parent)
    model = ProcessTableModel(parent, applications=True)
    model.set_rows(
        [ProcessUsage(20, "Editor", None, None, None, None, icon=str(icon_path))]
    )
    icon = model.index(0, 0).data(Qt.ItemDataRole.DecorationRole)
    assert icon.pixmap(20, 20).toImage().pixelColor(10, 10) == QColor("red")


def test_app_context_menu_confirms_destructive_actions_and_sends_snapshot_members(
    qtbot, monkeypatch
):
    from byte_glance.monitoring.processes import ProcessAction, ProcessActionResult
    from byte_glance.ui.processes import ProcessesView

    parent = QWidget()
    qtbot.addWidget(parent)
    view = ProcessesView(parent, applications=True)
    members = ((123456, 20.0), (123457, 21.0))
    usage = ProcessUsage(
        123456, "Editor", None, None, None, None, started=20.0, members=members
    )
    view._model.set_rows([usage])
    index = view._proxy.index(0, 0)
    position = view._table.visualRect(index).center()
    assert not view.findChildren(QPushButton)
    requests = []

    def choose(index):
        view._table.customContextMenuRequested.emit(position)
        menus = [menu for menu in view.findChildren(QMenu) if menu.isVisible()]
        (menu,) = menus
        assert [item.text() for item in menu.actions()] == [
            "End App",
            "Kill App",
            "Halt App",
            "Continue App",
        ]
        menu.actions()[index].trigger()
        menu.close()

    def control(targets, action):
        requests.append((targets, action))
        return ProcessActionResult(len(targets), 0, 0)

    monkeypatch.setattr("byte_glance.ui.processes.control_processes", control)
    monkeypatch.setattr(view, "_confirm_stop", lambda *_args: False)
    choose(0)
    assert view._table.currentIndex() == index
    assert not requests

    monkeypatch.setattr(view, "_confirm_stop", lambda *_args: True)
    for selection in range(4):
        choose(selection)
        qtbot.waitUntil(lambda: view._action_pending is None)
    assert requests == [(members, action) for action in ProcessAction]
    assert "Continue requested for 2" in view._action_status.text()


def test_local_linux_icon_can_use_a_pixmap_outside_the_qt_theme(
    qtbot, tmp_path, monkeypatch
):
    from byte_glance.ui.processes import _local_linux_icon

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    directory = tmp_path / "pixmaps"
    directory.mkdir()
    icon = QPixmap(32, 32)
    icon.fill(QColor("blue"))
    assert icon.save(str(directory / "example-editor.png"))

    found = _local_linux_icon("example-editor")
    assert found.pixmap(32, 32).toImage().pixelColor(12, 12) == QColor("blue")
