"""Compare a KiCad netlist (kicad-cli sch export netlist --format kicadsexpr) with design.nets() and footprints.

Run: python3 check_netlist.py lights_power_board.net
Exit 1 on any difference.
"""
import sys

import design
from make_schematic import find, parse, unquote


def netlist_nets(path):
    tree = parse(open(path).read())
    nets = {}
    for net in find(find(tree, "nets")[0], "net"):
        name = unquote(find(net, "name")[0][1]).lstrip("/")
        members = sorted((unquote(find(node, "ref")[0][1]), unquote(find(node, "pin")[0][1]))
                         for node in find(net, "node"))
        if name.startswith("unconnected-") or name.startswith("Net-("):
            continue
        nets[name] = members
    footprints = {unquote(find(comp, "ref")[0][1]): unquote(find(comp, "footprint")[0][1])
                  for comp in find(find(tree, "components")[0], "comp")}
    return nets, footprints


def main(path):
    nets, footprints = netlist_nets(path)
    expected = design.nets()
    problems = []
    for name in sorted(set(expected) | set(nets)):
        if expected.get(name) != nets.get(name):
            problems.append(f"net {name}: design {expected.get(name)} vs netlist {nets.get(name)}")
    board_refs = {part.ref for part in design.BOARD_PARTS}
    for ref in sorted(set(footprints) - board_refs):
        problems.append(f"{ref}: in the netlist but not in design.BOARD_PARTS (would never reach the board)")
    for part in design.BOARD_PARTS:
        if part.ref not in footprints:
            problems.append(f"{part.ref}: in design.BOARD_PARTS but not in the netlist")
        elif footprints[part.ref] != part.footprint:
            problems.append(f"{part.ref}: footprint {footprints.get(part.ref)} vs design {part.footprint}")
    print("\n".join(problems) if problems else f"netlist matches design: {len(nets)} nets, {len(footprints)} parts")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
