"""Two-layer grid router for the lights + power board: A* maze routing with clearance inflation, then
line-of-sight smoothing. Reads build/geometry.json (make_pcb.py geometry), writes build/routes.json
(make_pcb.py import). KiCad's own DRC is the judge afterwards; this only has to get it right enough to pass.

    uv run --no-project --with numpy --with scipy python route.py

Six layers: F.Cu, In2.Cu, In3.Cu and B.Cu are routed; In1.Cu and In4.Cu are solid GND planes. Ground is not routed as
tracks: every SMD ground pad gets a short stub to a via into the planes, and the routed layers carry GND pours as well.
"""
import heapq
import json
import math
import os
import random
from pathlib import Path

import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"
RESOLUTION = 0.1                       # mm per cell
MARGIN = 0.07                          # rasterisation slack on every clearance (0.05 left 0.02 mm DRC misses)
PAINT_SLACK = RESOLUTION / 2          # routed copper paints half a cell wide: a 0.15 track otherwise owns only its
                                       # centre-line cells and its real edge sits 0.075 mm nearer than the grid thinks
SMOOTH_MARGIN = 0.12                   # string-pulled segments are only sampled on the grid: up to 0.04 mm DRC misses at 0.07
EDGE_CLEARANCE = 0.35
HOLE_CLEARANCE = 0.3
VIA_HOLE_TO_COPPER = 0.25              # KiCad board setup "hole clearance": drill wall to foreign copper
VIA_COST = float(os.environ.get("ROUTE_VIA_COST", "3.0"))   # mm-equivalent per layer change
LAYER_COST = tuple(float(v) for v in os.environ.get("ROUTE_LAYER_COST", "1.0,1.15,1.15,1.25").split(","))   # F, In2, In3, B
# Routing layers. Default: In1 and In4 are solid GND planes that every GND via lands in; they are never routed.
LAYERS = tuple(os.environ.get("ROUTE_LAYERS", "F,In2,In3,B").split(","))
ALL_LAYERS = tuple(range(len(LAYERS)))

# +5V: from L1 through the output capacitors to the Pi pads and the LED sense resistor is heavy; the logic branch
# (BIAS, U3/U4/C8/C9, D3, D4, the divider top, test pad) is light.
HEAVY_5V = {("L1", "2"), ("J2", "1"), ("R26", "1"), ("C26", "1"), ("C27", "1"), ("C28", "1"), ("C29", "1")}
SOURCE_5V = ("L1", "2")
LIGHT_5V_WIDTH = 0.4
NECK_DOWN = (0.5, 0.3, 0.2, 0.15, 0.12)      # after the class width: narrower, for pins a wide track can't reach
# TSSOP buffers with five GND pins (4 x /OE tied low + GND): each GND pin gets a fixed dogbone, a short stub inward to
# its own via under the body, so they never compete with the arm signals for stitching room. The vias sit
# DOGBONE_OFFSET off the package centreline, leaving a channel under the body for signals.
GROUND_COMB_REFS = ("U3", "U4")
MCU_REFS = ("U5", "U6", "Y1", "J9")
LOCAL_SUPPLY_REFS = ("U5", "U6")
LOCAL_SUPPLY_NETS = ("+3V3", "+1V1")
DOGBONE_OFFSET = 1.55
# Inward first (under the body), then outward past the pad row when the other side of the board has no room inside.
DOGBONE_OFFSETS = (DOGBONE_OFFSET, 1.35, 1.75, 1.15, 0.95, 4.1, 4.4, 4.7)
# Regulators with an exposed GND pad: GND pins beside it tie straight in to it (stitching them outward walls in their
# neighbours, e.g. the LM76005's EN pin between GND 17 and 19), and the pad gets a grid of thermal vias into In1.
EXPOSED_PAD_REFS = ("U1", "U2", "U5")
THERMAL_VIA_PITCH = 1.0
# The RP2040 dissipates ~0.1 W and the LM76005's 1210 output caps sit under it on B.Cu: one column of three vias
# on its left edge (offsets from the exposed pad's centre) grounds it and leaves In2 open under the rest of the chip.
THERMAL_VIA_POINTS = {"U5": ((-1.4, -1.15), (-1.4, 0.0), (-1.4, 1.15))}
THERMAL_VIA_INSET = 0.45
# +3V3 and +1V1 are not here: routed first they ring the RP2040's QFN on F.Cu (IOVDD on all four sides) and seal its
# signal pins in. Routed with the signals, each supply pin reaches its own decoupling cap and a via.
NET_ORDER_FIRST = ("VBAT_IN", "VBAT", "VIN_PI", "+5V", "+5V_LED_SW", "+5V_LED", "VIN_BKP", "+5V_CUBE", "+5V_MCU",
                   "CUBE_VSENSE", "BKP_PG")


