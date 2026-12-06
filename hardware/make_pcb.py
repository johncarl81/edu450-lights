"""Build lights_power_board.kicad_pcb from design.py + layout.py, check the placement, and route it.

Runs inside KiCad's own Python (the flatpak on John's desktop); K = flatpak run --filesystem=/tmp --command=python3
org.kicad.KiCad:
    $K make_pcb.py place      # board from scratch: fixed parts, auto-placed small parts, checks, GND planes
    $K make_pcb.py geometry   # build/geometry.json for route.py
    uv run --no-project --with numpy --with scipy python route.py
    $K make_pcb.py import     # build/routes.json -> tracks and vias, silk, zone fill
Freerouting instead of route.py:
    $K make_pcb.py dsn        # build/lights_power_board.dsn
    java -jar freerouting-1.9.0.jar -de build/lights_power_board.dsn -do build/lights_power_board.ses -mp 50
    $K make_pcb.py finish     # build/lights_power_board.ses -> tracks and vias, silk, zone fill

"place" rewrites the .kicad_pcb from scratch, so routing is only ever a router's (or a person's) work.
"""
import json
import math
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import design  # noqa: E402
from layout import AUTO, BOTTOM_VIA_STRIPS, COURTYARD_OVERLAP_OK, LAYOUT, NEAR, OPENINGS  # noqa: E402

NAME = "lights_power_board"
BOARD_FILE = HERE / f"{NAME}.kicad_pcb"
PROJECT_FILE = HERE / f"{NAME}.kicad_pro"
KICAD_FOOTPRINTS = Path("/app/extensions/Library/footprints")
ORIGIN = (100.0, 100.0)                # KiCad page position of kit (0, 0)

# JLCPCB 4-layer standard capability is 0.09/0.09 mm trace/space; these leave margin.
# Signal / logic-supply / ground clearance 0.10: the RP2040's 0.4 mm QFN pins need it (JLC 4-layer allows 0.09).
# Power clearances 0.15: IPC-2221 B4 (external, under solder mask) asks 0.13 mm up to 50 V and the TVS clamps the
# battery side at 42 V. 0.2 could not reach the LM76005's EN pin between two GND pins at 0.5 mm pitch.
NET_CLASSES = {
    "Default": {"track_width": 0.15, "clearance": 0.1, "via_diameter": 0.5, "via_drill": 0.3},
    "Battery": {"track_width": 0.8, "clearance": 0.15, "via_diameter": 0.8, "via_drill": 0.4},
    "Rail5V": {"track_width": 1.0, "clearance": 0.15, "via_diameter": 0.8, "via_drill": 0.4},
    "Power": {"track_width": 0.5, "clearance": 0.15, "via_diameter": 0.6, "via_drill": 0.3},
    "Supply": {"track_width": 0.3, "clearance": 0.1, "via_diameter": 0.5, "via_drill": 0.3},
    "Ground": {"track_width": 0.25, "clearance": 0.1, "via_diameter": 0.5, "via_drill": 0.3},
    # Switch nodes: LM76005 4-5 A peak, LMR36520 2 A. Hand-drawn 2 mm copper (power_copper.py); 1 mm is the floor.
    "Switch": {"track_width": 1.0, "clearance": 0.2, "via_diameter": 0.8, "via_drill": 0.4},
    # SW1 at 5 A peak: IPC-2221 asks ~1.8 mm of 1 oz outer copper for a 20 C rise.
    "SwitchHigh": {"track_width": 2.0, "clearance": 0.2, "via_diameter": 0.8, "via_drill": 0.4},
    # LED rail: up to the 1.5 A PTC.
    "LED": {"track_width": 0.8, "clearance": 0.15, "via_diameter": 0.8, "via_drill": 0.4},
}
NET_CLASS_OF = {
    "VBAT_IN": "Battery", "VBAT": "Battery", "VIN_PI": "Battery",
    "+5V": "Rail5V", "+5V_LED_SW": "LED", "+5V_LED": "LED", "SW1": "SwitchHigh", "SW2": "Switch",
    "VIN_BKP": "Power", "+5V_CUBE": "Rail5V", "+5V_MCU": "Power", "+3V3": "Supply", "+1V1": "Supply", "VBUS": "Supply",
    "STATUS_VDD": "Supply",
    "GND": "Ground",
}

# Courtyard may cross the edge by this much where the body itself stays inside (6.3 mm can, 6.6 mm base).
EDGE_SLACK = {"C1": 0.9, "C5": 0.5}



def to_kicad(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(ORIGIN[0] + x), pcbnew.FromMM(ORIGIN[1] - y))


def to_kit(point):
    return (pcbnew.ToMM(point.x) - ORIGIN[0], ORIGIN[1] - pcbnew.ToMM(point.y))


def board_outline():
    return design.board_outline()


