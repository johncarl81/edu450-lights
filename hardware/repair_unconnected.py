"""Repair what an autorouter left unconnected, using route.py's grid router on F.Cu, In2.Cu, In3.Cu and B.Cu only.
In1 and In4 stay solid GND planes: nothing here ever routes on them.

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
import os
import math
import re
import sys
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"
LAYER_NAMES = ("F", "In1", "In2", "In3", "In4", "B")
PLANES = ("In1", "In4")
NECKABLE = ("Default", "Supply")           # only these classes may be joined narrower than their class width
# Light branches of power nets (a few mA): these pins may be joined narrower, and the new copper is wrapped in the
# named rule area the DRC width rule skips. (net, ref, pad) -> rule area.
LIGHT_PINS = {("+5V", "U3", "14"): "LIGHT_BRANCH", ("+5V", "U4", "14"): "LIGHT_BRANCH",   # buffer VCC
              ("+5V_LED", "C4", "1"): "LIGHT_BRANCH",                                        # LED rail bypass cap
              ("+5V_CUBE", "D5", "2"): "LIGHT_BRANCH",                                       # "Cube backup on" LED
              ("+5V_LED_SW", "TP11", "1"): "LIGHT_BRANCH",                                   # LED current test point
              ("+5V_CUBE", "R24", "1"): "FB2_SENSE"}                                         # U2's feedback divider top
LIGHT_WIDTHS = (0.3, 0.25, 0.2)


def dump():
    import pcbnew
    sys.path.insert(0, str(HERE))
    from make_pcb import BOARD_FILE, to_kit
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    names = {pcbnew.F_Cu: "F", pcbnew.In1_Cu: "In1", pcbnew.In2_Cu: "In2", pcbnew.In3_Cu: "In3",
             pcbnew.In4_Cu: "In4", pcbnew.B_Cu: "B"}
    tracks, vias = [], []
    for item in list(board.Tracks()):
        if item.GetClass() == "PCB_VIA":
            vias.append({"net": item.GetNetname(), "at": list(to_kit(item.GetPosition())),
                         "diameter": pcbnew.ToMM(item.GetWidth(pcbnew.F_Cu)), "drill": pcbnew.ToMM(item.GetDrillValue())})
        elif item.GetClass() == "PCB_TRACK":
            tracks.append({"net": item.GetNetname(), "layer": names[item.GetLayer()], "width": pcbnew.ToMM(item.GetWidth()),
                           "start": list(to_kit(item.GetStart())), "end": list(to_kit(item.GetEnd()))})
    if any(track["layer"] in PLANES for track in tracks):
        raise SystemExit("tracks on In1/In4: they must stay solid GND planes")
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
        def parse(line):
            x, y = (float(value) for value in re.findall(r"@\(([-\d.]+) mm, ([-\d.]+) mm\)", line)[0])
            pad = re.search(r"Pad (\S+) \[[^\]]*\] of (\S+)", line)
            return (x - 100.0, 100.0 - y), pad.group(2) if pad else None, pad.group(1) if pad else None
        net = re.search(r"\[([^\]]*)\]", items[0]).group(1)
        point, ref, number = parse(items[0])
        others = [parse(line) for line in items[1:2]]
        # A light pin anywhere in the pair: seed from it, so its own island is the one joined.
        for other in others:
            if (net, other[1], other[2]) in LIGHT_PINS:
                point, ref, number = other
        pairs.append((net, point, ref, number) + (tuple(o[0] for o in others),))
    return pairs


def fix():
    import os
    import numpy as np
    os.environ["ROUTE_LAYERS"] = "F,In2,In3,B"        # never In1 / In4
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
    router.tracks = [track for track in copper["tracks"] if track["layer"] not in PLANES]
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
    for net, point, ref, number, _ in unconnected_pairs():
        if net != "GND":
            continue
        pad = pads.get((ref, number))
        if pad is None or len(pad["layers"]) != 1:
            failed.append(f"GND at {point}: not a single-layer pad")
            continue
        if not router.stitch_pad(pad, stitched, ground["via_diameter"] / 2, ground["track_width"] / 2, ground):
            failed.append(f"GND {ref}.{number}: no via spot")

    stuck = []
    light_centres = {(pad["net"], pad["ref"], pad["number"]): pad["centre"] for pad in geometry["pads"]
                     if (pad["net"], pad["ref"], pad["number"]) in LIGHT_PINS}
    for net, seed, ref, number, others in unconnected_pairs():
        if net == "GND":
            continue
        # Either end within 1.2 mm of a light pin (its island is a track, not the pad): a light join from there.
        for key, centre in light_centres.items():
            if key[0] == net and (ref, number) != key[1:]:
                for candidate in (seed,) + others:
                    if math.dist(candidate, centre) < 1.2:
                        seed, ref, number = candidate, key[1], key[2]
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
        net_class = grid.class_of.get(net, "Default")
        rules = grid.rules[net_class]
        # Power nets join at their class width or not at all (the DRC width rule would fail a neck anyway),
        # except the listed light pins.
        area = LIGHT_PINS.get((net, ref, number))
        # REPAIR_WIDTHS="net=w1,w2": hand-approved neck-down for one net (manager), wrapped like a light branch.
        override = dict(item.split("=") for item in os.environ.get("REPAIR_WIDTHS", "").split(";") if item)
        if net in override:
            area = "LIGHT_BRANCH"
            widths = tuple(float(w) for w in override[net].split(","))
        elif area:
            widths = LIGHT_WIDTHS
        elif net_class in NECKABLE:
            widths = (rules["track_width"], 0.3, 0.2, 0.15)
        else:
            widths = (rules["track_width"],)
        before = len(router.tracks)
        path = None
        # Smaller vias as a fallback: power_checks.py's max-flow still has to pass with whatever is used.
        via_sizes = list(dict.fromkeys([(rules["via_diameter"], rules["via_drill"]), (0.6, 0.3), (0.5, 0.3)]))
        for width, (via_diameter, via_drill) in ((w, v) for w in dict.fromkeys(widths) for v in via_sizes):
            if width > rules["track_width"] and not area:
                continue
            path = router.search(net, list(island), lambda state: state in targets, [seed], width / 2,
                                 via_diameter / 2, "signal")
            if path:
                router.commit(net, path, width / 2, via_diameter / 2, via_drill)
                if area:
                    for track in router.tracks[before:]:
                        track["area"] = area
                print(f"{net}: joined at {width} mm" + (f" ({area})" if area else ""))
                break
        if path is None:
            failed.append(f"{net} at {seed}: no path")
            stuck.append((net, seed))

    removed_tracks, removed_vias = [], []
    if "--ripup" in sys.argv and stuck:
        members = {}
        for pad in geometry["pads"]:
            if pad["net"] and pad["net"] != "GND":
                members.setdefault(pad["net"], []).append(pad)
        # RIPUP_NETS="a,b": rip up only for these nets (power nets allowed); the blockers must still be signals.
        only = {name for name in os.environ.get("RIPUP_NETS", "").split(",") if name}
        for net, seed in stuck:
            if only and net not in only:
                continue
            if grid.class_of.get(net, "Default") not in NECKABLE and net not in only:
                print(f"rip-up: {net} is a power net; not ripping for it")
                continue
            blocking = {name for name in router.blockers(net, members[net])
                        if grid.class_of.get(name, "Default") in NECKABLE and name != "GND"}
            removed_tracks += [t for t in router.tracks if t["net"] in blocking | {net} and t in copper["tracks"]]
            removed_vias += [v for v in router.vias if v["net"] in blocking | {net} and v in copper["vias"]]
            router.rip(blocking | {net})
            router.failed = []
            for name in [net] + sorted(blocking):
                router.route_net(name, members[name])
            print(f"rip-up {net} with {sorted(blocking)}: {router.failed or 'all routed'}")
    output = {"tracks": [dict(t, start=[float(v) for v in t["start"]], end=[float(v) for v in t["end"]])
                         for t in router.tracks if t not in copper["tracks"]],
              "vias": [dict(v, at=[float(c) for c in v["at"]]) for v in router.vias if v not in copper["vias"]],
              "remove": removed_tracks, "remove_vias": removed_vias}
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
    os.environ["ROUTE_LAYERS"] = "F,In2,In3,B"
    sys.path.insert(0, str(HERE))
    import route
    geometry = json.loads((BUILD / "geometry.json").read_text())
    copper = json.loads((BUILD / "copper.json").read_text())
    router = route.Router(geometry)
    combs = (list(router.fixed_tracks), list(router.fixed_vias))
    router.tracks = [track for track in copper["tracks"] if track["layer"] not in PLANES]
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


def rule_area(board, track, layer, to_kicad, half_width=None):
    """A named rule area (no keepouts) hugging one light-branch segment, for the DRC width-rule exception. It must
    enclose the whole track, so it reaches 0.2 mm past the track's own half-width."""
    import pcbnew
    if half_width is None:
        half_width = track.get("width", 0.3) / 2 + 0.2
    (x0, y0), (x1, y1) = track["start"], track["end"]
    area = pcbnew.ZONE(board)
    area.SetIsRuleArea(True)
    for setter in (area.SetDoNotAllowTracks, area.SetDoNotAllowVias, area.SetDoNotAllowPads,
                   area.SetDoNotAllowZoneFills, area.SetDoNotAllowFootprints):
        setter(False)
    area.SetZoneName(track["area"])
    area.SetLayer(layer)
    outline = area.Outline()
    outline.NewOutline()
    left, right = min(x0, x1) - half_width, max(x0, x1) + half_width
    low, high = min(y0, y1) - half_width, max(y0, y1) + half_width
    for x, y in ((left, low), (right, low), (right, high), (left, high)):
        outline.Append(to_kicad(x, y))
    board.Add(area)


