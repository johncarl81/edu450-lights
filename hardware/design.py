"""EDU-450 lights + power board v1: the single source of truth for parts, footprints, nets, placement and stack.

make_schematic.py, make_pcb.py, make_bom.py and stack.py all read this module, so the KiCad schematic, the PCB and the
BOM cannot drift apart. check_netlist.py compares the netlist KiCad exports from the schematic against nets().

Board jobs (see README.md):
    6S in (wire pads, tapped ahead of the PM02) -> reverse-polarity P-FET -> TVS -> two fuses
        F1 3 A  -> LM76005 5 V / 5 A  -> +5V: Pi 4 (wire pads), RP2040 (via +5V_MCU and its 3.3 V LDO), 74AHCT125s, arm LEDs (sense R + PTC)
        F2 1 A  -> LMR36520 5 V / 2 A -> +5V_CUBE: Cube POWER2 backup, with the 120k/10k battery divider on pin 4
    The outline is the ESC's own 44.4 x 41.0; the regulators sit on the underside over D-07's mount window.
    The on-board RP2040 renders what the Pi's UART3 tells it (no vehicle logic, no fallback) and drives four arm ports
    through 74AHCT125 buffers at 5 V: one shared clock, one data line per arm, so the arms need not be daisy-chained.

Coordinates: board centre = ESC centre = kit (0, 0); +X right, +Y forward, seen from above. mm. Rotations are KiCad's
(degrees counter-clockwise as seen from the top); make_pcb.py maps kit (x, y) to KiCad (x, -y).
"""
from dataclasses import dataclass, field

# ── Board geometry ────────────────────────────────────────────────────────────────────────────────────
BOARD_X = (-22.2, 22.2)                # the ESC's own outline, 44.4 x 41.0 (John, 2026-12-03: a coherent stack)
BOARD_Y = (-20.5, 20.5)
CORNER_CHAMFER = 1.5                   # 45-degree corner cuts
# R5 (John, 2026-12-06: "let's get rid of that tab"): the ESC's own outline and nothing else. Every connector and wire
# pad is on top except J9 (USB-C), which sits under J3 at the rear edge, shell flush with it (the 2026-12-07
# review: 0.3 mm proud would put J9's peg holes inside JLC's 0.2 mm to J3's pins).
# D-07's printed ESC-mount frame needs one relief notch for it: the frame top is 3.0 mm under the board and J9 is
# 3.31 mm tall, so the frame drops by FRAME_NOTCH_DEPTH over FRAME_NOTCH (kit x, y; open past the rear edge), which
# leaves J9 the same 0.5 mm margin as every other part over the ring (BOTTOM_RING_LIMIT + 1.0 = 3.5 mm).
FRAME_NOTCH = ((-8.5, 6.0), (-21.5, -11.5))
FRAME_NOTCH_DEPTH = 1.0


def board_outline():
    """Kit-frame outline polygon, counter-clockwise from the rear-left chamfer."""
    (x0, x1), (y0, y1), c = BOARD_X, BOARD_Y, CORNER_CHAMFER
    return [(x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c), (x1 - c, y1), (x0 + c, y1), (x0, y1 - c),
            (x0, y0 + c)]


