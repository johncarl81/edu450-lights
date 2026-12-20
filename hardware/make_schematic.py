"""Generate lights_power_board.kicad_sch (and the project symbol library) from design.py.

Every symbol pin gets a local net label at its connection point (no drawn wires), grouped into functional blocks.
KiCad's ERC and netlist export then check the result: check_netlist.py compares that netlist with design.nets().

Run: python3 make_schematic.py [KiCad symbol library dir]
"""
import re
import sys
import uuid
from pathlib import Path

import design

HERE = Path(__file__).resolve().parent
NAME = "lights_power_board"
DEFAULT_SYMBOLS = Path.home() / (".local/share/flatpak/runtime/org.kicad.KiCad.Library.Symbols/x86_64/stable/active/"
                                 "files/symbols")
GRID = 2.54
ROOT_UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, "edu450-lights-power-board"))
TITLE = "EDU-450 lights + power board"


# ── S-expressions ─────────────────────────────────────────────────────────────────────────────────────
TOKEN = re.compile(r'\s*(\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+)')


def parse(text):
    stack, current = [], []
    for match in TOKEN.finditer(text):
        token = match.group(1)
        if token == "(":
            stack.append(current)
            current = []
        elif token == ")":
            finished = current
            current = stack.pop()
            current.append(finished)
        else:
            current.append(token)
    return current[0]


def dump(node, indent=0):
    if not isinstance(node, list):
        return node
    if all(not isinstance(item, list) for item in node) and len(node) < 8:
        return "(" + " ".join(node) + ")"
    pad = "\t" * (indent + 1)
    head = [item for item in node[:2] if not isinstance(item, list)]
    rest = node[len(head):]
    return "(" + " ".join(head) + "".join("\n" + pad + dump(item, indent + 1) for item in rest) + "\n" + "\t" * indent + ")"


