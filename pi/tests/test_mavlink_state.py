import unittest
from types import SimpleNamespace

from pymavlink import mavutil

from edu450_lights.mavlink_state import (
    COPTER_MODE_RTL,
    VehicleConfig,
    VehicleState,
    EKF_NAVIGATION_FLAGS,
    STALE_AFTER_S,
    battery_low,
    expire_stale,
    navigation_ok,
    update_state,
)

CONFIG = VehicleConfig(estop_channel=5, battery_low_volts=14.4, battery_arm_volts=14.7)
NOW = 100.0


def heartbeat(armed: bool = False, mode: int = 0, system_status: int = mavutil.mavlink.MAV_STATE_STANDBY):
    base_mode = mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED
    if armed:
        base_mode |= mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED
    return mavutil.mavlink.MAVLink_heartbeat_message(mavutil.mavlink.MAV_TYPE_QUADROTOR,
                                                     mavutil.mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA, base_mode, mode,
                                                     system_status, 3)


def message(msg_type: str, **fields):
    return SimpleNamespace(get_type=lambda: msg_type, **fields)


def ekf_status(flags: int):
    return message("EKF_STATUS_REPORT", flags=flags)


def battery_status(charge_state: int | None, battery_id: int = 0):
    fields = {} if charge_state is None else {"charge_state": charge_state}
    return message("BATTERY_STATUS", id=battery_id, **fields)


def rc_channels(estop_pwm: int, chancount: int = 16):
    channels = {f"chan{index}_raw": 1500 for index in range(1, 19)}
    channels["chan5_raw"] = estop_pwm
    return message("RC_CHANNELS", chancount=chancount, **channels)


def sys_status(millivolts: int, prearm_ok: bool = True):
    prearm = mavutil.mavlink.MAV_SYS_STATUS_PREARM_CHECK
    return message("SYS_STATUS", onboard_control_sensors_present=prearm,
                   onboard_control_sensors_health=prearm if prearm_ok else 0, voltage_battery=millivolts)


def linked_state(**fields) -> VehicleState:
    return VehicleState(last_heartbeat=NOW, **fields)


class UpdateStateTest(unittest.TestCase):

    def testMavlinkTwoCarriesBatteryChargeState(self):
        sender = mavutil.mavlink.MAVLink(None, srcSystem=1, srcComponent=1)
        packed = mavutil.mavlink.MAVLink_battery_status_message(
            0, 0, 0, 2500, [14000] + [65535] * 9, 1000, -1, -1, 40, 0,
            mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_LOW).pack(sender)
        state = VehicleState(battery_volts=16.0)

        for message in mavutil.mavlink.MAVLink(None).parse_buffer(packed):
            update_state(state, CONFIG, message, NOW)

        self.assertEqual(mavutil.mavlink.WIRE_PROTOCOL_VERSION, "2.0")
        self.assertEqual(state.battery_charge_state, mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_LOW)

    def testHeartbeatCarriesArmingModeAndFailsafe(self):
        state = VehicleState()

        update_state(state, CONFIG, heartbeat(True, COPTER_MODE_RTL, mavutil.mavlink.MAV_STATE_CRITICAL), NOW)

        self.assertEqual((state.armed, state.mode, state.failsafe, state.last_heartbeat),
                         (True, COPTER_MODE_RTL, True, NOW))

    def testEkfNeedsAttitudeVelocityAndAbsolutePosition(self):
        state = VehicleState(gps_fix=True)
        good = mavutil.mavlink.EKF_ATTITUDE | mavutil.mavlink.EKF_VELOCITY_HORIZ | mavutil.mavlink.EKF_POS_HORIZ_ABS

        update_state(state, CONFIG, ekf_status(good), NOW)
        self.assertTrue(navigation_ok(state))

        update_state(state, CONFIG, ekf_status(good & ~mavutil.mavlink.EKF_POS_HORIZ_ABS), NOW)
        self.assertFalse(navigation_ok(state))

        update_state(state, CONFIG, ekf_status(good | mavutil.mavlink.EKF_UNINITIALIZED), NOW)
        self.assertFalse(navigation_ok(state))

    def testBatteryFailsafeLevelFromFirstBattery(self):
        state = VehicleState(battery_volts=16.0)

        update_state(state, CONFIG, battery_status(mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_LOW, battery_id=1), NOW)
        self.assertFalse(battery_low(state, CONFIG))

        update_state(state, CONFIG, battery_status(mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_LOW), NOW)
        self.assertTrue(battery_low(state, CONFIG))

    def testMavlinkOneBatteryStatusHasNoChargeState(self):
        state = VehicleState(battery_volts=16.0)

        update_state(state, CONFIG, battery_status(None), NOW)

        self.assertIsNone(state.battery_charge_state)
        self.assertFalse(battery_low(state, CONFIG))


