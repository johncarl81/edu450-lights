# R5 lights + power board: independent electrical and EMI/grounding review

Reviewed 2026-12-06: `lights-board/hardware/lights_power_board/build/r5_work.kicad_pcb`. The placement is final. 53
connections are unrouted and the stitch pass has not run. The checks below ran on copies in `/tmp/r5-review-elec/`.
They were KiCad 10 DRC, a zone refill, per-layer fragment and coverage analysis, and `stitch_ground.py` plus
`emi_checks.py` run on a **scratch copy**. The project files were not modified.

Coordinates are KiCad board mm. The board centre is (100, 100), y grows toward the rear edge (J1/J3/J9 at y ≈ 118)
and the front edge is y ≈ 80. Kit y = 100 − KiCad y.

The datasheets checked were TI SNVSBK5A (LM76005) and SNVSBF0C (LMR36520), fetched from ti.com. The U1 and U2 pin
maps in `design.py` match them: RT and SS open, SYNC/MODE to GND, EN to VIN, NC 7/23 floating, PGOOD open, and on
the LMR36520 pin 1 PGND, 2 VIN, 3 EN, 8 SW. The ERC/netlist side looks right. The problems are in the layout.

Stack-up assumption: the board file has no stack-up defined. JLC's default 4-layer 1.6 mm stack (JLC04161H-7628) is:

| From | To | Dielectric |
|---|---|---|
| F.Cu | In1 | 0.21 mm prepreg |
| In1 | In2 | 1.065 mm core |
| In2 | B.Cu | 0.21 mm prepreg |

Inner copper is 0.5 oz. So **In1 is the image plane for F.Cu only. Bottom-side parts couple most tightly to In2.**

---

## BLOCKER

### B1. J2 (Pi 5 V) silkscreen polarity is reversed against the copper

- **Location:** J2 at (109.0, 81.75), rotation 0.
  - Pad 1 = `+5V` at **x 107.45**.
  - Pad 2 = `GND` at **x 110.55**.
- **Silk:** "−" at x 107.45 and "+" at x 110.55 (make_pcb.py lines 691–692).
  - So the "+" mark sits on the GND pad, and "−" sits on +5 V.
- **The intent says otherwise.** layout.py line 66 and README both say J2 "pad 1 (+) outboard at x +10.55, laid out
  as J1". J1 has rotation 180, so its pad 1 really is at 110.55. J2 has rotation 0, so its pad 1 is at 107.45.
- **Consequence:** wiring J2 by the silk puts −5 V on the Pi's 5 V pins. README itself warns that this bypasses the
  Pi's input protection. The Pi is likely destroyed.
- **Fix:** set J2's rotation to 180°. Pad 1 (+5 V) then lands at 110.55 under the "+" silk and matches the README.
  Re-check the silk against the pads in the final Gerbers.

### B2. In2 signals run under U1's switch node and through the noisy side of the plane

TI SNVSBK5A §10.1.3: "PGND, PVIN and SW traces must be constrained to one side of the ground plane; the other side
… use for sensitive routes".

**Where the converters sit.** Both converters are on **B.Cu**. That puts In2, 0.21 mm away, on their noisy side.
In1 is 1.3 mm away behind In2.

**What runs under them:**

| Area on B.Cu | Area | In2 GND under it | In2 nets under it |
|---|---|---|---|
| SW1 copper (U1 pins 1–5 → L1.1) | 21.8 mm² | 67 % | `+5V_LED`, `FL_CLK_B` |
| L1 footprint | | 67 % | `+5V`, `+5V_LED`, `+5V_MCU`, `FL_CLK_B`, `LED_CLK` |
| U1 input-loop strip (x 78.5–84.5, y 92–106.5) | | 57 % | `VIN_PI`, `+5V`, `+5V_LED`, `LED_CLK`, `BL_CLK` |

- **SW1 copper:** the In2 tracks under it are `FL_CLK_B` (87.1,94.4)→(90.3,97.1) and `+5V_LED` (86.1,96.5)→(82.9,102.0).
- **FB node:** `BL_CLK` on In2 crosses directly under the FB1 trace at (84.3, 104.6), 0.21 mm from it.
  `LED_CLK` runs under the R22/R23/C30 divider at y 104.6–106.4.
