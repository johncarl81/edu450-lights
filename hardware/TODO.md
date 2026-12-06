# Lights + power board: where things stand

Updated 2026-12-03 by D-11 (picked up after D-08 and the reboot).

## Done

- **Design data:** `design.py` holds the parts, nets and footprints; `layout.py` holds the placement.
- **Schematic:** ERC 0 violations; the netlist matches `design.py` (`check_netlist.py`).
- **Placement:** clean on both faces of the 4-layer 44.4 × 41 board (`make_pcb.py place` reports 0 problems).
- **Other outputs:** BOM, outline STEP/DXF, stack-up drawing, README.

## Routing (in progress)

**Option 1 (being pursued): 4 layers with `route.py`.**

- Layers: In1.Cu is a solid GND plane; F.Cu, In2.Cu and B.Cu are routed.
- Default rules relaxed to 0.15 mm track and 0.127 mm clearance; JLC 4-layer allows 0.09/0.09.
- Best run before the reboot: 8–10 unrouted after rip-up. D-11 then swapped the 74AHCT125 gate pairs (rear arms on
  gates 1–2, which face the rear) because every arm pair crossed the package; route.py now keeps the best round.
- D-11 router fixes after the first KiCad DRC of a routed board (2026-12-03):
  - own pads were legal at any width, so fat VIN_PI tracks ran over U1's GND/NC pins: own copper is now legal only
    where the track width still clears foreign copper;
  - vias now keep the 0.25 mm hole-to-copper rule on the inner layers (`VIA_HOLE_TO_COPPER`);
  - `MARGIN` 0.05 → 0.07 (0.02 mm raster misses at U2);
  - U3/U4: each GND pin (4 × /OE + GND) gets a fixed dogbone, a stub inward to its own via 1.55 mm off the package
    centreline, so the channel under the body stays free for signals (a full comb blocked it);
  - U1/U2: GND pins beside the exposed pad tie straight in to it, and the EPs get thermal vias (U1 4, U2 6) into In1.
    Stitching U1's GND 17 and 19 outward had walled in the EN pin (U1.18) between them;
  - Battery/Rail5V/Power clearance 0.2 → 0.15 (IPC-2221 B4: 0.13 mm up to 50 V under mask; TVS clamps at 42 V);
  - `route.py` prints the first-pass failures, so a stuck pin is visible without waiting for the rip-up.
  - autoplace keeps bottom parts out of the dogbone via strips under U3/U4 (`layout.BOTTOM_VIA_STRIPS`);
  - searches start only from pad cells legal at the track width; routed copper is painted half a cell wide.
- **ROUTED, DRC CLEAN (D-11, 2026-12-03 22:00):** seed 5 with the final router (commit 1cc8573): 0 unrouted,
  KiCad DRC 0 violations / 0 unconnected / 0 parity. 2464 tracks (many short grid steps), 185 vias. The routed board
  is committed in `lights_power_board.kicad_pcb`; `build/` is gitignored. Reproduce with:
  `$K make_pcb.py place && $K make_pcb.py geometry && ROUTE_SEED=5 ROUTE_VIA_COST=2.0 ROUTE_LAYER_COST=1.0,1.0,1.1
  ROUTE_ROUNDS=30 uv run ... route.py && $K make_pcb.py place && $K make_pcb.py import && ./make_fab.sh`.
  Always re-run `place` right before `import`: KiCad 10's `GetDrawings()` crashes on an already-routed board.

```
K="flatpak run --filesystem=/tmp --command=python3 org.kicad.KiCad"
$K make_pcb.py place && $K make_pcb.py geometry
ROUTE_SEED=2 ROUTE_VIA_COST=2.0 ROUTE_LAYER_COST=1.0,1.0,1.1 ROUTE_ROUNDS=30 ROUTE_OUTPUT=routes.json \
  uv run --no-project --with numpy --with scipy python -u route.py
$K make_pcb.py import && ./make_fab.sh        # make_fab.sh refuses Gerbers until DRC is clean
```

**Option 2 (fallback): Freerouting, run by John.** The session's permission checker blocked me from running the jar.

```
K="flatpak run --filesystem=/tmp --command=python3 org.kicad.KiCad"
$K make_pcb.py place && $K make_pcb.py dsn     # build/lights_power_board.dsn (In1 GND plane only)
java -jar freerouting-1.9.0.jar -de build/lights_power_board.dsn -do build/lights_power_board.ses -mp 50
$K make_pcb.py finish && ./make_fab.sh         # imports the .ses, silk, zone fill, DRC, Gerbers
```

Freerouting 1.9.0 runs on the desktop's Java 17:
https://github.com/freerouting/freerouting/releases/download/v1.9.0/freerouting-1.9.0.jar

## Arm ports (history; now 7-pin, see the 2026-12-05 notes)

- John: the arm plug is 6-pin. J5–J8 are now SM06B-GHS-TB (LCSC C133065), moved out to x = ±20.25 so the wider
  courtyard clears the standoff keep-out.
