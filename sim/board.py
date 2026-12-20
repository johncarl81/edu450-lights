"""The lights board on a PC, two ways:

- RendererLibrary: the firmware's renderer core through ctypes, on a clock the test controls.
- HostBoard: the host build (../host/lights_host) running in real time behind a pseudo-terminal. The Pi code
  opens HostBoard.port exactly as it opens /dev/ttyAMA3. The simulator owns the pty, so the Pi's end stays
  open across reboot(), and bytes sent while the board is down are lost, as they would be on the wire.

read_board_log() parses what lights_host records (see host_main.cpp) and decodes every frame into colours.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import termios
import time
import tty
from dataclasses import dataclass, field
from pathlib import Path

from profiled_decoder import BoardDecoder, Rgb
from reference import with_checksum

FIRMWARE_DIR = Path(__file__).resolve().parent.parent / "firmware"
HOST_DIR = FIRMWARE_DIR / "host"
HOST_BINARY = HOST_DIR / "build" / "lights_host"
HOST_LIBRARY = HOST_DIR / "build" / "librenderer.so"
REPLY_MAX_CHARS = 64
BOOT_WAIT_S = 0.05


def build_host() -> None:
    subprocess.run(["make", "-s", "-C", str(HOST_DIR)], check=True)


class RendererLibrary:
    """One renderer instance from the firmware source, fed bytes at test-chosen times."""

    def __init__(self, require_checksum: bool = True):
        library = ctypes.CDLL(str(HOST_LIBRARY))
        library.renderer_new.restype = ctypes.c_void_p
        library.renderer_new.argtypes = [ctypes.c_int]
        library.renderer_free.argtypes = [ctypes.c_void_p]
        library.renderer_receive.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_ulonglong,
                                             ctypes.c_char_p]
        library.renderer_frame_due.argtypes = [ctypes.c_void_p, ctypes.c_ulonglong]
        library.renderer_encode_frame.argtypes = [ctypes.c_void_p, ctypes.c_ulonglong, ctypes.POINTER(ctypes.c_uint)]
        library.renderer_status_color.argtypes = [ctypes.c_void_p, ctypes.c_ulonglong,
                                                  ctypes.POINTER(ctypes.c_ubyte)]
        library.renderer_encode_dark_frame.argtypes = [ctypes.POINTER(ctypes.c_uint)]
        library.renderer_set_power_good.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self._library = library
        self._renderer = library.renderer_new(1 if require_checksum else 0)
        self._words = (ctypes.c_uint * library.renderer_frame_max_words())()

    def close(self) -> None:
        self._library.renderer_free(self._renderer)

    def receive(self, data: bytes, now_ms: int) -> str:
        """Bytes in at now_ms; the reply to the last line they completed ('' if none)."""
        reply = ctypes.create_string_buffer(REPLY_MAX_CHARS + 1)
        self._library.renderer_receive(self._renderer, data, len(data), now_ms, reply)
        return reply.value.decode("ascii")

    def send_line(self, line: str, now_ms: int) -> str:
        """A line as the Pi sends it, with its *HH checksum."""
        return self.receive(with_checksum(line).encode("ascii") + b"\n", now_ms)

    def frame_due(self, now_ms: int) -> bool:
        return bool(self._library.renderer_frame_due(self._renderer, now_ms))

    def encode_frame(self, now_ms: int) -> list[int]:
        count = self._library.renderer_encode_frame(self._renderer, now_ms, self._words)
        return list(self._words[:count])

    def colors(self, now_ms: int) -> dict[str, list[Rgb]]:
        decoder = BoardDecoder()
        decoder.feed_words(self.encode_frame(now_ms))
        return decoder.colors()

    def dark_frame_colors(self) -> dict[str, list[Rgb]]:
        count = self._library.renderer_encode_dark_frame(self._words)
        decoder = BoardDecoder()
        decoder.feed_words(list(self._words[:count]))
        return decoder.colors()

    def status_color(self, now_ms: int) -> Rgb:
        rgb = (ctypes.c_ubyte * 3)()
        self._library.renderer_status_color(self._renderer, now_ms, rgb)
        return rgb[0], rgb[1], rgb[2]

    def set_power_good(self, good: bool) -> None:
        self._library.renderer_set_power_good(self._renderer, 1 if good else 0)


class HostBoard:
    """lights_host behind a pty pair; each boot writes its own log, board-<n>.log, in log_dir."""

    def __init__(self, log_dir: Path):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._master, self._slave = os.openpty()
        for descriptor in (self._master, self._slave):
            tty.setraw(descriptor)
            attributes = termios.tcgetattr(descriptor)
            attributes[3] &= ~termios.ECHO
            termios.tcsetattr(descriptor, termios.TCSANOW, attributes)
        self.port = os.ttyname(self._slave)
        self.boots = 0
        self._process: subprocess.Popen | None = None

    def start(self) -> None:
        log = self.log_dir / f"board-{self.boots}.log"
        self._process = subprocess.Popen([str(HOST_BINARY), str(log), str(self._master)], pass_fds=(self._master,))
        self.boots += 1
        time.sleep(BOOT_WAIT_S)

    def stop(self) -> None:
        if self._process is not None:
            self._process.terminate()
            self._process.wait(timeout=5)
            self._process = None

    def reboot(self, off_s: float = 0.2) -> None:
        """Power-cycle: the board is gone for off_s, and whatever the Pi sent meanwhile never arrives."""
        self.stop()
        time.sleep(off_s)
        self._drain()
        self.start()

    def inject(self, data: bytes) -> None:
        """Bytes onto the Pi -> board line from outside the Pi code: noise, a second writer."""
        os.write(self._slave, data)

    def close(self) -> None:
        self.stop()
        os.close(self._master)
        os.close(self._slave)

    def logs(self) -> list[Path]:
        return [self.log_dir / f"board-{boot}.log" for boot in range(self.boots)]

    def _drain(self) -> None:
        os.set_blocking(self._master, False)
        try:
            while os.read(self._master, 4096):
                pass
        except BlockingIOError:
            pass
        os.set_blocking(self._master, True)

    def __enter__(self) -> HostBoard:
        self.start()
        return self

    def __exit__(self, *_) -> None:
        self.close()


@dataclass
class Frame:
    time_s: float  # on time.monotonic()
    board_ms: int
    boot: int
    arms: dict[str, list[Rgb]]


@dataclass
class BoardLog:
    frames: list[Frame] = field(default_factory=list)
    status: list[tuple[float, int, Rgb]] = field(default_factory=list)           # (time_s, boot, rgb)
    received: list[tuple[float, int, int, bytes]] = field(default_factory=list)  # (time_s, boot, board_ms, line)
    replies: list[tuple[float, int, str]] = field(default_factory=list)          # (time_s, boot, reply)
    boots: list[float] = field(default_factory=list)                             # time_s of each boot


def read_board_log(paths: list[Path]) -> BoardLog:
    """Every boot's frames decoded into colours, on the shared monotonic clock."""
    log = BoardLog()
    boot = -1
    for path in paths:
        boot_s = 0.0
        decoder = BoardDecoder()
        for record in Path(path).read_text().splitlines():
            kind, _, rest = record.partition(" ")
            fields = rest.split(" ")
            if kind == "B":
                # One per process start (power-up), and one per in-process reboot after a firmware update.
                boot += 1
                boot_s = int(fields[0]) / 1000.0
                decoder = BoardDecoder()
                log.boots.append(boot_s)
            elif kind == "F":
                board_ms = int(fields[0])
                decoder.feed_words([int(word, 16) for word in fields[1:]])
                log.frames.append(Frame(boot_s + board_ms / 1000.0, board_ms, boot, decoder.colors()))
            elif kind == "S":
                board_ms = int(fields[0])
                rgb = (int(fields[1]), int(fields[2]), int(fields[3]))
                log.status.append((boot_s + board_ms / 1000.0, boot, rgb))
            elif kind == "R":
                board_ms = int(fields[0])
                line = bytes.fromhex(fields[1]) if len(fields) > 1 else b""
                log.received.append((boot_s + board_ms / 1000.0, boot, board_ms, line))
            elif kind == "A":
                board_ms = int(fields[0])
                log.replies.append((boot_s + board_ms / 1000.0, boot, " ".join(fields[1:])))
    return log