- **Why it matters:**
  - Both `FL_CLK_B` and `+5V_LED` leave the board on about 250 mm arm cables. The 25 V, few-ns SW1 edge
    couples straight into an off-board antenna and into the LED data.
  - The input loop and SW node also lose their nearest image plane.
- **The existing checker misses this.** `emi_checks.py` check 4 scores the hot loops against In1 only, where they
  pass at 92–100 %. It never looks at In2.
- **Fix, before the autorouter runs** (otherwise it will route the same way):
  - Add In2 rule areas that forbid tracks (but allow vias and the GND pour) over:
    - U1, C20–C25, L1 and the SW1 copper: about x 78–99, y 92–107.
    - U2, C31–C35, L2 and the SW2 copper: about x 107–122, y 92–108.
    - The FB1/FB2 dividers.
  - Move `+5V_LED`, `LED_CLK`, `BL_CLK` and `FL_CLK_B` out of those areas.
  - Extend `emi_checks.py` check 4 to require ≥ 95 % In2 GND under the SW nodes and input loops.

---

## SHOULD-FIX

### S1. The 6S input has to cross the whole board: J1 is at the rear, the protection is at the front

- **Where the parts are:**
  - J1 `VBAT_IN` is at (110.55, 118.25).
  - Q1 drain pads 5–8 are at (98.88, 87.6–91.5).
  - D2 TVS (101.75, 89.9), C1, C2, D1, R1 and TP1 are all within y 81–92.
- **`VBAT_IN` is still unrouted** (4 of the 53 open items). It needs about **31 mm** of battery-direct, unfused-on-board
  copper through the densest area:
  - J3, J9 USB, R29/R30 D±, R7/R8, U6 flash and U5.
- **On an outer layer** it would cut the F.Cu or B.Cu pour in two (it is already split in two halves; see Grounding).
- **On In2** it needs about 1.6 mm width for 2.2 A in 0.5 oz copper. It would also sit on the bottom regulators'
  reference layer.
- **The TVS sits about 31 mm of trace from the connector.** A hot-plug transient travels the whole run before
  anything clamps it.
- **Fix, preferred:** move Q1, D2, C1 and C2 (and D1/R1) next to J1, at the rear right.
  - On the top side between J3 and H4, x 104–112, y 110–117, after moving D5/R6/TP11/R33. Q1 is 1.75 mm tall and D2
    2.45 mm, both fine on the top.
  - Then run the protected `VBAT` toward F1/F2 instead.
- **Fix, otherwise:** route `VBAT_IN` on In2.
  - ≥ 1.6 mm wide.
  - Down the right half (x ≈ 105–108), outside the B2 keep-outs.
  - GND stitching vias on both sides every ≤ 3 mm.
  - ≥ 0.5 mm from USB/CC/VBUS and RP2040 nets. The Battery class allows 0.15 mm; raise it to 0.3 mm where there is
    room.

### S2. U3/U4 (74AHCT125) bypass caps are 9 and 19 mm from their VCC pins

| Part | Pin | Bypass cap | Distance |
|---|---|---|---|
| U3 | pin 14 (84.65, 97.14) | C8 (92.78, 92.28) | 8.8 mm |
| U4 | pin 14 (111.45, 97.14) | C9 (94.42, 88.23) | **19 mm**, on the opposite half of the board |

- Each buffer drives 4 outputs, through 33 Ω, into 250 mm cables at the same time. The edge current spikes have no
  local reservoir, so they ring on +5V and GND.
- **Fix:** put C8 and C9 within 2 mm of pin 14. Each U3/U4 GND dogbone via should sit beside its cap.

### S3. U1 (LM76005) input capacitors and thermal vias against TI guidance

TI asks for 10–22 µF plus 47 nF "right next to PVIN/PGND", with grounds tied to PGND on a local top-side plane.

- **C22 (47 nF) is good:** it is beside pins 21/22 and 24/25.
- **C20 (79.1, 103.4) faces the wrong way.** Its GND end (79.1, 106.31) points away from PGND pins 24–26 (y 97.5–98.5).
  The bulk loop therefore closes through a via at (80.0, 106.3) and the planes, about 8 mm round.
- **C21 is not effectively in the loop.** It connects to the pins only through `VIN_PI` vias (81.12, 91.02) and
  (78.77, 102.09) and a 10 mm In2 run along the board edge.
