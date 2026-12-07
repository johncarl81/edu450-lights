"""The lights board firmware's renderer core (firmware), built for the PC and driven on a
virtual clock. Every check reads the colours back out of the PIO bitstream with the ProfiLED decoder."""

import random
import shutil
import unittest


from board import RendererLibrary, build_host  # noqa: E402
from profiled_decoder import ARMS, BoardDecoder, pio_pin_states  # noqa: E402
from reference import ReferenceBoard, colors_match, with_checksum  # noqa: E402

from edu450_lights.scenes import ArmStatus, NavScheme, scene_for  # noqa: E402

if shutil.which("make") is None or shutil.which("g++") is None:
    raise unittest.SkipTest("the host build needs make and g++")
build_host()

OFF = (0, 0, 0)
FULL_RED = (255, 0, 0)
FULL_GREEN = (0, 255, 0)
FULL_WHITE = (255, 255, 255)


def arm_bits(words: list[int], arm_index: int) -> list[int]:
    """The data bits one arm's LEDs clock in, in order."""
    return [data >> arm_index & 1 for clock, data in pio_pin_states(words) if clock]


class RendererTestCase(unittest.TestCase):

    def setUp(self):
        self.board = RendererLibrary()

    def tearDown(self):
        self.board.close()

    def send(self, line: str, now_ms: int = 0) -> str:
        return self.board.send_line(line, now_ms)


class FrameFormatTest(RendererTestCase):

    def testLedFrameIsStartBitThenBlueRedGreen(self):
        self.send("L 100;C FR 123456")

        bits = arm_bits(self.board.encode_frame(0), arm_index=ARMS.index("FR"))

        first_led = int("".join(map(str, bits[:25])), 2)
        self.assertEqual(first_led, 1 << 24 | 0x56 << 16 | 0x12 << 8 | 0x34)

    def testTwoEndFramesFollowTheLeds(self):
        self.send("L 100;C ALL FFFFFF")

        bits = arm_bits(self.board.encode_frame(0), arm_index=2)

        self.assertGreaterEqual(len(bits), 25 * 4)
        self.assertEqual(bits[50:], [0] * (len(bits) - 50))
        self.assertEqual(bits[0], 1)
        self.assertEqual(bits[25], 1)

    def testClockIdlesLowWithDataLow(self):
        self.send("L 100;C ALL FFFFFF")

        states = pio_pin_states(self.board.encode_frame(0))

        self.assertEqual(states[-1], (0, 0))

    def testEachArmHasItsOwnDataLine(self):
        self.send("L 100;C FR FF0000;C FL 00FF00;C BL 0000FF;C BR FFFFFF")

        colors = self.board.colors(0)

        self.assertEqual(colors, {"FR": [FULL_RED] * 2, "FL": [FULL_GREEN] * 2, "BL": [(0, 0, 255)] * 2,
                                  "BR": [FULL_WHITE] * 2})

    def testSingleDaisyChainOnOnePort(self):
        self.send("L 100;N FR 8;N FL 0;N BL 0;N BR 0;C FR7 00FF00;C FR0 FF0000")

        colors = self.board.colors(0)

        self.assertEqual(colors["FR"], [FULL_RED] + [OFF] * 6 + [FULL_GREEN])
        # N 0 drops FL's two LEDs: the first frame sends them dark, later frames leave the port idle.
        self.assertEqual(colors["FL"], [OFF, OFF])
        self.assertEqual(self.board.colors(1)["FL"], [])


