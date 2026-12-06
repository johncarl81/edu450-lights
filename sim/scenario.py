"""A scripted flight through the whole arm-lights chain, in real time, with no hardware.

    fake Cube --MAVLink bytes--> Pi code (mavlink_state.update_state, scenes.arm_status_for, scene_for,
    ArmLightLink) --pty--> firmware renderer core (host build) --PIO words--> ProfiLED decoder --> colours

The Cube is a script of vehicle states, packed into real MAVLink 2 frames and parsed back with pymavlink, so
the Pi code sees exactly what cube-router hands it. Everything after that is the real code. The board side
also gets a silent Pi, line noise and a power cycle.

Checks, written to run.json:
  exact      every decoded frame equals the README protocol (reference.py) replayed over the lines the board
             actually received, at the board's own millisecond
  status     at the end of each step the Pi had decided the expected status, and the board's last received
             line is that status's scene
  hold       while the Pi is silent the board keeps drawing (animated scenes at ~100 Hz) and receives nothing
  noise      every noise line is answered ERR, and the frames still match the reference
  reboot     after the power cycle the arms are dark and the status LED breathes blue until the Pi's next line

  uv run sim/scenario.py                  # ~85 s, logs in sim/runs/flight/
  uv run --with pillow sim/render_lights.py sim/runs/flight
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parent

# MAVLink 2, as edu450_lights selects it; must be set before pymavlink is first imported.
os.environ.setdefault("MAVLINK20", "1")

from pymavlink import mavutil  # noqa: E402

from board import HostBoard, build_host, read_board_log  # noqa: E402
from edu450_lights.link import ArmLightLink  # noqa: E402
from edu450_lights.mavlink_state import (  # noqa: E402
    COPTER_MODE_GUIDED,
    COPTER_MODE_LAND,
    COPTER_MODE_LOITER,
    COPTER_MODE_RTL,
    EKF_NAVIGATION_FLAGS,
    PREARM_BIT,
    VehicleConfig,
    VehicleState,
    expire_stale,
    update_state,
)
from edu450_lights.protocol import with_checksum  # noqa: E402
from edu450_lights.scenes import ArmStatus, NavScheme, arm_status_for, scene_for  # noqa: E402
from profiled_decoder import ARMS, BoardDecoder  # noqa: E402
from reference import ReferenceBoard, colors_match  # noqa: E402

DEFAULT_RUN_DIR = SIM_DIR / "runs" / "flight"
TICK_S = 0.05
HEARTBEAT_PERIOD_S = 1.0
TELEMETRY_PERIOD_S = 0.5
BRIGHTNESS_PERCENT = 40
STATUS_CHECK_BEFORE_S = 0.1
REBOOT_OFF_S = 0.3
SILENT_MIN_FRAME_HZ = 90
RESTORE_MAX_S = 0.25
# Board times are whole milliseconds from a boot time in whole milliseconds, so a line can be stamped up to
# ~2 ms before the step that sent it.
WINDOW_MARGIN_S = 0.05

# The EDU-450's flown battery settings (ardupilot/params/edu450-arducopter-4.7.3-2026-12-04-preflight.param).
CONFIG = VehicleConfig(estop_channel=None, battery_low_volts=14.0, battery_arm_volts=14.7)


@dataclass(frozen=True)
class Vehicle:
    cube_up: bool = False
    armed: bool = False
    mode: int = COPTER_MODE_LOITER
    failsafe: bool = False
    gps_fix: bool = False
    ekf_ok: bool = False
    prearm_ok: bool = False
    volts: float = 16.4
    charge_state: int = mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_OK


@dataclass(frozen=True)
class Step:
    at_s: float
    label: str
    event: str = "vehicle"  # vehicle, pi_start, pi_stop, noise, reboot
    changes: dict | None = None
    expect: ArmStatus | None = None


STEPS = (
    Step(0.0, "board powers up, Pi not running", "boot"),
    Step(3.0, "Pi starts, no Cube heartbeat yet", "pi_start", expect=ArmStatus.LINK_LOST),
    Step(6.0, "Cube up: disarmed, no GPS, EKF starting", changes=dict(cube_up=True), expect=ArmStatus.NOT_READY),
    Step(11.0, "GPS 3D fix, EKF ready, pre-arm passes", changes=dict(gps_fix=True, ekf_ok=True, prearm_ok=True),
         expect=ArmStatus.READY),
    Step(15.0, "armed in LOITER, takeoff", changes=dict(armed=True, volts=15.6), expect=ArmStatus.ARMED),
    Step(21.0, "mode GUIDED", changes=dict(mode=COPTER_MODE_GUIDED, volts=14.8), expect=ArmStatus.AUTONOMOUS),
    Step(26.0, "GPS glitch: EKF loses position", changes=dict(ekf_ok=False), expect=ArmStatus.NAVIGATION_BAD),
    Step(29.0, "EKF recovers", changes=dict(ekf_ok=True, volts=14.3), expect=ArmStatus.AUTONOMOUS),
    Step(31.0, "RC failsafe: Cube RTLs", changes=dict(failsafe=True, mode=COPTER_MODE_RTL),
         expect=ArmStatus.FAILSAFE),
    Step(35.0, "RC back, pilot takes LOITER", changes=dict(failsafe=False, mode=COPTER_MODE_LOITER),
         expect=ArmStatus.ARMED),
    Step(38.0, "battery sags below BATT_LOW_VOLT", changes=dict(volts=13.9), expect=ArmStatus.BATTERY_LOW),
    Step(48.0, "Cube battery failsafe: RTL", changes=dict(failsafe=True, mode=COPTER_MODE_RTL,
                                                         charge_state=mavutil.mavlink.MAV_BATTERY_CHARGE_STATE_LOW),
         expect=ArmStatus.BATTERY_LOW),
    Step(52.0, "RTL descends: LAND", changes=dict(mode=COPTER_MODE_LAND), expect=ArmStatus.BATTERY_LOW),
    Step(57.0, "landed, disarmed", changes=dict(armed=False), expect=ArmStatus.BATTERY_LOW),
    Step(61.0, "Pi goes silent", "pi_stop"),
    Step(67.0, "noise on the Pi -> board line", "noise"),
    Step(71.0, "board power cycle, Pi still silent", "reboot"),
    Step(76.0, "Pi restarts", "pi_start", expect=ArmStatus.BATTERY_LOW),
)
END_S = 81.0


class FakeCube:
    """MAVLink from a scripted vehicle: packed to bytes as the Cube sends them, parsed back by pymavlink."""

    def __init__(self):
        self._sender = mavutil.mavlink.MAVLink(None, srcSystem=1, srcComponent=1)
        self._parser = mavutil.mavlink.MAVLink(None)
        self._next_heartbeat = 0.0
        self._next_telemetry = 0.0

    def messages(self, vehicle: Vehicle, now: float) -> list:
        outgoing = []
        if vehicle.cube_up and now >= self._next_heartbeat:
            outgoing.append(self._heartbeat(vehicle))
            self._next_heartbeat = now + HEARTBEAT_PERIOD_S
        if vehicle.cube_up and now >= self._next_telemetry:
            outgoing += self._telemetry(vehicle)
            self._next_telemetry = now + TELEMETRY_PERIOD_S
        parsed = []
        for message in outgoing:
            parsed += self._parser.parse_buffer(message.pack(self._sender)) or []
        return parsed

    @staticmethod
    def _heartbeat(vehicle: Vehicle):
        base_mode = mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED
        if vehicle.armed:
            base_mode |= mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED
        system_status = mavutil.mavlink.MAV_STATE_CRITICAL if vehicle.failsafe else (
            mavutil.mavlink.MAV_STATE_ACTIVE if vehicle.armed else mavutil.mavlink.MAV_STATE_STANDBY)
        return mavutil.mavlink.MAVLink_heartbeat_message(mavutil.mavlink.MAV_TYPE_QUADROTOR,
                                                         mavutil.mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA, base_mode,
                                                         vehicle.mode, system_status, 3)

    @staticmethod
    def _telemetry(vehicle: Vehicle) -> list:
        fix = mavutil.mavlink.GPS_FIX_TYPE_3D_FIX if vehicle.gps_fix else mavutil.mavlink.GPS_FIX_TYPE_NO_FIX
        ekf_flags = EKF_NAVIGATION_FLAGS if vehicle.ekf_ok else mavutil.mavlink.EKF_ATTITUDE
        health = PREARM_BIT if vehicle.prearm_ok else 0
        return [
            mavutil.mavlink.MAVLink_gps_raw_int_message(0, fix, 351491580, -1067310710, 1630500, 90, 120, 0, 0, 14),
            mavutil.mavlink.MAVLink_ekf_status_report_message(ekf_flags, 0.1, 0.1, 0.1, 0.1, 0.0),
            mavutil.mavlink.MAVLink_sys_status_message(PREARM_BIT, PREARM_BIT, health, 300,
                                                       int(vehicle.volts * 1000), 1500, 60, 0, 0, 0, 0, 0, 0),
            mavutil.mavlink.MAVLink_battery_status_message(0, 0, 0, 2500, [int(vehicle.volts * 1000)] + [65535] * 9,
                                                           1500, -1, -1, 40, 0, vehicle.charge_state),
        ]


class PiSide:
    """`edu450-lights run`'s arm-lights path, as its main loop runs it."""

    def __init__(self, port: str, scheme: NavScheme):
        self.state = VehicleState()
        self.scheme = scheme
        self.link = ArmLightLink(port, BRIGHTNESS_PERCENT)

    def tick(self, messages: list, now: float) -> ArmStatus:
        for message in messages:
            update_state(self.state, CONFIG, message, now)
        expire_stale(self.state, now)
        status = arm_status_for(self.state, CONFIG, now)
        self.link.update(scene_for(status, self.scheme), now)
        return status

    def stop(self) -> None:
        self.link.close()


