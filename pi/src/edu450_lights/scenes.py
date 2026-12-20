"""Decide what the EDU-450's arm lights show: one status, most urgent first, and the scene that draws it.

The board (firmware/) is only a renderer: it draws the commands it is sent and keeps drawing the last scene if
the companion computer goes quiet. Every decision lives here. A scene is one command line; link.py sends it.

Each arm has two LEDs: 0 at the arm root, 1 outboard. The root LEDs always carry the orientation colours;
the outer LEDs carry the status (strobe, warnings) on top of them, except in a failsafe, which takes the
whole aircraft.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from edu450_lights.mavlink_state import (
    AUTONOMOUS_MODES,
    RETURNING_MODES,
    VehicleConfig,
    VehicleState,
    battery_critical,
    battery_explains_failsafe,
    battery_low,
    link_lost,
    navigation_ok,
)
from edu450_lights.protocol import ARMS

DEFAULT_BRIGHTNESS_PERCENT = 40

GREEN = "00FF00"
RED = "FF0000"
WHITE = "FFFFFF"
AMBER = "FFA000"
YELLOW = "FFFF00"
MAGENTA = "FF00FF"
CYAN = "00C8FF"

# Anti-collision strobe: a 40 ms white flash every 2 s. When the computer is flying it flashes cyan, twice as
# often, so a pilot can tell at a glance who has the aircraft.
STROBE_ON_MS = 40
STROBE_OFF_MS = 1960
AUTONOMOUS_STROBE_OFF_MS = 960
RETURNING_BLINK_MS = 250
BATTERY_LOW_BLINK_MS = 500
NAVIGATION_BAD_ON_MS = 100
NAVIGATION_BAD_OFF_MS = 400
FAILSAFE_BLINK_MS = 100
NOT_READY_BREATHE_MS = 3000
NOT_READY_BREATHE_MIN_PERCENT = 10
LINK_LOST_BREATHE_MS = 2000
LINK_LOST_BREATHE_MIN_PERCENT = 10


class NavScheme(Enum):
    """FREEFLY: the Freefly Astro default, front arms green and rear arms red (two greens = facing you).
    AVIATION: FAA/ICAO position lights, red on the left, green on the right, white facing aft."""
    FREEFLY = "freefly"
    AVIATION = "aviation"


def nav_colors(scheme: NavScheme) -> dict[str, tuple[str, str]]:
    """Orientation colours per arm as (root LED, outer LED)."""
    if scheme == NavScheme.AVIATION:
        return {"FR": (GREEN, GREEN), "FL": (RED, RED), "BL": (RED, WHITE), "BR": (GREEN, WHITE)}
    return {"FR": (GREEN, GREEN), "FL": (GREEN, GREEN), "BL": (RED, RED), "BR": (RED, RED)}


class ArmStatus(Enum):
    """What the arms say, most urgent first."""
    LINK_LOST = "autopilot link lost"
    EMERGENCY_STOP = "motor emergency stop"
    FAILSAFE = "failsafe"
    BATTERY_LOW = "battery low"
    NAVIGATION_BAD = "armed, GPS/EKF bad"
    RETURNING = "returning / landing"
    AUTONOMOUS = "armed, computer flying"
    ARMED = "armed"
    READY = "disarmed, ready"
    NOT_READY = "disarmed, not ready"


def arm_status_for(state: VehicleState, config: VehicleConfig, now: float) -> ArmStatus:
    low = battery_low(state, config) or battery_explains_failsafe(state, config)
    if link_lost(state, now):
        return ArmStatus.LINK_LOST
    if state.estop:
        return ArmStatus.EMERGENCY_STOP
    # The autopilot reports its battery failsafe as a failsafe too; at the low level that is shown as the
    # battery warning, which says why. Any other failsafe, or the critical level, is the red failsafe: an unhealthy
    # RC receiver, attitude estimate or fence in SYS_STATUS means the failsafe has another cause, even with a low
    # battery.
    if battery_critical(state) or (state.failsafe and (not low or state.other_failure)):
        return ArmStatus.FAILSAFE
    if low:
        return ArmStatus.BATTERY_LOW
    if not state.armed:
        ready = state.prearm_ok is not False and navigation_ok(state)
        return ArmStatus.READY if ready else ArmStatus.NOT_READY
    if not navigation_ok(state):
        return ArmStatus.NAVIGATION_BAD
    if state.mode in RETURNING_MODES:
        return ArmStatus.RETURNING
    if state.mode in AUTONOMOUS_MODES:
        return ArmStatus.AUTONOMOUS
    return ArmStatus.ARMED


@dataclass(frozen=True)
class Scene:
    status: ArmStatus
    commands: tuple[str, ...]

    def line(self, brightness_percent: int) -> str:
        return ";".join((f"L {brightness_percent}",) + self.commands)


def _outer_blink(scheme: NavScheme, rgb: str, on_ms: int, off_ms: int) -> tuple[str, ...]:
    """Orientation colours, with the outer LEDs blinking rgb over their own orientation colour."""
    colors = nav_colors(scheme)
    roots = tuple(f"C {arm}0 {colors[arm][0]}" for arm in ARMS)
    outers = tuple(f"K {arm}1 {rgb} {on_ms} {off_ms} 0 {colors[arm][1]}" for arm in ARMS)
    return roots + outers


def scene_for(status: ArmStatus, scheme: NavScheme) -> Scene:
    colors = nav_colors(scheme)
    if status == ArmStatus.LINK_LOST:
        commands = (f"F ALL {MAGENTA} {LINK_LOST_BREATHE_MS} {LINK_LOST_BREATHE_MIN_PERCENT}",)
    elif status == ArmStatus.EMERGENCY_STOP:
        commands = (f"C ALL {RED}",)
    elif status == ArmStatus.FAILSAFE:
        commands = (f"K ALL {RED} {FAILSAFE_BLINK_MS} {FAILSAFE_BLINK_MS}",)
    elif status == ArmStatus.BATTERY_LOW:
        commands = _outer_blink(scheme, AMBER, BATTERY_LOW_BLINK_MS, BATTERY_LOW_BLINK_MS)
    elif status == ArmStatus.NAVIGATION_BAD:
        commands = _outer_blink(scheme, YELLOW, NAVIGATION_BAD_ON_MS, NAVIGATION_BAD_OFF_MS)
    elif status == ArmStatus.RETURNING:
        commands = _outer_blink(scheme, WHITE, RETURNING_BLINK_MS, RETURNING_BLINK_MS)
    elif status == ArmStatus.AUTONOMOUS:
        commands = _outer_blink(scheme, CYAN, STROBE_ON_MS, AUTONOMOUS_STROBE_OFF_MS)
    elif status == ArmStatus.ARMED:
        commands = _outer_blink(scheme, WHITE, STROBE_ON_MS, STROBE_OFF_MS)
    elif status == ArmStatus.READY:
        commands = tuple(f"C {arm}{led} {colors[arm][led]}" for arm in ARMS for led in (0, 1))
    else:
        commands = tuple(f"F {arm}{led} {colors[arm][led]} {NOT_READY_BREATHE_MS} {NOT_READY_BREATHE_MIN_PERCENT}"
                         for arm in ARMS for led in (0, 1))
    return Scene(status, commands)