class ArmMappingTest(RendererTestCase):
    """The board mounts rotated 180° in the frame (USB-C and J3/J4 forward), so each port drives the diagonally
    opposite arm. The protocol's arm names are physical; this pins which GPIO (and port) carries each."""

    PHYSICAL_ARM_ON_GPIO = {26: "BL", 27: "BR", 28: "FR", 29: "FL"}   # J5, J6, J7, J8
    COLOUR_OF_ARM = {"FR": 0x11, "FL": 0x22, "BL": 0x33, "BR": 0x44}

    def testEachPhysicalArmIsOnItsGpio(self):
        self.send("L 100;" + ";".join(f"C {arm} {value:02X}0000" for arm, value in self.COLOUR_OF_ARM.items()))
        words = self.board.encode_frame(0)

        for gpio, arm in self.PHYSICAL_ARM_ON_GPIO.items():
            bits = arm_bits(words, arm_index=gpio - 26)
            first_led = int("".join(map(str, bits[:25])), 2)
            red = first_led >> 8 & 0xFF
            self.assertEqual(red, self.COLOUR_OF_ARM[arm], f"GP{gpio} should carry {arm}")

    def testDecoderNamesMatchTheGpioOrder(self):
        self.assertEqual(ARMS, tuple(self.PHYSICAL_ARM_ON_GPIO[gpio] for gpio in sorted(self.PHYSICAL_ARM_ON_GPIO)))


class DarkFrameTest(RendererTestCase):

    def testDarkFrameTurnsOffEveryLedAnArmCanHave(self):
        colors = self.board.dark_frame_colors()

        self.assertEqual(colors, {arm: [OFF] * 16 for arm in ARMS})

    def testShrinkingNSendsTheDroppedLedsDarkOnce(self):
        self.send("L 100;N FR 8;C FR FFFFFF")
        self.board.encode_frame(0)

        self.send("N FR 2", 1)

        self.assertEqual(self.board.colors(2)["FR"], [FULL_WHITE] * 2 + [OFF] * 6)
        self.assertEqual(self.board.colors(3)["FR"], [FULL_WHITE] * 2)


class PatternTest(RendererTestCase):

    def testTimingCarriesOnPastThe32BitMillisecondWrap(self):
        # 2^32 ms is 49.7 days. A 32-bit clock would restart the 2 s strobe there: 2^32 mod 2000 = 1296.
        wrap_ms = 1 << 32
        cycle_start = wrap_ms + (2000 - wrap_ms % 2000)
        self.send("L 100;K FR FFFFFF 40 1960", wrap_ms - 5000)

        self.assertEqual(self.board.colors(cycle_start + 10)["FR"][0], FULL_WHITE)
        self.assertEqual(self.board.colors(cycle_start + 100)["FR"][0], OFF)
        self.assertEqual(self.send("?", wrap_ms + 3000).split(" ")[5], f"up={(wrap_ms + 3000) // 1000}")


    def testBootStateIsDark(self):
        self.assertEqual(self.board.colors(0), {arm: [OFF, OFF] for arm in ARMS})

    def testDefaultBrightnessIsThirtyPercent(self):
        self.send("C FR0 FF0000")

        self.assertEqual(self.board.colors(0)["FR"][0], (77, 0, 0))

    def testBrightnessScalesEveryLed(self):
        self.send("L 40;C ALL FFFFFF")

        self.assertEqual(self.board.colors(0)["BL"], [(102, 102, 102)] * 2)

    def testBlinkOnOffAndPhase(self):
        self.send("L 100;K FR FFFFFF 40 1960 100 00FF00")

        self.assertEqual(self.board.colors(99)["FR"][0], FULL_GREEN)
        self.assertEqual(self.board.colors(100)["FR"][0], FULL_WHITE)
        self.assertEqual(self.board.colors(139)["FR"][0], FULL_WHITE)
        self.assertEqual(self.board.colors(140)["FR"][0], FULL_GREEN)
        self.assertEqual(self.board.colors(2100)["FR"][0], FULL_WHITE)

    def testBlinkTimesFromTheBoardClockSoResendingIsIdempotent(self):
        self.send("L 100;K ALL FF0000 500 500", 0)
        before = self.board.colors(1700)

        self.send("L 100;K ALL FF0000 500 500", 1600)

        self.assertEqual(self.board.colors(1700), before)

    def testBreatheRunsFromMinimumToFull(self):
        self.send("L 100;F ALL 0000FF 2000 10")

        self.assertEqual(self.board.colors(0)["FL"][0], (0, 0, 26))
        self.assertEqual(self.board.colors(1000)["FL"][0], (0, 0, 255))
        self.assertEqual(self.board.colors(2000)["FL"][0], (0, 0, 26))

    def testChaseOnAllRotatesFrontRightBackRightBackLeftFrontLeft(self):
        self.send("L 100;R ALL 00FF00 100")
        lit_order = []
        for step in range(4):
            colors = self.board.colors(step * 100)
            lit_order += [arm for arm in ARMS if colors[arm] == [FULL_GREEN] * 2]

        self.assertEqual(lit_order, ["FR", "BR", "BL", "FL"])

    def testChaseAlongOneArm(self):
        self.send("L 100;N BL 4;R BL FF0000 50 2")

        lit = [[led == FULL_RED for led in self.board.colors(step * 50)["BL"]] for step in range(4)]
        self.assertEqual(lit, [[True, False, False, True], [True, True, False, False],
                               [False, True, True, False], [False, False, True, True]])

    def testLaterCommandReplacesTheLedsPattern(self):
        self.send("L 100;K ALL FF0000 100 100;C BR1 00FF00")

        self.assertEqual(self.board.colors(150)["BR"], [OFF, FULL_GREEN])

    def testOffCommand(self):
        self.send("L 100;C ALL FFFFFF;X FL")

        self.assertEqual(self.board.colors(0)["FL"], [OFF, OFF])
        self.assertEqual(self.board.colors(0)["FR"], [FULL_WHITE] * 2)


