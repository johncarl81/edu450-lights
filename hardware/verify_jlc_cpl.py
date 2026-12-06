"""Check fab/jlc_cpl.csv against JLC's own footprints: every pin of every placed part must land on the KiCad pad with
the same number, and for diodes and LEDs JLC's pad NAMED cathode (from JLC's symbol) must land on KiCad's pad 1.
Some JLC LEDs number the anode 1, so a pad-number match alone can hide a reversed part.

JLC places each part using its footprint for that LCSC number, from the JLCEDA/EasyEDA official library
(https://lceda.cn/ , https://easyeda.com). The footprints are fetched from EasyEDA's public component API into
build/easyeda/ (not committed). Bottom-side parts: JLC views the board from below, mirrored left to right.

This reads only the CPL make_bom.py wrote, not its correction table, so it checks the table too.

Run (KiCad's Python, network for the first fetch):
    flatpak run --filesystem=$PWD --command=python3 org.kicad.KiCad verify_jlc_cpl.py
Exit code 1 if any part fails; parts with no JLC footprint data are listed as unverified.
"""
import csv
import json
import math
import sys
import time
import urllib.request
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import design  # noqa: E402

CACHE = HERE / "build" / "easyeda"
API = "https://easyeda.com/api/products/{}/components?version=6.4.19.5"
EASYEDA_UNIT = 0.254                    # mm per EasyEDA unit (10 mil)
TOLERANCE = 0.25                        # mm, JLC pin centre off its KiCad pad (or split-pad group centre)


def jlc_footprint(lcsc):
    """{pad number: [(x, y) mm, y up, from JLC's origin]} and the package name, or (None, None)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{lcsc}.json"
    for attempt in range(4):
        if path.exists():
            try:
                data = json.loads(path.read_text())["result"]["packageDetail"]["dataStr"]
                break
            except (ValueError, KeyError, TypeError):
                path.unlink()
        if attempt == 3:
            return None, None, {}
        try:
            request = urllib.request.Request(API.format(lcsc), headers={"User-Agent": "verify_jlc_cpl"})
            path.write_bytes(urllib.request.urlopen(request, timeout=20).read())
        except OSError:
            time.sleep(20)
    origin_x, origin_y = data["head"]["x"], data["head"]["y"]
    pads = {}
    for shape in data["shape"]:
        fields = shape.split("~")
        if fields[0] == "PAD" and fields[6] in ("1", "11"):          # top copper or through-hole
            pads.setdefault(fields[8], []).append(((float(fields[2]) - origin_x) * EASYEDA_UNIT,
                                                   -(float(fields[3]) - origin_y) * EASYEDA_UNIT))
    names = {}
    for shape in json.loads(path.read_text())["result"]["dataStr"]["shape"]:
        if shape.startswith("P~"):
            segments = shape.split("^^")
            names[segments[4].split("~")[4]] = segments[3].split("~")[4]
    return pads, data["head"]["c_para"].get("package"), names


def rotate(point, degrees):
    angle = math.radians(degrees)
    return (point[0] * math.cos(angle) - point[1] * math.sin(angle),
            point[0] * math.sin(angle) + point[1] * math.cos(angle))


def view(x, y, bottom):
    """Board mm (y up) -> the view JLC places that side in."""
    return (-x, y) if bottom else (x, y)


def by_function(jlc_pads, jlc_names, symbol, footprint):
    """Diodes/LEDs: renumber JLC's pads to KiCad's by function (cathode = KiCad pad 1, anode = 2)."""
    if not symbol.split(":")[-1].startswith(("D", "LED")) or len(footprint.Pads()) != 2:
        return jlc_pads
    renumbered = {}
    for number, pads in jlc_pads.items():
        name = jlc_names.get(number, "").strip().upper()
        kicad_number = "1" if name in CATHODE_NAMES else "2" if name in ANODE_NAMES else number
        renumbered[kicad_number] = pads
    return renumbered


def check(footprint, cpl_row, jlc_pads):
    bottom = cpl_row["Layer"].lower() == "bottom"
    place = view(float(cpl_row["Mid X"].rstrip("m")), float(cpl_row["Mid Y"].rstrip("m")), bottom)
    rotation = float(cpl_row["Rotation"])
    kicad_pads = {}
    for pad in footprint.Pads():
        if pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
            kicad_pads.setdefault(pad.GetNumber(), []).append(pad)
    common = sorted(number for number in kicad_pads if number in jlc_pads)
    if len(common) < 2:
        return None, f"pad numbers don't match: KiCad {sorted(kicad_pads)}, JLC {sorted(jlc_pads)}"
    worst = 0.0
    for number in common:
        pads = kicad_pads[number]
        centres = [view(pcbnew.ToMM(pad.GetPosition().x), -pcbnew.ToMM(pad.GetPosition().y), bottom) for pad in pads]
        group_centre = (sum(c[0] for c in centres) / len(centres), sum(c[1] for c in centres) / len(centres))
        for jlc_pad in jlc_pads[number]:
            offset = rotate(jlc_pad, rotation)
            spot = (place[0] + offset[0], place[1] + offset[1])
            board_spot = view(*spot, bottom)
            on_pad = any(pad.HitTest(pcbnew.VECTOR2I(pcbnew.FromMM(board_spot[0]), pcbnew.FromMM(-board_spot[1])))
                         for pad in pads)
            # A pin "lands" when its centre is on a KiCad pad of the same number. Split exposed pads (several
            # KiCad pads, one number): the JLC pad centre sits at the group's centre.
            miss = min(math.hypot(spot[0] - c[0], spot[1] - c[1]) for c in centres)
            if len(pads) > 1 and len(jlc_pads[number]) == 1:
                miss = math.hypot(spot[0] - group_centre[0], spot[1] - group_centre[1])
            elif on_pad:
                miss = min(miss, 0.0)
            worst = max(worst, miss)
    return worst, f"{len(common)} pad numbers"


CATHODE_NAMES = {"K", "-", "CATHODE", "C"}
ANODE_NAMES = {"A", "+", "ANODE"}


def polarity_problem(footprint, cpl_row, jlc_pads, jlc_names, symbol):
    """Diodes and LEDs: KiCad's pad 1 is the cathode (Device:D*, Device:LED*). JLC's pad NAMED cathode must land on
    it. Pad numbers alone can't show this: JLC numbers some LEDs anode-first."""
    if not symbol.split(":")[-1].startswith(("D", "LED")) or len(footprint.Pads()) != 2:
        return None
    cathodes = [number for number, name in jlc_names.items() if name.strip().upper() in CATHODE_NAMES]
    anodes = [number for number, name in jlc_names.items() if name.strip().upper() in ANODE_NAMES]
    if len(cathodes) != 1 or len(anodes) != 1:
        return f"can't tell JLC's cathode from its pin names {jlc_names}"
    bottom = cpl_row["Layer"].lower() == "bottom"
    place = view(float(cpl_row["Mid X"].rstrip("m")), float(cpl_row["Mid Y"].rstrip("m")), bottom)
    offset = rotate(jlc_pads[cathodes[0]][0], float(cpl_row["Rotation"]))
    spot = view(place[0] + offset[0], place[1] + offset[1], bottom)
    kicad_cathode = next(pad for pad in footprint.Pads() if pad.GetNumber() == "1")
    if not kicad_cathode.HitTest(pcbnew.VECTOR2I(pcbnew.FromMM(spot[0]), pcbnew.FromMM(-spot[1]))):
        return "JLC's cathode does not land on KiCad's pad 1 (cathode): reversed"
    return None