class Grid:
    def __init__(self, geometry):
        outline = np.array(geometry["outline"])
        self.x0, self.y0 = outline[:, 0].min() - 2, outline[:, 1].min() - 2
        self.nx = int((outline[:, 0].max() + 2 - self.x0) / RESOLUTION) + 1
        self.ny = int((outline[:, 1].max() + 2 - self.y0) / RESOLUTION) + 1
        xs = self.x0 + np.arange(self.nx) * RESOLUTION
        ys = self.y0 + np.arange(self.ny) * RESOLUTION
        self.cx, self.cy = np.meshgrid(xs, ys, indexing="ij")
        inside = points_in_polygon(self.cx, self.cy, outline)
        self.edge_distance = ndimage.distance_transform_edt(inside) * RESOLUTION
        # copper owner per layer: 0 free, -1 no-net copper / hole, else net index
        self.owner = np.zeros((len(LAYERS), self.nx, self.ny), dtype=np.int32)
        self.clearance = np.zeros((len(LAYERS), self.nx, self.ny), dtype=np.float32)
        self.net_ids = {"": -1}
        self.class_of = geometry["classes"]
        self.rules = geometry["rules"]
        for x, y, diameter in geometry["holes"]:
            self.paint_disk(ALL_LAYERS, x, y, diameter / 2, -1, HOLE_CLEARANCE)
        # Rule areas that forbid tracks (In2 under the switchers' hot loops, the standoff washers on F.Cu): per
        # layer, the distance (mm) from each cell to the nearest forbidden cell. Vias may still pass through them.
        blocked = np.zeros((len(LAYERS), self.nx, self.ny), dtype=bool)
        for keepout in geometry.get("keepouts", []):
            mask = points_in_polygon(self.cx, self.cy, np.array(keepout["polygon"]))
            for name in keepout["layers"]:
                if name in LAYERS:
                    blocked[LAYERS.index(name)] |= mask
        self.keepout_distance = [ndimage.distance_transform_edt(~blocked[layer]) * RESOLUTION if blocked[layer].any()
                                 else np.full((self.nx, self.ny), np.inf) for layer in ALL_LAYERS]

    def keepout_clear(self, layer, half_width):
        return self.keepout_distance[layer] > half_width + RESOLUTION

    def net_id(self, net):
        if net not in self.net_ids:
            self.net_ids[net] = len(self.net_ids)
        return self.net_ids[net]

    def rule(self, net, key):
        return self.rules[self.class_of.get(net, "Default")][key]

    def index(self, x, y):
        return int(round((x - self.x0) / RESOLUTION)), int(round((y - self.y0) / RESOLUTION))

    def window(self, x0, y0, x1, y1):
        i0, j0 = self.index(x0, y0)
        i1, j1 = self.index(x1, y1)
        return slice(max(i0, 0), min(i1 + 1, self.nx)), slice(max(j0, 0), min(j1 + 1, self.ny))

    def paint_box(self, layers, box, owner, clearance):
        si, sj = self.window(*box)
        for layer in layers:
            self.owner[layer, si, sj] = owner
            self.clearance[layer, si, sj] = clearance

    def paint_disk(self, layers, x, y, radius, owner, clearance):
        si, sj = self.window(x - radius, y - radius, x + radius, y + radius)
        mask = (self.cx[si, sj] - x) ** 2 + (self.cy[si, sj] - y) ** 2 <= radius ** 2
        for layer in layers:
            region = self.owner[layer, si, sj]
            region[mask] = owner
            self.clearance[layer, si, sj][mask] = clearance

    def paint_segment(self, layer, start, end, radius, owner, clearance):
        length = math.dist(start, end)
        steps = max(int(length / (RESOLUTION / 2)), 1)
        for step in range(steps + 1):
            t = step / steps
            self.paint_disk((layer,), start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t,
                            radius, owner, clearance)

    def free_space(self, net):
        """Per layer: distance (mm) from each cell to the nearest foreign copper, minus that copper's extra
        clearance demand, and the board edge distance."""
        own = self.net_id(net)
        own_clearance = self.rule(net, "clearance")
        result = []
        for layer in ALL_LAYERS:
            foreign = (self.owner[layer] != 0) & (self.owner[layer] != own)
            distance, (ii, jj) = ndimage.distance_transform_edt(~foreign, return_indices=True)
            needed = np.maximum(self.clearance[layer][ii, jj], own_clearance)
            result.append(distance * RESOLUTION - needed)
        return result


def points_in_polygon(px, py, polygon):
    inside = np.zeros(px.shape, dtype=bool)
    count = len(polygon)
    for index in range(count):
        x0, y0 = polygon[index]
        x1, y1 = polygon[(index + 1) % count]
        crosses = ((y0 > py) != (y1 > py)) & (px < (x1 - x0) * (py - y0) / ((y1 - y0) or 1e-12) + x0)
        inside ^= crosses
    return inside


