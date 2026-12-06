"""Repair what an autorouter left unconnected, using route.py's grid router on F.Cu, In2.Cu and B.Cu only.
In1 stays a solid GND plane: nothing here ever routes on it.

    K="flatpak run --filesystem=$PWD --command"
    $K=kicad-cli org.kicad.KiCad pcb drc --severity-error -o build/drc.rpt lights_power_board.kicad_pcb
    $K=python3 org.kicad.KiCad make_pcb.py geometry           # pads/holes/outline for route.py
    $K=python3 org.kicad.KiCad repair_unconnected.py dump     # board copper -> build/copper.json
    uv run --no-project --with numpy --with scipy python repair_unconnected.py fix    # -> build/repair.json
    $K=python3 org.kicad.KiCad repair_unconnected.py apply    # adds the new copper, refills the pours
    $K=python3 org.kicad.KiCad repair_unconnected.py islands  # a via in every GND pour island without one

fix: every unconnected GND pad gets route.py's stub-and-via into In1. Every other unconnected pair is joined
island to island: a flood fill over the grid from the first reported item finds its island, and the search
runs to the net's other copper, at the net-class width first and narrower only where it has to.
"""
import json
import math
import re
import sys
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"
LAYER_NAMES = ("F", "In1", "In2", "B")


def dump():
    import pcbnew
    sys.path.insert(0, str(HERE))
    from make_pcb import BOARD_FILE, to_kit
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    names = {pcbnew.F_Cu: "F", pcbnew.In1_Cu: "In1", pcbnew.In2_Cu: "In2", pcbnew.B_Cu: "B"}
    tracks, vias = [], []
    for item in list(board.Tracks()):
        if item.GetClass() == "PCB_VIA":
            vias.append({"net": item.GetNetname(), "at": list(to_kit(item.GetPosition())),
                         "diameter": pcbnew.ToMM(item.GetWidth(pcbnew.F_Cu)), "drill": pcbnew.ToMM(item.GetDrillValue())})
        elif item.GetClass() == "PCB_TRACK":
            tracks.append({"net": item.GetNetname(), "layer": names[item.GetLayer()], "width": pcbnew.ToMM(item.GetWidth()),
                           "start": list(to_kit(item.GetStart())), "end": list(to_kit(item.GetEnd()))})
    if any(track["layer"] == "In1" for track in tracks):
        raise SystemExit("tracks on In1: it must stay a solid GND plane")
    (BUILD / "copper.json").write_text(json.dumps({"tracks": tracks, "vias": vias}))
    print(f"{len(tracks)} tracks, {len(vias)} vias")


def unconnected_pairs():
    """[(net, (x, y) kit, ref or None, pad or None)] from KiCad's DRC report (first item of each pair)."""
    text = (BUILD / "drc.rpt").read_text()
    pairs = []
    for block in text.split("[unconnected_items]")[1:]:
        lines = block.split("\n[")[0].splitlines()
        items = [line for line in lines if line.strip().startswith("@(")]
        if not items:
            continue
        first = items[0]
        x, y = (float(value) for value in re.findall(r"@\(([-\d.]+) mm, ([-\d.]+) mm\)", first)[0])
        net = re.search(r"\[([^\]]*)\]", first).group(1)
        pad = re.search(r"Pad (\S+) \[[^\]]*\] of (\S+)", first)
        pairs.append((net, (x - 100.0, 100.0 - y), pad.group(2) if pad else None, pad.group(1) if pad else None))
    return pairs


