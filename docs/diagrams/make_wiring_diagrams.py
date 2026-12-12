"""Draw the wiring diagrams in docs/images/: a stock EDU-450, a 4-in-1 ESC stack, and the standalone TELEM adapter.

  uv run python docs/diagrams/make_wiring_diagrams.py
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle  # noqa: E402

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "images"

POWER = "#d62728"
GROUND = "#222222"
SIGNAL = "#1f77b4"
LED = "#2ca02c"
BACKUP = "#ff7f0e"
BOARD_FILL = "#e8f3e8"
BOX_FILL = "#f4f4f4"
NOTE = "#666666"

# Board geometry in diagram units, as seen from above with the aircraft's front at the top. Board millimetres (kit
# frame, +Y forward, board 44.4 x 41, no extension) map as x -> 8 + x * 4 / 44.4 and y -> 5.1 + y * 3 / 41.
# Rear edge: J3 (POWER2, GH6, mouth rearward) with J9 (USB-C) under it, and the J1 battery pads at the right.
# Front edge: J4 (UART, GH3, mouth forward) in the centre, SW1 (BOOTSEL) at the left, the J2 Pi 5 V pads at the right.
# J1 and J2 both have + inboard and GND outboard (R6).
BOARD = (6.0, 3.6, 4.0, 3.0)
MM = 4 / 44.4
J3_X = 8 - 1.2 * MM
J1_PLUS_X = 8 + 7.45 * MM
J1_GND_X = 8 + 10.55 * MM
J2_PLUS_X = 8 + 6.4 * MM
J2_GND_X = 8 + 10.4 * MM
J4_X = 8.0
SW1_X = 8 - 8.5 * MM


def box(axis, x, y, width, height, title, lines=(), fill=BOX_FILL, dashed=False):
    axis.add_patch(FancyBboxPatch((x, y), width, height, boxstyle="round,pad=0.02,rounding_size=0.12",
                                  facecolor=fill, edgecolor="#444444", linewidth=1.2,
                                  linestyle="--" if dashed else "-"))
    axis.text(x + width / 2, y + height - 0.22, title, ha="center", va="top", fontsize=10, fontweight="bold")
    for index, line in enumerate(lines):
        axis.text(x + width / 2, y + height - 0.58 - index * 0.3, line, ha="center", va="top", fontsize=8)


def port(axis, x, y, label, side):
    """A connector stub on the board's edge with its reference designator."""
    axis.add_patch(Rectangle((x - 0.17, y - 0.17), 0.34, 0.34, facecolor="white", edgecolor="#333333", zorder=3))
    offsets = {"top": (0, -0.32, "center", "top"), "bottom": (0, 0.32, "center", "bottom"),
               "left": (0.3, 0, "left", "center"), "right": (-0.3, 0, "right", "center")}
    dx, dy, ha, va = offsets[side]
    axis.text(x + dx, y + dy, label, ha=ha, va=va, fontsize=8.5, fontweight="bold", zorder=4)


def wire(axis, points, color, label=None, label_at=0, label_side="above", width=2.0, dashed=False):
    xs, ys = zip(*points)
    axis.plot(xs, ys, color=color, linewidth=width, solid_capstyle="round", linestyle="--" if dashed else "-",
              zorder=2)
    if label:
        (x0, y0), (x1, y1) = points[label_at], points[label_at + 1]
        offset = 0.14 if label_side == "above" else -0.14
        axis.text((x0 + x1) / 2, (y0 + y1) / 2 + offset, label, ha="center",
                  va="bottom" if label_side == "above" else "top", fontsize=7.5, color=color,
                  bbox=dict(facecolor="white", edgecolor="none", pad=0.5), zorder=5)


def fuse(axis, x, y):
    axis.add_patch(Rectangle((x - 0.35, y - 0.16), 0.7, 0.32, facecolor="#fff2b3", edgecolor="#333333", zorder=4))
    axis.text(x, y, "5 A", ha="center", va="center", fontsize=7.5, fontweight="bold", zorder=5)
    axis.text(x, y + 0.26, "inline blade fuse", ha="center", va="bottom", fontsize=7, color=NOTE, zorder=5)


