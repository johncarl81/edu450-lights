# EDU-450 lights + power board (v1)

This board replaces the auxiliary jobs of the Hexsoon PDB, which the 6S rebuild removes. It mounts directly under the
Velox V70A SE 4-in-1 ESC, on D-07's printed ESC mount (`hardware/esc_wiring/`, branch `esc-wiring-layout`).

- **Arm lights.** An RP2040 drives the kit's ProfiLED arm modules (clock + data) through two 74AHCT125 buffers at 5 V.
  Each arm gets its own clock and data line.
- **Pi supply.** 6S in, then an on-board 5 V / 5 A synchronous buck (TI LM76005) feeds the Pi 4, the logic and the arm
  LEDs.
- **Cube POWER2 backup.** A separate 5 V / 2 A synchronous buck (TI LMR36520) has its own fuse, and pin 4 carries the
  120k/10k battery divider.
- **The Pi is the only brain.** The board renders whatever the Pi last sent over UART3 and never decides anything
  itself.

Everything here is generated from `design.py` (parts, nets, footprints) and `layout.py` (placement). Edit those two
files, not the KiCad files. See "Rebuilding" below.

| | |
|---|---|
| Outline | **44.4 × 41.0 mm**, the ESC's own outline, 1.5 mm corner chamfers. **No extension or tabs (R5)** |
| Holes | 4 × Ø3.2 on the 30.5 × 30.5 stack pattern, centred on kit (0, 0) |
| PCB | **4 layers**, 1.6 mm: F.Cu signals + GND pour, In1.Cu solid GND, In2.Cu signals + GND pour, B.Cu signals + GND pour |
| Assembly | JLC PCBA on **both sides**, every part placed by JLC: **no hand-soldered parts**. You solder only the wire pairs to J1 (6S in, rear edge), J2 (Pi 5 V, front edge) and J4 (Pi UART, front edge). The Cube's POWER2 connects to J3 through a GH6 → CLIK-Mate adapter lead |
| Parts | $18.15 per board at qty-10 prices (see BOM) |

![stack-up](stackup.png)

## R5 layout (current)

The final placement has **no extension**: a plain 44.4 × 41 mm board under the 4-in-1 ESC, which is turned 180° so its
battery leads come in at the rear.

- **Rear edge:** J3 POWER2 (GH6) on top with the USB-C (J9) under it, both mouths rearward; J1 6S pads at the right,
  beside the ESC's battery input.
- **Front edge:** the J4 Pi UART pads in the centre, SW1 BOOTSEL at the left, the J2 Pi 5 V pads at the right.
- **J1 and J2 are identical pads** (+ outboard, silk "− 6S +" and "− 5V +"). Don't swap them.

Sections below that describe a rear tab or a rear extension, and their clearance checks, are from earlier layouts.
They will be rewritten with the routed R5 board; the connector table is current.

## Decisions and why

### Cube link: none. The Pi commands the LEDs (option b)

The 11-30 plan read MAVLink from the Cube on GPS1/SERIAL3. GPS1 now carries the Velox ESC telemetry
(`SERIAL3_PROTOCOL 16`). I checked the alternatives:

- **SERIAL5:** on the Cube Black (fmuv3 hwdef: `SERIAL_ORDER OTG1 USART2 USART3 UART4 UART8 UART7`) SERIAL5 is
  UART7. The Cube Black standard carrier exposes it on no JST-GH port; at best it is pads near SBUS. So options (a) and
  (c) both need soldering to the carrier.
- **John's decision (2026-12-03):** the LEDs are commanded from the Pi only. The board has no Cube serial connector,
  no MAVLink parser and no fallback logic.
- **If the Pi goes quiet,** the board keeps showing what it was last told.
- **GPS1/SERIAL3** stays with the ESC telemetry.

### Board outline = ESC outline, regulators on board

- **Area.** With the Pololu D24V50F5 and D24V22F5 modules, the board needed about 52 × 50 mm. Between the four stack
  holes a 44 × 41 board only has about 1,600 mm² usable per side, against about 2,100 mm² needed. John chose the ESC
  outline with on-board regulators.
- **The modules became:**
  - LM76005 (60 V, 5 A, synchronous, internally compensated, WQFN-30) for the 5 V main rail.
  - LMR36520FA (65 V, 2 A, synchronous, fixed 400 kHz FPWM, HSOIC-8) for the Cube backup.
  - Both are rated well above 6S plus transients. The values come from TI's own tables (see "Power").
- **Bottom side.** The regulators sit on the underside over D-07's frame window. Under the window the plate has its
  40 mm hole, so the inductors (4.0 and 4.5 mm) fit.
