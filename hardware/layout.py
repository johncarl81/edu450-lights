"""Placement: ref -> (kit x, kit y, KiCad rotation in degrees or None = from OPENINGS, side).
Kit frame: +X right, +Y forward, seen from above, also for bottom-side parts.

The outline is the ESC's, 44.4 x 41.0; the four stack holes at (+-15.25, +-15.25) split it into a cross.
    top, centre         U5 RP2040 + flash, crystal, LDO, decoupling; J9 USB-C at the rear tab's notch
    top, side strips    U3 (left: FL, BL) / U4 (right: FR, BR) level shifters, their series and pull-down resistors
    top, side edges     J5..J8 arm ports facing their arms, 7-pin GH (PDB-40A LED port pinout)
    top, front          J1 6S and J2 Pi wire pads (the ESC's cap hangs in front of this edge)
    top, rear extension one solid piece (x +-12.6) behind the ESC's outline: J9 USB-C at its edge, SW1 BOOTSEL,
                        J4 Pi UART (vertical GH, beside the ESC), D5/R6
    bottom, rear ext.   J3 Cube POWER2 CLIK-Mate (mouth to the rear) with C7/R4/TP6
    bottom, window      both regulators: inductors and electrolytics need the depth over D-07's frame window and
                        the plate's 40 mm hole (6.5 mm allowed)
    bottom, ring        protection, dividers, test pads: 2.5 mm over D-07's frame ring, nothing on the boss flats
"""

