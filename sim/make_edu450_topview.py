"""Top-view outlines of the EDU-450 from the kit CAD, for render_lights.py's EDU-450 drawing.

  uv run --with cadquery --with shapely sim/make_edu450_topview.py \\
      ../drone_test/hardware/edu450_parts
  # -> sim/edu450_topview.json  (about 3 minutes, mostly loading the 159 MB kit STEP)

Inputs are the per-part kit assembly edu450_kit.step (63 named parts: arm A, joint_top B, ... with A front-right,
B back-right, C back-left, D front-left) and edu450_electronics.step (unnamed; the Here3 puck is found as the
roughly round part, 60-90 mm across, that sits highest).

Each part is tessellated, every triangle projected onto the XY plane, and the triangles unioned into outline
polygons (mm, kit frame: +X right, +Y forward). The JSON lists parts with their kind, quadrant, top height and
polygons, plus the motor centres and the LED lamp axes. Commit the JSON, so rendering needs no CAD.

The kit's LED lamp is a single solid. Its two ProfiLEDs are placed on the lamp's long axis, a quarter of its
length in from each end (root inboard, outer outboard): an estimate, not measured.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import cadquery as cq
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

OUTPUT = Path(__file__).resolve().parent / "edu450_topview.json"
TESSELLATION_MM = 0.4
SIMPLIFY_MM = 0.15
HERE3_SPAN_MM = (60.0, 95.0)
LED_INSET_FRACTION = 0.25


def outline(shape: cq.Shape) -> list[list[list[float]]]:
    vertices, triangles = shape.tessellate(TESSELLATION_MM)
    points = [(vertex.x, vertex.y) for vertex in vertices]
    flat = [Polygon([points[a], points[b], points[c]]) for a, b, c in triangles]
    merged = unary_union([triangle.buffer(0.01) for triangle in flat if triangle.area > 1e-6]).simplify(SIMPLIFY_MM)
    polygons = list(merged.geoms) if isinstance(merged, MultiPolygon) else [merged]
    rings = []
    for polygon in polygons:
        rings.append([[round(x, 2), round(y, 2)] for x, y in polygon.exterior.coords])
        rings += [[[round(x, 2), round(y, 2)] for x, y in hole.coords] for hole in polygon.interiors]
    return rings


def kind_and_quadrant(name: str) -> tuple[str, str | None]:
    words = name.split(" ")
    quadrant = words[1] if len(words) > 1 and words[1] in "ABCD" else None
    return words[0], quadrant


def placed(child: cq.Assembly) -> cq.Shape:
    shape = child.obj if isinstance(child.obj, cq.Shape) else child.obj.val()
    return shape.moved(child.loc)


def main() -> None:
    parser = argparse.ArgumentParser(description="Top-view outlines of the EDU-450 from the kit CAD.")
    parser.add_argument("parts_dir", type=Path, help="drone_test/hardware/edu450_parts")
    args = parser.parse_args()

    kit = cq.Assembly.importStep(str(args.parts_dir / "edu450_kit.step"))
    parts = []
    lamps = {}
    motors = {}
    for name, child in kit.traverse():
        if child.obj is None:
            continue
        shape = placed(child)
        box = shape.BoundingBox()
        kind, quadrant = kind_and_quadrant(name)
        parts.append({"name": name, "kind": kind, "quadrant": quadrant, "z_top": round(box.zmax, 2),
                      "polygons": outline(shape)})
        if kind == "motor":
            motors[quadrant] = [round((box.xmin + box.xmax) / 2, 2), round((box.ymin + box.ymax) / 2, 2)]
        if kind == "led_lamp":
            lamps[quadrant] = box
        print(f"{name}: {len(parts[-1]['polygons'])} rings", flush=True)

    electronics = cq.importers.importStep(str(args.parts_dir / "edu450_electronics.step"))
    candidates = []
    for solid in electronics.solids().vals():
        box = solid.BoundingBox()
        span_x, span_y = box.xmax - box.xmin, box.ymax - box.ymin
        if HERE3_SPAN_MM[0] < span_x < HERE3_SPAN_MM[1] and abs(span_x - span_y) < 5:
            candidates.append((box.zmax, solid))
    if candidates:
        z_top, here3 = max(candidates, key=lambda candidate: candidate[0])
        parts.append({"name": "Here3", "kind": "here3", "quadrant": None, "z_top": round(z_top, 2),
                      "polygons": outline(here3)})

    # LEDs on each lamp's long axis, which points out from the centre along the arm.
    leds = {}
    for quadrant, box in lamps.items():
        centre_x, centre_y = (box.xmin + box.xmax) / 2, (box.ymin + box.ymax) / 2
        radius = math.hypot(centre_x, centre_y)
        unit_x, unit_y = centre_x / radius, centre_y / radius
        half_length = math.hypot(box.xmax - box.xmin, box.ymax - box.ymin) / 2
        offset = half_length * (1 - 2 * LED_INSET_FRACTION)
        leds[quadrant] = [[round(centre_x - unit_x * offset, 2), round(centre_y - unit_y * offset, 2)],
                          [round(centre_x + unit_x * offset, 2), round(centre_y + unit_y * offset, 2)]]

    OUTPUT.write_text(json.dumps({
        "source": "CubePilot EDU-450 kit STEP, split into named parts (drone_test/hardware/edu450_parts)",
        "frame": "mm, +X right, +Y forward, top view; quadrants A front-right, B back-right, C back-left, "
                 "D front-left",
        "motor_centres": motors,
        "led_positions": leds,
        "led_note": "estimated: a quarter of the lamp length in from each end, root inboard",
        "parts": sorted(parts, key=lambda part: part["z_top"]),
    }))
    print(OUTPUT)


if __name__ == "__main__":
    main()
