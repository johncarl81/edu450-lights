"""`edu450-lights flash` against the board simulator (host build of the firmware) over a pseudo-terminal, in real time:
the whole update, a lossy link, recovery in the boot window, and `edu450-lights run`'s arm-light link handing the
port over and taking it back. About 20 s."""

import shutil
import tempfile
import threading
import time
import unittest
import zlib
from pathlib import Path

import serial


from board import HostBoard, build_host, read_board_log  # noqa: E402
from profiled_decoder import arm_shows  # noqa: E402

from edu450_lights.board_lock import hold_board  # noqa: E402
from edu450_lights.flash import (  # noqa: E402
    FRAME_COMMIT,
    FRAME_DATA,
    BoardPort,
    FlashError,
    flash_image,
    load_image,
    parse_boot,
    parse_reply,
    update_board,
)
from edu450_lights.link import ArmLightLink  # noqa: E402
from edu450_lights.protocol import BAUD  # noqa: E402
from edu450_lights.scenes import ArmStatus, NavScheme, scene_for  # noqa: E402
from test_update import make_images, make_uf2  # noqa: E402

if shutil.which("make") is None or shutil.which("g++") is None:
    raise unittest.SkipTest("the host build needs make and g++")
build_host()

GREEN_40 = (0, 102, 0)
QUIET = lambda text: None  # noqa: E731


class LossyPort:
    """A serial port that corrupts every Nth DATA frame it sends and drops every Mth reply line it receives."""

    def __init__(self, port, corrupt_every: int, drop_every: int):
        self._port = port
        self._corrupt_every = corrupt_every
        self._drop_every = drop_every
        self._frames = 0
        self._lines = 0
        self._partial = b""

    def write(self, data: bytes) -> int:
        if data[:2] == b"\xa5\x5a" and data[2] == FRAME_DATA:
            self._frames += 1
            if self._frames % self._corrupt_every == 0:
                data = data[:50] + bytes([data[50] ^ 0x40]) + data[51:]
        return self._port.write(data)

    def read(self, size: int) -> bytes:
        self._partial += self._port.read(size)
        *lines, self._partial = self._partial.split(b"\n")
        kept = []
        for line in lines:
            self._lines += 1
            if self._lines % self._drop_every != 0:
                kept.append(line + b"\n")
        return b"".join(kept)


def load_image_bytes(uf2: bytes, directory: Path) -> bytes:
    path = directory / "firmware.uf2"
    path.write_bytes(uf2)
    return load_image(path)


class CommitTrouble:
    """A serial port on which the first COMMIT frame is corrupted, or its ACK lost."""

    def __init__(self, port, corrupt_commit: bool = False, drop_commit_ack: bool = False):
        self._port = port
        self._corrupt = corrupt_commit
        self._drop_ack = drop_commit_ack
        self._commit_sequence = None
        self._partial = b""

    def write(self, data: bytes) -> int:
        if data[:2] == b"\xa5\x5a" and data[2] == FRAME_COMMIT:
            self._commit_sequence = int.from_bytes(data[3:5], "little")
            if self._corrupt:
                self._corrupt = False
                data = data[:5] + bytes([data[5] ^ 1]) + data[6:]
        return self._port.write(data)

    def read(self, size: int) -> bytes:
        self._partial += self._port.read(size)
        *lines, self._partial = self._partial.split(b"\n")
        kept = []
        for line in lines:
            if self._drop_ack and self._commit_sequence is not None and line == f"ACK {self._commit_sequence}".encode():
                self._drop_ack = False
            else:
                kept.append(line + b"\n")
        return b"".join(kept)


