"""The Pi's ArmLightLink talking to the firmware's renderer over a pseudo-terminal, in real time, with the
arms decoded from the bitstream. About 10 s. The full scripted flight is test_scenario.py."""

import shutil
import tempfile
import time
import unittest
from pathlib import Path


from board import HostBoard, build_host, read_board_log  # noqa: E402
from profiled_decoder import arm_dark, arm_shows  # noqa: E402
from scenario import check_exact  # noqa: E402

from edu450_lights.link import REFRESH_INTERVAL_S, ArmLightLink  # noqa: E402
from edu450_lights.scenes import ArmStatus, NavScheme, scene_for  # noqa: E402

if shutil.which("make") is None or shutil.which("g++") is None:
    raise unittest.SkipTest("the host build needs make and g++")
build_host()

TICK_S = 0.05
GREEN_40 = (0, 102, 0)
RED_40 = (102, 0, 0)
WHITE_40 = (102, 102, 102)


class EndToEndTest(unittest.TestCase):

    def setUp(self):
        self.log_dir = Path(tempfile.mkdtemp(prefix="lights-e2e-"))
        self.board = HostBoard(self.log_dir)
        self.board.start()
        self.link = ArmLightLink(self.board.port, 40)

    def tearDown(self):
        self.link.close()
        self.board.close()
        shutil.rmtree(self.log_dir)

    def run_pi(self, status: ArmStatus, seconds: float) -> None:
        scene = scene_for(status, NavScheme.FREEFLY)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.link.update(scene, time.monotonic())
            time.sleep(TICK_S)

    def log(self):
        return read_board_log(self.board.logs())

    def testArmedSceneDrawnExactlyWithStrobe(self):
        self.run_pi(ArmStatus.ARMED, 2.2)
        self.board.stop()

        frames = self.log().frames
        self.assertTrue(check_exact(self.board.logs())["ok"])
        lit = frames[-1].arms
        self.assertEqual([lit[arm][0] for arm in ("FR", "FL", "BL", "BR")], [GREEN_40, GREEN_40, RED_40, RED_40])
        self.assertTrue(any(frame.arms["BL"][1] == WHITE_40 for frame in frames), "no strobe flash seen")
        self.assertEqual(self.link.rejected_lines, 0)

    def testSilentPiLeavesLastSceneRunning(self):
        self.run_pi(ArmStatus.BATTERY_LOW, 0.3)
        silent_from = time.monotonic()

        time.sleep(1.5)
        self.board.stop()

        log = self.log()
        silent_frames = [frame for frame in log.frames if frame.time_s > silent_from + 0.05]
        self.assertGreater(len(silent_frames), 120)
        self.assertEqual({frame.arms["FR"][1] for frame in silent_frames}, {(102, 64, 0), GREEN_40})
        self.assertTrue(check_exact(self.board.logs())["ok"])

    def testNoiseIsRejectedAndChangesNothing(self):
        self.run_pi(ArmStatus.READY, 0.3)

        self.board.inject(b"\x13\x37garbage\xff\n")
        self.board.inject(b"C ALL 0000FF;C NOPE 123456\n")
        self.run_pi(ArmStatus.READY, 0.3)
        self.board.stop()

        log = self.log()
        self.assertEqual([reply.split(" ")[0] for _, _, reply in log.replies], ["OK", "ERR", "ERR"])
        self.assertTrue(arm_shows(log.frames[-1].arms["FL"], [GREEN_40, GREEN_40]), log.frames[-1].arms["FL"])
        self.assertTrue(check_exact(self.board.logs())["ok"])

    def testRebootedBoardIsDarkUntilThePisNextRefresh(self):
        self.run_pi(ArmStatus.READY, 0.3)

        self.board.reboot()
        rebooted_at = time.monotonic()
        self.run_pi(ArmStatus.READY, REFRESH_INTERVAL_S + 0.3)
        self.board.stop()

        log = self.log()
        after = [frame for frame in log.frames if frame.boot == 1]
        self.assertTrue(all(arm_dark(leds) for leds in after[0].arms.values()))
        restored = next(frame for frame in after if arm_shows(frame.arms["FR"], [GREEN_40, GREEN_40]))
        self.assertLessEqual(restored.time_s - rebooted_at, REFRESH_INTERVAL_S + 0.1)
        self.assertTrue(check_exact(self.board.logs())["ok"])


if __name__ == "__main__":
    unittest.main()
