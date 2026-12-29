from byte_glance.sampler import Sampler, read_totals
from byte_glance.window import MonitorWindow


def test_system_network_counters_are_available():
    assert read_totals() is not None


def test_monitor_updates_rates_and_closes(qtbot):
    snapshots = iter([(0, 0), (2500, 1000)])
    times = iter([0, 1])
    window = MonitorWindow(Sampler(snapshots.__next__, times.__next__))
    qtbot.addWidget(window)
    window.show()

    assert window._download.text() == "—"
    assert window._upload.text() == "—"

    qtbot.waitUntil(
        lambda: window._download.text() == "2.50 KB/s",
        timeout=5000,
    )
    assert window._upload.text() == "1.00 KB/s"
    assert window.close()
    assert not window.isVisible()
