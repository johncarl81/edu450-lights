"""Firmware update over the board UART: the firmware's receiver (updater.cpp) fed the Pi's frames
(lights_flash.py), on a directory-backed flash, with corruption, lost ACKs, wrong CRCs and power cuts."""

import random
import shutil
import struct
import tempfile
import unittest
import zlib
from pathlib import Path


from board import UPDATE_ABORTED, UPDATE_COMMITTED, UPDATE_RUNNING, UpdaterLibrary, build_host  # noqa: E402

from edu450_lights.flash import (  # noqa: E402
    CHUNK_BYTES,
    FRAME_ABORT,
    FRAME_COMMIT,
    FRAME_DATA,
    IMAGE_MARKER,
    RESIDENT_BYTES,
    encode_frame,
    image_frames,
    load_image,
)

if shutil.which("make") is None or shutil.which("g++") is None:
    raise unittest.SkipTest("the host build needs make and g++")
build_host()

IDLE_TIMEOUT_MS = 10000


def make_images(seed: int = 3) -> tuple[bytes, bytes]:
    """An installed image and an update with the same resident 12 kB (boot2 + OTA stage) and a new app."""
    generator = random.Random(seed)
    resident = bytes(generator.randrange(256) for _ in range(RESIDENT_BYTES))
    old = resident + IMAGE_MARKER + b"2 old" + bytes(generator.randrange(256) for _ in range(30000))
    new = resident + IMAGE_MARKER + b"2 new" + bytes(generator.randrange(256) for _ in range(41000))
    return old, new


class UpdateTestCase(unittest.TestCase):

    def setUp(self):
        self.flash_dir = Path(tempfile.mkdtemp(prefix="lights-flash-"))
        self.old, self.new = make_images()
        (self.flash_dir / "installed.bin").write_bytes(self.old)
        self.board = UpdaterLibrary(self.flash_dir)

    def tearDown(self):
        self.board.close()
        shutil.rmtree(self.flash_dir)

    def send(self, frame_type: int, sequence: int, payload: bytes = b"", now_ms: int = 0) -> list[str]:
        return self.board.receive(encode_frame(frame_type, sequence, payload), now_ms)

    def send_all(self, frames: list, now_ms: int = 0) -> list[str]:
        replies = []
        for frame_type, sequence, payload in frames:
            replies += self.send(frame_type, sequence, payload, now_ms)
        return replies

    def power_cut(self) -> int:
        """The board loses power and boots: the OTA stage runs. Returns the CRC32 of the image it then runs."""
        self.board.close()
        self.board = UpdaterLibrary(self.flash_dir)
        return self.board.boot_flash()

    def installed(self) -> bytes:
        return (self.flash_dir / "installed.bin").read_bytes()


class HappyPathTest(UpdateTestCase):

    def testWholeUpdateIsAckedVerifiedCommittedAndInstalled(self):
        frames = image_frames(self.new)

        replies = self.send_all(frames)
        commit = self.send(FRAME_COMMIT, len(frames))

        self.assertEqual(replies[:-1], [f"ACK {sequence}" for sequence in range(len(frames) - 1)])
        self.assertEqual(replies[-1], f"ACK {len(frames) - 1} crc={zlib.crc32(self.new):08X}")
        self.assertEqual(commit, [f"ACK {len(frames)}"])
        self.assertEqual(self.board.poll(0), UPDATE_COMMITTED)
        self.assertEqual(self.power_cut(), zlib.crc32(self.new))
        self.assertEqual(self.installed(), self.new)

    def testOldImageRunsUntilTheOtaStageHasCopied(self):
        frames = image_frames(self.new)
        self.send_all(frames)
        self.send(FRAME_COMMIT, len(frames))

        self.assertEqual(self.installed(), self.old)

    def testLinkNoiseBetweenFramesIsIgnored(self):
        noise = random.Random(9)
        frames = image_frames(self.new)
        replies = []
        for frame_type, sequence, payload in frames:
            # Scene lines from a link that hasn't paused yet, and random bytes (including stray A5s).
            replies += self.board.receive(b"L 40;C ALL 00FF00*0B\n" + bytes(noise.randrange(256) for _ in range(20)))
            replies += self.send(frame_type, sequence, payload)

        self.assertEqual([reply.split(" ")[0] for reply in replies if not reply.startswith("NAK")],
                         ["ACK"] * len(frames))
        self.assertTrue(replies[-1].endswith(f"crc={zlib.crc32(self.new):08X}"))


