"""Bond the GND pours to the In1 / In4 planes without touching any routing. Run on the routed board after the last
routing edit, then emi_checks.py (make_fab.sh runs it) must pass.

1. bond: every GND pour fragment on F.Cu, In2.Cu, In3.Cu and B.Cu gets GND vias (0.5/0.3) until it has 2, at spots
   clear of all other-net copper, pads and holes on every layer. Every via is through, so each one ties all six layers'
   GND together: the pours to both planes and In1 to In4. A fragment that can't take 2 gets a no-fill rule area
   ("UNBONDED_POUR") over it, so it is not poured at all rather than left as an antenna.
2. fence: a 0.5/0.3 GND via every FENCE_PITCH along the outline, FENCE_INSET inside it, wherever one fits (the arm
   connectors, J1/J2 and the rear extension's parts take much of the edge).

Usage (KiCad's Python): stitch_ground.py [board.kicad_pcb]   (default: the project board)
"""
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_pcb import BOARD_FILE  # noqa: E402

VIA = (0.5, 0.3)                       # diameter, drill (Ground class)
GAP = 0.2                              # via copper to other-net copper: >= every class clearance (0.1-0.2)
HOLE_GAP = 0.25                        # via drill to other holes (JLC hole-to-hole 0.2) and to other-net copper
EDGE = 0.3                             # copper to board edge (JLC)
SPACING = 0.9                          # mm between GND via centres
FENCE_PITCH = 1.5
FENCE_INSET = 0.8
SEARCH_STEP = 0.1
POUR_LAYERS = (pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.In3_Cu, pcbnew.B_Cu)    # In1 / In4 are the planes


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else BOARD_FILE
    board = pcbnew.LoadBoard(str(path))
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    items = list(board.Tracks())
    pads = [pad for footprint in list(board.GetFootprints()) for pad in footprint.Pads()]
    gnd = board.FindNet("GND")
    radius = pcbnew.FromMM(VIA[0] / 2)
    foreign = [item for item in items if item.GetNetname() != "GND"] + [p for p in pads if p.GetNetname() != "GND"]
    holes = [p for p in pads if p.GetAttribute() in (pcbnew.PAD_ATTRIB_NPTH, pcbnew.PAD_ATTRIB_PTH)]
    vias = [item.GetPosition() for item in items if item.GetClass() == "PCB_VIA"]
    anchors = [item.GetPosition() for item in items if item.GetClass() == "PCB_VIA" and item.GetNetname() == "GND"] \
        + [p.GetPosition() for p in pads if p.GetNetname() == "GND" and p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, True)
    inside = pcbnew.SHAPE_POLY_SET(outline)
    inside.Deflate(pcbnew.FromMM(EDGE) + radius, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, pcbnew.FromMM(0.01))
    added = []

    def legal(point, pour=None):
        if not inside.Contains(point) or (pour is not None and not pour.Contains(point)):
            return False
        if any(item.HitTest(point, radius + pcbnew.FromMM(GAP)) for item in foreign):
            return False
        if any(hole.HitTest(point, radius + pcbnew.FromMM(HOLE_GAP)) for hole in holes):
            return False
        return not any((point - other).EuclideanNorm() < pcbnew.FromMM(SPACING) for other in vias + added)

    def place(point):
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(point)
        via.SetWidth(pcbnew.FromMM(VIA[0]))
        via.SetDrill(pcbnew.FromMM(VIA[1]))
        via.SetNet(gnd)
        board.Add(via)
        added.append(point)

    # 1. bond every pour fragment with 2 vias
    unbonded = []
    for zone in [z for z in list(board.Zones()) if not z.GetIsRuleArea() and z.GetNetname() == "GND"
                 and z.GetLayer() in POUR_LAYERS]:
        fill = zone.GetFilledPolysList(zone.GetLayer())
        for index in range(fill.OutlineCount()):
            fragment = pcbnew.SHAPE_POLY_SET(fill.COutline(index))
            have = sum(1 for point in anchors + added if fragment.Contains(point))
            core = pcbnew.SHAPE_POLY_SET(fragment)
            core.Deflate(radius, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, pcbnew.FromMM(0.01))
            box = fragment.BBox()
            step = pcbnew.FromMM(SEARCH_STEP)
            x = box.GetLeft()
            while have < 2 and x <= box.GetRight():
                y = box.GetTop()
                while have < 2 and y <= box.GetBottom():
                    point = pcbnew.VECTOR2I(x, y)
                    if legal(point, core):
                        place(point)
                        have += 1
                    y += step
                x += step
            if have < 2:
                unbonded.append((zone.GetLayer(), fragment))
    for layer, fragment in unbonded:
        area = pcbnew.ZONE(board)
        area.SetIsRuleArea(True)
        area.SetDoNotAllowZoneFills(True)
        for setter in (area.SetDoNotAllowTracks, area.SetDoNotAllowVias, area.SetDoNotAllowPads,
                       area.SetDoNotAllowFootprints):
            setter(False)
        area.SetZoneName("UNBONDED_POUR")
        area.SetLayer(layer)
        area.Outline().AddOutline(fragment.COutline(0))
        board.Add(area)
    bonded_vias = len(added)

    # 2. edge fence
    chain = outline.Outline(0)
    fence = pcbnew.SHAPE_POLY_SET(outline)
    fence.Deflate(pcbnew.FromMM(FENCE_INSET), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, pcbnew.FromMM(0.01))
    path_chain = fence.Outline(0)
    length = pcbnew.ToMM(path_chain.Length())
    for index in range(int(length / FENCE_PITCH)):
        point = path_chain.PointAlong(pcbnew.FromMM(index * FENCE_PITCH))
        if legal(point):
            place(point)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(str(path))
    print(f"stitch_ground: {bonded_vias} bonding vias, {len(added) - bonded_vias} fence vias, "
          f"{len(unbonded)} fragment(s) left unpoured (UNBONDED_POUR)")


if __name__ == "__main__":
    main()