def main():
    board = pcbnew.LoadBoard(str(HERE / "lights_power_board.kicad_pcb"))
    lcsc = {part.ref: part.lcsc for part in design.PARTS}
    symbols = {part.ref: part.symbol for part in design.PARTS}
    failed, unverified = [], []
    with open(sys.argv[1] if len(sys.argv) > 1 else HERE / "fab" / "jlc_cpl.csv") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        reference = row["Designator"]
        jlc_pads, package, jlc_names = jlc_footprint(lcsc[reference])
        if jlc_pads is None:
            unverified.append(f"{reference} ({lcsc[reference]}): no JLC footprint data")
            continue
        footprint = board.FindFootprintByReference(reference)
        worst, note = check(footprint, row, by_function(jlc_pads, jlc_names, symbols[reference], footprint))
        reversed_part = polarity_problem(footprint, row, jlc_pads, jlc_names, symbols[reference])
        if reversed_part:
            failed.append(f"{reference} ({lcsc[reference]}, {package}): {reversed_part}")
            continue
        if worst is None:
            unverified.append(f"{reference} ({lcsc[reference]}, {package}): {note}")
        elif worst > TOLERANCE:
            failed.append(f"{reference} ({lcsc[reference]}, {package}): pins land up to {worst:.2f} mm from their "
                          f"pads ({note})")
        else:
            print(f"ok    {reference:5} {row['Layer']:6} rot {row['Rotation']:>5}  worst {worst:.2f} mm  {package}")
    for line in failed:
        print("FAIL  " + line)
    for line in unverified:
        print("UNVERIFIED  " + line)
    print(f"{len(rows)} parts: {len(rows) - len(failed) - len(unverified)} ok, {len(failed)} failed, "
          f"{len(unverified)} unverified")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