class FlashTestCase(unittest.TestCase):

    def setUp(self):
        self.log_dir = Path(tempfile.mkdtemp(prefix="lights-flash-e2e-"))
        self.old, self.new = make_images()
        (self.log_dir / "installed.bin").write_bytes(self.old)
        self.lock_path = str(self.log_dir / "board.lock")
        self.board = HostBoard(self.log_dir)
        self.board.start()

    def tearDown(self):
        self.board.close()
        shutil.rmtree(self.log_dir)

    def open_port(self):
        return serial.Serial(self.board.port, BAUD, timeout=0)


class FlashTest(FlashTestCase):

    def testUpdateInstallsAndTheBoardBootsTheNewImage(self):
        with self.open_port() as port:
            result = flash_image(port, self.new, log=QUIET)

        self.assertEqual(result.booted_crc, zlib.crc32(self.new))
        self.assertEqual(result.resends, 0)
        self.assertEqual((self.log_dir / "installed.bin").read_bytes(), self.new)

    def testLossyLinkStillCompletes(self):
        with self.open_port() as port:
            result = flash_image(LossyPort(port, corrupt_every=5, drop_every=7), self.new, log=QUIET)

        self.assertEqual(result.booted_crc, zlib.crc32(self.new))
        self.assertGreater(result.resends, 5)
        self.assertEqual((self.log_dir / "installed.bin").read_bytes(), self.new)

    def testRecoverModeCatchesTheBoardAsItBoots(self):
        outcome = {}

        def flash() -> None:
            with self.open_port() as port:
                outcome["result"] = flash_image(port, self.new, recover=True, log=QUIET)

        flasher = threading.Thread(target=flash)
        flasher.start()
        time.sleep(0.5)
        self.board.reboot()
        flasher.join(timeout=30)

        self.assertEqual(outcome["result"].booted_crc, zlib.crc32(self.new))

    def testPicotoolPaddedUf2IsCheckedAgainstTheBinaryLength(self):
        padded = load_image_bytes(make_uf2(self.new), self.log_dir)

        with self.open_port() as port:
            result = flash_image(port, padded, log=QUIET)

        self.assertGreater(len(padded), len(self.new))
        self.assertEqual(result.booted_crc, zlib.crc32(self.new))

    def testCorruptedCommitIsResent(self):
        with self.open_port() as port:
            result = flash_image(CommitTrouble(port, corrupt_commit=True), self.new, log=QUIET)

        self.assertEqual(result.booted_crc, zlib.crc32(self.new))

    def testLostCommitAckStillFinishesOnTheBootLine(self):
        with self.open_port() as port:
            result = flash_image(CommitTrouble(port, drop_commit_ack=True), self.new, log=QUIET)

        self.assertEqual(result.booted_crc, zlib.crc32(self.new))

    def testFatalRejectionAbortsTheBoardAtOnce(self):
        changed = bytearray(self.new)
        changed[100] ^= 1

        with self.open_port() as port:
            with self.assertRaisesRegex(FlashError, "resident"):
                flash_image(port, bytes(changed), log=QUIET)
            aborted = BoardPort(port, QUIET).wait_for(("UPDATE ABORTED",), 2.0)

        self.assertEqual(aborted, "UPDATE ABORTED", "the board should leave update mode now, not after 10 s")

    def testPartialLineInTheBoardsBufferIsEndedBeforeU(self):
        self.board.inject(b"C ALL FF00")

        with self.open_port() as port:
            result = flash_image(port, self.new, log=QUIET)

        self.assertEqual(result.booted_crc, zlib.crc32(self.new))

    def testImageWithoutTheMarkerIsNotSent(self):
        with self.open_port() as port:
            with self.assertRaisesRegex(FlashError, "not a lights board image"):
                flash_image(port, self.new.replace(b"EDU450-LIGHTS", b"SOMETHING-ELSE"), log=QUIET)

        self.assertEqual((self.log_dir / "installed.bin").read_bytes(), self.old)

    def testDifferentResidentStageIsRefusedAndTheOldImageKept(self):
        changed = bytearray(self.new)
        changed[100] ^= 1

        with self.open_port() as port:
            with self.assertRaisesRegex(FlashError, "resident"):
                flash_image(port, bytes(changed), log=QUIET)

        self.assertEqual((self.log_dir / "installed.bin").read_bytes(), self.old)


