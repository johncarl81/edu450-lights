"""Hand-drawn power copper, locked, added after make_pcb.py place and before the DSN export for Freerouting.

The critical loops follow TI's layouts (SNVSBK5A §10 for the LM76005, SNVSBF0C §10 for the LMR36520). They are
drawn here rather than left to a router:
- SW1: one 2 mm track from U1's SW pins 1-5 over C23's SW pad into L1 pad 1.
- SW2: a 1.6 mm track from U2 pin 8 into L2 pad 1, plus C34's SW pad.
- U1 input: C22 (47 nF) and C20 straight across PVIN/PGND with short stubs and a 0.8 mm bus kept clear of the GND
  pins between them; EN (pin 18) joins the bus.
- +5V output: 9 vias in L1 pad 2 up to the top layer, then >= 1.5 mm top tracks to the output capacitors C26-C29.
- FB1 sense: R22/C30 (and R27, BIAS) take +5V from L1's output node through one thin track kept away from SW1.
- +5V_CUBE: L2 pad 2 straight into C36/C37.
Everything else (the rest of power at its net-class width, GND vias into the In1 / In4 planes, all signals) is Freerouting's.

Run: flatpak run --filesystem=$PWD --command=python3 org.kicad.KiCad power_copper.py
"""
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_pcb import BOARD_FILE, to_kicad, to_kit  # noqa: E402

BOARD = pcbnew.LoadBoard(str(BOARD_FILE))
LAYERS = {"F": pcbnew.F_Cu, "B": pcbnew.B_Cu, "In2": pcbnew.In2_Cu}


# Looked up once, before anything is removed: afterwards KiCad 10's Python hands back untyped footprints.
FOOTPRINTS = {footprint.GetReference(): footprint for footprint in list(BOARD.GetFootprints())}
PADS = {(ref, p.GetNumber()): p for ref, footprint in FOOTPRINTS.items() for p in footprint.Pads()}
# Python-side list of the board's tracks and vias, kept in step with every Add/Remove below: after a Remove,
# iterating BOARD.Tracks() returns untyped objects.
ITEMS = list(BOARD.Tracks())


def add(item):
    BOARD.Add(item)
    if item.GetClass() in ("PCB_TRACK", "PCB_VIA"):
        ITEMS.append(item)


def remove(item):
    BOARD.Remove(item)
    if item in ITEMS:
        ITEMS.remove(item)


def pad(ref, number):
    return PADS[(ref, number)]


def at(ref, number):
    return to_kit(pad(ref, number).GetPosition())


EXISTING = None


def key(item):
    if item.GetClass() == "PCB_VIA":
        return (item.GetNetname(), "via", item.GetPosition().x, item.GetPosition().y)
    return (item.GetNetname(), item.GetLayer(), item.GetStart().x, item.GetStart().y, item.GetEnd().x, item.GetEnd().y)


MATCH = pcbnew.FromMM(0.01)            # copper back from Freerouting is rounded by a few nm: match within 10 um


def find_existing(net, layer, *points):
    """The kept item of this net/layer at these points (start, end for a track; position for a via), or None."""
    for item_key, item in EXISTING.items():
        if item_key[0] != net or item_key[1] != layer or len(item_key) != 2 + 2 * len(points):
            continue
        coordinates = item_key[2:]
        if all(abs(coordinates[2 * i] - p.x) <= MATCH and abs(coordinates[2 * i + 1] - p.y) <= MATCH
               for i, p in enumerate(points)):
            return item
    return None


def track(net, layer, width, *points):
    for start, end in zip(points, points[1:]):
        a, b = to_kicad(*start), to_kicad(*end)
        same = find_existing(net, LAYERS[layer], a, b) or find_existing(net, LAYERS[layer], b, a)
        if same is not None:
            same.SetLocked(True)                       # already there (e.g. back from Freerouting): just lock it
            continue
        segment = pcbnew.PCB_TRACK(BOARD)
        segment.SetStart(to_kicad(*start))
        segment.SetEnd(to_kicad(*end))
        segment.SetWidth(pcbnew.FromMM(width))
        segment.SetLayer(LAYERS[layer])
        segment.SetNet(BOARD.FindNet(net))
        segment.SetLocked(True)
        add(segment)


def via(net, point, diameter=0.6, drill=0.3):
    centre = to_kicad(*point)
    same = find_existing(net, "via", centre)
    if same is not None:
        same.SetLocked(True)
        return
    hole = pcbnew.PCB_VIA(BOARD)
    hole.SetPosition(to_kicad(*point))
    hole.SetWidth(pcbnew.FromMM(diameter))
    hole.SetDrill(pcbnew.FromMM(drill))
    hole.SetNet(BOARD.FindNet(net))
    hole.SetLocked(True)
    add(hole)


def sw1():
    pin1, pin5 = at("U1", "1"), at("U1", "5")
    centre_y = (pin1[1] + pin5[1]) / 2
    # Round end 0.29 mm inside the pin row's outer end: clear of the exposed pad and of BOOT (pin 6).
    start = (pin1[0] + 0.29, centre_y)
    track("SW1", "B", 2.0, start, at("L1", "1"))


