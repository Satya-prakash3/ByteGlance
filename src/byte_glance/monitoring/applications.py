"""Identify desktop applications and aggregate their process readings."""

import os
import shlex
import sys
from collections import defaultdict
from collections.abc import Iterable
from configparser import ConfigParser, Error
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from time import monotonic

import psutil

from .processes import ProcessUsage, Snapshot, sample_processes


@dataclass(frozen=True, slots=True)
class Application:
    identifier: str
    name: str
    icon: str | None = None
    window: int | None = field(default=None, compare=False)


@lru_cache(maxsize=1)
def _desktop_launchers(_minute: int) -> dict[str, Application]:
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    roots = dict.fromkeys(
        (
            data_home,
            *data_dirs.split(os.pathsep),
            Path(data_home) / "flatpak/exports/share",
            "/var/lib/flatpak/exports/share",
            "/var/lib/snapd/desktop",
        )
    )
    seen = set()
    aliases = {}
    for root in roots:
        directory = Path(root) / "applications"
        if not directory.is_absolute():
            continue
        for path in sorted(directory.rglob("*.desktop")):
            desktop_id = "-".join(path.relative_to(directory).parts)
            if desktop_id in seen:
                continue
            seen.add(desktop_id)
            parser = ConfigParser(interpolation=None, strict=False)
            try:
                parser.read(path, encoding="utf-8")
                entry = parser["Desktop Entry"]
                if entry.get("Type") != "Application" or any(
                    entry.get(key, "").casefold() == "true"
                    for key in ("Hidden", "NoDisplay", "Terminal")
                ):
                    continue
                command = shlex.split(entry.get("Exec", ""))
            except Error, KeyError, OSError, ValueError:
                continue
            name = entry.get("Name")
            if not name:
                continue
            app_id = desktop_id.removesuffix(".desktop")
            keys = [app_id, entry.get("StartupWMClass", "")]
            if command and Path(command[0]).name == "env":
                command = command[1:]
                while command and "=" in command[0] and not command[0].startswith("-"):
                    command = command[1:]
            if command and Path(command[0]).name not in {
                "bash",
                "sh",
                "env",
                "flatpak",
                "snap",
                "python",
                "python3",
                "java",
            }:
                keys.append(Path(command[0]).name)
            for key in filter(None, keys):
                aliases.setdefault(
                    key.casefold(),
                    Application(app_id, name, entry.get("Icon") or app_id),
                )
    return aliases


