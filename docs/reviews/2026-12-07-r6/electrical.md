# R6 lights + power board (6-layer): independent electrical review

Board: `build/final/lights_power_board.kicad_pcb` (sha256 aaeae5a7…). Reviewed 2026-12-07 on a copy in /tmp/r6rev,
using KiCad 10.0.8 (flatpak) python and kicad-cli. The design files were not modified.

Coordinates are KiCad board mm: centre (100, 100), front edge y 79.5, rear edge y 120.5. Kit = (x − 100, 100 − y).

**What was run (independently of power_checks.py and emi_checks.py):**

- **DRC with schematic parity:** 0 unconnected, 0 real net conflicts. The 199 parity "conflicts" are only the `/`
  prefix.
- **DC current solve:** a resistive model of each power net, built from the real track, via and pad geometry: ρ = 1.72e-8,
  1 oz outer, 15.2 µm inner, 18 µm barrel. It gives per-segment current and IPC-2221 external-curve temperature rise.
- **Copper path lengths:** pad-to-pad, by Dijkstra over the same graph.
- **Dead-copper and stub search.**
- **Coupling check:** same-layer and In2↔In3 broadside.
- **GND fill coverage per layer, and the edge fence.**

## Verdict: **FIX FIRST**

Nothing found makes the board dead or unsafe at the stated loads. Power copper, vias, connector pinouts, silk polarity,
converter loops and FB routing check out, and the r5 blockers are closed. Two routing defects put off-board LED clock
lines into the wrong places (S1, S2), and the RP2040's QSPI-side supply decoupling is weak (S3, S4). All four are cheap
copper/placement edits. Fix them, re-run the gates, then order.

There are no BLOCKERs.

---

## SHOULD

### S1. BL_CLK has a 68 mm stub to the DNP cap C14

- **Location:** J7.2 (82.7, 104.0) → R17.2 is 2.2 mm of copper. The rest of the 70.8 mm net (F 37 mm, In2 25 mm,
  B 8.6 mm, 5 vias) runs to C14.1 (90.28, 100.26).
- **The route:** it goes up past J6 and on In2 to the front centre at about (97.5, 88.8), near Q1. Then it comes back
  through (93.9, 99.5) to C14.
- **Evidence:** copper path J7.2 → C14.1 = 68.1 mm.
- **Effect:**
  - With C14 unfitted, the arm-clock output (5 V edges, 33 Ω source) carries a 68 mm open antenna across the board.
    That is about 7 pF of extra load.
  - It couples into RUN on In3 (1.2 mm broadside) and passes close to the FB1 divider.
  - If C14 is ever fitted, it filters nothing at the connector.
- **Fix:** delete the stub from R17.2 onward. Either drop C14 or re-place it within 2 mm of J7.2, as C10–C13 and C15–C17
  should be.

### S2. FR_CLK has a 30 mm stub to C10 that runs through U2's input hot loop and under U2

- **The route:** from via (120.04, 90.83) on B.Cu, 0.15 mm wide:
  - (118.8, 92.1) → (117.72, 96.6);
  - along **y 98.9 from x 117.4 to 115.27**: under the LMR36520 body, about 0.22 mm from the pin-row pads and the EP;
  - then **up x 115.13 from y 98.8 to 94.7**: between C33.2's GND track (x ≈ 114.5) and C33.1 / U2.2–3 VIN
    (x 115.67–115.87);
  - ending at C10.1 (116.0, 93.8).
- **Evidence:** copper path J5.2 → C10.1 = 32.9 mm, against 2.6 mm J5.2 → R11.2.
- **Effect:**
  - An off-board clock line sits inside the C33 → VIN → PGND → C33 high-di/dt loop, on the same layer.
  - The track also cuts the B-pour between C33.2 and U2.1, so that return depends on one thin GND track.
