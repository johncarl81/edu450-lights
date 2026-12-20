import unittest

import serial
from pymavlink import mavutil

from edu450_lights.link import (
    REFRESH_INTERVAL_S,
    REOPEN_INTERVAL_S,
    SILENT_AFTER_LINES,
    ArmLightLink,
    check_scenes,
)
from edu450_lights.mavlink_state import (
    COPTER_MODE_GUIDED,
    COPTER_MODE_LAND,
    COPTER_MODE_LOITER,
    COPTER_MODE_BRAKE,
    COPTER_MODE_GUIDED_NOGPS,
    COPTER_MODE_RTL,
    VehicleConfig,
    VehicleState,
)
from edu450_lights.protocol import LINE_MAX_CHARS, with_checksum
from edu450_lights.scenes import ArmStatus, NavScheme, Scene, arm_status_for, scene_for

PORT = "/dev/ttyAMA3"
CONFIG = VehicleConfig(estop_channel=5, battery_low_volts=14.4, battery_arm_volts=14.7)
NOW = 100.0
ARMED_SCENE = scene_for(ArmStatus.ARMED, NavScheme.FREEFLY)
READY_SCENE = scene_for(ArmStatus.READY, NavScheme.FREEFLY)


def sent_line(scene: Scene) -> bytes:
    return with_checksum(scene.line(40)).encode() + b"\n"


class FakeSerial:

    def __init__(self, fail_writes: bool = False, replies: bytes = b""):
        self.written: list[bytes] = []
        self.closed = False
        self.fail_writes = fail_writes
        self.replies = replies

    def write(self, data: bytes) -> int:
        if self.fail_writes:
            raise serial.SerialException("device disconnected")
        self.written.append(data)
        return len(data)

    def read(self, size: int) -> bytes:
        data, self.replies = self.replies[:size], self.replies[size:]
        return data

    def reset_input_buffer(self) -> None:
        self.replies = b""

    def close(self) -> None:
        self.closed = True


class FakeOpener:

    def __init__(self, ports: list):
        self.ports = ports
        self.calls = 0

    def __call__(self, port: str):
        self.calls += 1
        result = self.ports.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def healthy(**fields) -> VehicleState:
    values = dict(last_heartbeat=NOW, gps_fix=True, ekf_ok=True, prearm_ok=True, battery_volts=16.0)
    values.update(fields)
    return VehicleState(**values)