def quoted(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def unquote(token):
    return token[1:-1] if token.startswith('"') else token


def find(node, key):
    return [item for item in node if isinstance(item, list) and item and item[0] == key]


# ── Symbol libraries ──────────────────────────────────────────────────────────────────────────────────
def pin(number, name, kind, x, y, angle, length=2.54):
    return ["pin", kind, "line", ["at", f"{x:g}", f"{y:g}", str(angle)], ["length", f"{length:g}"],
            ["name", quoted(name), ["effects", ["font", ["size", "1.27", "1.27"]]]],
            ["number", quoted(number), ["effects", ["font", ["size", "1.27", "1.27"]]]]]


def box_symbol(name, reference, value, footprint, left_pins, right_pins, description):
    """Rectangle symbol: pins listed top to bottom on each side as (number, name, kind)."""
    rows = max(len(left_pins), len(right_pins))
    half_h = (rows + 1) * GRID / 2
    top = round(half_h / GRID) * GRID
    width = 7.62 * 2
    body = ["symbol", quoted(f"{name}_0_1"),
            ["rectangle", ["start", f"{-width / 2:g}", f"{top:g}"], ["end", f"{width / 2:g}", f"{-top:g}"],
             ["stroke", ["width", "0.254"], ["type", "default"]], ["fill", ["type", "background"]]]]
    pins = ["symbol", quoted(f"{name}_1_1")]
    for index, (number, pin_name, kind) in enumerate(left_pins):
        pins.append(pin(number, pin_name, kind, -width / 2 - 2.54, top - GRID * (index + 1), 0))
    for index, (number, pin_name, kind) in enumerate(right_pins):
        pins.append(pin(number, pin_name, kind, width / 2 + 2.54, top - GRID * (index + 1), 180))
    return ["symbol", quoted(name), ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"],
            property_node("Reference", reference, 0, top + 1.27),
            property_node("Value", value, 0, -top - 1.27),
            property_node("Footprint", footprint, 0, -top - 3.81, hidden=True),
            property_node("Datasheet", "~", 0, 0, hidden=True),
            property_node("Description", description, 0, 0, hidden=True), body, pins]


def property_node(key, value, x, y, hidden=False, angle=0):
    effects = ["effects", ["font", ["size", "1.27", "1.27"]]]
    if hidden:
        effects.append(["hide", "yes"])
    return ["property", quoted(key), quoted(value), ["at", f"{x:g}", f"{y:g}", str(angle)], effects]


def project_symbols():
    return [
        box_symbol("PMOS_SO8", "Q", "PMOS", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
                   [("5", "D", "passive"), ("6", "D", "passive"), ("7", "D", "passive"), ("8", "D", "passive")],
                   [("1", "S", "passive"), ("2", "S", "passive"), ("3", "S", "passive"), ("4", "G", "input")],
                   "P-channel MOSFET, SO-8: 1-3 source, 4 gate, 5-8 drain"),
        box_symbol("LM76005", "U", "LM76005", "Package_DFN_QFN:Texas_RNP0030B_WQFN-30-1EP_4x6mm_P0.5mm_EP1.8x4.5mm",
                   [("20", "PVIN", "power_in"), ("21", "PVIN", "passive"), ("22", "PVIN", "passive"),
                    ("18", "EN", "input"), ("17", "SYNC/MODE", "input"), ("10", "RT", "passive"),
                    ("11", "SS/TRK", "passive"), ("9", "BIAS", "passive"), ("13", "AGND", "passive"),
                    ("14", "AGND", "passive"), ("15", "AGND", "passive"), ("24", "PGND", "passive"),
                    ("25", "PGND", "passive"), ("26", "PGND", "passive"), ("31", "EP", "passive")],
                   [("1", "SW", "power_out"), ("2", "SW", "passive"), ("3", "SW", "passive"), ("4", "SW", "passive"),
                    ("5", "SW", "passive"), ("6", "BOOT", "passive"), ("8", "VCC", "power_out"),
                    ("12", "FB", "input"), ("16", "PGOOD", "open_collector"), ("7", "NC", "no_connect"),
                    ("23", "NC", "no_connect"), ("19", "NC", "passive"), ("27", "NC", "passive"),
                    ("28", "NC", "passive"), ("29", "NC", "passive"), ("30", "NC", "passive")],
                   "TI LM76005 60-V 5-A synchronous buck, WQFN-30 RNP"),
        box_symbol("LMR36520", "U", "LMR36520", "Package_SO:TI_SO-PowerPAD-8",
                   [("2", "VIN", "power_in"), ("3", "EN", "input"), ("1", "PGND", "passive"), ("9", "PAD", "passive")],
                   [("8", "SW", "power_out"), ("7", "BOOT", "passive"), ("6", "VCC", "power_out"), ("5", "FB", "input"),
                    ("4", "PG", "open_collector")],
                   "TI LMR36520 65-V 2-A synchronous buck, HSOIC-8 DDA"),
    ]


def write_project_library():
    text = "(kicad_symbol_lib\n\t(version 20241209)\n\t(generator \"lights_power_board\")\n"
    text += "".join("\t" + dump(symbol, 1) + "\n" for symbol in project_symbols())
    text += ")\n"
    (HERE / f"{NAME}.kicad_sym").write_text(text)
    (HERE / "sym-lib-table").write_text(
        f'(sym_lib_table\n  (version 7)\n  (lib (name "{NAME}")(type "KiCad")(uri "${{KIPRJMOD}}/{NAME}.kicad_sym")'
        '(options "")(descr "EDU-450 lights board modules"))\n)\n')
    (HERE / "fp-lib-table").write_text(
        f'(fp_lib_table\n  (version 7)\n  (lib (name "{NAME}")(type "KiCad")(uri "${{KIPRJMOD}}/{NAME}.pretty")'
        '(options "")(descr "EDU-450 lights board modules"))\n)\n')


class Libraries:
    def __init__(self, symbol_dir):
        self.symbol_dir = Path(symbol_dir)
        self.cache = {}

    def library(self, name):
        if name not in self.cache:
            if name == NAME:
                self.cache[name] = {unquote(s[1]): s for s in project_symbols()}
            else:
                tree = parse((self.symbol_dir / f"{name}.kicad_sym").read_text())
                self.cache[name] = {unquote(s[1]): s for s in find(tree, "symbol")}
        return self.cache[name]

    def flattened(self, lib_id):
        """Symbol node renamed to the lib_id, with any 'extends' parent's graphics and pins merged in."""
        library_name, symbol_name = lib_id.split(":")
        symbols = self.library(library_name)
        node = [item for item in symbols[symbol_name]]
        extends = find(node, "extends")
        if extends:
            parent = symbols[unquote(extends[0][1])]
            parent_name = unquote(parent[1])
            node = [item for item in node if not (isinstance(item, list) and item[0] == "extends")]
            own_keys = {unquote(item[1]) for item in find(node, "property")}
            for item in parent[2:]:
                if isinstance(item, list) and item[0] == "property" and unquote(item[1]) in own_keys:
                    continue
                if isinstance(item, list) and item[0] == "symbol":
                    renamed = [item[0], quoted(unquote(item[1]).replace(parent_name, symbol_name, 1))] + item[2:]
                    node.append(renamed)
                elif isinstance(item, list) and item[0] not in ("property",):
                    if not find(node, item[0]):
                        node.insert(2, item)
                elif isinstance(item, list):
                    node.insert(2, item)
        node[1] = quoted(lib_id)
        return node


def symbol_units(node):
    """unit number -> [(number, x, y, angle, type)] of the pins drawn in that unit (unit 0 = all units)."""
    units = {}
    for sub in find(node, "symbol"):
        match = re.search(r"_(\d+)_(\d+)$", unquote(sub[1]))
        unit = int(match.group(1))
        for item in find(sub, "pin"):
            at = find(item, "at")[0]
            number = unquote(find(item, "number")[0][1])
            units.setdefault(unit, []).append((number, float(at[1]), float(at[2]), int(float(at[3])), item[1]))
        units.setdefault(unit, units.get(unit, []))
    common = units.pop(0, [])
    if not units:
        units[1] = []
    for pins in units.values():
        pins.extend(common)
    return dict(sorted(units.items()))


def symbol_extent(pins):
    if not pins:
        return 2.54, 2.54
    xs = [abs(p[1]) for p in pins]
    ys = [abs(p[2]) for p in pins]
    return max(xs), max(ys)


# ── Placement on the sheet ────────────────────────────────────────────────────────────────────────────
BLOCKS = (
    ("6S input, protection", (20, 30), ["J1", "Q1", "R1", "D1", "D2", "C1", "C2", "F1", "F2", "TP1", "TP5"]),
    ("5 V / 5 A (LM76005): Pi, logic, arm LEDs", (175, 30), ["U1", "L1", "C20", "C21", "C22", "C23", "C24", "C25",
                                                              "C26", "C27", "C28", "C29", "R22", "R23", "C30", "R27", "J2",
                                                              "R26", "F3", "C4", "D3", "D4", "R2", "TP2", "TP11", "D9",
                                                              "TP3"]),
    ("5 V / 2 A (LMR36520): Cube POWER2 backup", (380, 30), ["U2", "L2", "C31", "C32", "C33", "C34", "C35", "C36",
                                                              "C37", "R24", "R25", "C5", "C38", "R3", "R4", "C7", "R5", "D5",
                                                              "R6", "J3", "TP4", "TP6"]),
    ("RP2040 renderer, flash, USB, Pi UART3", (20, 270), ["U5", "U6", "Y1", "R28", "C39", "C40", "U7", "C41", "C42",
                                                          "C43", "C44", "C45", "C46", "C47", "C48", "C49", "C50",
                                                          "C51", "C52", "C53", "J9", "R29", "R30", "R31", "R32", "D7",
                                                          "SW1", "R33", "R34", "D6", "D8", "C54", "C55", "C56", "C57", "C58", "U8", "J4", "R7",
                                                          "R8", "R9", "TP7", "TP8", "TP9", "TP12", "TP13", "TP14"]),
    ("Level shift to 5 V, arm ports", (175, 270), ["U3", "U4", "C8", "C9", "R10", "R11", "R12", "R13", "R14", "R15",
                                                   "R16", "R17", "R18", "R19", "R20", "R21", "J5", "J6", "J7", "J8", "C10", "C11",
                                                   "C12", "C13", "C14", "C15", "C16", "C17"]),
    ("Stack holes", (620, 270), ["H1", "H2", "H3", "H4"]),
)
PWR_FLAGS = ("GND", "VBAT_IN", "+5V_MCU", "VIN_PI", "VIN_BKP", "+5V", "VBUS", "STATUS_VDD")
BLOCK_WIDTH = (150, 195, 180, 150, 420, 80)


def snap(value):
    return round(value / GRID) * GRID


def new_uuid(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "/".join(str(p) for p in parts)))