def apply():
    import pcbnew
    sys.path.insert(0, str(HERE))
    from make_pcb import BOARD_FILE, to_kicad, to_kit
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    layers = {"F": pcbnew.F_Cu, "In2": pcbnew.In2_Cu, "In3": pcbnew.In3_Cu, "B": pcbnew.B_Cu}
    repair = json.loads((BUILD / "repair.json").read_text())
    doomed = []
    for item in list(board.Tracks()):
        if item.GetClass() == "PCB_TRACK":
            ends = (to_kit(item.GetStart()), to_kit(item.GetEnd()))
            if any(item.GetNetname() == t["net"] and math.dist(ends[0], t["start"]) < 0.01
                   and math.dist(ends[1], t["end"]) < 0.01 for t in repair.get("remove", [])):
                doomed.append(item)
        elif item.GetClass() == "PCB_VIA":
            if any(item.GetNetname() == v["net"] and math.dist(to_kit(item.GetPosition()), v["at"]) < 0.01
                   for v in repair.get("remove_vias", [])):
                doomed.append(item)
    if any(item.IsLocked() for item in doomed):
        raise SystemExit("repair would remove locked copper")
    for item in doomed:
        board.Remove(item)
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
        if track.get("area"):
            rule_area(board, track, layers[track["layer"]], to_kicad)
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
    print(f"removed {len(doomed)}, added {len(repair['tracks'])} tracks, {len(repair['vias'])} vias")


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


