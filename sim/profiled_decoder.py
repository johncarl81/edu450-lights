"""Turn the board's output back into the colours each arm's ProfiLEDs show.

Two stages, so each can be checked against something independent:

1. pio_pin_states(): what lights.pio's `profiled` program does to the pins with a list of FIFO words: per
   bit-time, 2 cycles with the clock low and the data nibble on GP26..29, then 2 cycles with the clock high.
2. ArmDecoder: a chain of ProfiLEDs on one arm's clock and data. On each rising clock edge it shifts in one
   bit; a 1 while idle is a start bit, followed by blue, red and green (8 bits each, MSB first). Once at
   least one LED has arrived, 25 zeros in a row (an end frame) latch the update.

The decoder knows nothing about the firmware's encoder, only the ProfiLED framing that ArduPilot's
RCOutput.cpp uses (_set_profiled_rgb_data, _set_profiled_blank_frame).
"""

from __future__ import annotations

# Arm names in data-bit order: bit n is GP26+n. The board mounts rotated 180° in the frame, so GP26 (J5) drives
# the back-left arm (firmware/lights_firmware/renderer.h).
ARMS = ("BL", "BR", "FR", "FL")
BITS_PER_LED = 25
COLOR_BITS = 24
NIBBLES_PER_WORD = 8
NIBBLE_BITS = 4

Rgb = tuple[int, int, int]


def pio_pin_states(words: list[int], last_data: int = 0) -> list[tuple[int, int]]:
    """(clock, data nibble) for each half bit-time. The OSR shifts right, so the lowest nibble goes first.
    With the FIFO empty, `out` stalls with side-set 0: the clock rests low and the data keeps its last value."""
    states = []
    data = last_data
    for word in words:
        for nibble_index in range(NIBBLES_PER_WORD):
            data = (word >> (nibble_index * NIBBLE_BITS)) & 0xF
            states.append((0, data))
            states.append((1, data))
    states.append((0, data))
    return states


class ArmDecoder:
    """One arm's ProfiLED chain."""

    def __init__(self):
        self.leds: list[Rgb] = []
        self.updates = 0
        self._bits: list[int] | None = None
        self._zeros = 0
        self._incoming: list[Rgb] = []

    def clock_bit(self, bit: int) -> None:
        if self._bits is not None:
            self._bits.append(bit)
            if len(self._bits) == COLOR_BITS:
                value = int("".join(str(b) for b in self._bits), 2)
                blue, red, green = (value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF
                self._incoming.append((red, green, blue))
                self._bits = None
        elif bit:
            self._bits = []
            self._zeros = 0
        else:
            self._zeros += 1
            if self._zeros == BITS_PER_LED and self._incoming:
                self._latch()

    def _latch(self) -> None:
        count = len(self._incoming)
        # LEDs further down the chain than this update reached keep what they had.
        self.leds = self._incoming + self.leds[count:]
        self._incoming = []
        self.updates += 1


class BoardDecoder:
    """All four arms, fed the pin states of one shared clock and four data lines."""

    def __init__(self):
        self.arms = {arm: ArmDecoder() for arm in ARMS}
        self._clock = 0
        self._data = 0

    def feed_pin_states(self, states: list[tuple[int, int]]) -> None:
        for clock, data in states:
            if clock and not self._clock:
                for index, arm in enumerate(ARMS):
                    self.arms[arm].clock_bit((data >> index) & 1)
            self._clock = clock
            self._data = data

    def feed_words(self, words: list[int]) -> None:
        self.feed_pin_states(pio_pin_states(words, self._data))

    def colors(self) -> dict[str, list[Rgb]]:
        return {arm: list(decoder.leds) for arm, decoder in self.arms.items()}


def arm_dark(leds: list[Rgb]) -> bool:
    return all(led == (0, 0, 0) for led in leds)


def arm_shows(leds: list[Rgb], expected: list[Rgb]) -> bool:
    """The arm's first LEDs show expected, and any further down the chain (which the board blanks at boot and
    when N shrinks) are dark."""
    return leds[:len(expected)] == expected and arm_dark(leds[len(expected):])


def decode_words(words: list[int]) -> dict[str, list[Rgb]]:
    decoder = BoardDecoder()
    decoder.feed_words(words)
    return decoder.colors()
