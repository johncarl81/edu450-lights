"""edu450-lights: drive the EDU-450 lights + power board from a companion computer.

  edu450-lights run --mavlink /dev/serial0 --baud 921600       # arm lights follow the autopilot
  edu450-lights run --mavlink tcp:127.0.0.1:5760 --scheme aviation
  edu450-lights scene armed                                    # show one status's scene (bench test)
  edu450-lights scene --list
  edu450-lights send "L 40;C ALL FF0000" "?"                   # raw command lines; the checksum is added
  edu450-lights flash firmware.uf2                             # update the board's firmware over its UART
"""

from __future__ import annotations

import argparse
import signal
import sys
import time
import zlib
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator

import serial
from pymavlink import mavutil

from edu450_lights.autopilot import (
    DISCOVERY_S,
    STREAM_REFRESH_S,
    autopilots_seen,
    is_autopilot,
    read_config,
    request_streams,
    wait_for_autopilot,
)
from edu450_lights.board_lock import BOARD_LOCK_PATH, LOCK_WAIT_S, LockUnavailableError, hold_board
from edu450_lights.flash import LINK_RELEASE_S, BoardPort, FlashError, load_image, update_board
from edu450_lights.link import ArmLightLink, check_scenes
from edu450_lights.mavlink_state import STATE_MESSAGES, VehicleState, expire_stale, link_lost, update_state
from edu450_lights.protocol import BAUD, DEFAULT_PORT, LINE_MAX_CHARS, with_checksum
from edu450_lights.scenes import DEFAULT_BRIGHTNESS_PERCENT, ArmStatus, NavScheme, arm_status_for, scene_for

DEFAULT_MAVLINK = "/dev/serial0"
# ArduPilot's default for a TELEM port (SERIALn_BAUD = 57).
DEFAULT_MAVLINK_BAUD = 57600
HEARTBEAT_WAIT_S = 5.0
RECEIVE_TIMEOUT_S = 0.5
REPLY_TIMEOUT_S = 0.5


def status_slug(status: ArmStatus) -> str:
    return status.name.lower().replace("_", "-")


STATUSES = {status_slug(status): status for status in ArmStatus}


class BoardBusyError(Exception):
    pass


def log(text: str) -> None:
    print(f"[edu450-lights] {text}", flush=True)


def brightness(value: str) -> int:
    percent = int(value)
    if not 0 <= percent <= 100:
        raise argparse.ArgumentTypeError("brightness is a percentage, 0-100")
    return percent


@contextmanager
def board_session(port: str, lock_path: str, wait_s: float = LOCK_WAIT_S) -> Iterator[serial.Serial]:
    """The board's UART to ourselves: take the lock, so a running `edu450-lights run` lets go of the port and can't
    swallow the board's replies, then open it. `run` resumes, and restores its own scene, when this ends."""
    try:
        with hold_board(lock_path, wait_s):
            time.sleep(LINK_RELEASE_S)
            with serial.Serial(port, BAUD, timeout=0, write_timeout=0.5) as board:
                board.reset_input_buffer()
                yield board
    except TimeoutError as e:
        raise BoardBusyError(f"{e}: a firmware update or another command is using the board") from e


def line_problem(line: str) -> str | None:
    """Why a command line can't be sent as typed, or None. The checksum is added here, so the line has none."""
    if not line.strip():
        return "blank line"
    if not line.isascii() or not line.isprintable():
        return "only printable ASCII is allowed (no newlines or control characters)"
    if "*" in line:
        return "no '*': the checksum is added for you"
    if len(with_checksum(line)) > LINE_MAX_CHARS:
        return f"too long: {LINE_MAX_CHARS - 3} characters at most"
    return None


def send_lines(board, lines: list[str], output: Callable[[str], None] = log) -> int:
    """Send each line with its checksum and report the board's reply. Returns how many were rejected."""
    reader = BoardPort(board, output)
    rejected = 0
    for line in lines:
        reader.send_line(line)
        reply = reader.read_line(REPLY_TIMEOUT_S)
        if reply is None or reply.startswith("ERR"):
            rejected += 1
        output(f"{line}  ->  {reply if reply is not None else 'no reply'}")
    return rejected