def light():
    """Add light-branch rule areas: from each LIGHT_PINS pad, follow that net's copper that is narrower
    than its class (stopping at full-width copper; vias join layers) and wrap every such segment in the pin's named
    area. Run after any import."""
    import pcbnew
    sys.path.insert(0, str(HERE))
    from make_pcb import BOARD_FILE, NET_CLASSES, NET_CLASS_OF, to_kit
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    # Adds only: areas apply() made for routed light joins stay (a branch can start from a short full-width piece,
    # where this walk deliberately stops).
    tracks = [item for item in list(board.Tracks()) if item.GetClass() == "PCB_TRACK"]
    vias = [item for item in list(board.Tracks()) if item.GetClass() == "PCB_VIA"]
    footprints = {footprint.GetReference(): footprint for footprint in list(board.GetFootprints())}
    layers = {pcbnew.F_Cu: "F", pcbnew.In2_Cu: "In2", pcbnew.In3_Cu: "In3", pcbnew.B_Cu: "B"}
    wrapped = 0
    for (net, ref, number), area in LIGHT_PINS.items():
        floor = pcbnew.FromMM(NET_CLASSES[NET_CLASS_OF[net]]["track_width"])
        thin = [t for t in tracks if t.GetNetname() == net and t.GetWidth() < floor]
        target = next(p for p in footprints[ref].Pads() if p.GetNumber() == number)
        frontier = [index for index, t in enumerate(thin) if target.HitTest(t.GetStart()) or target.HitTest(t.GetEnd())]
        seen = set()                                   # indices: KiCad tracks aren't hashable
        while frontier:
            index = frontier.pop()
            if index in seen:
                continue
            seen.add(index)
            track = thin[index]
            # Vias of this net at either end join the branch across layers.
            ends = [track.GetStart(), track.GetEnd()]
            hubs = [via.GetPosition() for via in vias if via.GetNetname() == net
                    and any(via.HitTest(point) for point in ends)]
            for other_index, other in enumerate(thin):
                if other_index in seen:
                    continue
                touching = any(other.HitTest(point, 0) or track.HitTest(p2, 0)
                               for point in ends for p2 in (other.GetStart(), other.GetEnd()))
                through_via = any(other.HitTest(hub, 0) for hub in hubs)
                if touching or through_via:
                    frontier.append(other_index)
        branch = [thin[index] for index in seen]
        for track in branch:
            rule_area(board, {"start": to_kit(track.GetStart()), "end": to_kit(track.GetEnd()), "area": area,
                              "width": pcbnew.ToMM(track.GetWidth())},
                      track.GetLayer(), lambda x, y: pcbnew.VECTOR2I(pcbnew.FromMM(100 + x), pcbnew.FromMM(100 - y)))
            wrapped += 1
        print(f"{ref}.{number} ({net}): {len(branch)} thin segments in {area}")
    board.Save(str(BOARD_FILE))


