"""Keep the board showing the current scene over its UART.

A scene is sent on every change and again every REFRESH_INTERVAL_S, which recovers a board that rebooted.
Resending is idempotent because the board times every pattern from its own clock, not from when the command
arrived.
"""

from __future__ import annotations

from typing import Callable

import serial

from edu450_lights.board_lock import BOARD_LOCK_PATH, board_update_in_progress
from edu450_lights.protocol import BAUD, LINE_MAX_CHARS, with_checksum
from edu450_lights.scenes import DEFAULT_BRIGHTNESS_PERCENT, Scene

REFRESH_INTERVAL_S = 2.0
REOPEN_INTERVAL_S = 5.0
# The board answers every line. This many unanswered lines in a row (10 s at the refresh rate) means it isn't hearing
# us, or we aren't hearing it: unpowered, a broken wire, the wrong port.
SILENT_AFTER_LINES = 5


def check_scenes(scenes: list[Scene], brightness_percent: int) -> None:
    """Fail at start-up, not in flight, if any scene doesn't fit one board line."""
    for scene in scenes:
        line = with_checksum(scene.line(brightness_percent))
        if len(line) > LINE_MAX_CHARS:
            raise ValueError(f"the {scene.status.value} scene is {len(line)} characters with its checksum; "
                             f"the board takes {LINE_MAX_CHARS}")


def open_serial(port: str):
    return serial.Serial(port, BAUD, timeout=0, write_timeout=0.1)


class ArmLightLink:
    """Keeps the board showing the current scene: sends it on change and refreshes it every REFRESH_INTERVAL_S."""

    def __init__(self, port: str, brightness_percent: int = DEFAULT_BRIGHTNESS_PERCENT,
                 opener: Callable[[str], object] = open_serial, lock_path: str = BOARD_LOCK_PATH):
        self._port = port
        self._lock_path = lock_path
        self._paused = False
        self._brightness_percent = brightness_percent
        self._opener = opener
        self._serial = None
        self._sent_line: str | None = None
        self._sent_at = 0.0
        self._next_open = 0.0
        self._last_error: str | None = None
        self._received = b""
        self._unanswered = 0
        self._oversize_logged: set[str] = set()
        self.rejected_lines = 0
        self.board_silent = False

    @property
    def connected(self) -> bool:
        return self._serial is not None

    def update(self, scene: Scene, now: float) -> None:
        line = with_checksum(scene.line(self._brightness_percent))
        if len(line) > LINE_MAX_CHARS:
            # check_scenes() catches this at start-up; never crash the service in flight over it.
            if line not in self._oversize_logged:
                print(f"[arm-lights] not sent: {len(line)} characters, the board takes {LINE_MAX_CHARS}: {line}",
                      flush=True)
                self._oversize_logged.add(line)
            return
        if board_update_in_progress(self._lock_path):
            self._pause()
            return
        if self._paused:
            print("[arm-lights] board update finished; resuming", flush=True)
            self._paused = False
        if self._serial is None and now >= self._next_open:
            self._open(now)
        if self._serial is not None:
            self._read_replies(now)
        if self._serial is not None and (line != self._sent_line or now - self._sent_at >= REFRESH_INTERVAL_S):
            self._send(line, now)

    def close(self) -> None:
        if self._serial is not None:
            self._serial.close()
            self._serial = None

    def _pause(self) -> None:
        """`edu450-lights flash` owns the port: let go of it and send nothing until it is done."""
        if not self._paused:
            print("[arm-lights] `edu450-lights flash` is updating the board; pausing", flush=True)
            self._paused = True
        self.close()

    def _open(self, now: float) -> None:
        try:
            self._serial = self._opener(self._port)
            # Replies the board sent while nobody was listening belong to someone else's lines.
            self._serial.reset_input_buffer()
            self._sent_line = None
            self._received = b""
            self._unanswered = 0
            self._last_error = None
            print(f"[arm-lights] connected to {self._port}", flush=True)
        except (serial.SerialException, OSError) as e:
            self._fail(f"cannot open {self._port}: {e}", now)

    def _send(self, line: str, now: float) -> None:
        try:
            self._serial.write(line.encode("ascii") + b"\n")
            self._sent_line = line
            self._sent_at = now
            self._unanswered += 1
            if self._unanswered == SILENT_AFTER_LINES:
                self.board_silent = True
                print(f"[arm-lights] no reply to the last {SILENT_AFTER_LINES} lines on {self._port}: is the board "
                      "powered, and J4 wired both ways?", flush=True)
        except (serial.SerialException, OSError) as e:
            self.close()
            self._fail(f"write to {self._port} failed: {e}", now)

    def _read_replies(self, now: float) -> None:
        """The board answers every line with OK or ERR; a rejection means a bug here or a noisy line, so log it."""
        try:
            self._received += self._serial.read(4096)
        except (serial.SerialException, OSError) as e:
            self.close()
            self._fail(f"read from {self._port} failed: {e}", now)
            return
        *replies, self._received = self._received.split(b"\n")
        if replies:
            if self.board_silent:
                print("[arm-lights] the board is answering again", flush=True)
            self._unanswered = 0
            self.board_silent = False
        for reply in replies:
            text = reply.decode("ascii", errors="replace").strip()
            if text.startswith("ERR"):
                self.rejected_lines += 1
                print(f"[arm-lights] board rejected a line: {text}", flush=True)

    def _fail(self, message: str, now: float) -> None:
        # Log each distinct failure once rather than every retry.
        if message != self._last_error:
            print(f"[arm-lights] {message}; retrying every {REOPEN_INTERVAL_S:.0f} s", flush=True)
            self._last_error = message
        self._next_open = now + REOPEN_INTERVAL_S