def sw2():
    pin8 = at("U2", "8")
    l2 = at("L2", "1")
    track("SW2", "B", 1.6, (pin8[0] - 0.1, pin8[1]), (l2[0], pin8[1]))
    boot_cap = at("C34", "2")
    track("SW2", "B", 1.0, boot_cap, (boot_cap[0] - 0.5, l2[1] - 2.5))


def u1_input():
    """TI SNVSBK5A 10.1 (review 2026-12-07 S3): C22 (47 nF) straight across PVIN/PGND, C20 and C21 just west of it
    hugging the same pins on B.Cu. VIN_PI comes up from F1 along a 0.8 mm feed between the caps and the pin row,
    EN (pin 18) tapped off it; C20's ground pad has two vias into the GND planes, C21's joins the B.Cu pour."""
    c22_vin, c22_gnd = at("C22", "1"), at("C22", "2")
    c20_vin, c20_gnd = at("C20", "1"), at("C20", "2")
    c21_vin, f1_vin = at("C21", "1"), at("F1", "2")
    pin_end = at("U1", "20")[0] - 0.25                 # stubs start inside the pin's outer half
    pin_outer = at("U1", "20")[0] - 0.51
    feed_x = (c21_vin[0] + 0.9 + pin_outer) / 2        # centred between C21's pads and the pin ends
    for number in ("20", "21", "22"):
        y = at("U1", number)[1]
        track("VIN_PI", "B", 0.25, (c22_vin[0], max(min(y, c22_vin[1] + 0.3), c22_vin[1] - 0.3)), (pin_end, y))
    track("VIN_PI", "B", 0.8, c20_vin, (c22_vin[0], c22_vin[1] - 0.25))
    track("VIN_PI", "B", 1.0, c20_vin, c21_vin)
    tap = (feed_x, c21_vin[1] + 0.15)
    track("VIN_PI", "B", 0.8, c21_vin, tap, (feed_x, f1_vin[1] + 0.9), f1_vin)
    track("VIN_PI", "B", 0.25, tap, (pin_end, at("U1", "18")[1]))            # EN is tied to VIN
    for number in ("24", "25", "26"):                 # PGND straight into C22's ground pad
        y = at("U1", number)[1]
        track("GND", "B", 0.25, (c22_gnd[0], max(min(y, c22_gnd[1] + 0.3), c22_gnd[1] - 0.3)), (pin_end, y))
    track("GND", "B", 0.8, c20_gnd, c22_gnd)
    for dx in (-0.55, 0.55):
        hole = (c20_gnd[0] + dx, c20_gnd[1] + 0.95)
        via("GND", hole, diameter=0.5)
        track("GND", "B", 0.5, c20_gnd, hole)


def plus_5v():
    """8 vias (2 x 4) in L1 pad 2's west half, then two 1.2 mm top rows to C26's column. U5's north pins sit over the
    pad's east half (r5f): SWDIO / SWCLK / XIN / XOUT leave northwards past the rows' round ends."""
    centre = at("L1", "2")
    columns = (-1.85, -1.1)
    for dx in columns:
        for dy in (-1.4, -0.6, 0.2, 1.0):
            via("+5V", (centre[0] + dx, centre[1] + dy))
    c26, c27, c28, c29 = (at(ref, "1") for ref in ("C26", "C27", "C28", "C29"))
    for dy in (-1.0, 0.6):
        track("+5V", "F", 1.2, (c26[0], centre[1] + dy), (centre[0] + columns[-1], centre[1] + dy))
    track("+5V", "F", 1.5, (c26[0], centre[1]), c26, c28)
    # C27/C29 from above C28/C29: below them C39's pads sit in the way. 0.25 mm clear of C28's GND pad.
    bridge_y = c28[1] + 2.35
    track("+5V", "F", 1.5, c28, (c28[0], bridge_y), (c29[0], bridge_y), c29, c27)


def fb1_sense():
    """R22, C30 and R27 take +5V from L1's output pad along the rear, clear of SW1, F3 and the RP2040 capacitors."""
    r22, c30, r27 = at("R22", "1"), at("C30", "1"), at("R27", "1")
    lane = -7.6
    track("+5V", "B", 0.25, r22, (r22[0], lane), (-8.0, lane), (-8.0, -6.4), (-2.3, -6.4),
          (-2.3, at("L1", "2")[1] - 1.2))
    track("+5V", "B", 0.25, c30, (c30[0], lane))
    track("+5V", "B", 0.25, r27, (r27[0], lane))
    # Rule area hugging this path: the "+5V is >= 1 mm" DRC rule skips only this deliberately thin sense line.
    corridor = [r22, (r22[0], lane), (-8.0, lane), (-8.0, -6.4), (-2.3, -6.4), (-2.3, at("L1", "2")[1] - 1.2)]
    for branch in (c30, r27):
        sense_area([branch, (branch[0], lane)])
    sense_area(corridor)


