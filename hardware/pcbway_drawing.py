"""Assembly drawing for PCBWay: fab_pcbway/assembly_drawing.pdf, page 1 top, page 2 bottom (seen from below).

Works on a copy of the routed board (build/assembly_drawing.kicad_pcb) with a title on each side. Each page shows
the fab layer: part outlines and reference designators. It also shows every pad sketched with its number (pin 1,
diode cathode = pad 1), DNP parts crossed out, and the board outline. The bottom page calls out J3, the POWER2
connector, which is the only connector on the bottom.

Run (KiCad's Python; make_fab.sh does this and the export):
    flatpak run --filesystem=$PWD --command=python3 org.kicad.KiCad pcbway_drawing.py
"""
import os
import subprocess
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_pcb import to_kicad  # noqa: E402

COPY = HERE / "build" / "assembly_drawing.kicad_pcb"
OUT = HERE / "fab_pcbway"
TOP_NOTE = ("EDU-450 lights + power board: TOP\nPin 1 / cathode = pad 1 (pad numbers shown)\n"
            "J1, J2, J4: bare pads, not populated\nJ3 = JST SM06B-GHS-TB, mouth to the rear edge\n"
            "C10-C17: DNP (crossed out)")
BOTTOM_NOTE = ("BOTTOM, seen from below (mirrored)\nJ9 = USB-C GCT USB4110 on the BOTTOM,\n"
               "mouth to the rear edge, shell flush with it\nPin 1 / cathode = pad 1")


def add_note(board, text, layer, mirrored):
    note = pcbnew.PCB_TEXT(board)
    note.SetText(text)
    note.SetLayer(layer)
    note.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(1.0), pcbnew.FromMM(1.0)))
    note.SetTextThickness(pcbnew.FromMM(0.15))
    note.SetPosition(to_kicad(0.0, 31.0))
    note.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
    note.SetMirrored(mirrored)
    board.Add(note)


def main():
    board = pcbnew.LoadBoard(os.environ.get("LIGHTS_BOARD", str(HERE / "lights_power_board.kicad_pcb")))
    add_note(board, TOP_NOTE, pcbnew.Cmts_User, False)
    add_note(board, BOTTOM_NOTE, pcbnew.Eco1_User, True)
    COPY.parent.mkdir(exist_ok=True)
    board.Save(str(COPY))
    OUT.mkdir(exist_ok=True)
    common = ["kicad-cli", "pcb", "export", "pdf", "--mode-single", "--sketch-pads-on-fab-layers",
              "--crossout-DNP-footprints-on-fab-layers", "--exclude-value", "--scale", "0", "--black-and-white"]
    pages = [(OUT / "build_top.pdf", "F.Fab,Edge.Cuts,Cmts.User", []),
             (OUT / "build_bottom.pdf", "B.Fab,Edge.Cuts,Eco1.User", ["--mirror"])]
    for path, layers, extra in pages:
        subprocess.run(common + extra + ["--layers", layers, "-o", str(path), str(COPY)], check=True,
                       stdout=subprocess.DEVNULL)
    print("assembly drawing pages:", ", ".join(str(path.name) for path, _, _ in pages))


if __name__ == "__main__":
    main()