def _linux_roots(rows: list[ProcessUsage]) -> dict[int, Application]:
    aliases = _desktop_launchers(int(monotonic() // 60))
    # Linux can truncate the process name to 15 bytes. Resolve ambiguous
    # prefixes through the executable rather than guessing from the prefix.
    prefixes = {key[:15] for key in aliases if len(key) > 15}
    roots = {}
    for row in rows:
        key = row.name.casefold()
        if key not in aliases and key not in prefixes:
            continue
        try:
            process_dir = Path("/proc") / str(row.pid)
            if process_dir.stat().st_uid != os.getuid():
                continue
            if key not in aliases:
                key = Path(os.readlink(process_dir / "exe")).name.casefold()
        except OSError:
            continue
        if app := aliases.get(key):
            roots[row.pid] = app
    return roots


@lru_cache(maxsize=128)
def _windows_executable(pid: int, _started: float | None, _minute: int) -> str | None:
    try:
        return psutil.Process(pid).exe() or None
    except psutil.Error, OSError:
        return None


def _windows_roots(rows: list[ProcessUsage]) -> dict[int, Application]:
    from ctypes import POINTER, WINFUNCTYPE, byref, create_unicode_buffer, windll
    from ctypes.wintypes import BOOL, DWORD, HWND, LPARAM, LPWSTR

    user32 = windll.user32
    callback_type = WINFUNCTYPE(BOOL, HWND, LPARAM)
    user32.EnumWindows.argtypes = (callback_type, LPARAM)
    user32.EnumChildWindows.argtypes = (HWND, callback_type, LPARAM)
    user32.IsWindowVisible.argtypes = (HWND,)
    user32.GetWindowTextLengthW.argtypes = (HWND,)
    user32.GetWindowThreadProcessId.argtypes = (HWND, POINTER(DWORD))
    user32.GetClassNameW.argtypes = (HWND, LPWSTR, DWORD)
    windows: dict[int, int] = {}

    def process_id(window: int) -> int:
        pid = DWORD()
        user32.GetWindowThreadProcessId(window, byref(pid))
        return pid.value

    def window_class(window: int) -> str:
        name = create_unicode_buffer(64)
        user32.GetClassNameW(window, name, len(name))
        return name.value

    @callback_type
    def collect(window, _context):
        if not user32.IsWindowVisible(window) or not user32.GetWindowTextLengthW(
            window
        ):
            return True
        pid = process_id(window)
        if window_class(window) == "ApplicationFrameWindow":
            # Packaged apps can have their visible frame owned by a shared
            # Windows host. Attribute the frame to its actual content process.
            @callback_type
            def find_content(child, _unused):
                nonlocal pid
                if window_class(child) == "Windows.UI.Core.CoreWindow":
                    pid = process_id(child) or pid
                    return False
                return True

            user32.EnumChildWindows(window, find_content, 0)
        if pid:
            windows.setdefault(pid, window)
        return True

    user32.EnumWindows(collect, 0)
    roots = {}
    minute = int(monotonic() // 60)
    for row in rows:
        if row.pid not in windows:
            continue
        executable = _windows_executable(row.pid, row.started, minute) or row.name
        roots[row.pid] = Application(
            executable.casefold(), Path(row.name).stem, executable, windows[row.pid]
        )
    return roots


def _mac_roots(rows: list[ProcessUsage]) -> dict[int, Application]:
    roots = {}
    for row in rows:
        try:
            executable = Path(psutil.Process(row.pid).exe())
        except psutil.Error, OSError:
            continue
        bundles = [parent for parent in executable.parents if parent.suffix == ".app"]
        if bundles:
            # Nested helper bundles belong to the outer application.
            app = bundles[-1]
            roots[row.pid] = Application(str(app), app.stem, str(app))
    return roots


def _sum_known(values: Iterable[int | float | None]) -> int | float | None:
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def _group_applications(
    rows: list[ProcessUsage], roots: dict[int, Application]
) -> list[ProcessUsage]:
    by_pid = {row.pid: row for row in rows}
    resolved: dict[int, Application | None] = dict(roots)
    groups = defaultdict(list)
    for row in rows:
        chain = set()
        pid = row.pid
        while pid in by_pid and pid not in resolved and pid not in chain:
            chain.add(pid)
            child = by_pid[pid]
            parent = by_pid.get(child.parent_pid)
            if parent is None or (
                child.started is not None
                and parent.started is not None
                and parent.started > child.started
            ):
                pid = None
                break
            pid = parent.pid
        app = resolved.get(pid)
        for member in chain:
            resolved[member] = app
        if app is not None:
            groups[app].append(row)

    result = []
    for app, members in groups.items():
        leader = min(
            (row for row in members if row.pid in roots),
            key=lambda row: (row.started is None, row.started or 0, row.pid),
        )
        result.append(
            replace(
                leader,
                name=app.name,
                icon=app.icon,
                window=roots[leader.pid].window,
                cpu=_sum_known(row.cpu for row in members),
                memory=_sum_known(row.memory for row in members),
                disk_read=_sum_known(row.disk_read for row in members),
                disk_write=_sum_known(row.disk_write for row in members),
                process_count=len(members),
                members=(
                    leader.identity,
                    *(row.identity for row in members if row is not leader),
                ),
            )
        )
    return result


def sample_applications(previous: Snapshot) -> tuple[Snapshot, list[ProcessUsage]]:
    snapshot, rows = sample_processes(previous)
    if sys.platform.startswith("linux"):
        roots = _linux_roots(rows)
    elif sys.platform == "win32":
        roots = _windows_roots(rows)
    elif sys.platform == "darwin":
        roots = _mac_roots(rows)
    else:
        roots = {}
    return snapshot, _group_applications(rows, roots)
