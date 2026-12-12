"""Write this project's own footprints into lights_power_board.pretty.

    RP2040_Zero_SMD  Waveshare RP2040-Zero soldered flat: 18.0 x 23.5, two rows of nine castellations at 2.54 on
                     the long edges, rows 17.78 apart (scaled from Waveshare's pinout image), first one 1.59 below
                     the USB edge. MEASURE on a real module before ordering (README, Open items).
    WirePads_SMD_2x  two 2.6 x 4.0 pads, 4.5 mm apart, for 18 AWG wires soldered flat.
    WirePads_SMD_2x_P3.1  J1: two 2.2 x 2.6 pads, 3.1 mm apart, for 18 AWG at a board edge.
    WirePads_SMD_2x_P4.0  J2: the same pads 4.0 mm apart, so the two leads can't be swapped by eye.
    WirePads_SMD_3x_P2.0  J4: three 1.4 x 3.0 pads, 2.0 mm apart, for the Pi's UART lead.

Run: python3 make_footprints.py
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIBRARY = HERE / "lights_power_board.pretty"
PIN_PITCH = 2.54
COURTYARD_MARGIN = 0.5


def text(kind, value, x, y, layer):
    return (f'  (property "{kind}" "{value}" (at {x:.3f} {y:.3f} 0) (layer "{layer}")\n'
            f'    (effects (font (size 1 1) (thickness 0.15))))\n')


def rectangle(x0, y0, x1, y1, layer, width):
    return (f'  (fp_rect (start {x0:.3f} {y0:.3f}) (end {x1:.3f} {y1:.3f}) (stroke (width {width}) (type solid))'
            f' (fill no) (layer "{layer}"))\n')


def line(x0, y0, x1, y1, layer, width):
    return (f'  (fp_line (start {x0:.3f} {y0:.3f}) (end {x1:.3f} {y1:.3f}) (stroke (width {width}) (type solid))'
            f' (layer "{layer}"))\n')


def smd_module(name, description, width, length, pins, pad_size):
    """Castellated module soldered flat: SMD pads under its edge, courtyard round the whole body."""
    half_w, half_l = width / 2, length / 2
    body = (f'(footprint "{name}" (version 20240108) (generator "lights_power_board")\n'
            f'  (layer "F.Cu")\n  (descr "{description}")\n  (attr smd)\n')
    body += text("Reference", "REF**", 0, -half_l - 1.2, "F.SilkS")
    body += text("Value", name, 0, 0, "F.Fab")
    body += rectangle(-half_w, -half_l, half_w, half_l, "F.Fab", 0.1)
    body += rectangle(-half_w, -half_l, half_w, half_l, "User.1", 0.1)
    body += rectangle(-half_w - 0.15, -half_l - 0.15, half_w + 0.15, half_l + 0.15, "F.SilkS", 0.12)
    margin = COURTYARD_MARGIN
    body += rectangle(-half_w - pad_size[0] / 2 - margin, -half_l - margin, half_w + pad_size[0] / 2 + margin,
                      half_l + margin, "F.CrtYd", 0.05)
    body += '  (fp_text user "USB" (at 0 {:.3f} 0) (layer "F.SilkS")\n'.format(-half_l + 1.5)
    body += '    (effects (font (size 0.8 0.8) (thickness 0.12))))\n'
    for number, x, y in pins:
        body += (f'  (pad "{number}" smd roundrect (at {x:.3f} {y:.3f}) (size {pad_size[0]} {pad_size[1]})'
                 f' (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25))\n')
    body += ")\n"
    (LIBRARY / f"{name}.kicad_mod").write_text(body)


def wire_pads():
    """Two SMD pads for 18 AWG wires soldered flat, 4.5 mm apart."""
    body = ('(footprint "WirePads_SMD_2x" (version 20240108) (generator "lights_power_board")\n'
            '  (layer "F.Cu")\n  (descr "Two SMD pads for 18 AWG wires, 4.5 mm pitch")\n  (attr smd)\n')
    body += text("Reference", "REF**", 0, -3.0, "F.SilkS")
    body += text("Value", "WirePads_SMD_2x", 0, 3.0, "F.Fab")
    body += rectangle(-3.95, -2.55, 3.95, 2.55, "F.CrtYd", 0.05)
    for number, x in (("1", -2.25), ("2", 2.25)):
        body += (f'  (pad "{number}" smd roundrect (at {x:.3f} 0) (size 2.6 4.0) (layers "F.Cu" "F.Paste" "F.Mask")'
                 ' (roundrect_rratio 0.15))\n')
    body += line(-2.25 - 1.6, 2.3, -2.25 + 1.6, 2.3, "F.SilkS", 0.12)
    body += ")\n"
    (LIBRARY / "WirePads_SMD_2x.kicad_mod").write_text(body)


def wire_pads_edge():
    """Two SMD pads for 18 AWG wires soldered flat at a board edge, 3.4 mm apart: narrow enough for the front corners
    between the ESC's capacitor and the standoffs."""
    body = ('(footprint "WirePads_SMD_2x_P3.4" (version 20240108) (generator "lights_power_board")\n'
            '  (layer "F.Cu")\n  (descr "Two SMD pads for 18 AWG wires, 3.4 mm pitch, at a board edge")\n'
            '  (attr smd)\n')
    body += text("Reference", "REF**", 0, -2.6, "F.Fab")
    body += text("Value", "WirePads_SMD_2x_P3.4", 0, 2.6, "F.Fab")
    body += rectangle(-3.15, -2.1, 3.15, 2.1, "F.CrtYd", 0.05)
    for number, x in (("1", -1.7), ("2", 1.7)):
        body += (f'  (pad "{number}" smd roundrect (at {x:.3f} 0) (size 2.2 3.5) (layers "F.Cu" "F.Paste" "F.Mask")'
                 ' (roundrect_rratio 0.15))\n')
    body += ")\n"
    (LIBRARY / "WirePads_SMD_2x_P3.4.kicad_mod").write_text(body)


