import unittest
from types import SimpleNamespace

from pymavlink import mavutil

from edu450_lights.autopilot import autopilots_seen, is_autopilot, read_config, wait_for_autopilot
import tempfile
from pathlib import Path

from edu450_lights.board_lock import hold_board
from edu450_lights.cli import STATUSES, BoardBusyError, board_session, build_parser, line_problem, send_lines
from edu450_lights.protocol import with_checksum
from edu450_lights.scenes import ArmStatus


class FakeBoard:
    """Answers each line it is sent with the next canned reply."""

    def __init__(self, replies: list[bytes]):
        self.replies = replies
        self.pending = b""
        self.written: list[bytes] = []

    def write(self, data: bytes) -> int:
        self.written.append(data)
        if self.replies:
            self.pending += self.replies.pop(0)
        return len(data)

    def read(self, size: int) -> bytes:
        data, self.pending = self.pending[:size], self.pending[size:]
        return data


class FakeMav:

    def __init__(self, conn):
        self.conn = conn

    def param_request_read_send(self, system, component, name: bytes, index: int) -> None:
        name = name.decode()
        self.conn.requested.append(name)
        if name in self.conn.params:
            self.conn.queue.append(SimpleNamespace(param_id=name, param_value=self.conn.params[name]))


class FakeAutopilot:
    """Answers PARAM_REQUEST_READ for the parameters it has, and replays the heartbeats it is given."""

    def __init__(self, params: dict[str, float] | None = None, heartbeats: list | None = None):
        self.params = params or {}
        self.requested: list[str] = []
        self.queue: list = list(heartbeats or [])
        self.target_system = 1
        self.target_component = 1
        self.mav = FakeMav(self)

    def recv_match(self, type, blocking, timeout):
        wanted = [type] if isinstance(type, str) else type
        while self.queue:
            msg = self.queue.pop(0)
            if msg_type(msg) in wanted:
                return msg
        return None


def msg_type(msg) -> str:
    return "HEARTBEAT" if hasattr(msg, "autopilot") else "PARAM_VALUE"


def heartbeat(sysid: int, compid: int = 1, autopilot: int = mavutil.mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA,
              vehicle_type: int = mavutil.mavlink.MAV_TYPE_QUADROTOR):
    return SimpleNamespace(autopilot=autopilot, type=vehicle_type, get_srcSystem=lambda: sysid,
                           get_srcComponent=lambda: compid, get_type=lambda: "HEARTBEAT")


class StatusNamesTest(unittest.TestCase):

    def testEveryStatusHasACommandLineName(self):
        self.assertEqual(set(STATUSES.values()), set(ArmStatus))
        self.assertEqual(STATUSES["battery-low"], ArmStatus.BATTERY_LOW)


class ParserTest(unittest.TestCase):

    def testRunDefaults(self):
        args = build_parser().parse_args(["run"])

        self.assertEqual((args.mavlink, args.baud, args.port, args.scheme, args.brightness),
                         ("/dev/serial0", 57600, "/dev/ttyAMA3", "freefly", 40))

    def testBrightnessIsAPercentage(self):
        with self.assertRaises(SystemExit):
            build_parser().parse_args(["scene", "armed", "--brightness", "101"])

    def testUnknownStatusRejected(self):
        with self.assertRaises(SystemExit):
            build_parser().parse_args(["scene", "upside-down"])


class SendLinesTest(unittest.TestCase):

    def testAddsChecksumAndReportsReplies(self):
        board = FakeBoard([b"OK\n", b"OK fw=1 L=40\n"])
        output: list[str] = []

        rejected = send_lines(board, ["C ALL FF0000", "?"], output.append)

        self.assertEqual(rejected, 0)
        self.assertEqual(board.written, [with_checksum("C ALL FF0000").encode() + b"\n",
                                         with_checksum("?").encode() + b"\n"])
        self.assertEqual(output[1], "?  ->  OK fw=1 L=40")

    def testCountsRejectedAndUnansweredLines(self):
        board = FakeBoard([b"ERR 3 unknown command\n"])
        output: list[str] = []

        rejected = send_lines(board, ["Z", "C ALL FF0000"], output.append)

        self.assertEqual(rejected, 2)
        self.assertTrue(output[1].endswith("no reply"))