def twin_vias():
    """Give every via on the named power nets a parallel twin: a via 0.9-1.2 mm along one of its tracks (so it sits on
    that track's layer), tied to the original by a short stub on each other layer the original connects. A layer
    change through one 0.4 mm via (~1.2 A) is the bottleneck power_checks.py found on these nets.
        repair_unconnected.py twin NET [NET ...]"""
    import pcbnew
    sys.path.insert(0, str(HERE))
    from make_pcb import BOARD_FILE
    nets = sys.argv[2:]
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    items = list(board.Tracks())
    pads = [pad for footprint in list(board.GetFootprints()) for pad in footprint.Pads()]
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, True)
    added = []
    removed_stitches = 0
    for via in [item for item in items if item.GetClass() == "PCB_VIA" and item.GetNetname() in nets]:
        net = via.GetNetname()
        centre = via.GetPosition()
        attached = [t for t in items if t.GetClass() == "PCB_TRACK" and t.GetNetname() == net
                    and (via.HitTest(t.GetStart()) or via.HitTest(t.GetEnd()))]
        layers = sorted({t.GetLayer() for t in attached})
        if len(layers) < 2:
            continue
        tracks_now = [t for t in items if t.GetClass() == "PCB_TRACK"]
        # Lonely GND stitching vias (no track) may give way to a power twin: the pours stay stitched by the rest.
        lonely = [item for item in items if item.GetClass() == "PCB_VIA" and item.GetNetname() == "GND"
                  and not item.IsLocked() and not any(item.HitTest(t.GetStart()) or item.HitTest(t.GetEnd())
                                                       for t in tracks_now if t.GetNetname() == "GND")]
        foreign = [item for item in items if item.GetNetname() != net and not any(item is l for l in lonely)] \
            + [p for p in pads if p.GetNetname() != net]
        radius = via.GetWidth(pcbnew.F_Cu) // 2
        placed = None
        for track in attached:
            far = track.GetEnd() if via.HitTest(track.GetStart()) else track.GetStart()
            direction = far - centre
            length = direction.EuclideanNorm()
            if length < pcbnew.FromMM(1.0):
                continue
            for distance in (0.9, 1.0, 1.1, 1.2):
                step = pcbnew.FromMM(distance)
                spot = pcbnew.VECTOR2I(int(centre.x + direction.x * step / length), int(centre.y + direction.y * step / length))
                reach = radius + pcbnew.FromMM(0.25)
                if not outline.Contains(spot) or outline.Outline(0).PointInside(spot) is False:
                    continue
                if any(item.HitTest(spot, reach) for item in foreign):
                    continue
                if any(other.GetClass() == "PCB_VIA" and (other.GetPosition() - spot).EuclideanNorm()
                       < pcbnew.FromMM(0.8) and other is not via for other in items + added):
                    continue
                stub_layers = [layer for layer in layers if layer != track.GetLayer()]
                clear = True
                for layer in stub_layers:
                    for i in range(11):
                        point = pcbnew.VECTOR2I(int(centre.x + (spot.x - centre.x) * i / 10),
                                                int(centre.y + (spot.y - centre.y) * i / 10))
                        if any(item.IsOnLayer(layer) and item.HitTest(point, pcbnew.FromMM(0.4 + 0.2))
                               for item in foreign):
                            clear = False
                if not clear:
                    continue
                placed = (spot, stub_layers)
                break
            if placed:
                break
        if not placed:
            print(f"{net} via at ({pcbnew.ToMM(centre.x) - 100:.2f}, {100 - pcbnew.ToMM(centre.y):.2f}): no twin spot")
            continue
        spot, stub_layers = placed
        reach = radius + pcbnew.FromMM(0.25 + 0.25)
        for gone in [l for l in lonely if (l.GetPosition() - spot).EuclideanNorm() < reach + l.GetWidth(pcbnew.F_Cu) // 2
                     or any(l.HitTest(pcbnew.VECTOR2I(int(centre.x + (spot.x - centre.x) * i / 10),
                                                      int(centre.y + (spot.y - centre.y) * i / 10)), pcbnew.FromMM(0.65))
                            for i in range(11))]:
            board.Remove(gone)
            items = [item for item in items if item is not gone]
            removed_stitches += 1
        twin = pcbnew.PCB_VIA(board)
        twin.SetPosition(spot)
        twin.SetWidth(via.GetWidth(pcbnew.F_Cu))
        twin.SetDrill(via.GetDrillValue())
        twin.SetNet(via.GetNet())
        board.Add(twin)
        added.append(twin)
        for layer in stub_layers:
            stub = pcbnew.PCB_TRACK(board)
            stub.SetStart(centre)
            stub.SetEnd(spot)
            stub.SetWidth(pcbnew.FromMM(0.8))
            stub.SetLayer(layer)
            stub.SetNet(via.GetNet())
            board.Add(stub)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(str(BOARD_FILE))
    print(f"twin vias added: {len(added)}; lonely GND stitching vias moved out of the way: {removed_stitches}")


