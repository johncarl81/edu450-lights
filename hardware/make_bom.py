"""BOM files from design.py, plus JLC's placement (CPL) file from KiCad's position export.

Writes:
    bom_full.csv        every line item with MPN, LCSC number, supplier, qty, unit and line price (USD, qty-10 tier
                        from the jlcparts catalogue snapshot of 2026-12-03, or the vendor's page)
    jlc_bom.csv         JLC PCBA upload format: Comment, Designator, Footprint, LCSC Part #  (assembled parts only)
    jlc_cpl.csv         JLC PCBA placement format, from fab_jlcpcb/positions.csv (kicad-cli pcb export pos)

Run: python3 make_bom.py
"""
import csv
import math
from collections import OrderedDict
from pathlib import Path

import design

HERE = Path(__file__).resolve().parent
FAB = HERE / "fab_jlcpcb"
PARTS_BY_REF = {part.ref: part for part in design.PARTS}


def grouped_lines():
    """(value, footprint, mpn, lcsc, supplier) -> refs, in schematic order."""
    groups = OrderedDict()
    for part in design.PARTS:
        if part.supplier.startswith("none") or part.dnp:
            continue
        key = (part.value, part.footprint, part.mpn, part.lcsc, part.supplier, part.manufacturer)
        groups.setdefault(key, {"refs": [], "part": part})
        groups[key]["refs"].append(part.ref)
    return groups


def write_full_bom():
    total = 0.0
    rows = []
    for (value, footprint, mpn, lcsc, supplier, manufacturer), group in grouped_lines().items():
        part = group["part"]
        quantity = len(group["refs"]) * part.fields.get("quantity", 1)
        line_price = quantity * part.unit_price
        total += line_price
        rows.append([" ".join(group["refs"]), quantity, value, manufacturer, mpn, lcsc or "TBD", supplier,
                     footprint.split(":")[-1], f"{part.unit_price:.4f}", f"{line_price:.2f}", part.description])
    dnp = [part.ref for part in design.PARTS if part.dnp]
    with open(HERE / "bom_full.csv", "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Refs", "Qty", "Value", "Manufacturer", "MPN", "LCSC", "Supplier", "Footprint",
                         "Unit USD (qty 10)", "Line USD", "Notes"])
        writer.writerows(rows)
        writer.writerow([])
        writer.writerow(["Not fitted (DNP pads)", len(dnp), " ".join(dnp)])
        writer.writerow(["Total parts, one board", "", "", "", "", "", "", "", "", f"{total:.2f}"])
    return total


