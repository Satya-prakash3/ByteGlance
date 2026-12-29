from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic

import psutil


@dataclass(frozen=True)
class Rates:
    download: float
    upload: float


def read_totals() -> tuple[int, int] | None:
    counters = psutil.net_io_counters(nowrap=False)
    if counters is None:
        return None
    return counters.bytes_recv, counters.bytes_sent


class Sampler:
    def __init__(
        self,
        read: Callable[[], tuple[int, int] | None] = read_totals,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._read = read
        self._clock = clock
        self._previous: tuple[float, int, int] | None = None

    def sample(self) -> Rates | None:
        try:
            totals = self._read()
        except (OSError, psutil.Error):
            totals = None

        previous = self._previous
        if totals is None:
            self._previous = None
            return None

        now = self._clock()
        received, sent = totals
        self._previous = (now, received, sent)
        if previous is None:
            return None

        previous_time, previous_received, previous_sent = previous
        elapsed = now - previous_time
        downloaded = received - previous_received
        uploaded = sent - previous_sent
        if elapsed <= 0 or downloaded < 0 or uploaded < 0:
            return None

        return Rates(downloaded / elapsed, uploaded / elapsed)
