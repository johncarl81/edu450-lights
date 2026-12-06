"""Update the lights + power board's firmware from the companion computer, over the same UART as the arm lights
(J4, /dev/ttyAMA3 on a Raspberry Pi).

  edu450-lights flash firmware.bin                 # or firmware.uf2
  edu450-lights flash firmware.bin --recover       # then power-cycle the board: catches it in its boot window

What happens (protocol in firmware/lights_firmware/updater.h):
  1. Take the board lock, so `edu450-lights run`'s arm-light link lets go of the port (board_lock.py).
  2. Send `U*HH`; the board answers OK, darkens the arms and prints "UPDATE READY".
  3. BEGIN (length, CRC32), then the image in 1 kB DATA frames, each with a sequence number and a CRC32.
     Each frame waits for its ACK; a NAK or a missing reply resends it, up to MAX_ATTEMPTS times.
  4. END: the board reads its staged copy back and must report the same CRC32.
  5. COMMIT: the board reboots; the OTA stage copies the image into place and the new firmware prints
     "BOOT fw=<n> img=<CRC32>", which must match the image sent.

A power cut at any point leaves either the old firmware or a committed image that the OTA stage copies on the
next boot. The image's first 12 kB (boot2 and the OTA stage) must match the board's, or the board refuses it;
changing those needs USB (BOOTSEL), as does a board whose firmware predates this updater.
"""

from __future__ import annotations

import struct
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import serial

from edu450_lights.board_lock import BOARD_LOCK_PATH, hold_board
from edu450_lights.protocol import with_checksum

FRAME_MAGIC = b"\xa5\x5a"
FRAME_BEGIN = 1
FRAME_DATA = 2
FRAME_END = 3
FRAME_COMMIT = 4
FRAME_ABORT = 5
CHUNK_BYTES = 1024
RESIDENT_BYTES = 0x3000

READY_TIMEOUT_S = 3.0
REPLY_TIMEOUT_S = 2.0
BOOT_TIMEOUT_S = 15.0
RECOVER_TIMEOUT_S = 120.0
MAX_ATTEMPTS = 8
# `edu450-lights run` checks the lock at least every 0.5 s; give it time to close the port.
LINK_RELEASE_S = 1.0

# Compiled into every lights board image (lights_firmware.ino); anything else is refused.
IMAGE_MARKER = b"EDU450-LIGHTS fw="

FLASH_BASE = 0x10000000
UF2_MAGIC_START0 = 0x0A324655
UF2_MAGIC_START1 = 0x9E5D5157
UF2_BLOCK_BYTES = 512
UF2_PAYLOAD_OFFSET = 32

# Rejections that a resend can't fix.
FATAL_REASONS = ("resident", "length", "write", "read", "image crc", "unverified", "commit", "begin", "incomplete")


class FlashError(Exception):
    pass


@dataclass
class FlashResult:
    image_bytes: int
    image_crc: int
    frames: int
    resends: int
    seconds: float
    booted_crc: int


def load_image(path: Path) -> bytes:
    """firmware.bin as is, or firmware.uf2 laid out from the start of flash."""
    data = path.read_bytes()
    if path.suffix.lower() != ".uf2":
        return data
    image = bytearray()
    for offset in range(0, len(data) - UF2_BLOCK_BYTES + 1, UF2_BLOCK_BYTES):
        start0, start1, _, address, size = struct.unpack_from("<IIIII", data, offset)
        if start0 == UF2_MAGIC_START0 and start1 == UF2_MAGIC_START1:
            position = address - FLASH_BASE
            if len(image) < position + size:
                image.extend(b"\xff" * (position + size - len(image)))
            image[position:position + size] = data[offset + UF2_PAYLOAD_OFFSET:offset + UF2_PAYLOAD_OFFSET + size]
    return bytes(image)


def encode_frame(frame_type: int, sequence: int, payload: bytes = b"") -> bytes:
    body = struct.pack("<BHH", frame_type, sequence, len(payload)) + payload
    return FRAME_MAGIC + body + struct.pack("<I", zlib.crc32(body))


def image_frames(image: bytes) -> list[tuple[int, int, bytes]]:
    """(type, sequence, payload) for the whole update, BEGIN to END; COMMIT is sent separately."""
    frames = [(FRAME_BEGIN, 0, struct.pack("<II", len(image), zlib.crc32(image)))]
    for offset in range(0, len(image), CHUNK_BYTES):
        frames.append((FRAME_DATA, len(frames), struct.pack("<I", offset) + image[offset:offset + CHUNK_BYTES]))
    frames.append((FRAME_END, len(frames), b""))
    return frames