- **Fix:** delete this stub. Re-place C10 at J5.2 on top. Re-pour B so that C33.2 meets U2.1 / EP with solid copper.
- **Add a check:** flag non-GND, non-loop nets on B.Cu inside the U1/U2 hot-loop polygons. emi_checks only looks at the
  inner layers, which is why it reports 96–100 % here.

### S3. RP2040 IOVDD pin 49 / USB_VDD pin 48 and the flash have no close decoupling

Copper path from each pin to its nearest decap:

| Pin | Nearest decap (copper) | Its intended cap |
|---|---|---|
| U5.49 (99.8, 107.24) | 7.6 mm, C46 | C48: **27.7 mm** of copper (not "4 mm on the same trunk") |
| U5.48 | 7.0 mm | |
| U6.8 flash VCC (101.58, 110.55) | 8.4 mm, C48 | C53: 10.0 mm |

- Pin 49 is the IOVDD pin next to the QSPI bank, pins 51–56. So the QSPI drivers and the flash both switch through about
  7–10 mm (≈ 5–7 nH) of 0.3 mm trace.
- **Fix:** add a 100 nF 0402 on B under U5, at pins 48/49, with via-in-pad as done for C45/C51/C52. B under U5 around
  (99.0, 106.5) is free of parts besides C52. Also add a 100 nF 0402 at U6.8 with a GND via-in-pad; south of U6 at
  y ≈ 111.3, x ≈ 101.0. If no spot works, move C53 into the space, not R33.

### S4. VREG_VIN / VREG_VOUT caps are a long way off by copper, and the RP2040 ground has three vias

- **U5.44 VREG_VIN:** its 1 µF C49 is 24.8 mm of copper away. It sits on the U7 trunk; only C47's 100 nF is close, at
  3.3 mm.
- **U5.45 VREG_VOUT:** C50 (1 µF) is 4.6 mm away; C52 is at 2.4 mm.
- **RP2040 ground:** the RP2040's only GND path is the EP, pad 57 (TESTEN pin 19 lands on it too). The F fragment that
  holds the EP (20.6 mm²) has **3 GND vias**: one in the EP at (101.6, 104.5), and (102.5, 102.0), (101.8, 106.2) in
  the ring. RPi's reference designs use a via array.
- **Fix:**
  - Put 4–6 more 0.3 mm via-in-pad GND vias in the EP. They are filled anyway (via_in_pad.txt).
  - Move C49 (or add a 1 µF 0402) so it lands on pin 44 by ≤ 3 mm of copper.

### S5. +5V_LED_SW / VBAT / +5V_CUBE run long on 0.5 oz inner copper at the limit

Solver currents, with ΔT from the IPC-2221 external curve (the IPC-2152 plane-adjacent figure is lower):

| Net | Copper | Current | ΔT | Drop |
|---|---|---|---|---|
| VBAT | In2 0.8 mm, 28 mm long, (93.1, 93.4) → (93.1, 108.3) → (79.7, 108.3) | 1.5 A | 20 °C | 62 mV |
| +5V_LED_SW | In2 0.8 mm, 12 mm; B 0.4 mm neck (102.93, 95.8) → (98.35, 95.2) | 1.5 A | 16–20 °C | |
| +5V_CUBE | In2 1.04 mm, (107.76, 108.3) → (110.5, 113.2) | 2 A | 25 °C | |

- These pass power_checks only because it treats inner and outer copper alike and solves by max-flow, not by real
  current sharing.
- **Not a failure at the real loads:** the LED budget is ≤ 1 A, and the Cube only draws on POWER2 when POWER1 fails.
- **But:** the board sits under the ESC, and F3's hold current derates to about 1.1 A at 50 °C.
- **Fix, where there is room:** widen VBAT and +5V_CUBE on In2 to ≥ 1.5 mm. Confirm that the LED firmware limit stays
  well under F3's derated hold.

### S6. Off-board lines have no ESD protection (C10–C17 DNP, no USB ESD)