def noise_lines(seed: int) -> list[bytes]:
    """What a loose connector or a second writer puts on the line: binary, a run-on line, a cut-off scene."""
    noise = random.Random(seed)
    scene = scene_for(ArmStatus.ARMED, NavScheme.FREEFLY).line(BRIGHTNESS_PERCENT).encode()
    return [
        bytes(noise.randrange(256) for _ in range(40)).replace(b"\n", b"\x00") + b"\n",
        b"C ALL FFFFFF" * 30 + b"\n",
        scene[:len(scene) // 2] + b"\n",
        b"K ALL FF00FF 10 10 0 0000FF 77\n",
        b"\xff\xfe" + scene + b"\n",
    ]


def run_flight(run_dir: Path, scheme: NavScheme) -> dict:
    build_host()
    run_dir.mkdir(parents=True, exist_ok=True)
    for old_log in run_dir.glob("board-*.log"):
        old_log.unlink()
    board = HostBoard(run_dir)
    start = time.monotonic()
    board.start()
    cube = FakeCube()
    vehicle = Vehicle()
    pi: PiSide | None = None
    step_times = []
    pi_status = []
    noise_sent = []
    next_step = 1
    elapsed = 0.0
    try:
        while elapsed < END_S:
            now = time.monotonic()
            elapsed = now - start
            while next_step < len(STEPS) and STEPS[next_step].at_s <= elapsed:
                step = STEPS[next_step]
                step_times.append(now)
                if step.event == "vehicle":
                    vehicle = replace(vehicle, **step.changes)
                elif step.event == "pi_start":
                    pi = PiSide(board.port, scheme)
                elif step.event == "pi_stop":
                    pi.stop()
                    pi = None
                elif step.event == "noise":
                    for line in noise_lines(len(noise_sent)):
                        board.inject(line)
                        noise_sent.append(line.hex())
                        time.sleep(0.05)
                elif step.event == "reboot":
                    board.reboot(REBOOT_OFF_S)
                print(f"[{elapsed:5.1f} s] {step.label}", flush=True)
                next_step += 1
            if pi is not None:
                status = pi.tick(cube.messages(vehicle, now), now)
                if not pi_status or pi_status[-1][1] != status.name:
                    pi_status.append((now, status.name))
            time.sleep(TICK_S)
    finally:
        if pi is not None:
            pi.stop()
        board.close()

    step_times = [start] + step_times
    record = {
        "start": start,
        "end": start + END_S,
        "scheme": scheme.value,
        "brightness": BRIGHTNESS_PERCENT,
        "steps": [{"at": at, "label": step.label, "event": step.event,
                   "expect": step.expect.name if step.expect else None} for at, step in zip(step_times, STEPS)],
        "pi_status": pi_status,
        "noise": noise_sent,
        "boots": board.boots,
    }
    record["checks"] = check_run(board.logs(), record, scheme)
    (run_dir / "run.json").write_text(json.dumps(record, indent=1))
    return record


def status_at(pi_status: list, when: float) -> str | None:
    current = None
    for changed_at, status in pi_status:
        if changed_at <= when:
            current = status
    return current


def check_run(logs: list[Path], record: dict, scheme: NavScheme) -> dict:
    log = read_board_log(logs)
    checks = {"exact": check_exact(logs)}
    steps = record["steps"]
    step_ends = [step["at"] for step in steps[1:]] + [record["end"]]

    status_results = []
    for step, end in zip(steps, step_ends):
        if step["expect"] is not None:
            when = end - STATUS_CHECK_BEFORE_S
            decided = status_at(record["pi_status"], when)
            received = [line for at, _, _, line in log.received if at <= when]
            expected_line = with_checksum(scene_for(ArmStatus[step["expect"]], scheme).line(record["brightness"])).encode()
            status_results.append({"step": step["label"], "expect": step["expect"], "decided": decided,
                                   "board_line_matches": bool(received) and received[-1] == expected_line,
                                   "ok": decided == step["expect"] and bool(received)
                                   and received[-1] == expected_line})
    checks["status"] = {"ok": all(result["ok"] for result in status_results), "steps": status_results}

    silent = next(step for step in steps if step["event"] == "pi_stop")
    noise = next(step for step in steps if step["event"] == "noise")
    reboot = next(step for step in steps if step["event"] == "reboot")
    restart = steps[-1]
    silent_start = silent["at"] + WINDOW_MARGIN_S
    silent_end = noise["at"] - WINDOW_MARGIN_S
    silent_frames = [frame for frame in log.frames if silent_start <= frame.time_s < silent_end]
    silent_lines = [line for at, _, _, line in log.received if silent_start <= at < silent_end]
    frame_rate = len(silent_frames) / (silent_end - silent_start)
    checks["hold"] = {"ok": not silent_lines and frame_rate >= SILENT_MIN_FRAME_HZ, "frames_per_s": frame_rate,
                      "lines_received": len(silent_lines)}

    noise_replies = [reply for at, _, reply in log.replies if silent_end <= at < reboot["at"]]
    checks["noise"] = {"ok": len(noise_replies) == len(record["noise"])
                       and all(reply.startswith("ERR") for reply in noise_replies), "replies": noise_replies}

    second_boot_frames = [frame for frame in log.frames if frame.boot == 1]
    first_line_after = min(at for at, boot, _, _ in log.received if boot == 1)
    dark_until_pi = [frame for frame in second_boot_frames if frame.time_s < first_line_after]
    status_before_pi = [rgb for at, boot, rgb in log.status if boot == 1 and at < first_line_after]
    checks["reboot"] = {
        "ok": bool(dark_until_pi)
        and all(leds == [(0, 0, 0)] * 2 for frame in dark_until_pi for leds in frame.arms.values())
        and all(red == 0 and green == 0 for red, green, _ in status_before_pi)
        and max(blue for _, _, blue in status_before_pi) > 0
        and first_line_after - restart["at"] <= RESTORE_MAX_S,
        "dark_frames": len(dark_until_pi),
        "restored_after_pi_start_s": first_line_after - restart["at"],
    }
    checks["ok"] = all(check["ok"] for check in checks.values())
    return checks


def check_exact(logs: list[Path]) -> dict:
    """Replay each boot's received lines through the reference model, in log order, against every frame."""
    frames = 0
    mismatches = []
    boot = -1
    reference = ReferenceBoard()
    decoder = BoardDecoder()
    for path in logs:
        for record in path.read_text().splitlines():
            kind, *fields = record.split(" ")
            if kind == "B":
                boot += 1
                reference = ReferenceBoard()
                decoder = BoardDecoder()
            elif kind == "R":
                reference.receive_line(bytes.fromhex(fields[1]) if len(fields) > 1 else b"")
            elif kind == "F":
                board_ms = int(fields[0])
                decoder.feed_words([int(word, 16) for word in fields[1:]])
                frames += 1
                if not colors_match(decoder.colors(), reference.colors(board_ms)):
                    mismatches.append({"boot": boot, "board_ms": board_ms})
    return {"ok": frames > 0 and not mismatches, "frames": frames, "mismatches": mismatches[:20]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Fly the scripted arm-lights scenario through the simulator.")
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--scheme", choices=[scheme.value for scheme in NavScheme], default="freefly")
    args = parser.parse_args()

    record = run_flight(args.run_dir, NavScheme(args.scheme))
    checks = record["checks"]
    print(json.dumps(checks, indent=1))
    print(f"[lights-sim] {'PASS' if checks['ok'] else 'FAIL'}; logs in {args.run_dir}")
    sys.exit(0 if checks["ok"] else 1)


if __name__ == "__main__":
    main()