- **Thermal vias:** U1's EP has **4** vias, at x 82.1, y 98.5–101.5. TI's minimum is 4 × 4.
  - ORDER.md says 8; that is wrong.
  - At the 4.1 A budget, U1 loses about 1.5 W.
- **Fix:**
  - Place C20 and C21 as a pair hugging pins 18–22, GND pads toward pins 24–26.
  - Join them with a solid B.Cu GND copper shape to the PGND pins and EP.
  - Feed `VIN_PI` on B.Cu from F1.
  - Grow the EP via array to ≥ 10 (2 × 5 at 0.9 mm).

### S4. The left board edge has no ground fence exactly where the U1 input loop is

After a simulated stitch pass (scratch copy), the longest unfenced edge stretch is **16.8 mm**, at x 77.8,
y 91.4–108.1. The other gaps are ≤ 4.8 mm.

**Why the left edge is blocked:**

- C20, C21 and C22 have pads reaching x 78.5, inside the 0.8 mm fence inset.
- `VIN_PI` runs on In2 at **x 78.77**, 0.6 mm from the edge, from y 92.5 to 102.1. That is input-ripple current right
  at the edge, where nothing can fence it.

**Fix:** with S3:

- Move U1 and its caps about 1.5 mm inboard (or turn U1 so PVIN faces inward).
- Move `VIN_PI` off the edge.
- Re-run the stitch pass. Target: no fence gap over 5 mm next to either converter.

### S5. Every GND pad connects to the pours through 0.5 mm thermal spokes

- Only U1, U5 and U6 pads have a solid zone connection.
- These all hang on 2–4 spokes of 0.5 mm:
  - J1.2 (6S return), J2.2 (Pi 3 A return), J3.5/J3.6 (Cube 2 A return).
  - Input/output caps C20–C22, C26–C29, C31–C33, C36–C38, C5.
  - D2.
- That adds resistance and, worse, inductance into the hot loops and connector returns.
- **Fix:** add a `.kicad_dru` rule with `zone_connection solid` for GND pads of those refs.
  - Keep thermals only where hand-soldering matters: J1, J2 and J4 wire pads can stay solid too on a 4-layer board
    with an iron ≥ 60 W, but JLC assembles the rest.

### S6. Connector ground bonding is thin, worst at J3 (Cube POWER2)

Nearest GND vias today:

| Pad | Current | Nearest GND via | GND vias within 2 mm |
|---|---|---|---|
| J3.5 / J3.6 | 2 A | **4.7–5.3 mm** | 0 |
| J2.2 | 3 A | 1.5 mm | 1 |
| J4.3 | | 3.0 mm | 0 |
| J1.2 | | | 2 |
| J5–J8 pin 7 | | | 2–3 (fine) |

- **J3 is hard to fix by vias alone.** J9 (USB-C) is directly under J3 on B.Cu, so there is almost no room for vias
  at its GND pins.
- **The J3 and J5–J8 mounting tabs ("MP") have no net.** They are floating copper slabs at the board edge.
- **Fix:**
  - Put J3's MP pads on GND. J3.MP at (103.78, 118.8) sits right over J9's GND shell pad at (103.91, 117.45), and
    (93.83, 118.8) over (93.69, 117.45). Drop 2–3 GND vias through each pair. That bonds the J3 return and the USB
    shell to In1 at the connector.
  - Also put J5–J8 MP pads on GND, with a via each.
  - Give J2.2 ≥ 4 vias (3 A) and J1.2 ≥ 3.

### S7. J1/J2 wire pads: 0.9 mm gap, identical footprints, mis-wiring consequences

- **The gap:** both use 2.2 mm pads at 3.1 mm pitch, so **0.9 mm copper-to-copper**.
  - With 18 AWG silicone hand-soldered, one stray strand shorts J1. That is a dead short of the pack, stopped only by
    the off-board 5 A blade fuse. Q1/F1 are downstream.
- **The footprints are identical**, at the same x on opposite edges. If the 6S lead lands on J2:
  - 25 V hits +5V. That kills U3/U4 (7 V absolute maximum), the RP2040 side through D3/U7, the LED arms and the Pi.
  - C26–C29 are 16 V parts.
- **Fix:**
  - Widen the pad pitch to ≥ 5 mm, or stagger the pads, so the gap is ≥ 2.5 mm.
  - Make J2 physically different (another pitch or 3 pads).
  - Add a 5 V TVS on +5V at J2, for example SMBJ5.0A. It also covers Pi hot-plug and the LM76005 load-dump
    overshoot, and a 6S mis-wire then blows the lead fuse instead of the electronics.