def simplify():
    """Merge collinear chains of segments (same net, layer, width) whose shared point touches nothing else: route.py
    writes on a 0.1 mm grid, and Freerouting 1.9's PolylineTrace.normalize recursion (max depth 16) fails on long
    chains of tiny segments, aborting its run. Geometry and connectivity are unchanged.
        repair_unconnected.py simplify [board.kicad_pcb]"""
    import pcbnew
    sys.path.insert(0, str(HERE))
    from make_pcb import BOARD_FILE
    path = sys.argv[2] if len(sys.argv) > 2 else str(BOARD_FILE)
    board = pcbnew.LoadBoard(path)
    overlaps, message, left = prepass(board)
    board.Save(path)
    print(f"overlaps resolved: {overlaps}; {message}; overlaps left: {len(left)} {left[:5]}")


def _segments(board):
    """Every track as plain data (KiCad 10's Python loses types after any board.Remove, so no KiCad call may sit
    between edits): dicts with net, layer, width, ends, lock state and the KiCad object."""
    out = []
    for t in list(board.Tracks()):
        if t.GetClass() != "PCB_TRACK":
            continue
        start, end = t.GetStart(), t.GetEnd()
        out.append({"obj": t, "net": t.GetNetname(), "layer": t.GetLayer(), "w": t.GetWidth(), "locked": t.IsLocked(),
                    "a": (int(start.x), int(start.y)), "b": (int(end.x), int(end.y)), "gone": False, "moved": False})
    return out


def _apply(board, segments):
    """Write the edits back: every SetStart/SetEnd first, then every Remove."""
    import pcbnew
    for seg in segments:
        if seg["moved"] and not seg["gone"]:
            seg["obj"].SetStart(pcbnew.VECTOR2I(*seg["a"]))
            seg["obj"].SetEnd(pcbnew.VECTOR2I(*seg["b"]))
    for seg in segments:
        if seg["gone"]:
            board.Remove(seg["obj"])


def _line(seg):
    (x0, y0), (x1, y1) = seg["a"], seg["b"]
    return x0, y0, x1 - x0, y1 - y0, math.hypot(x1 - x0, y1 - y0)