class DamagedLinkTest(UpdateTestCase):

    def testCorruptChunkIsRejectedAndTheResendAccepted(self):
        frames = image_frames(self.new)
        self.send_all(frames[:3])
        frame_type, sequence, payload = frames[3]
        corrupted = bytearray(encode_frame(frame_type, sequence, payload))
        corrupted[100] ^= 0x10

        self.assertEqual(self.board.receive(bytes(corrupted)), ["NAK 3 crc"])
        self.assertEqual(self.send(frame_type, sequence, payload), ["ACK 3"])
        self.assertTrue(self.send_all(frames[4:])[-1].endswith(f"crc={zlib.crc32(self.new):08X}"))

    def testLostAckResendIsAckedAgainAndNotWrittenTwice(self):
        frames = image_frames(self.new)
        self.send_all(frames[:5])

        self.assertEqual(self.send(*frames[4]), ["ACK 4"])
        self.assertEqual(self.send_all(frames[5:])[-1], f"ACK {len(frames) - 1} crc={zlib.crc32(self.new):08X}")
        self.assertEqual((self.flash_dir / "staged.bin").stat().st_size, len(self.new))

    def testSkippedFrameIsRejected(self):
        frames = image_frames(self.new)
        self.send_all(frames[:3])

        self.assertEqual(self.send(*frames[4]), ["NAK 3 sequence"])

    def testLostBytesThenResendAfterAPauseIsAccepted(self):
        frames = image_frames(self.new)
        self.send_all(frames[:2])
        whole = encode_frame(*frames[2])

        replies = self.board.receive(whole[:400], now_ms=0) + self.board.receive(whole, now_ms=2000)

        self.assertEqual(replies, ["ACK 2"])

    def testLostBytesWithoutAPauseCostOneNak(self):
        frames = image_frames(self.new)
        self.send_all(frames[:2])
        whole = encode_frame(*frames[2])

        replies = self.board.receive(whole[:400] + whole) + self.board.receive(whole)

        self.assertEqual(replies, ["NAK 2 crc", "ACK 2"])

    def testOversizeLengthIsSkipped(self):
        bogus = b"\xa5\x5a" + struct.pack("<BHH", FRAME_DATA, 1, 60000)

        self.assertEqual(self.board.receive(bogus + encode_frame(*image_frames(self.new)[0])), ["ACK 0"])

    def testDataBeforeBeginIsRefused(self):
        self.assertEqual(self.send(FRAME_DATA, 1, struct.pack("<I", 0) + self.new[:CHUNK_BYTES]), ["NAK 0 no session"])


class WrongImageTest(UpdateTestCase):

    def testWrongWholeImageCrcIsNeverCommitted(self):
        frames = image_frames(self.new)
        frames[0] = (frames[0][0], 0, struct.pack("<II", len(self.new), zlib.crc32(self.new) ^ 1))

        replies = self.send_all(frames)
        commit = self.send(FRAME_COMMIT, len(frames))

        self.assertEqual(replies[-1], f"NAK {len(frames) - 1} image crc")
        self.assertEqual(commit, [f"NAK {len(frames) - 1} sequence"])
        self.assertEqual(self.power_cut(), zlib.crc32(self.old))

    def testCommitWithoutEndIsRefused(self):
        frames = image_frames(self.new)
        self.send_all(frames[:-1])

        self.assertEqual(self.send(FRAME_COMMIT, len(frames) - 1), [f"NAK {len(frames) - 1} unverified"])

    def testDifferentResidentStageIsRefused(self):
        changed = bytearray(self.new)
        changed[0x200] ^= 0xFF
        frames = image_frames(bytes(changed))

        replies = self.send_all(frames[:2])

        self.assertEqual(replies, ["ACK 0", "NAK 1 resident"])

    def testImageNoBiggerThanTheResidentStageIsRefused(self):
        self.assertEqual(self.send(*image_frames(self.new[:RESIDENT_BYTES])[0]), ["NAK 0 length"])

    def testImageTooBigForStagingIsRefused(self):
        self.assertEqual(self.send(*image_frames(self.new + bytes(600 * 1024))[0]), ["NAK 0 length"])


class PowerCutTest(UpdateTestCase):

    def testPowerCutMidTransferKeepsTheOldFirmware(self):
        frames = image_frames(self.new)
        self.send_all(frames[:20])

        self.assertEqual(self.power_cut(), zlib.crc32(self.old))
        self.assertEqual(self.installed(), self.old)
        self.assertLess((self.flash_dir / "staged.bin").stat().st_size, len(self.new))

    def testUpdateAfterAPowerCutStartsOverAndSucceeds(self):
        frames = image_frames(self.new)
        self.send_all(frames[:20])
        self.power_cut()

        self.send_all(frames)
        self.send(FRAME_COMMIT, len(frames))

        self.assertEqual(self.power_cut(), zlib.crc32(self.new))

    def testPowerCutAfterCommitStillInstalls(self):
        frames = image_frames(self.new)
        self.send_all(frames)
        self.send(FRAME_COMMIT, len(frames))

        self.assertTrue((self.flash_dir / "ota.cmd").exists())
        self.assertEqual(self.power_cut(), zlib.crc32(self.new))
        self.assertFalse((self.flash_dir / "ota.cmd").exists())

    def testSilentPiTimesOutAndDiscardsTheStaging(self):
        frames = image_frames(self.new)
        self.send_all(frames[:10], now_ms=1000)

        self.assertEqual(self.board.poll(1000 + IDLE_TIMEOUT_MS), UPDATE_RUNNING)
        self.assertEqual(self.board.poll(1001 + IDLE_TIMEOUT_MS), UPDATE_ABORTED)
        self.assertFalse((self.flash_dir / "staged.bin").exists())

    def testAbortDiscards(self):
        frames = image_frames(self.new)
        self.send_all(frames[:10])

        self.assertEqual(self.send(FRAME_ABORT, 10), ["ACK 10"])
        self.assertEqual(self.board.poll(0), UPDATE_ABORTED)
        self.assertEqual(self.power_cut(), zlib.crc32(self.old))


class ImageFileTest(unittest.TestCase):

    def testUf2LoadsAsTheFlashImage(self):
        _, image = make_images()
        blocks = []
        for number, offset in enumerate(range(0, len(image), 256)):
            payload = image[offset:offset + 256].ljust(476, b"\x00")
            blocks.append(struct.pack("<IIIIIIII", 0x0A324655, 0x9E5D5157, 0x2000, 0x10000000 + offset,
                                      min(256, len(image) - offset), number, 0, 0xE48BFF56)
                          + payload + struct.pack("<I", 0x0AB16F30))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "firmware.uf2"
            path.write_bytes(b"".join(blocks))

            self.assertEqual(load_image(path), image)


if __name__ == "__main__":
    unittest.main()
