"""Who may use the lights + power board's UART (/dev/ttyAMA3 on a Raspberry Pi).

`edu450-lights flash` holds an exclusive flock on BOARD_LOCK_PATH for the whole update. The arm-light link
(`edu450-lights run`) checks it before every update and, while it is held, closes the port and sends nothing.
The two never fight over the board: the link's scene lines would be ignored by update mode anyway, but they
would also steal the flasher's replies.
"""

from __future__ import annotations

import fcntl
import os
import time
from contextlib import contextmanager
from typing import Iterator

BOARD_LOCK_PATH = "/run/lock/lights-board.lock"
LOCK_WAIT_S = 5.0
LOCK_POLL_S = 0.1


class LockUnavailableError(OSError):
    """The lock file can't be created or opened, so the board can't be shared safely."""


_warned_unreadable: set[str] = set()


def board_update_in_progress(lock_path: str = BOARD_LOCK_PATH) -> bool:
    """True while `edu450-lights flash` (or `send`/`scene`) holds the lock.

    Only checks, so it never creates the file: no lock file means nobody has taken it. A lock file this process can't
    open (made 0600 by another user, before hold_board() set its mode) counts as held: it fails safe, and says why.
    """
    try:
        descriptor = os.open(lock_path, os.O_RDONLY)
    except FileNotFoundError:
        return False
    except OSError as e:
        if lock_path not in _warned_unreadable:
            print(f"[board-lock] cannot open {lock_path} ({e.strerror}); treating the board as busy. Remove the "
                  "file, or give it mode 0666", flush=True)
            _warned_unreadable.add(lock_path)
        return True
    try:
        fcntl.flock(descriptor, fcntl.LOCK_SH | fcntl.LOCK_NB)
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(descriptor)


def _open_for_locking(lock_path: str) -> int:
    """Open the lock file, creating it readable by everyone so every user's checks can see the lock.

    An existing file is opened without O_CREAT: with fs.protected_regular, root's O_CREAT on another user's file in a
    sticky directory such as /run/lock fails with EACCES even though the file exists.
    """
    try:
        return os.open(lock_path, os.O_RDONLY)
    except FileNotFoundError:
        pass
    try:
        descriptor = os.open(lock_path, os.O_RDONLY | os.O_CREAT, 0o666)
    except FileNotFoundError as e:
        raise LockUnavailableError(f"{os.path.dirname(lock_path) or '.'} does not exist; choose another lock path "
                                   "(--lock-path) that every program using the board can reach") from e
    except OSError as e:
        raise LockUnavailableError(f"cannot create {lock_path}: {e.strerror}") from e
    try:
        os.fchmod(descriptor, 0o666)
    except PermissionError:
        pass
    return descriptor


@contextmanager
def hold_board(lock_path: str = BOARD_LOCK_PATH, wait_s: float = LOCK_WAIT_S) -> Iterator[None]:
    """Exclusive use of the board's UART, for `edu450-lights flash`, `send` and `scene`."""
    try:
        descriptor = _open_for_locking(lock_path)
    except PermissionError as e:
        raise LockUnavailableError(f"cannot open {lock_path}: {e.strerror}") from e
    deadline = time.monotonic() + wait_s
    locked = False
    try:
        while not locked:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"another program holds {lock_path}")
                time.sleep(LOCK_POLL_S)
        yield
    finally:
        os.close(descriptor)
