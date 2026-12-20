"""The autopilot's state as seen over MAVLink: link, arming, mode, failsafes, navigation health, battery.

Kept free of I/O so the arm-light decisions (scenes.py) and the simulator (sim/) can use it on any machine.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

# MAVLink 2, so BATTERY_STATUS carries charge_state (an extension field). pymavlink picks its dialect when
# mavutil is first imported, so this must run before that (the package's __init__ also sets it).
os.environ.setdefault("MAVLINK20", "1")

from pymavlink import mavutil  # noqa: E402

LINK_TIMEOUT_S = 3.0
# Telemetry is requested every STREAM_INTERVAL_S. A field not refreshed for STALE_AFTER_S (3 intervals) is treated as
# unknown or bad, so a stream that stops (an autopilot reboot, a refused request) can't leave old values "current".
STREAM_INTERVAL_S = 0.5
STALE_AFTER_S = 3 * STREAM_INTERVAL_S

# ArduPilot's RCx_OPTION values for an emergency stop, and the PWM thresholds of an aux switch (RC_Channel's
# AuxSwitchPos): Motor Emergency Stop (31) is active HIGH; Arm/Emergency Stop (165) stops the motors when LOW.
MOTOR_ESTOP_OPTION = 31
ARM_ESTOP_OPTION = 165
AUX_SWITCH_HIGH_PWM = 1800
AUX_SWITCH_LOW_PWM = 1200
RC_CHANNEL_COUNT = 16

# Smooths SYS_STATUS voltage so motor-load sag doesn't flicker the battery warning.
BATTERY_SMOOTHING_S = 5.0
VOLTAGE_UNKNOWN_MV = 65535

# ArduCopter custom_mode numbers (ArduCopter/mode.h).
COPTER_MODE_STABILIZE = 0
COPTER_MODE_AUTO = 3
COPTER_MODE_GUIDED = 4
COPTER_MODE_LOITER = 5
COPTER_MODE_RTL = 6
COPTER_MODE_CIRCLE = 7
COPTER_MODE_LAND = 9
COPTER_MODE_BRAKE = 17
COPTER_MODE_AVOID_ADSB = 19
COPTER_MODE_GUIDED_NOGPS = 20
COPTER_MODE_SMART_RTL = 21
COPTER_MODE_FOLLOW = 23
COPTER_MODE_ZIGZAG = 24
COPTER_MODE_AUTO_RTL = 27
RETURNING_MODES = frozenset((COPTER_MODE_RTL, COPTER_MODE_LAND, COPTER_MODE_SMART_RTL, COPTER_MODE_AUTO_RTL))
# The autopilot, not the pilot, is flying: missions, offboard control, and the modes it enters on its own to hold
# or avoid (BRAKE, AVOID_ADSB). Every other mode counts as pilot-flown.
AUTONOMOUS_MODES = frozenset((COPTER_MODE_AUTO, COPTER_MODE_GUIDED, COPTER_MODE_CIRCLE, COPTER_MODE_GUIDED_NOGPS,
                              COPTER_MODE_FOLLOW, COPTER_MODE_ZIGZAG, COPTER_MODE_BRAKE, COPTER_MODE_AVOID_ADSB))

# The EKF can navigate: it has attitude, horizontal velocity and an absolute horizontal position.
EKF_NAVIGATION_FLAGS = (mavutil.mavlink.EKF_ATTITUDE | mavutil.mavlink.EKF_VELOCITY_HORIZ
                        | mavutil.mavlink.EKF_POS_HORIZ_ABS)

PREARM_BIT = mavutil.mavlink.MAV_SYS_STATUS_PREARM_CHECK
# Unhealthy sensors that mean a failsafe has a cause other than the battery: RC lost, attitude/position estimate
# failing, fence breached.
NON_BATTERY_FAILSAFE_SENSORS = (mavutil.mavlink.MAV_SYS_STATUS_SENSOR_RC_RECEIVER | mavutil.mavlink.MAV_SYS_STATUS_AHRS
                                | mavutil.mavlink.MAV_SYS_STATUS_GEOFENCE)
FAILSAFE_STATES = (mavutil.mavlink.MAV_STATE_CRITICAL, mavutil.mavlink.MAV_STATE_EMERGENCY)
BATTERY_LOW_CHARGE_STATES = (mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_LOW,)
BATTERY_CRITICAL_CHARGE_STATES = (mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_CRITICAL,
                                  mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_EMERGENCY,
                                  mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_FAILED)

STATE_MESSAGES = ["HEARTBEAT", "GPS_RAW_INT", "SYS_STATUS", "RC_CHANNELS", "EKF_STATUS_REPORT", "BATTERY_STATUS"]


@dataclass(frozen=True)
class VehicleConfig:
    """Settings read from the autopilot's parameters at startup; None means not configured."""
    estop_channel: int | None = None
    # True for Arm/Emergency Stop (165), whose switch stops the motors when LOW; False for Motor Emergency Stop (31).
    estop_active_low: bool = False
    battery_low_volts: float | None = None
    battery_arm_volts: float | None = None

    def battery_threshold(self, armed: bool) -> float | None:
        # ArduPilot refuses to arm below BATT_ARM_VOLT, so warn at that level on the ground.
        if not armed and self.battery_arm_volts:
            return self.battery_arm_volts
        return self.battery_low_volts or None