def fix():
    import os
    import numpy as np
    os.environ["ROUTE_LAYERS"] = "F,In2,B"            # never In1
    sys.path.insert(0, str(HERE))
    import route
    route.GROUND_COMB_REFS = ()
    route.EXPOSED_PAD_REFS = ()
    geometry = json.loads((BUILD / "geometry.json").read_text())
    copper = json.loads((BUILD / "copper.json").read_text())
    router = route.Router(geometry)
    router.fixed_tracks, router.fixed_vias = [], []
    router.base_owner = router.grid.owner.copy()
    router.base_clearance = router.grid.clearance.copy()
    router.tracks = [track for track in copper["tracks"] if track["layer"] != "In1"]
    router.vias = list(copper["vias"])
    router.repaint()
    grid = router.grid
    first_track, first_via = len(router.tracks), len(router.vias)
    pads = {(pad["ref"], pad["number"]): pad for pad in geometry["pads"]}
    failed = []

    ground = grid.rules["Ground"]
    stitch_vias = stitch_grid(router, route, np, ground)
    print(f"GND stitching vias: {stitch_vias}")
    stitched = []
    for net, point, ref, number in unconnected_pairs():
        if net != "GND":
            continue
        pad = pads.get((ref, number))
        if pad is None or len(pad["layers"]) != 1:
            failed.append(f"GND at {point}: not a single-layer pad")
            continue
        if not router.stitch_pad(pad, stitched, ground["via_diameter"] / 2, ground["track_width"] / 2, ground):
            failed.append(f"GND {ref}.{number}: no via spot")

    for net, seed, ref, number in unconnected_pairs():
        if net == "GND":
            continue
        own = grid.net_id(net)
        through = set()
        for via in router.vias:
            if via["net"] == net:
                ci, cj = grid.index(*via["at"])
                radius = int(via["diameter"] / 2 / route.RESOLUTION) + 1
                through.update((ci + di, cj + dj) for di in range(-radius, radius + 1) for dj in range(-radius, radius + 1))
        for pad in geometry["pads"]:
            if pad["net"] == net and len(pad["layers"]) > 1:
                si, sj = grid.window(*pad["box"])
                through.update((i, j) for i in range(si.start, si.stop) for j in range(sj.start, sj.stop))
        si, sj = grid.index(*seed)
        start = [(layer, si + di, sj + dj) for layer in route.ALL_LAYERS for di in range(-3, 4) for dj in range(-3, 4)
                 if grid.owner[layer, si + di, sj + dj] == own]
        island, queue = set(start), deque(start)
        while queue:
            layer, i, j = queue.popleft()
            neighbours = [(layer, i + di, j + dj) for di in (-1, 0, 1) for dj in (-1, 0, 1) if di or dj]
            if (i, j) in through:
                neighbours += [(other, i, j) for other in route.ALL_LAYERS if other != layer]
            for cell in neighbours:
                if cell not in island and 0 <= cell[1] < grid.nx and 0 <= cell[2] < grid.ny and grid.owner[cell] == own:
                    island.add(cell)
                    queue.append(cell)
        targets = set()
        for layer in route.ALL_LAYERS:
            ii, jj = np.nonzero(grid.owner[layer] == own)
            targets.update((layer, int(i), int(j)) for i, j in zip(ii, jj))
        targets -= island
        if not island or not targets:
            continue                                   # already joined by an earlier repair in this run
        rules = grid.rules[grid.class_of.get(net, "Default")]
        path = None
        for width in dict.fromkeys((rules["track_width"], 0.5, 0.3, 0.2, 0.15)):
            if width > rules["track_width"]:
                continue
            path = router.search(net, list(island), lambda state: state in targets, [seed], width / 2,
                                 rules["via_diameter"] / 2, "signal")
            if path:
                router.commit(net, path, width / 2, rules["via_diameter"] / 2, rules["via_drill"])
                print(f"{net}: joined at {width} mm")
                break
        if path is None:
            failed.append(f"{net} at {seed}: no path")

    output = {"tracks": [dict(t, start=[float(v) for v in t["start"]], end=[float(v) for v in t["end"]])
                         for t in router.tracks[first_track:]],
              "vias": [dict(v, at=[float(c) for c in v["at"]]) for v in router.vias[first_via:]]}
    (BUILD / "repair.json").write_text(json.dumps(output, indent=1))
    print(f"new: {len(output['tracks'])} tracks, {len(output['vias'])} vias; failed: {failed or 'none'}")


STITCH_PITCH = 2.0                     # mm between candidate GND stitching vias
STITCH_SPACING = 1.0                   # mm from any other via (centre to centre)


