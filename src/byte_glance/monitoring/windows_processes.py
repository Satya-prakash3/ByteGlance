"""Read all Windows process counters with one system snapshot."""

from ctypes import (
    Structure,
    addressof,
    byref,
    c_int32,
    c_int64,
    c_uint16,
    c_uint32,
    c_uint64,
    c_void_p,
    create_string_buffer,
    sizeof,
    string_at,
)
from functools import cache
from time import monotonic

from .processes import ProcessCounters, ProcessUsage

_SYSTEM_PROCESS_INFORMATION = 5
_STATUS_INFO_LENGTH_MISMATCH = -1073741820
_MAX_SNAPSHOT_BYTES = 32 * 1024 * 1024
_WINDOWS_EPOCH = 116_444_736_000_000_000
_TICKS_PER_SECOND = 10_000_000


class _UnicodeString(Structure):
    _fields_ = [
        ("length", c_uint16),
        ("maximum_length", c_uint16),
        ("buffer", c_void_p),
    ]


class _ProcessRecord(Structure):
    # SystemProcessInformation layout on supported 64-bit Windows.
    _fields_ = [
        ("next_offset", c_uint32),
        ("threads", c_uint32),
        ("working_set_private", c_int64),
        ("hard_faults", c_uint32),
        ("thread_high_watermark", c_uint32),
        ("cycle_time", c_uint64),
        ("creation_time", c_int64),
        ("user_time", c_int64),
        ("kernel_time", c_int64),
        ("image_name", _UnicodeString),
        ("base_priority", c_int32),
        ("pid", c_void_p),
        ("parent_pid", c_void_p),
        ("handles", c_uint32),
        ("session_id", c_uint32),
        ("process_key", c_uint64),
        ("peak_virtual", c_uint64),
        ("virtual_size", c_uint64),
        ("page_faults", c_uint32),
        ("peak_working_set", c_uint64),
        ("working_set", c_uint64),
        ("quota_peak_paged", c_uint64),
        ("quota_paged", c_uint64),
        ("quota_peak_nonpaged", c_uint64),
        ("quota_nonpaged", c_uint64),
        ("pagefile", c_uint64),
        ("peak_pagefile", c_uint64),
        ("private_pages", c_uint64),
        ("read_operations", c_int64),
        ("write_operations", c_int64),
        ("other_operations", c_int64),
        ("read_bytes", c_int64),
        ("write_bytes", c_int64),
        ("other_bytes", c_int64),
    ]


class _ThreadRecord(Structure):
    _fields_ = [
        ("kernel_time", c_int64),
        ("user_time", c_int64),
        ("creation_time", c_int64),
        ("wait_time", c_uint32),
        ("start_address", c_void_p),
        ("process", c_void_p),
        ("thread", c_void_p),
        ("priority", c_int32),
        ("base_priority", c_int32),
        ("context_switches", c_uint32),
        ("state", c_uint32),
        ("wait_reason", c_uint32),
    ]


@cache
def _query_function():
    from ctypes import WinDLL

    query = WinDLL("ntdll.dll").NtQuerySystemInformation
    query.argtypes = (c_uint32, c_void_p, c_uint32, c_void_p)
    query.restype = c_int32
    return query


def _process_name(record: _ProcessRecord, start: int, end: int) -> str:
    pointer, length = record.image_name.buffer, record.image_name.length
    if not length:
        return {0: "System Idle Process", 4: "System"}.get(record.pid or 0, "—")
    if pointer is None or not start <= pointer <= end - length or length % 2:
        raise OSError("Invalid name in Windows process snapshot")
    return string_at(pointer, length).decode("utf-16-le", errors="replace")


def _process_status(buffer, offset: int, count: int) -> str:
    thread_size = sizeof(_ThreadRecord)
    for index in range(count):
        thread = _ThreadRecord.from_buffer(buffer, offset + index * thread_size)
        # Waiting with Suspended or WrSuspended as the wait reason.
        if thread.state != 5 or thread.wait_reason not in (5, 12):
            return "running"
    return "stopped" if count else "running"


def _decode_snapshot(
    buffer, length: int, now: float
) -> list[tuple[ProcessUsage, ProcessCounters]]:
    start = addressof(buffer)
    header_size = sizeof(_ProcessRecord)
    thread_size = sizeof(_ThreadRecord)
    rows = []
    offset = 0
    while offset + header_size <= length:
        record = _ProcessRecord.from_buffer(buffer, offset)
        end = offset + record.next_offset if record.next_offset else length
        threads_offset = offset + header_size
        if end > length or threads_offset + record.threads * thread_size > end:
            raise OSError("Invalid entry in Windows process snapshot")
        pid = record.pid or 0
        started = (
            (record.creation_time - _WINDOWS_EPOCH) / _TICKS_PER_SECOND
            if record.creation_time >= _WINDOWS_EPOCH
            else None
        )
        usage = ProcessUsage(
            pid=pid,
            name=_process_name(record, start + offset, start + end),
            cpu=None,
            memory=record.working_set,
            disk_read=None,
            disk_write=None,
            started=started,
            status=_process_status(buffer, threads_offset, record.threads),
            threads=record.threads,
            parent_pid=record.parent_pid or 0,
        )
        counters = ProcessCounters(
            now,
            (record.user_time + record.kernel_time) / _TICKS_PER_SECOND,
            record.read_bytes,
            record.write_bytes,
        )
        rows.append((usage, counters))
        if not record.next_offset:
            return rows
        offset = end
    raise OSError("Incomplete Windows process snapshot")


def read_windows_processes() -> list[tuple[ProcessUsage, ProcessCounters]]:
    if (
        sizeof(c_void_p) != 8
        or sizeof(_ProcessRecord) != 256
        or sizeof(_ThreadRecord) != 80
    ):
        raise OSError("Unsupported Windows process snapshot layout")
    query = _query_function()
    size = 256 * 1024
    while size <= _MAX_SNAPSHOT_BYTES:
        buffer = create_string_buffer(size)
        written = c_uint32()
        status = query(_SYSTEM_PROCESS_INFORMATION, buffer, size, byref(written))
        if status == 0 and 0 < written.value <= size:
            return _decode_snapshot(buffer, written.value, monotonic())
        if status != _STATUS_INFO_LENGTH_MISMATCH:
            raise OSError(f"Windows process snapshot returned status {status:#x}")
        size = max(size * 2, written.value)
    raise OSError("Windows process snapshot exceeded its memory limit")
