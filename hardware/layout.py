"""Placement: ref -> (kit x, kit y, KiCad rotation in degrees or None = from OPENINGS, side).
Kit frame: +X right, +Y forward, seen from above, also for bottom-side parts.

The outline is the ESC's, 44.4 x 41.0, and nothing else (R5, John 2026-12-06); the four stack holes at
(+-15.25, +-15.25) split it into a cross.
    top, centre         U5 RP2040 + flash, crystal, LDO, decoupling
    top, side strips    U3 (left: FL, BL) / U4 (right: FR, BR) level shifters, their series and pull-down resistors
    top, side edges     J5..J8 arm ports facing their arms, 7-pin GH (PDB-40A LED port pinout)
    top, rear edge      J3 Cube POWER2 GH6 (mouth rearward) and J1 6S wire pads; D5/R6 beside them
    top, front edge     J4 Pi UART wire pads, J2 Pi 5 V wire pads (laid out as J1), SW1 BOOTSEL
    bottom, rear edge   J9 USB-C under J3, mouth rearward (needs D-07's FRAME_NOTCH); C7/R4 CUBE_VSENSE beside it
    bottom, window      both regulators: inductors and electrolytics need the depth over D-07's frame window and
                        the plate's 40 mm hole (6.5 mm allowed)
    bottom, ring        protection, dividers, test pads: 2.5 mm over D-07's frame ring, nothing on the boss flats
"""