### S8. The LED arm lines have no ESD protection, and two of the DNP filter caps are far from their connectors

**The caps:** the C10–C17 pads are meant "at every connector", but:

| Cap | Net | Distance to its connector |
|---|---|---|
| C10, C16 | | 3–4 mm |
| C11 | | 4.7 mm |
| C17 | | 6.7 mm |
| C12 | FL_CLK | 7.2 mm |
| C14 | BL_CLK | 8.0 mm |
| C15 | BL_DAT | **15.6 mm** from J7 |
| C13 | FL_DAT | **17.5 mm** from J6, at (97.8, 83.4) |

- The router has dragged `FL_DAT` to C13: **26 mm** of copper on a net whose direct path R15→J6.3 is about 5 mm.
  That is a 20 mm detour of an off-board line across the board.
- A filter cap that far away doesn't filter at the connector.

**Protection:**

- The 74AHCT125 outputs (2 kV HBM) are the only thing on lines that are plugged by hand. Those lines also run
  250 mm beside the motor phase wires.

**Fix:**

- Put C10–C17 within 2 mm of the J5–J8 pins 2/3 and re-route `FL_DAT` and `BL_DAT` short.
- Add a low-capacitance ESD array per port pair at the connectors, or at least fit C10–C17 (47–100 pF) as standard.
- Put `+5V_LED` through a TVS once near F3.

### S9. The crystal and QSPI routing is far longer than the placement needs

| Net | Routed length | Path | Placement distance |
|---|---|---|---|
| `XIN` | **15.2 mm**, F.Cu | U5.20 (100.6, 100.36) → Y1.1 (101.5, 97.05) / C39 (99.6, 96.8) | about 4 mm |
| `QSPI_SD0` | **19 mm** over F/B/In2, with 3 layer changes | U5.53 (101.4, 107.24) → U6.5 (104.42, 110.55) | about 4.5 mm |

- **XIN:** the extra length adds stray capacitance and pickup on the most sensitive node on the board, directly under
  the ESC. That is a startup-margin risk.
- **QSPI_SD0:** the other QSPI lines are 3–7 mm, so SD0 adds skew at the 62.5 MHz+ flash clock.
- `QSPI_SD2` and `QSPI_SD3` are still unrouted.
- **Fix:**
  - Route `XIN`/`XOUT` ≤ 5 mm on F.Cu, with a GND guard and no other signal between U5 and Y1.
  - Route all 6 QSPI nets on F.Cu over unbroken In1, ≤ 6 mm each. Rip up the current `QSPI_SD0`.

### S10. Long high-impedance or off-board nets on the top layer face the ESC

These are still unrouted:

| Net | From | To | Length |
|---|---|---|---|
| `BOOTSEL` | SW1 (89.3, 81.4, front edge) | R33 (104.4, 112.6, rear) | about 34 mm |
| `PI_TX` / `PI_RX` | J4 (front) | R7/R8 at (95.5–100.3, 112.6–113.4) | about 31 mm each |
| `RUN` | U5.26 | TP14 (106.7, 83.1) | about 20 mm |

- **Why it matters:**
  - Each one cuts the outer pours if it is routed on F.Cu or B.Cu.
  - On F.Cu it faces the ESC 10 mm above.
  - `RUN` with only 10 kΩ is a reset-glitch candidate.
  - The UART series resistors sit at the far end, so 31 mm of trace hangs on the off-board wires.
- **Fix:**
  - Move R7/R8 next to J4.
  - Route these four nets on In2, outside the B2 keep-outs. There they sit between the In1 and B.Cu GND, shielded
    from the ESC.
  - Put TP14 next to U5 (or add 100 nF on `RUN` near pin 26).
  - Consider moving SW1 nearer U6/R33. README's Status section still says BOOTSEL is "at the rear edge beside the
    USB-C", which is wrong.

### S11. USB-C: no ESD, no VBUS capacitor

- The CC pull-downs are right: separate 5.1 kΩ on CC1 (R31) and CC2 (R32).
- 22 Ω series resistors are fine at full speed.
- The shell goes straight to GND through 4 pads (fine for a flashing port, and see S6).
- **What's missing:**
  - Nothing protects D±, CC or VBUS at a connector that hangs 0.3 mm past the frame edge and gets handled.
  - VBUS has no local capacitor before D7.