- The GH ports carry 74AHCT125 outputs (2 kV HBM) to hand-plugged, 250 mm leads beside the motor phases.
- USB D±/CC go straight to the RP2040 through 22 Ω.
- DNP is acceptable for a first build only if the leads are plugged with care. It is the most likely field failure.
- **Fix:** fit C10–C17 at 47–100 pF once they sit at the connectors (S1/S2). On the next spin, add a low-C array per
  port pair, and a USBLC6-2 at J9.

---

## NOTE

1. **Edge fence.**
   - With a 1.5 mm band, the longest gap is **31.8 mm**, not 27. It runs from the left edge at y 96.6 round the
     front-left chamfer to x 93.4 on the front edge (J6 / H1 corner). The others are 13.5 mm at the rear (x 88.6–102.1,
     J3/J9) and 10.5 mm at the front (x 93.4–103.9, J4).
   - Counting vias within 3 mm of the edge, the worst gap is 5.8 mm. That is adequate for this board's edge rates.
   - No change needed. Report it as "≤ 6 mm within 3 mm of the edge".
2. **The stackup puts In2 and In3 0.116 mm apart and 0.55 mm from In1/In4.** In2 is mostly power traces, so In3
   signals often reference a power trace, not GND.
   - Largest broadside overlaps: BOOTSEL under VBAT_IN 5.9 mm, MCU_TX under +5V_LED_SW 5.1 mm, MCU_RX under VBAT_IN
     5.0 mm.
   - All are low-speed or static, so this is acceptable. Keep In2 pour where it is and route In3 orthogonal to In2
     power.
3. **Plane coverage is fine.**
   - In1/In4 are each one piece.
   - Under U5: 79–82 % (antipads only). Under U1: 100 %. Under U2: 97 %. Under L1: 81 %. Under U6 and Y1: 100 %.
   - No In2/In3 track runs under SW1, SW2, FB1 or FB2 (r5 B2 closed).
4. **Crystal.**
   - XIN is 3.5 / 3.8 mm (good).
   - XOUT is 14.1 mm via B, with 3.5 mm alongside SPARE_GP9 on B.
   - SWCLK runs 3.8 mm within 0.35 mm of XIN on F (idle in flight).
   - Shorten XOUT if S3 reshuffles the area. C39/C40 15 pF suits the ABM8 10 pF load with about 2–3 pF stray.
5. **QSPI:** SS 6.5 mm (+2.6 mm R33 branch), SCLK 2.9, SD0 1.6, SD1 6.9, SD2 6.2, SD3 3.7 mm. This is fine at the
   RP2040 boot clock. U6 EP unconnected is permitted.
6. **USB:**
   - D+ 2.6 + 3.9/4.4 mm; D− 1.9 + 2.1/2.4 mm. The mismatch is irrelevant at full speed.
   - The A/B rows are joined.
   - CC1/CC2 have separate 5.1 k pull-downs (R31/R32), which is correct.
   - C55 1 µF on VBUS is 4.8 mm from J9.
7. **RUN:** 34 mm to TP14 at the front edge, with only R34 10 k and no cap. Estimated broadside pickup is about 0.2 V,
   well above the reset threshold, but a 100 nF at U5.26 costs nothing.
8. **J1 pad gap is still 0.9 mm** (3.1 mm pitch, 2.2 mm pads) on the unfused 6S input.
   - J2 is now 4.0 mm pitch (1.8 mm gap), and D9 SMF6.0A on +5V is present.
   - Silk is correct on both: "+" left of pad 1, "−" right of the GND pad, GND outboard, matching the README.
9. **Connectors.**
   - **J4:** 1 PI_TX (101.25), 2 PI_RX (100.0), 3 GND (98.75), pin-1 dot at (102.3, 84.7). Silk reads "G RX TX" left to
     right, matching. R7/R8 now sit at J4.
   - **J3:** 1–2 +5V_CUBE, 3 NC, 4 VSENSE, 5–6 GND, MP on GND. This is the Cube POWER2 order. Set BATT2_MONITOR to
     voltage-only, or the floating CURRENT pin reads noise.
   - **J5–J8 to arms:** FR/FL/BL/BR. Silk labels and placement match.
   - **J5–J8 pinout:** pin 1 +5V_LED, 2 CLK, 3 DAT, 7 GND. This follows the PDB-40A order quoted in design.py; I could
     not verify that source.