@dataclass
class VehicleState:
    last_heartbeat: float = 0.0
    armed: bool = False
    failsafe: bool = False
    mode: int | None = None
    gps_fix: bool = False
    ekf_ok: bool | None = None
    prearm_ok: bool | None = None
    estop: bool = False
    battery_volts: float | None = None
    battery_latest_volts: float | None = None
    last_battery: float = 0.0
    battery_charge_state: int | None = None
    other_failure: bool = False
    # When each stream last refreshed its fields; None until it first arrives.
    gps_at: float | None = None
    ekf_at: float | None = None
    sys_status_at: float | None = None
    battery_status_at: float | None = None


def link_lost(state: VehicleState, now: float) -> bool:
    return now - state.last_heartbeat > LINK_TIMEOUT_S


def battery_low(state: VehicleState, config: VehicleConfig) -> bool:
    """Below the configured voltage threshold, or the autopilot's battery failsafe has reached its low level."""
    threshold = config.battery_threshold(state.armed)
    below_threshold = threshold is not None and state.battery_volts is not None and state.battery_volts < threshold
    return below_threshold or state.battery_charge_state in BATTERY_LOW_CHARGE_STATES or battery_critical(state)


def battery_explains_failsafe(state: VehicleState, config: VehicleConfig) -> bool:
    """The autopilot reports a failsafe and its latest voltage is under the threshold. The smoothed voltage lags
    a sag by a few seconds and can still read healthy when the autopilot's battery failsafe fires."""
    threshold = config.battery_threshold(state.armed)
    return state.failsafe and threshold is not None and state.battery_latest_volts is not None \
        and state.battery_latest_volts < threshold


def battery_critical(state: VehicleState) -> bool:
    return state.battery_charge_state in BATTERY_CRITICAL_CHARGE_STATES


def navigation_ok(state: VehicleState) -> bool:
    """A 3D GPS fix and, once the autopilot has reported it, an EKF that can navigate.

    GPS is required: an aircraft navigating without GPS (optical flow, motion capture) always shows not ready on the
    ground and "GPS/EKF bad" when armed.
    """
    return state.gps_fix and state.ekf_ok is not False


def smoothed_voltage(previous: float | None, reading: float, elapsed: float) -> float:
    if previous is None:
        return reading
    weight = elapsed / (BATTERY_SMOOTHING_S + elapsed)
    return previous + weight * (reading - previous)


def stale(updated_at: float | None, now: float) -> bool:
    return updated_at is not None and now - updated_at > STALE_AFTER_S


def expire_stale(state: VehicleState, now: float) -> None:
    """Forget telemetry that has stopped arriving: no fix, EKF and pre-arm bad, voltage and charge state unknown."""
    if stale(state.gps_at, now):
        state.gps_fix = False
    if stale(state.ekf_at, now):
        state.ekf_ok = False
    if stale(state.sys_status_at, now):
        state.prearm_ok = False if state.prearm_ok is not None else None
        state.battery_volts = None
        state.battery_latest_volts = None
        state.other_failure = False
    if stale(state.battery_status_at, now):
        state.battery_charge_state = None


def update_state(state: VehicleState, config: VehicleConfig, msg, now: float) -> None:
    msg_type = msg.get_type()
    if msg_type == "HEARTBEAT":
        state.last_heartbeat = now
        state.armed = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
        state.failsafe = msg.system_status in FAILSAFE_STATES
        state.mode = msg.custom_mode
    elif msg_type == "GPS_RAW_INT":
        state.gps_fix = msg.fix_type >= mavutil.mavlink.GPS_FIX_TYPE_3D_FIX
        state.gps_at = now
    elif msg_type == "EKF_STATUS_REPORT":
        state.ekf_ok = (msg.flags & EKF_NAVIGATION_FLAGS) == EKF_NAVIGATION_FLAGS \
            and not msg.flags & mavutil.mavlink.EKF_UNINITIALIZED
        state.ekf_at = now
    elif msg_type == "BATTERY_STATUS":
        # charge_state is a MAVLink 2 extension: if the link falls back to MAVLink 1 it never arrives, and
        # the voltage threshold alone decides battery low.
        if msg.id == 0:
            state.battery_charge_state = getattr(msg, "charge_state", None)
            state.battery_status_at = now
    elif msg_type == "SYS_STATUS":
        state.sys_status_at = now
        present = msg.onboard_control_sensors_present
        enabled = getattr(msg, "onboard_control_sensors_enabled", present)
        state.other_failure = bool(present & enabled & ~msg.onboard_control_sensors_health
                                   & NON_BATTERY_FAILSAFE_SENSORS)
        if msg.onboard_control_sensors_present & PREARM_BIT:
            state.prearm_ok = bool(msg.onboard_control_sensors_health & PREARM_BIT)
        if msg.voltage_battery not in (0, VOLTAGE_UNKNOWN_MV):
            state.battery_latest_volts = msg.voltage_battery / 1000.0
            state.battery_volts = smoothed_voltage(state.battery_volts, msg.voltage_battery / 1000.0,
                                                   now - state.last_battery)
            state.last_battery = now
    elif msg_type == "RC_CHANNELS" and config.estop_channel is not None:
        if config.estop_channel <= msg.chancount:
            pwm = getattr(msg, f"chan{config.estop_channel}_raw")
            if config.estop_active_low:
                # LOW is also this switch's normal disarmed position, so it only means a stop while armed.
                state.estop = pwm < AUX_SWITCH_LOW_PWM and state.armed
            else:
                state.estop = pwm > AUX_SWITCH_HIGH_PWM