class RepliesTest(unittest.TestCase):

    def testMalformedRepliesAreNoReply(self):
        for line in ("ACK", "ACK x", "NAK", "ACKNOWLEDGED 3", "NAK 3x crc"):
            self.assertIsNone(parse_reply(line), line)
        self.assertEqual(parse_reply("ACK 7 crc=0000ABCD").sequence, 7)

    def testBootLineWithAndWithoutLength(self):
        self.assertEqual(parse_boot("BOOT fw=2 img=8FEC50B5 len=88704"), (0x8FEC50B5, 88704))
        self.assertEqual(parse_boot("BOOT fw=2 img=8FEC50B5"), (0x8FEC50B5, None))
        self.assertIsNone(parse_boot("BOOT fw=2 img=XYZ"))
        self.assertIsNone(parse_boot("BOOT garbled"))


class OldFirmwareTest(unittest.TestCase):

    def answering(self, *replies: bytes):

        class Board:
            def __init__(self):
                self.pending = list(replies)
                self.out = b""

            def write(self, data: bytes) -> int:
                if data.startswith(b"U*") and self.pending:
                    self.out += self.pending.pop(0)
                return len(data)

            def read(self, size: int) -> bytes:
                data, self.out = self.out[:size], self.out[size:]
                return data

        return Board()

    def testNoisyAnswerToUIsRetried(self):
        board = self.answering(b"ERR 8 bad checksum\n", b"ERR 7 bad character\n", b"ERR 8 bad checksum\n")

        with self.assertRaisesRegex(FlashError, "3 times; is the line noisy"):
            flash_image(board, make_images()[1], log=QUIET)

    def testBoardWithoutTheUpdaterSaysSo(self):

        class OldBoard:
            def __init__(self):
                self.replies = b""

            def write(self, data: bytes) -> int:
                self.replies += b"ERR 1 unknown command\n"
                return len(data)

            def read(self, size: int) -> bytes:
                data, self.replies = self.replies[:size], self.replies[size:]
                return data

        with self.assertRaisesRegex(FlashError, "predates serial updates"):
            flash_image(OldBoard(), make_images()[1], log=QUIET)


class HandOverTest(FlashTestCase):
    """`edu450-lights run`'s link and `edu450-lights flash` share the port through the board lock."""

    def testLinkPausesDuringTheUpdateAndRestoresTheScene(self):
        link = ArmLightLink(self.board.port, 40, lock_path=self.lock_path)
        scene = scene_for(ArmStatus.READY, NavScheme.FREEFLY)
        stop = threading.Event()

        def run_link() -> None:
            while not stop.is_set():
                link.update(scene, time.monotonic())
                time.sleep(0.1)

        runner = threading.Thread(target=run_link)
        runner.start()
        time.sleep(0.5)
        try:
            result = update_board(self.board.port, BAUD, self.new, lock_path=self.lock_path, log=QUIET)
            updated_at = time.monotonic()
            time.sleep(1.0)
        finally:
            stop.set()
            runner.join()
            link.close()
        self.board.stop()

        self.assertEqual(result.booted_crc, zlib.crc32(self.new))
        self.assertEqual(link.rejected_lines, 0)
        log = read_board_log(self.board.logs())
        after = [frame for frame in log.frames if frame.boot == 1 and frame.time_s > updated_at]
        self.assertTrue(after and arm_shows(after[-1].arms["FR"], [GREEN_40, GREEN_40]), "scene not restored")

    def testSecondFlasherWaitsForTheLock(self):
        with hold_board(self.lock_path):
            with self.assertRaises(TimeoutError):
                with hold_board(self.lock_path, wait_s=0.3):
                    pass


if __name__ == "__main__":
    unittest.main()