def hole_centres():
    half = design.HOLE_SPACING / 2
    return [(sx * half, sy * half) for sx in (-1, 1) for sy in (-1, 1)]


def write_project():
    """Minimal .kicad_pro: net classes and their net assignments (KiCad fills in every other default)."""
    classes = []
    for name, rules in NET_CLASSES.items():
        classes.append({"name": name, "track_width": rules["track_width"], "clearance": rules["clearance"],
                        "via_diameter": rules["via_diameter"], "via_drill": rules["via_drill"],
                        "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.2,
                        "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25, "wire_width": 6, "bus_width": 12,
                        "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
                        "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 0 if name != "Default" else 2147483647})
    patterns = [{"netclass": cls, "pattern": net} for net, cls in NET_CLASS_OF.items()]
    project = {
        "meta": {"filename": f"{NAME}.kicad_pro", "version": 3},
        "board": {"design_settings": {"rules": dict(BOARD_RULES)}},
        "net_settings": {"classes": classes, "meta": {"version": 4}, "net_colors": None,
                         "netclass_assignments": None, "netclass_patterns": patterns},
        "pcbnew": {"page_layout_descr_file": ""},
        "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
        "sheets": [], "text_variables": {},
    }
    PROJECT_FILE.write_text(json.dumps(project, indent=2) + "\n")
    write_rules()


# JLCPCB multilayer capabilities (jlcpcb.com capabilities pages, read 2026-12-06). The board setup holds the global
# minimums; the .kicad_dru adds what the board setup can't say (per-type annular ring, mask web, courtyard margins).
BOARD_RULES = {
    "min_clearance": 0.1,                  # JLC 4-layer 0.09/0.09; we use 0.10
    "min_track_width": 0.1,
    "min_via_diameter": 0.45,              # JLC: below 0.3 drill / 0.45 pad costs extra; we use 0.5/0.3 and up
    "min_through_hole_diameter": 0.3,
    "min_copper_edge_clearance": 0.3,      # JLC 0.2 to a routed edge
    "min_hole_clearance": 0.2,             # JLC via hole to track/copper 0.20
    "min_hole_to_hole": 0.2,               # JLC via hole to hole 0.20
    "min_via_annular_width": 0.1,          # 0.5/0.3 vias; JLC's via minimum is 0.15 drill / 0.25 pad
    "min_silk_clearance": 0.15,            # JLC pad to silkscreen 0.15
    "min_text_height": 1.0,                # JLC silkscreen text 1.0 mm
    "min_text_thickness": 0.15,            # JLC silkscreen line 0.15 mm
}


def write_rules():
    """.kicad_dru: JLC's per-type rules and the documented courtyard overlaps."""
    # Every GND pad already has its own track or via into In1, so a pour reaching it with one thermal spoke is fine.
    # The courtyard overlaps listed in layout.COURTYARD_OVERLAP_OK are margins only (see there).
    overlap_pairs = " || ".join(f"(A.Reference == '{a}' && B.Reference == '{b}')"
                                for pair in sorted(tuple(sorted(pair)) for pair in COURTYARD_OVERLAP_OK)
                                for a, b in (pair, pair[::-1]))
    (HERE / f"{NAME}.kicad_dru").write_text(
        '(version 1)\n'
        '(rule "pour spokes"\n  (constraint min_resolved_spokes 1))\n'
        f'(rule "courtyard margins"\n  (condition "{overlap_pairs}")\n'
        '  (constraint courtyard_clearance (min -1mm)))\n'
        '(rule "JLC plated hole annular ring"\n  (condition "A.Type == \'Pad\' && A.Pad_Type == \'Through-hole\'")\n'
        '  (constraint annular_width (min 0.15mm)))\n'
        '(rule "JLC via annular ring"\n  (condition "A.Type == \'Via\'")\n  (constraint annular_width (min 0.1mm)))\n'
        '(rule "JLC hole to copper"\n  (constraint hole_clearance (min 0.2mm)))\n'
        # KiCad's GCT USB4110 footprint has its own corner GND pads 0.194 mm from its own locating-peg holes.
        '(rule "USB4110 footprint pads to its own pegs"\n  (condition "A.Parent == \'J9\' && B.Parent == \'J9\'")\n'
        '  (constraint hole_clearance (min 0.19mm)))\n'
        '(rule "JLC hole to hole"\n  (constraint hole_to_hole (min 0.2mm)))\n'
        '(rule "JLC copper to edge"\n  (constraint edge_clearance (min 0.3mm)))\n'
        '(rule "JLC silkscreen"\n  (layer "?.Silkscreen")\n  (constraint silk_clearance (min 0.15mm))\n'
        '  (constraint text_height (min 1.0mm))\n  (constraint text_thickness (min 0.15mm)))\n'
        + power_width_rules())


# Power tracks may neck down only where they land on fine-pitch pins (inside these courtyards).
NECK_DOWN_REFS = ("U1", "U2", "U3", "U4", "U5", "U6", "U7", "J3", "J5", "J6", "J7", "J8", "J9", "Q1")


def power_width_rules():
    """One DRC rule per power class: any segment narrower than the class width fails, except inside NECK_DOWN_REFS."""
    allowed = " && ".join([f"!A.intersectsCourtyard('{ref}')" for ref in NECK_DOWN_REFS]
                          + ["!A.enclosedByArea('FB1_SENSE')"])      # the LM76005's thin VOUT sense (power_copper.py)
    rules = []
    for net_class, rule in NET_CLASSES.items():
        if net_class in ("Default", "Ground"):
            continue
        rules.append(f'(rule "{net_class} track width"\n'
                     f'  (condition "A.Type == \'Track\' && A.NetClass == \'{net_class}\' && {allowed}")\n'
                     f'  (constraint track_width (min {rule["track_width"]}mm)))\n')
    return "".join(rules)


def load_footprint(fpid):
    library, name = fpid.split(":")
    path = HERE / f"{NAME}.pretty" if library == NAME else KICAD_FOOTPRINTS / f"{library}.pretty"
    footprint = pcbnew.FootprintLoad(str(path), name)
    if footprint is None:
        raise SystemExit(f"footprint {fpid} not found")
    footprint.SetFPID(pcbnew.LIB_ID(library, name))
    return footprint


def opening_direction(footprint):
    """Kit-frame unit vector from the signal pads towards the mounting pads: the mating side of a horizontal JST /
    Molex header."""
    signal = [to_kit(pad.GetPosition()) for pad in footprint.Pads() if pad.GetNumber() not in ("MP", "")]
    mounting = [to_kit(pad.GetPosition()) for pad in footprint.Pads() if pad.GetNumber() == "MP"]
    sx, sy = (sum(p[0] for p in signal) / len(signal), sum(p[1] for p in signal) / len(signal))
    mx, my = (sum(p[0] for p in mounting) / len(mounting), sum(p[1] for p in mounting) / len(mounting))
    length = math.hypot(mx - sx, my - sy)
    return (round((mx - sx) / length, 2), round((my - sy) / length, 2))


def outline_shapes(board):
    points = board_outline()
    for start, end in zip(points, points[1:] + points[:1]):
        segment = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        segment.SetStart(to_kicad(*start))
        segment.SetEnd(to_kicad(*end))
        segment.SetLayer(pcbnew.Edge_Cuts)
        segment.SetWidth(pcbnew.FromMM(0.1))
        board.Add(segment)


def place():
    write_project()
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    outline_shapes(board)
    net_items = {}
    for net in design.nets():
        item = pcbnew.NETINFO_ITEM(board, net)
        board.Add(item)
        net_items[net] = item

    fixed = [part for part in design.BOARD_PARTS if part.ref in LAYOUT]
    for part in fixed:
        x, y, rotation, side = LAYOUT[part.ref]
        add_part(board, part, net_items, x, y, rotation, side)
    place_near(board, net_items)
    autoplace(board, net_items, [part for part in design.BOARD_PARTS if part.ref in AUTO])

    add_ground_planes(board)
    board.Save(str(BOARD_FILE))
    problems = check(board)
    for line in problems:
        print(line)
    print(f"{len(problems)} placement problems")
    return problems


def place_near(board, net_items):
    """Decoupling parts straight out from the pin they serve (layout.NEAR), long axis along the pin, pad 1 inboard."""
    parts = {part.ref: part for part in design.BOARD_PARTS}
    footprints = {footprint.GetReference(): footprint for footprint in board.GetFootprints()}
    for ref, (anchor, pad_number, distance) in NEAR.items():
        anchor_fp = footprints[anchor]
        cx, cy = to_kit(anchor_fp.GetPosition())
        pad = next(pad for pad in anchor_fp.Pads() if pad.GetNumber() == pad_number)
        px, py = to_kit(pad.GetPosition())
        dx, dy = px - cx, py - cy
        normal = ((1.0 if dx > 0 else -1.0), 0.0) if abs(dx) >= abs(dy) else (0.0, (1.0 if dy > 0 else -1.0))
        x, y = px + normal[0] * distance, py + normal[1] * distance
        # R/C footprints have pad 1 at -x: point it back at the pin.
        rotation = {(1.0, 0.0): 0, (-1.0, 0.0): 180, (0.0, 1.0): 270, (0.0, -1.0): 90}[normal]
        side = "bottom" if anchor_fp.IsFlipped() else "top"
        add_part(board, parts[ref], net_items, x, y, rotation, side)


def export_dsn():
    """Separate process from "place": KiCad caches the project it opened first, so the net classes in the new
    .kicad_pro only apply to a board loaded fresh."""
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    check_net_classes(board)
    for zone in list(board.Zones()):
        if zone.GetLayer() != pcbnew.In1_Cu:
            board.Remove(zone)            # outer pours are refilled after import; only In1 is a true plane
    BUILD.mkdir(exist_ok=True)
    if not pcbnew.ExportSpecctraDSN(board, str(BUILD / f"{NAME}.dsn")):
        raise SystemExit("DSN export failed")
    # In1 must stay a solid GND plane: as a "power" layer Freerouting uses it for the plane only, never for tracks.
    dsn = BUILD / f"{NAME}.dsn"
    text = dsn.read_text()
    marker = "(layer In1.Cu\n      (type signal)"
    if marker not in text:
        raise SystemExit("DSN: In1.Cu layer block not found")
    text = text.replace(marker, "(layer In1.Cu\n      (type power)")
    # Locked copper (hand power copper, ground fan-out) as "protect": Freerouting 1.9 re-routed "fix" wires.
    dsn.write_text(text.replace("(type fix)", "(type protect)"))


def check_net_classes(board):
    """The .kicad_pro patterns apply when the board is loaded with its project; fail loudly if they didn't."""
    wrong = [net for net, net_class in NET_CLASS_OF.items()
             if board.FindNet(net).GetNetClassName() != net_class]
    if wrong:
        raise SystemExit(f"net classes not applied: {wrong}")


def add_part(board, part, net_items, x, y, rotation, side):
    footprint = load_footprint(part.footprint)
    footprint.SetReference(part.ref)
    footprint.SetValue(part.value)
    board.Add(footprint)
    footprint.SetPosition(to_kicad(x, y))
    if side == "bottom":
        footprint.Flip(footprint.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    if part.ref in OPENINGS:
        wanted = tuple(float(v) for v in OPENINGS[part.ref])
        for candidate in (0, 90, 180, 270):
            footprint.SetOrientationDegrees(candidate)
            if opening_direction(footprint) == wanted:
                rotation = candidate
    footprint.SetOrientationDegrees(rotation)
    for field_name, value in (("LCSC", part.lcsc), ("MPN", part.mpn)):
        if value:
            footprint.SetField(field_name, value)
            footprint.GetField(field_name).SetVisible(False)
    # Library footprints may carry their own clearance override (the TI HSOIC has 0.2 mm); the net classes rule here.
    footprint.SetLocalClearance(None)
    for pad in footprint.Pads():
        pad.SetLocalClearance(None)
        net = part.pins.get(pad.GetNumber())
        if net is not None:
            pad.SetNet(net_items[net])
    if part.dnp:
        footprint.SetAttributes(footprint.GetAttributes() | pcbnew.FP_DNP)
    if part.supplier != "JLC PCBA":
        footprint.SetAttributes(footprint.GetAttributes() | pcbnew.FP_EXCLUDE_FROM_POS_FILES
                                | pcbnew.FP_EXCLUDE_FROM_BOM)
    return footprint


def occupied_boxes(board, exclude):
    """side -> courtyard boxes of everything placed so far (through-hole pads count on both sides)."""
    result = {"top": [], "bottom": []}
    for footprint in board.GetFootprints():
        if footprint.GetReference().startswith("H") or footprint.GetReference() == exclude:
            continue
        side = "bottom" if footprint.IsFlipped() else "top"
        result[side].extend(courtyard_box(footprint, pcbnew.B_CrtYd if side == "bottom" else pcbnew.F_CrtYd) or [])
        for pad in footprint.Pads():
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                bounds = pad.GetBoundingBox()
                a = to_kit(pcbnew.VECTOR2I(bounds.GetLeft(), bounds.GetTop()))
                b = to_kit(pcbnew.VECTOR2I(bounds.GetRight(), bounds.GetBottom()))
                result["top" if side == "bottom" else "bottom"].append(
                    (min(a[0], b[0]) - 0.25, min(a[1], b[1]) - 0.25, max(a[0], b[0]) + 0.25, max(a[1], b[1]) + 0.25))
    return result


def pad_positions(board, exclude):
    positions = {}
    for footprint in board.GetFootprints():
        if footprint.GetReference() == exclude:
            continue
        for pad in footprint.Pads():
            if pad.GetNetname():
                positions.setdefault(pad.GetNetname(), []).append(to_kit(pad.GetPosition()))
    return positions


def legal_box(box, side, height, occupied, gap=0.1):
    if not inside_outline(box, 0.0):
        return False
    keepout = design.HOLE_KEEPOUT_TOP if side == "top" else design.HOLE_KEEPOUT_BOTTOM
    if any(box_circle_distance(box, centre) < keepout for centre in hole_centres()):
        return False
    limit = top_limit([box]) if side == "top" else bottom_limit([box])
    if height > limit:
        return False
    return not any(overlap(box, other, gap) for other in occupied[side])


def autoplace(board, net_items, parts):
    """Greedy: most-connected parts first; each goes to the legal spot (0.25 mm grid, 0 or 90 degrees) that
    minimises the summed distance from its non-ground pads to the nearest placed pad of the same net."""
    def connections(part):
        return sum(1 for net in part.pins.values() if net and net != "GND")

    for part in sorted(parts, key=connections, reverse=True):
        side = AUTO[part.ref]
        footprint = add_part(board, part, net_items, 0.0, 0.0, 0, side)
        shapes = {}
        for rotation in (0, 90):
            footprint.SetOrientationDegrees(rotation)
            layer = pcbnew.B_CrtYd if side == "bottom" else pcbnew.F_CrtYd
            box = courtyard_box(footprint, layer)[0]
            pads = [(to_kit(pad.GetPosition()), part.pins.get(pad.GetNumber())) for pad in footprint.Pads()]
            shapes[rotation] = (box, pads)
        occupied = occupied_boxes(board, part.ref)
        occupied["bottom"].extend(BOTTOM_VIA_STRIPS)
        targets = pad_positions(board, part.ref)
        anchors = [point for _, net in shapes[0][1] if net and net != "GND" for point in targets.get(net, [])]
        ax = sum(p[0] for p in anchors) / len(anchors) if anchors else 0.0
        ay = sum(p[1] for p in anchors) / len(anchors) if anchors else 0.0
        candidates = sorted(((ax + i * 0.25, ay + j * 0.25) for i in range(-180, 181) for j in range(-170, 171)),
                            key=lambda c: math.hypot(c[0] - ax, c[1] - ay))
        best = None
        legal_found = 0
        for cx, cy in candidates:
            for rotation, (box, pads) in shapes.items():
                moved = (box[0] + cx, box[1] + cy, box[2] + cx, box[3] + cy)
                if not legal_box(moved, side, part.height, occupied):
                    continue
                score = 0.0
                for (px, py), net in pads:
                    if net and net != "GND":
                        others = targets.get(net, [])
                        if others:
                            score += min(math.hypot(px + cx - qx, py + cy - qy) for qx, qy in others)
                if best is None or score < best[0]:
                    best = (score, cx, cy, rotation)
                legal_found += 1
            if legal_found > 60:
                break
        if best is None:
            print(f"NO ROOM: {part.ref} on the {side}")
            board.Remove(footprint)
            continue
        _, cx, cy, rotation = best
        footprint.SetOrientationDegrees(rotation)
        footprint.SetPosition(to_kicad(cx, cy))
        footprint.SetOrientationDegrees(rotation)


def add_ground_planes(board):
    """GND: a solid plane on In1, and pours on the other three copper layers round the routing."""
    ground = board.FindNet("GND")
    for layer, priority in ((pcbnew.In1_Cu, 0), (pcbnew.In2_Cu, 0), (pcbnew.B_Cu, 0), (pcbnew.F_Cu, 0)):
        zone = pcbnew.ZONE(board)
        zone.SetLayer(layer)
        zone.SetNet(ground)
        zone.SetAssignedPriority(priority)
        outline = zone.Outline()
        outline.NewOutline()
        for x, y in board_outline():
            outline.Append(to_kicad(x, y))
        zone.SetLocalClearance(pcbnew.FromMM(0.3))
        zone.SetMinThickness(pcbnew.FromMM(0.25))
        zone.SetThermalReliefGap(pcbnew.FromMM(0.4))
        zone.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.6))
        zone.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(zone)


# ── Checks ────────────────────────────────────────────────────────────────────────────────────────────
def courtyard_box(footprint, layer):
    courtyard = footprint.GetCourtyard(layer)
    if courtyard.OutlineCount() == 0:
        return None
    boxes = []
    for index in range(courtyard.OutlineCount()):
        bounds = courtyard.Outline(index).BBox()
        corners = [to_kit(pcbnew.VECTOR2I(bounds.GetLeft(), bounds.GetTop())),
                   to_kit(pcbnew.VECTOR2I(bounds.GetRight(), bounds.GetBottom()))]
        boxes.append((min(c[0] for c in corners), min(c[1] for c in corners), max(c[0] for c in corners),
                      max(c[1] for c in corners)))
    return boxes


def module_body(footprint):
    """Module outline from the User.1 rectangle, kit frame."""
    for item in footprint.GraphicalItems():
        if item.GetLayer() == pcbnew.User_1:
            bounds = item.GetBoundingBox()
            corners = [to_kit(pcbnew.VECTOR2I(bounds.GetLeft(), bounds.GetTop())),
                       to_kit(pcbnew.VECTOR2I(bounds.GetRight(), bounds.GetBottom()))]
            return (min(c[0] for c in corners), min(c[1] for c in corners), max(c[0] for c in corners),
                    max(c[1] for c in corners))
    return None


def kit_box(bounds):
    corners = [to_kit(pcbnew.VECTOR2I(bounds.GetLeft(), bounds.GetTop())),
               to_kit(pcbnew.VECTOR2I(bounds.GetRight(), bounds.GetBottom()))]
    return (min(c[0] for c in corners), min(c[1] for c in corners), max(c[0] for c in corners),
            max(c[1] for c in corners))


def body_and_pad_boxes(footprint):
    """Housing outline (Fab layer) plus every pad, kit frame."""
    fab = pcbnew.B_Fab if footprint.IsFlipped() else pcbnew.F_Fab
    outline = [item for item in footprint.GraphicalItems()
               if item.GetLayer() == fab and item.GetClass() != "PCB_TEXT"]
    boxes = [kit_box(pad.GetBoundingBox()) for pad in footprint.Pads()]
    if outline:
        bounds = outline[0].GetBoundingBox()
        for item in outline[1:]:
            bounds.Merge(item.GetBoundingBox())
        boxes.append(kit_box(bounds))
    return boxes


def overlap(a, b, margin=0.0):
    return a[0] < b[2] + margin and b[0] < a[2] + margin and a[1] < b[3] + margin and b[1] < a[3] + margin


def box_circle_distance(box, centre):
    dx = max(box[0] - centre[0], 0, centre[0] - box[2])
    dy = max(box[1] - centre[1], 0, centre[1] - box[3])
    return math.hypot(dx, dy)


def inside_outline(box, slack):
    """Every corner of the box inside the outline grown by slack."""
    return all(design.point_in_outline(x, y, slack) for x, y in ((box[0], box[1]), (box[2], box[1]), (box[0], box[3]),
                                                                 (box[2], box[3])))


def top_limit(boxes):
    """Under the ESC: COMPONENT_HEIGHT_LIMIT. Entirely on the rear tab, behind the ESC's outline: the part sits beside
    the ESC, so only the top plate far above limits it."""
    if all(box[3] <= design.BOARD_Y[0] for box in boxes):
        return design.TOP_PLATE_UNDERSIDE_Z - design.BOARD_TOP_Z - 5.0
    return design.COMPONENT_HEIGHT_LIMIT


def bottom_limit(boxes):
    """Underside height limit for a part's courtyard: deep over D-07's frame window, 2.5 mm over its ring, and
    down to the plate outside the ring."""
    window_x, window_y = design.MOUNT_WINDOW
    ring_x, ring_y = design.MOUNT_RING_OUTER
    limit = design.BOTTOM_WINDOW_LIMIT
    for box in boxes:
        inside_window = box[0] >= -window_x and box[2] <= window_x and box[1] >= -window_y and box[3] <= window_y
        if not inside_window:
            over_ring = overlap(box, (-ring_x, -ring_y, ring_x, ring_y))
            limit = min(limit, design.BOTTOM_RING_LIMIT if over_ring else design.BOTTOM_OUTER_LIMIT)
    return limit


def fab_body_boxes(footprint):
    """The fab-layer outline's bounding box in kit coordinates, or [] if the footprint has none."""
    layer = pcbnew.B_Fab if footprint.IsFlipped() else pcbnew.F_Fab
    shapes = [item for item in footprint.GraphicalItems()
              if item.GetLayer() == layer and isinstance(item, pcbnew.PCB_SHAPE)]
    if not shapes:
        return []
    bounds = shapes[0].GetBoundingBox()
    for shape in shapes[1:]:
        bounds.Merge(shape.GetBoundingBox())
    corners = [to_kit(pcbnew.VECTOR2I(bounds.GetLeft(), bounds.GetTop())),
               to_kit(pcbnew.VECTOR2I(bounds.GetRight(), bounds.GetBottom()))]
    return [(min(c[0] for c in corners), min(c[1] for c in corners),
             max(c[0] for c in corners), max(c[1] for c in corners))]


def check(board):
    problems = []
    parts = {part.ref: part for part in design.BOARD_PARTS}
    placed = []
    for footprint in board.GetFootprints():
        ref = footprint.GetReference()
        if ref.startswith("H"):
            continue
        layer = pcbnew.B_CrtYd if footprint.IsFlipped() else pcbnew.F_CrtYd
        boxes = courtyard_box(footprint, layer) or []
        side = "bottom" if footprint.IsFlipped() else "top"
        placed.append((ref, footprint, boxes, side))
        tht = [pad for pad in footprint.Pads() if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
        if tht:
            pads = []
            for pad in tht:
                bounds = pad.GetBoundingBox()
                corners = [to_kit(pcbnew.VECTOR2I(bounds.GetLeft(), bounds.GetTop())),
                           to_kit(pcbnew.VECTOR2I(bounds.GetRight(), bounds.GetBottom()))]
                pads.append((min(c[0] for c in corners) - 0.25, min(c[1] for c in corners) - 0.25,
                             max(c[0] for c in corners) + 0.25, max(c[1] for c in corners) + 0.25))
            placed.append((ref + "(pins)", footprint, pads, "top" if side == "bottom" else "bottom"))

    dump = {ref: {"boxes": boxes, "side": side, "height": parts[ref.replace("(pins)", "")].height,
                  "body": module_body(footprint) if ref in design.MODULE_UNDER_CLEARANCE else None,
                  "pads": [to_kit(pad.GetPosition()) for pad in footprint.Pads()]}
            for ref, footprint, boxes, side in placed}
    BUILD.mkdir(exist_ok=True)
    (BUILD / "placement.json").write_text(json.dumps(dump))
    for index, (ref_a, _, boxes_a, side_a) in enumerate(placed):
        for ref_b, _, boxes_b, side_b in placed[index + 1:]:
            if frozenset((ref_a, ref_b)) in COURTYARD_OVERLAP_OK:
                continue
            if side_a == side_b and any(overlap(a, b) for a in boxes_a for b in boxes_b):
                problems.append(f"courtyard overlap {ref_a} / {ref_b}")

    modules = {ref: module_body(footprint) for ref, footprint, _, _ in placed if ref in design.MODULE_UNDER_CLEARANCE}
    for module_ref, body in modules.items():
        for ref, _, boxes, side in placed:
            if ref == module_ref or side != "top":
                continue
            if any(overlap(body, box, -0.01) for box in boxes):
                if parts[ref].height > design.MODULE_UNDER_CLEARANCE[module_ref]:
                    problems.append(f"{ref} ({parts[ref].height} mm) too tall to sit under {module_ref}")
        for other_ref, other_body in modules.items():
            if other_ref > module_ref and overlap(body, other_body):
                problems.append(f"module bodies {module_ref} / {other_ref} overlap")

    for ref, footprint, boxes, side in placed:
        if ref.endswith("(pins)"):
            continue
        part = parts[ref]
        if ref in modules:
            boxes = [modules[ref]]
        slack = 1.5 if ref in OPENINGS or ref == "J9" else EDGE_SLACK.get(ref, 0.0)
        if not all(inside_outline(box, slack) for box in boxes):
            problems.append(f"{ref} pokes outside the board outline")
        keepout = design.HOLE_KEEPOUT_TOP if side == "top" else design.HOLE_KEEPOUT_BOTTOM
        # Edge connectors: the courtyard's empty corners are not what meets the standoff; the housing and pads are.
        keepout_boxes = body_and_pad_boxes(footprint) if ref in OPENINGS else boxes
        if ref in OPENINGS and side == "top":
            keepout = design.HOLE_KEEPOUT_TOP_HOUSING
        for centre in hole_centres():
            distance = min(box_circle_distance(box, centre) for box in keepout_boxes) if keepout_boxes else 99
            if distance < keepout:
                problems.append(f"{ref} within {distance:.2f} mm of the hole at {centre} (keepout {keepout})")
        # Height zones apply to the body: pads are flat copper (an inductor's terminals reach past its body).
        height_boxes = fab_body_boxes(footprint) or boxes
        limit = top_limit(height_boxes) if side == "top" else bottom_limit(height_boxes)
        if part.height > limit:
            problems.append(f"{ref} ({side}) is {part.height} mm tall, limit there {limit:.1f}")
        if ref in OPENINGS:
            got = opening_direction(footprint)
            if got != tuple(float(v) for v in OPENINGS[ref]):
                problems.append(f"{ref} opens towards {got}, wanted {OPENINGS[ref]}")
        # Front centre: the ESC capacitor (from y 23.5, |x| < 6.3) hangs from Z -28.5, 5.7 mm above our top face.
        if side == "top" and any(box[3] > 20.5 and box[0] < 7 and box[2] > -7 for box in boxes) and part.height > 5.0:
            problems.append(f"{ref} ({part.height} mm) under the ESC capacitor legs")
    return problems


# ── Router hand-off (route.py runs on the host with numpy/scipy) ────────────────────────────────────────
BUILD = HERE / "build"


def export_geometry():
    """Pads, holes and outline for route.py, in kit coordinates."""
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    check_net_classes(board)
    pads = []
    for footprint in board.GetFootprints():
        for pad in footprint.Pads():
            bounds = pad.GetBoundingBox()
            corners = [to_kit(pcbnew.VECTOR2I(bounds.GetLeft(), bounds.GetTop())),
                       to_kit(pcbnew.VECTOR2I(bounds.GetRight(), bounds.GetBottom()))]
            layers = pad.GetLayerSet()
            on_top, on_bottom = layers.Contains(pcbnew.F_Cu), layers.Contains(pcbnew.B_Cu)
            through = pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)
            pads.append({"ref": footprint.GetReference(), "number": pad.GetNumber(), "net": pad.GetNetname(),
                         "box": [min(c[0] for c in corners), min(c[1] for c in corners),
                                 max(c[0] for c in corners), max(c[1] for c in corners)],
                         "circle": pad.GetShape(pcbnew.F_Cu) == pcbnew.PAD_SHAPE_CIRCLE,
                         "centre": to_kit(pad.GetPosition()),
                         "layers": (["F", "In1", "In2", "B"] if through else
                                    [name for name, present in (("F", on_top), ("B", on_bottom)) if present]),
                         "drill": pcbnew.ToMM(pad.GetDrillSize().x)})
    classes = {net: NET_CLASS_OF.get(net, "Default") for net in design.nets()}
    data = {"outline": board_outline(), "holes": [[x, y, design.HOLE_DIAMETER] for x, y in hole_centres()],
            "pads": pads, "classes": classes, "rules": NET_CLASSES}
    BUILD.mkdir(exist_ok=True)
    (BUILD / "geometry.json").write_text(json.dumps(data, indent=1))
    print(f"{len(pads)} pads exported")


def import_routes():
    """Replace all tracks/vias with build/routes.json from route.py, add silk, fill zones, save."""
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    for item in list(board.GetTracks()):
        board.Remove(item)
    routes = json.loads((BUILD / "routes.json").read_text())
    for track in routes["tracks"]:
        segment = pcbnew.PCB_TRACK(board)
        segment.SetStart(to_kicad(*track["start"]))
        segment.SetEnd(to_kicad(*track["end"]))
        segment.SetWidth(pcbnew.FromMM(track["width"]))
        segment.SetLayer({"F": pcbnew.F_Cu, "In1": pcbnew.In1_Cu, "In2": pcbnew.In2_Cu, "B": pcbnew.B_Cu}[track["layer"]])
        segment.SetNet(board.FindNet(track["net"]))
        board.Add(segment)
    for via in routes["vias"]:
        item = pcbnew.PCB_VIA(board)
        item.SetPosition(to_kicad(*via["at"]))
        item.SetWidth(pcbnew.FromMM(via["diameter"]))
        item.SetDrill(pcbnew.FromMM(via["drill"]))
        item.SetNet(board.FindNet(via["net"]))
        board.Add(item)
    for text in [item for item in board.GetDrawings() if item.GetClass() == "PCB_TEXT"]:
        board.Remove(text)
    add_silk(board)
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())
    board.Save(str(BOARD_FILE))
    print(f"imported {len(routes['tracks'])} tracks, {len(routes['vias'])} vias")