LAYOUT = {
    # Frozen 2026-12-06 from the routed board (D-11), so re-placing the power stages moves nothing else.
    # Power stages: explicit below (POWER_STAGES).
    "C1": (3.3205, 14.9498, 90.0, "bottom"),
    "C2": (-7.0545, 17.4842, 90.0, "bottom"),
    "C4": (-0.0828, -4.4673, 0.0, "bottom"),
    "C5": (2.1, -9.45, 0.0, "bottom"),
    "C7": (6.652, -20.7708, 90.0, "bottom"),
    "C8": (-7.2155, 7.7165, 0.0, "top"),
    "C9": (-5.5839, 11.7665, 90.0, "top"),
    "C13": (-1.45, 16.5656, 0.0, "bottom"),
    "C15": (-2.4625, -9.2781, 90.0, "bottom"),
    "C26": (-2.35, 7.8, 0.0, "top"),
    "C27": (2.35, 7.8, 0.0, "top"),
    "C28": (-2.35, 11.2, 0.0, "top"),
    "C29": (2.35, 11.2, 0.0, "top"),
    "C38": (6.5, -9.6, 0.0, "bottom"),
    "C39": (-0.4, 4.0, 90.0, "top"),
    "C40": (7.15, 2.4, 90.0, "top"),
    "C41": (-10.8, -8.8, 90.0, "top"),
    "C42": (-12.4, -8.6, 90.0, "top"),
    "C43": (6.0, -7.2, 0.0, "top"),
    "C44": (6.0, -3.4, 0.0, "top"),
    "C45": (-0.6, -1.4, 0.0, "bottom"),
    "C46": (-6.0, -2.6, 180.0, "top"),
    "C47": (-6.0, -7.0, 180.0, "top"),
    "C48": (6.0, -10.2, 90.0, "top"),
    "C49": (-3.2, -10.2, 90.0, "top"),
    "C50": (-4.8, -10.2, 90.0, "top"),
    "C51": (1.6, -1.4, 0.0, "bottom"),
    "C52": (0.6, -6.2, 0.0, "bottom"),
    "C53": (7.6, -10.2, 90.0, "top"),
    "C54": (-10.5675, 6.075, 90.0, "top"),
    "D1": (-5.51, 14.43, 0.0, "bottom"),
    "D2": (3.9, 10.1, 0.0, "bottom"),
    "D3": (-0.3829, 14.5, 0.0, 'bottom'),
    "D4": (-9.0, 9.6, 0, "top"),   # moved off L1's output via array (2026-12-06)
    "D5": (11.6, -27.6, 90.0, "top"),
    "D6": (-7.2, 2.2, 0.0, "top"),
    "D7": (-7.9, -13.6, 0.0, "top"),
    "D8": (-7.2, 5.4, 0.0, "top"),
    "F2": (2.05, 6.0866, 0.0, "bottom"),
    "F3": (-5.4139, -10.724, 90.0, "bottom"),
    "H1": (-15.25, 15.25, 0.0, "top"),
    "H2": (15.25, 15.25, 0.0, "top"),
    "H3": (-15.25, -15.25, 0.0, "top"),
    "H4": (15.25, -15.25, 0.0, "top"),
    "J1": (8.5, 18.25, 180.0, "top"),
    "J2": (-8.5, 18.25, 0.0, "top"),
    "J3": (0.0, -24.2, 180.0, "bottom"),
    "J4": (-9.05, -25.4, 90.0, "top"),
    "J5": (19.15, 6.5, 90.0, "top"),
    "J6": (-19.15, 6.5, -90.0, "top"),
    "J7": (-19.15, -6.5, -90.0, "top"),
    "J8": (19.15, -6.5, 90.0, "top"),
    "J9": (0.4, -26.225, 0.0, "top"),
    "Q1": (-3.6, 10.45, 0.0, "bottom"),
    "R1": (-3.9675, 17.2675, 90.0, "bottom"),
    "R2": (-9.0, 11.4, 0, "top"),   # moved off L1's output via array (2026-12-06)
    "R3": (11.4, -7.4, 0, "bottom"),
    "R4": (8.4853, -20.9958, 90.0, "bottom"),
    "R5": (5.9183, -5.1252, 0.0, "top"),
    "R6": (11.6, -24.3, 90.0, "top"),
    "R7": (-1.8312, -16.125, 90.0, "top"),
    "R8": (-0.8312, -13.7, 0.0, "top"),
    "R9": (6.03, -0.3225, 0.0, "top"),
    "R10": (8.9063, 1.2813, 90.0, "top"),
    "R11": (14.075, 4.9313, 0.0, "top"),
    "R12": (14.1, 6.8063, 0.0, "top"),
    "R13": (-8.4937, -2.6687, 90.0, "top"),
    "R14": (-14.375, 5.9313, 90.0, "top"),
    "R15": (-12.6, 5.5563, 90.0, "top"),
    "R16": (-9.0937, -5.2312, 0.0, "top"),
    "R17": (-14.925, -5.6812, 90.0, "top"),
    "R18": (-12.45, -4.8062, 0.0, "top"),
    "R19": (9.3063, -3.6812, 90.0, "top"),
    "R20": (14.275, -4.9312, 0.0, "top"),
    "R21": (14.25, -6.8062, 0.0, "top"),
    "R26": (2.9305, 2.4173, 90.0, "bottom"),
    "R28": (5.55, 2.4, 90.0, "top"),
    "R29": (0.0, -10.2, 90.0, "top"),
    "R30": (-1.6, -10.2, 90.0, "top"),
    "R31": (-1.25, -19.705, 90.0, "top"),
    "R32": (1.75, -19.705, 90.0, "top"),
    "R33": (3.5333, -12.6292, 0.0, "top"),
    "R34": (-5.8841, -4.4818, 0.0, "top"),
    "SW1": (8.9, -24.0, 90.0, "top"),
    "TP1": (2.1678, 18.7592, 0.0, "bottom"),
    "TP2": (5.9943, 14.265, 0.0, "bottom"),
    "TP3": (-1.8244, -12.6756, 0.0, "bottom"),
    "TP4": (5.0943, -12.8487, 0.0, "bottom"),
    "TP5": (9.0, 5.5, 0.0, "top"),
    "TP6": (9.402, -23.9646, 0.0, "bottom"),
    "TP7": (2.1875, -12.65, 0.0, "bottom"),
    "TP9": (2.1875, -15.4, 0.0, "bottom"),
    "TP11": (0.5083, -15.9908, 0.0, "top"),
    "TP12": (6.25, 5.3875, 0.0, "top"),
    "TP13": (6.1, 8.1375, 0.0, "top"),
    "TP14": (-6.5045, -15.1722, 0.0, "bottom"),
    "U3": (-13.4, 0.0, 90.0, "top"),
    "U4": (13.4, 0.0, 90.0, "top"),
    "U5": (0.0, -3.8, 180.0, "top"),
    "U6": (3.0, -9.8, 0.0, "top"),
    "U7": (-7.8, -10.0, 0.0, "top"),
    "Y1": (2.6, 3.8, 0.0, "top"),
}