- **Pin order is ASSUMED, John to confirm:** 1 = +5 V, 2 = CLK, 3 = DATA, 4 = NC, 5 = NC, 6 = GND.
  Pins 1–3 follow the arm module numbering in `profiled_gate_test.ino` (VCC, CLK_IN, DATA_IN); 4–5 are left open in
  case they are the module's CLK_OUT/DATA_OUT. If the order is different, edit the J5–J8 pin map in `design.py` and
  re-route; nothing else changes.

## Blocked on John

- Confirm the arm plug pin order above.
- The rest of the measurement list in README "Open items".

## Still to do

- ~~Finish routing, DRC, Gerbers/drill/CPL~~ done: `fab/gerbers.zip`, `fab/jlc_bom.csv`, `fab/jlc_cpl.csv`.
- ~~Final renders~~ done 2026-12-03 (6 files in `docs/renders/lights_board_*.png`). To redo,
  build the scratch context first:

```
EDU450_PARTS=../drone_test/hardware/edu450_parts uv run --no-project --with cadquery \
  python /tmp/dt-esc-wiring/hardware/esc_wiring/esc_wiring.py <scratch dir> --preview
```

- Scratch data lost in the reboot, regenerate when needed:
  - The jlcparts catalogue snapshot (`https://yaqwsx.github.io/jlcparts/data/cache.zip` + `.z01`–`.z07`). Used only
    for checking LCSC numbers; the ones in `design.py` are already checked.
  - The TI datasheets, LM76005 (SNVSBK5A) and LMR36520 (SNVSBF0C). Their values are already in `design.py`.

## 2026-12-05 (D-11): M3 × 8 stack

- Stack shortened to M3 × 8 standoffs + 2 mm grommets (was M3 × 15): the ESC sits 7.0 mm lower.
- J4 (vertical GH) and J3 (now Cube POWER2 pigtail pads) moved to a notched rear tab beside the ESC; D5/R6 are on
  the tab too. See README "Stack and clearances" for why, and for the D-07 model checks.
- Routed: seed 9 (`build/route_n9.log`), 0 unrouted, DRC 0/0/0. Fab package regenerated.
- D-07's checks were run on a scratch copy of `esc_wiring.py` (/tmp/escw-check, not committed to esc-wiring-layout):
  STANDOFF 8, real board outline, real top-face arm ports. D-07 should fold those constants into the
  esc-wiring-layout branch.
- 2026-12-05 later: arm ports are 7-pin SM07B-GHS-TB (C495552), PDB-40A LED port pinout (1 VCC, 2 CLK_IN,
  3 DATA_IN, 4 CLK_OUT, 5 DATA_OUT, 6 NC, 7 GND), at y ±6.5. Re-routed after this; see README.
- Re-routed with the 7-pin ports: seed 6 (`build/route_p6.log`), DRC 0/0/0, fab and renders regenerated.

## 2026-12-05 evening (D-11): full-PnP redesign, ROUTING BLOCKED, John to run Freerouting

The board is redesigned for full JLC assembly: on-board RP2040, flash, crystal, LDO, USB-C, BOOTSEL and WS2812C
replace the RP2040-Zero. J1/J2 sit at the front corners, J3 on the rear tab. Placement: 0 problems; ERC 0; netlist
checked (76 nets, 133 parts). NOT routed and NOT DRC clean, so there is no new fab package: `fab/` still holds
the 7-pin RP2040-Zero board (commit b2c728c).

- `route.py` (D-11's grid router) stalls at 15-18 unrouted on this density, even with In1 routable, MCU-first
  ordering, local supply links and the decoupling under the RP2040. Latest logs: `build/route_y*.log`.
- Freerouting is the way through. The session's permission classifier blocked D-11 from running the jar (as it did
  D-08). **John, on the desktop:**

```
cd /tmp/dt-lights-board/hardware      # worktree of branch lights-power-board
K="flatpak run --filesystem=/tmp --command=python3 org.kicad.KiCad"
$K make_pcb.py place && $K make_pcb.py dsn                # writes build/lights_power_board.dsn (In1 = GND plane)
curl -L -o /tmp/freerouting-1.9.0.jar \
  https://github.com/freerouting/freerouting/releases/download/v1.9.0/freerouting-1.9.0.jar
# sha256 9084a4888937a7f31f857ecc12aa7a37407f51160e4d2892dff9c9bb47ae3102 (as downloaded by D-11 on 2026-12-05)
java -jar /tmp/freerouting-1.9.0.jar -de build/lights_power_board.dsn -do build/lights_power_board.ses -mp 100
$K make_pcb.py finish                                     # imports the .ses, adds silk, fills the pours
./make_fab.sh                                             # DRC first; Gerbers/drill/BOM/CPL only if it is clean
```

  Then send the DRC result (fab/drc_report.txt) back to a session for any clean-up and the renders.
