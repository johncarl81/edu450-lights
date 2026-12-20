"""EMI checks on the outer GND pours, run by make_fab.sh after power_checks.py; any failure aborts the fab build.
Read-only: pours are refilled in memory, the board file is never saved.

1. Pours: GND fill on F.Cu, B.Cu, In2.Cu and In3.Cu, area as % of the board, and every fragment of it bonded to the In1 / In4
   planes by at least 2 GND vias (or through-hole GND pads; every via is through, so it ties all four GND layers).
   A fragment with fewer is an antenna, not a ground.
2. Stitching density: no point of an outer GND pour farther than MAX_STITCH_DISTANCE from a GND via.
3. Edge fence: GND vias within 1.5 mm of the outline, and the longest stretch of edge without one (reported).
4. Hot loops: GND copper on each inner layer under the SW1/SW2 copper and the input-capacitor loops of U1 and U2.
   Both converters sit on B.Cu. On the 6-layer stack the In4 plane is 0.1 mm above them; In3 and In2 keep the
   4-layer rule (review 2026-12-07) as well: >= MIN_INNER_UNDER GND on In2, In3 and In4 there, and no other net's
   track on In2 or In3 crossing it (In1 is reported).
5. Feedback nodes: no track on In3 under the FB1 / FB2 divider copper (John's 6-layer rule, 2026-12-07).

Run: flatpak run --filesystem=$PWD --command=python3 org.kicad.KiCad emi_checks.py
"""
import functools
import math
import sys
from pathlib import Path

import pcbnew

print = functools.partial(print, flush=True)       # sections reach the log even if KiCad's Python aborts later
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_pcb import BOARD_FILE  # noqa: E402

INNER = {"In1": pcbnew.In1_Cu, "In2": pcbnew.In2_Cu, "In3": pcbnew.In3_Cu, "In4": pcbnew.In4_Cu}
MIN_VIAS_PER_FRAGMENT = 2
MAX_STITCH_DISTANCE = 5.0              # mm: from any outer-pour point to the nearest GND via
SAMPLE = 0.25                          # mm grid for the distance and coverage sampling
FENCE_BAND = 1.5                       # mm from the outline that counts as the edge fence
MIN_INNER_UNDER = 0.95                 # GND share on In2 / In3 / In4 under each hot loop
FEEDBACK_NODES = ("FB1", "FB2")
HOT_LOOPS = {"SW1 node": ("SW1", None), "SW2 node": ("SW2", None),
             "U1 input loop (C22/C20 to PVIN/PGND)": (None, ("U1", "C22", "C20")),
             "U2 input loop (C33/C31/C32 to VIN/GND)": (None, ("U2", "C33", "C31", "C32"))}


def mm(value):
    return pcbnew.ToMM(value)


def ground_anchors(board):
    items = list(board.Tracks())
    vias = [item.GetPosition() for item in items if item.GetClass() == "PCB_VIA" and item.GetNetname() == "GND"]
    pads = [pad.GetPosition() for footprint in board.GetFootprints() for pad in footprint.Pads()
            if pad.GetNetname() == "GND" and pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
    return vias, pads


def outer_pours(board, vias, pads, outline_area):
    failures, fills = [], {}
    print("1. GND pours (outer and the In2 / In3 signal layers)")
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.In2_Cu, pcbnew.In3_Cu):
        fill = pcbnew.SHAPE_POLY_SET()
        for zone in list(board.Zones()):
            if not zone.GetIsRuleArea() and zone.GetNetname() == "GND" and zone.IsOnLayer(layer):
                fill.BooleanAdd(zone.GetFilledPolysList(layer))
        fills[layer] = fill
        weak = []
        for index in range(fill.OutlineCount()):
            fragment = pcbnew.SHAPE_POLY_SET(fill.COutline(index))
            anchors = sum(1 for point in vias + pads if fragment.Contains(point))
            if anchors < MIN_VIAS_PER_FRAGMENT:
                box = fragment.BBox()
                weak.append((mm(box.GetCenter().x) - 100, 100 - mm(box.GetCenter().y), anchors,
                             fragment.Area() / 1e12))
        name = board.GetLayerName(layer)
        print(f"   {name}: {fill.Area() / 1e12 / outline_area:5.1%} of the board, {fill.OutlineCount()} fragment(s), "
              f"{len(weak)} with < {MIN_VIAS_PER_FRAGMENT} GND vias")
        for x, y, anchors, area in weak:
            print(f"      fragment near ({x:.2f}, {y:.2f}), {area:.2f} mm2: {anchors} via(s)")
            failures.append(f"{name} GND fragment near ({x:.2f}, {y:.2f}), {area:.2f} mm2: {anchors} via(s) to the planes")
    return failures, fills


