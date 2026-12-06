# Ordering the lights + power board from JLCPCB

> **DO NOT ORDER.** The board is being re-routed. The files in `fab/` and `fab_pcbway/` are stale: they don't
> match the committed `.kicad_pcb` (a fresh DRC shows unconnected pads) and the CPL places D4/D5 reversed. They
> will be regenerated from the final routed board.

Alternative: PCBWay turnkey from a single board, see `ORDER_PCBWAY.md`.

**Not ordered yet.** Before ordering:

1. Confirm the arm-plug GH pitch (README Open items 1).
2. Run JLC's DFM check (JLCDFM) on the Gerbers.
3. Check the placement preview (step 4 below).

The routed board is Freerouting's result on the 5af2180 placement, repaired and made JLC-compliant by D-11.
KiCad DRC: 0 errors, 0 unconnected, 0 schematic-parity issues (`fab/drc_report.txt`). Two findings are excluded: J9's
locating pegs sit inside J3's bottom courtyard but stop about 1 mm short of it (README, J9 row).

## 1. Files

| Use | Files |
|---|---|
| **Upload (John's choice, 2026-12-06: "Panel by JLCPCB")** | the single-board set: `fab/gerbers.zip`, `fab/jlc_bom.csv`, `fab/jlc_cpl.csv` |
| Unused alternative | our own KiKit panel, `fab_panel/` from `PANEL=1 KIKIT_PATH=/tmp/kikit-lib ./make_fab.sh` (`make_panel.py`; never generated) |

## 2. PCB options

| Option | Setting | Why |
|---|---|---|
| Layers | 4 | |
| Thickness | 1.6 mm | |
| Stack-up / impedance | JLC default 4-layer stack, **no impedance control** | USB is full speed and only ~8 mm long |
| Copper | 1 oz outer, 0.5 oz inner (default) | |
| Min track / space | 0.10 / 0.10 mm | inside JLC's 0.09 / 0.09 for multilayer |
| Vias | 0.5/0.3 mm, 0.6/0.3 mm and 0.8/0.4 mm only | all at or above JLC's no-extra-cost 0.3 mm drill / 0.45 mm pad |
| **Via covering** | **Epoxy filled & capped** | 14 vias sit in SMT pads (below). No open via may be left in a pad |
| Surface finish | **ENIG** | 0.4 mm-pitch RP2040 QFN, 0.5 mm USON and WQFN: flat pads matter |
| Board outline | 44.4 × 50.4 mm including the rear extension; panel 2 × 2 ≈ 105 × 103 mm | |
| Order number | "Specify a location" on the rails if JLC offers it, otherwise "Remove" | the board itself has no free silkscreen space |
| Delivery format | **Panel by JLCPCB**, 2 × 2 (Panel Format section below) | Standard PCBA needs the panel's rails, tooling holes and fiducials |
| Quantity | **John's choice at checkout**: 5 is JLC's PCBA minimum; 10–12 boards is likely. If JLC needs whole panels, 12 = 3 panels × 4 | |

**Vias in SMT pads**, all 0.5/0.3 mm, GND (from `build/via_in_pad.txt`):

| Pad | Vias | Why |
|---|---|---|
| U1 LM76005 exposed pad (31), bottom | 8 | thermal path into the In1 ground plane |
| U2 LMR36520 exposed pad (9), bottom | 3 | thermal |
| U5 RP2040 exposed pad (57), top; one also lands in C4 pad 2 on the bottom (GND) | 2 | ground and thermal |
| C5 pad 2 (GND), bottom | 1 | no legal spot outside the pad |

TP11's +5V_LED_SW via sits inside a test pad. Test pads carry no paste, so it needs nothing.

Order note to paste:

> Via-in-pad: 14 vias (0.3 mm drill) are inside SMT pads (U1 EP ×8, U2 EP ×3, U5 EP ×2, C5 pad 2 ×1). Please epoxy
> fill and cap all vias (POFV).

### Panel format (Panel by JLCPCB)

| Setting | Value |
|---|---|
| Panel | 2 × 2 (4 boards), about 105 × 103 mm with rails, above Standard PCBA's 70 × 70 mm minimum |
| Edge rails | **left and right sides only**, 5 mm, with JLC's tooling holes and fiducials |
| Separation | **tabs with mouse bites**, no V-cuts: the outline is not rectangular (rear extension, chamfered corners) |
| Board orientation | top row turned 180°, so every board's **rear edge** (the extension) faces the open top or bottom panel edge |

The rear edge has to stay clear. The USB-C (J9) mouth overhangs it by about 0.5 mm on the top. On the bottom, the POWER2
CLIK-Mate (J3) mouth sits about 0.55 mm inside it (housing face at kit y −29.35, edge at −29.9), and its plug enters
across that edge. A rail, V-cut or tab there would cut into J9 or leave a stub that blocks the J3 plug.

Order remark to paste (with the via-in-pad note above):

> Panel by JLCPCB: 2 x 2, edge rails on the left and right sides only. Please keep each board's rear edge (the narrow
> 25 mm-wide extension) free of rails, V-cuts and tabs: the USB-C connector overhangs it by about 0.5 mm on the top
> side, and a bottom-side connector's mouth sits 0.55 mm from it. Rotate the top row 180 degrees so these rear
> edges face the open top and bottom edges of the panel. Use tabs with mouse bites (no V-cuts), placed on the side
> and front edges only.

