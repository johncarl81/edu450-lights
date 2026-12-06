"""The real RP2040 firmware binary (firmware.uf2) in the rp2040js emulator: UART in, arm clock/data and status LED
pins out, decoded and checked against the protocol reference. About 40 s; needs a PlatformIO build and
`npm install` in firmware/emu (see the README), otherwise it skips."""

import math
import unittest

import pytest


from emulator import emulator_available, run_emulator  # noqa: E402
from reference import ReferenceBoard, colors_match, with_checksum  # noqa: E402

from edu450_lights.scenes import ArmStatus, NavScheme, scene_for  # noqa: E402

if not emulator_available():
    raise unittest.SkipTest("needs node, emu/node_modules (npm install) and .pio/build/lights_board/firmware.uf2")

UART_BYTE_MS = 10 / 115200 * 1000
ARMED = with_checksum(scene_for(ArmStatus.ARMED, NavScheme.FREEFLY).line(40)).encode()
BATTERY_LOW = with_checksum(scene_for(ArmStatus.BATTERY_LOW, NavScheme.FREEFLY).line(40)).encode()
SENDS = [
    (500.0, ARMED),
    (1100.0, b"\xff\x13noise\x00 C ALL 0000FF"),
    (1200.0, with_checksum("?").encode()),
    (2200.0, BATTERY_LOW),
    (2600.0, with_checksum("CLK 250").encode()),
]
DURATION_MS = 3000


@pytest.mark.slow
class EmulatedFirmwareTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.output = run_emulator(DURATION_MS, SENDS)
        cls.frames = cls.output["decoded"]

    def testRepliesToEveryLine(self):
        replies = self.output["replies"].splitlines()

        self.assertEqual(replies[0], "OK")
        self.assertTrue(replies[1].startswith("ERR 7"), replies)
        self.assertRegex(replies[2], r"^OK fw=2 L=40 clk=400 pg=\d up=1 img=[0-9A-F]{8}$")
        self.assertEqual(replies[3:], ["OK", "OK"])

    def testArmsDarkUntilFirstCommand(self):
        before = [frame for frame in self.frames if frame.start_ms < SENDS[0][0]]

        self.assertTrue(before)
        self.assertTrue(all(leds == [(0, 0, 0)] * 2 for frame in before for leds in frame.arms.values()))

    def testEveryFrameIsWhatTheProtocolSays(self):
        reference = ReferenceBoard()
        pending = [(at_ms + (len(line) + 1) * UART_BYTE_MS, line) for at_ms, line in SENDS]
        checked = 0
        for frame in self.frames:
            while pending and pending[0][0] <= frame.start_ms:
                reference.receive_line(pending.pop(0)[1])
            # The frame was encoded at millis() a few microseconds before its first clock edge.
            candidates = [math.floor(frame.start_ms) - lag for lag in range(3)]
            self.assertTrue(any(colors_match(frame.arms, reference.colors(ms)) for ms in candidates),
                            f"frame at {frame.start_ms:.3f} ms: {frame.arms}")
            checked += 1
        self.assertGreater(checked, 100)

    def testStrobeFlashSeenWhileArmed(self):
        # The strobe is lit while the board clock is in [0, 40) ms of each 2 s, so this window holds one flash.
        armed = [frame for frame in self.frames if SENDS[0][0] < frame.start_ms < SENDS[3][0]]

        self.assertTrue(any(frame.arms["FR"][1] == (102, 102, 102) for frame in armed))
        self.assertTrue(all(frame.arms["FR"][0] == (0, 102, 0) for frame in armed))

    def testAnimatedSceneRefreshesAtOneHundredHertz(self):
        armed = [frame.start_ms for frame in self.frames if 600 < frame.start_ms < 1000]

        self.assertAlmostEqual((armed[-1] - armed[0]) / (len(armed) - 1), 10.0, delta=0.3)

    def testClockRateFollowsClkCommand(self):
        before = [frame.bit_ns for frame in self.frames if frame.start_ms < SENDS[4][0]]
        after = [frame.bit_ns for frame in self.frames if frame.start_ms > SENDS[4][0] + 5]

        self.assertTrue(all(abs(bit_ns - 2500) < 25 for bit_ns in before), set(before))
        self.assertTrue(after and all(abs(bit_ns - 4000) < 40 for bit_ns in after), set(after))

    def testStatusLedBreathesBlueThenBlinksGreen(self):
        status = self.output["status"]
        waiting = [entry["rgb"] for entry in status if entry["at_ms"] < SENDS[0][0]]
        commanded = [entry["rgb"] for entry in status if entry["at_ms"] > SENDS[0][0] + 100]

        self.assertTrue(all(red == 0 and green == 0 for red, green, _ in waiting))
        self.assertGreater(max(blue for _, _, blue in waiting), 0)
        self.assertIn([0, 10, 0], commanded)
        self.assertTrue(all(blue == 0 or rgb == [40, 40, 40] for rgb in commanded for blue in [rgb[2]]))


if __name__ == "__main__":
    unittest.main()
