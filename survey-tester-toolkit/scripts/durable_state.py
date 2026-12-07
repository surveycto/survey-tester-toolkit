"""Publish recovery records before the corresponding external action."""
import json
import os
from pathlib import Path
import tempfile


def sync_directory(path):
    if os.name == 'nt':
        # Windows publishes each new filename with MOVEFILE_WRITE_THROUGH below.
        # A stale deletion after a crash conservatively requires reconciliation.
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(source, target, *, exclusive=False):
    """Publish a flushed, closed temporary file on the same volume."""
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        move = ctypes.WinDLL('kernel32', use_last_error=True).MoveFileExW
        move.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD)
        move.restype = wintypes.BOOL
        write_through, replace_existing = 8, 1
        flags = write_through if exclusive else write_through | replace_existing
        if not move(str(source), str(target), flags):
            raise ctypes.WinError(ctypes.get_last_error())
    elif exclusive:
        os.link(source, target)
    else:
        os.replace(source, target)
    sync_directory(Path(target).parent)


def write_json(path, data, *, exclusive=False):
    path = Path(path)
    stream = tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        publish(temporary, path, exclusive=exclusive)
    finally:
        temporary.unlink(missing_ok=True)