## 3. Assembly options

| Option | Setting |
|---|---|
| PCBA type | **Standard** (parts on both sides; Economic is single-sided only) |
| Assembly side | **Both sides** |
| Panel | Panel by JLCPCB (below) |
| Tooling holes / fiducials | added by JLCPCB, on the rails |
| Confirm parts placement | **Yes** |
| Not fitted | C10–C17 (filter caps) are DNP and not in the BOM |
| Not assembled | J1 (6S in) and J2 (Pi 5 V) are bare solder pads; John solders the lead wires at the board's front edge. J3 (Cube POWER2 CLIK-Mate) **is** assembled, on the bottom |

## 4. Placement preview: rotations to check

`jlc_cpl.csv` carries JLC's rotations and origins, not KiCad's (`make_bom.py`, `JLC_CORRECTIONS`):

- Bottom-side parts use 180° − KiCad's angle, because JLC views the bottom mirrored left to right.
- Parts whose JLC footprint is drawn differently get an extra rotation and/or origin offset.

`verify_jlc_cpl.py` (run by `make_fab.sh`) places every part with JLC's own footprint for its LCSC number. Those
footprints come from the JLCEDA/EasyEDA official library (https://lceda.cn/ , https://easyeda.com). It then checks
that each pin lands on the KiCad pad with the same number. On 2026-12-06 all 106 placements passed: pin 1,
cathodes and origins. The CPL John uploaded earlier failed 32, including every part his screenshots showed wrong.

Re-upload `fab/jlc_cpl.csv`, then check these in JLC's preview (all changed, most likely to look different):

| Part | What to see | Change from the first upload |
|---|---|---|
| U3, U4 (TSSOP-14, top) | leads on the left/right pads; pin-1 dot at KiCad's triangle | −90° |
| Q1 (SOIC-8, bottom), U2 (HSOIC-8, bottom) | leads on the pads; pin-1 dot at the triangle | ±90° |
| U1 (WQFN-30, bottom) | pin-1 dot at the triangle | 180° |
| J3 (CLIK-Mate, bottom) | the 6 leads on the inner signal pads, mouth at the rear edge | 180°, origin 0.27 mm |
| U6 (USON-8), U7 (SOT-23) | pin-1 dot at KiCad's marker | 270°, 180° |
| **J4** (GH 3-pin vertical) | the 3 pins on the 3 small pads and the 2 big tabs on the 2 big pads; pin 1 at KiCad's pin 1 | **180°**: the first upload put pin 1 on pin 3 (Pi TX on GND). Easy to miss: the pins still line up |
| **J9** (USB-C) | the 16 small pads under the contacts, not 1.4 mm behind them | **origin 1.43 mm**: JLC centres on the pads, KiCad's origin is not |
| D1, D2, D3 (bottom diodes) | cathode band toward KiCad's pad 1 (the band in the silk) | 180° (they were reversed) |
| D4, D5 (0603 LEDs) | cathode mark toward KiCad's pad 1 | 180° (they were reversed) |
| J5–J8 | unchanged apart from a 0.2 mm origin shift | 0.2 mm |

These came out unchanged and verified: U5 (QFN-56), Y1, D6 (WS2812C), D7, D8, SW1, and all passives. Bottom-side
passives turned 180°, which doesn't matter for them.

## 5. Extended parts (22 types, about $3 each per order)

C142805 1812L150/24MR · C161691 BM03B-GHS-TBT · C5143397 USB4110-GF-A · C173429 BZT52C12 · C1858395 LMR36520FADDAR ·
C2040 RP2040 · C20625731 ABM8-272-T3 · C2843335 W25Q16JVUXIQ · C2866241 LM76005RNPR · C309956 SMBJ26A ·
C344195 TCC0603X7R224K500CT · C36365 SN74AHCT125PWR · C408485 MWSA1004S-6R8MT · C41367221 BSMD1206C-1100T ·
C41367225 BSMD1206C-1300T · C495552 SM07B-GHS-TB · C51499 AO4485 · C587930 502494-0670 · C55109522 WS2812C-2020-V6 ·
C77101 GRM32ER61C476KE15L · C79272 SWPA6045S100MT · C912768 RLM12FTCMR050

Library type and stock checked against JLC's parts search on 2026-12-06. All are in stock; the lowest is the USB4110
at about 2.7k. J3's CLIK-Mate C587930 was matched as extended ($2.15) in John's JLC upload on 2026-12-06.

**Basic-part pass (2026-12-06, John approved).** Three types moved to basic parts, saving about $9 per order. The
earlier header said 26 types, but the list held 25.

| Was (extended) | Now (basic, stock in the jlcparts snapshot) | Where |
|---|---|---|
| C1592 1 µF 16 V X5R 0603 | C15849 1 µF **50 V** X5R 0603 (9.9M) | C25, C35, C41, C42, C49, C50 |
| C23348 24.3 k 0603 | U1: **82 k / 20 k** (C23254, 1.2M; C4184, 7.9M); U2: 100 k / **24 k** (C23352, 0.8M) | R22, R23; R25 |
| C23265 91 k 0603 | C25808 **120 k** (0.9M), with R4 10 k: 1/13 | R3 (BATT2_VOLT_MULT 13.0) |

Kept as extended, because no basic part matches. The jlcparts snapshot's basic list has:

| Part | Why kept |
|---|---|
| C344195 220 nF **50 V** (U2 input) | the only basic 220 nF 0603 is 25 V, on a 25.2 V input |
| C173429 BZT52C12 | no basic zener at all |
| C41367225/C41367221 fuses, C142805 PTC | no basic fuses |
| C79272 10 µH power inductor | basic 10 µH parts are 0603/0805 signal inductors (mA ratings) |
| C309956 SMBJ26A | basic TVS are 6.5–12 V |
| C912768 50 mΩ sense | the only basic 1206 low-ohm part is 100 mΩ at ±800 ppm |
| C77101 47 µF 1210 | no basic 1210 capacitors |
| ICs, connectors, ABM8 crystal | not touched (John) |

## 6. Not settled by the JLC pages we read

- The extended-part fee ($3 per type assumed) and the basic/extended page: not read.
- Whether epoxy fill & cap is offered for 4-layer at this size, and its price.
- The SMD pad-spacing page: not read. The tightest pads are the RP2040 at 0.4 mm pitch and the USB-C's 0.3 mm pads (USB4110 at 0.5 mm pitch).
- JLCDFM on the Gerbers is the final check.
- Board rules enforced by KiCad DRC (`lights_power_board.kicad_dru`, board setup):
  - track/space 0.10
  - hole to copper 0.20, hole to hole 0.20
  - plated-hole annular ring 0.15, via ring 0.10
  - copper to edge 0.30
  - silkscreen 0.15 from pads and edge, 1.0 mm text, 0.15 mm stroke
  - mask web 0.10
