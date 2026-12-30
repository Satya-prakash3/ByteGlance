"""Sample interface counters and calculate network throughput."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from re import fullmatch
from socket import AF_INET, AF_INET6, SOCK_DGRAM, socket
from time import monotonic

import psutil

type Totals = tuple[int, int]
type Interfaces = dict[str, Totals | None]


@dataclass(frozen=True)
class Rates:
    download: float
    upload: float


def interface_medium(name: str) -> str | None:
    normalized = name.casefold()
    if fullmatch(r"(?:wi-?fi|wireless(?: network connection)?)(?: \d+)?", normalized):
        return "Wi-Fi"
    if (
        "/" not in name
        and name not in (".", "..")
        and (Path("/sys/class/net") / name / "wireless").is_dir()
    ) or fullmatch(r"(?:wlan\d+|wl[opxs][a-z0-9]+)", normalized):
        return "Wi-Fi"
    if fullmatch(r"(?:ethernet(?: \d+)?|eth\d+|en[opsx][a-z0-9]+)", normalized):
        return "Ethernet"
    return None


def read_interfaces() -> Interfaces:
    counters = psutil.net_io_counters(pernic=True, nowrap=False)
    try:
        statuses = psutil.net_if_stats()
    except OSError, psutil.Error:
        # Some environments permit byte counters but restrict link status.
        statuses = {}
    return {
        name: (counter.bytes_recv, counter.bytes_sent)
        if name not in statuses or statuses[name].isup
        else None
        for name, counter in counters.items()
    }


def default_route_interface(candidates: list[str]) -> str | None:
    try:
        addresses = psutil.net_if_addrs()
    except OSError, psutil.Error:
        return None
    # Connecting a UDP socket selects a local address without sending a datagram.
    for family, destination in (
        (AF_INET, ("1.1.1.1", 443)),
        (AF_INET6, ("2606:4700:4700::1111", 443)),
    ):
        try:
            with socket(family, SOCK_DGRAM) as route:
                route.connect(destination)
                source = route.getsockname()[0]
        except OSError:
            continue
        for name in candidates:
            if any(
                addr.family == family and addr.address.split("%", 1)[0] == source
                for addr in addresses.get(name, ())
            ):
                return name
    return None


class Sampler:
    def __init__(
        self,
        read: Callable[[], Interfaces] = read_interfaces,
        clock: Callable[[], float] = monotonic,
        route_interface: Callable[[list[str]], str | None] = default_route_interface,
    ) -> None:
        self._read = read
        self._clock = clock
        self._route_interface = route_interface
        self._interface: str | None = None
        self._automatic = False
        self.active_interface: str | None = None
        self.session_totals: Totals = (0, 0)
        self._previous: tuple[float, dict[str, Totals]] | None = None
        self.interfaces: Interfaces = {}

    def select_interface(self, name: str | None, *, automatic: bool = False) -> None:
        if (self._interface, self._automatic) != (name, automatic):
            self._interface = name
            self._automatic = automatic
            self._previous = None

    def reset_session_totals(self) -> None:
        self.sample()
        self.session_totals = (0, 0)

    def sample(self) -> Rates | None:
        try:
            self.interfaces = self._read()
        except OSError, psutil.Error:
            self.interfaces = {}

        self.active_interface = self._interface
        if self._automatic:
            candidates = [
                name
                for name, totals in self.interfaces.items()
                if totals is not None and name.casefold() not in ("lo", "lo0")
            ]
            if len(candidates) == 1:
                self.active_interface = candidates[0]
            elif candidates:
                self.active_interface = self._route_interface(candidates)

        current = {
            name: totals
            for name, totals in self.interfaces.items()
            if totals is not None
            and (self.active_interface is None or name == self.active_interface)
        }
        previous = self._previous
        if not current:
            self._previous = None
            return None

        now = self._clock()
        self._previous = (now, current)
        if previous is None:
            return None

        previous_time, previous_totals = previous
        elapsed = now - previous_time
        if elapsed <= 0 or current.keys() != previous_totals.keys():
            return None

        downloaded = uploaded = 0
        for name, (received, sent) in current.items():
            previous_received, previous_sent = previous_totals[name]
            if received < previous_received or sent < previous_sent:
                return None
            downloaded += received - previous_received
            uploaded += sent - previous_sent

        total_downloaded, total_uploaded = self.session_totals
        self.session_totals = (total_downloaded + downloaded, total_uploaded + uploaded)
        return Rates(downloaded / elapsed, uploaded / elapsed)