LAYOUT = {
    # Frozen 2026-12-06 from the routed board (D-11), so re-placing the power stages moves nothing else; the R5
    # connectors and the parts they displaced re-frozen the same evening.
    # Power stages: explicit below (POWER_STAGES).
    "C1": (3.3205, 14.9498, 90.0, "bottom"),
    "C2": (-7.0545, 17.4842, 90.0, "bottom"),
    "C4": (-0.0828, -4.4673, 0.0, "bottom"),
    "C5": (2.1, -9.45, 0.0, "bottom"),
    "C7": (6.6, -18.0, 90.0, "bottom"),
    "C8": (-15.0, 5.24, 90.0, "top"),  # review 2026-12-07; r6 F-S1: 0.41 mm to the U3 toes
    "C9": (11.45, 5.24, 90.0, "top"),  # review 2026-12-07; r6 F-S1: 0.41 mm to the U4 toes
    "C13": (-11.85, 9.23, 90.0, "top"),  # review 2026-12-07
    "C15": (-15.0, -8.88, 270.0, "top"),  # review 2026-12-07
    "C26": (-2.35, 7.8, 0.0, "top"),
    "C27": (2.35, 7.8, 0.0, "top"),
    "C28": (-2.35, 11.2, 0.0, "top"),
    "C29": (2.35, 11.2, 0.0, "top"),
    "C38": (6.5, -9.6, 0.0, "bottom"),
    "C39": (-0.4, 4.0, 90.0, "top"),
    "C40": (7.15, 2.4, 90.0, "top"),
    "C41": (-10.8, -8.8, 90.0, "top"),
    "C42": (-12.4, -8.6, 90.0, "top"),
    "C43": (6.6, -7.5, 0.0, "top"),    # C+ 2026-12-07: 0.6 mm out, opens the x 4.7-5.0 via column
    "C44": (6.6, -2.75, 0.0, "top"),   # C+ 2026-12-07
    "C45": (2.27, -3.23, 270.0, "bottom"),
    "C46": (-6.0, -2.6, 180.0, "top"),
    "C47": (-6.0, -7.0, 180.0, "top"),
    "C48": (6.28, -10.2, 90.0, "top"),
    "C49": (-3.2, -10.2, 90.0, "top"),
    "C50": (-4.8, -10.2, 270.0, "top"),
    "C51": (1.6, -1.4, 0.0, "bottom"),
    "C52": (0.6, -6.2, 0.0, "bottom"),
    "C53": (7.85, -10.2, 90.0, "top"),
    "C54": (-10.5675, 6.075, 90.0, "top"),
    "D1": (-5.51, 14.43, 0.0, "bottom"),
    "D2": (3.9, 10.1, 0.0, "bottom"),
    "D3": (-0.3829, 14.5, 0.0, 'bottom'),
    "D4": (-9.0, 9.6, 0, "top"),   # moved off L1's output via array (2026-12-06)
    "D5": (10.0, -13.4, 90.0, "top"),
    "D6": (-7.2, 2.2, 0.0, "top"),
    "D7": (-8.4657, -14.1657, 90.0, "top"),
    "D8": (-7.2, 5.4, 0.0, "top"),
    "F2": (2.05, 6.0866, 0.0, "bottom"),
    "F3": (-5.4139, -8.724, 90.0, "bottom"),
    "H1": (-15.25, 15.25, 0.0, "top"),
    "H2": (15.25, 15.25, 0.0, "top"),
    "H3": (-15.25, -15.25, 0.0, "top"),
    "H4": (15.25, -15.25, 0.0, "top"),
    "J1": (9.0, -18.25, 0.0, "top"),  # GND outboard, + inboard (John 2026-12-07)
    "J2": (8.4, 18.25, 0.0, "top"),  # GND outboard, + inboard; 4.0 pitch, 0.6 inboard of J1 to clear H2 (John 2026-12-07)
    "J3": (-1.2, -17.45, 0.0, "top"),  # Cube POWER2 GH6, mouth rearward; MP 0.35 mm inside the rear edge
    "J4": (0.0, 17.45, 180.0, "top"),  # Pi UART GH3, mouth forward; MP 0.35 mm inside the front edge (as J3)
    "J5": (19.15, 6.5, 90.0, "top"),
    "J6": (-19.15, 6.5, -90.0, "top"),
    "J7": (-19.15, -6.5, -90.0, "top"),
    "J8": (19.15, -6.5, 90.0, "top"),
    "J9": (-1.2, -16.83, 180.0, "bottom"),  # USB-C under J3, shell flush with the rear edge (review 2026-12-07; FRAME_NOTCH in D-07's frame)
    "Q1": (-3.6, 10.45, 0.0, "bottom"),
    "R1": (-3.9675, 17.2675, 90.0, "bottom"),
    "R2": (-9.0, 11.4, 0, "top"),   # moved off L1's output via array (2026-12-06)
    "R3": (11.4, -7.4, 0, "bottom"),
    "R4": (6.6, -14.8, 90.0, "bottom"),
    "R5": (5.85, -5.15, 90.0, "top"),   # C+ 2026-12-07: stood vertical between C44 and C43
    "R6": (8.26, -13.58, 90.0, "top"),
    "R7": (2.42, 13.98, 0.0, "top"),  # under J4 pin 1 (TX): the GH3 reads G RX TX left to right
    "R8": (-0.82, 13.98, 0.0, "top"),  # under J4 pin 2 (RX)
    "R9": (6.6, -0.3225, 0.0, "top"),   # C+ 2026-12-07
    "R10": (8.9063, 1.2813, 90.0, "top"),
    "R11": (14.075, 4.9313, 0.0, "top"),
    "R12": (14.1, 6.8063, 0.0, "top"),
    "R13": (-8.4937, -2.6687, 90.0, "top"),
    "R14": (-14.38, 8.3, 90.0, "top"),  # review 2026-12-07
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
    "R31": (-8.0745, -18.1474, 90.0, "top"),
    "R32": (-9.7438, -18.139, 90.0, "top"),
    "R33": (3.5333, -12.6292, 0.0, "top"),
    "R34": (-6.0, -0.4, 180.0, "top"),  # C+ 2026-12-07: RUN pull-up beside U5.26
    "SW1": (-8.5, 18.6, 0.0, "top"),  # BOOTSEL at the front edge: a pin reaches it under the ESC
    "TP1": (2.1678, 18.7592, 0.0, "bottom"),
    "TP2": (5.9943, 14.265, 0.0, "bottom"),
    "TP3": (-8.8044, -8.7666, 0.0, "bottom"),
    "TP4": (3.363, -6.4414, 0.0, "bottom"),
    "TP5": (9.0, 5.5, 0.0, "top"),
    "TP6": (6.0343, -6.6343, 0.0, "bottom"),   # 0.2 mm rearward: clear of L2 (review 2026-12-07)
    "TP7": (-3.1708, -4.2067, 0.0, "bottom"),
    "TP8": (9.9, -6.65, 0.0, "top"),     # C+ 2026-12-07: off U5.12; no legal bottom spot
    "TP9": (9.0, 8.5, 0.0, "bottom"),
    "TP11": (-8.8, -10.9, 0.0, "bottom"),  # beside F3.1 and TP3 (+5V_LED, across F3); the old spot over TP2 had no route
    "TP12": (6.25, 5.3875, 0.0, "top"),
    "TP13": (6.1, 8.1375, 0.0, "top"),
    "TP14": (6.66, 16.9, 0.0, "bottom"),
    "U3": (-13.4, 0.0, 90.0, "top"),
    "U4": (13.4, 0.0, 90.0, "top"),
    "U5": (0.0, -3.8, 180.0, "top"),
    # r5f: turned 180 so its pins follow U5 pins 51-56 (QSPI runs on F.Cu without crossings)
    "U6": (3.0, -9.8, 180.0, "top"),
    "U7": (-7.8, -10.0, 0.0, "top"),
    "Y1": (2.6, 3.8, 0.0, "top"),
}

