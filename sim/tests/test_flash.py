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

from edu450_lights.board_lock import hold_board  # noqa: E402
from edu450_lights.flash import FRAME_DATA, FlashError, flash_image, update_board  # noqa: E402
from edu450_lights.link import ArmLightLink  # noqa: E402
from edu450_lights.protocol import BAUD  # noqa: E402
from edu450_lights.scenes import ArmStatus, NavScheme, scene_for  # noqa: E402
from test_update import make_images  # noqa: E402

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


class OldFirmwareTest(unittest.TestCase):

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
        self.assertTrue(after and after[-1].arms["FR"] == [GREEN_40, GREEN_40], "scene not restored")

    def testSecondFlasherWaitsForTheLock(self):
        with hold_board(self.lock_path):
            with self.assertRaises(TimeoutError):
                with hold_board(self.lock_path, wait_s=0.3):
                    pass


if __name__ == "__main__":
    unittest.main()