# Power stages re-placed 2026-12-06 after the layout review (TI SNVSBK5A §10, SNVSBF0C §10).
POWER_STAGES = {
    "U1": (-17.9, 0.0, 180, 'bottom'),
    "L1": (-7.44, 2.4, 0, 'bottom'),
    "C22": (-20.85, 0.78, 90, 'bottom'),
    "C20": (-20.9, -4.83, 270, "bottom"),
    "C21": (-20.9, 6.1, 90, 'bottom'),
    "F1": (-17.0, 5.6, 180, 'bottom'),
    "C23": (-14.95, 0.38, 90, 'bottom'),
    "C24": (-11.95, -3.5, 0, 'bottom'),
    "C25": (-11.95, -5.1, 0, 'bottom'),
    "R27": (-11.95, -6.7, 180, 'bottom'),
    "R23": (-17.5, -5.4, 270, 'bottom'),
    "R22": (-15.9, -5.4, 90, 'bottom'),
    "C30": (-14.3, -5.4, 90, 'bottom'),
    "U2": (16.3, -0.5, 270, 'bottom'),
    "L2": (10.8, -2.0, 180, 'bottom'),
    "C34": (14.7, -6.2, 180, 'bottom'),
    "C35": (17.8, -6.5, 0, 'bottom'),
    "R25": (20.6, -3.3, 0, 'bottom'),
    "R24": (20.6, -4.9, 180, 'bottom'),
    "C33": (15.1, 4.5, 180, 'bottom'),
    "C32": (19.2, 4.55, 0, 'bottom'),
    "C31": (19.3, 6.95, 0, 'bottom'),
    "C36": (9.0, 2.8, 0, 'bottom'),
    "C37": (9.0, 5.2, 0, 'bottom'),
}
LAYOUT.update(POWER_STAGES)

# Decoupling placed straight out from the pin it serves: ref -> (anchor ref, pad, centre distance from the pad, mm).
NEAR = {}

# Small parts placed by make_pcb.py: nearest legal spot to the pads they connect to, on this side.
AUTO = {"C10": "bottom", "C11": "bottom", "C12": "bottom", "C14": "bottom", "C16": "bottom",
        "C17": "bottom", "TP8": "bottom"}

# Which way each edge connector's mating face points (kit frame); make_pcb.py picks the rotation and checks it.
OPENINGS = {"J3": (0, -1), "J5": (1, 0), "J8": (1, 0), "J6": (-1, 0), "J7": (-1, 0)}

# Courtyard overlaps accepted on purpose. The GH port courtyards reach 0.28 mm into the buffers' courtyard margins:
# U3/U4 can't move in (the RP2040 block) and the ports can't move out (their 2.7 mm tabs need 0.3 mm to the edge). Copper to copper
# is 0.5 mm and housing to package 1.6 mm, so the margins overlap but no parts do.
COURTYARD_OVERLAP_OK = {frozenset(pair) for pair in (("J5", "U4"), ("J8", "U4"), ("J6", "U3"), ("J7", "U3"),
                                                     ("J5", "J8"), ("J6", "J7"),
                                                     ("J5", "H2"), ("J8", "H4"), ("J6", "H1"), ("J7", "H3"),
                                                     ("C5", "C38"), ("J4", "J9"), ("J3", "C7"), ("J3", "R4"),
                                                     ("J3", "TP6"), ("J9", "SW1"),
                                                     # Power stages (TI layouts): parts meant to touch the pins they
                                                     # serve; copper gaps >= 0.16 mm, bodies clear (2026-12-06).
                                                     ("C23", "U1"), ("C23", "L1"), ("C22", "U1"), ("C20", "U1"),
                                                     ("C24", "L1"), ("C45", "L1"), ("L2", "U2"), ("C33", "U2"),
                                                     ("C32", "U2"))}
# The 7-pin ports (13.2 mm courtyards) at y +-6.5 overlap 0.2 mm across the centreline (margins only); their mounting
# tabs are 0.8 mm apart. Their housings sit 3.5 mm from the standoff centres (hex corner 3.18): the mounting-hole
# courtyards (standoff margin) overlap the port courtyards, not the parts.

# Bottom-side strips kept free of auto-placed parts: route.py drops the U3/U4 GND dogbone vias here (1.55 mm either
# side of each buffer's centreline, under its pin rows). A part here forces a dogbone to detour and walls in the
# buffer's signal pins.
BOTTOM_VIA_STRIPS = [(x0, y0, x1, y1) for x0, x1 in ((-15.7, -11.1), (11.1, 15.7)) for y0, y1 in ((1.1, 2.0), (-2.0, -1.1))]