class ArmLightLinkTest(unittest.TestCase):

    def testSendsSceneWithBrightnessOnFirstUpdate(self):
        port = FakeSerial()
        link = ArmLightLink(PORT, 40, FakeOpener([port]))

        link.update(READY_SCENE, 0.0)

        self.assertEqual(port.written, [sent_line(READY_SCENE)])
        self.assertTrue(port.written[0].startswith(b"L 40;C FR0 00FF00;"))

    def testUnchangedSceneRefreshesEveryInterval(self):
        port = FakeSerial()
        link = ArmLightLink(PORT, 40, FakeOpener([port]))
        link.update(READY_SCENE, 0.0)

        link.update(READY_SCENE, REFRESH_INTERVAL_S / 2)
        link.update(READY_SCENE, REFRESH_INTERVAL_S)

        self.assertEqual(port.written, [sent_line(READY_SCENE)] * 2)

    def testChangedSceneSendsImmediately(self):
        port = FakeSerial()
        link = ArmLightLink(PORT, 40, FakeOpener([port]))
        link.update(READY_SCENE, 0.0)

        link.update(ARMED_SCENE, 0.1)

        self.assertEqual(port.written, [sent_line(READY_SCENE), sent_line(ARMED_SCENE)])

    def testMissingDeviceRetriesAfterInterval(self):
        port = FakeSerial()
        opener = FakeOpener([serial.SerialException("no such device"), port])
        link = ArmLightLink(PORT, 40, opener)

        link.update(READY_SCENE, 0.0)
        link.update(READY_SCENE, REOPEN_INTERVAL_S / 2)
        self.assertEqual(opener.calls, 1)
        self.assertFalse(link.connected)

        link.update(READY_SCENE, REOPEN_INTERVAL_S)

        self.assertTrue(link.connected)
        self.assertEqual(port.written, [sent_line(READY_SCENE)])

    def testWriteFailureClosesAndReopens(self):
        broken = FakeSerial(fail_writes=True)
        replacement = FakeSerial()
        link = ArmLightLink(PORT, 40, FakeOpener([broken, replacement]))

        link.update(ARMED_SCENE, 0.0)
        self.assertTrue(broken.closed)
        self.assertFalse(link.connected)

        link.update(ARMED_SCENE, REOPEN_INTERVAL_S)

        self.assertEqual(replacement.written, [sent_line(ARMED_SCENE)])

    def testSilentBoardIsReportedAndClearedByAReply(self):
        port = FakeSerial()
        link = ArmLightLink(PORT, 40, FakeOpener([port]))

        for index in range(SILENT_AFTER_LINES):
            link.update(READY_SCENE, index * REFRESH_INTERVAL_S)
        self.assertTrue(link.board_silent)

        port.replies = b"OK\n"
        link.update(READY_SCENE, SILENT_AFTER_LINES * REFRESH_INTERVAL_S)
        self.assertFalse(link.board_silent)

    def testAnsweringBoardIsNotSilent(self):
        port = FakeSerial()
        link = ArmLightLink(PORT, 40, FakeOpener([port]))

        for index in range(SILENT_AFTER_LINES * 2):
            port.replies = b"OK\n"
            link.update(READY_SCENE, index * REFRESH_INTERVAL_S)

        self.assertFalse(link.board_silent)

    def testOversizeSceneIsSkippedNotRaised(self):
        port = FakeSerial()
        link = ArmLightLink(PORT, 40, FakeOpener([port]))
        huge = Scene(ArmStatus.ARMED, ("C ALL FFFFFF",) * 30)

        link.update(huge, 0.0)

        self.assertEqual(port.written, [])

    def testCheckScenesRejectsOversizeAtStartup(self):
        check_scenes([scene_for(status, NavScheme.AVIATION) for status in ArmStatus], 100)
        with self.assertRaises(ValueError):
            check_scenes([Scene(ArmStatus.ARMED, ("C ALL FFFFFF",) * 30)], 40)

    def testCountsRejectedLines(self):
        port = FakeSerial(replies=b"OK\nERR 3 bad colour\nOK\nERR 1 unk")
        link = ArmLightLink(PORT, 40, FakeOpener([port]))
        link.update(READY_SCENE, 0.0)
        port.replies = b"OK\nERR 3 bad colour\nOK\nERR 1 unk"

        link.update(READY_SCENE, 0.1)

        self.assertEqual(link.rejected_lines, 1)

    def testStaleRepliesDiscardedOnOpen(self):
        port = FakeSerial(replies=b"ERR 7 bad character\n")
        link = ArmLightLink(PORT, 40, FakeOpener([port]))

        link.update(READY_SCENE, 0.0)

        self.assertEqual(link.rejected_lines, 0)


