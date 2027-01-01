"""Sample system-wide CPU, memory, and disk activity."""

from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class SystemMetrics:
    cpu: float | None
    memory: float | None
    disk_read: float | None
    disk_write: float | None


class SystemSampler:
    def __init__(self) -> None:
        self._cpu_started = False
        self._previous_disk: tuple[float, int, int] | None = None

    def sample(self, now: float) -> SystemMetrics:
        cpu = memory = disk_read = disk_write = None
        try:
            percent = psutil.cpu_percent()
            if self._cpu_started:
                cpu = percent
            self._cpu_started = True
        except OSError, psutil.Error:
            self._cpu_started = False

        try:
            memory = psutil.virtual_memory().percent
        except OSError, psutil.Error:
            pass

        previous = self._previous_disk
        self._previous_disk = None
        try:
            disk = psutil.disk_io_counters(nowrap=False)
        except OSError, RuntimeError, psutil.Error:
            disk = None
        if disk is not None:
            self._previous_disk = (now, disk.read_bytes, disk.write_bytes)
            if previous is not None:
                stamp, read, written = previous
                elapsed = now - stamp
                if (
                    elapsed > 0
                    and disk.read_bytes >= read
                    and disk.write_bytes >= written
                ):
                    disk_read = (disk.read_bytes - read) / elapsed
                    disk_write = (disk.write_bytes - written) / elapsed

        return SystemMetrics(cpu, memory, disk_read, disk_write)
