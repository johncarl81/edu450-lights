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
U_ATTEMPTS = 3
# How long to let the reply to a line-ending newline (if the board had a partial line) arrive before sending U.
LINE_FLUSH_S = 0.3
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
FATAL_REASONS = ("resident", "length", "write", "read", "image crc", "unverified", "commit", "begin", "incomplete",
                 "not lights")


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

    def drain(self, timeout_s: float) -> None:
        """Read and log whatever lines arrive within timeout_s."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            line = self.read_line(deadline - time.monotonic())
            if line:
                self._log(f"board: {line}")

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


@dataclass(frozen=True)
class Reply:
    kind: str  # ACK or NAK
    sequence: int
    detail: str


def parse_reply(line: str) -> Reply | None:
    """`ACK <seq> [crc=...]` or `NAK <expected> <reason>`; anything malformed is no reply at all."""
    fields = line.split(" ", 2)
    if len(fields) < 2 or fields[0] not in ("ACK", "NAK") or not fields[1].isdigit():
        return None
    return Reply(fields[0], int(fields[1]), fields[2] if len(fields) > 2 else "")


def parse_boot(line: str) -> tuple[int, int | None] | None:
    """`BOOT fw=<n> img=<CRC32> [len=<bytes>]` as (crc, length); length is None from firmware that predates it."""
    values = dict(field.split("=", 1) for field in line.split(" ")[1:] if "=" in field)
    try:
        crc = int(values["img"], 16)
        length = int(values["len"]) if "len" in values else None
    except (KeyError, ValueError):
        return None
    return crc, length


def booted_image_matches(image: bytes, booted_crc: int, booted_length: int | None) -> bool:
    """The board CRCs its own image up to its binary's end. A UF2 is padded to whole 256-byte blocks, so the file
    may be longer than that; the extra bytes must be padding (all zero, as picotool writes, or erased 0xFF)."""
    length = len(image) if booted_length is None else booted_length
    padding = image[length:]
    return length <= len(image) and zlib.crc32(image[:length]) == booted_crc \
        and padding in (bytes(len(padding)), b"\xff" * len(padding))


class UpdateSession:
    """Tracks where the board's receiver is, so a failure can ABORT it cleanly instead of leaving the arms dark
    until the board's 10 s idle timeout."""

    def __init__(self, board: BoardPort, timeout_scale: float):
        self.board = board
        self.timeout_scale = timeout_scale
        self.expected_sequence = 0
        self.committed = False

    def exchange(self, frame_type: int, sequence: int, payload: bytes) -> tuple[str, int]:
        """Send one frame until it is ACKed. Returns the ACK line and how many resends it took."""
        encoded = encode_frame(frame_type, sequence, payload)
        attempt = 0
        acked = None
        while acked is None and attempt < MAX_ATTEMPTS:
            self.board.write(encoded)
            line = self.board.wait_for(("ACK", "NAK"), REPLY_TIMEOUT_S * self.timeout_scale)
            reply = parse_reply(line) if line is not None else None
            if reply is not None and reply.kind == "ACK" and reply.sequence == sequence:
                acked = line
            elif reply is not None and reply.kind == "NAK" and reply.detail in FATAL_REASONS:
                raise FlashError(f"board rejected frame {sequence}: {reply.detail}")
            else:
                attempt += 1
        if acked is None:
            raise FlashError(f"frame {sequence}: no ACK after {MAX_ATTEMPTS} attempts")
        self.expected_sequence = sequence + 1
        return acked, attempt

    def commit(self, sequence: int) -> tuple[int, int | None]:
        """COMMIT, resent until the board ACKs it or is seen booting. Returns the BOOT line's (crc, length).
        The board reboots as soon as it has answered, so a resend can land in the new firmware's boot window,
        which only parses text and answers it with an ERR: harmless."""
        encoded = encode_frame(FRAME_COMMIT, sequence)
        boot = None
        attempt = 0
        while boot is None and not self.committed and attempt < MAX_ATTEMPTS:
            self.board.write(encoded)
            attempt += 1
            line = self.board.wait_for(("ACK", "NAK", "BOOT"), REPLY_TIMEOUT_S * self.timeout_scale)
            reply = parse_reply(line) if line is not None and not line.startswith("BOOT") else None
            if line is not None and line.startswith("BOOT"):
                boot = parse_boot(line)
                self.committed = boot is not None
            elif reply is not None and reply.kind == "ACK" and reply.sequence == sequence:
                self.committed = True
            elif reply is not None and reply.kind == "NAK" and reply.detail in FATAL_REASONS:
                raise FlashError(f"board refused COMMIT: {reply.detail}")
        if not self.committed:
            raise FlashError(f"COMMIT was not acknowledged after {MAX_ATTEMPTS} attempts; "
                             "the board discards the staged image and keeps its old firmware")
        deadline = time.monotonic() + BOOT_TIMEOUT_S * self.timeout_scale
        while boot is None and time.monotonic() < deadline:
            line = self.board.wait_for(("BOOT",), deadline - time.monotonic())
            boot = parse_boot(line) if line is not None else None
        if boot is None:
            raise FlashError("the board accepted COMMIT but did not report booting; the image is committed and the "
                             "OTA stage installs it at the next boot. Power-cycle the board and check `?`")
        return boot

    def abort(self) -> None:
        """Best effort: tell the board to drop the staged image and go back to rendering."""
        if not self.committed:
            self.board.write(encode_frame(FRAME_ABORT, self.expected_sequence))