class ParserTest(RendererTestCase):

    def testCarriageReturnAfterAFullLengthLineIsAccepted(self):
        body = "C FR" + " " * (247 - len("C FR FF0000")) + " FF0000"
        line = with_checksum(body)

        self.assertEqual(len(line), 250)
        self.assertEqual(self.board.receive(line.encode() + b"\r\n", 0), "OK")
        self.assertEqual(self.board.receive(line.encode() + b"X\n", 0), "ERR 6 line too long")

    def testLineWithNoCommandIsRejected(self):
        self.assertEqual(self.board.receive(b"*00\n", 0), "ERR 10 no command")
        self.assertEqual(self.board.receive(with_checksum(";;;").encode() + b"\n", 0), "ERR 10 no command")
        self.assertEqual(self.board.status_color(1500), (0, 0, 12), "a rejected line is not a first command")

    def testEveryLineGetsOneReply(self):
        self.assertEqual(self.send("C ALL FF0000"), "OK")
        self.assertEqual(self.send("Z ALL"), "ERR 1 unknown command")
        self.assertEqual(self.send("C UP FF0000"), "ERR 2 bad target")
        self.assertEqual(self.send("C ALL FF00"), "ERR 3 bad colour")
        self.assertEqual(self.send("L 101"), "ERR 4 bad number")
        self.assertEqual(self.send("C ALL"), "ERR 5 wrong argument count")
        self.assertEqual(self.send("C ALL " + "F" * 250), "ERR 6 line too long")
        self.assertEqual(self.board.receive(b"C ALL \xff\x00FF0000\n", 0), "ERR 7 bad character")

    def testRejectedLineChangesNothing(self):
        self.send("L 100;C ALL 00FF00")

        self.assertTrue(self.send("C FR FF0000;C XX 0000FF").startswith("ERR 2"))

        self.assertEqual(self.board.colors(0)["FR"], [FULL_GREEN] * 2)

    def testLowerCaseAndCarriageReturnAccepted(self):
        self.assertEqual(self.board.receive(with_checksum("l 100; c fr ff0000").encode() + b"\r\n", 0), "OK")
        self.assertEqual(self.board.colors(0)["FR"], [FULL_RED] * 2)

    def testStatusQuery(self):
        self.board.set_power_good(True)
        self.send("L 40;CLK 250")

        self.assertEqual(self.send("?", 12345), "OK fw=2 L=40 clk=250 pg=1 up=12 img=00000000")

    def testBlankLinesGetNoReply(self):
        self.assertEqual(self.board.receive(b"\n  \n", 0), "")

    def testRandomGarbageNeverChangesTheScene(self):
        self.send("L 100;C FR 00FF00;K BL FF0000 100 100")
        expected = self.board.colors(50)
        noise = random.Random(14)
        for _ in range(200):
            junk = bytes(noise.randrange(256) for _ in range(noise.randrange(1, 300)))
            # Garbage that happens to spell a valid command is not garbage; the sim avoids letters for that.
            junk = bytes(byte for byte in junk if not 0x41 <= byte <= 0x7A or byte in b"XYZ")
            self.board.receive(junk + b"\n", 50)

        self.assertEqual(self.board.colors(50), expected)

    def testLineSplitAcrossReadsIsAssembled(self):
        line = with_checksum("L 100;C FL 0000FF").encode()
        self.board.receive(line[:9], 0)

        self.assertEqual(self.board.receive(line[9:] + b"\n", 1), "OK")
        self.assertEqual(self.board.colors(2)["FL"], [(0, 0, 255)] * 2)