def write_jlc_bom():
    """One line per LCSC part: JLC warns when several lines match the same part (e.g. the four arm ports, whose
    values differ only by arm name). Per-part names stay in the schematic and README."""
    lines = OrderedDict()
    for (value, footprint, mpn, lcsc, supplier, _), group in grouped_lines().items():
        if supplier == "JLC PCBA":
            line = lines.setdefault(lcsc, {"values": [], "mpn": mpn, "footprint": footprint, "refs": []})
            line["values"].append(value)
            line["refs"].extend(group["refs"])
    with open(FAB / "jlc_bom.csv", "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for lcsc, line in lines.items():
            comment = f"{line['values'][0]} {line['mpn']}" if len(line["values"]) == 1 else line["mpn"]
            writer.writerow([comment.strip(), ",".join(line["refs"]), line["footprint"].split(":")[-1], lcsc])


# JLC places each part with its own footprint for that LCSC number (JLCEDA/EasyEDA official library,
# https://lceda.cn/ , https://easyeda.com), whose 0 degrees and origin differ from KiCad's for some packages.
# LCSC -> (extra rotation in degrees, where JLC's origin sits relative to KiCad's, (x, y) mm in JLC's footprint frame,
# y up). Fitted pad-by-pad against JLC's footprints on 2026-12-06; verify_jlc_cpl.py checks the CPL independently.
# Parts not listed need no correction.
JLC_CORRECTIONS = {
    # C2286 (0603 red LED) needs none: JLC's pad 1 is its ANODE (symbol pin names), so at KiCad's own angle its
    # anode lands on KiCad's pad 2 (anode). The 180 here before was wrong (review, 2026-12-06).
    "C36365": (270, (0.0, 0.0)),       # TSSOP-14: JLC pin 1 bottom left, leads top and bottom
    "C1858395": (270, (0.0, 0.0)),     # HSOIC-8 PowerPAD: as TSSOP
    "C2879422": (270, (0.0, 0.0)),     # LMR36520ADDAR: same package as C1858395
    "C51499": (270, (0.0, 0.0)),       # SOIC-8: as TSSOP
    "C2843335": (270, (0.0, 0.0)),     # USON-8 3 x 2: as TSSOP
    "C5446": (180, (0.0, 0.0)),        # SOT-23-3: JLC pin 1 bottom right
    "C7519": (270, (0.0, 0.0)),        # SOT-23-6 USBLC6: as TSSOP (fitted 2026-12-07, verify_jlc_cpl)
    "C495552": (0, (0.0, 0.20)),       # GH SM07B right angle: origin 0.2 mm toward the mouth
    "C133065": (0, (0.0, 0.20)),
    "C133065": (0, (0.0, 0.20)),       # GH SM06B right angle: as SM07B (same family; verify_jlc_cpl checks it)
    "C514175": (0, (0.0, 0.20)),       # GH SM03B right angle: as SM06B/SM07B (verify_jlc_cpl checks it)
    "C5143397": (0, (0.0, 1.43)),      # USB4110: JLC origin (pad centre) 1.43 mm in from KiCad's
}


def jlc_placement(row):
    """KiCad pos row -> (x, y, rotation) for JLC. Bottom parts: JLC views the board from below mirrored left to
    right, so its angle is 180 - KiCad's (the kicad-jlcpcb-tools convention, confirmed by the fit)."""
    reference = row["Ref"]
    part = PARTS_BY_REF[reference]
    correction, (offset_x, offset_y) = JLC_CORRECTIONS.get(part.lcsc, (0, (0.0, 0.0)))
    theta = float(row["Rot"])
    bottom = row["Side"].lower() == "bottom"
    rotation = (((180 - theta) if bottom else theta) + correction) % 360
    angle = math.radians(rotation)
    shift_x = offset_x * math.cos(angle) - offset_y * math.sin(angle)       # in JLC's view of that side
    shift_y = offset_x * math.sin(angle) + offset_y * math.cos(angle)
    if bottom:
        shift_x = -shift_x                                                   # the bottom view is mirrored
    return float(row["PosX"]) + shift_x, float(row["PosY"]) + shift_y, rotation


def write_jlc_cpl():
    """KiCad pos CSV (Ref,Val,Package,PosX,PosY,Rot,Side; y up) -> JLC CPL with JLC's rotations and origins."""
    source = FAB / "positions.csv"
    if not source.exists():
        (FAB / "jlc_cpl.csv").unlink(missing_ok=True)     # never leave an old CPL behind
        raise SystemExit("fab_jlcpcb/positions.csv missing: run make_fab.sh (kicad-cli pcb export pos) first")
    assembled = {part.ref for part in design.PARTS if part.supplier == "JLC PCBA" and not part.dnp}
    count = 0
    with open(source) as handle, open(FAB / "jlc_cpl.csv", "w", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for row in csv.DictReader(handle):
            if row["Ref"] in assembled:
                x, y, rotation = jlc_placement(row)
                writer.writerow([row["Ref"], f"{x:.4f}mm", f"{y:.4f}mm", row["Side"].capitalize(), f"{rotation:g}"])
                count += 1
    return count


def check_bom_matches_cpl():
    """Every designator in the JLC BOM is placed exactly once in the CPL, and nothing else is."""
    with open(FAB / "jlc_bom.csv") as handle:
        bom = [ref for row in csv.DictReader(handle) for ref in row["Designator"].split(",")]
    with open(FAB / "jlc_cpl.csv") as handle:
        cpl = [row["Designator"] for row in csv.DictReader(handle)]
    problems = []
    if len(set(bom)) != len(bom):
        problems.append(f"BOM lists twice: {sorted({r for r in bom if bom.count(r) > 1})}")
    if len(set(cpl)) != len(cpl):
        problems.append(f"CPL places twice: {sorted({r for r in cpl if cpl.count(r) > 1})}")
    if set(bom) - set(cpl):
        problems.append(f"in the BOM, not placed: {sorted(set(bom) - set(cpl))}")
    if set(cpl) - set(bom):
        problems.append(f"placed, not in the BOM: {sorted(set(cpl) - set(bom))}")
    if problems:
        raise SystemExit("jlc_bom.csv / jlc_cpl.csv mismatch: " + "; ".join(problems))


if __name__ == "__main__":
    FAB.mkdir(exist_ok=True)
    total = write_full_bom()
    write_jlc_bom()
    placed = write_jlc_cpl()
    check_bom_matches_cpl()
    print(f"parts total ${total:.2f} per board; {placed} placements in jlc_cpl.csv")