- **Fix:**
  - A 2-line USB ESD part (for example USBLC6-2SC6 or TPD2E2U06) between J9 and R29/R30.
  - 1–4.7 µF on VBUS at J9.

### S12. Check where the board's ground ties to the battery (system ground loop)

The board's GND reaches the battery negative through J1. It also reaches it through J3 → Cube POWER2 GND → Cube →
POWER1 → PM02, and through J2 → Pi → (USB/serial to the Cube).

- **If the PM02 senses current with a low-side shunt,** or the J1 negative is tapped at a different point from the
  ESC return, part of the Cube's and Pi's return current flows through this board's ground and the GH6 pins 5–6.
  The board's draw also bypasses the current sensor.
- **Fix:** tap J1's negative at the same node as the PM02's battery negative, on the battery side of any shunt.
  Confirm the PM02 sense topology before flight.

---

## NIT

- **RP2040 decoupling distances:**
  - C48 (labelled "IOVDD 49 / USB_VDD 48") is at (106.0, 110.2), about 7 mm from pins 48/49. The nearest cap to those
    pins is 4.6 mm away.
  - C50 (VREG_VOUT) is 4.8 mm from pin 45.
  - U7's C41 and C42 are about 4 mm from its pins.
  - Move each within 2 mm.
- **D6 WS2812C threshold:**
  - D3 and D8 give STATUS_VDD ≈ 4.5 V, so VIH = 0.7 × 4.5 ≈ 3.15 V against a 3.3 V RP2040 output.
  - About 0.1 V margin. Acceptable for a status LED; a second series diode would add margin.
- **In1 antipad cluster:** the 3 × 3 `+5V` via array at L1.2 (≈ 97, 97.6) merges into a 2.5 mm hole in In1. It is
  harmless now; keep signals on F.Cu from crossing it.
- **No stack-up in the board file.** Set JLC04161H-7628 in Board Setup so the DRC, impedance and clearance tools
  match the fab.
- **J9 VBUS pads:** the two VBUS pad pairs (A4/B9, A9/B4) are still unjoined (open items). Join them with ≥ 0.4 mm.
- **USB series resistors:** 22 Ω against the guide's 27 Ω is fine at full speed.
- **Documentation drift:**
  - ORDER.md: "U1 EP ×8 vias" (the board has 4).
  - README: J2 "+ outboard" (false, B1).
  - README: BOOTSEL "rear edge" (it is at the front).
- **Divider resistor voltage:** R3 (120 kΩ, `VIN_BKP` → `CUBE_VSENSE`) sees the full 6S and the TVS clamp. The 0603
  50 V rating covers the 42 V clamp; no change.

---

## Grounding: measured state

Measured on the refilled board as it stands, before the stitch pass:

| Layer | GND fill (of 1816 mm²) | Fragments | Fragments with < 2 GND vias |
|---|---|---|---|
| F.Cu | 52.2 % | 18 | 13 (5 with 0) |
| In1.Cu | 91.1 %, one piece, 53 antipads, no slots | 1 | — |
| In2.Cu | 78.1 % (signal layer + GND pour) | 5 | 2 small |
| B.Cu | 58.4 % | 7 | 4 |

- **Vias:** 162 GND vias, 0.5/0.3 mm. Only **4** of them lie within 1.5 mm of the edge, and the longest unfenced edge
  run is 139 mm.
- **Stitching density:** the farthest point from a GND via is 6.2 mm, at the J4 front centre (98.8, 80).
- **F.Cu is split into two big halves,** front (544 mm², 77 vias) and rear (433 mm², 54 vias). The cut runs across
  the full width through the U3–U5–U4 band at y ≈ 98–106. The halves join only through In1, which is acceptable
  because In1 sits 0.21 mm under F.Cu.

**Simulated stitch pass** (`stitch_ground.py` on a scratch copy of the current, still-unrouted board):

- It adds 8 bonding vias and 67 fence vias (237 GND vias in all).
- It leaves 13 fragments unpoured.
- F.Cu: 51.7 % in 8 fragments. B.Cu: 58.2 % in 4 fragments. All have ≥ 2 vias.
- Edge fence: 71 vias; longest gap **16.8 mm**, at the left edge (S4).
- `emi_checks.py` then fails one check: a B.Cu point is 5.08 mm from a via, at kit (−0.15, 13.7).
- **Run the real pass after routing.** Routing the 53 open connections will cut the outer pours further.