class BoardPort:
    """Line-oriented reading on top of a serial port that also carries binary frames out."""

    def __init__(self, port, log: Callable[[str], None]):
        self._port = port
        self._log = log
        self._pending = b""

    def write(self, data: bytes) -> None:
        self._port.write(data)

    def send_line(self, line: str) -> None:
        self.write(with_checksum(line).encode("ascii") + b"\n")

    def read_line(self, timeout_s: float) -> str | None:
        deadline = time.monotonic() + timeout_s
        while b"\n" not in self._pending and time.monotonic() < deadline:
            self._pending += self._port.read(256)
            if b"\n" not in self._pending:
                time.sleep(0.002)
        if b"\n" not in self._pending:
            return None
        line, self._pending = self._pending.split(b"\n", 1)
        return line.decode("ascii", errors="replace").strip()

    def wait_for(self, prefixes: tuple[str, ...], timeout_s: float) -> str | None:
        """The first line starting with one of prefixes; other lines (scene replies, noise) are logged and skipped."""
        deadline = time.monotonic() + timeout_s
        found = None
        while found is None and time.monotonic() < deadline:
            line = self.read_line(deadline - time.monotonic())
            if line is not None and line.startswith(prefixes):
                found = line
            elif line:
                self._log(f"board: {line}")
        return found


def exchange(board: BoardPort, frame_type: int, sequence: int, payload: bytes,
             timeout_scale: float = 1.0) -> tuple[str, int]:
    """Send one frame until it is ACKed. Returns the ACK line and how many resends it took."""
    encoded = encode_frame(frame_type, sequence, payload)
    for attempt in range(MAX_ATTEMPTS):
        board.write(encoded)
        reply = board.wait_for(("ACK", "NAK"), REPLY_TIMEOUT_S * timeout_scale)
        if reply is not None:
            fields = reply.split(" ", 2)
            if fields[0] == "ACK" and int(fields[1]) == sequence:
                return reply, attempt
            reason = fields[2] if len(fields) > 2 else ""
            if fields[0] == "NAK" and reason in FATAL_REASONS:
                raise FlashError(f"board rejected frame {sequence}: {reason}")
    raise FlashError(f"frame {sequence}: no ACK after {MAX_ATTEMPTS} attempts")


def enter_update_mode(board: BoardPort, recover: bool, timeout_scale: float = 1.0) -> None:
    if recover:
        if board.wait_for(("BOOT",), RECOVER_TIMEOUT_S * timeout_scale) is None:
            raise FlashError(f"no BOOT line from the board within {RECOVER_TIMEOUT_S:.0f} s; power-cycle it")
    board.send_line("U")
    reply = board.wait_for(("UPDATE READY", "ERR"), READY_TIMEOUT_S * timeout_scale)
    if reply is None:
        raise FlashError("the board did not answer U; is it powered, and is anything else using the port?")
    if reply.startswith("ERR"):
        raise FlashError(f"the board refused U ({reply}): its firmware predates serial updates; flash it over USB")


def flash_image(port, image: bytes, recover: bool = False, log: Callable[[str], None] = print,
                timeout_scale: float = 1.0) -> FlashResult:
    """The whole update over an open serial port. Raises FlashError if the board is left on its old firmware.
    timeout_scale stretches every timeout, for a board slower than real time (the emulator)."""
    if len(image) <= RESIDENT_BYTES:
        raise FlashError(f"{len(image)} bytes is too small for a firmware image")
    if IMAGE_MARKER not in image:
        raise FlashError("not a lights board image (no EDU450-LIGHTS marker); refusing to send it")
    started = time.monotonic()
    board = BoardPort(port, log)
    enter_update_mode(board, recover, timeout_scale)
    frames = image_frames(image)
    image_crc = zlib.crc32(image)
    resends = 0
    for frame_type, sequence, payload in frames:
        reply, attempts = exchange(board, frame_type, sequence, payload, timeout_scale)
        resends += attempts
        if frame_type == FRAME_DATA and sequence % 16 == 0:
            log(f"sent {min(sequence * CHUNK_BYTES, len(image))} / {len(image)} bytes")
    if f"crc={image_crc:08X}" not in reply:
        raise FlashError(f"staged image CRC mismatch: {reply}")
    log(f"staged and verified, CRC32 {image_crc:08X}; committing")
    # The board reboots as soon as it has answered, so a lost ACK here is normal: the BOOT line decides.
    board.write(encode_frame(FRAME_COMMIT, len(frames)))
    boot = board.wait_for(("BOOT",), BOOT_TIMEOUT_S * timeout_scale)
    if boot is None:
        raise FlashError("the board did not boot after COMMIT; it will install the image on its next power-up")
    booted_crc = int(boot.split("img=")[1], 16)
    if booted_crc != image_crc:
        raise FlashError(f"the board booted image {booted_crc:08X}, not {image_crc:08X}")
    return FlashResult(len(image), image_crc, len(frames) + 1, resends, time.monotonic() - started, booted_crc)


def update_board(port_name: str, baud: int, image: bytes, recover: bool = False,
                 lock_path: str = BOARD_LOCK_PATH, log: Callable[[str], None] = print) -> FlashResult:
    """Take the board from `edu450-lights run`, flash it, and give it back."""
    with hold_board(lock_path):
        time.sleep(LINK_RELEASE_S)
        with serial.Serial(port_name, baud, timeout=0) as port:
            port.reset_input_buffer()
            return flash_image(port, image, recover, log)