def enter_update_mode(board: BoardPort, recover: bool, timeout_scale: float = 1.0) -> None:
    if recover:
        if board.wait_for(("BOOT",), RECOVER_TIMEOUT_S * timeout_scale) is None:
            raise FlashError(f"no BOOT line from the board within {RECOVER_TIMEOUT_S:.0f} s; power-cycle it")
    # End whatever partial line is in the board's buffer (noise, a cut-off scene line), and let its reply pass.
    board.write(b"\n")
    board.drain(LINE_FLUSH_S * timeout_scale)
    reply = None
    attempt = 0
    while (reply is None or reply.startswith(("ERR 7", "ERR 8"))) and attempt < U_ATTEMPTS:
        board.send_line("U")
        reply = board.wait_for(("UPDATE READY", "ERR"), READY_TIMEOUT_S * timeout_scale)
        attempt += 1
    if reply is None:
        raise FlashError("the board did not answer U; is it powered, and is anything else using the port?")
    if reply.startswith("ERR 1 "):
        raise FlashError(f"the board refused U ({reply}): its firmware predates serial updates; flash it over USB")
    if reply.startswith("ERR"):
        raise FlashError(f"the board refused U ({reply}) {attempt} times; is the line noisy?")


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
    session = UpdateSession(board, timeout_scale)
    try:
        frames = image_frames(image)
        image_crc = zlib.crc32(image)
        resends = 0
        reply = ""
        for frame_type, sequence, payload in frames:
            reply, attempts = session.exchange(frame_type, sequence, payload)
            resends += attempts
            if frame_type == FRAME_DATA and sequence % 16 == 0:
                log(f"sent {min(sequence * CHUNK_BYTES, len(image))} / {len(image)} bytes")
        if f"crc={image_crc:08X}" not in reply:
            raise FlashError(f"staged image CRC mismatch: {reply}")
        log(f"staged and verified, CRC32 {image_crc:08X}; committing")
        booted_crc, booted_length = session.commit(len(frames))
    finally:
        session.abort()
    if not booted_image_matches(image, booted_crc, booted_length):
        raise FlashError(f"the board booted image {booted_crc:08X} ({booted_length} bytes), not this file")
    return FlashResult(len(image), image_crc, len(frames) + 1, resends, time.monotonic() - started, booted_crc)


def update_board(port_name: str, baud: int, image: bytes, recover: bool = False,
                 lock_path: str = BOARD_LOCK_PATH, log: Callable[[str], None] = print) -> FlashResult:
    """Take the board from `edu450-lights run`, flash it, and give it back."""
    with hold_board(lock_path):
        time.sleep(LINK_RELEASE_S)
        with serial.Serial(port_name, baud, timeout=0) as port:
            port.reset_input_buffer()
            return flash_image(port, image, recover, log)
