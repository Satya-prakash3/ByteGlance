import pytest

from byte_glance.sampler import Rates, Sampler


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