**What the pending routing and stitching must achieve:**

1. **In2:** keep tracks out from under the converters (B2), so In2 GND sits ≥ 95 % under SW1, SW2 and both input
   loops.
2. **Long nets:** keep `VBAT_IN`, `BOOTSEL`, `PI_TX`, `PI_RX`, `RUN` and `+5V_CUBE` (L2 → J3) from splitting the outer
   pours. Put them on In2 outside the keep-outs, or move parts (S1, S10).
3. **Fence:** a GND via every ≤ 3 mm along the edges, with no gap over 5 mm. The left edge needs S3/S4 first.
4. **Connectors:** GND vias at every connector ground, J3/J9 through the MP/shell pads (S6). Solid zone connections
   on power-ground pads (S5).
5. **Stitching:** a GND via within ≤ 3 mm of every outer-pour point in the logic area. The current limit is 5 mm.
   That is adequate below about 500 MHz, but the RP2040 and crystal area deserves denser stitching.

## Grounding verdict re: Brian's comment

> "Make sure your Gerbers show a bonded ground plane on the top and bottom layer to minimize EMI/RFI."

**Short answer:** yes, the outer pours can be bonded, but they can't be whole planes on this board, and they matter
less than the inner-layer issues.

- **The outer pours can be bonded:** the stitch pass leaves every F.Cu and B.Cu fragment with ≥ 2 vias into In1,
  and the Gerbers will show via-stitched pours on both faces.
- **They cannot be "planes":** every part on the board is on those two layers, so coverage tops out at about 52 %
  (top) and 58 % (bottom), in several pieces.
- **On a 4-layer board, Brian's goal is met by the inner planes, not the outer pours:**
  - **In1 is already the right kind of plane:** solid, 91 %, one piece, no slots. It is the image plane for
    everything on F.Cu (the RP2040, crystal, buffers, and the top face toward the ESC).
- **What actually limits EMI/RFI here:**
  1. In2 traces under the bottom-side switch node and input loops (B2). In2, not In1, is their adjacent plane.
  2. The unfenced left edge right at U1's input loop (S4).
  3. Weak bonding at J3/J9 and floating connector tabs (S6).
  4. Thermal-spoke grounds in the power loops (S5).
  5. Unprotected, unfiltered off-board LED lines (S8).
- **Fix those, then run the stitch pass after routing,** and the board meets the spirit of Brian's comment.
- **Nothing in the placement makes it impossible.** S1 (6S across the board) and S3/S4 (U1 at the edge) are the two
  placement moves I'd make before routing.

## EMI coupling from the ESC (10 mm above the board top, about 5.5 mm above the tallest part)

- **Capacitive coupling is small.** Plate-to-plate capacitance over the 1800 mm² overlap is about 1.6 pF. A 25 V/20 ns
  ESC edge injects about 2 mA, which the top GND pour absorbs if it is bonded densely. So stitch densely and fence the
  edges.
- **Magnetic coupling stays small while every top-layer signal has unbroken In1 under it** (0.21 mm loop height).
  Don't route F.Cu signals across In1 antipad clusters.
- **The real entry path is the cables:** the arm leads beside the phase wires and the J1 lead. Hence S8 (filter and
  ESD at the connectors) and S12 (ground tie point).
- **Keep high-impedance nets off F.Cu** under the ESC (S9, S10).

## Manager decisions during routing (2026-12-07, D-11)

- **QSPI lengths accepted as routed:** QSPI_SS 8.2 mm (U5.56 → around C43 → U6.1; the shortest legal path
  once C43.1 sits east of the pin), SD1 6.85 mm, SD2 6.23 mm, all over the 6 mm guideline. That's harmless at
  RP2040 flash clocks (default SCK ≤ 66 MHz; the 2.2 mm excess is about 15 ps).
- **+3V3 spine on In2 under U5 kept.** Freerouting tied C45's via (2.5, -2.9), U5.48/49 and the C46 side with
  0.3 mm +3V3 on In2 inside U5's outline. Removing it leaves U5.33/C46 with no legal route. In1 under U5 must still
  be one piece before fab.
