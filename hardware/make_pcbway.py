"""PCBWay turnkey-assembly files, alongside the JLC ones (fab_jlcpcb/ is not touched).

Writes fab_pcbway/:
    gerbers.zip         the same Gerbers + drill as fab_jlcpcb/gerbers.zip
    pcbway_bom.xlsx     PCBWay BOM: one line per part number, manufacturer + MPN (PCBWay sources by MPN), with an
    pcbway_bom.csv      LCSC alternative; DNP and not-populated lines flagged
    pcbway_centroid.csv Designator, Mid X, Mid Y, Layer, Rotation in mm and KiCad's own angles: PCBWay's engineers
                        align parts to the footprint and the assembly drawing, so JLC's corrections are NOT applied
The assembly drawing (assembly_drawing.pdf) comes from pcbway_drawing.py (KiCad's Python); make_fab.sh runs both.

LCSC stock comes from the jlcparts snapshot in ~/.cache/lights-board/jlc/cache.sqlite3 when it is there.

Run: python3 make_pcbway.py
"""
import csv
import shutil
import sqlite3
from collections import OrderedDict
from pathlib import Path

import design

HERE = Path(__file__).resolve().parent
FAB = HERE / "fab_jlcpcb"
OUT = HERE / "fab_pcbway"
CATALOGUE = Path.home() / ".cache" / "lights-board" / "jlc" / "cache.sqlite3"
HEADER = ["Item #", "Designator", "Qty", "Manufacturer", "Mfg Part #", "Description / Value", "Package / Footprint",
          "Type", "Populate", "LCSC alternative", "LCSC stock (2026-12-03 snapshot)", "Notes"]


def lcsc_stock():
    if not CATALOGUE.exists():
        return {}
    connection = sqlite3.connect(f"file:{CATALOGUE}?mode=ro", uri=True)
    return {f"C{code}": stock for code, stock in connection.execute("select lcsc, stock from jlc_components")}


def description(part, count):
    """Value alone for grouped lines (their per-part notes differ); value and note for single parts."""
    if count > 1 or not part.description or part.description.startswith(part.value):
        return part.value if count > 1 or not part.description else part.description
    return f"{part.value}: {part.description}"


def package(part):
    return part.footprint.split(":")[-1]


def bom_rows():
    stock = lcsc_stock()
    groups = OrderedDict()
    for part in design.PARTS:
        if part.dnp:
            key = ("DNP", part.value, package(part))
            populate, note = "NO (DNP)", "Do not populate: filter-cap footprints left empty"
        elif part.supplier.startswith("none"):
            if part.ref not in ("J1", "J2"):
                continue                                    # test pads and mounting holes are bare copper
            key = ("PADS", part.ref)
            populate, note = "NO", "Bare solder pads: the customer solders lead wires after assembly"
        else:
            key = ("FIT", part.lcsc or part.mpn)
            populate, note = "YES", ""
        group = groups.setdefault(key, {"part": part, "refs": [], "populate": populate, "note": note})
        group["refs"].append(part.ref)
    rows = []
    for index, group in enumerate(groups.values(), start=1):
        part = group["part"]
        fitted = group["populate"] == "YES"
        rows.append([
            index, ",".join(group["refs"]), len(group["refs"]),
            part.manufacturer if fitted else "", part.mpn if fitted else "",
            description(part, len(group["refs"])), package(part),
            "SMD" if fitted else "", group["populate"],
            part.lcsc if fitted else "", stock.get(part.lcsc, "") if fitted else "",
            group["note"]])
    return rows


def write_bom(rows):
    with open(OUT / "pcbway_bom.csv", "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        writer.writerows(rows)
    try:
        from openpyxl import Workbook
    except ImportError:
        (OUT / "pcbway_bom.xlsx").unlink(missing_ok=True)    # an old xlsx must not outlive the csv it came from
        raise SystemExit("make_pcbway.py: openpyxl missing, so pcbway_bom.xlsx can't be written (pip install openpyxl)")
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "BOM"
    sheet.append(HEADER)
    for row in rows:
        sheet.append(row)
    for column, width in zip("ABCDEFGHIJKL", (6, 28, 5, 18, 26, 60, 40, 6, 9, 12, 12, 50)):
        sheet.column_dimensions[column].width = width
    workbook.save(OUT / "pcbway_bom.xlsx")
    return True


def write_centroid():
    """KiCad's pos export (y up, KiCad angles; bottom-side parts as KiCad reports them) for every fitted part."""
    fitted = {part.ref for part in design.PARTS if not part.dnp and not part.supplier.startswith("none")}
    count = 0
    with open(FAB / "positions.csv") as handle, open(OUT / "pcbway_centroid.csv", "w", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["Designator", "Mid X (mm)", "Mid Y (mm)", "Layer", "Rotation (deg, KiCad)"])
        for row in csv.DictReader(handle):
            if row["Ref"] in fitted:
                writer.writerow([row["Ref"], row["PosX"], row["PosY"], row["Side"].capitalize(), row["Rot"]])
                count += 1
    return count


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    shutil.copyfile(FAB / "gerbers.zip", OUT / "gerbers.zip")
    rows = bom_rows()
    xlsx = write_bom(rows)
    placed = write_centroid()
    fitted_lines = sum(1 for row in rows if row[8] == "YES")
    print(f"fab_pcbway: {len(rows)} BOM lines ({fitted_lines} fitted){' + xlsx' if xlsx else ''}, "
          f"{placed} placements in pcbway_centroid.csv")