- 2026-12-06: the two rear tab pieces and the USB notch became one solid rear extension, x ±12.6, 9.4 mm deep (a
  full-width one hits the BL/BR clips). J9 USB-C sits at its edge; SW1, J3, D5/R6 and J4 are on it. Placement
  0 problems. Still waiting for John's Freerouting run (commands above).

## 2026-12-06 (D-11): routed and JLC-prepared

- Freerouting result (manager session) repaired to 0 unconnected; JLC rules (`jlc_prepare.py`); thermal vias.
  R25 → 24.3 k (Cube rail 5.115 V, README "Output capacitance check"). Single-board fab regenerated, DRC clean.
- Left for John/manager:
  - `PANEL=1 ./make_fab.sh` for the panel (KiKit blocked in D-11's session).
  - JLCDFM.
  - Placement-preview rotations (ORDER.md §4).
  - The GH pitch.
- Never run `make_pcb.py place` on the routed board: it rebuilds the board from scratch and throws the routing away.
  Use `jlc_prepare.py` and `make_fab.sh` only.

## 2026-12-06 (D-11): USB4110 + POWER2 CLIK-Mate

- J9 is now the all-SMD GCT USB4110-GF-A (C5143397). J3 is now a CLIK-Mate 502494-0670 (C587930) on the extension's
  underside, mouth to the rear (1–2 +5V_CUBE, 3 NC, 4 CUBE_VSENSE, 5–6 GND). SW1, D5/R6, C7/R4/TP6 moved to suit.
- Only the rear nets were ripped and re-routed by hand with route.py (the rest of the Freerouting result is untouched).
- DRC with the JLC rules: 0 errors, 0 unconnected, 0 parity. Two npth_inside_courtyard findings are excluded by
  `jlc_prepare.py`: J9's pegs reach ~0.62 mm below the top face (GCT drawing) and stop ~1 mm short of J3.
  One warning remains: D5 differs from the library copy because its edge silk was trimmed.
- Open: whether JLC lists C587930 as basic or extended. KiCad's library has no 3D models for J9/J3, so the renders
  show their pads only.

## 2026-12-06 (D-11): basic-part pass

- C1592 → C15849 (1 µF 50 V), R22/R23 → 82 k/20 k (U1 5.13 V), R25 → 24 k (U2 5.167 V), R3 → 120 k (BATT2_VOLT_MULT
  13.0). Extended types 25 → 22 (ORDER.md §5 lists what was kept and why). C30 stays 47 pF (~3° less phase boost).
- DRC 0/0/0; verify_jlc_cpl.py 106/106. Board values changed in place (footprints unchanged, no re-place).

## 2026-12-06 (D-11): STOP, review blockers (do not order). Handoff state

Reviews: electrical /tmp/review-elec/, fab /tmp/review-fab/ (vip.py via-in-pad finder, pinnames.py JLC pin-name check).
Last good commits: cf28d50 (PCBWay pkg), 72cd459 (basic parts), 2946246 (CPL corrections). Worktree shared with D-14:
stage only hardware files.
Must-fix:
1. SW1 (LM76005 SW) is 0.15 mm, ~25 mm. NET_CLASS_OF in make_pcb.py lacks SW1/SW2. Re-place L1 so pad 1 sits at U1 SW
   pins 1–5 with a >= 2 mm pour; follow TI SNVSBK5A §10 (CIN incl. 47 nF at PVIN/PGND, BOOT cap at the pins).
2. SW2 (LMR36520) is 0.15 mm, partly on In1: make it short, >= 1 mm, on B.Cu (SNVSBF0C layout).
3. FB dividers + C30 at the FB pins; sense VOUT at the output caps; FB copper short and away from SW.
4. D4/D5 C2286: JLC pin 1 = ANODE, so drop the 180 correction; verify_jlc_cpl.py compares by pin name/function.
Should-fix: +5V L1→top caps via array >= 6; +5V_LED_SW to class width; In1 solid GND (move 13 nets off it);
every power net in NET_CLASS_OF + a width DRC rule. Recommend (don't change yet): fuse ahead of Q1, SMBJ30A
(+150k/10k, MULT 16). Fix F3 PTC claim in design.py:275.
ORDER: epoxy fill & cap ALL vias (~24 in pads), side tabs only within ~6 mm of corners, glue L1 (bottom), qty = boards.
Process: surgical placement edits (make_pcb.py place only if fully re-routing); power by hand/route.py; signals by
Freerouting (the manager runs it from a DSN I prepare); then DRC, verify, fab, renders, ORDER remarks <= 200/500 chars.
- 2026-12-06 later: power stages re-placed (layout.py POWER_STAGES; everything else frozen at its routed position),
  hand power copper in power_copper.py (locked), new classes Switch/LED + width DRC rules, In1 exported as a power
  layer. The board is placed + hand copper only: WAITING for the manager's Freerouting run on
  build/lights_power_board.dsn, then `make_pcb.py import`, repairs (never on In1), jlc_prepare, DRC, verify, fab.
  fab/ still holds the previous board's files until then.