class Router:
    def __init__(self, geometry):
        self.grid = Grid(geometry)
        self.pads = geometry["pads"]
        self.tracks, self.vias, self.failed = [], [], []
        self.paint_pads()
        self.fixed_tracks, self.fixed_vias = self.ground_combs()
        self.base_owner = self.grid.owner.copy()
        self.base_clearance = self.grid.clearance.copy()

    def paint_pads(self):
        for pad in self.pads:
            layers = tuple(LAYERS.index(layer) for layer in pad["layers"] if layer in LAYERS)
            owner = self.grid.net_id(pad["net"]) if pad["net"] else -1
            clearance = self.grid.rule(pad["net"], "clearance")
            if pad["circle"]:
                x0, y0, x1, y1 = pad["box"]
                self.grid.paint_disk(layers, (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, owner, clearance)
            else:
                self.grid.paint_box(layers, pad["box"], owner, clearance)

    def ground_combs(self):
        grid = self.grid
        rules = grid.rules["Ground"]
        own = grid.net_id("GND")
        tracks, vias = [], []
        self.fixed_ground_pads = {(pad["ref"], pad["number"]) for pad in self.pads
                                  if pad["ref"] in GROUND_COMB_REFS and pad["net"] == "GND"}
        for ref in GROUND_COMB_REFS:
            pads = [pad for pad in self.pads if pad["ref"] == ref]
            xs = [pad["centre"][0] for pad in pads]
            ys = [pad["centre"][1] for pad in pads]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            x0, y0, x1, y1 = pads[0]["box"]
            rows_along_x = y1 - y0 > x1 - x0          # pads long in y: two rows running along x
            placed, homeless = [], []
            for pad in (pad for pad in pads if pad["net"] == "GND"):
                px, py = pad["centre"]
                layer = pad["layers"][0]
                via = None
                for offset in DOGBONE_OFFSETS:
                    spot = ((px, cy + math.copysign(offset, py - cy)) if rows_along_x
                            else (cx + math.copysign(offset, px - cx), py))
                    if (via is None and self.via_spot_free(*spot)
                            and self.segment_free(layer, (px, py), spot, rules["track_width"] / 2)):
                        via = spot
                if via is None:
                    homeless.append(pad)
                    continue
                placed.append(via)
                tracks.append({"net": "GND", "layer": layer, "width": rules["track_width"],
                               "start": [round(px, 4), round(py, 4)], "end": [round(via[0], 4), round(via[1], 4)]})
                grid.paint_segment(LAYERS.index(layer), (px, py), via, rules["track_width"] / 2 + PAINT_SLACK, own,
                                   rules["clearance"])
                vias.append({"net": "GND", "at": [round(via[0], 4), round(via[1], 4)],
                             "diameter": rules["via_diameter"], "drill": rules["via_drill"]})
                grid.paint_disk(ALL_LAYERS, via[0], via[1], rules["via_diameter"] / 2 + PAINT_SLACK, own,
                                self.via_clearance("GND"))
            for pad in homeless:
                if not self.tie_to_neighbour_via(pad, placed, rows_along_x, (cx, cy), tracks):
                    self.fixed_ground_pads.discard((ref, pad["number"]))
                    print(f"dogbone: no via room for {ref}.{pad['number']}, left to stitching")
        for ref in EXPOSED_PAD_REFS:
            self.tie_exposed_pad(ref, tracks, vias)
        return tracks, vias

    def via_spot_free(self, x, y):
        """A GND via here would clear every foreign pad and via on all three routed layers (fixed copper is laid
        before routing, but parts on the other side are already there)."""
        grid = self.grid
        rules = grid.rules["Ground"]
        radius = rules["via_diameter"] / 2
        i, j = grid.index(x, y)
        if grid.edge_distance[i, j] < radius + EDGE_CLEARANCE + MARGIN:
            return False
        free = grid.free_space("GND")
        return all(free[layer][i, j] >= radius + MARGIN + self.via_hole_extra("GND") for layer in ALL_LAYERS)

    def segment_free(self, layer_name, start, end, half_width):
        free = self.grid.free_space("GND")[LAYERS.index(layer_name)]
        steps = max(int(math.dist(start, end) / (RESOLUTION / 2)), 1)
        for step in range(steps + 1):
            t = step / steps
            i, j = self.grid.index(start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t)
            if free[i, j] < half_width + MARGIN:
                return False
        return True

    def tie_to_neighbour_via(self, pad, placed, rows_along_x, centre, tracks):
        """No via fits at this pin: run in to the nearest dogbone via of the same pad row along its offset line."""
        grid = self.grid
        rules = grid.rules["Ground"]
        half = rules["track_width"] / 2
        px, py = pad["centre"]
        layer = pad["layers"][0]
        side = (lambda point: point[1] > centre[1]) if rows_along_x else (lambda point: point[0] > centre[0])
        same_row = [via for via in placed if side(via) == side((px, py))]
        for via in sorted(same_row, key=lambda via: math.dist(via, (px, py))):
            corner = (px, via[1]) if rows_along_x else (via[0], py)
            if self.segment_free(layer, (px, py), corner, half) and self.segment_free(layer, corner, via, half):
                for start, end in (((px, py), corner), (corner, via)):
                    tracks.append({"net": "GND", "layer": layer, "width": rules["track_width"],
                                   "start": [round(start[0], 4), round(start[1], 4)],
                                   "end": [round(end[0], 4), round(end[1], 4)]})
                    grid.paint_segment(LAYERS.index(layer), start, end, half + PAINT_SLACK, grid.net_id("GND"),
                                       rules["clearance"])
                return True
        return False

    def tie_exposed_pad(self, ref, tracks, vias):
        grid = self.grid
        rules = grid.rules["Ground"]
        own = grid.net_id("GND")
        ground = [pad for pad in self.pads if pad["ref"] == ref and pad["net"] == "GND"]
        area = {}
        for pad in ground:
            x0, y0, x1, y1 = pad["box"]
            area[pad["number"]] = area.get(pad["number"], 0.0) + (x1 - x0) * (y1 - y0)
        exposed = max(area, key=area.get)
        boxes = [pad["box"] for pad in ground if pad["number"] == exposed]
        ex0, ey0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        ex1, ey1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        for pad in ground:
            self.fixed_ground_pads.add((ref, pad["number"]))
        for pad in (pad for pad in ground if pad["number"] != exposed):
            px, py = pad["centre"]
            if ey0 < py < ey1:
                end = (ex1 - 0.2 if px > ex1 else ex0 + 0.2, py)
            elif ex0 < px < ex1:
                end = (px, ey1 - 0.2 if py > ey1 else ey0 + 0.2)
            else:
                self.fixed_ground_pads.discard((ref, pad["number"]))
                continue
            layer = pad["layers"][0]
            if not self.segment_free(layer, (px, py), end, rules["track_width"] / 2):
                self.fixed_ground_pads.discard((ref, pad["number"]))
                continue
            tracks.append({"net": "GND", "layer": layer, "width": rules["track_width"],
                           "start": [round(px, 4), round(py, 4)], "end": [round(end[0], 4), round(end[1], 4)]})
            grid.paint_segment(LAYERS.index(layer), (px, py), end, rules["track_width"] / 2 + PAINT_SLACK, own,
                               rules["clearance"])
        columns = int((ex1 - ex0 - 2 * THERMAL_VIA_INSET) / THERMAL_VIA_PITCH) + 1
        rows = int((ey1 - ey0 - 2 * THERMAL_VIA_INSET) / THERMAL_VIA_PITCH) + 1
        cx, cy = (ex0 + ex1) / 2, (ey0 + ey1) / 2
        points = THERMAL_VIA_POINTS.get(ref) or [((column - (columns - 1) / 2) * THERMAL_VIA_PITCH,
                                                  (row - (rows - 1) / 2) * THERMAL_VIA_PITCH)
                                                 for column in range(columns) for row in range(rows)]
        for dx, dy in points:
            if True:
                x, y = cx + dx, cy + dy
                if not self.via_spot_free(x, y):
                    print(f"thermal via at ({x:.2f}, {y:.2f}) under {ref} skipped: foreign copper on another layer")
                    continue
                vias.append({"net": "GND", "at": [round(x, 4), round(y, 4)], "diameter": rules["via_diameter"],
                             "drill": rules["via_drill"]})
                grid.paint_disk(ALL_LAYERS, x, y, rules["via_diameter"] / 2 + PAINT_SLACK, own, self.via_clearance("GND"))

    def via_hole_extra(self, net):
        """How much further than its copper clearance a via of this net must sit from foreign copper, so that its
        drill wall keeps VIA_HOLE_TO_COPPER (inner layers drop the unused via pad, leaving only the hole)."""
        annulus = (self.grid.rule(net, "via_diameter") - self.grid.rule(net, "via_drill")) / 2
        return max(0.0, VIA_HOLE_TO_COPPER - annulus - self.grid.rule(net, "clearance"))

    def via_clearance(self, net):
        annulus = (self.grid.rule(net, "via_diameter") - self.grid.rule(net, "via_drill")) / 2
        return max(self.grid.rule(net, "clearance"), VIA_HOLE_TO_COPPER - annulus)

    # ── search ──
    def legal(self, free, edge, half_width, margin=MARGIN):
        return [(free[layer] >= half_width + margin) & (edge >= half_width + EDGE_CLEARANCE + margin)
                & self.grid.keepout_clear(layer, half_width) for layer in ALL_LAYERS]

    def search(self, net, sources, is_target, heuristic_points, half_width, via_radius, kind):
        grid = self.grid
        free = grid.free_space(net)
        legal = self.legal(free, grid.edge_distance, half_width)
        via_ok = grid.edge_distance >= via_radius + EDGE_CLEARANCE + MARGIN
        hole_extra = self.via_hole_extra(net)
        for layer in ALL_LAYERS:
            via_ok = via_ok & (free[layer] >= via_radius + MARGIN + hole_extra)
        own = grid.net_id(net)
        for layer in ALL_LAYERS:
            legal[layer] |= (grid.owner[layer] == own) & (free[layer] >= half_width + MARGIN) \
                & grid.keepout_clear(layer, half_width)
        # Free layer changes only inside this net's existing vias and through-hole pads. Own tracks crossing on all
        # three layers are not a via: changing layer there would drop a new via without checking its room.
        own_through = np.zeros((grid.nx, grid.ny), dtype=bool)
        for via in self.vias + self.fixed_vias:
            if via["net"] == net:
                i, j = grid.index(*via["at"])
                own_through[i, j] = True
        for pad in self.pads:
            if pad["net"] == net and all(layer in pad["layers"] for layer in LAYERS):
                si, sj = grid.window(*pad["box"])
                own_through[si, sj] = True
        hx = np.array([p[0] for p in heuristic_points])
        hy = np.array([p[1] for p in heuristic_points])

        def heuristic(i, j):
            x, y = grid.x0 + i * RESOLUTION, grid.y0 + j * RESOLUTION
            return float(np.min(np.hypot(hx - x, hy - y)))

        layer_cost = LAYER_COST
        best = {}
        came = {}
        heap = []
        self.last_legal = legal
        for state in (state for state in sources if legal[state[0]][state[1], state[2]]):
            best[state] = 0.0
            heapq.heappush(heap, (heuristic(state[1], state[2]), 0.0, state))
        moves = [(di, dj, math.hypot(di, dj) * RESOLUTION) for di in (-1, 0, 1) for dj in (-1, 0, 1) if di or dj]
        expanded = 0
        while heap:
            _, cost, state = heapq.heappop(heap)
            if cost > best.get(state, math.inf):
                continue
            layer, i, j = state
            if is_target(state):
                return self.trace(came, state)
            expanded += 1
            if expanded > 900000:
                return None
            for di, dj, step in moves:
                ni, nj = i + di, j + dj
                if not (0 <= ni < grid.nx and 0 <= nj < grid.ny) or not legal[layer][ni, nj]:
                    continue
                new_state = (layer, ni, nj)
                new_cost = cost + step * layer_cost[layer]
                if new_cost < best.get(new_state, math.inf):
                    best[new_state] = new_cost
                    came[new_state] = state
                    heapq.heappush(heap, (new_cost + heuristic(ni, nj), new_cost, new_state))
            if via_ok[i, j] or own_through[i, j]:
                for other_layer in ALL_LAYERS:
                    if other_layer == layer or not legal[other_layer][i, j]:
                        continue
                    other = (other_layer, i, j)
                    new_cost = cost + VIA_COST
                    if new_cost < best.get(other, math.inf):
                        best[other] = new_cost
                        came[other] = state
                        heapq.heappush(heap, (new_cost + heuristic(i, j), new_cost, other))
        return None

    @staticmethod
    def trace(came, state):
        path = [state]
        while state in came:
            state = came[state]
            path.append(state)
        return path[::-1]

    # ── geometry out ──
    def point(self, state):
        return (self.grid.x0 + state[1] * RESOLUTION, self.grid.y0 + state[2] * RESOLUTION)

    def segment_legal(self, layer, start, end, legal):
        length = math.dist(start, end)
        steps = max(int(length / (RESOLUTION / 2)), 1)
        for step in range(steps + 1):
            t = step / steps
            i, j = self.grid.index(start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t)
            if not legal[layer][i, j]:
                return False
        return True

    def smooth(self, net, runs, half_width):
        """String-pull each single-layer run: keep the farthest point visible in a straight legal line."""
        free = self.grid.free_space(net)
        legal = self.legal(free, self.grid.edge_distance, half_width, SMOOTH_MARGIN)
        own = self.grid.net_id(net)
        for layer in ALL_LAYERS:
            legal[layer] |= (self.grid.owner[layer] == own) & (free[layer] >= half_width + SMOOTH_MARGIN) \
                & self.grid.keepout_clear(layer, half_width)
        smoothed = []
        for layer, points in runs:
            kept = [points[0]]
            index = 0
            while index < len(points) - 1:
                far = len(points) - 1
                while far > index + 1 and not self.segment_legal(layer, points[index], points[far], legal):
                    far -= 1
                kept.append(points[far])
                index = far
            smoothed.append((layer, kept))
        return smoothed

    def commit(self, net, path, half_width, via_radius, via_drill, start_point=None, end_point=None):
        runs, current = [], [self.point(path[0])]
        layer = path[0][0]
        via_points = []
        for previous, state in zip(path, path[1:]):
            if state[0] != previous[0]:
                runs.append((layer, current))
                via_points.append(self.point(state))
                layer, current = state[0], [self.point(state)]
            else:
                current.append(self.point(state))
        runs.append((layer, current))
        if start_point is not None:
            runs[0][1].insert(0, start_point)
        if end_point is not None:
            runs[-1][1].append(end_point)
        clearance = self.grid.rule(net, "clearance")
        own = self.grid.net_id(net)
        for layer, points in self.smooth(net, runs, half_width):
            for start, end in zip(points, points[1:]):
                if math.dist(start, end) < 1e-6:
                    continue
                self.tracks.append({"net": net, "layer": LAYERS[layer], "width": round(2 * half_width, 3),
                                    "start": [round(start[0], 4), round(start[1], 4)],
                                    "end": [round(end[0], 4), round(end[1], 4)]})
                self.grid.paint_segment(layer, start, end, half_width + PAINT_SLACK, own, clearance)
        existing = [via["at"] for via in self.vias + self.fixed_vias if via["net"] == net]
        for x, y in via_points:
            if any(math.dist((x, y), at) < RESOLUTION for at in existing):
                continue
            self.vias.append({"net": net, "at": [round(x, 4), round(y, 4)], "diameter": 2 * via_radius,
                              "drill": via_drill})
            self.grid.paint_disk(ALL_LAYERS, x, y, via_radius + PAINT_SLACK, own, self.via_clearance(net))

    # ── nets ──
    def pad_states(self, pad):
        grid = self.grid
        si, sj = grid.window(*pad["box"])
        states = []
        for layer_name in pad["layers"]:
            if layer_name not in LAYERS:
                continue
            layer = LAYERS.index(layer_name)
            for i in range(si.start, si.stop):
                for j in range(sj.start, sj.stop):
                    if grid.owner[layer, i, j] == grid.net_id(pad["net"]):
                        states.append((layer, i, j))
        return states

    def route_net(self, net, members):
        grid = self.grid
        kind = "power" if grid.class_of.get(net, "Default") != "Default" else "signal"
        width = grid.rule(net, "track_width")
        via_radius = grid.rule(net, "via_diameter") / 2
        via_drill = grid.rule(net, "via_drill")
        connected = [members[0]]
        remaining = members[1:]
        if net == "+5V":
            remaining.sort(key=lambda pad: (pad["ref"], pad["number"]) not in HEAVY_5V)
            connected = [next(pad for pad in members if (pad["ref"], pad["number"]) == SOURCE_5V)]
            remaining = [pad for pad in remaining + [members[0]] if pad is not connected[0]]
            remaining.sort(key=lambda pad: (pad["ref"], pad["number"]) not in HEAVY_5V)
        while remaining:
            if net != "+5V":
                remaining.sort(key=lambda pad: min(math.dist(pad["centre"], c["centre"]) for c in connected))
            pad = remaining.pop(0)
            heavy = net != "+5V" or (pad["ref"], pad["number"]) in HEAVY_5V
            first_width = width if heavy else LIGHT_5V_WIDTH
            target_cells = set()
            for other in connected:
                target_cells.update(self.pad_states(other))
            for track in self.tracks:
                if track["net"] == net:
                    layer = LAYERS.index(track["layer"])
                    for t in np.linspace(0, 1, max(int(math.dist(track["start"], track["end"]) / RESOLUTION), 2)):
                        x = track["start"][0] + (track["end"][0] - track["start"][0]) * t
                        y = track["start"][1] + (track["end"][1] - track["start"][1]) * t
                        target_cells.add((layer, *grid.index(x, y)))
            sources = [state for state in self.pad_states(pad) if state not in target_cells]
            if not sources:
                connected.append(pad)
                continue
            heuristic_points = [c["centre"] for c in connected] + [t["end"] for t in self.tracks if t["net"] == net]
            path = None
            for try_width in [first_width] + [w for w in NECK_DOWN if w < first_width]:
                half_width = try_width / 2
                path = self.search(net, sources, lambda state: state in target_cells, heuristic_points, half_width,
                                   via_radius, kind)
                if path is not None:
                    break
            if path is None:
                self.failed.append(f"{net}: {pad['ref']}.{pad['number']}")
                continue
            end_state = path[-1]
            end_pad = next((c for c in connected if end_state in set(self.pad_states(c))), None)
            start_point = tuple(pad["centre"]) if self.centre_legal(pad, path[0][0]) else None
            if end_pad is None:
                end_point = self.snap_to_track(net, end_state)
            else:
                end_point = tuple(end_pad["centre"]) if self.centre_legal(end_pad, end_state[0]) else None
            self.commit(net, path, half_width, via_radius, via_drill, start_point=start_point, end_point=end_point)
            connected.append(pad)

    def centre_legal(self, pad, layer):
        """Can the track run to the pad centre at the width just searched? If not it ends where it entered the pad."""
        i, j = self.grid.index(*pad["centre"])
        return bool(self.last_legal[layer][i, j])

    def snap_to_track(self, net, state):
        """End a branch on the centreline of the track it reached, so KiCad sees the T-junction."""
        x, y = self.point(state)
        best, best_distance = (x, y), math.inf
        for track in self.tracks:
            if track["net"] != net or LAYERS.index(track["layer"]) != state[0]:
                continue
            (x0, y0), (x1, y1) = track["start"], track["end"]
            dx, dy = x1 - x0, y1 - y0
            t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / ((dx * dx + dy * dy) or 1e-12)))
            px, py = x0 + dx * t, y0 + dy * t
            if math.dist((x, y), (px, py)) < best_distance:
                best, best_distance = (px, py), math.dist((x, y), (px, py))
        return best

    def stitch_ground(self):
        """Each top-only GND pad: a short stub to a via that lands in free bottom copper (the plane)."""
        grid = self.grid
        rules = grid.rules["Ground"]
        via_radius, half_width = rules["via_diameter"] / 2, rules["track_width"] / 2
        stitched_pads = []
        # Small (fine-pitch) pads first: they have the fewest places to put a via; big pads find room anywhere.
        pending = sorted((pad for pad in self.pads if pad["net"] == "GND" and len(pad["layers"]) == 1
                          and (pad["ref"], pad["number"]) not in self.fixed_ground_pads),
                         key=lambda pad: (pad["box"][2] - pad["box"][0]) * (pad["box"][3] - pad["box"][1]))
        for _ in range(2):
            pending = [pad for pad in pending if not self.stitch_pad(pad, stitched_pads, via_radius, half_width,
                                                                     rules)]
        self.failed.extend(f"GND stitch: {pad['ref']}.{pad['number']}" for pad in pending)

    def stitch_pad(self, pad, stitched_pads, via_radius, half_width, rules):
        grid = self.grid
        for _ in (0,):
            free = grid.free_space("GND")
            here = LAYERS.index(pad["layers"][0])
            via_ok = grid.edge_distance >= via_radius + EDGE_CLEARANCE + MARGIN
            hole_extra = self.via_hole_extra("GND")
            for layer in ALL_LAYERS:
                via_ok = via_ok & (free[layer] >= via_radius + MARGIN + hole_extra)
            cx, cy = pad["centre"]

            stitched = set()
            for item in self.vias:
                if item["net"] == "GND":
                    stitched.add((here, *grid.index(*item["at"])))
            for track in self.tracks:
                if track["net"] == "GND" and LAYERS.index(track["layer"]) == here:
                    for t in np.linspace(0, 1, max(int(math.dist(track["start"], track["end"]) / RESOLUTION), 2)):
                        stitched.add((0, *grid.index(track["start"][0] + (track["end"][0] - track["start"][0]) * t,
                                                     track["start"][1] + (track["end"][1] - track["start"][1]) * t)))
            for done in stitched_pads:
                stitched.update(state for state in self.pad_states(done) if state[0] == here)

            def is_target(state, via_ok=via_ok, cx=cx, cy=cy, stitched=stitched, here=here):
                if state in stitched:
                    return True
                return (state[0] == here and via_ok[state[1], state[2]]
                        and math.dist(self.point(state), (cx, cy)) > 0.7)

            sources = self.pad_states(pad)
            path = self.search("GND", sources, is_target, [(cx + 1.0, cy)], half_width, via_radius, "power")
            if path is None or len(path) > 100:
                return False
            reused = path[-1] in stitched
            self.commit("GND", path, half_width, via_radius, rules["via_drill"], start_point=(cx, cy),
                        end_point=self.point(path[-1]))
            stitched_pads.append(pad)
            if reused:
                return True
            x, y = self.point(path[-1])
            self.vias.append({"net": "GND", "at": [round(x, 4), round(y, 4)], "diameter": 2 * via_radius,
                              "drill": rules["via_drill"]})
            grid.paint_disk(ALL_LAYERS, x, y, via_radius + PAINT_SLACK, grid.net_id("GND"), self.via_clearance("GND"))
            return True

    # ── rip-up and reroute ──
    def repaint(self):
        """Grid back to pads + holes, then every committed track and via."""
        grid = self.grid
        grid.owner[...] = self.base_owner
        grid.clearance[...] = self.base_clearance
        for track in self.tracks:
            grid.paint_segment(LAYERS.index(track["layer"]), track["start"], track["end"], track["width"] / 2 + PAINT_SLACK,
                               grid.net_id(track["net"]), grid.rule(track["net"], "clearance"))
        for via in self.vias:
            grid.paint_disk(ALL_LAYERS, via["at"][0], via["at"][1], via["diameter"] / 2 + PAINT_SLACK, grid.net_id(via["net"]),
                            self.via_clearance(via["net"]))

    def rip(self, nets):
        self.tracks = [track for track in self.tracks if track["net"] not in nets]
        self.vias = [via for via in self.vias if via["net"] not in nets]
        self.repaint()

    def blockers(self, net, members):
        """Nets whose tracks sit where this net would route if only pads were in the way."""
        grid = self.grid
        saved_owner, saved_clearance = grid.owner.copy(), grid.clearance.copy()
        grid.owner[...] = self.base_owner
        grid.clearance[...] = self.base_clearance
        found = set()
        width = grid.rule(net, "track_width")
        via_radius = grid.rule(net, "via_diameter") / 2
        anchor = members[0]
        anchor_cells = set(self.pad_states(anchor))
        for pad in members[1:]:
            sources = self.pad_states(pad)
            path = self.search(net, sources, lambda state: state in anchor_cells, [anchor["centre"]], width / 2,
                               via_radius, "signal")
            if path is None:
                continue
            for layer, i, j in path:
                si, sj = slice(max(i - 6, 0), i + 7), slice(max(j - 6, 0), j + 7)
                owners = set(np.unique(saved_owner[layer, si, sj]).tolist())
                found.update(owners)
        grid.owner[...] = saved_owner
        grid.clearance[...] = saved_clearance
        names = {index: name for name, index in grid.net_ids.items()}
        return {names[index] for index in found if index > 0 and names[index] != net}

    def run(self, order, signals_first=False):
        nets = {}
        for pad in self.pads:
            if pad["net"] and pad["net"] != "GND":
                nets.setdefault(pad["net"], []).append(pad)
        power = [net for net in order if net in NET_ORDER_FIRST]
        signals = [net for net in order if net not in power]
        self.stitch_ground()
        if signals_first:
            for net in signals + power:
                if net in nets and len(nets[net]) > 1:
                    self.route_net(net, nets[net])
            return
        for net in power:
            if net in nets and len(nets[net]) > 1:
                self.route_net(net, nets[net])
        self.route_local_supplies()
        for net in signals:
            if net in nets and len(nets[net]) > 1:
                self.route_net(net, nets[net])

    def route_local_supplies(self):
        """Each supply pin of the QFN to its nearest decoupling cap first, as a short local link; the rest of the
        supply net joins those links later. Routed whole, the supply rings the chip and seals its signal pins in."""
        for pad in self.pads:
            if pad["ref"] not in LOCAL_SUPPLY_REFS or pad["net"] not in LOCAL_SUPPLY_NETS:
                continue
            caps = [other for other in self.pads if other["net"] == pad["net"] and other["ref"].startswith("C")]
            if not caps:
                continue
            nearest = min(caps, key=lambda other: math.dist(other["centre"], pad["centre"]))
            self.route_net(pad["net"], [nearest, pad])
        self.failed = [f for f in self.failed if f.split(":")[0] not in LOCAL_SUPPLY_NETS]