def label(net, x, y, angle):
    justify = {0: "left", 180: "right", 90: "left", 270: "right"}[angle]
    return ["label", quoted(net), ["at", f"{x:g}", f"{y:g}", str(angle)],
            ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", justify]], ["uuid", quoted(new_uuid(net, x, y))]]


def text_note(text, x, y, size=2.0):
    return ["text", quoted(text), ["exclude_from_sim", "no"], ["at", f"{x:g}", f"{y:g}", "0"],
            ["effects", ["font", ["size", f"{size:g}", f"{size:g}"], ["thickness", "0.3"], ["bold", "yes"]],
             ["justify", "left", "bottom"]], ["uuid", quoted(new_uuid("note", text))]]


def reference_and_value(ref, value, x, y, half_w, half_h, pins):
    """Beside a vertical two-pin part (its net labels run above and below), else above and below the body."""
    vertical = pins and all(angle in (90, 270) for _, _, _, angle, _ in pins) and len(pins) <= 2
    if vertical:
        reference = property_node("Reference", ref, x + 2.54, y - 1.27)
        value_node = property_node("Value", value, x + 2.54, y + 1.27)
        for node in (reference, value_node):
            find(node, "effects")[0].append(["justify", "left"])
        return [reference, value_node]
    return [property_node("Reference", ref, x, y - half_h - 1.6), property_node("Value", value, x, y + half_h + 1.6)]


def symbol_instance(lib_id, ref, value, footprint, unit, x, y, pins, part, extent):
    half_w, half_h = extent
    node = ["symbol", ["lib_id", quoted(lib_id)], ["at", f"{x:g}", f"{y:g}", "0"], ["unit", str(unit)],
            ["exclude_from_sim", "no"], ["in_bom", "yes" if part and part.supplier != "none (PCB pad)" and
                                         part.supplier != "none (PCB hole)" else "no"],
            ["on_board", "yes"], ["dnp", "yes" if part and part.dnp else "no"], ["uuid", quoted(new_uuid(ref, unit))],
            *reference_and_value(ref, value, x, y, half_w, half_h, pins),
            property_node("Footprint", footprint, x, y, hidden=True),
            property_node("Datasheet", "~", x, y, hidden=True)]
    if part:
        for key, field_value in (("LCSC", part.lcsc), ("MPN", part.mpn), ("Manufacturer", part.manufacturer)):
            if field_value:
                node.append(property_node(key, field_value, x, y, hidden=True))
    for number, *_ in pins:
        node.append(["pin", quoted(number), ["uuid", quoted(new_uuid(ref, unit, "pin", number))]])
    node.append(["instances", ["project", quoted(NAME), ["path", quoted("/" + ROOT_UUID), ["reference", quoted(ref)],
                                                           ["unit", str(unit)]]]])
    return node


def build(symbol_dir):
    libraries = Libraries(symbol_dir)
    parts = {part.ref: part for part in design.PARTS}
    lib_symbols = {}
    items = []
    no_connects = []
    for (title, (x0, y0), refs), width in zip(BLOCKS, BLOCK_WIDTH):
        items.append(text_note(title, x0, y0 - 8))
        cursor_x, cursor_y, row_height = x0, y0, 0
        for ref in refs:
            part = parts[ref]
            node = libraries.flattened(part.symbol)
            lib_symbols[part.symbol] = node
            units = symbol_units(node)
            for unit, pins in units.items():
                half_w, half_h = symbol_extent(pins)
                span_w = 2 * half_w + 30
                if cursor_x + span_w > x0 + width:
                    cursor_x, cursor_y, row_height = x0, cursor_y + row_height + 10, 0
                sx, sy = snap(cursor_x + half_w + 13), snap(cursor_y + half_h + 4)
                items.append(symbol_instance(part.symbol, ref, part.value, part.footprint, unit, sx, sy, pins, part,
                                             (half_w, half_h)))
                for number, px, py, angle, _ in pins:
                    cx, cy = sx + px, sy - py
                    net = part.pins.get(number)
                    if net is None:
                        no_connects.append(["no_connect", ["at", f"{cx:g}", f"{cy:g}"],
                                            ["uuid", quoted(new_uuid(ref, number, "nc"))]])
                    else:
                        items.append(label(net, round(cx, 2), round(cy, 2), (angle + 180) % 360))
                cursor_x += span_w
                row_height = max(row_height, 2 * half_h + 22)
    flag = libraries.flattened("power:PWR_FLAG")
    lib_symbols["power:PWR_FLAG"] = flag
    for index, net in enumerate(PWR_FLAGS):
        x, y = snap(620 + index * 18), snap(345)
        node = ["symbol", ["lib_id", quoted("power:PWR_FLAG")], ["at", f"{x:g}", f"{y:g}", "0"], ["unit", "1"],
                ["exclude_from_sim", "no"], ["in_bom", "no"], ["on_board", "no"], ["dnp", "no"],
                ["uuid", quoted(new_uuid("flag", net))],
                property_node("Reference", f"#FLG0{index + 1}", x, y - 5, hidden=True),
                property_node("Value", "PWR_FLAG", x, y - 4),
                property_node("Footprint", "", x, y, hidden=True), property_node("Datasheet", "~", x, y, hidden=True),
                ["pin", quoted("1"), ["uuid", quoted(new_uuid("flag", net, "pin"))]],
                ["instances", ["project", quoted(NAME), ["path", quoted("/" + ROOT_UUID),
                                                         ["reference", quoted(f"#FLG0{index + 1}")], ["unit", "1"]]]]]
        items.append(node)
        items.append(label(net, x, y, 270))
    items.append(text_note("PWR_FLAG: nets fed only through passive parts", 620, 330, 1.5))
    items.append(text_note("Generated by make_schematic.py from design.py - edit those, not this file.", 20, 575, 1.5))

    sheet = ["kicad_sch", ["version", "20250114"], ["generator", quoted("lights_power_board")],
             ["generator_version", quoted("10.0")], ["uuid", quoted(ROOT_UUID)], ["paper", quoted("A1")],
             ["title_block", ["title", quoted(TITLE)], ["date", quoted("2026-12-03")], ["rev", quoted("v1")],
              ["company", quoted("John Ericksen")],
              ["comment", "1", quoted("Arm ProfiLED driver (Pi-commanded renderer) + Pi 5 V + Cube POWER2 backup")]],
             ["lib_symbols"] + list(lib_symbols.values())]
    sheet += items + no_connects
    sheet.append(["sheet_instances", ["path", quoted("/"), ["page", quoted("1")]]])
    (HERE / f"{NAME}.kicad_sch").write_text(dump(sheet) + "\n")


if __name__ == "__main__":
    write_project_library()
    build(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SYMBOLS)
