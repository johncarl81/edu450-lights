"""The companion computer → board serial protocol: one command line per scene, each with a checksum.

Every line ends in an NMEA-style *HH checksum (XOR of the bytes before the '*'); the board rejects lines without
one, so noise on the wire can't change a colour. The commands are documented in docs/protocol.md.
"""

from __future__ import annotations

# The board's J4 UART. On a Raspberry Pi that is UART3 (dtoverlay=uart3: GPIO4 TX, GPIO5 RX).
DEFAULT_PORT = "/dev/ttyAMA3"
BAUD = 115200
LINE_MAX_CHARS = 250

ARMS = ("FR", "FL", "BL", "BR")


def with_checksum(line: str) -> str:
    checksum = 0
    for byte in line.encode("ascii"):
        checksum ^= byte
    return f"{line}*{checksum:02X}"