class ReadConfigTest(unittest.TestCase):

    def testFindsEmergencyStopChannelAndBatteryThresholds(self):
        params = {f"RC{channel}_OPTION": 0.0 for channel in range(1, 17)}
        params.update({"RC7_OPTION": 31.0, "BATT_LOW_VOLT": 14.0, "BATT_ARM_VOLT": 14.7})

        config = read_config(FakeAutopilot(params), timeout=0.01)

        self.assertEqual((config.estop_channel, config.battery_low_volts, config.battery_arm_volts), (7, 14.0, 14.7))

    def testMissingParametersMeanNotConfigured(self):
        config = read_config(FakeAutopilot({}), timeout=0.01)

        self.assertEqual((config.estop_channel, config.battery_low_volts, config.battery_arm_volts), (None, None, None))

    def testArmEmergencyStopOptionIsActiveLow(self):
        params = {"RC9_OPTION": 165.0}

        config = read_config(FakeAutopilot(params), timeout=0.01)

        self.assertEqual((config.estop_channel, config.estop_active_low), (9, True))

    def testParametersAreRequestedTogether(self):
        conn = FakeAutopilot({})

        read_config(conn, timeout=0.01)

        self.assertEqual(len(set(conn.requested[:18])), 18)


class AutopilotSelectionTest(unittest.TestCase):

    def testGroundStationsCompanionsAndOtherComponentsAreNotTheAutopilot(self):
        self.assertFalse(is_autopilot(heartbeat(255, vehicle_type=mavutil.mavlink.MAV_TYPE_GCS)))
        self.assertFalse(is_autopilot(heartbeat(1, autopilot=mavutil.mavlink.MAV_AUTOPILOT_INVALID)))
        self.assertFalse(is_autopilot(heartbeat(1, compid=154)))
        self.assertTrue(is_autopilot(heartbeat(1)))

    def testTargetsTheFirstAutopilot(self):
        conn = FakeAutopilot(heartbeats=[heartbeat(255, vehicle_type=mavutil.mavlink.MAV_TYPE_GCS), heartbeat(3)])

        wait_for_autopilot(conn, 0.5)

        self.assertEqual((conn.target_system, conn.target_component), (3, 1))

    def testSysidPicksOneVehicleOfSeveral(self):
        conn = FakeAutopilot(heartbeats=[heartbeat(2), heartbeat(7), heartbeat(2)])

        wait_for_autopilot(conn, 0.5, sysid=7)

        self.assertEqual(conn.target_system, 7)

    def testNoMatchingAutopilotTimesOut(self):
        self.assertIsNone(wait_for_autopilot(FakeAutopilot(heartbeats=[heartbeat(2)]), 0.2, sysid=7))

    def testSeesEveryAutopilotOnTheLink(self):
        conn = FakeAutopilot(heartbeats=[heartbeat(1), heartbeat(2), heartbeat(255, vehicle_type=6), heartbeat(1)])

        self.assertEqual(autopilots_seen(conn, 0.2), {1, 2})

    def testSysidOption(self):
        self.assertEqual(build_parser().parse_args(["run", "--sysid", "4"]).sysid, 4)
        self.assertIsNone(build_parser().parse_args(["run"]).sysid)


class SendValidationTest(unittest.TestCase):

    def testOrdinaryLinesPass(self):
        self.assertIsNone(line_problem("L 40;C ALL FF0000"))
        self.assertIsNone(line_problem("?"))

    def testRejectsWhatWouldBreakTheLine(self):
        for line in ("", "   ", "C ALL FF0000\nX ALL", "C ALL FF0000*00", "C ALL FFFFFF é", "C" * 248):
            self.assertIsNotNone(line_problem(line), repr(line))

    def testLongestLineThatFits(self):
        self.assertIsNone(line_problem("C" * 247))

    def testSendRefusesBadLinesBeforeOpeningThePort(self):
        args = build_parser().parse_args(["send", "C ALL FF0000*12", "--port", "/nonexistent"])

        self.assertEqual(args.handler(args), 2)


class BoardSessionTest(unittest.TestCase):

    def testBusyWhileAnotherProgramHoldsTheBoard(self):
        with tempfile.TemporaryDirectory() as directory:
            lock_path = str(Path(directory) / "board.lock")
            with hold_board(lock_path):
                with self.assertRaises(BoardBusyError):
                    with board_session("/nonexistent", lock_path, wait_s=0.2):
                        pass


if __name__ == "__main__":
    unittest.main()