class ChecksumTest(RendererTestCase):

    def testMissingChecksumRejected(self):
        self.assertEqual(self.board.receive(b"C ALL FF0000\n", 0), "ERR 9 missing checksum")

    def testWrongChecksumRejected(self):
        self.assertEqual(self.board.receive(b"C ALL FF0000*00\n", 0), "ERR 8 bad checksum")
        self.assertEqual(self.board.receive(b"C ALL FF0000*\n", 0), "ERR 8 bad checksum")
        self.assertEqual(self.board.receive(b"C ALL FF0000*4G\n", 0), "ERR 8 bad checksum")

    def testLowerCaseHexAndTrailingCarriageReturnAccepted(self):
        line = with_checksum("C ALL FF0000")

        self.assertEqual(self.board.receive(line[:-2].encode() + line[-2:].lower().encode() + b"\r\n", 0), "OK")

    def testEverySingleBitFlipOfASceneIsRejectedOrHarmless(self):
        """XOR catches every single-bit error. The only flips that get through turn a hex letter of the checksum
        into its other case, which the board reads as the same digit: the same line, so the same scene."""
        ready = scene_for(ArmStatus.READY, NavScheme.FREEFLY).line(100)
        line = with_checksum(scene_for(ArmStatus.ARMED, NavScheme.FREEFLY).line(100)).encode()
        accepted = []
        for index in range(len(line)):
            for bit in range(8):
                self.send(ready, 0)
                shown = self.board.colors(0)
                corrupted = bytearray(line)
                corrupted[index] ^= 1 << bit
                replies = [self.board.receive(part + b"\n", 0) for part in bytes(corrupted).split(b"\n")]
                if all(reply.startswith("ERR") or reply == "" for reply in replies):
                    self.assertEqual(self.board.colors(0), shown, (index, bit))
                else:
                    accepted.append(bytes(corrupted))

        self.assertTrue(all(flipped.upper() == line.upper() for flipped in accepted), accepted)
        self.assertLessEqual(len(accepted), 2)

    def testLenientBuildTakesBareLines(self):
        lenient = RendererLibrary(require_checksum=False)
        try:
            self.assertEqual(lenient.receive(b"L 100;C ALL FF0000\n", 0), "OK")
            self.assertEqual(lenient.receive(b"C ALL 00FF00*00\n", 0), "ERR 8 bad checksum")
            self.assertEqual(lenient.colors(0)["FR"], [FULL_RED] * 2)
        finally:
            lenient.close()


class RefreshTest(RendererTestCase):

    def testStaticSceneRefreshesOnceASecond(self):
        self.send("C ALL FF0000")
        self.board.encode_frame(0)

        self.assertFalse(self.board.frame_due(999))
        self.assertTrue(self.board.frame_due(1000))

    def testAnimationRefreshesAtOneHundredHertz(self):
        self.send("K ALL FF0000 100 100")
        self.board.encode_frame(0)

        self.assertFalse(self.board.frame_due(9))
        self.assertTrue(self.board.frame_due(10))

    def testNewCommandDrawsImmediately(self):
        self.board.encode_frame(0)

        self.send("C ALL FF0000", 1)

        self.assertTrue(self.board.frame_due(1))


