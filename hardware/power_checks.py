"""Power-integrity checks run by make_fab.sh; any failure aborts the fab build.

1. Net-class audit: every net in design.CURRENTS (the largest current through any one branch) must sit in a class
   whose track width carries it on 1 oz outer copper; nets above 0.3 A may not be in Default.
2. Current-capacity paths: for each design.POWER_PATHS entry the net's real copper is a graph (tracks, vias, pads)
   and a max-flow from the source pads to the loads must carry every load's current. Parallel tracks and vias add up,
   so a single thin track or a lone via on the way shows up as a shortfall. The narrowest segment per layer and the
   vias of each net are listed.
4. Vias: no two holes closer than JLC's 0.2 mm (stacked duplicates).
3. Ground planes: In1 and In4 each carry no tracks and no zone but GND; each fill is one piece; under the U1, U2 and
   U5 exposed pads each GND fill is a single unsplit region. The planes and pours are rendered to build/ (make_fab.sh).

Capacities: IPC-2152's finding that inner traces carry at least as much as outer ones of the same cross-section,
with IPC-2221's external curve as the baseline for both: I = 0.048 * dT^0.44 * A^0.725, A in square mils, dT = 20 C.
(IPC-2221's separate inner curve, k = 0.024, is superseded and would halve every inner-layer rating.)
  Copper: outer 1 oz (35 um, 1.378 mil), inner 0.5 oz (17.5 um, 0.689 mil), JLC's 6-layer default stack.
  Via: the barrel's cross-section, pi * drill * 18 um wall (JLC's typical hole copper; an assumption), with the
  inner-layer k: about 0.95 A for a 0.3 mm drill, inside the common 0.5-1 A rule of thumb.

Run: flatpak run --filesystem=$PWD --command=python3 org.kicad.KiCad power_checks.py
"""
import math
import sys
from collections import defaultdict, deque
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import design  # noqa: E402
from make_pcb import BOARD_FILE, NET_CLASSES, NET_CLASS_OF  # noqa: E402

DELTA_T = 20.0
OUTER_MIL, INNER_MIL = 1.378, 0.689
VIA_WALL_MIL = 18e-3 / 0.0254
MIL = 0.0254
HEAVY = 0.3                            # A: above this a net may not sit in Default
PLANE_REFS = (("U1", "31"), ("U2", "9"), ("U5", "57"))


def trace_current(width_mm, outer=True):
    """IPC-2152: an inner trace carries at least what an outer one of the same cross-section does (the planes
    either side spread its heat); IPC-2221's external curve is used as the IPC-2152 baseline for both. Inner copper
    is 0.5 oz, so an inner trace still needs twice the width. (IPC-2221's own inner curve, k = 0.024, is the
    superseded, more conservative one.)"""
    area = (width_mm / MIL) * (OUTER_MIL if outer else INNER_MIL)
    return 0.048 * DELTA_T ** 0.44 * area ** 0.725


def via_current(drill_mm):
    area = math.pi * (drill_mm / MIL) * VIA_WALL_MIL
    return 0.024 * DELTA_T ** 0.44 * area ** 0.725


def width_for(current, outer=True):
    low, high = 0.01, 20.0
    for _ in range(60):
        middle = (low + high) / 2
        low, high = (middle, high) if trace_current(middle, outer) < current else (low, middle)
    return high


# ── 1. net-class audit ───────────────────────────────────────────────────────────────────────────────────────────────
def audit():
    failures = []
    print("\n1. Net-class audit (IPC-2221 external curve, 20 C rise, 1 oz outer)")
    print(f"   {'net':12} {'A':>5}  {'class':10} {'width':>6}  {'needs':>6}  result")
    for net, current in sorted(design.CURRENTS.items(), key=lambda item: -item[1]):
        net_class = NET_CLASS_OF.get(net, "Default")
        width = NET_CLASSES[net_class]["track_width"]
        needs = width_for(current)
        bad = (current > HEAVY and net_class == "Default") or width + 1e-9 < needs
        print(f"   {net:12} {current:5.2f}  {net_class:10} {width:6.2f}  {needs:6.2f}  {'FAIL' if bad else 'ok'}")
        if bad:
            failures.append(f"net class: {net} ({current} A) in {net_class} ({width} mm), needs {needs:.2f} mm")
    return failures


# ── 2. current-capacity paths ────────────────────────────────────────────────────────────────────────────────────────
class Flow:
    def __init__(self):
        self.capacity = defaultdict(float)
        self.adjacent = defaultdict(set)

    def edge(self, a, b, capacity):
        self.capacity[(a, b)] += capacity
        self.capacity[(b, a)] += capacity
        self.adjacent[a].add(b)
        self.adjacent[b].add(a)

    def max_flow(self, source, sink):
        flow = defaultdict(float)
        total = 0.0
        while True:
            parent = {source: None}
            queue = deque([source])
            while queue and sink not in parent:
                node = queue.popleft()
                for other in self.adjacent[node]:
                    if other not in parent and self.capacity[(node, other)] - flow[(node, other)] > 1e-9:
                        parent[other] = node
                        queue.append(other)
            if sink not in parent:
                return total
            step, node = math.inf, sink
            while parent[node] is not None:
                step = min(step, self.capacity[(parent[node], node)] - flow[(parent[node], node)])
                node = parent[node]
            node = sink
            while parent[node] is not None:
                flow[(parent[node], node)] += step
                flow[(node, parent[node])] -= step
                node = parent[node]
            total += step