def shuffled(order, seed):
    """Keep the power nets first; shuffle the signal nets for a multi-start."""
    if not seed:
        return order
    power = [net for net in order if net in NET_ORDER_FIRST]
    rest = [net for net in order if net not in NET_ORDER_FIRST]
    head, tail = rest[:MCU_HEAD[0]], rest[MCU_HEAD[0]:]
    random.Random(seed).shuffle(tail)
    return power + head + tail


MCU_HEAD = [0]                         # how many MCU nets lead the signal order (set by net_order, kept by shuffled)


def net_order(geometry):
    nets = {}
    for pad in geometry["pads"]:
        if pad["net"] and pad["net"] != "GND":
            nets.setdefault(pad["net"], []).append(pad["centre"])
    def span(net):
        return max(math.dist(a, b) for a in nets[net] for b in nets[net])

    # The RP2040's own nets go right after power, shortest first: its 0.4 mm QFN escapes must be claimed before
    # longer nets cross its neighbourhood.
    mcu_nets = {pad["net"] for pad in geometry["pads"] if pad["ref"] in MCU_REFS and pad["net"]} - {"GND"}
    mcu = sorted((net for net in nets if net in mcu_nets and net not in NET_ORDER_FIRST), key=span)
    arm = sorted((net for net in nets if net.endswith(("_CLK", "_DAT")) and net not in NET_ORDER_FIRST
                  and net not in mcu), key=span, reverse=True)
    rest = sorted((net for net in nets if net not in NET_ORDER_FIRST and net not in arm and net not in mcu), key=span)
    MCU_HEAD[0] = len(mcu)
    return [net for net in NET_ORDER_FIRST if net in nets] + mcu + arm + rest


