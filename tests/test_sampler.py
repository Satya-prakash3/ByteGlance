from types import SimpleNamespace

import psutil
import pytest

from byte_glance.monitoring.network import Rates, Sampler
from byte_glance.monitoring.system import SystemMetrics, SystemSampler


@pytest.mark.parametrize(
    ("totals", "times", "expected"),
    [
        ([(100, 20), (850, 170)], [10, 11.5], [None, Rates(500, 100)]),
        ([(100, 20), (100, 20)], [1, 2], [None, Rates(0, 0)]),
        (
            [(100, 20), (5, 30), (25, 35)],
            [1, 2, 3],
            [None, None, Rates(20, 5)],
        ),
        (
            [(100, 20), None, (500, 60), (600, 80)],
            [1, 3, 4],
            [None, None, None, Rates(100, 20)],
        ),
        ([(10, 20), (20, 25)], [1, 1], [None, None]),
    ],
)
def test_sampler(totals, times, expected):
    snapshots = ({"eth0": total} if total is not None else {} for total in totals)
    sampler = Sampler(snapshots.__next__, iter(times).__next__)
    assert [sampler.sample() for _ in expected] == expected


def test_read_error_clears_baseline():
    def read():
        snapshot = next(snapshots)
        if isinstance(snapshot, OSError):
            raise snapshot
        return {"eth0": snapshot}

    snapshots = iter([(10, 20), OSError(), (30, 40), (40, 55)])
    sampler = Sampler(read, iter([1, 3, 4]).__next__)
    assert [sampler.sample() for _ in range(4)] == [None, None, None, Rates(10, 15)]


def test_aggregate_rebaselines_when_membership_changes():
    snapshots = iter([
        {"eth0": (10, 20)},
        {"eth0": (30, 40), "vpn": (1000, 2000)},
        {"eth0": (45, 60), "vpn": (1010, 2030)},
    ])
    sampler = Sampler(snapshots.__next__, iter([1, 2, 3]).__next__)
    assert [sampler.sample() for _ in range(3)] == [None, None, Rates(25, 50)]


def test_system_sampler_rebaselines_disk_after_reset_or_unavailable_counters(monkeypatch):
    snapshots = iter([
        SimpleNamespace(read_bytes=100, write_bytes=200),
        SimpleNamespace(read_bytes=120, write_bytes=260),
        SimpleNamespace(read_bytes=5, write_bytes=10),
        None,
        SimpleNamespace(read_bytes=25, write_bytes=50),
        SimpleNamespace(read_bytes=65, write_bytes=70),
    ])
    monkeypatch.setattr(psutil, "cpu_percent", lambda: 25.0)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(percent=50.0))
    monkeypatch.setattr(psutil, "disk_io_counters", lambda *, nowrap: next(snapshots))

    sampler = SystemSampler()
    assert sampler.sample(10) == SystemMetrics(None, 50, None, None)
    assert sampler.sample(12) == SystemMetrics(25, 50, 10, 30)
    for stamp in (13, 14, 15):
        assert sampler.sample(stamp) == SystemMetrics(25, 50, None, None)
    assert sampler.sample(17) == SystemMetrics(25, 50, 20, 10)