# Power stages re-placed 2026-12-06 after the layout review (TI SNVSBK5A §10, SNVSBF0C §10).
POWER_STAGES = {
    # Review 2026-12-07 S3 (option B): U1's stage 1.6 mm inboard; C20/C21 hug PVIN/PGND west of C22 (TI
    # SNVSBK5A 10.1), F1 below them feeding VIN_PI on B.Cu, just outside H3's bottom keep-out.
    "U1": (-16.3, 0.0, 180, 'bottom'),
    "L1": (-5.84, 2.4, 0, 'bottom'),
    "C22": (-19.25, 0.78, 90, 'bottom'),
    "C20": (-20.85, 1.0, 90, 'bottom'),
    "C21": (-20.85, -3.3, 270, 'bottom'),
    "F1": (-19.7, -7.0, 0, 'bottom'),
    "C23": (-13.35, 0.38, 90, 'bottom'),
    "C24": (-10.35, -3.5, 0, 'bottom'),
    "C25": (-10.35, -5.1, 0, 'bottom'),
    "R27": (-10.35, -6.7, 180, 'bottom'),
    "R23": (-15.9, -5.4, 270, 'bottom'),
    "R22": (-14.3, -5.4, 90, 'bottom'),
    "C30": (-12.7, -5.4, 90, 'bottom'),
    "U2": (16.3, -0.5, 270, 'bottom'),
    "L2": (10.45, -2.0, 180, 'bottom'),        # 0.35 mm off U2: bodies clear (review 2026-12-07)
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
LAYOUT["D9"] = (8.4, 14.2, 0.0, "top")  # Q3 2026-12-07: Pi 5 V TVS just inboard of J2, cathode under its + pad
LAYOUT["C55"] = (-5.64, -13.1, 0.0, "top")  # r6 ESD: U8 took its spot; VBUS bypass beside D7, GND via into J9's GND pins
LAYOUT["C56"] = (-0.98, -6.95, 0.0, "bottom")  # r6 S3: on the pins 48/49 +3V3 via, GND to C52's via; 0.25 mm to C52.1
LAYOUT["C57"] = (1.58, -11.6, 270.0, "top")  # r6 S3: tight under U6.8, GND via in its pad
LAYOUT["C58"] = (-5.61, -4.3, 180.0, "top")  # r6 RUN filter on the RUN via, nearest legal spot to U5.26
LAYOUT["U8"] = (-1.83, -9.98, 90.0, "bottom")  # r6 ESD (John 2026-12-07): USBLC6 between J9 and R29/R30, VBUS up the west side
LAYOUT["C14"] = (-17.3, -4.73, 270.0, "bottom")  # r6 review S1: 0402 under J7.2, via in pad, no stub
LAYOUT["C17"] = (20.53, -8.2, 0.0, "bottom")  # review 2026-12-07: filter cap at its arm port
LAYOUT["C16"] = (14.27, -9.0, 180.0, "top")  # review 2026-12-07: filter cap at its arm port
LAYOUT["C11"] = (15.0, 9.23, 90.0, "top")  # review 2026-12-07: filter cap at its arm port
LAYOUT["C10"] = (13.6, 8.66, 90.0, "top")  # r6 review S2: 0402 off R11.2 on top, out of U2's input loop
LAYOUT["C12"] = (-14.27, 10.75, 0.0, "top")  # review 2026-12-07: filter cap at its arm port

# Decoupling placed straight out from the pin it serves: ref -> (anchor ref, pad, centre distance from the pad, mm).
NEAR = {}

# Small parts placed by make_pcb.py: nearest legal spot to the pads they connect to, on this side.
AUTO = {}                              # the C10-C17 filter caps are in LAYOUT now, at their ports

# Which way each edge connector's mating face points (kit frame); make_pcb.py picks the rotation and checks it.
OPENINGS = {"J3": (0, -1), "J4": (0, 1), "J5": (1, 0), "J8": (1, 0), "J6": (-1, 0), "J7": (-1, 0)}

# Courtyard overlaps accepted on purpose. The GH port courtyards reach 0.28 mm into the buffers' courtyard margins:
# U3/U4 can't move in (the RP2040 block) and the ports can't move out (their 2.7 mm tabs need 0.3 mm to the edge). Copper to copper
# is 0.5 mm and housing to package 1.6 mm, so the margins overlap but no parts do.
COURTYARD_OVERLAP_OK = {frozenset(pair) for pair in (("J5", "U4"), ("J8", "U4"), ("J6", "U3"), ("J7", "U3"),
                                                     ("J5", "J8"), ("J6", "J7"),
                                                     ("J5", "H2"), ("J8", "H4"), ("J6", "H1"), ("J7", "H3"),
                                                     ("C5", "C38"), ("J4", "R7"), ("J4", "R8"), ("TP3", "TP11"),
                                                     # Power stages (TI layouts): parts meant to touch the pins they
                                                     # serve; copper gaps >= 0.16 mm, bodies clear (2026-12-06).
                                                     ("C23", "U1"), ("C23", "L1"), ("C22", "U1"), ("C20", "U1"),
                                                     ("C24", "L1"), ("C45", "L1"), ("L2", "U2"), ("C33", "U2"),
                                                     ("C32", "U2"),
                                                     # U3/U4 bypass caps at pin 14 (review 2026-12-07); r6 F-S1 nudged
                                                     # C8/C9 to 0.41 mm and R7/R8 to 0.30 mm pad gaps, margins still touch
                                                     ("C8", "U3"), ("C9", "U4"),
                                                     # S3: C20/C21 west of C22 on PVIN/PGND; F2 clear of L1's body
                                                     # (1 mm) and pad (0.76 mm), courtyard margins only
                                                     ("C20", "C22"), ("C20", "C21"), ("F2", "L1"),
                                                     # r6 ESD: U8 (USBLC6) between F3 and C5 under J9; its body
                                                     # margin reaches 0.1-0.3 mm into theirs, copper >= 0.6 mm apart
                                                     ("U8", "F3"), ("U8", "C5"),
                                                     # r6 S3: C56 under U5 pins 48/49 beside C52 (pads 0.12 mm,
                                                     # bodies 0.25 mm apart)
                                                     ("C52", "C56"),
                                                     # r6 S3: C57 tight under U6.8 (courtyard margins only)
                                                     ("U6", "C57"))}
# The 7-pin ports (13.2 mm courtyards) at y +-6.5 overlap 0.2 mm across the centreline (margins only); their mounting
# tabs are 0.8 mm apart. Their housings sit 3.5 mm from the standoff centres (hex corner 3.18): the mounting-hole
# courtyards (standoff margin) overlap the port courtyards, not the parts.

# Bottom-side strips kept free of auto-placed parts: route.py drops the U3/U4 GND dogbone vias here (1.55 mm either
# side of each buffer's centreline, under its pin rows). A part here forces a dogbone to detour and walls in the
# buffer's signal pins.
BOTTOM_VIA_STRIPS = [(x0, y0, x1, y1) for x0, x1 in ((-15.7, -11.1), (11.1, 15.7)) for y0, y1 in ((1.1, 2.0), (-2.0, -1.1))]