def stitching(board, fills, vias):
    failures = []
    print(f"\n2. Stitching: {len(vias)} GND vias")
    points = [(mm(v.x), mm(v.y)) for v in vias]
    for layer, fill in fills.items():
        box = fill.BBox()
        worst, where, samples = 0.0, None, 0
        x = box.GetLeft()
        step = pcbnew.FromMM(SAMPLE)
        while x <= box.GetRight():
            y = box.GetTop()
            while y <= box.GetBottom():
                point = pcbnew.VECTOR2I(x, y)
                if fill.Contains(point):
                    samples += 1
                    distance = min(math.dist((mm(x), mm(y)), p) for p in points) if points else math.inf
                    if distance > worst:
                        worst, where = distance, (mm(x) - 100, 100 - mm(y))
                y += step
            x += step
        name = board.GetLayerName(layer)
        print(f"   {name}: farthest pour point from a GND via {worst:.2f} mm at ({where[0]:.2f}, {where[1]:.2f}) "
              f"[limit {MAX_STITCH_DISTANCE} mm]")
        if worst > MAX_STITCH_DISTANCE:
            failures.append(f"{name}: pour point {worst:.2f} mm from the nearest GND via at "
                            f"({where[0]:.2f}, {where[1]:.2f})")
    return failures


def edge_fence(board, vias):
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, True)
    chain = outline.Outline(0)
    band = pcbnew.FromMM(FENCE_BAND)
    segments = [chain.CSegment(index) for index in range(chain.SegmentCount())]

    def edge_distance(point):                      # chain.Distance() is 0 anywhere inside a closed outline
        return min(segment.Distance(point) for segment in segments)

    fence = [v for v in vias if edge_distance(v) <= band]
    # Longest stretch of edge with no fence via within FENCE_BAND + 1 mm, sampled every 0.5 mm along the outline.
    gap = longest = 0.0
    step = 0.5
    perimeter = mm(chain.Length())
    for index in range(int(perimeter / step) + 1):
        point = chain.PointAlong(pcbnew.FromMM(index * step))
        near = any((point - v).EuclideanNorm() <= band + pcbnew.FromMM(1.0) for v in fence)
        gap = 0.0 if near else gap + step
        longest = max(longest, gap)
    print(f"\n3. Edge fence: {len(fence)} GND vias within {FENCE_BAND} mm of the outline (perimeter {perimeter:.0f} mm); "
          f"longest edge stretch without one: {longest:.1f} mm")
    return []


def ground_fill(board, layer):
    fill = pcbnew.SHAPE_POLY_SET()
    for zone in list(board.Zones()):
        if not zone.GetIsRuleArea() and zone.GetNetname() == "GND" and zone.IsOnLayer(layer):
            fill.BooleanAdd(zone.GetFilledPolysList(layer))
    return fill


def box_poly(left, top, right, bottom):
    poly = pcbnew.SHAPE_POLY_SET()
    poly.NewOutline()
    for x, y in ((left, top), (right, top), (right, bottom), (left, bottom)):
        poly.Append(int(x), int(y))
    return poly