def wire_pads_edge_pitch(pitch, use):
    """Two SMD pads for 18 AWG wires soldered flat, 2.2 x 2.6, at a board edge. J1 is 3.1 mm pitch so the pair
    clears the standoff keep-out at the rear-right; J2 is 4.0 so the Pi's 5 V lead can't be soldered onto J1's
    footprint by eye (Q4, John 2026-12-07)."""
    name = f"WirePads_SMD_2x_P{pitch:.1f}"
    half = pitch / 2
    body = (f'(footprint "{name}" (version 20240108) (generator "lights_power_board")\n'
            f'  (layer "F.Cu")\n  (descr "Two SMD pads for 18 AWG wires, {pitch:.1f} mm pitch, at a board edge ({use})")\n'
            '  (attr smd)\n')
    body += text("Reference", "REF**", 0, -2.4, "F.Fab")
    body += text("Value", name, 0, 2.4, "F.Fab")
    body += rectangle(-half - 1.3, -1.5, half + 1.3, 1.5, "F.CrtYd", 0.05)    # pads + 0.2
    for number, x in (("1", -half), ("2", half)):
        body += (f'  (pad "{number}" smd roundrect (at {x:.3f} 0) (size 2.2 2.6) (layers "F.Cu" "F.Paste" "F.Mask")'
                 ' (roundrect_rratio 0.15))\n')
    body += ")\n"
    (LIBRARY / f"{name}.kicad_mod").write_text(body)


def wire_pads_3x():
    """Three SMD pads for a 22-26 AWG pigtail soldered flat, 2.0 mm apart (J4: the Pi's UART3 lead)."""
    body = ('(footprint "WirePads_SMD_3x_P2.0" (version 20240108) (generator "lights_power_board")\n'
            '  (layer "F.Cu")\n  (descr "Three SMD pads for 22-26 AWG wires, 2.0 mm pitch")\n  (attr smd)\n')
    body += text("Reference", "REF**", 0, -2.6, "F.SilkS")
    body += text("Value", "WirePads_SMD_3x_P2.0", 0, 2.6, "F.Fab")
    body += rectangle(-2.95, -1.95, 2.95, 1.95, "F.CrtYd", 0.05)
    for number, x in (("1", -2.0), ("2", 0.0), ("3", 2.0)):
        body += (f'  (pad "{number}" smd roundrect (at {x:.3f} 0) (size 1.4 3.0) (layers "F.Cu" "F.Paste" "F.Mask")'
                 ' (roundrect_rratio 0.15))\n')
    body += line(-2.7, 1.75, -1.3, 1.75, "F.SilkS", 0.12)
    body += ")\n"
    (LIBRARY / "WirePads_SMD_3x_P2.0.kicad_mod").write_text(body)


def main():
    LIBRARY.mkdir(exist_ok=True)
    wire_pads()
    wire_pads_3x()
    wire_pads_edge()
    wire_pads_edge_pitch(3.1, "J1, 6S in")
    wire_pads_edge_pitch(4.0, "J2, Pi 5 V out")
    width, length = 18.0, 23.5
    first_y = -length / 2 + 1.59
    # Pad centred 0.3 mm inside the module edge, reaching 1.0 mm outside it for the solder fillet.
    pad_size = (2.0, 1.5)
    pad_x = width / 2 - 0.3 + (pad_size[0] / 2 - 0.7)
    pins = [(f"L{index + 1}", -pad_x, first_y + index * PIN_PITCH) for index in range(9)]
    pins += [(f"R{index + 1}", pad_x, first_y + index * PIN_PITCH) for index in range(9)]
    smd_module("RP2040_Zero_SMD", "Waveshare RP2040-Zero soldered flat by its castellations; USB-C at -Y. L: 5V GND "
               "3V3 GP29 GP28 GP27 GP26 GP15 GP14, R: GP0..GP8", width, length, pins, pad_size)


if __name__ == "__main__":
    main()