class EmergencyStopAndVoltageTest(unittest.TestCase):

    def testEmergencyStopFollowsSwitch(self):
        state = linked_state()

        update_state(state, CONFIG, rc_channels(2000), NOW)
        self.assertTrue(state.estop)

        update_state(state, CONFIG, rc_channels(1000), NOW)
        self.assertFalse(state.estop)

    def testMiddlePositionIsNotEmergencyStop(self):
        state = linked_state()

        update_state(state, CONFIG, rc_channels(1500), NOW)

        self.assertFalse(state.estop)

    def testRcChannelsIgnoredWithoutEmergencyStopChannel(self):
        state = linked_state()

        update_state(state, VehicleConfig(), rc_channels(2000), NOW)

        self.assertFalse(state.estop)

    def testChannelBeyondChancountIgnored(self):
        state = linked_state()

        update_state(state, CONFIG, rc_channels(2000, chancount=4), NOW)

        self.assertFalse(state.estop)

    def testBriefVoltageSagIsSmoothed(self):
        state = linked_state()
        update_state(state, CONFIG, sys_status(15000), NOW)

        update_state(state, CONFIG, sys_status(13500), NOW + 0.5)

        self.assertGreater(state.battery_volts, 14.7)

    def testSustainedLowVoltageIsReported(self):
        state = linked_state()
        update_state(state, CONFIG, sys_status(15000), NOW)

        for second in range(1, 31):
            update_state(state, CONFIG, sys_status(14000), NOW + second)

        self.assertLess(state.battery_volts, 14.1)

    def testUnknownVoltageIgnored(self):
        state = linked_state()

        update_state(state, CONFIG, sys_status(65535), NOW)

        self.assertIsNone(state.battery_volts)

    def testDisarmedWarnsAtArmingVoltageArmedAtLowVoltage(self):
        self.assertTrue(battery_low(linked_state(battery_volts=14.6), CONFIG))
        self.assertFalse(battery_low(linked_state(armed=True, battery_volts=14.6), CONFIG))

    def testArmingVoltageZeroFallsBackToLowVoltage(self):
        config = VehicleConfig(battery_low_volts=14.4, battery_arm_volts=0.0)

        self.assertFalse(battery_low(linked_state(battery_volts=14.6), config))

    def testNoThresholdsConfiguredNeverWarns(self):
        self.assertFalse(battery_low(linked_state(battery_volts=10.0), VehicleConfig()))


class StaleTelemetryTest(unittest.TestCase):

    def fresh_state(self) -> VehicleState:
        state = linked_state()
        update_state(state, CONFIG, message("GPS_RAW_INT", fix_type=3), NOW)
        update_state(state, CONFIG, ekf_status(EKF_NAVIGATION_FLAGS), NOW)
        update_state(state, CONFIG, sys_status(16000), NOW)
        update_state(state, CONFIG, battery_status(mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_OK), NOW)
        return state

    def testFreshTelemetryIsKept(self):
        state = self.fresh_state()

        expire_stale(state, NOW + STALE_AFTER_S)

        self.assertTrue(navigation_ok(state))
        self.assertEqual(state.battery_volts, 16.0)

    def testStoppedStreamsBecomeUnknownOrBad(self):
        state = self.fresh_state()

        expire_stale(state, NOW + STALE_AFTER_S + 0.1)

        self.assertFalse(state.gps_fix)
        self.assertFalse(state.ekf_ok)
        self.assertFalse(state.prearm_ok)
        self.assertIsNone(state.battery_volts)
        self.assertIsNone(state.battery_charge_state)

    def testNeverReportedFieldsStayUnknown(self):
        state = linked_state()

        expire_stale(state, NOW + 100)

        self.assertIsNone(state.ekf_ok)
        self.assertIsNone(state.prearm_ok)


class FailureCauseTest(unittest.TestCase):

    def testUnhealthyRcReceiverIsANonBatteryFailure(self):
        rc = mavutil.mavlink.MAV_SYS_STATUS_SENSOR_RC_RECEIVER
        state = linked_state()

        update_state(state, CONFIG, message("SYS_STATUS", onboard_control_sensors_present=rc,
                                            onboard_control_sensors_enabled=rc, onboard_control_sensors_health=0,
                                            voltage_battery=14000), NOW)

        self.assertTrue(state.other_failure)

    def testUnhealthyBatteryAloneIsNot(self):
        battery = mavutil.mavlink.MAV_SYS_STATUS_SENSOR_BATTERY
        state = linked_state()

        update_state(state, CONFIG, message("SYS_STATUS", onboard_control_sensors_present=battery,
                                            onboard_control_sensors_enabled=battery,
                                            onboard_control_sensors_health=0, voltage_battery=14000), NOW)

        self.assertFalse(state.other_failure)


class ArmEmergencyStopOptionTest(unittest.TestCase):
    """RC option 165, Arm/Emergency Stop: LOW stops the motors, but LOW is also its disarmed position."""

    CONFIG_165 = VehicleConfig(estop_channel=5, estop_active_low=True, battery_low_volts=14.4)

    def testLowWhileArmedIsEmergencyStop(self):
        state = linked_state(armed=True)

        update_state(state, self.CONFIG_165, rc_channels(1000), NOW)

        self.assertTrue(state.estop)

    def testLowWhileDisarmedIsNot(self):
        state = linked_state()

        update_state(state, self.CONFIG_165, rc_channels(1000), NOW)

        self.assertFalse(state.estop)

    def testHighIsNot(self):
        state = linked_state(armed=True)

        update_state(state, self.CONFIG_165, rc_channels(2000), NOW)

        self.assertFalse(state.estop)


if __name__ == "__main__":
    unittest.main()
