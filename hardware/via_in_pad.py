"""List every via whose copper lands in an SMD pad (via-in-pad: JLC must epoxy fill and cap it, ORDER.md), plus the
board's via sizes, so ORDER.md's POFV note and the 1.0/0.6-via question can be checked after every re-route.
make_fab.sh writes the result to build/via_in_pad.txt.

Usage (KiCad's Python): via_in_pad.py [board.kicad_pcb]   (default: the project board / LIGHTS_BOARD)
"""
import collections
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_pcb import BOARD_FILE, to_kit  # noqa: E402


def main():
    board = pcbnew.LoadBoard(str(Path(sys.argv[1]) if len(sys.argv) > 1 else BOARD_FILE))
    # Paste-only sub-pads (the split EP apertures) have no copper: a via under them is counted on the copper pad.
    smd = [(footprint.GetReference(), pad) for footprint in board.GetFootprints() for pad in footprint.Pads()
           if pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and any(pad.IsOnLayer(layer) for layer in (pcbnew.F_Cu, pcbnew.B_Cu))]
    sizes = collections.Counter()
    hits = []
    for via in (item for item in board.Tracks() if item.GetClass() == "PCB_VIA"):
        diameter, drill = pcbnew.ToMM(via.GetWidth(pcbnew.F_Cu)), pcbnew.ToMM(via.GetDrillValue())
        sizes[(round(diameter, 2), round(drill, 2))] += 1
        radius = via.GetWidth(pcbnew.F_Cu) // 2
        # One line per via: a via on several pads (or on a pad split into copper sub-pads) is one fill.
        landed = sorted({f"{ref}.{pad.GetNumber()} ({'B' if pad.IsOnLayer(pcbnew.B_Cu) else 'F'}, {pad.GetNetname()})"
                         for ref, pad in smd if pad.HitTest(via.GetPosition(), radius)})
        if landed:
            x, y = to_kit(via.GetPosition())
            hits.append(f"{' + '.join(landed)}: via {diameter:.2f}/{drill:.2f} at ({x:.2f}, {y:.2f})")
    print("Via sizes (diameter/drill mm: count): "
          + ", ".join(f"{d:.2f}/{h:.2f}: {n}" for (d, h), n in sorted(sizes.items())))
    print(f"Vias in SMD pads: {len(hits)}")
    for line in sorted(hits):
        print("  " + line)


if __name__ == "__main__":
    main()
