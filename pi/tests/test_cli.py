import unittest
from types import SimpleNamespace

from edu450_lights.autopilot import read_config
from edu450_lights.cli import STATUSES, build_parser, send_lines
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
        self.conn.requested.append(name.decode())


class FakeAutopilot:
    """Answers PARAM_REQUEST_READ for the parameters it has; stays silent for the rest."""

    def __init__(self, params: dict[str, float]):
        self.params = params
        self.requested: list[str] = []
        self.target_system = 1
        self.target_component = 1
        self.mav = FakeMav(self)

    def recv_match(self, type, blocking, timeout):
        name = self.requested[-1]
        if name in self.params:
            return SimpleNamespace(param_id=name, param_value=self.params[name])
        return None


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


if __name__ == "__main__":
    unittest.main()