def stitch_grid(router, route, np, rules):
    """GND vias wherever one fits on every routed layer: ties the F.Cu/B.Cu pours into the In1 plane."""
    grid = router.grid
    via_radius = rules["via_diameter"] / 2
    free = grid.free_space("GND")
    via_ok = grid.edge_distance >= via_radius + route.EDGE_CLEARANCE + route.MARGIN
    hole_extra = router.via_hole_extra("GND")
    for layer in route.ALL_LAYERS:
        via_ok = via_ok & (free[layer] >= via_radius + route.MARGIN + hole_extra)
    added = 0
    xs = np.arange(-22.0, 22.0, STITCH_PITCH)
    ys = np.arange(-30.0, 20.5, STITCH_PITCH)
    for x in xs:
        for y in ys:
            i, j = grid.index(x, y)
            if not (0 <= i < grid.nx and 0 <= j < grid.ny) or not via_ok[i, j]:
                continue
            if any(math.dist(via["at"], (x, y)) < STITCH_SPACING for via in router.vias):
                continue
            router.vias.append({"net": "GND", "at": [round(float(x), 4), round(float(y), 4)],
                                "diameter": rules["via_diameter"], "drill": rules["via_drill"]})
            grid.paint_disk(route.ALL_LAYERS, float(x), float(y), via_radius + route.PAINT_SLACK, grid.net_id("GND"),
                            router.via_clearance("GND"))
            added += 1
    return added


def prestitch():
    """Before an autorouter run: route.py's ground fan-out (exposed-pad thermal vias, U3/U4 dogbones, a stub and
    via into In1 for every SMD GND pad) around the hand power copper. Written to build/repair.json; `apply locked`
    adds it as locked copper, which the DSN exports as protected."""
    import os
    os.environ["ROUTE_LAYERS"] = "F,In2,B"
    sys.path.insert(0, str(HERE))
    import route
    geometry = json.loads((BUILD / "geometry.json").read_text())
    copper = json.loads((BUILD / "copper.json").read_text())
    router = route.Router(geometry)
    combs = (list(router.fixed_tracks), list(router.fixed_vias))
    router.tracks = [track for track in copper["tracks"] if track["layer"] != "In1"]
    router.vias = list(copper["vias"])
    router.repaint()
    first_track, first_via = len(router.tracks), len(router.vias)
    router.stitch_ground()
    output = {"tracks": combs[0] + router.tracks[first_track:], "vias": combs[1] + router.vias[first_via:]}
    output = {"tracks": [dict(t, start=[float(v) for v in t["start"]], end=[float(v) for v in t["end"]])
                         for t in output["tracks"]],
              "vias": [dict(v, at=[float(c) for c in v["at"]]) for v in output["vias"]]}
    (BUILD / "repair.json").write_text(json.dumps(output, indent=1))
    print(f"ground fan-out: {len(output['tracks'])} tracks, {len(output['vias'])} vias; "
          f"failed: {[f for f in router.failed] or 'none'}")


def apply():
    import pcbnew
    sys.path.insert(0, str(HERE))
    from make_pcb import BOARD_FILE, to_kicad
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    layers = {"F": pcbnew.F_Cu, "In2": pcbnew.In2_Cu, "B": pcbnew.B_Cu}
    repair = json.loads((BUILD / "repair.json").read_text())
    locked = len(sys.argv) > 2 and sys.argv[2] == "locked"
    for track in repair["tracks"]:
        segment = pcbnew.PCB_TRACK(board)
        segment.SetLocked(locked)
        segment.SetStart(to_kicad(*track["start"]))
        segment.SetEnd(to_kicad(*track["end"]))
        segment.SetWidth(pcbnew.FromMM(track["width"]))
        segment.SetLayer(layers[track["layer"]])
        segment.SetNet(board.FindNet(track["net"]))
        board.Add(segment)
    for via in repair["vias"]:
        hole = pcbnew.PCB_VIA(board)
        hole.SetLocked(locked)
        hole.SetPosition(to_kicad(*via["at"]))
        hole.SetWidth(pcbnew.FromMM(via["diameter"]))
        hole.SetDrill(pcbnew.FromMM(via["drill"]))
        hole.SetNet(board.FindNet(via["net"]))
        board.Add(hole)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(str(BOARD_FILE))
    print(f"added {len(repair['tracks'])} tracks, {len(repair['vias'])} vias")


