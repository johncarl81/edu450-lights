"""Mechanical outputs for the lights + power board, in kit coordinates (as D-07's hardware/esc_wiring/):
    lights_power_board_outline.step / .dxf     board outline with the four stack holes (DXF: holes, connector
                                               mating faces and the USB-C as labelled points on layer NOTES)
    stackup.png                                side view of the stack with every Z level
    meshes/*.stl                               the board (KiCad's STEP of the routed board, moved into kit
                                               coordinates) and a stand-in for the RP2040-Zero, for render_stack.py

Run: uv run --no-project --with cadquery --with matplotlib python stack.py [kicad_step]
"""
import sys
from pathlib import Path

import cadquery as cq

import design
from layout import LAYOUT, OPENINGS

HERE = Path(__file__).resolve().parent
MESHES = HERE / "build" / "meshes"


def outline_points():
    return design.board_outline()


def board_solid():
    half = design.HOLE_SPACING / 2
    board = (cq.Workplane("XY", origin=(0, 0, design.BOARD_BOTTOM_Z)).polyline(outline_points()).close()
             .extrude(design.BOARD_THICKNESS))
    holes = (cq.Workplane("XY", origin=(0, 0, design.BOARD_BOTTOM_Z - 1))
             .pushPoints([(sx * half, sy * half) for sx in (-1, 1) for sy in (-1, 1)])
             .circle(design.HOLE_DIAMETER / 2).extrude(design.BOARD_THICKNESS + 2))
    return board.cut(holes)


def write_dxf():
    sketch = cq.Workplane("XY").polyline(outline_points()).close()
    half = design.HOLE_SPACING / 2
    sketch = sketch.pushPoints([(sx * half, sy * half) for sx in (-1, 1) for sy in (-1, 1)]).circle(
        design.HOLE_DIAMETER / 2)
    cq.exporters.export(sketch, str(HERE / "lights_power_board_outline.dxf"), cq.exporters.ExportTypes.DXF)
    # Append labelled points for the connector faces as a plain-text companion (DXF TEXT needs ezdxf).
    lines = ["# Connector mating faces and stack holes, kit coordinates (mm), from layout.py",
             "ref, x, y, faces"]
    for ref, direction in OPENINGS.items():
        x, y, _, side = LAYOUT[ref]
        lines.append(f"{ref}, {x:.2f}, {y:.2f}, {direction} ({side})")
    x, y, _, _ = LAYOUT["J9"]
    lines.append(f"J9 USB-C, {x:.2f}, {design.BOARD_Y[0]:.2f}, (0, -1) (top, at the rear tab notch)")
    for sx in (-1, 1):
        for sy in (-1, 1):
            lines.append(f"hole, {sx * half:.2f}, {sy * half:.2f}, M3 {design.HOLE_DIAMETER} mm")
    (HERE / "lights_power_board_outline_points.csv").write_text("\n".join(lines) + "\n")


def write_meshes(kicad_step):
    MESHES.mkdir(parents=True, exist_ok=True)
    (MESHES / "rp2040_zero.stl").unlink(missing_ok=True)
    if kicad_step is None:
        cq.exporters.export(board_solid(), str(MESHES / "lights_board.stl"), tolerance=0.05, angularTolerance=0.2)
        return
    shape = cq.importers.importStep(str(kicad_step))
    # kicad-cli exports with --user-origin at kit (0, 0): board underside at Z 0, +Y forward already.
    moved = shape.translate((0, 0, design.BOARD_BOTTOM_Z))
    solids = moved.val().Solids()
    thickest = max(solids, key=lambda solid: solid.BoundingBox().xlen * solid.BoundingBox().ylen)
    others = [solid for solid in solids if solid is not thickest]
    cq.exporters.export(cq.Workplane().add(thickest), str(MESHES / "lights_board.stl"), tolerance=0.05,
                        angularTolerance=0.2)
    if others:
        cq.exporters.export(cq.Workplane().add(cq.Compound.makeCompound(others)), str(MESHES / "lights_parts.stl"),
                            tolerance=0.05, angularTolerance=0.2)