def run(args: argparse.Namespace) -> int:
    """Follow the autopilot's state over MAVLink and keep the arms showing it, until stopped."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    scheme = NavScheme(args.scheme)
    log(f"autopilot on {args.mavlink} @ {args.baud} baud; board on {args.port}")
    try:
        check_scenes([scene_for(status, scheme) for status in ArmStatus], args.brightness)
    except ValueError as e:
        log(f"ERROR: {e}")
        return 2
    conn = mavutil.mavlink_connection(args.mavlink, baud=args.baud)
    link = ArmLightLink(args.port, args.brightness, lock_path=args.lock_path)

    def show(status: ArmStatus) -> None:
        link.update(scene_for(status, scheme), time.monotonic())

    try:
        show(ArmStatus.LINK_LOST)
        while wait_for_autopilot(conn, HEARTBEAT_WAIT_S, args.sysid) is None:
            log("waiting for an autopilot heartbeat..." if args.sysid is None
                else f"waiting for a heartbeat from autopilot sysid {args.sysid}...")
            show(ArmStatus.LINK_LOST)
        log(f"autopilot sysid={conn.target_system} compid={conn.target_component}")
        # Something is there: not ready until its state arrives, rather than "link lost" while the parameters load.
        show(ArmStatus.NOT_READY)
        if args.sysid is None:
            others = autopilots_seen(conn, DISCOVERY_S) - {conn.target_system}
            if others:
                log(f"ERROR: several autopilots on this link (sysid {conn.target_system}, "
                    f"{', '.join(str(sysid) for sysid in sorted(others))}); choose one with --sysid")
                show(ArmStatus.LINK_LOST)
                return 2
        config = read_config(conn)
        log(f"e-stop channel={config.estop_channel} battery low={config.battery_low_volts or 0:.2f} V "
            f"arm={config.battery_arm_volts or 0:.2f} V")
        state = VehicleState(last_heartbeat=time.monotonic())
        shown = None
        warned_sysids: set[int] = set()
        next_stream_request = 0.0
        while True:
            now = time.monotonic()
            if now >= next_stream_request:
                request_streams(conn)
                next_stream_request = now + STREAM_REFRESH_S
            msg = conn.recv_match(type=STATE_MESSAGES, blocking=True, timeout=RECEIVE_TIMEOUT_S)
            now = time.monotonic()
            if msg is not None and msg.get_srcSystem() == conn.target_system \
                    and msg.get_srcComponent() == conn.target_component:
                was_lost = link_lost(state, now)
                update_state(state, config, msg, now)
                if was_lost and not link_lost(state, now):
                    # The autopilot is back, perhaps rebooted, which forgets message-interval requests.
                    request_streams(conn)
                    next_stream_request = now + STREAM_REFRESH_S
            elif msg is not None and msg.get_type() == "HEARTBEAT" and args.sysid is None and is_autopilot(msg) \
                    and msg.get_srcSystem() not in warned_sysids:
                warned_sysids.add(msg.get_srcSystem())
                log(f"WARNING: another autopilot (sysid {msg.get_srcSystem()}) is on this link; ignoring it. "
                    f"Pass --sysid {conn.target_system} to make the choice explicit")
            expire_stale(state, now)
            status = arm_status_for(state, config, now)
            if status != shown:
                log(status.value)
                shown = status
            link.update(scene_for(status, scheme), now)
    except (KeyboardInterrupt, SystemExit):
        log("stopping")
    finally:
        # The board keeps the last scene: leave the arms showing the last word rather than blanking the
        # lights of a vehicle that may still be flying.
        link.close()
    return 0


def scene(args: argparse.Namespace) -> int:
    if args.list:
        for slug, status in STATUSES.items():
            print(f"{slug:16} {status.value}")
        return 0
    if args.status is None:
        log("name a status, or --list them")
        return 2
    line = scene_for(STATUSES[args.status], NavScheme(args.scheme)).line(args.brightness)
    with board_session(args.port, args.lock_path) as board:
        return 1 if send_lines(board, [line]) else 0


def send(args: argparse.Namespace) -> int:
    problems = [(line, line_problem(line)) for line in args.lines]
    for line, problem in problems:
        if problem is not None:
            log(f"not sent: {line!r}: {problem}")
    if any(problem is not None for _, problem in problems):
        return 2
    with board_session(args.port, args.lock_path) as board:
        return 1 if send_lines(board, args.lines) else 0


def flash(args: argparse.Namespace) -> int:
    image = load_image(args.image)
    log(f"{args.image}: {len(image)} bytes, CRC32 {zlib.crc32(image):08X}")
    try:
        result = update_board(args.port, args.baud, image, args.recover, args.lock_path, log)
    except (FlashError, TimeoutError, LockUnavailableError, serial.SerialException) as e:
        log(f"FAILED: {e}")
        return 1
    log(f"done: {result.image_bytes} bytes in {result.seconds:.1f} s, {result.resends} resends; "
        f"board booted image {result.booted_crc:08X}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="edu450-lights",
                                     description="Drive the EDU-450 lights + power board from a companion computer.",
                                     formatter_class=argparse.RawDescriptionHelpFormatter,
                                     epilog="\n".join(__doc__.split("\n")[2:]))
    commands = parser.add_subparsers(dest="command", required=True)

    def board_options(command: argparse.ArgumentParser) -> None:
        command.add_argument("--port", default=DEFAULT_PORT, help=f"The board's UART (default: {DEFAULT_PORT})")
        command.add_argument("--lock-path", default=BOARD_LOCK_PATH,
                             help=f"Lock shared by every program using the board (default: {BOARD_LOCK_PATH})")

    def look_options(command: argparse.ArgumentParser) -> None:
        command.add_argument("--scheme", choices=[scheme.value for scheme in NavScheme],
                             default=NavScheme.FREEFLY.value,
                             help="Orientation colours: freefly (front green, rear red) or aviation "
                                  "(left red, right green, white aft) (default: freefly)")
        command.add_argument("--brightness", type=brightness, default=DEFAULT_BRIGHTNESS_PERCENT, metavar="PERCENT",
                             help=f"LED brightness, 0-100 (default: {DEFAULT_BRIGHTNESS_PERCENT})")

    run_command = commands.add_parser("run", help="Arm lights follow the autopilot's state over MAVLink")
    run_command.add_argument("--mavlink", default=DEFAULT_MAVLINK,
                             help=f"Serial device or pymavlink connection string (default: {DEFAULT_MAVLINK})")
    run_command.add_argument("--sysid", type=int, metavar="ID",
                             help="Follow only the autopilot with this MAVLink system ID (default: the first one "
                                  "heard; refuses to start if several are on the link)")
    run_command.add_argument("--baud", type=int, default=DEFAULT_MAVLINK_BAUD,
                             help=f"Baud rate of a serial MAVLink port (default: {DEFAULT_MAVLINK_BAUD})")
    board_options(run_command)
    look_options(run_command)
    run_command.set_defaults(handler=run)

    scene_command = commands.add_parser("scene", help="Show one status's scene, as `run` would")
    scene_command.add_argument("status", nargs="?", choices=list(STATUSES), metavar="STATUS",
                               help="One of: " + ", ".join(STATUSES))
    scene_command.add_argument("--list", action="store_true", help="List the statuses and what they mean")
    board_options(scene_command)
    look_options(scene_command)
    scene_command.set_defaults(handler=scene)

    send_command = commands.add_parser("send", help="Send raw command lines (docs/protocol.md); adds the checksum")
    send_command.add_argument("lines", nargs="+", metavar="LINE", help='e.g. "L 40;C ALL FF0000" or "?"')
    board_options(send_command)
    send_command.set_defaults(handler=send)

    flash_command = commands.add_parser("flash", help="Update the board's firmware over its UART")
    flash_command.add_argument("image", type=Path, help="firmware.bin or firmware.uf2 from the PlatformIO build")
    flash_command.add_argument("--baud", type=int, default=BAUD, help=f"Baud rate (default: {BAUD})")
    flash_command.add_argument("--recover", action="store_true",
                               help="Wait for the board to boot (power-cycle it) and catch it in its boot window")
    board_options(flash_command)
    flash_command.set_defaults(handler=flash)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    try:
        sys.exit(args.handler(args))
    except (BoardBusyError, LockUnavailableError, serial.SerialException) as e:
        log(f"ERROR: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