def point_in_outline(x, y, slack=0.0):
    """Inside the outline, or within slack of its edge."""
    outline = board_outline()
    inside = False
    for (ax, ay), (bx, by) in zip(outline, outline[1:] + outline[:1]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
    if inside or slack <= 0:
        return inside
    for (ax, ay), (bx, by) in zip(outline, outline[1:] + outline[:1]):
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / ((dx * dx + dy * dy) or 1e-12)))
        if ((x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2) ** 0.5 <= slack:
            return True
    return False
HOLE_SPACING = 30.5
HOLE_DIAMETER = 3.2                    # M3 clearance, unplated
HOLE_KEEPOUT_TOP = 3.6                 # radius round each hole kept free of parts on top: M3 hex standoff + margin
HOLE_KEEPOUT_TOP_HOUSING = 3.5         # edge-connector housings and pads (no courtyard margin): hex corner 3.18 + 0.3
HOLE_KEEPOUT_BOTTOM = 7.3              # D-07 insert boss is 14 mm across under each hole: nothing on the bottom there
BOARD_THICKNESS = 1.6

# ── Stack (kit Z; plate top and the mount from D-07's esc_wiring.py, branch esc-wiring-layout) ────────
PLATE_TOP_Z = -41.7804
MOUNT_TOP_Z = PLATE_TOP_Z + 3.0        # D-07 frame top
BOSS_TOP_Z = MOUNT_TOP_Z + 3.0         # D-07 insert boss top: the lights board sits here, rigid
BOARD_BOTTOM_Z = BOSS_TOP_Z
BOARD_TOP_Z = BOARD_BOTTOM_Z + BOARD_THICKNESS
STANDOFF_LENGTH = 8.0                  # M3 x 8 M-F (John, 2026-12-05; was 15): board top to grommet bottom
GROMMET = 2.0                          # the ESC keeps D-07's soft-mount grommets
ESC_BOTTOM_Z = BOARD_TOP_Z + STANDOFF_LENGTH + GROMMET
ESC_HEIGHT = 6.0
ESC_TOP_Z = ESC_BOTTOM_Z + ESC_HEIGHT
ESC_UNDERSIDE_PARTS = 2.0              # MEASURE: tallest part on the ESC's bottom face
TOP_PLATE_UNDERSIDE_Z = -1.78
COMPONENT_HEIGHT_LIMIT = STANDOFF_LENGTH + GROMMET - ESC_UNDERSIDE_PARTS - 1.0   # 1 mm air under the ESC
PLATE_UNDERSIDE_Z = -43.2804
# Underside: D-07's frame ring (outer 20.2 x 18.5, inner 14.2 x 12.5 half-sizes) is 3 mm below us; inside its window
# the plate has its 40 mm hole, so parts may reach the plate's underside level less 1 mm (the battery mount below).
MOUNT_RING_OUTER = (20.2, 18.5)
MOUNT_WINDOW = (14.2, 12.5)
BOTTOM_RING_LIMIT = MOUNT_TOP_Z - PLATE_TOP_Z - 0.5 + (BOARD_BOTTOM_Z - MOUNT_TOP_Z) - 3.0   # 2.5 mm
BOTTOM_WINDOW_LIMIT = BOARD_BOTTOM_Z - PLATE_UNDERSIDE_Z - 1.0                              # 6.5 mm
BOTTOM_OUTER_LIMIT = BOARD_BOTTOM_Z - PLATE_TOP_Z - 0.5                                     # 5.5 mm
MODULE_UNDER_CLEARANCE = {}           # nothing sits under a raised module any more


@dataclass
class Part:
    ref: str
    value: str
    symbol: str                        # KiCad lib_id; "lights_power_board:..." are this project's own symbols
    footprint: str                     # KiCad lib:footprint; "lights_power_board:..." are this project's own
    pins: dict                         # pad number -> net name; None = no connect
    mpn: str = ""
    manufacturer: str = ""
    lcsc: str = ""                     # only numbers checked against JLC's catalogue (jlcparts snapshot 2026-12-03)
    description: str = ""
    height: float = 0.0                # above the board surface it sits on, mm
    supplier: str = "JLC PCBA"
    unit_price: float = 0.0            # USD at qty 10, JLC snapshot or vendor page; 0 = unknown
    dnp: bool = False                  # pads only, not fitted
    fields: dict = field(default_factory=dict)


ARMS = ("FR", "FL", "BL", "BR")
# Each arm port's physical arm: the board is mounted unturned (only the ESC is turned 180 degrees), so port = arm.
ARM_POSITION = {"J5": "FR", "J6": "FL", "J7": "BL", "J8": "BR"}

# RP2040 GPIO use. LED data on GP26..GP29: consecutive, so one PIO state machine can shift all four arms with
# "out pins, 4" and the shared clock as side-set on GP15. Same assignments as the RP2040-Zero version.
MCU_NETS = {
    "GPIO26": "LED_DAT_FR", "GPIO27": "LED_DAT_FL", "GPIO28": "LED_DAT_BL", "GPIO29": "LED_DAT_BR",
    "GPIO15": "LED_CLK", "GPIO14": "BKP_PG",
    "GPIO0": "MCU_TX", "GPIO1": "MCU_RX",
    "GPIO4": "SPARE_GP4", "GPIO9": "SPARE_GP9", "GPIO8": "SPARE_GP8",     # GP9 not GP5: C44 sits by pin 7
    "GPIO16": "STATUS_DIN",
}
# RP2040 QFN-56 pin numbers (KiCad MCU_RaspberryPi:RP2040, = the datasheet's pinout).
RP2040_GPIO_PINS = {f"GPIO{n}": str(pin) for n, pin in zip(range(0, 8), range(2, 10))}
RP2040_GPIO_PINS.update({f"GPIO{n}": str(pin) for n, pin in zip(range(8, 16), range(11, 19))})
RP2040_GPIO_PINS.update({f"GPIO{n}": str(pin) for n, pin in zip(range(16, 22), range(27, 33))})
RP2040_GPIO_PINS.update({f"GPIO{n}": str(pin) for n, pin in zip(range(22, 30), range(34, 42))})


def rp2040_pins():
    """Per the Raspberry Pi 'Hardware design with RP2040' minimal design: internal core regulator (VREG_VIN from
    3.3 V, VREG_VOUT 1.1 V to DVDD), 12 MHz crystal with 1k series on XOUT, QSPI flash, USB with 27 ohm series."""
    pins = {pin: None for pin in RP2040_GPIO_PINS.values()}
    for gpio, net in MCU_NETS.items():
        pins[RP2040_GPIO_PINS[gpio]] = net
    pins.update({pin: "+3V3" for pin in ("1", "10", "22", "33", "42", "49")})        # IOVDD
    pins.update({"43": "+3V3", "44": "+3V3", "48": "+3V3"})                          # ADC_AVDD, VREG_VIN, USB_VDD
    pins.update({"23": "+1V1", "50": "+1V1", "45": "+1V1"})                           # DVDD, VREG_VOUT
    pins.update({"19": "GND", "57": "GND", "20": "XIN", "21": "XOUT", "24": "SWCLK", "25": "SWDIO", "26": "RUN",
                 "46": "USB_DM", "47": "USB_DP", "51": "QSPI_SD3", "52": "QSPI_SCLK", "53": "QSPI_SD0",
                 "54": "QSPI_SD2", "55": "QSPI_SD1", "56": "QSPI_SS"})
    return pins


# (value, MPN, LCSC, USD at qty 10)
R_10K = ("10k", "0603WAF1002T5E", "C25804", 0.0052)
R_100K = ("100k", "0603WAF1003T5E", "C25803", 0.0031)
R_120K = ("120k", "0603WAF1203T5E", "C25808", 0.0015)  # basic (2026-12-06 basic-part pass; was 91k C23265)
R_82K = ("82k", "0603WAF8202T5E", "C23254", 0.0027)    # basic
R_20K = ("20k", "0603WAF2002T5E", "C4184", 0.0022)     # basic
R_24K = ("24k", "0603WAF2402T5E", "C23352", 0.0024)    # basic (was 24.3k C23348, extended)
R_33 = ("33", "0603WAF330JT5E", "C23140", 0.0025)
R_1K = ("1k", "0603WAF1001T5E", "C21190", 0.0020)
R_10 = ("10", "0603WAF100JT5E", "C22859", 0.0032)
R_24K9 = ("24.9k", "0603WAF2492T5E", "C25962", 0.0017)
R_22 = ("22", "0603WAF220JT5E", "C23345", 0.0015)      # basic; USB full speed is fine with 22 ohm (manager, 2026-12-05)
R_5K1 = ("5.1k", "0603WAF5101T5E", "C23186", 0.0015)
# (value, MPN, manufacturer, LCSC, USD at qty 10, footprint size, height)
C_100N = ("100n", "CC0603KRX7R9BB104", "YAGEO", "C14663", 0.0141, "0603", 0.9)
C_10U = ("10u", "CL21A106KAYNNNE", "Samsung", "C15850", 0.0692, "0805", 1.3)
C_10U_50V = ("10u 50V", "CL31A106KBHNNNE", "Samsung", "C13585", 0.2882, "1206", 1.8)
C_4U7_50V = ("4.7u 50V", "1206B475K500NT", "FH", "C29823", 0.0858, "1206", 1.6)
C_47U_16V = ("47u 16V", "GRM32ER61C476KE15L", "Murata", "C77101", 0.313, "1210", 2.7)
C_22U = ("22u 25V", "CL31A226KAHNNNE", "Samsung", "C12891", 0.1174, "1206", 1.8)
C_47N = ("47n 50V", "CL10B473KB8NNNC", "Samsung", "C1622", 0.0059, "0603", 0.9)
C_220N = ("220n 50V", "TCC0603X7R224K500CT", "CCTC", "C344195", 0.0129, "0603", 0.9)
C_470N = ("470n", "CL10B474KA8NNNC", "Samsung", "C1623", 0.0299, "0603", 0.9)
C_2U2 = ("2.2u", "CL10A225KO8NNNC", "Samsung", "C23630", 0.0182, "0603", 0.9)
C_1U = ("1u 50V", "CL10A105KB8NNNC", "Samsung", "C15849", 0.0152, "0603", 0.9)   # basic; was C1592 16 V (extended)
C_47P = ("47p C0G", "CL10C470JB8NNNC", "Samsung", "C1671", 0.0064, "0603", 0.9)
C_100N_0402 = ("100n", "CL05B104KO5NNNC", "Samsung", "C1525", 0.0013, "0402", 0.55)
C_15P = ("15p C0G", "CL10C150JB8NNNC", "Samsung", "C1644", 0.0111, "0603", 0.9)
C_47P_0402 = ("47p C0G", "0402CG470J500NT", "FH", "C1567", 0.0061, "0402", 0.55)
# Arm-port filter caps that only fit at their connector pin as 0402s (review 2026-12-07 r6 S1/S2).
ARM_FILTER_0402 = ("C10", "C14")
RNP_FOOTPRINT = "Texas_RNP0030B_WQFN-30-1EP_4x6mm_P0.5mm_EP1.8x4.5mm"


def lm76005_pins():
    """WQFN-30 RNP (SNVSBK5A Pin Functions). RT and SS/TRK open: 400 kHz, 6.3 ms soft start. SYNC/MODE to GND:
    PFM at light load. EN tied to VIN. BIAS from VOUT through R27 (TI: 1-10 ohm). NC 19, 27-30 to ground copper for heat; NC 7 and 23 left floating to keep
    VIN-to-ground spacing. PGOOD unused."""
    pins = {str(n): "SW1" for n in (1, 2, 3, 4, 5)}
    pins.update({"6": "BOOT1", "7": None, "8": "VCC1", "9": "BIAS1", "10": None, "11": None, "12": "FB1",
                 "13": "GND", "14": "GND", "15": "GND", "16": None, "17": "GND", "18": "VIN_PI", "19": "GND",
                 "20": "VIN_PI", "21": "VIN_PI", "22": "VIN_PI", "23": None, "24": "GND", "25": "GND", "26": "GND",
                 "27": "GND", "28": "GND", "29": "GND", "30": "GND", "31": "GND"})
    return pins


def resistor(ref, spec, net_a, net_b, description):
    value, mpn, lcsc, price = spec
    return Part(ref, value, "Device:R", "Resistor_SMD:R_0603_1608Metric", {"1": net_a, "2": net_b}, mpn=mpn,
                manufacturer="UNI-ROYAL", lcsc=lcsc, description=description, height=0.5, unit_price=price)


CAPACITOR_FOOTPRINTS = {"0402": "C_0402_1005Metric", "0603": "C_0603_1608Metric", "0805": "C_0805_2012Metric", "1206": "C_1206_3216Metric",
                        "1210": "C_1210_3225Metric"}


def capacitor(ref, spec, net_a, net_b, description):
    value, mpn, manufacturer, lcsc, price, size, height = spec
    return Part(ref, value, "Device:C", f"Capacitor_SMD:{CAPACITOR_FOOTPRINTS[size]}", {"1": net_a, "2": net_b},
                mpn=mpn, manufacturer=manufacturer, lcsc=lcsc, description=description, height=height,
                unit_price=price)


def wire_pads(ref, value, net_1, net_2, description, pitch="3.1"):
    return Part(ref, value, "Connector_Generic:Conn_01x02", f"lights_power_board:WirePads_SMD_2x_P{pitch}",
                {"1": net_1, "2": net_2}, description=description, height=0.0, supplier="none (PCB pads)")


def red_led(ref, net_anode, net_cathode, description):
    return Part(ref, "red", "Device:LED", "LED_SMD:LED_0603_1608Metric", {"1": net_cathode, "2": net_anode},
                mpn="KT-0603R", manufacturer="Hubei KENTO", lcsc="C2286", description=description, height=0.8,
                unit_price=0.0077)


def build_parts():
    parts = [
        # ── 6S input and protection ──
        wire_pads("J1", "6S in", "VBAT_IN", "GND",
                  "6S in at the rear edge, right of J3 (beside the battery and the turned ESC's input): 18 AWG "
                  "pair, pad 1 = + inboard (GND outboard, next to the standoff), through the inline 5 A fuse"),
        Part("Q1", "AO4485", "lights_power_board:PMOS_SO8", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
             {"1": "VBAT", "2": "VBAT", "3": "VBAT", "4": "Q1_GATE", "5": "VBAT_IN", "6": "VBAT_IN",
              "7": "VBAT_IN", "8": "VBAT_IN"},
             mpn="AO4485", manufacturer="AOS", lcsc="C51499",
             description="Reverse-polarity P-FET: -40 V, 15 mOhm at -10 V; body diode starts it, D1 clamps Vgs",
             height=1.75, unit_price=0.3105),
        resistor("R1", R_100K, "Q1_GATE", "GND", "Q1 gate pull-down"),
        Part("D1", "BZT52C12", "Device:D_Zener", "Diode_SMD:D_SOD-123", {"1": "VBAT", "2": "Q1_GATE"},
             mpn="BZT52C12", manufacturer="MDD", lcsc="C173429", description="Q1 Vgs clamp, 12 V", height=1.35,
             unit_price=0.0163),
        Part("D2", "SMBJ26A", "Device:D_Zener", "Diode_SMD:D_SMB", {"1": "VBAT", "2": "GND"},
             mpn="SMBJ26A/TR13", manufacturer="Brightking", lcsc="C309956",
             description="6S TVS, unidirectional: 26 V standoff (> 25.2 V), 28.9 V breakdown, 42.1 V clamp at 14.3 A",
             height=2.45, unit_price=0.0581),
        capacitor("C1", C_10U_50V, "VBAT", "GND", "Input bulk ceramic; D2 clamps hot-plug ringing"),
        capacitor("C2", C_100N, "VBAT", "GND", "Input HF bypass"),
        Part("F1", "3A", "Device:Fuse", "Fuse:Fuse_1206_3216Metric", {"1": "VBAT", "2": "VIN_PI"},
             mpn="BSMD1206C-1300T", manufacturer="BHFUSE", lcsc="C41367225",
             description="Pi/LED branch fuse, 1206, 3 A, 72 V", height=1.0, unit_price=0.0653),
        Part("F2", "1A", "Device:Fuse", "Fuse:Fuse_1206_3216Metric", {"1": "VBAT", "2": "VIN_BKP"},
             mpn="BSMD1206C-1100T", manufacturer="BHFUSE", lcsc="C41367221",
             description="Cube POWER2 branch fuse, 1206, 1 A, 72 V", height=1.0, unit_price=0.0653),

        # ── 5 V / 5 A: LM76005 for the Pi, logic and arm LEDs (TI SNVSBK5A Table 8-1, 400 kHz) ──
        Part("U1", "LM76005", "lights_power_board:LM76005", f"Package_DFN_QFN:{RNP_FOOTPRINT}",
             lm76005_pins(), mpn="LM76005RNPR", manufacturer="TI", lcsc="C2866241",
             description="60 V 5 A synchronous buck, internal compensation; RT/SS open = 400 kHz / 6.3 ms",
             height=0.8, unit_price=3.5602),
        Part("L1", "6.8u", "Device:L", "Inductor_SMD:L_Sunlord_MWSA1004S", {"1": "SW1", "2": "+5V"},
             mpn="MWSA1004S-6R8MT", manufacturer="Sunlord", lcsc="C408485",
             description="6.8 uH, Isat 12 A (TI asks > 8 A), 25 mOhm, 11 x 10 x 4", height=4.0, unit_price=0.2546),
        capacitor("C20", C_10U_50V, "VIN_PI", "GND", "U1 input, X5R 50 V"),
        capacitor("C21", C_10U_50V, "VIN_PI", "GND", "U1 input, X5R 50 V"),
        capacitor("C22", C_47N, "VIN_PI", "GND", "U1 input HF, at the PVIN pins"),
        capacitor("C23", C_470N, "BOOT1", "SW1", "U1 bootstrap (TI: 0.47 uF)"),
        capacitor("C24", C_2U2, "VCC1", "GND", "U1 VCC LDO (TI: 2.2 uF)"),
        capacitor("C25", C_1U, "BIAS1", "GND", "U1 BIAS bypass"),
        resistor("R27", R_10, "+5V", "BIAS1", "U1 BIAS from VOUT (TI: 1-10 ohm against spikes on VOUT)"),
        capacitor("C26", C_47U_16V, "+5V", "GND", "U1 output"),
        capacitor("C27", C_47U_16V, "+5V", "GND", "U1 output"),
        capacitor("C28", C_47U_16V, "+5V", "GND", "U1 output"),
        capacitor("C29", C_47U_16V, "+5V", "GND", "U1 output"),
        resistor("R22", R_82K, "+5V", "FB1", "U1 feedback, top (basic pair; 100k/24k would reach 5.255 V at the high VFB)"),
        resistor("R23", R_20K, "FB1", "GND", "U1 feedback, bottom: 1.006 V x (1 + 82/20) = 5.13 V"),
        capacitor("C30", C_47P, "+5V", "FB1", "U1 feed-forward (TI design example: 47 pF C0G)"),
        wire_pads("J2", "Pi 5V", "+5V", "GND", "Pi 4 supply at the front edge, laid out as J1 (pad 1 = + inboard, GND outboard): "
                  "short 18 AWG pair to both of the Pi's 5 V and GND pins; 4.0 mm pitch against J1's 3.1 so the leads "
                  "can't be swapped by eye", pitch="4.0"),
        Part("D9", "SMF6.0A", "Device:D_Zener", "Diode_SMD:D_SOD-123F", {"1": "+5V", "2": "GND"},
             mpn="SMF6.0A", manufacturer="hongjiacheng", lcsc="C19077499",
             description="Pi 5 V TVS at J2, unidirectional: 6.0 V standoff (above the 5.13 V rail, where a 5.0 V part "
                         "leaks), 10.3 V clamp; JLC preferred extended", height=1.1, unit_price=0.0318),
        Part("R26", "50m", "Device:R", "Resistor_SMD:R_1206_3216Metric", {"1": "+5V", "2": "+5V_LED_SW"},
             mpn="RLM12FTCMR050", manufacturer="TA-I", lcsc="C912768",
             description="LED current measurement: 50 mV per amp between TP2 and TP11", height=0.6,
             unit_price=0.0435),
        Part("F3", "1.5A PTC", "Device:Polyfuse", "Fuse:Fuse_1812_4532Metric",
             {"1": "+5V_LED_SW", "2": "+5V_LED"}, mpn="1812L150/24MR", manufacturer="Littelfuse", lcsc="C142805",
             description="Arm LED rail: hold 1.5 A, trip 3 A, 24 V. Stops a lasting arm-wire short from cooking the "
                         "wiring, but it trips in seconds: until then the LM76005 current-limits and +5V sags, so the "
                         "Pi can still brown out. True isolation needs a current-limit switch (review, 2026-12-06)",
             height=1.8, unit_price=0.0935),
        capacitor("C4", C_10U, "+5V_LED", "GND", "LED rail bypass"),
        Part("D3", "B5819W", "Device:D_Schottky", "Diode_SMD:D_SOD-123", {"1": "+5V_MCU", "2": "+5V"},
             mpn="B5819W SL", manufacturer="CJ", lcsc="C8598",
             description="Stops USB VBUS back-feeding the board while flashing", height=1.35, unit_price=0.0284),
        red_led("D4", "+5V", "D4_K", "+5V present"),
        resistor("R2", R_1K, "D4_K", "GND", "D4 current"),

        # ── 5 V / 2 A: LMR36520FA for the Cube POWER2 backup (TI SNVSBF0C Table 8-1) ──
        Part("U2", "LMR36520FA", "lights_power_board:LMR36520", "Package_SO:TI_SO-PowerPAD-8",
             {"1": "GND", "2": "VIN_BKP", "3": "VIN_BKP", "4": "BKP_PG", "5": "FB2", "6": "VCC2", "7": "BOOT2",
              "8": "SW2", "9": "GND"},
             mpn="LMR36520FADDAR", manufacturer="TI", lcsc="C1858395",
             description="65 V 2 A synchronous buck, fixed 400 kHz, forced PWM; EN tied to VIN", height=1.7,
             unit_price=1.1294),
        Part("L2", "10u", "Device:L", "Inductor_SMD:L_Sunlord_SWPA6045S", {"1": "SW2", "2": "+5V_CUBE"},
             mpn="SWPA6045S100MT", manufacturer="Sunlord", lcsc="C79272",
             description="10 uH, Isat 3.5 A, 48 mOhm, 6 x 6 x 4.5", height=4.5, unit_price=0.084),
        capacitor("C31", C_4U7_50V, "VIN_BKP", "GND", "U2 input (TI: 2 x 4.7 uF)"),
        capacitor("C32", C_4U7_50V, "VIN_BKP", "GND", "U2 input"),
        capacitor("C33", C_220N, "VIN_BKP", "GND", "U2 input HF (TI: 220 nF)"),
        capacitor("C34", C_100N, "BOOT2", "SW2", "U2 bootstrap (TI: 100 nF)"),
        capacitor("C35", C_1U, "VCC2", "GND", "U2 VCC LDO (TI: 1 uF)"),
        capacitor("C36", C_22U, "+5V_CUBE", "GND", "U2 output (TI: 2 x 22 uF)"),
        capacitor("C37", C_22U, "+5V_CUBE", "GND", "U2 output"),
        resistor("R24", R_100K, "+5V_CUBE", "FB2", "U2 feedback, top"),
        resistor("R25", R_24K, "FB2", "GND", "U2 feedback, bottom: 1.0 V x (1 + 100/24) = 5.167 V: keeps the Cube's 4.9 V minimum through the 0-1 A takeover step at the low VFB tolerance, even with 1 % resistors (README Power)"),
        capacitor("C5", C_47U_16V, "+5V_CUBE", "GND", "POWER2 hold-up (Cube: 100-220 uF on pins 1-2, with C38/C36/C37)"),
        capacitor("C38", C_47U_16V, "+5V_CUBE", "GND", "POWER2 hold-up"),
        resistor("R3", R_120K, "VIN_BKP", "CUBE_VSENSE", "POWER2 pin 4 divider, top: 120k/10k = 1/13, 1.94 V at 25.2 V and 3.24 V at the TVS clamp (BATT2_VOLT_MULT 13.0)"),
        resistor("R4", R_10K, "CUBE_VSENSE", "GND", "POWER2 pin 4 divider, bottom"),
        capacitor("C7", C_100N, "CUBE_VSENSE", "GND", "POWER2 pin 4 filter"),
        resistor("R5", R_10K, "BKP_PG", "+3V3", "U2 PG pull-up (open drain) to the RP2040's 3.3 V"),
        red_led("D5", "+5V_CUBE", "D5_K", "+5V_CUBE present"),
        resistor("R6", R_1K, "D5_K", "GND", "D5 current"),
        # Cube POWER2 (R5, John 2026-12-06): a GH6 on top at the rear edge, mouth rearward, J9 under it. The Cube's
        # POWER2 socket is a CLIK-Mate, so the lead is a GH6 to CLIK-Mate 6-pin, pin for pin.
        # Mounting tabs on GND (review 2026-12-07): they sit over J9's GND shell pads, so vias there bond the POWER2
        # return and the USB shell to In1 at the connector.
        Part("J3", "Cube POWER2", "Connector_Generic_MountingPin:Conn_01x06_MountingPin",
             "Connector_JST:JST_GH_SM06B-GHS-TB_1x06-1MP_P1.25mm_Horizontal",
             {"1": "+5V_CUBE", "2": "+5V_CUBE", "3": None, "4": "CUBE_VSENSE", "5": "GND", "6": "GND", "MP": "GND"},
             mpn="SM06B-GHS-TB(LF)(SN)", manufacturer="JST", lcsc="C133065",
             description="Cube POWER2 via a GH6 to CLIK-Mate lead, pin for pin: 1-2 +5 V (2 x 1 A contacts behind "
                         "F2's 1 A), 4 battery sense, 5-6 GND. Top, rear edge, mouth rearward",
             height=4.25, unit_price=0.2612),

        # ── MCU ──
        Part("U5", "RP2040", "MCU_RaspberryPi:RP2040", "Package_DFN_QFN:QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm",
             rp2040_pins(), mpn="RP2040", manufacturer="Raspberry Pi", lcsc="C2040",
             description="Renders what the Pi sends: PIO shifts the four arm data lines, GP15 clock", height=0.9,
             unit_price=1.0876),
        Part("U6", "W25Q16JVUXIQ", "Memory_Flash:W25Q16JVSS", "Package_SON:Winbond_USON-8-1EP_3x2mm_P0.5mm_EP0.2x1.6mm",
             {"1": "QSPI_SS", "2": "QSPI_SD1", "3": "QSPI_SD2", "4": "GND", "5": "QSPI_SD0", "6": "QSPI_SCLK",
              "7": "QSPI_SD3", "8": "+3V3"},
             mpn="W25Q16JVUXIQ", manufacturer="Winbond", lcsc="C2843335",
             description="2 MB QSPI boot flash (the Pico's part); exposed pad left unconnected", height=0.6,
             unit_price=1.6396),
        Part("Y1", "12MHz", "Device:Crystal_GND24", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
             {"1": "XIN", "2": "GND", "3": "XOUT_R", "4": "GND"}, mpn="ABM8-272-T3", manufacturer="Abracon",
             lcsc="C20625731", description="12 MHz, 10 pF load: the RP2040 design guide's crystal", height=0.8,
             unit_price=0.3966),
        resistor("R28", R_1K, "XOUT", "XOUT_R", "Crystal drive limit (RP2040 design guide)"),
        capacitor("C39", C_15P, "XIN", "GND", "Y1 load"),
        capacitor("C40", C_15P, "XOUT_R", "GND", "Y1 load"),
        Part("U7", "XC6206P332MR", "Regulator_Linear:XC6206PxxxMR", "Package_TO_SOT_SMD:SOT-23-3",
             {"1": "GND", "2": "+3V3", "3": "+5V_MCU"}, mpn="XC6206P332MR-G", manufacturer="Torex", lcsc="C5446",
             description="3.3 V / 200 mA LDO for the RP2040, flash and PG pull-up", height=1.1, unit_price=0.1312),
        capacitor("C41", C_1U, "+5V_MCU", "GND", "U7 input"),
        capacitor("C42", C_1U, "+3V3", "GND", "U7 output"),
        capacitor("C43", C_100N, "+3V3", "GND", "IOVDD pin 1"),
        capacitor("C44", C_100N, "+3V3", "GND", "IOVDD pin 10"),
        capacitor("C45", C_100N_0402, "+3V3", "GND", "IOVDD pin 22"),
        capacitor("C46", C_100N, "+3V3", "GND", "IOVDD pin 33"),
        # r6 review S4: nothing fits within 3 mm of VREG_VIN (pin 44), so C47 at pins 42-44 is the 1 uF now.
        capacitor("C47", C_1U, "+3V3", "GND", "IOVDD pin 42 / ADC_AVDD 43 / VREG_VIN 44 (1 uF at the pins)"),
        capacitor("C48", C_100N, "+3V3", "GND", "+3V3 bulk by U6 / R33 (C56 decouples pins 48/49)"),
        capacitor("C49", C_1U, "+3V3", "GND", "+3V3 bulk on the U7 trunk (C47 is VREG_VIN's cap)"),
        capacitor("C50", C_1U, "+1V1", "GND", "VREG_VOUT pin 45"),
        capacitor("C51", C_100N_0402, "+1V1", "GND", "DVDD pin 23"),
        capacitor("C52", C_100N_0402, "+1V1", "GND", "DVDD pin 50"),
        capacitor("C53", C_100N, "+3V3", "GND", "U6 flash, bulk"),
        # r6 review S3: the pins' own decaps, on the shortest copper the area allows.
        capacitor("C56", C_100N_0402, "+3V3", "GND", "IOVDD pin 49 / USB_VDD 48, underside below the pins"),
        capacitor("C57", C_100N_0402, "+3V3", "GND", "U6 VCC pin 8"),
        capacitor("C58", C_100N_0402, "RUN", "GND", "RUN filter at U5 pin 26 (34 mm to TP14)"),
        Part("J9", "USB-C", "Connector:USB_C_Receptacle_USB2.0_16P", "Connector_USB:USB_C_Receptacle_GCT_USB4110",
             {"A1": "GND", "A4": "VBUS", "A5": "USB_CC1", "A6": "USB_DP_C", "A7": "USB_DM_C", "A8": None,
              "A9": "VBUS", "A12": "GND", "B1": "GND", "B4": "VBUS", "B5": "USB_CC2", "B6": "USB_DP_C",
              "B7": "USB_DM_C", "B8": None, "B9": "VBUS", "B12": "GND", "SH": "GND"},
             mpn="USB4110-GF-A", manufacturer="GCT", lcsc="C5143397",
             description="USB-C for flashing, underside under J3, shell flush with the rear edge. All-SMD shell (four 2.2 x 2 mm hold-down pads, no through legs); D-07's frame needs FRAME_NOTCH under it",
             height=3.31, unit_price=1.3988),
        # John 2026-12-07 (r6 ESD call): USB ESD between J9 and the series resistors. Pins 6 and 4 are bonded inside
        # the part to 1 and 3; there is no room for flow-through under J9, so 1/3 sit on short stubs and 4/6 stay open.
        Part("U8", "USBLC6-2SC6", "Power_Protection:USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
             {"1": "USB_DP_C", "2": "GND", "3": "USB_DM_C", "4": None, "5": "VBUS", "6": None},
             mpn="USBLC6-2SC6", manufacturer="STMicroelectronics", lcsc="C7519",
             description="USB D+/D- ESD clamp at J9, underside", height=1.45, unit_price=0.1793),
        resistor("R29", R_22, "USB_DP_C", "USB_DP", "USB D+ series (guide: 27; 22 is a JLC basic part)"),
        resistor("R30", R_22, "USB_DM_C", "USB_DM", "USB D- series (guide: 27; 22 is a JLC basic part)"),
        resistor("R31", R_5K1, "USB_CC1", "GND", "CC1 pull-down: a USB-C source gives 5 V"),
        resistor("R32", R_5K1, "USB_CC2", "GND", "CC2 pull-down"),
        Part("D7", "B5819W", "Device:D_Schottky", "Diode_SMD:D_SOD-123", {"1": "+5V_MCU", "2": "VBUS"},
             mpn="B5819W SL", manufacturer="CJ", lcsc="C8598",
             description="USB VBUS powers the RP2040 alone for flashing; D3 stops it reaching the board's +5 V",
             height=1.35, unit_price=0.0284),
        Part("SW1", "BOOTSEL", "Switch:SW_Push", "Button_Switch_SMD:SW_SPST_TS-1088-xR020",
             {"1": "BOOTSEL", "2": "GND"}, mpn="TS-1088-AR02016", manufacturer="XKB", lcsc="C720477",
             description="Hold while plugging USB in: boots the USB mass-storage loader. Front edge, top: a pin reaches "
                         "it under the ESC. Rarely needed: picotool reboot -u -f enters the loader from software",
             height=2.0,
             unit_price=0.0505),
        resistor("R33", R_1K, "QSPI_SS", "BOOTSEL", "BOOTSEL to flash CS (RP2040 design guide)"),
        resistor("R34", R_10K, "RUN", "+3V3", "RUN pull-up; TP14 pulls it low to reset"),
        Part("D6", "WS2812C-2020", "LED:WS2812B-2020", "LED_SMD:LED_WS2812B-2020_PLCC4_2.0x2.0mm",
             {"1": None, "2": "GND", "3": "STATUS_DIN", "4": "STATUS_VDD"},
             mpn="WS2812C-2020-V6", manufacturer="Worldsemi", lcsc="C55109522",
             description="Status LED (was the module's): GP16, 'board alive' heartbeat", height=0.8,
             unit_price=0.0995),
        Part("D8", "B5819W", "Device:D_Schottky", "Diode_SMD:D_SOD-123", {"1": "STATUS_VDD", "2": "+5V_MCU"},
             mpn="B5819W SL", manufacturer="CJ", lcsc="C8598",
             description="Drops D6's supply to ~4.3 V so 3.3 V data clears its 0.7 VDD input threshold",
             height=1.35, unit_price=0.0284),
        capacitor("C54", C_100N, "STATUS_VDD", "GND", "D6 bypass"),
        capacitor("C55", C_1U, "VBUS", "GND", "USB VBUS bypass at J9"),
        # John 2026-12-07: a GH3 plug after all, on top at the front centre, mouth forward (D-13: 5.7 mm under the
        # ESC; the lead turns right, clear of the ESC's JST-SH harness). Same pin order as the old pads.
        Part("J4", "Pi UART3", "Connector_Generic_MountingPin:Conn_01x03_MountingPin",
             "Connector_JST:JST_GH_SM03B-GHS-TB_1x03-1MP_P1.25mm_Horizontal",
             {"1": "PI_TX", "2": "PI_RX", "3": "GND", "MP": "GND"},
             mpn="SM03B-GHS-TB(LF)(SN)", manufacturer="JST", lcsc="C514175",
             description="Pi UART3, GH3, silk named from the Pi's side: 1 TX = Pi GPIO4 TXD3 (into the board), "
                         "2 RX = Pi GPIO5 RXD3 (from the board), 3 GND. Top, front edge, mouth forward",
             height=4.25, unit_price=0.3417),
        resistor("R7", R_1K, "PI_TX", "MCU_RX", "Series: limits back-feed when one side is unpowered"),
        resistor("R8", R_1K, "MCU_TX", "PI_RX", "Series: limits back-feed when one side is unpowered"),
        resistor("R9", R_10K, "LED_CLK", "GND", "Holds the clock low while the RP2040 boots"),
    ]

    # ── Level shifters: U3 (left) drives FL + BL, U4 (right) drives FR + BR ──
    # Gates 1-2 (pins 1-7) face the rear once U3/U4 are placed at 90 degrees, so they drive the rear arm.
    for ref, (arm_a, arm_b) in (("U3", ("BL", "FL")), ("U4", ("BR", "FR"))):
        parts.append(Part(ref, "74AHCT125", "74xx:74AHCT125", "Package_SO:TSSOP-14_4.4x5mm_P0.65mm",
                          {"1": "GND", "2": "LED_CLK", "3": f"{arm_a}_CLK_B", "4": "GND", "5": f"LED_DAT_{arm_a}",
                           "6": f"{arm_a}_DAT_B", "7": "GND", "8": f"{arm_b}_CLK_B", "9": "LED_CLK", "10": "GND",
                           "11": f"{arm_b}_DAT_B", "12": f"LED_DAT_{arm_b}", "13": "GND", "14": "+5V"},
                          mpn="SN74AHCT125PWR", manufacturer="TI", lcsc="C36365",
                          description="3.3 V in, 5 V out (TTL thresholds), outputs always enabled", height=1.2,
                          unit_price=0.40))
    parts.append(capacitor("C8", C_100N, "+5V", "GND", "U3 bypass"))
    parts.append(capacitor("C9", C_100N, "+5V", "GND", "U4 bypass"))

    # ── Arm ports (bottom side, at the side edges) ──
    connector_refs = {"FR": "J5", "FL": "J6", "BL": "J7", "BR": "J8"}
    resistor_number = 10
    for arm in ARMS:
        parts.append(resistor(f"R{resistor_number}", R_10K, f"LED_DAT_{arm}", "GND",
                              f"{arm} data pull-down: arms stay quiet while the RP2040 boots"))
        parts.append(resistor(f"R{resistor_number + 1}", R_33, f"{arm}_CLK_B", f"{arm}_CLK",
                              f"{arm} clock source termination"))
        parts.append(resistor(f"R{resistor_number + 2}", R_33, f"{arm}_DAT_B", f"{arm}_DAT",
                              f"{arm} data source termination"))
        resistor_number += 3
        # 7-pin GH, pinout from the CubePilot/Hexsoon PDB-40A manual (the EDU-450 kit PDB's LED port, pin 1 at the
        # dot): 1 VCC, 2 CLK_IN, 3 DATA_IN, 4 CLK_OUT, 5 DATA_OUT, 6 NC, 7 GND. Same order here, so a straight 1:1
        # GH 7-pin cable joins board and arm. Each arm is driven on its own, so the chain outputs 4-5 stay open.
        parts.append(Part(connector_refs[arm], f"Arm {arm}", "Connector_Generic_MountingPin:Conn_01x07_MountingPin",
                          "Connector_JST:JST_GH_SM07B-GHS-TB_1x07-1MP_P1.25mm_Horizontal",
                          {"1": "+5V_LED", "2": f"{arm}_CLK", "3": f"{arm}_DAT", "4": None, "5": None, "6": None,
                           "7": "GND", "MP": "GND"},                          # tabs on GND, not floating at the edge
                          mpn="SM07B-GHS-TB(LF)(SN)", manufacturer="JST", lcsc="C495552",
                          description=f"{arm} arm LEDs (PDB-40A LED port order): 1 = +5V, 2 = CLK_IN, 3 = DATA_IN, "
                                      "4 = CLK_OUT (NC), 5 = DATA_OUT (NC), 6 = NC, 7 = GND",
                          height=4.25, unit_price=0.534))
        for offset, line in enumerate(("CLK", "DAT")):
            # Fitted (John 2026-12-07, r6 ESD call): 47 pF at the pin with the 33 ohm series resistor is a 1.6 ns RC,
            # nothing against the 2.5 us bit at the 400 kHz ProfiLED clock, and it takes the edge off hand-plug ESD.
            ref = f"C{10 + 2 * ARMS.index(arm) + offset}"
            parts.append(capacitor(ref, C_47P_0402 if ref in ARM_FILTER_0402 else C_47P, f"{arm}_{line}", "GND",
                                   f"{arm} {line} filter / ESD cap at the arm port (with the 33 ohm series resistor)"))

    # ── Test points and holes ──
    test_points = (("TP1", "VBAT"), ("TP2", "+5V"), ("TP3", "+5V_LED"), ("TP4", "+5V_CUBE"), ("TP5", "GND"),
                   ("TP6", "CUBE_VSENSE"), ("TP7", "SPARE_GP4"), ("TP8", "SPARE_GP9"), ("TP9", "SPARE_GP8"), ("TP12", "SWCLK"), ("TP13", "SWDIO"), ("TP14", "RUN"),
                   ("TP11", "+5V_LED_SW"))
    for ref, net in test_points:
        parts.append(Part(ref, net, "Connector:TestPoint", "TestPoint:TestPoint_Pad_D1.5mm", {"1": net},
                          description="Test pad", supplier="none (PCB pad)"))
    for index in range(4):
        parts.append(Part(f"H{index + 1}", "M3", "Mechanical:MountingHole", "MountingHole:MountingHole_3.2mm_M3",
                          {}, description="30.5 mm stack hole", supplier="none (PCB hole)"))
    return parts


PARTS = build_parts()

# ── Expected maximum current (A) through any single branch of each net, for power_checks.py's net-class audit ──
# Loads: Pi 3 A on J2 (Pi 4 peak), arm LEDs 1.5 A (F3's hold current), Cube backup 2 A (the LMR36520's limit).
# Inputs at the lowest 6S voltage (18 V) and ~90 % efficiency. +5V's 4.5 A total (Pi + LEDs) only flows in the
# hand-drawn trunk from L1 to the output capacitors; POWER_PATHS below checks that copper by max-flow.
CURRENTS = {
    "VBAT_IN": 2.2, "VBAT": 2.2,                 # whole board: 1.5 A (U1) + 0.7 A (U2)
    "VIN_PI": 1.5,                               # 5.13 V x 4.5 A / 0.9 / 18 V
    "SW1": 5.0,                                  # LM76005 switch node: inductor peak at 4.5 A out
    "+5V": 3.0,                                  # the Pi branch (the trunk carries 4.5 A: POWER_PATHS)
    "+5V_LED_SW": 1.5, "+5V_LED": 1.5,           # F3 hold
    "VIN_BKP": 0.7,                              # 5.17 V x 2 A / 0.88 / 18 V
    "SW2": 2.0, "+5V_CUBE": 2.0,
    "VBUS": 0.5, "+5V_MCU": 0.2, "+3V3": 0.15, "+1V1": 0.1, "STATUS_VDD": 0.05,
}

# Source -> loads for the current-capacity path check: (net, source pads, [(load pads, amps), ...]).
POWER_PATHS = (
    ("VBAT_IN", [("J1", "1")], [([("Q1", "5"), ("Q1", "6"), ("Q1", "7"), ("Q1", "8")], 2.2)]),
    ("VBAT", [("Q1", "1"), ("Q1", "2"), ("Q1", "3")], [([("F1", "1")], 1.5), ([("F2", "1")], 0.7)]),
    ("VIN_PI", [("F1", "2")], [([("U1", "20"), ("U1", "21"), ("U1", "22")], 1.5)]),
    ("SW1", [("U1", "1"), ("U1", "2"), ("U1", "3"), ("U1", "4"), ("U1", "5")], [([("L1", "1")], 5.0)]),
    ("+5V", [("L1", "2")], [([("J2", "1")], 3.0), ([("R26", "1")], 1.5)]),
    ("+5V_LED_SW", [("R26", "2")], [([("F3", "1")], 1.5)]),
    ("+5V_LED", [("F3", "2")], [([("J5", "1")], 0.375), ([("J6", "1")], 0.375), ([("J7", "1")], 0.375),
                                ([("J8", "1")], 0.375)]),
    ("VIN_BKP", [("F2", "2")], [([("U2", "2"), ("U2", "3")], 0.7)]),
    ("SW2", [("U2", "8")], [([("L2", "1")], 2.0)]),
    ("+5V_CUBE", [("L2", "2")], [([("J3", "1"), ("J3", "2")], 2.0)]),
)
BOARD_PARTS = [part for part in PARTS if part.footprint]


def nets():
    """Net name -> sorted [(ref, pad)]."""
    result = {}
    for part in PARTS:
        for pad, net in part.pins.items():
            if net is not None:
                result.setdefault(net, []).append((part.ref, pad))
    return {name: sorted(members) for name, members in sorted(result.items())}


def part(ref):
    return next(candidate for candidate in PARTS if candidate.ref == ref)


if __name__ == "__main__":
    for name, members in nets().items():
        print(f"{name:14s} {' '.join(f'{ref}.{pad}' for ref, pad in members)}")