UPDATE_RUNNING, UPDATE_COMMITTED, UPDATE_ABORTED = 0, 1, 2
UPDATE_REPLIES_BYTES = 4096


class UpdaterLibrary:
    """The firmware's update receiver (updater.cpp) on a directory-backed flash (host/host_staging.h), on a
    clock the test controls. A new instance on the same directory is the board after a power cut."""

    def __init__(self, flash_dir: Path, now_ms: int = 0):
        library = ctypes.CDLL(str(HOST_LIBRARY))
        library.updater_new.restype = ctypes.c_void_p
        library.updater_new.argtypes = [ctypes.c_char_p, ctypes.c_ulonglong]
        library.updater_free.argtypes = [ctypes.c_void_p]
        library.updater_receive.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_ulonglong,
                                            ctypes.c_char_p, ctypes.c_int]
        library.updater_poll.argtypes = [ctypes.c_void_p, ctypes.c_ulonglong]
        library.updater_boot_flash.argtypes = [ctypes.c_void_p]
        library.updater_boot_flash.restype = ctypes.c_uint
        self._library = library
        self._updater = library.updater_new(str(flash_dir).encode(), now_ms)

    def close(self) -> None:
        self._library.updater_free(self._updater)

    def receive(self, data: bytes, now_ms: int = 0) -> list[str]:
        replies = ctypes.create_string_buffer(UPDATE_REPLIES_BYTES)
        self._library.updater_receive(self._updater, data, len(data), now_ms, replies, UPDATE_REPLIES_BYTES)
        return replies.value.decode("ascii").splitlines()

    def poll(self, now_ms: int) -> int:
        return self._library.updater_poll(self._updater, now_ms)

    def boot_flash(self) -> int:
        """What the OTA stage does at reset; returns the CRC32 of the image then in flash."""
        return self._library.updater_boot_flash(self._updater)