def hot_loops(board):
    print("\n4. Hot loops: share of the loop's footprint with GND copper directly beneath, In1 / In2 / In3 / In4")
    planes = {name: ground_fill(board, layer) for name, layer in INNER.items()}
    footprints = {f.GetReference(): f for f in list(board.GetFootprints())}
    tracks = list(board.Tracks())
    failures = []
    for label, (net, refs) in HOT_LOOPS.items():
        region = pcbnew.SHAPE_POLY_SET()
        if net:
            # The node's copper as the union of its tracks' bounding rectangles (TransformShapeToPolygon crashes
            # KiCad 10's Python here): a slight overestimate for diagonal segments, so the share is conservative.
            for track in tracks:
                if track.GetNetname() == net and track.GetClass() == "PCB_TRACK":
                    bounds = track.GetBoundingBox()
                    region.BooleanAdd(box_poly(bounds.GetLeft(), bounds.GetTop(), bounds.GetRight(), bounds.GetBottom()))
        else:
            xs, ys = [], []
            for ref in refs:
                for pad in footprints[ref].Pads():
                    if pad.GetNetname() in ("VIN_PI", "VIN_BKP", "GND"):
                        bounds = pad.GetBoundingBox()
                        xs += [int(bounds.GetLeft()), int(bounds.GetRight())]
                        ys += [int(bounds.GetTop()), int(bounds.GetBottom())]
            region = box_poly(min(xs), min(ys), max(xs), max(ys))
        shares = {}
        for name, plane in planes.items():
            under = pcbnew.SHAPE_POLY_SET(region)
            under.BooleanIntersection(plane)
            shares[name] = under.Area() / region.Area() if region.Area() else 0
        crossing = crossing_tracks(tracks, region, (pcbnew.In2_Cu, pcbnew.In3_Cu), net)
        print(f"   {label}: " + ", ".join(f"{name} {share:.0%}" for name, share in shares.items())
              + (f"; In2/In3 tracks under it: {', '.join(crossing)}" if crossing else ""))
        for name in ("In2", "In3", "In4"):
            if shares[name] < MIN_INNER_UNDER:
                failures.append(f"{label}: only {shares[name]:.0%} {name} GND under it (min {MIN_INNER_UNDER:.0%})")
        if crossing:
            failures.append(f"{label}: In2/In3 tracks under it ({', '.join(crossing)})")
    return failures


def crossing_tracks(tracks, region, layers, own_net=None):
    """Other nets' tracks on the given layers with an end inside, or passing through, the region."""
    names = set()
    for track in tracks:
        if track.GetClass() != "PCB_TRACK" or track.GetLayer() not in layers or track.GetNetname() in ("GND", own_net):
            continue
        start, end = track.GetStart(), track.GetEnd()
        steps = max(1, int(pcbnew.ToMM((end - start).EuclideanNorm()) / 0.1))
        if any(region.Collide(pcbnew.VECTOR2I(int(start.x + (end.x - start.x) * k / steps),
                                              int(start.y + (end.y - start.y) * k / steps)))
               for k in range(steps + 1)):
            names.add(f"{track.GetNetname()} ({'In2' if track.GetLayer() == pcbnew.In2_Cu else 'In3'})")
    return sorted(names)


def feedback_nodes(board):
    print("\n5. Feedback nodes: tracks on In3 under the FB1 / FB2 copper")
    tracks = list(board.Tracks())
    footprints = list(board.GetFootprints())
    failures = []
    for net in FEEDBACK_NODES:
        region = pcbnew.SHAPE_POLY_SET()
        for track in tracks:
            if track.GetNetname() == net and track.GetClass() == "PCB_TRACK":
                bounds = track.GetBoundingBox()
                region.BooleanAdd(box_poly(bounds.GetLeft(), bounds.GetTop(), bounds.GetRight(), bounds.GetBottom()))
        for footprint in footprints:
            for pad in footprint.Pads():
                if pad.GetNetname() == net:
                    bounds = pad.GetBoundingBox()
                    region.BooleanAdd(box_poly(bounds.GetLeft(), bounds.GetTop(), bounds.GetRight(), bounds.GetBottom()))
        crossing = crossing_tracks(tracks, region, (pcbnew.In3_Cu,), net)
        print(f"   {net}: " + (", ".join(crossing) if crossing else "clear"))
        if crossing:
            failures.append(f"{net}: In3 tracks under it ({', '.join(crossing)})")
    return failures


def main():
    board = pcbnew.LoadBoard(sys.argv[1] if len(sys.argv) > 1 else str(BOARD_FILE))
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, True)
    outline_area = outline.Area() / 1e12
    vias, pads = ground_anchors(board)
    failures, fills = outer_pours(board, vias, pads, outline_area)
    failures += stitching(board, fills, vias + pads)
    failures += edge_fence(board, vias)
    failures += hot_loops(board)
    failures += feedback_nodes(board)
    print()
    for failure in failures:
        print("FAIL  " + failure)
    print(f"emi checks: {len(failures)} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