def stackup_drawing():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    under_esc = [part for part in design.BOARD_PARTS if LAYOUT.get(part.ref, (0, 0, 0, "top"))[3] == "top"
                 and LAYOUT.get(part.ref, (0, 0, 0, "top"))[1] > design.BOARD_Y[0]]
    tallest_top = max(part.height for part in under_esc)                  # the rear tab sits beside the ESC
    half = design.HOLE_SPACING / 2
    levels = [
        ("bottom plate (40 mm centre hole)", design.PLATE_UNDERSIDE_Z, design.PLATE_TOP_Z, (0.1, 0.1, 0.1),
         [(-30, -20), (20, 30)]),
        ("D-07 mount frame ring", design.PLATE_TOP_Z, design.MOUNT_TOP_Z, (0.1, 0.72, 0.68),
         [(-20.2, -14.2), (14.2, 20.2)]),
        ("insert bosses (Ø14)", design.MOUNT_TOP_Z, design.BOSS_TOP_Z, (0.1, 0.72, 0.68),
         [(-half - 7, -half + 7), (half - 7, half + 7)]),
        ("lights + power board, 6-layer 1.6 (F / GND / In2 / In3 / GND / B)", design.BOARD_BOTTOM_Z, design.BOARD_TOP_Z, (0.1, 0.35, 0.2),
         [(-22.2, 22.2)]),
        (f"M3 x {design.STANDOFF_LENGTH:.0f} M-F standoffs", design.BOARD_TOP_Z, design.BOARD_TOP_Z + design.STANDOFF_LENGTH,
         (0.8, 0.65, 0.3), [(-half - 2.75, -half + 2.75), (half - 2.75, half + 2.75)]),
        ("grommets", design.ESC_BOTTOM_Z - design.GROMMET, design.ESC_BOTTOM_Z, (0.15, 0.15, 0.15),
         [(-half - 3, -half + 3), (half - 3, half + 3)]),
        ("Velox V70A SE (board + parts)", design.ESC_BOTTOM_Z, design.ESC_TOP_Z, (0.25, 0.25, 0.27),
         [(-22.2, 22.2)]),
        ("top plate", design.TOP_PLATE_UNDERSIDE_Z, design.TOP_PLATE_UNDERSIDE_Z + 1.5, (0.1, 0.1, 0.11),
         [(-30, 30)]),
    ]
    figure, axis = plt.subplots(figsize=(12, 7))
    for name, z0, z1, colour, spans in levels:
        for x0, x1 in spans:
            axis.add_patch(Rectangle((x0, z0), x1 - x0, z1 - z0, color=colour, alpha=0.85))
        axis.text(33, (z0 + z1) / 2, f"{name}: Z {z0:.2f} .. {z1:.2f}", va="center", fontsize=9)
    top_parts = design.BOARD_TOP_Z + tallest_top
    axis.add_patch(Rectangle((-20, design.BOARD_TOP_Z), 40, tallest_top, fill=False, ls="--", color="tab:blue"))
    axis.text(-58, top_parts, f"tallest top part under the ESC {tallest_top:.1f} mm\n(arm-port GH sockets, USB-C 3.3 mm)"
              f"\nZ {top_parts:.2f}", fontsize=8, color="tab:blue", va="center")
    gap = design.ESC_BOTTOM_Z - design.ESC_UNDERSIDE_PARTS - top_parts
    axis.annotate("", (0, top_parts), (0, design.ESC_BOTTOM_Z), arrowprops={"arrowstyle": "<->", "color": "red"})
    axis.text(1, (top_parts + design.ESC_BOTTOM_Z) / 2, f"{design.ESC_BOTTOM_Z - top_parts:.1f} mm to ESC underside\n"
              f"({gap:.1f} if the ESC has {design.ESC_UNDERSIDE_PARTS} mm parts below: MEASURE)", color="red",
              fontsize=8)
    window_bottom = design.BOARD_BOTTOM_Z - design.BOTTOM_WINDOW_LIMIT
    axis.add_patch(Rectangle((-14.2, window_bottom), 28.4, design.BOTTOM_WINDOW_LIMIT, fill=False, ls=":",
                             color="purple"))
    axis.text(-58, window_bottom + 2, f"underside parts: up to {design.BOTTOM_WINDOW_LIMIT} mm\nover the frame window "
              f"(L1 4.0, L2 4.5)\n{design.BOTTOM_RING_LIMIT} mm over the ring", fontsize=8, color="purple")
    axis.set_xlim(-60, 95)
    axis.set_ylim(-46, 2)
    axis.set_xlabel("kit X (mm), section through the stack centre")
    axis.set_ylabel("kit Z (mm)")
    axis.set_title("EDU-450 ESC stack: lights + power board under the ESC (D-07 mount)")
    axis.set_aspect(1.6)
    figure.tight_layout()
    figure.savefig(HERE / "stackup.png", dpi=130)


if __name__ == "__main__":
    cq.exporters.export(board_solid(), str(HERE / "lights_power_board_outline.step"))
    write_dxf()
    stackup_drawing()
    write_meshes(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    print("wrote outline STEP/DXF, stackup.png, meshes")
