"""Make the routed board JLC-compliant in place (run after routing, before make_fab.sh). Never re-places anything.

- Board setup rules and .kicad_dru from make_pcb.BOARD_RULES / write_rules() (JLC multilayer capabilities).
- Solder-mask web 0.10 mm.
- Silkscreen: footprint reference designators hidden (JLC places from the CPL; at this density they only overlap
  pads and each other), every footprint silk line at least 0.15 mm, the board's own labels 1.0 mm / 0.15 mm.
- Pours refilled; JLC's 6-layer stack written into the board setup (make_pcb.STACKUP).

Run: flatpak run --filesystem=/tmp --command=python3 org.kicad.KiCad jlc_prepare.py
"""
import json
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_pcb  # noqa: E402

SILK_LINE = 0.15
TEXT_HEIGHT = 1.0
TEXT_STROKE = 0.15

# J9's two locating pegs (USB4110 on the bottom, GCT drawing 2019-07-10 front view) reach about 0.62 mm into the
# board, about 1 mm short of the top of the 1.6 mm board. J3's GH6 housing over them on the top is safe, so
# exactly these two npth_inside_courtyard findings are excluded. Every other NPTH/courtyard case still fails DRC.
PEG_EXCLUSIONS = (("J9", "J3"),)


def patch_project():
    project = json.loads(make_pcb.PROJECT_FILE.read_text())
    project.setdefault("board", {}).setdefault("design_settings", {}).setdefault("rules", {}).update(
        make_pcb.BOARD_RULES)
    project["board"]["design_settings"]["drc_exclusions"] = peg_exclusions()
    make_pcb.PROJECT_FILE.write_text(json.dumps(project, indent=2) + "\n")
    make_pcb.write_rules()


def peg_exclusions():
    board = pcbnew.LoadBoard(str(make_pcb.BOARD_FILE))
    exclusions = []
    for peg_reference, courtyard_reference in PEG_EXCLUSIONS:
        courtyard = board.FindFootprintByReference(courtyard_reference)
        for pad in board.FindFootprintByReference(peg_reference).Pads():
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                position = pad.GetPosition()
                exclusions.append(f"npth_inside_courtyard|{position.x}|{position.y}|"
                                  f"{pad.m_Uuid.AsString()}|{courtyard.m_Uuid.AsString()}")
    return exclusions


def silk_layers():
    return (pcbnew.F_SilkS, pcbnew.B_SilkS)


def prepare_board():
    board = pcbnew.LoadBoard(str(make_pcb.BOARD_FILE))
    settings = board.GetDesignSettings()
    settings.m_SolderMaskMinWidth = pcbnew.FromMM(0.1)
    widened = hidden = 0
    for footprint in board.GetFootprints():
        reference = footprint.Reference()
        if reference.IsVisible() and reference.GetLayer() in silk_layers():
            reference.SetVisible(False)
            hidden += 1
        for item in footprint.GraphicalItems():
            if item.GetLayer() in silk_layers() and isinstance(item, pcbnew.PCB_SHAPE) \
                    and item.GetWidth() < pcbnew.FromMM(SILK_LINE):
                item.SetWidth(pcbnew.FromMM(SILK_LINE))
                widened += 1
    # The board's own labels: rebuilt from make_pcb.SILK_LABELS (1.0 mm / 0.15 mm).
    stale = [item for item in board.Drawings() if isinstance(item, pcbnew.PCB_TEXT) and item.GetLayer() in silk_layers()]
    for item in stale:
        board.Remove(item)
    make_pcb.add_silk(board)
    labels = len(make_pcb.SILK_LABELS)
    # Footprint silk that reaches past (or within 0.15 mm of) the board edge, e.g. the USB-C's outline where it
    # overhangs the rear extension: JLC clips it anyway; removing it keeps DRC clean.
    clipped = 0
    edge = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(edge, True)
    inset = pcbnew.SHAPE_POLY_SET(edge)
    inset.Deflate(pcbnew.FromMM(0.15 + SILK_LINE / 2), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, pcbnew.FromMM(0.01))
    for footprint in board.GetFootprints():
        doomed = []
        for item in footprint.GraphicalItems():
            if item.GetLayer() in silk_layers() and isinstance(item, pcbnew.PCB_SHAPE):
                box = item.GetBoundingBox()
                corners = [pcbnew.VECTOR2I(box.GetLeft(), box.GetTop()), pcbnew.VECTOR2I(box.GetRight(), box.GetBottom())]
                if not all(inset.Contains(corner) for corner in corners):
                    doomed.append(item)
        for item in doomed:
            footprint.Remove(item)
            clipped += 1
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(str(make_pcb.BOARD_FILE))
    make_pcb.write_stackup(make_pcb.BOARD_FILE)
    print(f"refdes hidden {hidden}, silk lines widened {widened}, labels {labels}, edge-clipped silk removed {clipped}")


def write_exclusions(exclusions):
    """Last, straight into the .kicad_pro: KiCad caches the project when a board is first loaded in this process
    and its board.Save() would write that cached copy (without them) back over the file."""
    project = json.loads(make_pcb.PROJECT_FILE.read_text())
    project.setdefault("board", {}).setdefault("design_settings", {})["drc_exclusions"] = exclusions
    make_pcb.PROJECT_FILE.write_text(json.dumps(project, indent=2) + "\n")


if __name__ == "__main__":
    patch_project()
    exclusions = peg_exclusions()
    prepare_board()
    write_exclusions(exclusions)
    print(f"DRC exclusions: {len(exclusions)} (J9 pegs over J3)")