- **On-board RP2040 (2026-12-05, John: fully JLC-assembled).** It replaces the hand-soldered RP2040-Zero and follows the
  Raspberry Pi "Hardware design with RP2040" minimal design:
  - RP2040 QFN-56 (C2040) and a 2 MB W25Q16JVUXIQ QSPI flash (C2843335, the Pico's part).
  - 12 MHz ABM8-272-T3 crystal (C20625731) with 15 pF load caps and 1 kΩ on XOUT.
  - Internal core regulator: VREG_VIN from 3.3 V, VREG_VOUT 1.1 V to DVDD, 1 µF on each. 100 nF at every
    IOVDD/DVDD pin, some on the underside where the pin rows are full.
  - XC6206 3.3 V LDO (C5446) from +5V_MCU.
  - USB-C (GCT USB4110-GF-A, C5143397, all-SMD: 4 large shell tabs, no through-hole legs) on the underside at the rear edge, under J3, 5.1 kΩ CC pull-downs, 22 Ω on D+/D− (guide: 27 Ω; 22 Ω is a JLC basic part and fine at full speed). D+/D− are short
    (~8 mm) and not impedance-controlled, which is fine at USB full speed.
  - VBUS reaches +5V_MCU through a B5819W, so USB alone powers the RP2040 for flashing; D3 still stops USB from
    back-feeding the board's +5 V.
  - BOOTSEL: TS-1088 tactile switch (C720477) at the front edge, left (−8.5, 18.6). A backup: normal updates go over the
    UART or USB without it.
    RUN has a 10 kΩ pull-up; SWCLK, SWDIO and RUN have test pads (TP12–TP14) for SWD.
  - Status LED: WS2812C-2020 (C55109522) on GP16, fed from +5V_MCU through a Schottky (~4.3 V) so the 3.3 V data line
    clears its 0.7 × VDD input threshold.
- **4 layers.** I tried 2 layers first, and it could not be routed. On 4 layers every ground pad drops a via into the
  In1 plane, and In2 is a third routing layer. At this size JLC 4-layer costs a few dollars more than 2-layer.
- **Clears D-07's 12-03 keep-outs.** The corners at (±22.2, ±20.5) are well inside the clip screw heads at (±26, …).
  |x| + |y| = 42.7 at the corners, under the 49 limit of the rear clip pedestals.

### Arm ports: one buffered output per arm

- Each arm port gets its own clock and its own data line. The clock is shared by all four ports but buffered separately
  for each.
- So the arm modules don't need to be daisy-chained. If the kit modules turn out to be one chain, plug the chain into
  any one port and set the LED count (`N` command, below).
- **33 Ω series resistors** sit at every buffer output.
- **DNP pads** for a small cap to GND are at every connector, clock and data both (C10–C17, 0603, try 47–100 pF).
  The runs are about 250 mm long, beside the motor phase wires.

## Connectors and pinouts

Directions are in the kit frame: +Y forward, +X right.

| Ref | Where | Part | Pins |
|---|---|---|---|
| J1 | top, **rear edge, right**: GND pad (7.45, −18.25), 6S+ pad (10.55, −18.25) | 2 SMD wire pads, 2.2 × 2.6 mm, 3.1 mm pitch, silk **− 6S +**, 18 AWG | **+ outboard = 6S +** (`VBAT_IN`), − = GND. Beside the turned ESC's battery input. **Fuse the lead: an inline 5 A blade fuse right at the battery tap** (see Power → Protection); nothing on the board protects this lead. **Identical to J2: don't swap them** |
| J2 | top, **front edge, right**: GND pad (7.45, 18.25), 5V pad (10.55, 18.25) | the same pads, silk **− 5V +** | **+ outboard = +5 V to the Pi**, − = GND. 3 A peak. Wire it with short 18 AWG to **both** Pi 5 V pins (2 and 4) and **both** GND pins (6 and 9): the 4.86 V worst case in "Output capacitance check" assumes ≈ 15 mΩ of lead. **Check polarity and voltage before connecting the Pi**: 5 V on the GPIO header bypasses the Pi's input protection. **Never power the Pi from its USB-C at the same time** |
| J3 POWER2 | top, **rear edge**, (−1.2, −17.45), mouth rearward | JST-GH 6-pin right angle, SM06B-GHS-TB (C133065) | **1–2 = +5 V backup, 3 = NC, 4 = battery sense** (120k/10k + 100 nF, **1.94 V at 25.2 V**, 3.24 V at the TVS clamp), **5–6 = GND**: the Cube POWER2 order. A pin-for-pin GH6 → CLIK-Mate 6-pin lead (~120 mm) goes to the Cube ([docs/installation.md](../docs/installation.md#power2-adapter-lead)) |
| J4 | top, **front edge, centre**: pads at x −2 / 0 / +2, y 18.5 | 3 SMD wire pads, 2 mm pitch, silk **TX RX G** (named from the Pi's side) | TX = Pi GPIO4 TXD3 (into the board), RX = Pi GPIO5 RXD3 (from the board), G = GND. 1 kΩ series on both lines. 26 AWG, dressed sideways under the ESC |
| J5 | top, right edge (y +6.5), facing FR | JST-GH 7-pin right angle, SM07B-GHS-TB (C495552) | **1 +5 V, 2 CLK_IN, 3 DATA_IN, 4 CLK_OUT (NC), 5 DATA_OUT (NC), 6 NC, 7 GND**: the PDB-40A LED port order, see below |
| J8 | top, right edge (y −6.5), facing BR | as J5 | as J5 |
| J6 | top, left edge (y +6.5), facing FL | as J5 | as J5 |
| J7 | top, left edge (y −6.5), facing BL | as J5 | as J5 |
| J9 USB-C | **underside, rear edge, under J3**, (−1.2, −16.63), mouth rearward, 0.3 mm proud | GCT USB4110-GF-A (C5143397), all-SMD | For flashing. The printed ESC frame needs a 1.0 mm relief notch under it (x −8.5 … +6.0, y −21.5 … −11.5) |

**Arm plug pinout (CubePilot/Hexsoon PDB-40A manual, the EDU-450 kit PDB).** Its LED port, counting pin 1 from the
dot: 1 VCC, 2 CLK_IN, 3 DATA_IN, 4 CLK_OUT, 5 DATA_OUT, 6 NC, 7 GND. The manual's 5 V BEC (5.3 V, 3 A) feeds "Receiver,
Flight Controller, 5V LED", so the arm LEDs run on 5 V.

- J5–J8 use exactly that order, so a **straight 1:1 JST-GH 7-pin cable** joins a board port and an arm plug.
- Pins 4–5 (the module's chain outputs) and 6 are left open: this board drives each arm on its own clock and data.
- The 74AHCT125 drives CLK_IN and DATA_IN at 5 V through the 33 Ω series resistors.
- Pitch: assumed 1.25 mm (JST-GH, like the rest of the CubePilot kit). **John to confirm.**
- Colours on the Hexsoon lead (from ArduPilot's "Hexsoon LEDs.lua"): white = GND, black = clock, brown = data.

### RP2040 pin map

U5 sits at 180°: its USB and QSPI pins face the rear (J9, U6), XIN/XOUT and SWD the front, GP26–29 the left (U3).

| Pin | GPIO | Net | Use |
|---|---|---|---|
| 38, 39, 40, 41 | GP26, GP27, GP28, GP29 | LED_DAT_FR, _FL, _BL, _BR | consecutive: one PIO state machine shifts all four arms with `out pins, 4` |
| 18 | GP15 | LED_CLK | PIO side-set, buffered once per arm |
| 17 | GP14 | BKP_PG | LMR36520 power-good: the Cube's backup supply is up |
| 2, 3 | GP0, GP1 | MCU_TX, MCU_RX | UART0 to the Pi's UART3 |
| 6, 12, 11 | GP4, GP9, GP8 | SPARE_GP4/9/8 | test pads TP7–TP9 |
| 27 | GP16 | STATUS_DIN | D6 WS2812C status LED: "board alive" heartbeat |
| 24, 25, 26 | SWCLK, SWDIO, RUN | | test pads TP12–TP14 |

GPIO outputs have 10 kΩ pull-downs on clock and data. While the RP2040 boots or sits in BOOTSEL, the
74AHCT125 inputs read low and the arms stay dark.

## Power

| Rail | Source | Load | Peak | Typical |
|---|---|---|---|---|
| +5V (5.13 V) | LM76005, F1 3 A | Pi 4 | 3.0 A | 0.6–1.3 A |
| | | arm LEDs, via R26 (50 mΩ sense) and F3 (1.5 A PTC) | ≤ 1.0 A budget (**MEASURE**) | ~0.3 A |
| | | RP2040 + flash (XC6206 LDO), 2 × 74AHCT125, D4, D6 | 0.08 A | 0.04 A |
| | | **total** | **≈ 4.1 A** (of 5 A) | ≈ 1.5 A |
| +5V_CUBE (5.17 V) | LMR36520, F2 1 A | Cube Black + GPS + ELRS (only when POWER1/PM02 drops out) | ≈ 1.0 A (of 2 A) | 0 A (POWER1 has priority) |

- **6S input** at 18 V (3.0 V/cell, worst case): main rail 20.6 W ÷ 0.9 ÷ 18 V ≈ 1.3 A, plus backup 5 W ÷ 0.88 ÷ 18 V ≈ 0.3 A.
  F1 is 3 A and F2 1 A (1206, 72 V).
- **Losses** at the typical 1.5 A: about 0.7 W in U1 + L1 (TI quotes ~92 % at 24 → 5 V). The LM76005 is thermally
  rated for 5 A at 85 °C ambient with good copper; this board has 4 layers of ground under it.
- **Protection** (in order):
  - **Inline 5 A blade fuse in the J1 lead, at the PM02 battery tap (off-board, John's choice 2026-12-06).** The tap
    comes straight off the battery, so without it a short in the lead or on the board's input side (Q1, D2, C1, C2, a
    cracked MLCC) has only the battery's own limit. Use an inline ATO/ATC or mini-blade (ATM) holder with 18 AWG
    leads, as close to the tap as possible so the lead itself is protected, and a 5 A fast blade (32 V rating is
    enough for 6S). The board draws at most about 2 A from the pack (Pi 3 A + LEDs 1.5 A + Cube 2 A at 5 V, 90 %,
    18 V), so 5 A leaves margin and still blows on a short.
  - AO4485 P-FET: reverse polarity, ~15 mΩ, 12 V zener Vgs clamp.
  - SMBJ26A TVS: 26 V standoff, 28.9 V breakdown, 42.1 V clamp at 14.3 A. That is below the LM76005's 65 V and the
    LMR36520's 70 V absolute maximum, and below the 50 V input capacitors. Kept after the review (2026-12-06): an
    SMBJ30A would clamp at 48.4 V, too close to those 50 V caps, and gains nothing at 25.2 V. **For 6S LiHV packs
    (26.1 V full) use SMBJ28A instead** (28 V standoff, 45.4 V clamp); the POWER2 divider (120k/10k:
    3.49 V at that clamp, briefly over the Cube's 3.3 V ADC range during a surge; its 9.2 kΩ source limits the pin
    current to tens of µA) and BATT2_VOLT_MULT 13.0 stay as they are.
  - The fuses.
  - The electrolytic input cap was dropped for space. Input bulk is three 10 µF 50 V ceramics plus each regulator's
    own input caps. The TVS clamps any hot-plug ringing.
- **LM76005** (SNVSBK5A, Table 8-1 and §8.2.2):
  - RT and SS/TRK open: 400 kHz, 6.3 ms soft start.
  - L1 6.8 µH: TI asks for saturation over 8 A; this one is 12 A.
  - Output: 4 × 47 µF 16 V 1210 X5R (see "Output capacitance check" below).
  - Feedback 82 k / 20 k → 1.006 V × 5.10 = 5.13 V typical (V_FB 0.987–1.017 V: 5.03–5.19 V; with 1 % resistors as
    well 4.95–5.27 V). Basic parts (2026-12-06); was 100 k / 24.3 k (5.15 V, 5.05–5.20 V). 100 k / 24 k would reach
    5.255 V at the high V_FB.
  - C30 stays 47 pF: with 82 k the feed-forward zero moves from 34 to 41 kHz and the pole from 173 to 210 kHz, about
    3° less phase boost at the ~15 kHz crossover. 56 pF would restore it but is only stocked as an extended part.
  - 47 pF C0G feed-forward, BOOT 470 nF, VCC 2.2 µF, BIAS tied to VOUT with 1 µF.
  - EN tied to VIN. SYNC/MODE to GND (PFM at light load).
- **LMR36520FA** (SNVSBF0C, Table 8-1):
  - 10 µH, 2 × 22 µF out, 2 × 4.7 µF + 220 nF in, BOOT 100 nF, VCC 1 µF.
  - Feedback 100 k / 24 k → 5.167 V (basic, 2026-12-06; was 24.3 k → 5.115 V, before that 24.9 k → 5.02 V, raised by
    the check below). V_FB 0.985–1.015 V: 5.09–5.24 V; with 1 % resistors as well 5.01–5.33 V.
  - EN tied to VIN, PG pulled up to the RP2040's 3.3 V.
  - Plus 2 × 47 µF hold-up for the Cube (POWER2 wants 100–220 µF).
- **Cube params for POWER2** (from the 11-30 plan):
  - `BATT2_MONITOR 3`, `BATT2_VOLT_PIN 13`.
  - `BATT2_VOLT_MULT 13.0` (120k/10k), then calibrate (the 11-27 backup still has 12.05 from the Hexsoon PDB).
- **Output capacitance check (paper, 2026-12-06).**
  - **Sources.** TI SNVSBK5A (LM76005): Table 8-1, §8.2.2.6 Eq. 19–20, Eq. 22 (f_x = 15.46 / (V_OUT·C_OUT)), and
    the 800–1200 µF maximum. TI SNVSBF0C (LMR36520): Table 8-1, Eq. 6–7, maximum ≈ 10 × design value or 1000 µF,
    V_FB 0.985–1.015 V.
  - **DC bias: not part-specific.** Murata's (GRM32ER61C476KE15L) and Samsung's (CL31A226KAHNNNE) characteristic
    pages could not be read from here (script-only pages). These are typical figures for the class:
    - 47 µF 16 V X5R 1210: 45–55 % left at 5 V.
    - 22 µF 25 V X5R 1206: 55–65 % left at 5 V.
    - Then −15 % at 85 °C (X5R).
    Check SimSurfing / KSIM before ordering if the margins below look thin.

  | 5 V rail (LM76005, 4 × 47 µF 16 V X5R) | Value |
  |---|---|
  | C_OUT effective, 25 °C / 85 °C | 85–105 µF / 72–89 µF (TI's table: 180 µF of derated 16 V X7R; TI's own example uses 3 × 47 µF 10 V X7R) |
  | TI Eq. 20 minimum for a 2.5 A step within 150 mV | 38 µF: met |
  | Ripple, full load, 25.2 V in (ΔiL 1.51 A) / 18 V in (1.35 A) | ≈ 6 mV / 5 mV p-p at 72 µF (ESR adds ~1–2 mV); TI's example targets 30 mV |
  | Worst step: 1 A LED strobe + 1.5 A Pi boot = 2.5 A | dip ≈ ΔI·V_OUT / (2π·15.46) ≈ 130 mV (Eq. 22 crossover, no credit for the 47 pF C_FF) |
  | Pi at the end of its lead (≈ 15 mΩ, 3 A) | typical 5.13 − 0.13 − 0.04 = 4.96 V; worst V_FB 5.03 − 0.13 − 0.04 = 4.86 V (4.78 V with 1 % resistors too): ≥ 4.75 V |

  | Cube backup rail (LMR36520, 2 × 22 µF 25 V + 2 × 47 µF 16 V hold-up) | Value |
  |---|---|
  | C_OUT effective, 25 °C / 85 °C | 66–81 µF / 56–69 µF (TI's table: 2 × 22 µF); maximum for stability ≈ 440 µF: met |
  | Ripple, 2 A, 25.2 V in (ΔiL 1.02 A) / 18 V in (0.92 A) | ≈ 6 mV / 5 mV p-p |
  | Takeover step 0 → 1 A (POWER1/PM02 drops out) | Eq. 6 solved for ΔV: 75–110 mV |
  | Cube at the old 5.02 V setpoint | worst V_FB 4.94 − 0.11 = **4.83 V: below the Cube's 4.9 V** |
  | Cube at the 5.115 V setpoint (24.3 k) | worst 5.04 − 0.11 = 4.93 V; typical ≈ 5.03 V; high 5.19 V: inside 4.9–5.5 V |
  | Cube at the 5.167 V setpoint (24 k, current) | worst 5.09 − 0.11 = 4.98 V (4.90 V with 1 % resistors too); typical ≈ 5.08 V; high 5.24 V (5.33 V): inside 4.9–5.5 V |

  - **Verdicts.**
    - 5 V rail: OK as is. It has 2.4 × TI's minimum, and the Pi stays above 4.75 V with margin. A fifth 1210 isn't
      needed; X7R would add ~15 % margin at the same footprint if wanted.
    - Cube rail: capacitors OK. **R25 changed 24.9 k → 24.3 k, then to 24 k (basic C23352, 2026-12-06)**, so the
      takeover dip at the low reference tolerance stays above 4.9 V, now even with resistor tolerance.
    - Still confirm both on the bench: ripple, plus a 0.5 → 3 A step on +5V and a 0 → 1 A step on +5V_CUBE.
- **LED current measurement:** read the voltage between TP2 (+5V) and TP11 (+5V_LED_SW) across R26. It is
  **50 mV per amp**, so no jumper has to come off.

## Stack and clearances

D-07's numbers, in kit Z (D-07's model still has M3 × 15; this board uses M3 × 8):

| Level | Z (mm) |
|---|---|
| Plate top / D-07 frame top | −41.78 / −38.78 |
| Boss tops = this board's underside | −35.78 |
| This board's top | −34.18 |
| Tallest top part under the ESC | arm-port GH sockets 4.25 mm, USB-C 3.31 mm → −29.93 |
| ESC underside (**M3 × 8** standoffs + 2 mm grommets; was M3 × 15) | −24.18 (7.0 mm lower than before) |
| ESC top of parts | −18.18 (16.4 mm under the top plate) |
| J4 vertical GH with its plug (rear tab, beside the ESC) | about −20.2, outside the ESC's outline |

- **Stack (John, 2026-12-05): M3 × 8 M-F standoffs + the 2 mm grommets**, 10.0 mm from this board's top to the ESC's
  underside.
  - Under the ESC the tallest parts are 4.5 mm, so there is 5.5 mm to the ESC's underside, or **about 3.5 mm of air**
    if the Velox has 2 mm of parts on its bottom face (**MEASURE**).
  - The phase-wire solder joints are on the ESC's top face, so they don't eat into this gap.
  - Fasteners: 4 × M3 × 8 M-F hex standoffs (5.5 mm AF), their male thread through the board into D-07's inserts;
    the ESC on its grommets with M3 × 8 screws into the standoffs, as before.
- **Rear extension (2026-12-06, John: one solid piece "so it's a rectangle").** x −12.6…+12.6, 9.4 mm deep, behind the
  ESC's rear edge. It replaces the two tab pieces and their USB notch. Checked against D-07's model at M3 × 8:
  - Clearance to the BL/BR MT60 clips: 2.2 mm at board level, 2.8 mm for 4.5 mm parts on top.
  - A full-width (±22.2) or ±15 extension runs into the clips (0.0 mm).
  - USB-C (J9) now sits at the extension's rear edge, mouth 0.5 mm over it. The plug path behind it is clear,
    3.6 mm from the clips. BOOTSEL (SW1) and D5/R6 are on its right, J4 on its left, and J3 (POWER2) is on the underside below it.
  - J4's plug zone runs 0.7 mm beside the ESC board edge, outside its outline.
  - **Why:** at M3 × 8 the ESC's low-ESR capacitor (D-07: Ø12.5 × 25, lying fore-aft just ahead of and below the
    power edge) sits level with this board's front edge, so the front can't take a connector. The old J3 position
    clashed with it, and so would anything else plugged in there. Raising the can instead runs it into the PM02 → ESC
    10 AWG leads.
  - **Checked against D-07's model** (scratch copy of `esc_wiring.py` at M3 × 8): the tab is 1.6 mm from clip_BL
    and 2.2 from clip_BR, and sits on the boss flats like the rest of the board. J4's plug clears the BL clip by
    2.4 mm and the ESC board edge by about 0.6 mm (courtyard to edge). The USB-C plug path is clear.
  - **LED leads:** D-07's drawn BL/BR LED leads (GH on the clip → J7/J8) pass within a millimetre of the J4 plug and
    the POWER2 lead. They are flexible leads: dress them outboard of the tab.
- **Phase wires at M3 × 8** (D-07's script): tightest bend R13.2, was R14.5; the limit is 10. Longest strand 26.6 mm,
  so the 46 mm cut length still works.
- **Underside parts:**
  - Up to 6.5 mm over D-07's frame window (14.2 × 12.5 half-sizes). The plate's 40 mm hole is below it, with 1 mm
    kept clear of the battery mount.
  - 2.5 mm over the frame ring.
  - Nothing over the Ø14 insert bosses: 7.3 mm keep-out round each hole.
- **Heat.**
  - The ESC's MOSFETs are above the board and their heat rises away from it.
  - The regulators are on the underside, facing the plate hole.
  - Nothing on the top face dissipates more than about 0.1 W.
- **Access with the stack assembled:**
  - The arm ports (side edges) are reachable between the arm roots.
  - **J4 (Pi UART)** plugs in from above on the rear tab, beside the ESC.
  - **USB-C** (RP2040 flashing) plugs in from the rear through the tab's notch, at Z ≈ −31.4, between the BL and BR
    arm roots.
  - **J3 (POWER2)** plugs in from the rear, under the extension, outside the ESC's outline.
  - **J1 and J2 are soldered wires, at board edges so they can be done after assembly.**
    - J1/J2 are at the front edge. Their pads run 0.5–3.9 mm in from the edge, under the ESC's outline, with 10 mm of
      clearance under it, outside the capacitor's shadow (|x| > 6.2). A fine conical tip reaches them from the front
      at a low angle with the ESC fitted. Soldering them before the ESC goes on is easier, but not required.
    - The POWER2 lead unplugs at either end. A CLIK-Mate has a friction lock: grip the housing sides, not the
      wires. At J3 there is about 1.4 mm under the plug.
- **D-07 mount changes needed:** none. The board sits on the same four bosses; the tab overhangs past the rear boss
  flats.

## Pi → board protocol, firmware and simulation

The firmware is a renderer only: it draws what the Pi last sent over J4 and decides nothing. The protocol is in
[`docs/protocol.md`](../docs/protocol.md). The firmware, its simulator and the tests that check them end to end are
in [`firmware/`](../firmware/README.md) and [`sim/`](../sim/); building and flashing are in
[`docs/flashing.md`](../docs/flashing.md), and first power-on in [`docs/bring-up.md`](../docs/bring-up.md).

## BOM and cost

`bom_full.csv` lists every line with its MPN, LCSC number and qty-10 price. LCSC numbers were checked against JLC's
catalogue (jlcparts snapshot, 2026-12-03). `fab/jlc_bom.csv` and `fab/jlc_cpl.csv` are the JLC PCBA upload files.

- **Parts: $18.15 per board** (2026-12-06; was $16.34 before the USB-C/CLIK-Mate swap) (full PnP, 2026-12-05). The previous board was $17.51, of which $5.00 was the
  hand-soldered RP2040-Zero. The on-board RP2040 circuit costs about $3.90.
  - The two TI regulators are $4.69 together.
- **JLC fees on top, for one order of 5 boards (estimates, check at checkout):**
  - 4-layer PCB, 44 × 41 plus the rear tab: about $8–15.
  - Assembly setup on 2 sides: about $16.
  - Extended-part loading: $3 for each of 22 extended part types, about $66 (ORDER.md §5; was 25 before the
    2026-12-06 basic-part pass). The on-board RP2040 adds **5 types, $15 per order**
    against the RP2040-Zero board: RP2040, W25Q16JVUXIQ, ABM8-272-T3, USB4110-GF-A and WS2812C-2020. The TI
    SN74AHCT125PWR replaces the Diodes part, which had only 79 in stock; both are extended.
  - Stencil.
  - Roughly **$115–135 for 5 assembled boards**, before shipping. No hand-soldered parts; John solders only the
    J1/J2 lead wires.
- **Not fitted:** C10–C17 (filter caps).
- **Gone with the redesign:** the Pololu D24V50F5 ($32.95) and D24V22F5 ($26.95), and their sockets.

## Fab outputs and rebuilding

Every step is a script, and none needs sudo. KiCad 10 runs from the user flatpak `org.kicad.KiCad`.

```
K="flatpak run --filesystem=/tmp --command=python3 org.kicad.KiCad"
python3 make_footprints.py                     # project footprints (wire pads)
python3 make_schematic.py                      # lights_power_board.kicad_sch + .kicad_sym from design.py
kicad-cli sch erc lights_power_board.kicad_sch            # 0 violations
kicad-cli sch export netlist --format kicadsexpr -o /tmp/x.net lights_power_board.kicad_sch
python3 check_netlist.py /tmp/x.net            # "netlist matches design: 52 nets, 98 parts"
$K make_pcb.py place                           # board, placement checks (+ auto-placement of small parts)
$K make_pcb.py geometry                        # pads for the router
uv run --no-project --with numpy --with scipy python route.py   # 4-layer grid router -> build/routes.json
$K make_pcb.py import                          # tracks, vias, silk, zone fill
kicad-cli pcb drc --severity-error lights_power_board.kicad_pcb
kicad-cli pcb export gerbers / drill / pos ... -> fab/   (see make_fab.sh)
python3 make_bom.py
uv run --no-project --with cadquery --with matplotlib python stack.py build/board_3d.step
uv run --no-project --python 3.11 --with "bpy==4.2.*" python render_stack.py <d07 stl dir> build/meshes renders
```

- **Routing:** Freerouting was blocked by the session's permission classifier. `route.py` is a purpose-written A*
  maze router: clearance-inflated grid, rip-up and reroute, neck-down for fine-pitch pins, ground via stitching.
- **Its results are tracks and vias in the KiCad board, judged by KiCad's DRC.** Nothing is faked. See "Status" for
  how far it got.

## Bring-up (first board)

1. **Fit the J1 lead fuse first:** inline 5 A blade fuse holder (ATO/ATC or mini-blade, 18 AWG) at the PM02 battery
   tap, as close to the tap as possible. Never connect J1 to the pack without it.
2. Before any battery: a bench supply on J1 at 12 V, current limit 0.3 A. Check +5V (5.13 V nominal, TP2),
   +5V_CUBE (5.17 V, TP4), +3V3 and +1V1; no part warm.
3. Reverse the bench leads briefly: no current should flow (Q1).
4. Then 25 V at a 2 A limit: same checks, then the load steps from Power ("Still confirm both on the bench").
5. Only then the real pack, through the fuse, and the Pi on J2 (check J2 polarity before plugging in).

## Status

- **Done:**
  - Schematic: ERC 0, netlist checked against `design.py`.
  - Placement: all checks pass on both faces (courtyards, hole and boss keep-outs, per-region heights, edge
    connectors facing out).
  - BOM, outline STEP/DXF, stack-up drawing, renders.
- **Full-PnP board: routed, DRC clean, JLC-prepared (2026-12-06).**
  - Freerouting 1.9.0 on the 5af2180 placement, run by the manager session. D-11 then fixed its 5 unconnected
    items (moving C5 0.6 mm right and 0.15 mm forward for a via), added exposed-pad thermal vias, and applied
    JLC's rules (`jlc_prepare.py`).
  - KiCad DRC: 0 errors, 0 unconnected, 0 schematic parity. The remaining warnings are the schematic's "/NET" naming
    and the DNP caps' BOM flag.
  - Fab, single board: `fab/gerbers.zip`, `fab/jlc_bom.csv`, `fab/jlc_cpl.csv` (105 placements).
  - Fab, panel: `PANEL=1 ./make_fab.sh` (KiKit) writes `fab_panel/`. Not generated yet: D-11's session may not run
    KiKit on the board.
  - **DO NOT ORDER: the board is being re-routed and `fab/` is stale** (see the banner in ORDER.md).
  - **Ordering: see ORDER.md** for JLC, or ORDER_PCBWAY.md for PCBWay turnkey from 1 board (JLC: Standard PCBA, both sides, epoxy-filled vias, ENIG, JLC placement corrections, parts to re-check in the preview).
  - Renders: `docs/renders/lights_board_{pcb_top,pcb_bottom,stack_three_quarter,stack_side,top_no_esc,
    underside}.png`.

## Open items

**Measurements John owes:**

1. **Arm LED connector pitch:** 7-pin, pinout from the PDB-40A manual (see "Arm plug pinout"); 1.25 mm JST-GH is
   assumed. Confirm on the real plug before ordering.
2. **How the 4 arm modules chain:** does each arm module have data/clock out, and does the kit run one chain through
   all four? The board drives each arm separately, which works either way.
3. **LED supply voltage** at an arm connector on the old PDB: 5 V assumed. Also what the modules do at 5 V logic. John
   confirmed that 3.3 V logic is not enough.
4. **LED current:** all white at full brightness, per arm. Budgeted at ≤ 1 A total; the rail's PTC holds 1.5 A.
5. **Velox V70A SE:** parts on its bottom face (height), and which edge has the power pads (D-07's MEASURE).
6. (Gone: the RP2040-Zero is no longer used.)

**To verify before ordering:**

- LM76005 output ripple and load-step with the 4 × 47 µF X5R. Add a fifth 1210, or use 1210 X7R, if needed.
- AO4485 gate clamp: 12 V zener against the 20 V Vgs maximum, ~13 V on the gate at 25.2 V.
- JLC rotation offsets in `jlc_cpl.csv`: check the placement preview.
- Silk labels next to J1, J2, J4 and the arm ports.
- **ESC cap to the chin (D-07's model at M3 × 8): 2.7 mm.** The Ø12.5 × 25 low-ESR can now hangs 7 mm lower; check it
  against the printed chin on the airframe.
- **ESC underside parts** (item 5) now decide the air gap under the ESC: about 3.5 mm if they are 2 mm tall.
- Dress the BL/BR arm LED leads outboard of the rear tab (J4 plug, POWER2 lead).
- **D-07's MT60 clip GH seat** (branch esc-wiring-layout, `GH_MATED = (10.5, 4.6, 12.0)`) was sized for a 6-pin plug.
  A 7-pin GH plug is 1.25 mm wider: `GH_MATED[0] = 11.75`, so the seat becomes 11.75 + 2 × 0.25 fit + 2 × 1.5 wall =
  **15.25 mm wide** (was 14.0). Not changed here; that branch is D-07's.
