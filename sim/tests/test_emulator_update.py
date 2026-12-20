"""A firmware update of the real RP2040 binary in rp2040js, driven by the real edu450-lights flash, through LittleFS staging,
the Arduino-Pico OTA stage and the reboots, on a modelled W25Q flash (firmware/emu/). About
3 minutes per test; needs a PlatformIO build and `npm install` in emu/ (see the README), otherwise it skips.

The update image is the build itself with one character of its build timestamp changed: a valid lights image
with the same resident 12 kB and a different CRC32."""

import shutil
import tempfile
import unittest
import zlib
from pathlib import Path

import pytest

from emulator import FIRMWARE_UF2, EmulatedBoardPort, emulator_available  # noqa: E402

from edu450_lights.flash import flash_image  # noqa: E402

if not emulator_available():
    raise unittest.SkipTest("needs node, emu/node_modules (npm install) and .pio/build/lights_board/firmware.uf2")

# The emulator runs about 16 times slower than real time.
TIMEOUT_SCALE = 40
BUILD_STAMP = b"EDU450-LIGHTS fw=2 built "
STAMP_LENGTH = len("Dec  6 2026 12:58:34")
# Boot 1 is the power-up; COMMIT reboots into boot 2, in which the OTA stage copies the image.
COPY_BOOT = 2


def images() -> tuple[bytes, bytes]:
    installed = FIRMWARE_UF2.with_suffix(".bin").read_bytes()
    last_digit = installed.index(BUILD_STAMP) + len(BUILD_STAMP) + STAMP_LENGTH - 1
    changed = b"0" if installed[last_digit:last_digit + 1] != b"0" else b"1"
    return installed, installed[:last_digit] + changed + installed[last_digit + 1:]


@pytest.mark.slow
class EmulatedUpdateTest(unittest.TestCase):

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="lights-emu-update-"))
        self.installed, self.update = images()

    def tearDown(self):
        shutil.rmtree(self.work)

    def flash(self, power_cut=None) -> tuple:
        port = EmulatedBoardPort(FIRMWARE_UF2, self.work / "flash.bin", power_cut)
        try:
            result = flash_image(port, self.update, log=lambda text: None, timeout_scale=TIMEOUT_SCALE)
        finally:
            summary = port.close()
        stats = dict(field.split("=") for field in summary.split() if "=" in field)
        return result, stats, (self.work / "flash.bin").read_bytes()

    def testUpdateIsStagedCopiedByTheOtaStageAndBooted(self):
        result, stats, flash = self.flash()

        self.assertEqual(result.booted_crc, zlib.crc32(self.update))
        self.assertEqual(flash[:len(self.update)], self.update)
        self.assertEqual(stats["boots"], "3")

    def testPowerCutDuringTheOtaCopyIsFinishedOnTheNextBoot(self):
        result, stats, flash = self.flash(power_cut=(COPY_BOOT, 1))

        self.assertEqual(stats["power_cuts"], "1")
        self.assertEqual(stats["boots"], "4")
        self.assertEqual(result.booted_crc, zlib.crc32(self.update))
        self.assertEqual(flash[:len(self.update)], self.update)


if __name__ == "__main__":
    unittest.main()