class ArmStatusTest(unittest.TestCase):

    def status(self, state: VehicleState) -> ArmStatus:
        return arm_status_for(state, CONFIG, NOW)

    def testLinkLostOverridesEverything(self):
        self.assertEqual(self.status(healthy(last_heartbeat=NOW - 10, estop=True, failsafe=True)),
                         ArmStatus.LINK_LOST)

    def testEmergencyStopOverridesFailsafe(self):
        self.assertEqual(self.status(healthy(estop=True, failsafe=True, armed=True)), ArmStatus.EMERGENCY_STOP)

    def testFailsafeWithoutLowBatteryIsRedFailsafe(self):
        self.assertEqual(self.status(healthy(failsafe=True, armed=True, mode=COPTER_MODE_RTL)), ArmStatus.FAILSAFE)

    def testBatteryFailsafeAtLowLevelShowsBatteryLow(self):
        state = healthy(failsafe=True, armed=True, mode=COPTER_MODE_RTL,
                        battery_charge_state=mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_LOW)

        self.assertEqual(self.status(state), ArmStatus.BATTERY_LOW)

    def testCubeFailsafeWithLatestVoltageLowIsBatteryLowBeforeSmoothingCatchesUp(self):
        state = healthy(failsafe=True, armed=True, mode=COPTER_MODE_RTL, battery_volts=14.6,
                        battery_latest_volts=13.9)

        self.assertEqual(self.status(state), ArmStatus.BATTERY_LOW)

    def testLatestVoltageDipAloneIsNotBatteryLow(self):
        self.assertEqual(self.status(healthy(armed=True, battery_volts=14.6, battery_latest_volts=13.9)),
                         ArmStatus.ARMED)

    def testBatteryCriticalIsRedFailsafe(self):
        state = healthy(failsafe=True, armed=True,
                        battery_charge_state=mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_CRITICAL)

        self.assertEqual(self.status(state), ArmStatus.FAILSAFE)

    def testLowVoltageAloneIsBatteryLow(self):
        self.assertEqual(self.status(healthy(armed=True, battery_volts=14.2)), ArmStatus.BATTERY_LOW)

    def testArmedWithoutNavigationWarns(self):
        self.assertEqual(self.status(healthy(armed=True, ekf_ok=False)), ArmStatus.NAVIGATION_BAD)
        self.assertEqual(self.status(healthy(armed=True, gps_fix=False)), ArmStatus.NAVIGATION_BAD)

    def testModes(self):
        self.assertEqual(self.status(healthy(armed=True, mode=COPTER_MODE_LOITER)), ArmStatus.ARMED)
        self.assertEqual(self.status(healthy(armed=True, mode=COPTER_MODE_GUIDED)), ArmStatus.AUTONOMOUS)
        self.assertEqual(self.status(healthy(armed=True, mode=COPTER_MODE_RTL)), ArmStatus.RETURNING)
        self.assertEqual(self.status(healthy(armed=True, mode=COPTER_MODE_LAND)), ArmStatus.RETURNING)

    def testDisarmedReadiness(self):
        self.assertEqual(self.status(healthy()), ArmStatus.READY)
        self.assertEqual(self.status(healthy(prearm_ok=False)), ArmStatus.NOT_READY)
        self.assertEqual(self.status(healthy(gps_fix=False)), ArmStatus.NOT_READY)
        self.assertEqual(self.status(healthy(ekf_ok=False)), ArmStatus.NOT_READY)

    def testEkfNotYetReportedDoesNotBlockReady(self):
        self.assertEqual(self.status(healthy(ekf_ok=None)), ArmStatus.READY)


    def testNonBatteryFailsafeStaysRedWhileBatteryLow(self):
        state = healthy(armed=True, failsafe=True, battery_volts=14.0, battery_latest_volts=14.0, other_failure=True)

        self.assertEqual(arm_status_for(state, CONFIG, NOW), ArmStatus.FAILSAFE)

    def testAutopilotHoldAndAvoidModesCountAsAutonomous(self):
        for mode in (COPTER_MODE_BRAKE, COPTER_MODE_GUIDED_NOGPS):
            self.assertEqual(arm_status_for(healthy(armed=True, mode=mode), CONFIG, NOW), ArmStatus.AUTONOMOUS)


class SceneTest(unittest.TestCase):

    def testEverySceneFitsOneBoardLine(self):
        for scheme in NavScheme:
            for status in ArmStatus:
                line = with_checksum(scene_for(status, scheme).line(100))
                self.assertLessEqual(len(line), LINE_MAX_CHARS, (scheme, status))

    def testFreeflyFrontGreenRearRed(self):
        commands = scene_for(ArmStatus.READY, NavScheme.FREEFLY).commands

        self.assertIn("C FR0 00FF00", commands)
        self.assertIn("C FL1 00FF00", commands)
        self.assertIn("C BL0 FF0000", commands)
        self.assertIn("C BR1 FF0000", commands)

    def testAviationLeftRedRightGreenWhiteAft(self):
        commands = scene_for(ArmStatus.READY, NavScheme.AVIATION).commands

        self.assertIn("C FL0 FF0000", commands)
        self.assertIn("C FR0 00FF00", commands)
        self.assertIn("C BL1 FFFFFF", commands)
        self.assertIn("C BR1 FFFFFF", commands)

    def testArmedStrobesOuterLedsOverOrientationColour(self):
        commands = scene_for(ArmStatus.ARMED, NavScheme.FREEFLY).commands

        self.assertIn("C BL0 FF0000", commands)
        self.assertIn("K BL1 FFFFFF 40 1960 0 FF0000", commands)

    def testAutonomousStrobeIsCyanSoItDiffersFromPilotFlying(self):
        commands = scene_for(ArmStatus.AUTONOMOUS, NavScheme.FREEFLY).commands

        self.assertIn("K FR1 00C8FF 40 960 0 00FF00", commands)

    def testChecksumIsXorOfTheLine(self):
        self.assertEqual(with_checksum("L 40"), "L 40*" + format(ord("L") ^ ord(" ") ^ ord("4") ^ ord("0"), "02X"))

    def testFailsafeTakesAllArms(self):
        self.assertEqual(scene_for(ArmStatus.FAILSAFE, NavScheme.FREEFLY).commands, ("K ALL FF0000 100 100",))


if __name__ == "__main__":
    unittest.main()