def _overlap(p, q, tolerance):
    """(overlap length, t0, t1) of q projected on p's line if q lies on it, else None."""
    x0, y0, dx, dy, length = _line(p)
    if length == 0:
        return None
    for qx, qy in (q["a"], q["b"]):
        if abs((qx - x0) * dy - (qy - y0) * dx) / length > tolerance:
            return None
    t0, t1 = sorted(((qx - x0) * dx + (qy - y0) * dy) / length for qx, qy in (q["a"], q["b"]))
    return min(length, t1) - max(0.0, t0), t0, t1


def _merge(segments, tolerance, minimum):
    resolved = 0
    groups = {}
    for seg in segments:
        groups.setdefault((seg["net"], seg["layer"]), []).append(seg)
    for members in groups.values():
        changed = True
        while changed:
            changed = False
            live = [s for s in members if not s["gone"]]
            for i, p in enumerate(live):
                for q in live[i + 1:]:
                    found = _overlap(p, q, tolerance)
                    if not found or found[0] <= minimum:
                        continue
                    _, t0, t1 = found
                    length = _line(p)[4]
                    if t0 >= -tolerance and t1 <= length + tolerance and q["w"] <= p["w"]:
                        q["gone"] = True
                    elif t0 <= tolerance and t1 >= length - tolerance and p["w"] <= q["w"]:
                        p["gone"] = True
                    elif p["w"] == q["w"] and p["locked"] == q["locked"]:
                        x0, y0, dx, dy, _ = _line(p)
                        points = sorted((p["a"], p["b"], q["a"], q["b"]),
                                        key=lambda pt: (pt[0] - x0) * dx + (pt[1] - y0) * dy)
                        p["a"], p["b"], p["moved"] = points[0], points[-1], True
                        q["gone"] = True
                    else:
                        continue
                    resolved += 1
                    changed = True
                    break
                if changed:
                    break
    return resolved


def merge_overlaps(board):
    """Same net and layer, collinear, overlapping by more than 10 um: a segment lying wholly inside one at least as
    wide is dropped; two equal-width ones become one covering both. Returns how many were resolved."""
    import pcbnew
    segments = _segments(board)
    resolved = _merge(segments, pcbnew.FromMM(0.005), pcbnew.FromMM(0.01))
    _apply(board, segments)
    return resolved


