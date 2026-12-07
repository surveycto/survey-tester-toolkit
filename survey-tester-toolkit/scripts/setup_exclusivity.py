"""Serialize setup ownership with the client-assisted browser settings window."""
from contextlib import contextmanager
from pathlib import Path
import errno
import os


class SetupBusy(ValueError):
    pass


def scope_root(state_dir):
    state_dir = Path(state_dir)
    group = state_dir.parent
    return group.parent if group.name.startswith('group-') else state_dir


@contextmanager
def locked(root):
    root = Path(root)
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd = os.open(root / '.setup-exclusivity.lock', os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            if os.name == 'nt':
                import msvcrt
                # Byte zero is lockable even in the existing empty lock file.
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise SetupBusy('setup_operation_in_progress') from exc
            raise
        yield
    finally:
        os.close(fd)


def no_client_marker(root, form_id):
    return Path(root) / ('.' + form_id + '-setup-handoff.json')


def client_pending_marker(root, form_id):
    return Path(root) / ('.' + form_id + '-client-window.json')


def old_marker(root, form_id):
    return next(iter(target_markers(root, form_id)), None)


def target_markers(root, form_id):
    root = Path(root)
    for suffix in ('client-window', 'settings-change', 'anonymous-open'):
        name = f'.{form_id}-{suffix}.json'
        for pattern in (name, '*/'+name, 'group-*/*/'+name):
            yield from root.glob(pattern)


def write_marker(path, data, *, exclusive=False):
    import socket
    from durable_state import write_json
    return write_json(path,{**data,'pid':os.getpid(),'host':socket.gethostname()},exclusive=exclusive)
