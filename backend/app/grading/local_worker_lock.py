"""Exclusive process lifetime lock for the single-host development worker.

The OS releases this lock on process exit/reboot. It is not a distributed lease:
all objective workers for a database must use this checkout on the same host.
"""
from contextlib import contextmanager
import os
from pathlib import Path


class WorkerAlreadyRunning(RuntimeError):
    pass


@contextmanager
def objective_worker_lock(path: Path | None = None):
    path = path or Path(__file__).resolve().parents[3] / '.runtime' / 'objective-worker.lock'
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as handle:
        if path.stat().st_size == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise WorkerAlreadyRunning('An objective worker already owns this checkout.') from None
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
