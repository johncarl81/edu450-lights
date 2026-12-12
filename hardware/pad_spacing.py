"""Pad-to-pad copper spacing between different parts on different nets, ignoring courtyards.

The .kicad_dru's courtyard exemptions (layout.COURTYARD_OVERLAP_OK) let parts sit closer than their margins, so DRC's
courtyard check no longer guards a paste bridge between two parts. This gate does: every pair of SMD pads on the same
copper side, from different footprints and on different nets (or one unconnected), must be >= MIN_GAP_MM apart.
Pins of one part are its own footprint's business (fine-pitch ICs) and are not compared.

Usage (KiCad's Python): pad_spacing.py [board.kicad_pcb]   (default: the project board / LIGHTS_BOARD)
"""
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_pcb import BOARD_FILE, to_kit  # noqa: E402

MIN_GAP_MM = 0.2
# Accepted pairs (r6 fab review, note 2): U1's NC pins 7 and 23 beside the switching-loop caps C23 / C22, kept for
# the loop. A bridge to an NC pin is electrically harmless.
ACCEPTED = {frozenset(pair) for pair in (("C23.1", "U1.7"), ("C22.2", "U1.23"))}


def gap(shape_a, shape_b):
    """Smallest copper gap between two pad shapes, by bisection on SHAPE::Collide's clearance (to 0.1 um)."""
    low, high = 0, pcbnew.FromMM(1.0)
    if not shape_a.Collide(shape_b, high):
        return None
    while high - low > 100:
        middle = (low + high) // 2
        if shape_a.Collide(shape_b, middle):
            high = middle
        else:
            low = middle
    return pcbnew.ToMM(high)


def main():
    board = pcbnew.LoadBoard(str(Path(sys.argv[1]) if len(sys.argv) > 1 else BOARD_FILE))
    pads = []
    for footprint in board.GetFootprints():
        for pad in footprint.Pads():
            for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
                if pad.IsOnLayer(layer):
                    box = pad.GetBoundingBox()
                    box.Inflate(pcbnew.FromMM(MIN_GAP_MM))
                    pads.append((footprint.GetReference(), pad, layer, box, pad.GetEffectiveShape(layer)))
    failures = []
    for index, (ref_a, pad_a, layer_a, box_a, shape_a) in enumerate(pads):
        for ref_b, pad_b, layer_b, box_b, shape_b in pads[index + 1:]:
            same_net = pad_a.GetNetCode() == pad_b.GetNetCode() and pad_a.GetNetCode() > 0
            if ref_a == ref_b or layer_a != layer_b or same_net or not box_a.Intersects(box_b):
                continue
            distance = gap(shape_a, shape_b)
            names = frozenset((f"{ref_a}.{pad_a.GetNumber()}", f"{ref_b}.{pad_b.GetNumber()}"))
            if distance is not None and distance < MIN_GAP_MM and names in ACCEPTED:
                print(f"ok    {' - '.join(sorted(names))}: {distance:.3f} mm (accepted, NC pin)")
            elif distance is not None and distance < MIN_GAP_MM:
                x, y = to_kit(pad_a.GetPosition())
                failures.append(f"{ref_a}.{pad_a.GetNumber()} ({pad_a.GetNetname() or 'no net'}) - "
                                f"{ref_b}.{pad_b.GetNumber()} ({pad_b.GetNetname() or 'no net'}): {distance:.3f} mm "
                                f"on {board.GetLayerName(layer_a)} near ({x:.2f}, {y:.2f})")
    for line in failures:
        print("FAIL  " + line)
    print(f"pad spacing (different parts, different nets, >= {MIN_GAP_MM} mm): {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