ISLAND_VIA = (0.5, 0.3)                # diameter, drill (Ground class)
ISLAND_GAP = 0.25                      # via copper to other-net copper (>= every class clearance, + hole margin)


def islands():
    """Every filled GND polygon on F.Cu/B.Cu without a GND via in it gets one: an island of pour holding pads but
    not reaching In1 leaves those pads unconnected. Spots are checked against every other-net item on all layers."""
    import pcbnew
    sys.path.insert(0, str(HERE))
    from make_pcb import BOARD_FILE
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    zones = [zone for zone in list(board.Zones()) if not zone.GetIsRuleArea() and zone.GetNetname() == "GND"
             and zone.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu)]
    items = list(board.Tracks())
    pads = [pad for footprint in board.GetFootprints() for pad in footprint.Pads()]
    gnd_vias = [item.GetPosition() for item in items if item.GetClass() == "PCB_VIA" and item.GetNetname() == "GND"]
    gnd_vias += [pad.GetPosition() for pad in pads if pad.GetNetname() == "GND" and pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
    radius = pcbnew.FromMM(ISLAND_VIA[0] / 2)
    reach = radius + pcbnew.FromMM(ISLAND_GAP)
    foreign = [item for item in items if item.GetNetname() != "GND"] + [pad for pad in pads if pad.GetNetname() != "GND"]
    holes = [pad for pad in pads if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH]
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, True)
    inset = pcbnew.SHAPE_POLY_SET(outline)
    inset.Deflate(pcbnew.FromMM(0.3) + radius, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, pcbnew.FromMM(0.01))
    added = []
    for zone in zones:
        filled = zone.GetFilledPolysList(zone.GetLayer())
        for index in range(filled.OutlineCount()):
            polygon = pcbnew.SHAPE_POLY_SET(filled.COutline(index))
            if any(polygon.Contains(point) for point in gnd_vias + added):
                continue
            box = polygon.BBox()
            step = pcbnew.FromMM(0.1)
            spot = None
            shrunk = pcbnew.SHAPE_POLY_SET(polygon)
            shrunk.Deflate(radius, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, pcbnew.FromMM(0.01))
            for x in range(box.GetLeft(), box.GetRight(), step):
                for y in range(box.GetTop(), box.GetBottom(), step):
                    point = pcbnew.VECTOR2I(x, y)
                    if not shrunk.Contains(point) or not inset.Contains(point):
                        continue
                    if any(item.HitTest(point, reach) for item in foreign):
                        continue
                    if any(hole.HitTest(point, reach) for hole in holes):
                        continue
                    if any((point - other).EuclideanNorm() < pcbnew.FromMM(0.8) for other in gnd_vias + added):
                        continue
                    spot = point
                    break
                if spot:
                    break
            if spot is None:
                print(f"island on {board.GetLayerName(zone.GetLayer())} near "
                      f"({pcbnew.ToMM(box.GetCenter().x) - 100:.2f}, {100 - pcbnew.ToMM(box.GetCenter().y):.2f}): no via spot")
                continue
            via = pcbnew.PCB_VIA(board)
            via.SetPosition(spot)
            via.SetWidth(pcbnew.FromMM(ISLAND_VIA[0]))
            via.SetDrill(pcbnew.FromMM(ISLAND_VIA[1]))
            via.SetNet(board.FindNet("GND"))
            board.Add(via)
            added.append(spot)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(str(BOARD_FILE))
    print(f"island vias added: {len(added)}")


if __name__ == "__main__":
    {"dump": dump, "fix": fix, "apply": apply, "islands": islands, "prestitch": prestitch}[sys.argv[1]]()