def simplify_board(board, segments=None, apply=True):
    """In memory: merge collinear chains through free points and straighten staircases where the straight line keeps
    >= 0.2 mm (+ half the width) from other-net copper. All analysis before any edit. Returns a summary line."""
    import pcbnew
    if segments is None:
        segments = _segments(board)
    segments_all = segments
    segments = [s for s in segments_all if not s["gone"]]
    items = list(board.Tracks())
    vias = [(int(v.GetPosition().x), int(v.GetPosition().y), v.GetWidth(pcbnew.F_Cu) // 2)
            for v in items if v.GetClass() == "PCB_VIA"]
    pads = [p for footprint in list(board.GetFootprints()) for p in footprint.Pads()]
    ends = {}
    for seg in segments:
        for point in (seg["a"], seg["b"]):
            ends.setdefault((seg["net"], seg["layer"], point), []).append(seg)
    free_cache = {}

    def free(seg, point):
        key = (seg["net"], seg["layer"], point)
        if key not in free_cache:
            members = ends.get(key, [])
            on_via = any(math.hypot(point[0] - x, point[1] - y) <= r for x, y, r in vias)
            on_pad = any(p.IsOnLayer(seg["layer"]) and p.HitTest(pcbnew.VECTOR2I(*point)) for p in pads)
            free_cache[key] = len(members) == 2 and not on_via and not on_pad
        return free_cache[key]

    # Chains through free points, all analysed before any edit.
    used = set()
    chains = []
    for seg in segments:
        if id(seg) in used:
            continue
        used.add(id(seg))
        chain, ends_of = [seg], {}
        for side, point in (("a", seg["a"]), ("b", seg["b"])):
            current = seg
            while free(current, point):
                nxt = [s for s in ends[(seg["net"], seg["layer"], point)] if s is not current][0]
                if id(nxt) in used or nxt["w"] != seg["w"] or nxt["locked"] != seg["locked"]:
                    break
                used.add(id(nxt))
                (chain.insert(0, nxt) if side == "a" else chain.append(nxt))
                point = nxt["b"] if nxt["a"] == point else nxt["a"]
                current = nxt
            ends_of[side] = point
        if len(chain) >= 2:
            chains.append((chain, ends_of["a"], ends_of["b"]))
    merged = straightened = 0
    for chain, first, last in chains:
        if first == last:
            continue
        seg = chain[0]
        foreign = [i for i in items if i.GetNetname() != seg["net"] and i.IsOnLayer(seg["layer"])] + \
                  [p for p in pads if p.GetNetname() != seg["net"] and p.IsOnLayer(seg["layer"])]
        reach = seg["w"] // 2 + pcbnew.FromMM(0.2)
        length = math.hypot(last[0] - first[0], last[1] - first[1])
        steps = max(2, int(length / pcbnew.FromMM(0.05)))
        if any(item.HitTest(pcbnew.VECTOR2I(int(first[0] + (last[0] - first[0]) * i / steps),
                                             int(first[1] + (last[1] - first[1]) * i / steps)), reach)
               for i in range(steps + 1) for item in foreign):
            continue
        collinear = all(_overlap({"a": first, "b": last}, s, pcbnew.FromMM(0.005)) for s in chain)
        seg["a"], seg["b"], seg["moved"] = first, last, True
        for other in chain[1:]:
            other["gone"] = True
        if collinear:
            merged += len(chain) - 1
        else:
            straightened += len(chain) - 1
    if apply:
        _apply(board, segments_all)
    alive = [s for s in segments if not s["gone"]]
    short = sum(1 for s in alive if _line(s)[4] <= pcbnew.FromMM(0.15))
    return (f"simplify: merged {merged} collinear and {straightened} staircase segments; {len(alive)} tracks left, "
            f"{short} of them <= 0.15 mm")


def prepass(board):
    """The DSN pre-pass in one read and one write: merge overlaps, simplify, and list overlaps still left.
    Returns (overlaps resolved, simplify summary, leftovers [(net, layer, x, y)])."""
    import pcbnew
    segments = _segments(board)
    resolved = _merge(segments, pcbnew.FromMM(0.005), pcbnew.FromMM(0.01))
    summary = simplify_board(board, segments, apply=False)
    left = _leftovers(board, [s for s in segments if not s["gone"]])
    _apply(board, segments)
    return resolved, summary, left


def _leftovers(board, segments):
    import pcbnew
    tolerance, minimum = pcbnew.FromMM(0.005), pcbnew.FromMM(0.01)
    groups = {}
    for seg in segments:
        groups.setdefault((seg["net"], seg["layer"]), []).append(seg)
    left = []
    for (net, layer), members in groups.items():
        for i, p in enumerate(members):
            for q in members[i + 1:]:
                found = _overlap(p, q, tolerance)
                if found and found[0] > minimum:
                    left.append((net, board.GetLayerName(layer), round(pcbnew.ToMM(p["a"][0]) - 100, 2),
                                 round(100 - pcbnew.ToMM(p["a"][1]), 2)))
    return left


def remaining_overlaps(board):
    """Same-net collinear overlaps longer than 10 um still on the board: [(net, layer name, x, y) in kit mm]."""
    import pcbnew
    segments = _segments(board)
    tolerance, minimum = pcbnew.FromMM(0.005), pcbnew.FromMM(0.01)
    groups = {}
    for seg in segments:
        groups.setdefault((seg["net"], seg["layer"]), []).append(seg)
    left = []
    for (net, layer), members in groups.items():
        for i, p in enumerate(members):
            for q in members[i + 1:]:
                found = _overlap(p, q, tolerance)
                if found and found[0] > minimum:
                    left.append((net, board.GetLayerName(layer), pcbnew.ToMM(p["a"][0]) - 100,
                                 100 - pcbnew.ToMM(p["a"][1])))
    return left


def prepass_file():
    """CLI for make_pcb.export_dsn: prepass <board> <out board>; exits 1 if overlaps are left."""
    import pcbnew
    board = pcbnew.LoadBoard(sys.argv[2])
    overlaps, summary, left = prepass(board)
    print(f"DSN pre-pass: overlaps resolved {overlaps}; {summary}", flush=True)
    if left:
        print(f"DSN: {len(left)} same-net overlapping segments left, e.g. {left[:5]}", flush=True)
        sys.exit(1)
    board.Save(sys.argv[3])


if __name__ == "__main__":
    {"prepass": prepass_file, "dump": dump, "fix": fix, "apply": apply, "islands": islands, "prestitch": prestitch,
     "light": light, "twin": twin_vias, "simplify": simplify}[sys.argv[1]]()