# ── After routing ─────────────────────────────────────────────────────────────────────────────────────
# JLC: silkscreen text >= 1.0 mm high, 0.15 mm stroke, 0.15 mm from pads and the edge. The J3/J9 pinouts and the
# board name live in the README and on the panel rail; there is no room for them next to the parts.
SILK_LABELS = (
    ("GND 6S+", 8.6, 15.4, 0), ("PI5V GND", -8.6, 15.4, 0), ("PI UART", -8.5, -19.6, 0),
    ("FR", 19.0, 10.6, 0), ("BR", 19.0, -10.6, 0), ("FL", -19.0, 10.6, 0), ("BL", -19.0, -10.6, 0),
)


def add_silk(board):
    for text, x, y, angle in SILK_LABELS:
        item = pcbnew.PCB_TEXT(board)
        item.SetText(text)
        item.SetPosition(to_kicad(x, y))
        item.SetLayer(pcbnew.F_SilkS)
        item.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(1.0), pcbnew.FromMM(1.0)))
        item.SetTextThickness(pcbnew.FromMM(0.15))
        item.SetTextAngleDegrees(angle)
        board.Add(item)


def finish():
    board = pcbnew.LoadBoard(str(BOARD_FILE))
    for item in list(board.GetTracks()):
        board.Remove(item)
    if not pcbnew.ImportSpecctraSES(board, str(BUILD / f"{NAME}.ses")):
        raise SystemExit("SES import failed")
    add_silk(board)
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())
    board.Save(str(BOARD_FILE))
    board = pcbnew.LoadBoard(str(BOARD_FILE))        # iterating Tracks() after the fill crashes KiCad 10's Python
    items = list(board.Tracks())
    tracks = [item for item in items if item.GetClass() == "PCB_TRACK"]
    vias = [item for item in items if item.GetClass() == "PCB_VIA"]
    print(f"imported {len(tracks)} tracks, {len(vias)} vias")


if __name__ == "__main__":
    stage = sys.argv[1] if len(sys.argv) > 1 else "place"
    {"place": place, "dsn": export_dsn, "geometry": export_geometry, "import": import_routes,
     "finish": finish}[stage]()
