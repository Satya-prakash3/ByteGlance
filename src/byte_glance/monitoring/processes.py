"""Read process resource usage and calculate rates from consecutive snapshots."""

from dataclasses import dataclass
from time import monotonic

import psutil


@dataclass(frozen=True)
class ProcessUsage:
    pid: int
    name: str
    cpu: float | None
    memory: int | None
    disk_read: float | None
    disk_write: float | None
    started: float | None = None
    status: str | None = None
    threads: int | None = None
    parent_pid: int | None = None

    @property
    def identity(self) -> tuple[int, float | None]:
        return self.pid, self.started


@dataclass(frozen=True)
class ProcessCounters:
    stamp: float
    cpu: float | None
    read: int | None
    written: int | None


type Snapshot = dict[tuple[int, float], ProcessCounters]


def _rate(
    current: float | None, previous: float | None, elapsed: float
) -> float | None:
    if current is None or previous is None or previous < 0 or current < previous:
        return None
    return (current - previous) / elapsed


def sample_processes(previous: Snapshot) -> tuple[Snapshot, list[ProcessUsage]]:
    current: Snapshot = {}
    rows = []
    for pid in psutil.pids():
        try:
            process = psutil.Process(pid)
            attributes = process.as_dict(
                (
                    "name",
                    "cpu_times",
                    "memory_info",
                    "create_time",
                    "status",
                    "num_threads",
                    "ppid",
                )
            )
            io = None
            if hasattr(process, "io_counters"):
                try:
                    io = process.io_counters()
                except (
                    psutil.AccessDenied,
                    psutil.ZombieProcess,
                    NotImplementedError,
                    OSError,
                ):
                    pass
        except psutil.Error, OSError:
            continue

        cpu = attributes["cpu_times"]
        memory = attributes["memory_info"]
        counters = ProcessCounters(
            monotonic(),
            cpu.user + cpu.system if cpu is not None else None,
            io.read_bytes if io is not None else None,
            io.write_bytes if io is not None else None,
        )
        started = attributes["create_time"]
        prior = None
        if started is not None:
            identity = (pid, started)
            prior = previous.get(identity)
            current[identity] = counters

        cpu_percent = disk_read = disk_write = None
        if prior is not None and counters.stamp > prior.stamp:
            elapsed = counters.stamp - prior.stamp
            cpu_percent = _rate(counters.cpu, prior.cpu, elapsed)
            if cpu_percent is not None:
                cpu_percent *= 100
            disk_read = _rate(counters.read, prior.read, elapsed)
            disk_write = _rate(counters.written, prior.written, elapsed)

        rows.append(
            ProcessUsage(
                pid,
                attributes["name"] or "—",
                cpu_percent,
                memory.rss if memory is not None else None,
                disk_read,
                disk_write,
                started,
                attributes.get("status"),
                attributes.get("num_threads"),
                attributes.get("ppid"),
            )
        )

    return current, rows