class StatusLedTest(RendererTestCase):

    def testSlowBlueBreathBeforeFirstCommand(self):
        self.assertEqual(self.board.status_color(0), OFF)
        self.assertEqual(self.board.status_color(1500), (0, 0, 12))

    def testGreenHeartbeatAfterFirstCommand(self):
        self.send("C ALL FF0000", 0)

        self.assertEqual(self.board.status_color(1010), (0, 10, 0))
        self.assertEqual(self.board.status_color(1500), OFF)

    def testFlashesRedOnRejectedLine(self):
        self.send("C ALL FF0000", 0)
        self.send("BOGUS", 500)

        self.assertEqual(self.board.status_color(510), (40, 0, 0))


class ReferenceAgreementTest(RendererTestCase):
    """The firmware and the README's protocol, written twice independently, agree on random command lines."""

    def testRandomScenesMatchTheReferenceModel(self):
        generator = random.Random(6)
        targets = ["ALL"] + list(ARMS) + [f"{arm}{led}" for arm in ARMS for led in range(3)]
        reference = ReferenceBoard()
        for scene in range(150):
            commands = []
            for _ in range(generator.randrange(1, 6)):
                target = generator.choice(targets)
                color = f"{generator.randrange(1 << 24):06X}"
                commands.append(generator.choice([
                    f"C {target} {color}",
                    f"K {target} {color} {generator.randrange(0, 500)} {generator.randrange(1, 500)} "
                    f"{generator.randrange(0, 900)} {generator.randrange(1 << 24):06X}",
                    f"F {target} {color} {generator.randrange(50, 4000)} {generator.randrange(0, 101)}",
                    f"R {target} {color} {generator.randrange(10, 300)} {generator.randrange(1, 4)}",
                    f"X {target}",
                    f"L {generator.randrange(0, 101)}",
                    f"N {generator.choice(ARMS)} {generator.randrange(0, 5)}",
                    f"C {target} {color[:5]}",
                ]))
            line = with_checksum(";".join(commands))
            if scene % 10 == 7:
                line = line[:-1] + ("0" if line[-1] != "0" else "1")
            elif scene % 10 == 9:
                line = line[:line.rindex("*")]
            now_ms = scene * 777

            self.assertEqual(self.board.receive(line.encode() + b"\n", now_ms).split(" ")[:2],
                             reference.receive_line(line.encode()).split(" "), line)
            for sample_ms in (now_ms, now_ms + 13, now_ms + 401):
                self.assertTrue(colors_match(self.board.colors(sample_ms), reference.colors(sample_ms)),
                                f"{line} at {sample_ms} ms")


class PiScenesTest(RendererTestCase):
    """Every scene the Pi can send is accepted and drawn as the reference model says."""

    def testEveryPiSceneIsAcceptedAndDrawnExactly(self):
        for scheme in NavScheme:
            for status in ArmStatus:
                line = scene_for(status, scheme).line(40)
                reference = ReferenceBoard()

                self.assertEqual(self.send(line, 0), "OK", line)
                reference.receive_line(with_checksum(line).encode())
                decoder = BoardDecoder()
                for now_ms in range(0, 4000, 10):
                    decoder.feed_words(self.board.encode_frame(now_ms))
                    self.assertTrue(colors_match(decoder.colors(), reference.colors(now_ms)),
                                    f"{scheme} {status} at {now_ms} ms")

    def testArmedFreeflyIsOrientationWithWhiteStrobeOutboard(self):
        self.send(scene_for(ArmStatus.ARMED, NavScheme.FREEFLY).line(100))

        steady = self.board.colors(1000)
        flash = self.board.colors(2010)

        self.assertEqual(steady, {"FR": [FULL_GREEN] * 2, "FL": [FULL_GREEN] * 2, "BL": [FULL_RED] * 2,
                                  "BR": [FULL_RED] * 2})
        self.assertEqual(flash, {"FR": [FULL_GREEN, FULL_WHITE], "FL": [FULL_GREEN, FULL_WHITE],
                                 "BL": [FULL_RED, FULL_WHITE], "BR": [FULL_RED, FULL_WHITE]})


if __name__ == "__main__":
    unittest.main()
