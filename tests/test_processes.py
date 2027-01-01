from types import SimpleNamespace

import psutil
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableView, QTabWidget, QWidget

from byte_glance.monitoring import processes
from byte_glance.monitoring.processes import ProcessUsage
from byte_glance.ui.history import TrafficWindow


def test_process_rates_handle_pid_reuse_and_unavailable_disk(monkeypatch):
    class Process:
        started = 10.0
        cpu = 1.0
        written = 100
        disk_available = True

        def as_dict(self, _attributes):
            return {
                "create_time": self.started,
                "name": "worker",
                "cpu_times": SimpleNamespace(user=self.cpu, system=0),
                "memory_info": SimpleNamespace(rss=4096),
            }

        def io_counters(self):
            if not self.disk_available:
                raise psutil.AccessDenied
            return SimpleNamespace(read_bytes=0, write_bytes=self.written)

    process = Process()
    times = iter((100, 102, 104, 106))
    monkeypatch.setattr(processes, "monotonic", times.__next__)
    monkeypatch.setattr(psutil, "pids", lambda: [42])
    monkeypatch.setattr(psutil, "Process", lambda _pid: process)

    snapshot, rows = processes.sample_processes({})
    assert rows == [
        ProcessUsage(42, "worker", None, 4096, None, None, started=process.started)
    ]
    process.cpu = 2.0
    process.written = 900
    snapshot, rows = processes.sample_processes(snapshot)
    assert rows == [
        ProcessUsage(42, "worker", 50, 4096, 0, 400, started=process.started)
    ]

    process.started = 20.0
    snapshot, rows = processes.sample_processes(snapshot)
    assert rows == [
        ProcessUsage(42, "worker", None, 4096, None, None, started=process.started)
    ]
    process.cpu = 3.0
    process.disk_available = False
    _snapshot, rows = processes.sample_processes(snapshot)
    assert rows == [
        ProcessUsage(42, "worker", 50, 4096, None, None, started=process.started)
    ]


def test_top_processes_tab_refreshes_and_sorts_numerically(qtbot, monkeypatch):
    def sample(_previous):
        return {}, [
            ProcessUsage(1, "small", 8, 4200, None, None),
            ProcessUsage(
                2, "busy", 72, 1000, 100, 200, status="running", threads=9, parent_pid=1
            ),
        ]

    monkeypatch.setattr("byte_glance.ui.processes.sample_processes", sample)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = TrafficWindow(parent)
    dialog.show()
    tabs = dialog.findChild(QTabWidget)
    tabs.setCurrentIndex(1)
    table = tabs.currentWidget().findChild(QTableView)
    model = table.model()
    qtbot.waitUntil(lambda: model.rowCount() == 2, timeout=750)
    assert model.index(0, 0).data() == "busy"
    qtbot.mouseClick(
        table.viewport(),
        Qt.MouseButton.LeftButton,
        pos=table.visualRect(model.index(0, 0)).center(),
    )
    view = tabs.currentWidget()
    assert view._details_title.text() == "busy · PID 2"
    assert "running" in view._details.text()
    assert "Threads  9" in view._details.text()
    assert "72.0%" in view._details.text()
    view._request_sample()
    qtbot.waitUntil(lambda: view._pending is None)
    assert view._details_title.text() == "busy · PID 2"

    table.horizontalHeader().setSortIndicator(
        3, table.horizontalHeader().sortIndicatorOrder()
    )
    assert model.index(0, 0).data() == "small"

    tabs.setCurrentIndex(0)
    assert model.rowCount() == 0


def test_stop_processes_skips_reused_and_unverified_pids(monkeypatch):
    signalled = []
    inspected = []

    class Process:
        def __init__(self, pid):
            self.pid = pid
            inspected.append(pid)

        def create_time(self):
            return 20.0

        def kill(self):
            if self.pid == 44:
                raise psutil.AccessDenied(self.pid)
            signalled.append(self.pid)

    monkeypatch.setattr(psutil, "Process", Process)
    monkeypatch.setattr(processes, "getpid", lambda: 45)
    result = processes.control_processes(
        [(42, 20.0), (43, 10.0), (44, 20.0), (45, 20.0), (46, None)],
        action=processes.ProcessAction.KILL,
    )
    assert inspected == [42, 43, 44]
    assert signalled == [42]
    assert result == processes.ProcessActionResult(requested=1, unavailable=3, failed=1)