10. **Footprints and polarity.**
    - J9 is the stock USB4110 footprint; the pad order is correct.
    - D2, D9, D1, D3, D7 and D8: cathode on pad 1 as intended.
    - Q1 AO4485: S 1–3, G 4, D 5–8, drains to the battery. That is correct for reverse-polarity protection; the body
      diode conducts forward.
    - U7 XC6206: 1 VSS, 2 VOUT, 3 VIN, correct.
    - U3/U4: OE pins 1/4/10/13 to GND, correct.
11. **Q1:** at 2.2 A, 15–20 mΩ gives about 0.1 W and a ΔT of about 5–8 °C. SOA is not a concern. At hot plug the body
    diode carries the inrush for about R1·Ciss ≈ 0.2 ms, which is fine.
12. **Fuses** (LCSC page, datasheet not read).
    - F1/F2 are one-time, time-delay 1206 fuses, 72 V, 50 A breaking. I²t is 1.52 (F1) and 0.12 (F2), with no units
      given.
    - Estimated hot-plug inrush into C31/C32 is ≈ 0.004 A²s, so F2 should survive. F1 runs at ≈ 50 % and F2 at ≤ 70 %
      at the stated loads.
    - Confirm the time-current curve in the datasheet.
13. **D2 TVS is still about 30 mm of copper from J1** (r5 S1). VBAT_IN is 1.6 mm wide on In2 with 2 × 0.8/0.4 vias
    at J1 and 3 at Q1, all ≤ 1.15 A each. It is adequate. Converter inputs are ≥ 50 V parts.
14. **Clearance:** the Battery class is 0.15 mm, which meets IPC-2221 for 31–50 V coated (B4 / A6 0.13 mm).
15. **Converter layout.**
    - C22 is at 1.2 mm from PVIN.
    - C20's GND pad faces PGND.
    - U1 EP has 11 vias; U2 EP has 4.
    - FB1 (2.5 mm) and FB2 (3.2 mm) are short and away from SW.
    - C26–C29 sit on top over 21 +5V vias.
    - U1 dissipation at a full 4.5 A is about 1.5–2 W; at the realistic 1.6 A it is about 0.6 W.
16. **U4 GND pins 1/4/7:** the nearest GND via is 2.1–3.4 mm away, through the F pour. Add one via by pin 4/7 if there
    is room.

## r5 findings: status

| r5 | Status |
|---|---|
| B1 J2 silk | **Closed** |
| B2 In2 under converters | **Closed** on inner layers. A new B.Cu intrusion is S2. |
| S1 6S across the board | **Open, accepted** (NOTE 13) |
| S2 U3/U4 bypass | **Closed** (1.4 mm) |
| S3 U1 input caps / EP vias | **Closed** |
| S4 left-edge fence | **Closed** (≤ 4.5 mm gaps on the left edge) |
| S5 solid GND pads | **Closed** for the listed refs |
| S6 J3 bonding / MP | **Closed** |
| S7 J1/J2 | **Partly closed:** J2 fixed and D9 added; the J1 gap is still 0.9 mm |
| S8 filter / ESD | **Open,** and worse for BL_CLK and FR_CLK (S1, S2, S6) |
| S9 crystal / QSPI | **Mostly closed;** XOUT is 14 mm |
| S10 long nets | **Partly closed:** R7/R8 at J4; RUN 34 mm with no cap, BOOTSEL 51 mm |
| S11 USB | **VBUS cap added;** no ESD |
| S12 system ground | **Open,** outside the board |
| NIT RP2040 decoupling | **Open** (S3, S4) |
