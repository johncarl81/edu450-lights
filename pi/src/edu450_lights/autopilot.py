"""Talking to the autopilot over MAVLink: find it, read the parameters the lights need, ask for telemetry."""

from __future__ import annotations

import time

from pymavlink import mavutil

from edu450_lights.mavlink_state import ARM_ESTOP_OPTION, MOTOR_ESTOP_OPTION, RC_CHANNEL_COUNT, VehicleConfig

PARAM_TIMEOUT_S = 3.0
PARAM_RETRIES = 3
STREAM_INTERVAL_US = 500000
# The autopilot forgets message-interval requests when it reboots, and from ArduPilot 4.7 it streams nothing
# by default, so the requests are repeated this often.
STREAM_REFRESH_S = 10.0
STREAM_MESSAGE_IDS = (
    mavutil.mavlink.MAVLINK_MSG_ID_GPS_RAW_INT,
    mavutil.mavlink.MAVLINK_MSG_ID_SYS_STATUS,
    mavutil.mavlink.MAVLINK_MSG_ID_RC_CHANNELS,
    mavutil.mavlink.MAVLINK_MSG_ID_EKF_STATUS_REPORT,
    mavutil.mavlink.MAVLINK_MSG_ID_BATTERY_STATUS,
)


def wait_for_autopilot(conn, timeout: float):
    """Wait for a heartbeat from the autopilot itself and target it.

    An autopilot forwards heartbeats from its other links (a ground station on USB, sysid 255) out of its TELEM
    ports, so the first heartbeat seen is not necessarily the autopilot's. pymavlink's wait_heartbeat() takes the
    first one it sees, which can aim later requests at the ground station.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        msg = conn.recv_match(type="HEARTBEAT", blocking=True, timeout=0.5)
        # MAV_AUTOPILOT_INVALID marks a GCS, companion computer, gimbal, etc.
        if msg is not None and msg.autopilot != mavutil.mavlink.MAV_AUTOPILOT_INVALID:
            conn.target_system = msg.get_srcSystem()
            conn.target_component = msg.get_srcComponent()
            return msg
    return None


def read_param(conn, name: str, timeout: float = PARAM_TIMEOUT_S, retries: int = PARAM_RETRIES):
    """Request one parameter by name, re-sending the request if it goes unanswered. None if it never arrives."""
    deadline = time.monotonic() + timeout
    per_try = timeout / retries
    while time.monotonic() < deadline:
        conn.mav.param_request_read_send(conn.target_system, conn.target_component, name.encode(), -1)
        try_end = min(deadline, time.monotonic() + per_try)
        while time.monotonic() < try_end:
            msg = conn.recv_match(type="PARAM_VALUE", blocking=True, timeout=0.5)
            if msg is not None and msg.param_id.rstrip("\x00").upper() == name:
                return msg
    return None


def read_config(conn, timeout: float = PARAM_TIMEOUT_S) -> VehicleConfig:
    """Find the emergency-stop channel and battery thresholds from the autopilot's parameters."""
    estop_channel = None
    estop_active_low = False
    for channel in range(1, RC_CHANNEL_COUNT + 1):
        option = read_param(conn, f"RC{channel}_OPTION", timeout)
        if option is not None and int(option.param_value) in (MOTOR_ESTOP_OPTION, ARM_ESTOP_OPTION):
            estop_channel = channel
            estop_active_low = int(option.param_value) == ARM_ESTOP_OPTION
    low = read_param(conn, "BATT_LOW_VOLT", timeout)
    arm = read_param(conn, "BATT_ARM_VOLT", timeout)
    return VehicleConfig(
        estop_channel=estop_channel,
        estop_active_low=estop_active_low,
        battery_low_volts=low.param_value if low else None,
        battery_arm_volts=arm.param_value if arm else None,
    )


def request_streams(conn) -> None:
    for msg_id in STREAM_MESSAGE_IDS:
        conn.mav.command_long_send(conn.target_system, conn.target_component,
                                   mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0,
                                   msg_id, STREAM_INTERVAL_US, 0, 0, 0, 0, 0)
