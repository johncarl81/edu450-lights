"""The board protocol written down a second time, in Python, from the README rather than from renderer.cpp.

The simulator replays the lines the board received through this model and checks that the colours decoded
from the firmware's bitstream are exactly the colours the protocol says. Breathe uses float maths on both
sides, so it may differ by one count.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

ARMS = ("FR", "FL", "BL", "BR")
CHASE_POSITION = {"FR": 0, "BR": 1, "BL": 2, "FL": 3}
MAX_LEDS_PER_ARM = 16
LINE_MAX_CHARS = 250
MAX_DURATION_MS = 60000

Rgb = tuple[int, int, int]
OFF: Rgb = (0, 0, 0)


def line_checksum(body: bytes) -> int:
    checksum = 0
    for byte in body:
        checksum ^= byte
    return checksum


def with_checksum(body: str) -> str:
    return f"{body}*{line_checksum(body.encode('ascii')):02X}"


class ProtocolError(Exception):

    def __init__(self, code: int):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Pattern:
    kind: str = "X"
    color: Rgb = OFF
    background: Rgb = OFF
    on_ms: int = 0
    off_ms: int = 0
    phase_ms: int = 0
    period_ms: int = 0
    min_percent: int = 0
    step_ms: int = 0
    width: int = 1
    position: int = 0
    position_count: int = 0


def _number(text: str, minimum: int, maximum: int) -> int:
    if not text.isdigit() or len(text) > 6 or not minimum <= int(text) <= maximum:
        raise ProtocolError(4)
    return int(text)


def _color(text: str) -> Rgb:
    if len(text) != 6 or any(c not in "0123456789ABCDEF" for c in text):
        raise ProtocolError(3)
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def _target(text: str) -> tuple[list[str], int | None]:
    if text == "ALL":
        return list(ARMS), None
    if text[:2] not in ARMS:
        raise ProtocolError(2)
    if len(text) == 2:
        return [text[:2]], None
    if not text[2:].isdigit() or len(text) > 8 or int(text[2:]) >= MAX_LEDS_PER_ARM:
        raise ProtocolError(2)
    return [text[:2]], int(text[2:])


def _scale(color: Rgb, numerator: int, denominator: int) -> Rgb:
    return tuple((channel * numerator + denominator // 2) // denominator for channel in color)


class ReferenceBoard:

    def __init__(self, require_checksum: bool = True):
        self.require_checksum = require_checksum
        self.patterns = {arm: [Pattern()] * MAX_LEDS_PER_ARM for arm in ARMS}
        self.led_count = {arm: 2 for arm in ARMS}
        self.brightness = 30
        self.clock_khz = 400

    def receive_line(self, raw: bytes) -> str | None:
        """Apply one line (without its newline) and return the reply, or None for a blank line."""
        printable = [byte for byte in raw if 0x20 <= byte <= 0x7E or byte in (0x09, 0x0D)]
        # Whitespace past the limit (a terminal's CR) is not an overflow; anything else is.
        if any(byte not in (0x20, 0x09, 0x0D) for byte in printable[LINE_MAX_CHARS:]):
            return "ERR 6"
        if len(printable) < len(raw):
            return "ERR 7"
        text = raw.decode("ascii").upper().replace("\r", " ").replace("\t", " ")
        if not text.strip():
            return None
        star = raw.rfind(b"*")
        if star < 0 and self.require_checksum:
            return "ERR 9"
        if star >= 0:
            suffix = text[star + 1:].rstrip(" ")
            valid = len(suffix) == 2 and all(c in "0123456789ABCDEF" for c in suffix)
            if not valid or int(suffix, 16) != line_checksum(raw[:star]):
                return "ERR 8"
            text = text[:star]
        if not text.replace(";", " ").strip():
            return "ERR 10"
        saved = (dict((arm, list(leds)) for arm, leds in self.patterns.items()), dict(self.led_count),
                 self.brightness, self.clock_khz)
        try:
            for command in text.split(";"):
                tokens = command.split()
                if tokens:
                    self._apply(tokens)
        except ProtocolError as error:
            self.patterns, self.led_count, self.brightness, self.clock_khz = saved
            return f"ERR {error.code}"
        return "OK"

    def _apply(self, tokens: list[str]) -> None:
        name, arguments = tokens[0], tokens[1:]
        if len(tokens) > 8:
            raise ProtocolError(5)
        expected = {"?": (0, 0), "U": (0, 0), "L": (1, 1), "CLK": (1, 1), "N": (2, 2), "C": (2, 2), "K": (4, 6), "F": (3, 4),
                    "R": (3, 4), "X": (1, 1)}
        if name not in expected:
            raise ProtocolError(1)
        if not expected[name][0] <= len(arguments) <= expected[name][1]:
            raise ProtocolError(5)
        if name == "L":
            self.brightness = _number(arguments[0], 0, 100)
        elif name == "CLK":
            self.clock_khz = _number(arguments[0], 50, 500)
        elif name == "N":
            if arguments[0] not in ARMS:
                raise ProtocolError(2)
            self.led_count[arguments[0]] = _number(arguments[1], 0, MAX_LEDS_PER_ARM)
        elif name not in ("?", "U"):
            self._apply_pattern(name, arguments)

    def _apply_pattern(self, name: str, arguments: list[str]) -> None:
        arms, led = _target(arguments[0])
        pattern = Pattern(kind=name)
        if name != "X":
            pattern = replace(pattern, color=_color(arguments[1]))
        if name == "K":
            on_ms = _number(arguments[2], 0, MAX_DURATION_MS)
            off_ms = _number(arguments[3], 0, MAX_DURATION_MS)
            phase_ms = _number(arguments[4], 0, MAX_DURATION_MS) if len(arguments) > 4 else 0
            if on_ms + off_ms == 0:
                raise ProtocolError(4)
            background = _color(arguments[5]) if len(arguments) > 5 else OFF
            pattern = replace(pattern, on_ms=on_ms, off_ms=off_ms, phase_ms=phase_ms, background=background)
        elif name == "F":
            pattern = replace(pattern, period_ms=_number(arguments[2], 50, MAX_DURATION_MS),
                              min_percent=_number(arguments[3], 0, 100) if len(arguments) > 3 else 0)
        elif name == "R":
            pattern = replace(pattern, step_ms=_number(arguments[2], 10, MAX_DURATION_MS),
                              width=_number(arguments[3], 1, MAX_LEDS_PER_ARM) if len(arguments) > 3 else 1)
        for arm in arms:
            for index in range(MAX_LEDS_PER_ARM):
                if led is None or led == index:
                    placed = pattern
                    if len(arms) == len(ARMS):
                        placed = replace(pattern, position=CHASE_POSITION[arm], position_count=len(ARMS))
                    elif led is not None:
                        placed = replace(pattern, position=0, position_count=1)
                    self.patterns[arm][index] = placed

    def led_color(self, arm: str, index: int, board_ms: int) -> Rgb:
        pattern = self.patterns[arm][index]
        color = OFF
        if pattern.kind == "C":
            color = pattern.color
        elif pattern.kind == "K":
            period = pattern.on_ms + pattern.off_ms
            lit = (board_ms - pattern.phase_ms) % period < pattern.on_ms
            color = pattern.color if lit else pattern.background
        elif pattern.kind == "F":
            angle = 2 * math.pi * (board_ms % pattern.period_ms) / pattern.period_ms
            level = pattern.min_percent + (100 - pattern.min_percent) * 0.5 * (1 - math.cos(angle))
            color = _scale(pattern.color, int(level * 10 + 0.5), 1000)
        elif pattern.kind == "R":
            count = pattern.position_count or self.led_count[arm]
            position = pattern.position if pattern.position_count else index
            if count:
                head = (board_ms // pattern.step_ms) % count
                color = pattern.color if (head - position) % count < pattern.width else OFF
        return _scale(color, self.brightness, 100)

    def colors(self, board_ms: int) -> dict[str, list[Rgb]]:
        return {arm: [self.led_color(arm, index, board_ms) for index in range(self.led_count[arm])]
                for arm in ARMS}


def colors_match(decoded: dict[str, list[Rgb]], expected: dict[str, list[Rgb]], tolerance: int = 1) -> bool:
    """The first N LEDs of each arm show the expected colours, and any LEDs beyond N (which the board blanked at
    boot, or when N shrank) are dark."""
    return all(len(decoded[arm]) >= len(expected[arm])
               and all(abs(a - b) <= tolerance for got, want in zip(decoded[arm], expected[arm])
                       for a, b in zip(got, want))
               and all(led == OFF for led in decoded[arm][len(expected[arm]):])
               for arm in ARMS)
