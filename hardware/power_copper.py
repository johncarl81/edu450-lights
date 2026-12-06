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
Everything else (the rest of power at its net-class width, GND vias into In1, all signals) is Freerouting's.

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


def pad(ref, number):
    footprint = BOARD.FindFootprintByReference(ref)
    return next(p for p in footprint.Pads() if p.GetNumber() == number)


def at(ref, number):
    return to_kit(pad(ref, number).GetPosition())


EXISTING = None


def key(item):
    if item.GetClass() == "PCB_VIA":
        return (item.GetNetname(), "via", item.GetPosition().x, item.GetPosition().y)
    return (item.GetNetname(), item.GetLayer(), item.GetStart().x, item.GetStart().y, item.GetEnd().x, item.GetEnd().y)


def existing():
    """Keys of the copper kept on the board (set in __main__ before anything is removed)."""
    return EXISTING


def track(net, layer, width, *points):
    for start, end in zip(points, points[1:]):
        a, b = to_kicad(*start), to_kicad(*end)
        if (net, LAYERS[layer], a.x, a.y, b.x, b.y) in existing():
            continue
        segment = pcbnew.PCB_TRACK(BOARD)
        segment.SetStart(to_kicad(*start))
        segment.SetEnd(to_kicad(*end))
        segment.SetWidth(pcbnew.FromMM(width))
        segment.SetLayer(LAYERS[layer])
        segment.SetNet(BOARD.FindNet(net))
        segment.SetLocked(True)
        BOARD.Add(segment)


def via(net, point, diameter=0.6, drill=0.3):
    centre = to_kicad(*point)
    if (net, "via", centre.x, centre.y) in existing():
        return
    hole = pcbnew.PCB_VIA(BOARD)
    hole.SetPosition(to_kicad(*point))
    hole.SetWidth(pcbnew.FromMM(diameter))
    hole.SetDrill(pcbnew.FromMM(drill))
    hole.SetNet(BOARD.FindNet(net))
    hole.SetLocked(True)
    BOARD.Add(hole)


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
    track("SW2", "B", 0.8, boot_cap, (boot_cap[0] - 0.5, l2[1] - 2.5))


def u1_input():
    bus_x = at("C22", "1")[0]
    c20 = at("C20", "1")
    track("VIN_PI", "B", 0.8, at("C22", "1"), (bus_x, c20[1]), c20)
    pin_end = at("U1", "20")[0] - 0.25                 # stubs start inside the pin's outer half
    for number in ("18", "20", "21", "22"):           # EN is tied to VIN
        y = at("U1", number)[1]
        track("VIN_PI", "B", 0.25, (pin_end, y), (bus_x, y))
    for number in ("24", "25", "26"):                 # PGND straight into C22's ground pad
        y = at("U1", number)[1]
        track("GND", "B", 0.25, (pin_end, y), (bus_x, min(y, at("C22", "2")[1] + 0.3)))


def plus_5v():
    """9 vias (3 x 3) in L1 pad 2, kept 0.9 mm from C39 (top, XIN load cap) on their right."""
    centre = at("L1", "2")
    columns = (-1.5, -0.5, 0.5)
    rows = (-0.9, 0.0, 0.9)
    for dx in columns:
        for dy in rows:
            via("+5V", (centre[0] + dx, centre[1] + dy))
    for dy in (-0.9, 0.9):
        track("+5V", "F", 2.0, (centre[0] + columns[0], centre[1] + dy), (centre[0] + columns[-1], centre[1] + dy))
    c26, c27, c28, c29 = (at(ref, "1") for ref in ("C26", "C27", "C28", "C29"))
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


def sense_area(path, half_width=0.3):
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
        area.SetZoneName("FB1_SENSE")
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
SENSE_PADS = (("R22", "1"), ("C30", "1"), ("R27", "1"))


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


def prune_redundant():
    """After a Freerouting import: drop its segments that lie wholly on the hand copper of the same net."""
    removed = 0
    while True:
        items = list(BOARD.Tracks())
        locked = [item for item in items if item.IsLocked()]
        doomed = [item for item in items if not item.IsLocked() and item.GetClass() == "PCB_TRACK"
                  and covered(item.GetStart(), item.GetNetname(), locked)
                  and covered(item.GetEnd(), item.GetNetname(), locked)]
        if not doomed:
            return removed
        for item in doomed:
            BOARD.Remove(item)
        removed += len(doomed)


def sense_intruders():
    """Router tracks touching the FB sense pads: the sense must come only from the hand-drawn line."""
    found = []
    for ref, number in SENSE_PADS:
        target = pad(ref, number)
        for item in list(BOARD.Tracks()):
            if not item.IsLocked() and item.GetNetname() == "+5V" and item.GetClass() == "PCB_TRACK" \
                    and (target.HitTest(item.GetStart()) or target.HitTest(item.GetEnd())):
                found.append(item)
    return found


if __name__ == "__main__":
    # Snapshot both collections before removing anything: after a Remove, KiCad 10's Python returns them untyped.
    old_areas = [z for z in list(BOARD.Zones()) if z.GetIsRuleArea() and z.GetZoneName() == "FB1_SENSE"]
    # Locked GND copper (route.py's ground fan-out, PGND stubs, thermal vias) stays; track()/via() skip duplicates.
    old_copper = [t for t in list(BOARD.Tracks())
                  if (t.IsLocked() and t.GetNetname() != "GND") or t.GetNetname() in HAND_ONLY_NETS]
    EXISTING = {key(item) for item in list(BOARD.Tracks())} - {key(item) for item in old_copper}
    for item in old_areas + old_copper:
        BOARD.Remove(item)                             # re-runnable: replace the previous hand copper
    sw1()
    sw2()
    u1_input()
    plus_5v()
    fb1_sense()
    plus_5v_cube()
    pruned = prune_redundant()
    intruders = sense_intruders()
    for item in intruders:
        BOARD.Remove(item)
    BOARD.Save(str(BOARD_FILE))
    locked = sum(1 for t in list(BOARD.Tracks()) if t.IsLocked())
    print(f"power copper: {locked} locked tracks/vias; {pruned} redundant router segments pruned; "
          f"{len(intruders)} router tracks removed from the FB sense pads")
