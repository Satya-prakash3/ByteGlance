import os
import sys
from ctypes import addressof, create_string_buffer, sizeof

import psutil
import pytest

from byte_glance.monitoring import windows_processes


def test_windows_snapshot_decodes_a_running_process():
    api = windows_processes
    if sizeof(api._ProcessRecord) != 256 or sizeof(api._ThreadRecord) != 80:
        pytest.skip("The Windows snapshot decoder supports 64-bit process records")
    name = "Editor.exe".encode("utf-16-le")
    header_size = sizeof(api._ProcessRecord)
    end = header_size + sizeof(api._ThreadRecord)
    data = create_string_buffer(end + len(name))
    record = api._ProcessRecord.from_buffer(data)
    record.pid = 100
    record.parent_pid = 20
    record.threads = 1
    record.creation_time = api._WINDOWS_EPOCH + 10 * api._TICKS_PER_SECOND
    record.user_time = 2 * api._TICKS_PER_SECOND
    record.working_set = 4096
    record.read_bytes = 100
    record.write_bytes = 150
    record.image_name.length = len(name)
    record.image_name.buffer = addressof(data) + end
    data[end:] = name
    thread = api._ThreadRecord.from_buffer(data, header_size)
    thread.state = 5
    thread.wait_reason = 12

    ((usage, counters),) = api._decode_snapshot(data, len(data), 21.5)

    assert (usage.pid, usage.parent_pid, usage.name) == (100, 20, "Editor.exe")
    assert (usage.started, usage.memory, usage.threads, usage.status) == (
        10,
        4096,
        1,
        "stopped",
    )
    assert (counters.stamp, counters.cpu, counters.read, counters.written) == (
        21.5,
        2,
        100,
        150,
    )


def test_windows_snapshot_rejects_invalid_record_offsets():
    api = windows_processes
    data = create_string_buffer(sizeof(api._ProcessRecord))
    record = api._ProcessRecord.from_buffer(data)
    record.next_offset = 1
    with pytest.raises(OSError, match="Invalid entry"):
        api._decode_snapshot(data, len(data), 0)


@pytest.mark.skipif(sys.platform != "win32", reason="Requires the Windows process API")
def test_windows_snapshot_creation_time_matches_the_process_action_guard():
    usages = {row.pid: row for row, _ in windows_processes.read_windows_processes()}
    process = psutil.Process(os.getpid())
    assert usages[process.pid].started == process.create_time()
    assert usages[process.pid].memory > 0