def draw_board(axis):
    x, y, width, height = BOARD
    axis.add_patch(Rectangle((x, y), width, height, facecolor=BOARD_FILL, edgecolor="#2d6a2d", linewidth=1.6))
    axis.text(x + width / 2, y + height / 2 + 0.25, "Lights + power board", ha="center", fontsize=10.5,
              fontweight="bold")
    axis.text(x + width / 2, y + height / 2 - 0.15, "top view, front edge up", ha="center", fontsize=8, color=NOTE)
    axis.text(6.75, y + height + 0.3, "FRONT", ha="center", fontsize=8, color=NOTE)
    axis.text(6.75, y - 0.45, "REAR", ha="center", fontsize=8, color=NOTE)
    port(axis, J4_X, y + height, "J4", "top")
    port(axis, (J2_GND_X + J2_PLUS_X) / 2, y + height, "J2", "top")
    axis.add_patch(Circle((SW1_X, y + height - 0.2), 0.1, facecolor="white", edgecolor="#333333", zorder=3))
    axis.text(SW1_X, y + height - 0.38, "SW1", ha="center", va="top", fontsize=7, zorder=4)
    port(axis, J3_X, y, "J3 / J9*", "bottom")
    port(axis, (J1_GND_X + J1_PLUS_X) / 2, y, "J1", "bottom")
    port(axis, x, 5.8, "J6 FL", "left")
    port(axis, x, 4.4, "J7 BL", "left")
    port(axis, x + width, 5.8, "J5 FR", "right")
    port(axis, x + width, 4.4, "J8 BR", "right")


def draw_arms(axis):
    x, _, width, _ = BOARD
    for label, arm_x, arm_y, edge_x in (("FL arm LEDs", 3.3, 5.8, x), ("BL arm LEDs", 3.3, 4.4, x),
                                        ("FR arm LEDs", 11.6, 5.8, x + width), ("BR arm LEDs", 11.6, 4.4, x + width)):
        box(axis, arm_x - 0.95, arm_y - 0.3, 1.9, 0.6, label)
        start = arm_x + 0.95 if arm_x < x else arm_x - 0.95
        wire(axis, [(start, arm_y), (edge_x, arm_y)], LED)
    axis.text(4.7, 5.1, "JST-GH 7-pin, 1:1\n1 +5V  2 CLK  3 DATA\n4-6 NC  7 GND", ha="center", va="center",
              fontsize=7.5, color=LED)


def draw_pi(axis):
    box(axis, 12.2, 7.0, 3.4, 2.4, "Raspberry Pi", ("40-pin header", "UART3: dtoverlay=uart3"))
    wire(axis, [(J2_PLUS_X, 6.6), (J2_PLUS_X, 7.3), (12.2, 7.3)], POWER, "J2 5V+ → pins 2 + 4", 1, "below")
    wire(axis, [(J2_GND_X, 6.6), (J2_GND_X, 7.6), (12.2, 7.6)], GROUND, "J2 GND → pins 6 + 9", 1)
    wire(axis, [(J4_X, 6.6), (J4_X, 8.3), (12.2, 8.3)], SIGNAL,
         "J4 GH3 TX / RX / G → Pi pins 7 / 29 / 30", 1, width=1.4)


def draw_cube(axis, extra_lines=()):
    box(axis, 0.3, 0.4, 3.4, 1.9, "Flight controller", ("POWER2 (backup in)",) + tuple(extra_lines))
    wire(axis, [(J3_X, 3.6), (J3_X, 1.3), (3.7, 1.3)], BACKUP, "J3 GH6 → CLIK-Mate adapter lead → POWER2", 1,
         "below", dashed=True)


def draw_battery(axis, battery_line, source_title, source_lines):
    """Battery and its distribution at the rear right; J1 taps the battery side through the inline fuse."""
    box(axis, 12.2, 0.4, 3.4, 1.1, "Battery", (battery_line,))
    box(axis, 12.2, 2.0, 3.4, 1.3, source_title, source_lines)
    wire(axis, [(13.9, 1.5), (13.9, 2.0)], POWER, width=3)
    wire(axis, [(12.2, 2.75), (10.7, 2.75), (J1_PLUS_X, 2.75), (J1_PLUS_X, 3.6)], POWER, "J1 6S+", 1)
    wire(axis, [(12.2, 2.4), (J1_GND_X, 2.4), (J1_GND_X, 3.6)], GROUND, "J1 GND", 0, "below")
    fuse(axis, 11.3, 2.75)


def finish(axis, figure, title, notes, name):
    axis.set_xlim(0, 16)
    axis.set_ylim(-0.9, 10.4)
    axis.set_aspect("equal")
    axis.axis("off")
    axis.text(0.3, 10.2, title, fontsize=13, fontweight="bold", va="top")
    axis.text(0.3, -0.75, notes, fontsize=7.5, color=NOTE, va="bottom")
    legend = [("battery / +5 V", POWER), ("GND", GROUND), ("UART", SIGNAL), ("arm lights", LED),
              ("backup power", BACKUP)]
    for index, (label, color) in enumerate(legend):
        axis.plot([0.4, 0.8], [9.4 - index * 0.28] * 2, color=color, linewidth=2.5)
        axis.text(0.9, 9.4 - index * 0.28, label, fontsize=7.5, va="center")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    figure.savefig(OUTPUT_DIR / f"{name}.svg", bbox_inches="tight")
    figure.savefig(OUTPUT_DIR / f"{name}.png", bbox_inches="tight", dpi=110)
    plt.close(figure)