def net_graph(board, net, pads):
    """Max-flow graph of one net's copper: track endpoints and junctions, vias (one node per layer, barrel edges in
    between), pads. Pads and vias touching a track's body join it at the nearest point."""
    copper_layers = [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.In3_Cu, pcbnew.In4_Cu, pcbnew.B_Cu]
    items = [item for item in list(board.Tracks()) if item.GetNetname() == net]
    tracks = [item for item in items if item.GetClass() == "PCB_TRACK"]
    vias = [item for item in items if item.GetClass() == "PCB_VIA"]
    net_pads = [pad for pad in pads if pad.GetNetname() == net]
    graph = Flow()
    junctions = defaultdict(list)                     # track index -> [(fraction along, node)]

    def attach(point, layer, node, reach=0):
        """Join node to every track on this layer whose copper overlaps a disc of radius `reach` at point (the
        joining copper's own half-width: two tracks connect when their copper overlaps, not only on centrelines)."""
        for index, track in enumerate(tracks):
            if track.GetLayer() != layer or not track.HitTest(point, reach):
                continue
            start, end = track.GetStart(), track.GetEnd()
            span = (end - start)
            length2 = span.x ** 2 + span.y ** 2
            fraction = 0.0 if length2 == 0 else max(0.0, min(1.0, ((point - start).x * span.x + (point - start).y * span.y) / length2))
            junctions[index].append((fraction, node))

    for index, track in enumerate(tracks):
        junctions[index].append((0.0, ("end", track.GetLayer(), track.GetStart().x, track.GetStart().y)))
        junctions[index].append((1.0, ("end", track.GetLayer(), track.GetEnd().x, track.GetEnd().y)))
    for index, track in enumerate(tracks):          # endpoints landing on other tracks' bodies (T-junctions)
        for point in (track.GetStart(), track.GetEnd()):
            attach(point, track.GetLayer(), ("end", track.GetLayer(), point.x, point.y), track.GetWidth() // 2)
    for number, via in enumerate(vias):
        for layer in copper_layers:
            attach(via.GetPosition(), layer, ("via", number, layer), via.GetWidth(pcbnew.F_Cu) // 2)
        capacity = via_current(pcbnew.ToMM(via.GetDrillValue()))
        for upper, lower in zip(copper_layers, copper_layers[1:]):
            graph.edge(("via", number, upper), ("via", number, lower), capacity)
    for pad in net_pads:
        node = ("pad", pad.GetParentFootprint().GetReference(), pad.GetNumber())
        for layer in copper_layers:
            if not pad.IsOnLayer(layer):
                continue
            outline = pad.GetEffectivePolygon(layer, pcbnew.ERROR_INSIDE)
            for index, track in enumerate(tracks):
                if track.GetLayer() != layer or not outline.Collide(track.GetEffectiveShape(layer)):
                    continue
                # The pad joins the track where its centre projects onto it (endpoints inside the pad included).
                start, end = track.GetStart(), track.GetEnd()
                span = end - start
                length2 = span.x ** 2 + span.y ** 2
                offset = pad.GetPosition() - start
                fraction = 0.0 if length2 == 0 else max(0.0, min(1.0, (offset.x * span.x + offset.y * span.y) / length2))
                junctions[index].append((fraction, node))
            for number, via in enumerate(vias):
                if pad.HitTest(via.GetPosition()):
                    graph.edge(node, ("via", number, layer), math.inf)
    for index, track in enumerate(tracks):
        outer = track.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu)
        capacity = trace_current(pcbnew.ToMM(track.GetWidth()), outer)
        points = sorted(junctions[index], key=lambda item: item[0])
        for (_, a), (_, b) in zip(points, points[1:]):
            if a != b:
                graph.edge(a, b, capacity)
    return graph, tracks, vias


def paths(board):
    failures = []
    pads = [pad for footprint in board.GetFootprints() for pad in footprint.Pads()]
    print("\n2. Current-capacity paths (max-flow over the copper; IPC-2152 baseline 20 C, via 18 um wall)")
    print(f"   {'net':11} {'needs A':>7} {'carries A':>9}  narrowest per layer (mm, A)                         vias")
    names = {pcbnew.F_Cu: "F", pcbnew.In1_Cu: "In1", pcbnew.In2_Cu: "In2", pcbnew.In3_Cu: "In3", pcbnew.In4_Cu: "In4",
             pcbnew.B_Cu: "B"}
    for net, sources, loads in design.POWER_PATHS:
        graph, tracks, vias = net_graph(board, net, pads)
        for ref, number in sources:
            graph.edge("SOURCE", ("pad", ref, number), math.inf)
        need = 0.0
        for index, (group, amps) in enumerate(loads):
            for ref, number in group:
                graph.edge(("pad", ref, number), ("load", index), math.inf)
            graph.edge(("load", index), "SINK", amps)
            need += amps
        carried = graph.max_flow("SOURCE", "SINK")
        narrow = {}
        for track in tracks:
            layer = names[track.GetLayer()]
            width = pcbnew.ToMM(track.GetWidth())
            if layer not in narrow or width < narrow[layer]:
                narrow[layer] = width
        narrow_text = "  ".join(f"{layer} {width:.2f}/{trace_current(width, layer in ('F', 'B')):.1f}"
                                for layer, width in sorted(narrow.items()))
        drills = defaultdict(int)
        for via in vias:
            drills[round(pcbnew.ToMM(via.GetDrillValue()), 2)] += 1
        via_text = " ".join(f"{count}x{drill}" for drill, count in sorted(drills.items())) or "-"
        bad = carried + 1e-6 < need
        print(f"   {net:11} {need:7.2f} {carried:9.2f}  {narrow_text:52} {via_text}  {'FAIL' if bad else 'ok'}")
        if bad:
            failures.append(f"current path: {net} carries {carried:.2f} A of the {need:.2f} A it needs")
    return failures


# ── 3. ground plane ──────────────────────────────────────────────────────────────────────────────────────────────────
def ground_plane(board):
    failures = []
    for name, layer in (("In1", pcbnew.In1_Cu), ("In4", pcbnew.In4_Cu)):
        failures += one_plane(board, name, layer)
    return failures


def one_plane(board, name, layer):
    failures = []
    print(f"\n3. Ground plane ({name})")
    foreign_tracks = [item for item in list(board.Tracks()) if item.GetClass() == "PCB_TRACK" and item.GetLayer() == layer]
    if foreign_tracks:
        failures.append(f"{name}: {len(foreign_tracks)} tracks ({sorted({t.GetNetname() for t in foreign_tracks})})")
    zones = [zone for zone in list(board.Zones()) if not zone.GetIsRuleArea() and zone.IsOnLayer(layer)]
    foreign_zones = [zone for zone in zones if zone.GetNetname() != "GND"]
    if foreign_zones:
        failures.append(f"{name}: non-GND zones {[zone.GetNetname() for zone in foreign_zones]}")
    fill = pcbnew.SHAPE_POLY_SET()
    for zone in zones:
        if zone.GetNetname() == "GND":
            fill.BooleanAdd(zone.GetFilledPolysList(layer))
    print(f"   tracks on {name}: {len(foreign_tracks)}; non-GND zones: {len(foreign_zones)}; "
          f"GND fill pieces: {fill.OutlineCount()}")
    if fill.OutlineCount() != 1:
        failures.append(f"{name}: GND fill is in {fill.OutlineCount()} pieces")
    for ref, number in PLANE_REFS:
        footprint = board.FindFootprintByReference(ref)
        exposed = [pad for pad in footprint.Pads() if pad.GetNumber() == number]
        box = exposed[0].GetBoundingBox()
        for pad in exposed[1:]:
            box.Merge(pad.GetBoundingBox())
        box.Inflate(pcbnew.FromMM(1.0))
        window = pcbnew.SHAPE_POLY_SET()
        window.NewOutline()
        for x, y in ((box.GetLeft(), box.GetTop()), (box.GetRight(), box.GetTop()),
                     (box.GetRight(), box.GetBottom()), (box.GetLeft(), box.GetBottom())):
            window.Append(x, y)
        under = pcbnew.SHAPE_POLY_SET(fill)
        under.BooleanIntersection(window)
        covered = under.Area() / window.Area() if window.Area() else 0
        print(f"   under {ref}'s exposed pad (+1 mm): {under.OutlineCount()} piece(s), {covered:.0%} copper")
        if under.OutlineCount() != 1:
            failures.append(f"{name} under {ref}: GND split into {under.OutlineCount()} pieces")
    return failures


def stacked_vias(board):
    """Two vias whose holes come closer than JLC's 0.2 mm hole-to-hole minimum (stacked duplicates included)."""
    vias = [item for item in list(board.Tracks()) if item.GetClass() == "PCB_VIA"]
    failures = []
    for index, a in enumerate(vias):
        for b in vias[index + 1:]:
            gap = (a.GetPosition() - b.GetPosition()).EuclideanNorm() - (a.GetDrillValue() + b.GetDrillValue()) // 2
            if gap < pcbnew.FromMM(0.2):
                failures.append(f"vias {a.GetNetname()}/{b.GetNetname()} at ({pcbnew.ToMM(a.GetPosition().x) - 100:.2f}, "
                                f"{100 - pcbnew.ToMM(a.GetPosition().y):.2f}): holes {pcbnew.ToMM(gap):.2f} mm apart")
    print(f"\n4. Vias: {len(vias)}, holes closer than 0.2 mm: {len(failures)}")
    return failures


def main():
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    failures = audit() + paths(board) + ground_plane(board) + stacked_vias(board)
    print()
    for failure in failures:
        print("FAIL  " + failure)
    print(f"power checks: {len(failures)} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
