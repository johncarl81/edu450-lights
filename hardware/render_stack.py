"""Render the lights + power board under the ESC in the EDU-450 frame, in D-07's style (Blender Workbench).

Context meshes come from D-07's hardware/esc_wiring/esc_wiring.py (branch esc-wiring-layout), run into a scratch
directory; D-07's placeholder lights board is swapped for this board (build/meshes, from stack.py).

Run: blender -b -P render_stack.py -- <d07_stl_dir> <board_mesh_dir> <out_dir>
Writes lights_board_stack_three_quarter.png, lights_board_stack_side.png, lights_board_top_no_esc.png and
lights_board_underside.png.
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ARGUMENTS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
STL_DIR, BOARD_DIR, OUT_DIR = ARGUMENTS[:3]

ORANGE = (0.9, 0.3, 0.1, 1)
CARBON = (0.12, 0.12, 0.13, 1)
PLATE = (0.1, 0.1, 0.11, 1)
PRINTED_NEW = (0.1, 0.72, 0.68, 1)
PRINTED_OLD = (0.93, 0.93, 0.9, 1)
HARDWARE = (0.75, 0.75, 0.78, 1)
STRAND_COLOURS = ((0.85, 0.12, 0.1, 1), (0.95, 0.78, 0.1, 1), (0.15, 0.4, 0.9, 1))
KIT_COLOURS = {"motor": (0.2, 0.2, 0.22, 1), "motor_base": (0.3, 0.3, 0.32, 1), "prop": (0.3, 0.3, 0.32, 1),
               "led_lamp": (0.92, 0.92, 0.92, 1), "arm": CARBON, "landing_leg": CARBON}
ARM_PARTS = ("arm", "joint_top", "joint_bottom", "motor_holder_top", "motor_holder_bottom", "landing_gear_mount",
             "motor", "motor_base", "landing_leg", "prop", "led_lamp")
ARM_ANGLES = {"FR": 45, "FL": 135, "BL": 225, "BR": 315}
COLOURS = {
    "standoffs": (0.8, 0.65, 0.3, 1), "mount": PRINTED_NEW, "clip": PRINTED_NEW, "clip_screws": HARDWARE,
    "ledplug": (0.92, 0.92, 0.88, 1), "ledlead": (0.55, 0.4, 0.25, 1),
    "mt60f": (0.06, 0.06, 0.06, 1), "mt60m": (0.2, 0.2, 0.2, 1),
    "esc_board": (0.1, 0.28, 0.16, 1), "esc_parts": (0.25, 0.25, 0.27, 1), "esc_pads": (0.85, 0.7, 0.3, 1),
    "esc_jst": (0.95, 0.95, 0.92, 1), "capacitor": (0.15, 0.2, 0.55, 1), "grommets": (0.15, 0.15, 0.15, 1),
    "cap_lead": HARDWARE, "pm02": (0.55, 0.1, 0.6, 1), "signal": (0.98, 0.98, 0.98, 1),
    "battery0": (0.04, 0.04, 0.04, 1), "battery1": (0.04, 0.04, 0.04, 1), "battery2": (0.75, 0.08, 0.06, 1),
    "battery3": (0.75, 0.08, 0.06, 1), "chin": PRINTED_OLD, "holder": PRINTED_OLD, "lidar_bracket": PRINTED_OLD,
    "xt90": (0.95, 0.78, 0.1, 1), "plug": (0.95, 0.78, 0.1, 1), "xt90_screws": HARDWARE, "screws": HARDWARE,
    "lidar": (0.32, 0.33, 0.36, 1), "lens": (0.1, 0.2, 0.45, 1), "pack": (0.2, 0.35, 0.75, 1),
    "lead1": (0.75, 0.08, 0.06, 1), "lead3": (0.04, 0.04, 0.04, 1),
}
BOARD_COLOURS = {"lights_board": (0.05, 0.32, 0.55, 1), "lights_parts": (0.3, 0.3, 0.33, 1),
                 "rp2040_zero": (0.08, 0.12, 0.35, 1)}
SKIPPED = ("lights_board", "lights_modules")       # D-07's placeholders


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    shading = scene.display.shading
    shading.light = "STUDIO"
    shading.color_type = "OBJECT"
    shading.show_shadows = True
    shading.show_cavity = True
    shading.cavity_type = "BOTH"
    shading.show_object_outline = True
    scene.display.render_aa = "16"
    scene.world = bpy.data.worlds.new("backdrop")
    scene.world.color = (1, 1, 1)
    scene.view_settings.view_transform = "Standard"


def import_stl(path, colour, name, rotation=0.0):
    if hasattr(bpy.ops.wm, "stl_import"):
        bpy.ops.wm.stl_import(filepath=str(path))
    else:
        bpy.ops.import_mesh.stl(filepath=str(path))
    obj = bpy.context.selected_objects[0]
    obj.name = name
    obj.color = colour
    obj.scale = (0.001, 0.001, 0.001)
    obj.rotation_euler = (0, 0, math.radians(rotation))
    return obj


def colour_for(name):
    if name in COLOURS:
        return COLOURS[name]
    if name.startswith(("phase_", "armlead_")):
        return STRAND_COLOURS[int(name[-1])]
    if name.startswith("cap_lead"):
        return COLOURS["cap_lead"]
    for prefix in (name.rsplit("_", 1)[0], name.split("_")[0]):
        if prefix in COLOURS:
            return COLOURS[prefix]
    return ORANGE


def shot(name, location, target, lens, resolution=(1600, 1000)):
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = resolution
    camera_data = bpy.data.cameras.new(name)
    camera_data.clip_start = 0.005
    camera_data.clip_end = 20
    camera_data.lens = lens
    camera = bpy.data.objects.new(name, camera_data)
    scene.collection.objects.link(camera)
    camera.location = Vector(location) * 0.001
    camera.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    scene.render.filepath = f"{OUT_DIR}/{name}.png"
    bpy.ops.render.render(write_still=True)


def hide(predicate, hidden=True):
    for obj in bpy.data.objects:
        if obj.type == "MESH" and predicate(obj.name):
            obj.hide_render = hidden


def main():
    reset_scene()
    for arm, rotation in ARM_ANGLES.items():
        for name in ARM_PARTS:
            import_stl(f"{STL_DIR}/ctx_{name}.stl", KIT_COLOURS.get(name, ORANGE if arm in ("FR", "FL") else CARBON),
                       f"kit_{name}_{arm}", rotation)
    import_stl(f"{STL_DIR}/ctx_top_plate.stl", PLATE, "kit_top_plate")
    import_stl(f"{STL_DIR}/ctx_bottom_plate.stl", PLATE, "kit_bottom_plate")
    for path in sorted(Path(STL_DIR).glob("ctx_*.stl")):
        name = path.stem[4:]
        if name in ARM_PARTS or name in ("top_plate", "bottom_plate") or name in SKIPPED:
            continue
        import_stl(path, colour_for(name), name)
    for path in sorted(Path(BOARD_DIR).glob("*.stl")):
        import_stl(path, BOARD_COLOURS.get(path.stem, (0.3, 0.3, 0.33, 1)), "board_" + path.stem)

    hide(lambda n: n.startswith(("kit_top_plate", "kit_prop", "pack", "plug", "lead1", "lead3", "battery", "pm02")))
    # Three-quarter from the front right with the FR arm out of the way.
    hide(lambda n: arm_of(n) == "FR")
    shot("lights_board_stack_three_quarter", (190, 150, 70), (0, 0, -27), 45)
    hide(lambda n: arm_of(n) == "FR", hidden=False)
    # Side view from the left with both left arms out of the way: board under the ESC, edge on.
    hide(lambda n: arm_of(n) in ("FL", "BL"))
    shot("lights_board_stack_side", (-200, 0, -24), (0, 0, -26), 60)
    hide(lambda n: arm_of(n) in ("FL", "BL"), hidden=False)
    # Top down with the ESC lifted out: the board, its arm ports and D-07's arm-root LED plugs.
    hide(lambda n: n.startswith(("esc_", "capacitor", "cap_lead", "grommets", "phase_", "signal", "kit_joint_top")))
    shot("lights_board_top_no_esc", (0, 0, 220), (0, 0, -34), 50, (1400, 1400))
    # Underside: the regulators over the mount window.
    hide(lambda n: n.startswith(("kit_bottom_plate", "mount", "kit_landing", "lidar", "lens", "chin", "holder",
                                 "xt90", "screws")))
    shot("lights_board_underside", (40, -60, -190), (0, 0, -36), 50)


def arm_of(name):
    for arm in ARM_ANGLES:
        if name.endswith(arm) or f"_{arm}_" in name:
            return arm
    return None


main()