WARNING = ("Don't swap J1 and J2: J1 is 6S IN 25V (3.1 mm pitch), J2 is PI 5V OUT (4.0 mm). "
           "Both have + inboard.")


def stock_edu450() -> None:
    figure, axis = plt.subplots(figsize=(13, 9))
    draw_board(axis)
    draw_arms(axis)
    draw_pi(axis)
    draw_cube(axis, ("POWER1 stays on the PDB",))
    draw_battery(axis, "4S or 6S LiPo", "Hexsoon PDB-40A",
                 ("J1 taps its battery pads", "ESCs, POWER1 unchanged"))
    finish(axis, figure, "Stock EDU-450: keep the PDB, move the arm lights to the board",
           "* J9 (USB-C, flashing) is on the underside, under J3.  18 AWG for J1 and J2; J4 takes a GH3 lead.\n" + WARNING,
           "wiring_stock_edu450")


def four_in_one_stack() -> None:
    figure, axis = plt.subplots(figsize=(13, 9))
    draw_board(axis)
    draw_arms(axis)
    draw_pi(axis)
    draw_cube(axis, ("POWER1 from the power module",))
    draw_battery(axis, "6S LiPo, XT90", "Power module (PM02)",
                 ("→ 4-in-1 ESC, → POWER1", "J1 taps its battery side"))
    box(axis, 8.6, 0.45, 2.9, 1.05, "ESC battery input", ("ESC turned: at the rear",))
    wire(axis, [(12.2, 2.15), (11.85, 2.15), (11.85, 0.95), (11.5, 0.95)], POWER, width=3)
    axis.text(8.0, 9.6, "4-in-1 ESC above the board, turned 180°: M3 × 8 standoffs + 2 mm grommets", ha="center",
              fontsize=8, color=NOTE)
    finish(axis, figure, "6S rebuild: the board under a 30.5 mm 4-in-1 ESC stack",
           "* J9 (USB-C) is under J3: notch the printed ESC frame.  The turned ESC swaps its motors diagonally: remap "
           "them.\n" + WARNING,
           "wiring_4in1_stack")


def telem_adapter() -> None:
    figure, axis = plt.subplots(figsize=(9, 4.2))
    box(axis, 0.3, 0.3, 3.0, 3.6, "Flight controller", ("TELEM port", "JST-GH 6-pin"))
    box(axis, 6.0, 0.35, 2.6, 2.9, "Board J4", ("JST-GH 3-pin",), fill=BOARD_FILL)
    rows = (("1 +5V", None, "not connected"), ("2 TX", "1 TX (in)", SIGNAL), ("3 RX", "2 RX (out)", SIGNAL),
            ("4 CTS", None, "not connected"), ("5 RTS", None, "not connected"), ("6 GND", "3 G", GROUND))
    for index, (left, right, what) in enumerate(rows):
        y = 2.45 - index * 0.36
        axis.text(3.1, y, left, ha="right", va="center", fontsize=8.5)
        if right is None:
            axis.text(3.4, y, what, ha="left", va="center", fontsize=7.5, color=NOTE)
        else:
            axis.text(6.2, y, right, ha="left", va="center", fontsize=8.5)
            axis.plot([3.25, 6.1], [y, y], color=what, linewidth=2)
    axis.set_xlim(0, 9)
    axis.set_ylim(-0.3, 4.4)
    axis.set_aspect("equal")
    axis.axis("off")
    axis.text(0.3, 4.3, "Standalone mode (planned): TELEM lead → J4", fontsize=12, fontweight="bold", va="top")
    axis.text(0.3, -0.1, "ArduPilot: SERIALn_PROTOCOL 2, SERIALn_BAUD 115.  The board has its own 5 V; leave TELEM "
              "+5V unconnected.", fontsize=7.5, color=NOTE)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    figure.savefig(OUTPUT_DIR / "telem_adapter.svg", bbox_inches="tight")
    figure.savefig(OUTPUT_DIR / "telem_adapter.png", bbox_inches="tight", dpi=110)
    plt.close(figure)


def main() -> None:
    stock_edu450()
    four_in_one_stack()
    telem_adapter()


if __name__ == "__main__":
    main()