def main():
    geometry = json.loads((BUILD / "geometry.json").read_text())
    order = shuffled(net_order(geometry), int(os.environ.get("ROUTE_SEED", "0")))
    signals_first = os.environ.get("ROUTE_ORDER", "power") == "signals"
    output = BUILD / os.environ.get("ROUTE_OUTPUT", "routes.json")
    router = Router(geometry)
    router.run(order, signals_first)
    print(f"first pass: {len(router.tracks)} tracks, {len(router.vias)} vias, {len(router.failed)} failed")
    print("  first-pass failures:", ", ".join(router.failed))
    members = {}
    for pad in geometry["pads"]:
        if pad["net"] and pad["net"] != "GND":
            members.setdefault(pad["net"], []).append(pad)
    best = (len(router.failed), list(router.tracks), list(router.vias), list(router.failed))
    for round_number in range(int(os.environ.get("ROUTE_ROUNDS", "20"))):
        failed_nets = list(dict.fromkeys(f.split(":")[0] for f in router.failed if not f.startswith("GND")))
        if not failed_nets and any(f.startswith("GND") for f in router.failed):
            router.rip({"GND"})
            router.failed = [f for f in router.failed if not f.startswith("GND")]
            router.stitch_ground()
            failed_nets = list(dict.fromkeys(f.split(":")[0] for f in router.failed if not f.startswith("GND")))
        if not failed_nets:
            break
        net = failed_nets[round_number % len(failed_nets)]
        blocking = router.blockers(net, members[net])
        restitch = "GND" in blocking
        blocking.discard("GND")
        router.rip({net} | blocking | ({"GND"} if restitch else set()))
        router.failed = [f for f in router.failed if f.split(":")[0] not in ({net} | blocking)
                         and not (restitch and f.startswith("GND"))]
        for name in [net] + sorted(blocking, key=lambda n: order.index(n) if n in order else 0):
            router.route_net(name, members[name])
        if restitch:
            router.stitch_ground()
        print(f"round {round_number + 1}: {net} vs {sorted(blocking)} -> {len(router.failed)} failed")
        if len(router.failed) < best[0]:
            best = (len(router.failed), list(router.tracks), list(router.vias), list(router.failed))
    # Rip-up can make things worse before it makes them better: keep the round with the fewest failures.
    if len(router.failed) > best[0]:
        router.tracks, router.vias, router.failed = best[1], best[2], best[3]
        router.repaint()
    for failure in router.failed:
        print("  failed", failure)
    print(f"final: {len(router.failed)} failed")
    output.write_text(json.dumps({"tracks": router.fixed_tracks + router.tracks, "vias": router.fixed_vias + router.vias,
                                  "failed": router.failed}, indent=1))


if __name__ == "__main__":
    main()
