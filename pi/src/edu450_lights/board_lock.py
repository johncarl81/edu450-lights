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


def board_update_in_progress(lock_path: str = BOARD_LOCK_PATH) -> bool:
    """True while `edu450-lights flash` holds the lock. A missing lock directory means nobody can be flashing."""
    try:
        descriptor = os.open(lock_path, os.O_RDONLY | os.O_CREAT, 0o666)
    except OSError:
        return False
    try:
        fcntl.flock(descriptor, fcntl.LOCK_SH | fcntl.LOCK_NB)
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(descriptor)


@contextmanager
def hold_board(lock_path: str = BOARD_LOCK_PATH, wait_s: float = LOCK_WAIT_S) -> Iterator[None]:
    """Exclusive use of the board's UART, for `edu450-lights flash`."""
    descriptor = os.open(lock_path, os.O_RDONLY | os.O_CREAT, 0o666)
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