def sense_area(path, half_width=0.3, name="FB1_SENSE"):
    """A named rule area (no keepouts) around each segment of the path, for the DRC exception."""
    for (x0, y0), (x1, y1) in zip(path, path[1:]):
        left, right = min(x0, x1) - half_width, max(x0, x1) + half_width
        low, high = min(y0, y1) - half_width, max(y0, y1) + half_width
        area = pcbnew.ZONE(BOARD)
        area.SetIsRuleArea(True)
        area.SetDoNotAllowTracks(False)
        area.SetDoNotAllowVias(False)
        area.SetDoNotAllowPads(False)
        area.SetDoNotAllowZoneFills(False)
        area.SetDoNotAllowFootprints(False)
        area.SetZoneName(name)
        area.SetLayer(pcbnew.B_Cu)
        outline = area.Outline()
        outline.NewOutline()
        for x, y in ((left, low), (right, low), (right, high), (left, high)):
            outline.Append(to_kicad(x, y))
        BOARD.Add(area)


def plus_5v_cube():
    l2, c36, c37 = at("L2", "2"), at("C36", "1"), at("C37", "1")
    track("+5V_CUBE", "B", 1.0, (l2[0] - 0.4, l2[1] + 2.4), c36, c37)


HAND_ONLY_NETS = ("SW1", "SW2")                       # every pad of these is joined by the hand copper alone
# Only FB1 has a hand-drawn sense line. R24 (FB2) keeps its routed connection, wrapped in FB2_SENSE by
# repair_unconnected.py light where it is thin.
SENSE_PADS = (("R22", "1", "+5V"), ("C30", "1", "+5V"), ("R27", "1", "+5V"))


def covered(point, net, locked):
    """True if the point lies on locked copper of the same net (track body or via)."""
    for item in locked:
        if item.GetNetname() != net:
            continue
        if item.GetClass() == "PCB_VIA":
            if (item.GetPosition() - point).EuclideanNorm() <= item.GetWidth(pcbnew.F_Cu) // 2:
                return True
        elif item.HitTest(point, 0):
            return True
    return False


def along(track, step_mm=0.1):
    """Points every 0.1 mm along a track, ends included: a segment is redundant only if all of it is covered."""
    start, end = track.GetStart(), track.GetEnd()
    count = max(1, int(pcbnew.ToMM((end - start).EuclideanNorm()) / step_mm))
    return [pcbnew.VECTOR2I(int(start.x + (end.x - start.x) * i / count), int(start.y + (end.y - start.y) * i / count))
            for i in range(count + 1)]


def prune_redundant():
    """After a Freerouting import: drop its segments that lie wholly on the hand copper of the same net."""
    removed = 0
    while True:
        items = list(ITEMS)
        locked = [item for item in items if item.IsLocked()]
        doomed = [item for item in items if not item.IsLocked() and item.GetClass() == "PCB_TRACK"
                  and all(covered(point, item.GetNetname(), locked) for point in along(item))]
        if not doomed:
            return removed
        for item in doomed:
            remove(item)
        removed += len(doomed)


def sense_intruders():
    """Router tracks touching the FB sense pads: the sense must come only from the hand-drawn line."""
    found = []
    for ref, number, net in SENSE_PADS:
        target = pad(ref, number)
        for item in list(ITEMS):
            if not item.IsLocked() and item.GetNetname() == net and item.GetClass() == "PCB_TRACK" \
                    and (target.HitTest(item.GetStart()) or target.HitTest(item.GetEnd())):
                found.append(item)
    return found


if __name__ == "__main__":
    # Snapshot both collections before removing anything: after a Remove, KiCad 10's Python returns them untyped.
    # Only this script's own rule areas: the LIGHT_BRANCH / FB2_SENSE ones belong to repair_unconnected.py.
    old_areas = [z for z in list(BOARD.Zones()) if z.GetIsRuleArea() and z.GetZoneName() == "FB1_SENSE"]
    # Locked GND copper (route.py's ground fan-out, PGND stubs, thermal vias) stays; track()/via() skip duplicates.
    old_copper = [t for t in list(ITEMS)
                  if (t.IsLocked() and t.GetNetname() != "GND") or t.GetNetname() in HAND_ONLY_NETS]
    EXISTING = {key(item): item for item in ITEMS if item not in old_copper}
    for item in old_areas + old_copper:
        remove(item)                                   # re-runnable: replace the previous hand copper
    sw1()
    sw2()
    u1_input()
    plus_5v()
    fb1_sense()
    plus_5v_cube()
    pruned = prune_redundant()
    intruders = sense_intruders()
    for item in intruders:
        remove(item)
    BOARD.Save(str(BOARD_FILE))
    locked = sum(1 for t in ITEMS if t.IsLocked())
    print(f"power copper: {locked} locked tracks/vias; {pruned} redundant router segments pruned; "
          f"{len(intruders)} router tracks removed from the FB sense pads")
