"""Talking to the autopilot over MAVLink: find it, read the parameters the lights need, ask for telemetry."""

from __future__ import annotations

import time

from pymavlink import mavutil

from edu450_lights.mavlink_state import ARM_ESTOP_OPTION, MOTOR_ESTOP_OPTION, RC_CHANNEL_COUNT, VehicleConfig

PARAM_TIMEOUT_S = 3.0
PARAM_RETRIES = 3
# After the first autopilot heartbeat, listen this long for others before trusting the link to one vehicle.
DISCOVERY_S = 2.0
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


def is_autopilot(msg, sysid: int | None = None) -> bool:
    """A heartbeat from a flight controller's main autopilot component, and from `sysid` if one is given.

    An autopilot forwards heartbeats from its other links out of its TELEM ports: a ground station (sysid 255),
    companion computers, gimbals, and on a multi-vehicle network other aircraft's autopilots. Only component 1
    (MAV_COMP_ID_AUTOPILOT1) with a real autopilot type counts.
    """
    return msg.autopilot != mavutil.mavlink.MAV_AUTOPILOT_INVALID \
        and msg.type != mavutil.mavlink.MAV_TYPE_GCS \
        and msg.get_srcComponent() == mavutil.mavlink.MAV_COMP_ID_AUTOPILOT1 \
        and (sysid is None or msg.get_srcSystem() == sysid)


def wait_for_autopilot(conn, timeout: float, sysid: int | None = None):
    """Wait for an autopilot heartbeat (see is_autopilot) and target that autopilot. None on timeout."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        msg = conn.recv_match(type="HEARTBEAT", blocking=True, timeout=0.5)
        if msg is not None and is_autopilot(msg, sysid):
            conn.target_system = msg.get_srcSystem()
            conn.target_component = msg.get_srcComponent()
            return msg
    return None


def autopilots_seen(conn, duration: float) -> set[int]:
    """The system IDs of every autopilot heard within `duration`: more than one means another vehicle is on the link."""
    seen: set[int] = set()
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        msg = conn.recv_match(type="HEARTBEAT", blocking=True, timeout=0.2)
        if msg is not None and is_autopilot(msg):
            seen.add(msg.get_srcSystem())
    return seen


def read_params(conn, names: list[str], timeout: float = PARAM_TIMEOUT_S, retries: int = PARAM_RETRIES) -> dict:
    """Request several parameters at once and collect the replies, re-requesting the missing ones. Name -> value;
    parameters that never arrive are left out."""
    values: dict[str, float] = {}
    wanted = {name.upper() for name in names}
    deadline = time.monotonic() + timeout
    per_try = timeout / retries
    while wanted - values.keys() and time.monotonic() < deadline:
        for name in sorted(wanted - values.keys()):
            conn.mav.param_request_read_send(conn.target_system, conn.target_component, name.encode(), -1)
        try_end = min(deadline, time.monotonic() + per_try)
        while wanted - values.keys() and time.monotonic() < try_end:
            msg = conn.recv_match(type="PARAM_VALUE", blocking=True, timeout=0.2)
            if msg is not None and msg.param_id.rstrip("\x00").upper() in wanted:
                values[msg.param_id.rstrip("\x00").upper()] = msg.param_value
    return values


def read_config(conn, timeout: float = PARAM_TIMEOUT_S) -> VehicleConfig:
    """Find the emergency-stop channel and battery thresholds from the autopilot's parameters."""
    options = [f"RC{channel}_OPTION" for channel in range(1, RC_CHANNEL_COUNT + 1)]
    values = read_params(conn, options + ["BATT_LOW_VOLT", "BATT_ARM_VOLT"], timeout)
    estop_channel = None
    estop_active_low = False
    for channel, name in enumerate(options, start=1):
        option = int(values.get(name, 0))
        if option in (MOTOR_ESTOP_OPTION, ARM_ESTOP_OPTION):
            estop_channel = channel
            estop_active_low = option == ARM_ESTOP_OPTION
    return VehicleConfig(
        estop_channel=estop_channel,
        estop_active_low=estop_active_low,
        battery_low_volts=values.get("BATT_LOW_VOLT"),
        battery_arm_volts=values.get("BATT_ARM_VOLT"),
    )


def request_streams(conn) -> None:
    for msg_id in STREAM_MESSAGE_IDS:
        conn.mav.command_long_send(conn.target_system, conn.target_component,
                                   mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0,
                                   msg_id, STREAM_INTERVAL_US, 0, 0, 0, 0, 0)
