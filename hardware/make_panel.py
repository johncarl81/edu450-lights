"""JLC Standard PCBA panel for the lights + power board (KiKit).

JLC Standard PCBA (needed for parts on both sides) wants at least 70 x 70 mm, edge rails, tooling holes and
fiducials. The panel is 2 x 2 with the top row turned 180 degrees, so every board's rear extension (the USB-C mouth
overhangs it by 0.5 mm) faces the open top or bottom edge of the panel and nothing cuts past the receptacle.
- Rails left and right, 5 mm: 2 mm tooling holes and 1 mm fiducials (2 mm mask opening), 3.85 mm from the panel edge.
- Boards joined by 3 mm mouse-bite tabs only where the edge is clear: the side edges outboard of the arm-port GH
  sockets (|y| 16.5..17), and the front edge at the middle (the ESC capacitor's shadow) and outboard of the J1/J2
  solder pads (|x| 17.5). No tab touches the rear extension.

Run inside KiCad's Python with KiKit on the path (see make_fab.sh):
    python3 make_panel.py <board.kicad_pcb> <panel.kicad_pcb>
"""
import json
import subprocess
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_pcb import to_kicad  # noqa: E402

# (kit x, kit y, direction the tab leaves the board: "+x", "-x" or "+y")
TABS = [(22.2, 16.5, "+x"), (22.2, -17.0, "+x"), (-22.2, 16.5, "-x"), (-22.2, -17.0, "-x"),
        (0.0, 20.5, "+y"), (17.5, 20.5, "+y"), (-17.5, 20.5, "+y")]
TAB_WIDTH = "3mm"
ROTATION = {"+x": 0, "-x": 180, "+y": 90}       # KiCad rotation of KiKit's Tab arrow (points +x at 0)
INSET = 1.0                                     # tab origin this far inside the board edge

PRESET = {
    "layout": {"type": "grid", "rows": 2, "cols": 2, "hspace": "2mm", "vspace": "2mm", "rotation": "180deg",
               "alternation": "rows"},
    "tabs": {"type": "annotation", "tabfootprints": "kikit:Tab"},
    "cuts": {"type": "mousebites", "drill": "0.5mm", "spacing": "0.8mm", "offset": "0.25mm", "prolong": "0.5mm"},
    "framing": {"type": "railslr", "width": "5mm", "space": "2mm"},
    "tooling": {"type": "4hole", "hoffset": "3.85mm", "voffset": "5mm", "size": "2mm"},
    "fiducials": {"type": "4fid", "hoffset": "3.85mm", "voffset": "12mm", "coppersize": "1mm", "opening": "2mm"},
    "text": {"type": "simple", "text": "EDU-450 lights+power v1  JLCJLCJLCJLC", "anchor": "mt", "voffset": "1.2mm",
             "hjustify": "center", "width": "1.2mm", "height": "1.2mm"},
    "post": {"millradius": "1mm", "refillzones": True},
}


def add_tab_annotations(source, target):
    board = pcbnew.LoadBoard(str(source))
    library = str(Path(__import__("kikit").__file__).parent / "resources" / "kikit.pretty")
    for index, (x, y, direction) in enumerate(TABS):
        footprint = pcbnew.FootprintLoad(library, "Tab")
        footprint.SetReference(f"KIKIT_TAB{index + 1}")
        dx, dy = {"+x": (-INSET, 0), "-x": (INSET, 0), "+y": (0, -INSET)}[direction]
        footprint.SetPosition(to_kicad(x + dx, y + dy))
        footprint.SetOrientationDegrees(ROTATION[direction])
        for text in footprint.GraphicalItems():
            if isinstance(text, pcbnew.PCB_TEXT) and text.GetText().startswith("KIKIT:"):
                text.SetText(f"KIKIT: width: {TAB_WIDTH}")
        board.Add(footprint)
    board.Save(str(target))


def main():
    source, panel = Path(sys.argv[1]), Path(sys.argv[2])
    annotated = panel.with_name(panel.stem + "_src.kicad_pcb")
    add_tab_annotations(source, annotated)
    preset = panel.with_name("panel_preset.json")
    preset.write_text(json.dumps(PRESET, indent=1))
    subprocess.run([sys.executable, "-m", "kikit.ui", "panelize", "-p", str(preset), str(annotated), str(panel)],
                   check=True)
    board = pcbnew.LoadBoard(str(panel))
    box = board.GetBoardEdgesBoundingBox()
    print(f"panel {pcbnew.ToMM(box.GetWidth()):.1f} x {pcbnew.ToMM(box.GetHeight()):.1f} mm")


if __name__ == "__main__":
    main()
