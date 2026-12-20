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

- ~~Finish routing, DRC, Gerbers/drill/CPL~~ done: `fab_jlcpcb/gerbers.zip`, `fab_jlcpcb/jlc_bom.csv`, `fab_jlcpcb/jlc_cpl.csv`.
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
checked (76 nets, 133 parts). NOT routed and NOT DRC clean, so there is no new fab package: `fab_jlcpcb/` still holds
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

  Then send the DRC result (fab_jlcpcb/drc_report.txt) back to a session for any clean-up and the renders.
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
  fab_jlcpcb/ still holds the previous board's files until then.

## RESUME (2026-12-06 ~16:00, D-11, before John's restart)

State: Freerouting run 4 imported on the re-placed board (build/lights_power_board.ses kept), hand copper redrawn
(power_copper.py), light branches wrapped (repair_unconnected.py light; LIGHT_BRANCH / FB2_SENSE / FB1_SENSE rule
areas), VBAT_IN given a second via, 3 power vias upsized to 1.0/0.6. Freerouting jar: ~/dev/swarmling/tools/freerouting/.
Helper scripts used this session are in build/ (run_pc.py = power_copper wrapper that prints exceptions, dupvias.py,
bigvia.py, light.py, unstitch.py); build/ is not committed.

DRC (JLC rules): 0 violations, 4 unconnected, 0 parity. Still open:
1. Unconnected: +5V_LED to C4 pad 1 (bypass, bottom under U5); QSPI_SD0 U5.53 -> U6.5; STATUS_DIN U5.27 -> D6.3;
   +5V_CUBE C5/C38 hold-up island (kit 0.6,-9.45) -> via (-0.1,-12.09). Neither Freerouting (runs 3, 4) nor
   route.py managed them; rip-up made it worse. Proposal: John finishes these 4 in KiCad's interactive router
   (push and shove), F/In2/B only, never In1; power nets at class width.
2. power_checks.py path failures (max-flow): VIN_PI, +5V_LED_SW, +5V_LED carry 1.18 A of 1.5 A: each crosses a
   single 0.8/0.4 via (IPC-2221 barrel, 18 um wall) between B/F and In2. Twin vias / 1.0/0.6 upsizing found no room at
   (4.21,1.79), (-0.36,-14.81) [+5V_LED_SW], (-20.06,3.18) [VIN_PI], (-15.67,7.44), (-10.09,-2.21), (-5.92,-10.92)
   [+5V_LED]. Options: reroute those three nets on F/B (no In2 dive), add vias by hand in KiCad, or accept with the
   manager/John (LED budget is <= 1 A; 1.5 A is the PTC hold).
   Note: power_checks inner-trace model changed to IPC-2152 (external curve on the 0.5 oz cross-section).
Then: make_fab.sh (all gates), renders, ORDER.md remarks (epoxy fill & cap ALL vias + via-in-pad count, corner-only
side tabs, glue L1, qty = boards), one commit with board + fab_jlcpcb/ + fab_pcbway/, report to the manager. No trailers.

## RESUME 2 (2026-12-06 ~16:40, D-11): run 5 imported; 6 items left for John in KiCad

DRC 0/4/0 + 1 clearance; power_checks fails only +5V_LED_SW (0.96 A of 1.5 A). In1 one piece, unsplit under
U1/U2/U5; no via holes < 0.2 mm; VIN_PI 1.5 A, +5V_LED 1.5 A, VBAT_IN 2.2 A, SW1 5 A all pass. Left for John
(KiCad push-and-shove, F/In2/B only, never In1; power at class width, 1.0/0.6 vias):
1. QSPI_SD2: U5.54 -> U6.3      2. QSPI_SD3: U5.51 -> U6.7      3. USB_DM_C: R30.1 -> J9 (track at kit 1.96,-18.66)
4. +5V_LED: C4.1 (bottom, kit -1.03,-4.47) -> any +5V_LED copper, 0.8 mm (LIGHT_BRANCH allows thinner if needed)
5. Clearance 0.10 mm (needs 0.15) on In2 at kit (4.53,-14.14): a +5V_CUBE stub vs a +5V_LED track
6. +5V_LED_SW R26.2 -> F3.1: re-route direct at 0.8 mm with 1.0/0.6 vias; the repaired path wanders via In2 to
   y -19.9 through four 0.3 mm-drill vias (0.96 A each)
After John saves: make_fab.sh (all gates), renders, ORDER.md remarks, one commit with board + fab_jlcpcb/ + fab_pcbway/.

## RESUME 3 (2026-12-06 ~22:10, D-11): R5 layout (plain outline, no tab) mid-reroute

R5 sources are in WIP commit 93b50b5 plus uncommitted BOM/doc/LIGHTS_BOARD edits. **The auto-mode classifier refused
writes to lights_power_board.kicad_pcb**, so all board work happens in `build/r5_work.kicad_pcb`. John either copies
it over the board himself or allows that write, at the end. Do not work around the refusal.
- Every gate script honors `LIGHTS_BOARD=<board>` (make_pcb BOARD_FILE, make_fab.sh, verify_jlc_cpl, pcbway_drawing).
  build/ has the .kicad_pro/.dru/.kicad_sch/lib-table copies next to r5_work, so the DRC schematic-parity check works there.
- build/r5_apply.py moved the parts and ripped only the affected nets. build/r5/lights_power_board.dsn (sha 6481cb56,
  615 protected items) went to Freerouting (-mp 40), run by the manager. Output: build/r5/lights_power_board.ses.
- Next: `build/r5_finish.py build/r5_work.kicad_pcb build/r5/lights_power_board.ses` (finish without the second
  add_silk), then `LIGHTS_BOARD=... build/lock_power.py`, repair_unconnected fix/light, `stitch_ground.py`,
  emi_checks, jlc_prepare, then `LIGHTS_BOARD=build/r5_work.kicad_pcb ./make_fab.sh`. Do NOT run power_copper.py: it
  removes the locked copper.
- Then: via-in-pad count (build/via_in_pad.txt) and the CPL placement count into ORDER.md, the parts price into the
  README, and C133065's JLC_CORRECTIONS/PAD_ALIASES confirmed by verify_jlc_cpl (both guessed from SM07B for now).
  Then one squashed commit, staged by path, no trailers.

## RESUME 4 (2026-12-07 ~05:30, D-11): reviews folded in, Q1/Q3/Q4 applied, DSN out for Freerouting

Still no writes to lights_power_board.kicad_pcb (John copies `build/r5_work.kicad_pcb` over it, or allows it, at the end).
- **Rebuild r5_work from scratch:** `cd build && ./run_pipeline.sh`. It runs r5_work_pre_review → r5_review.py (drags,
  review_moves.json + fixed moves incl. J1/J2/D9/C55/TP11, J2 footprint swap, new parts added, MP pads → GND, In2 and
  standoff keep-outs, rip-up) → vbat_in2.py (VBAT_IN on In2) → u1_ep_vias.py → silk_pass.py → DRC. Expected: 2
  violations (J9 npth_inside_courtyard pair, excluded by jlc_prepare), 102 unconnected.
- John's answers (2026-12-07): Q1 GND outboard on J1/J2; Q3 TVS yes (D9 SMF6.0A C19077499, 6.0 V standoff over the
  5.13 V rail), no USB/arm ESD, C55 1 µF VBUS cap; Q4 J2 at 4.0 mm pitch (x 8.4, clear of H2), bold "6S IN 25V" /
  "PI 5V OUT", knockout "+" block beside J1. TP11 moved over TP2 (front) to free J1's label row.
- `build/glyph_check.py <board>`: each polarity glyph's nearest pad carries the right net (ALL OK on r5_work).
- BOM/CPL dry run (scratch copy in /tmp): 107 placements, verify_jlc_cpl 107 ok; $17.51/board; 22 extended types.
- build/r5c's DSN stalled Freerouting at a modal "normalization of net 'GND' failed" dialog (no one to click OK).
  Cause: R19.2's GND stub (a 0.4 mm loop of 4 overlapping segments), found by ddmin with a headless loader
  (build/frprobe: `java -cp <jar>:. NormProbe <dsn>` prints the warning without a GUI). build/clean_tracks.py
  (now in run_pipeline.sh) fixes it and drops 43 zero-length segments.
- **DSN: build/r5d/lights_power_board.dsn**, sha256 8d116073…, from r5_work sha256 e27005fc…: loads with no
  normalization warning. Sent to the manager for Freerouting (`-mp 40`); .ses expected in build/r5d/.
- After the SES: `build/r5_finish.py build/r5_work.kicad_pcb build/r5d/lights_power_board.ses`, then lock_power,
  repair_unconnected, stitch_ground; S3/S4 (U1 input loop is 92 % on In2, needs ≥ 95 %; left-edge fence); J1.2/J2.2
  GND vias; check XIN ≤ 5 mm and QSPI ≤ 6 mm; power_checks, emi_checks, jlc_prepare, then
  `LIGHTS_BOARD=build/r5_work.kicad_pcb ./make_fab.sh`; via-in-pad recount; re-render
  docs/renders/lights_board_R5_final_{top,bottom}.png as the true final. Then one squashed commit.
- 2026-12-07 ~08:30: r5d .ses imported (build/post_route.sh: r5_work_pre_ses + ses → fix_via_drills → lock_power).
  26 unconnected (Freerouting hit -mp 40). Grid repair joins 12; 14 left incl. VIN_PI (F1 → U1 PVIN never routed).
  --ripup cascades: don't use. S3 decision pending with the manager: A = hand-route VIN_PI on F.Cu between the
  J6/J7 MP tabs and their pins + move the +5V_LED / LED_CLK vias out of U1's loop box (~95 %); B = shift U1+C23+L1
  ~1 mm inboard, C20/C21 hug PVIN 20-22 / PGND 24-26 (TI SNVSBK5A), F1 moved, then a continuation DSN (Freerouting
  wires unprotected, -mp 100). Datasheet text: /tmp/d11ds/ds.txt (pdftotext of TI's PDF).
- 2026-12-07 ~08:20: **S3 option B done in r5_work** (manager's choice). `cd build && ./s3_run.sh` rebuilds it from
  r5_work_routed_raw (the r5d import): s3_power.py strip (old SW1 / U1-input / L1 via array / FB1 drops, replayed
  from power_copper_before_s3.py) → s3_relayout.py (U1 stage +1.6 mm: U1 C22 C23 L1 C24 C25 R22 R23 R27 C30;
  C20 (-20.85, 1.0) / C21 (-20.85, -3.3) west of C22 on PVIN/PGND, F1 (-19.7, -7.0); C14 → top (-9.72, 0.52),
  C45 → (2.27, -3.23); copper translated/dragged, VIN_PI ripped) → s3_power.py draw (power_copper.u1_input /
  new 3x3 via array clear of C39 / sense drops) → s3_fixups.py (J7's dead +5V_LED via stub, 5 locked GND vias
  moved) → drc_rip.py loop (unlocked offenders) → clean_tracks. layout.py + power_copper.py updated to match.
  DRC: only the J9 NPTH pair; 43 unconnected; U1 EP vias 10.
- **DSN: build/r5e/lights_power_board.dsn**, sha256 75d1a795…, from r5_work sha256 68047d87… (copy:
  build/r5e_pre_ses.kicad_pcb). 431 protected items (hand copper only), r5d's router wires unprotected. NormProbe:
  read: OK. Sent to the manager for Freerouting at `-mp 100`.
- After the SES: `./post_route.sh r5e/lights_power_board.ses r5e_pre_ses.kicad_pcb`, relock hand copper from
  r5e_pre_ses, then repair, stitch_ground (left-edge fence), J1.2/J2.2 GND vias, checks, make_fab, renders.
- 2026-12-07 ~09:40: r5e import left 35 unconnected; grid repair made it worse (now honours keep-outs, 828d1da) →
  manager chose a **fresh route (r5f)**. `cd build && ./r5f_run.sh`: r5f_strip.py (r5e_pre_ses minus every
  unlocked wire) → r5f_hand.py (VCC1/BIAS1; VBAT Q1 → In2 east of U1's keep-out → y -8.3 → F1.1; FB1 sense lane
  → north of F3/TP7 → riser x -2.12 into L1 pad 2; GND vias at C55/C44; U6 turned 180° and all six QSPI hand-run
  on F.Cu; L1 pad 2 vias now 2x4 in its west half (power_copper.plus_5v updated); XIN on F.Cu to C39/Y1;
  XOUT/SWDIO/SWCLK to vias inside U5's pin ring — L1 pad 2 now lies under U5's north pins on B.Cu) → clean_tracks.
  DRC: J9 pair only, 152 unconnected. **DSN build/r5f/lights_power_board.dsn sha256 21b03ec8…** (r5_work
  1ff96c51…, copy r5f_pre_ses.kicad_pcb), NormProbe read: OK. Manager runs it at -mp 150.
- After the SES: `./post_route.sh r5f/lights_power_board.ses r5f_pre_ses.kicad_pcb`, then check the FB1 lane
  touches no other +5V copper, repair (keep-out aware), stitch + fence, checks, make_fab, renders.
- 2026-12-07 ~10:10: r5f imported (.ses d7995ad1): 24 unconnected → keep-out-aware repair → 12 (repaired copy
  build/r5f_repaired.kicad_pcb). r5f_post.py fixes U3's GND wall and the FB1 riser area. relock_hand.py locks only
  hand copper (incl. router-split pieces). **Continuation DSN build/r5g/lights_power_board.dsn sha256 a4229ee0…**
  (base r5g_pre_ses.kicad_pcb 69ec320d…), NormProbe OK, sent to the manager (-mp 100).
- After the SES: `./post_route.sh r5g/lights_power_board.ses r5g_pre_ses.kicad_pcb`, ./repair_run.sh, hand fixes.
- FB1 sense (manager 2026-12-07): after the r5e import, rip whatever router copper joins the lane end (-8.0, -6.4)
  and hand-draw a dedicated thin B.Cu run from there to L1 pad 2 (the output node at the output caps' via array,
  power_copper.py's original intent; TI SNVSBK5A 10.1 #3 / 10.1.1 #4: separate sense trace, away from noisy
  nodes), wrapped in FB1_SENSE. Check that the lane touches no other +5V copper on the way. C14's distance is in the README.
- 2026-12-07 ~10:40: **r5g imported** (.ses d56d50fb…, copy build/r5g_routed_raw.kicad_pcb): 23 unconnected.
  **J4 → GH3 SM03B-GHS-TB (C514175)** at (0, 17.45, 180), mouth forward, MP 0.35 mm inside the front edge. From above
  it reads G RX TX, so R8 (PI_RX) moved to (-0.82, 14.1, 0) under pin 2 and R7 (PI_TX) to (2.42, 14.1, 0) under
  pin 1; TP11 stays. `build/j4_gh3.py <board>` does the swap on the routed board: rips PI_TX/PI_RX, the unlocked
  MCU_TX/MCU_RX/RUN/BOOTSEL/LED_CLK copper in the J4 area and Q1's third VBAT_IN via (-0.7, 14.85) (it sat on
  J4's pins; the other two drop to y 13.1), hand-draws PI_TX/PI_RX, J4.3 → left MP and a GND via in front of
  each MP. Regenerate the .kicad_dru first (make_pcb.write_rules, COURTYARD_OVERLAP_OK gained J4/R7/R8/TP11).
  Copy build/r5g_j4.kicad_pcb. ./repair_run.sh → **13 unconnected** (build/r5g_repaired.kicad_pcb): +5V_LED_SW
  ×2 (F3/R26/TP11), +5V_LED ×2 (J8.1), LED_CLK (U3.2), BL_DAT_B, BL_CLK (C14), +3V3 C48, RUN, LED_DAT_BR,
  +1V1 C51, 2 GND islands. Next: hand fixes, then stitch + fence, checks, make_fab, renders.
- 2026-12-07 ~11:50: **power hand copper done, continuation DSN r5h.** All hand edits are JSON ops applied by
  `build/hand_ops.py <board> <ops.json>` (new copper locked; `area` op adds width-exception rule areas); the ops files
  are in /tmp/d11s (ops_power, ops_5v*, ops_vbat, ops_cube*, ops_fb1, ops_led, ops_tp11, ops_tri).
  - +5V_LED_SW: In2 hand lane (build/ledsw_lane.py, LED_SW_NECK area), 2×0.6/0.3 vias at R26, 1.0/0.6 at F3.
  - +5V (J2 3 A): locked In2 1.0 bridge C28→C29 with 0.8/0.4 vias (one in C28.1's pad, via-in-pad), a 0.74 F.Cu
    link L1 feed → C27 under C26.2 (C27_LINK area, new make_pcb exception), 4 vias at C29, 4 at J2.
  - VBAT: Q1-end via upsized to 0.8/0.4 plus a 0.8/0.4 twin at (-6.9, 6.6); F1 end 2×0.6/0.3.
  - Q1 VBAT_IN: 2×0.6/0.3 + 1×0.8/0.4 (was 3×0.3) — note for E-S1 in the review notes.
  - +5V_CUBE: In2 trunk widened to 1.04 mm (1.0 was 1.96 of 2.0 A).
  - FB1 sense diagonal by R22/C30 wrapped in a B.Cu FB1_SENSE area (the old track_width hit).
  - +5V_LED: router leftovers cleared; hand routes from the grid router build/myroute.py + build/mkops.py:
    F3 → J8 (B → In2 under the LED_SW lane → B across VBAT_IN → In2 east → via (19.2, -10.35) → J8.1),
    J5 off that trunk (In2 x 11 → via → F.Cu), J6 at 0.6 mm (LIGHT_BRANCH) through the In2 channel by F3,
    C4 at 0.3 mm (LIGHT_BRANCH). Ripped signals: LED_DAT_FR, LED_CLK, SPARE_GP8, BKP_PG, LED_DAT_FL, LED_DAT_BL.
  - **TP11 moved to the bottom at (-8.8, -10.9)** beside F3.1 / TP3 (0.8 mm B.Cu to F3.1): the Q4 spot over TP2
    only had a ~40 mm detour round J4. COURTYARD_OVERLAP_OK: ("TP3","TP11") replaces J4/R7-TP11. Asked the manager.
  - power_checks: every rail ok (VBAT 2.2, +5V 4.5, +5V_CUBE 2.0, +5V_LED 1.5, +5V_LED_SW 1.5). Open: In1 under
    U5 split into 2 pieces. DRC: J9 npth pair only, 24 unconnected (signals + 2 GND islands).
  - Two copper triangles (BL_CLK by R17, USB_CC1 by R31) tripped Freerouting's normalization; removed.
  - **DSN build/r5h/lights_power_board.dsn sha256 c9d4a671…**, base build/r5h_pre_ses.kicad_pcb 3e650fba…,
    NormProbe read OK. After the SES: `./post_route.sh r5h/lights_power_board.ses r5h_pre_ses.kicad_pcb`, then
    repair, stitch + fence, checks, make_fab, renders.
- 2026-12-07 ~14:30: **r5h imported; continuation DSN r5i.** Manager decisions: TP11 stays at (-8.8, -10.9) (README
  two-probe note done); flag C28.1 via-in-pad in the make_fab recount and fab review; In1 split under U5 fixed with
  the stitching.
  - `post_route.sh r5h/lights_power_board.ses r5h_pre_ses.kicad_pcb` → **20 unconnected** (build/r5h_routed_raw);
    fix_via_drills reset 17 Freerouting-new vias (restore_vias: 0 mismatches on pre-SES vias).
  - `./repair_run.sh` → 17 (build/r5h_repaired); hand grid-router loop (/tmp/d11s/fixloop.sh, target layer
    enforced, no rip-up cascade) → **9** (build/r5h_fix1): LED_DAT_FL, LED_DAT_BR, +3V3 C48.1, SPARE_GP4,
    SPARE_GP8, +1V1 U5.23 (all in U5's west fan-out, crowded by the J6 0.6 mm +5V_LED feed) + 3 GND islands.
  - r5_work = r5h_fix1 with 167 signal items unlocked (/tmp/d11s/unlock_sig.py) and the BL_CLK / USB_CC1 triangles
    the SES brought back removed. **DSN build/r5i/lights_power_board.dsn sha256 5ac7ea69…**, base
    build/r5i_pre_ses.kicad_pcb 5782f184…, NormProbe read OK, no normalization warnings.
    After the SES: `./post_route.sh r5i/lights_power_board.ses r5i_pre_ses.kicad_pcb`, repair, stitch + fence
    (In1 under U5), checks, make_fab (C28.1 flagged), renders.
- 2026-12-07 ~15:30: **r5i imported: still 9 unconnected** (post_route 9, repair_run 9; build/r5i_repaired, r5_work
  sha 4549d7c4…). Freerouting finished none of the 6 U5 signals (LED_DAT_FL, LED_DAT_BR, +3V3 C48.1, SPARE_GP4,
  SPARE_GP8, +1V1 U5.23). Grid-router rip-up made it 14 (a direct +1V1 C51 → U5.23 needs U5.22's +3V3 via, XOUT's
  via and the SWCLK/SWDIO B.Cu bundle); reverted. Cause: locked power copper boxes U5's fan-out in (In2
  +5V_LED_SW lane through U5's middle, In2 +5V_MCU on the west; B.Cu +5V diagonal over pins 22-25, J6 +5V_LED,
  +5V_CUBE). Asked the manager: (A, recommended) move the LED_SW lane off U5 + re-DSN with U5's signals ripped,
  (B) drop SPARE_GP4/GP8 and hand-finish with detours, (C) re-place C51/C48/LED resistors.
- 2026-12-07 ~16:00: **manager chose A: +5V_LED_SW lane off U5, DSN r5j.** In2 lane now (-1.2, 0.6) → (2.45, 0.6) →
  (3.85, -0.8) → down U5's east side x 3.85 (0.2 mm from VBAT_IN's x 5.3 trunk) → (3.3, -8.3) → west y -8.3 under
  U5's south row → (0.6, -8.9) → the old x 0.6 / y -13.05 run to F3 (ops /tmp/d11s/ops_lane2.json). Nothing on In2
  under U5's EP via field now. Neck unchanged (LED_SW_NECK). power_checks: 0 failures, +5V_LED_SW 1.5 A ok, In1 under
  U5 now 1 piece. Ripped every unlocked signal in (-9.9, -14.1)..(9.9, 6.1) except XIN/XOUT/XOUT_R, QSPI_*, USB_D*
  (23 nets incl. +3V3/+1V1 there); removed edge overlaps (LED_DAT_FR In2 by (10, -5.3), BKP_PG stub) and the
  USB_CC1 triangle at R31 again. 63 unconnected. **DSN build/r5j/lights_power_board.dsn sha256 4a0136f4…**, base
  build/r5j_pre_ses.kicad_pcb a8fb3298…, NormProbe read OK, no warnings. After the SES: post_route with r5j_pre_ses.
- 2026-12-07 ~17:30: **r5j imported 32 → repair 19 (worse): the x 3.85 lane sat on U5's east via column.** Manager
  approved A2 + hand fan-out. From r5j_pre_ses: VBAT_IN In2 trunk moved to x 6.23 (1.6 mm, 0.2 to +5V_CUBE; C44.2's
  GND via at (6.78, -2.45) dropped), ops build/ops_vbat2.json. Hand fan-out (build/fanout.py plans + validates against
  all-layer clearances; build/plan5.json → ops_fan5.json), all locked:
  - +1V1: U5.23 → via (-0.55, -1.3) → B to C51.1 and down x -0.08 to C52.1; U5.50 → via-in-pad of C52.1 (0.12, -6.2,
    filled + capped like C28.1); U5.45 → F inner link to U5.50 and F to C50.1 (C50.2/C49.2 GND link and the GND via
    at (-1.55, -6.35) removed).
  - +3V3: U5.1 → C43.1, U5.10 → C44.1, C48.1 → C53.1, U5.48/49 → via (-0.55, -7.83). QSPI_SS ripped so C48 is not
    boxed in.
  - Escape vias: SWCLK (-1.0, -1.8), SWDIO (-1.45, -1.25), SPARE_GP4 (4.73, -4.3), SPARE_GP9 (4.73, -2.0, in TP8's
    pad), LED_DAT_FR (-4.28, -4.6), LED_DAT_BR (-4.23, -7.6). No legal spot for MCU_TX/RX, SPARE_GP8, BKP_PG (east
    slots taken by R5/C43/C44 and the B +5V_CUBE trunk) or U5.22 (boxed by XOUT's and +1V1's vias): left to
    Freerouting on F.
  - power_checks 0 failures (VBAT_IN 2.2, LED_SW 1.5), In1 1 piece, DRC clean, 56 unconnected.
  - **DSN build/r5k/lights_power_board.dsn sha256 dc3d0ab8…**, base build/r5k_pre_ses.kicad_pcb 1c5daf61…, NormProbe OK.
- 2026-12-07 ~18:10: **r5k imported: post_route 23, repair 19** (build/r5k_repaired). Hand +1V1 / +3V3 decoupling
  intact, power/DRC/In1 clean. Still open round U5: west LED_DAT_FL/BR, +3V3 C47, RUN, SPARE_GP4; north SWCLK/SWDIO
  (escape vias placed but not joined), LED_CLK, BKP_PG, U5.22; east MCU_TX/RX, SPARE_GP8, QSPI_SS; plus BOOTSEL ×2,
  FL_CLK_B. Proposed C+ to the manager (move R13/R16/R34/C46/C47 west, R5/C43/C44 out from U5's east row, TP8, R9).
- 2026-12-07 ~21:40: **C+ applied on build/r5_work (from r5k_pre_ses), r5l DSN out.** build/c_plus.py moves C43
  (6.6, -7.5), C44 (6.6, -2.75), R5 (5.85, -5.15, 90°), R9 (6.6, -0.32), R34 (-6.0, -0.4, 180°, beside U5.26), TP8
  to the top at (9.9, -6.65) (no legal bottom spot); layout.py and README (TP7–TP9 row) follow. C43.1 / C44.1 are
  1.59 / 1.50 mm from U5.1 / U5.10. Hand fan-out build/plan7.json → ops_fan7.json (locked): +3V3 U5.1 → C43.1,
  U5.10 → C44.1 → R5.2, U5.42–44 → C47.1; LED_DAT_FL / BL / BR, STATUS_DIN, LED_CLK on F; MCU_TX escape via (4.925,
  -6.6); LED_DAT_BR via (-1.2, -6.0). For BL: R16.2's GND strap now runs north to the (-10.5, -4.3) via and C47.2
  has its own GND via at (-8.575, -7.0). Hand hops (locked): RUN U5.26 → R34.1 on F (ops_hop_RUN.json), BOOTSEL
  R33.2 → In2 at (7.4, -16.4), 1 via (ops_hop_BOOTSEL.json). Dropped R9.2's dead GND stub (a copper triangle that
  failed GND normalisation; R9.2 is on the F pour).
  - SWD: not reachable short. North of U5, F is closed by the +5V via column / y 5.92 strap and the crystal, B by
    L1, In2 by the +5V_LED_SW lane and the VBAT_IN trunk (moving the lane east was simulated: still 11 vias). The
    only short F path runs between Y1/C39's pads and was rejected. The manager chose fallback (1): Freerouting does
    SWCLK / SWDIO to TP12 / TP13 where they are.
  - power_checks 0 failures (VBAT_IN 2.2, LED_SW 1.5), In1 1 piece; DRC npth ×2 only; 48 unconnected (2 GND: C49.2,
    pre-existing). **DSN build/r5l/lights_power_board.dsn sha256 88a62f3b…**, base build/r5l_pre_ses.kicad_pcb
    03c06ec8…, NormProbe read OK, no warnings. After the SES: post_route with r5l_pre_ses, repair, then the final
    order (silk pass, stitching + fence, all checks, make_fab with C28.1 + C52.1 via-in-pad flagged, renders).
- 2026-12-07 ~22:10: **r5l imported (SES a271320f…): post_route 24, repair 18** (17 signals + GND zone self-item;
  build/r5l_routed_raw, build/r5l_repaired = r5_work). Closed: SWCLK, LED_CLK, SPARE_GP9, most +3V3, C49 GND. Open:
  LED_DAT_FR/BR/BL west end, FL_CLK_B, +3V3 U5.22→C45 and U6.8, MCU_TX, MCU_RX ×2, SPARE_GP4/GP8, BKP_PG ×3, RUN
  (to TP14 side), BOOTSEL north, SWDIO. Asked the manager: hand grid-router pass on the 17 vs a structural change.
- 2026-12-07 ~22:24 UTC: **hand pass on r5l (manager: In2 under U5 open to signals except the EP via field
  +0.2): 17 → 8 signal opens.** /tmp/d11s/fixloop2.sh (myroute + mkops, unlocked-signal rips only, revert if the count
  rises or DRC changes) closed and locked LED_DAT_BL, FL_CLK_B, MCU_TX (7 vias), RUN to TP14, BOOTSEL, MCU_RX (one
  pair), SPARE_GP4, BKP_PG (one pair), SWDIO; SWCLK still closed. A second sweep and a rip-and-reroute lookahead
  (fixloop3.sh) gained nothing. QSPI_SS: Freerouting had looped it under U5 on In2/B; ripped and hand-run on F
  (U5.56 → around C43 → U6.1, 8.2 mm; U6.1 → R33.1); SD1 / SD2 are already 6.85 / 6.23 mm, so the ≤ 6 mm guideline
  is not met by any of the three. Board build/r5l_hp_qspi.kicad_pcb = r5_work (sha 277fa803…).
  - Open: LED_DAT_FR (U5.38 escape via → its south chain), LED_DAT_BR (R19 → via (-1.2, -6.0)), MCU_RX (U5.3 → B
    trunk), SPARE_GP8, BKP_PG ×2 (U5.17 → R5.1 → B trunk), +3V3 U5.22 → C45 and U6.8.
  - Rule breaks left by Freerouting: +3V3 runs on In2 under U5 (spine C45 via (2.5, -2.9) → U5.48/49 → C46 side).
    Ripping it leaves U5.33/C46 with no legal route off In2 (tried; reverted). In1 under U5 is 2 pieces (Freerouting's
    vias + the SPARE_GP4 pair). GND F-pour islands to stitch.
- 2026-12-07 later: manager accepted QSPI 8.2 / 6.85 / 6.23 mm and keeps the +3V3 In2 spine under U5 (noted in
  reviews/2026-12-07-r5/electrical.md). **Gate before fab: In1 under U5 one piece.** Feasibility sent: Q1 can only go
  top rear-right (~(8.1, -12.85), 270°) after moving R6/D5, C48/C53, R33 and the local +5V_CUBE/MCU_TX/GND vias.
  Bottom rear is blocked by HOLE_KEEPOUT_BOTTOM (7.3 mm) and J9. Est. 6–8 h, frees ~5–6 of 8. 6-layer est. 7–9 h, low
  risk. Waiting for John's choice.
- 2026-12-07 late: **Q1 to the rear (John: 4 layers), placement done, blocked on VBAT.** `build/q1_rear.py <in> <out>`
  (gitignored) places Q1 (8.1, -12.55, 270, top) and D1 (13.35, -8.9, 180). It puts C53 at (2.45, -12.0, 0), 1.3 mm
  from U6.8, after moving the +5V_LED via (2.85, -11.7) → (4.4, -11.7). It searches the rest: R33 (10.43, -6.8),
  D5 (-11.4, -18.94, 270, rear edge), R6 (-13.83, -19.65), R1 (12.48, -11.0), C48 (-5.83, -4.45; it is the U5 IOVDD
  48/49 decap, was ~6.5 mm away before too), TP8 (20.45, -1.1, bottom), C16 (20.4, -14.05). Backup of the pre-move
  board: build/r5m_pre.kicad_pcb (= r5l_hp_qspi). r5_work now has the move plus hand copper:
  VBAT_IN J1.1 → Q1 5–8 on F (0.6 bar + 2 × 1.2 stubs, 2.2 A ok); +5V_LED re-hopped north of Q1 (via 1.0/0.6
  at (10.5, -11.7)); +5V_CUBE In2 → F trunk with 2 × 0.4 vias at (4.35, -15.8) / (5.25, -15.75) (2.0 A ok).
  DRC npth ×2 only, 41 unconnected.
  - **Blocker:** VBAT from Q1's sources (north edge, y -10.08) to the west trunk (-6.9, -8.3). With the rear band as it
    is (+5V_LED / +5V_LED_SW / +5V_MCU / +5V_CUBE In2 trunks, J9 / C5 / C38 on B), the grid router finds no path at
    0.6 mm on any layer. At 0.4 mm the only path is In2 x 6.75 north past U5's east side, then B across the front
    to x -6.7. Asked the manager.

## RESUME 5 (2026-12-07 ~16:30, D-11): 6 layers (John chose option C), DSN r6a out for Freerouting

- The Q1-rear move is dropped. Its board is kept only as history: build/r5m_q1rear_abandoned.kicad_pcb and build/q1_rear.py.
  r5_work is back to r5m_pre (= r5l_hp_qspi, 277fa803).
- Stack: F / In1 GND plane / In2 signal + power (unchanged lanes) / In3 signal / In4 GND plane / B.
  - JLC 1.6 mm 6L stack ("no requirement" default, same shape as JLC06161H-3313): F 35 µm / 3313 prepreg 0.0994 /
    In1 15.2 µm / core 0.55 / In2 / 2116 prepreg 0.1164 / In3 / core 0.55 / In4 / 3313 0.0994 / B.
  - Inner copper 0.5 oz. Multilayer track/space 0.09/0.09. Via 0.15 drill / 0.25 pad minimum.
  - Inner-layer PTH hole to copper 0.3 (this board has no PTH pads).
  - POFV (epoxy filled + capped) is JLC's default for ≥ 6 layers. No HASL on 6L, so ENIG as before.
  - Sources: jlcpcb.com/impedance and jlcpcb.com/capabilities/pcb-capabilities, read 2026-12-07.
- `build/to_six.py <in> <out>` sets 6 layers on the routed board and keeps all footprints and copper:
  - In4 gets a copy of the In1 plane; In3 gets a GND pour like In2's.
  - IN3_KEEPOUT_U1_HOT / U2_HOT copy the In2 hot-loop keep-outs; IN3_KEEPOUT_FB1/FB2_SENSE forbid tracks under the
    feedback copper.
  - Output is build/r6_work (+ .kicad_pro/.kicad_prl/.kicad_dru; the .dru adds JLC's inner PTH 0.3 rule).
- `build/rip_nets.py` ripped LED_DAT_FR, LED_DAT_BR, MCU_RX, MCU_TX (7-via detour), SPARE_GP8, BKP_PG, SWCLK, SWDIO
  (long SWD), BOOTSEL (102 mm), RUN (74 mm / 6 vias) and FL_CLK_B (6 vias).
- USB_CC1 was redrawn clean: a doubled B run and an F triangle at R31 broke Freerouting's normalisation.
- make_pcb.py: 6 layers, In1 + In4 as DSN "power" planes, GND pours on In2/In3/F/B.
- **DSN build/r6a/lights_power_board.dsn sha 262740f8…, base build/r6a_pre_ses.kicad_pcb da73e7fe…, NormProbe read
  OK with no warnings.** DRC npth ×2 only, 19 unconnected.
- After the SES: `./post_route.sh r6a/lights_power_board.ses r6a_pre_ses.kicad_pcb`, repair, then:
  1. Tooling: DRU, power_copper, stitch_ground (In1 + In4), power_checks, emi_checks (In3 under SW / FB),
     jlc_prepare, make_fab.sh (6 gerber copper layers), README stack, ORDER.md, render_stack / stackup.png.
  2. In1 / In4 one piece each, then the final order.
- 16:30: tooling for 6 layers is done (WIP 7919e2c).
  - power_checks: In1 + In4 planes; In4 also checked under the U1/U2/U5 EPs.
  - emi_checks: pours on F/B/In2/In3; hot loops need ≥95 % GND on In2/In3/In4 and no In2/In3 tracks; new section 5
    for FB1/FB2 vs In3.
  - stitch_ground: bonds In2/In3 pour fragments too.
  - route.py / repair_unconnected.py: route on F/In2/In3/B; In1 / In4 never routed.
  - make_pcb: STACKUP + write_stackup() (text-injected, KiCad's Python can't edit it), called by jlc_prepare; .dru
    gets JLC's inner PTH 0.3 rule.
  - make_fab.sh: 6 copper layers in the Gerbers, plane renders for all six.
  - README / ORDER / ORDER_PCBWAY: stack updated; stackup.png label updated.
  - **build/r5_work is now the 6-layer board** (= r6_work = r6a_pre_ses, da73e7fe…), so post_route.sh / repair_run.sh /
    hop.sh work unchanged. 4-layer backups: r5m_pre / r5l_hp_qspi.
  - power_checks on it: 0 failures, In1 and In4 each one piece (In1 under U5 too).
  - emi_checks: hot loops / FB clear; pour fragments and stitching wait for stitch_ground at the end.
  - Waiting on the manager's Freerouting run on r6a.
- 2026-12-07 ~18:00: **r6a imported (SES 32fe8a85…): post_route 12, repair 10, hand pass → 6** (4 signals + 2 GND
  F-pour self items at (-20.7, -20.5), which stitching handles).
  - Board: build/r6a_hp_now.kicad_pcb = r5_work, d19fb81b….
  - Hand pass: MCU_RX, FL_CLK_B, LED_DAT_BR, BKP_PG R5 → U2 closed on In3.
  - Tool fixes: /tmp/d11s hop.sh has RAW=1 (unsmoothed path) and FORCE; myroute / mkops / hand_ops / dumpcu know
    In3; areas6.json.
  - Detours are gone. SWCLK 12.5 mm / 0 vias, SWDIO 13.4 / 2, RUN 37 / 3 (was 74 / 6), BOOTSEL 52 / 2 (was 102 / 4),
    MCU_TX 36 / 2 (was 7 vias), MCU_RX 24 / 2, FL_CLK_B 22 / 3.
  - Open, each in a pocket with no via spot:
    - U5.22 +3V3: +1V1 / XOUT vias under U5, the pin-19 GND strap, the EP.
    - U5.17 BKP_PG → R5: LED_CLK on F over the north row; In2 +5V_LED_SW and B +5V under it.
    - U5.11 SPARE_GP8: GP9 / +3V3 via column at x 4.75 and the VBAT_IN In2 trunk at x 5.2–7.2.
    - U6.8 +3V3: U6's GND strap and QSPI_SS to its south.
  - power_checks: only **In1 and In4 under U5 split into 4 pieces**, from Freerouting's vias in the pad-ring band
    (XOUT, +1V1, SWDIO at y -1.3). Asked the manager.
- 2026-12-07 ~18:45: **manager OK'd (a)–(d); all four closed, DRC clean (npth ×2 only), unconnected 2 = the GND
  F-pour self items.** Board build/r6a_d2.kicad_pcb = r5_work (steps saved as r6a_a1/a2/b1/b2/c2/d1). Edits are
  /tmp/d11s/edit.py ops (del / delbox / mvvia / trk / via; removals applied last, or KiCad's iterator crashes).
  - (a) Via slivers: SPARE_GP4 (-2.65, -1.8) → (-2.65, -1.95) (In2 dogleg round the SWDIO via), MCU_TX
    (2.41, -5.76) → (2.2, -5.3), LED_DAT_BR (-0.9, -5.9) → (-0.75, -5.95). Antipads now overlap or clear 1.35 mm.
    U5.22: +1V1 via (-0.55, -1.3) → (-0.85, -1.35), with its B run re-drawn down x -0.85, so +1V1 is +0.43 mm and
    gains no vias. XOUT via (0.2, -1.3) → (0.45, -1.3), jogging east under XIN's pad; XOUT is 0.03 mm shorter.
    Pin 22 runs 0.2 mm F to a via at (-0.2, -1.3), then In3 to the C45 +3V3 via (2.5, -2.9).
    In1 and In4 under U5 are each 1 piece; power_checks 0 failures.
  - (b) LED_CLK stays on F, moved north: pin 18 → y 0.6 → R9.1. That frees a via at (4.1, 0.1) for BKP_PG, which
    then runs In3 round MCU_TX's south end to the R5 In3 run. LED_CLK never crosses In2 (it's F only).
  - (c) U6's EP (pad 9) has no net in design.py, so it got no vias (that would need a schematic change). U6.4 GND
    already has a via 0.85 mm away. The west GND strap (2.5, -10.6) → C49.2 is gone, and C49.2 has its own via at
    (-2.5, -9.2), the only spot clear of the In2 +5V_MCU diagonal. U6.8 runs straight south 2.9 mm on F to the +3V3
    trunk at (1.41, -13.39). **C53 (the flash decap) is still at (7.6, -10.2), about 9 mm of copper from U6.8.**
    A spot search (tracks as obstacles) found no legal 0603 spot within 3 mm of U6.8 on either side; R29/R30/R33
    and the +5V_LED via (2.85, -11.7) fill the pocket. Told the manager.
  - (d) SPARE_GP8 at 0.1 mm: the GP9 via went (4.72, -2.0) → (4.72, -1.55) and the GND stitch via (4.8, -0.88) →
    (4.85, -0.75). The route runs F through the corridor and between C44's pads, then In3 north, then B to TP9:
    22.4 mm, 2 vias. TP9 is kept.
  - Gotcha: board.Save(<other name>) rewrote that board's .kicad_pro with default netclasses (499 clearance errors).
    Restored r5_work.kicad_pro from r6_work.kicad_pro. Copy the pcb first and save in place.
  - Next: the finish (stitch_ground, checks incl. the U2 input loop at 94 % on In1–In4 from vias in the loop box,
    silk, jlc_prepare, make_fab, bonding numbers, renders, squash).

## RESUME 6 (2026-12-07 ~18:00, D-11): 6-layer board closed, fab outputs written, awaiting independent review

**Final board: build/final/lights_power_board.kicad_pcb** (sha256 aaeae5a7…, plus .kicad_pro / .kicad_dru /
.kicad_prl / .kicad_sch beside it). John or the manager copies these over the project files; nothing writes the main
board. fab_jlcpcb/ and fab_pcbway/ come from that copy (make_fab.sh, LIGHTS_BOARD=build/final/lights_power_board.kicad_pcb).

Gates: DRC 0 violations / 0 unconnected / 0 footprint errors (the 2 J9 peg exclusions); power_checks 0 failures;
emi_checks 0 failures; glyph_check ALL OK; verify_jlc_cpl 108/108; parts $17.85/board.

After the (a)–(d) hand fixes (entry above), the finish found and fixed:
- **Two hidden GND opens.** The r6a "2 GND F-pour self items" were C48.2 and C50.2 on via-less pour islands;
  stitching unpoured them and exposed it. C50 is turned 180° (layout.py 270°): +1V1 now lands on its north pad
  straight from the y -8.5 run (shorter), and its south GND pad runs on F to C49.2's via. C48 (6.0 → 6.28) and C53
  (7.6 → 7.85) moved east so QSPI_SS runs straight down at x 5.6 west of C48 (U5 → U6 part 7.7 mm, was 8.2),
  which opens C48.2 to C53.2's GND. A third island (C44.2 / R19.2 / U4.1, one via) got a second GND via at
  (9.55, -2.0).
- **U2 input loop 94 % → 96 %** on In1–In4: the +5V_LED via at (19.17, 2.57) carried nothing (F-only stub), removed.
- **Dead signal stubs pruned** (build/prune_stubs.py): LED_CLK on In2 / F, LED_DAT_BL, BL_DAT_B, BL_CLK, SPARE_GP4's
  dead via (4.72, -4.3). Power-net leftovers are untouched (locked; see the review notes).
- Schematic regenerated (make_schematic.py): it still had J4 as wire pads, so check_netlist failed.
- make_fab.sh now empties fab_jlcpcb/gerbers before export (the old 4-layer set was being zipped in with the new one) and
  writes build/via_in_pad.txt with the new via_in_pad.py.

Ground bonding (board 1815.9 mm²): In1 87.6 % 1 piece, In4 87.6 % 1 piece, In3 78.9 % (6 pieces), In2 64.6 %
(5), B 48.4 % (14), F 44.4 % (13); every pour fragment ≥ 2 GND vias, ≤ 4.8 mm to a via. Vias 378: 250 GND
(61 fence within 1.5 mm of the edge, longest gap 27 mm), 128 other. Sizes 0.5/0.3 ×321, 0.6/0.3 ×22, 0.6/0.4 ×8,
0.8/0.4 ×25, 1.0/0.6 ×2 (ask JLC about plugging 0.6 mm holes, ORDER.md). Via-in-pad: 124 instances
(build/via_in_pad.txt), including C28.1 / C29.1 (+5V 0.8/0.4) and C52.1 (+1V1).

Review notes for the independent electrical / fab reviewers:
- U6's exposed pad (pad 9) is left with no net: the W25Q16JV allows it to float. U6.4 GND has a via 0.85 mm away.
- **Flash decap C53 is about 9 mm of copper from U6.8.** No legal 0402 or 0603 spot exists within 2 mm, and the
  manager said not to move R33 / R29 / R30 for it.
- C48 (IOVDD 49 / USB_VDD 48) sits about 4 mm from U5 pins 48/49, on the same +3V3 trunk as C53.
- U5.22 IOVDD reaches C45 through a via, a 3 mm In3 run and C45's via (no F path past the +1V1 / XOUT vias).
- LED_CLK stays on F (moved north to y 0.6). BKP_PG U5.17 → R5 runs on In3 round MCU_TX's south end (41 mm,
  6 vias across the whole net). SPARE_GP8 is 0.1 mm wide, 22 mm, 2 vias, through the 0.3 mm corridor at x 4.75.
- Crystal: XIN 6.03 mm, XOUT_R 4.70 mm, XOUT 14.8 mm (U5 → R28, through B and back on F; unchanged from r6a).
  QSPI SCLK 3.0, SD0 2.0, SD1 6.9, SD2 6.2, SD3 3.8, SS 10.2 incl. the R33 branch.
- DRC warnings left (not errors): 7 bottom silk overlaps between part outlines, and dangling stubs on locked power
  copper: +5V F at (-3.83, 1.4 / 3.0), a +5V via at (-8.8, 6.7), a +5V_LED via at (-15.7, 7.4), VBAT B at (7.33, 13.72)
  and (2.17, 18.76), a GND stub at (6.78, -7.2) and (-18.16, 2.5), a +3V3 In2 stub at (-5.6, -15.8).
- Renders: docs/renders/lights_board_R5_final_{top,bottom}.png; planes: build/plane_*.png.

## RESUME 7 (2026-12-07 ~19:10, D-11): r6 review fix pass done, build/final regenerated

**Final board: build/final/lights_power_board.kicad_pcb** (+ .kicad_pro/.kicad_dru/.kicad_prl/.kicad_sch). Still no
writes to the project board: John or the manager copies build/final over the project files. Work copy
build/r5_work (= final); step backups build/r7_a0…a6, r7_b0/b1, r7_c0…c8 (gitignored).

Gates on build/final: DRC 0 / 0 unconnected / 0 parity (schematic regenerated); power_checks 0; emi_checks 0;
glyph_check ALL OK; check_netlist 76 nets / 139 parts; verify_jlc_cpl 120/120 (72 top, 48 bottom); $18.08/board.
Renders: docs/renders/lights_board_R6_final_{top,bottom}.png.

Done (manager's r6 list + John's ESD decision):
- E-S1/S2: BL_CLK / FR_CLK stubs cut; C14 0402 on B under J7.2 (via), C10 0402 top (branch 4.05 mm, no nearer top
  spot). C10–C17 fitted (47 pF C0G; 33 Ω × 47 pF ≈ 1.6 ns vs a 2.5 µs bit at 400 kHz).
- ESD: U8 USBLC6-2SC6 (C7519) on B between J9 and R29/R30; pins 4/6 open (bonded to 1/3). CPL needs +270°
  (make_bom JLC_CORRECTIONS, verified pin by pin).
- E-S3: C56 100 nF on B under U5.48/49 (GND by B track to C52's via; no via-in-pad spot); C57 100 nF top directly
  under U6.8 with a GND via in its pad (U6 +3V3 drop rerouted west at x 0.8 to the (0.6, -14.2) via; the east J9 VBUS
  pad now has a via in pad at (1.25, -12.85) and an In3 run to the west VBUS path). C53 stays as flash bulk.
- E-S4: C47 → 1 µF (≈3.3 mm of copper to U5.44); 5 more 0.5/0.3 GND vias in U5's EP (6 in all).
- E-S5: +5V_CUBE In2 widened to 1.5 mm where it fits (south of y -12.9); the rest stays 1.0–1.04. **VBAT stays
  0.8 mm on In2: no room.** Its run sits on the edge of the U1 hot-loop keep-outs (In2/In3, x ≤ -7.4, y ≥ -7.6), between
  GND/+5V_LED via columns, and a parallel In3 run is blocked by the FB1-sense In3 shield keep-out. power_checks passes
  (2.2 A); the review's own note: LED budget ≤ 1 A, keep the firmware LED limit well under F3's ~1.1 A derated hold.
- Minors: C58 100 nF on RUN (top, at the RUN via (-4.35, -3.74), ~4 mm from U5.26: no legal spot nearer); U4 GND via
  (15.35, -1.8) by pin 7 (lands in U2's EP on B, GND). XOUT and the J1 gap (footprint change) not done.
- F-S1: C8/C9 +0.2 mm (0.41 mm to the TSSOP toes), R7/R8 -0.12 mm (0.30 mm to J4); +5V vias (0.95, 12.98),
  (1.6, 12.81), VBAT_IN via (-1.55, 13.05), GND via (11.2, 5.6) moved to suit. Courtyard pairs kept (margins touch).
- F-S2: both 1.0/0.6 vias → 0.8/0.4 pairs. F-S4: U2 EP paste ratio -0.1 (make_pcb EP_PASTE_RATIO too).
- F-B1/S3/S5 and notes: ORDER.md / ORDER_PCBWAY.md (J4 assembled, counts, 24 extended types, remark, POFV wording with
  97 in-pad vias, layer-order line, panel quantity, "Remove order number"); README; bottom silk "LPB R6 6L".
- via_in_pad.py skips copper-less paste pads and prints one line per via (111 vias touch pad copper; 97 by drill).
- Gotcha: build/prune_stubs.py removes live copper when a track ends off-centre on a pad or a via sits in a pad
  (it took the U8 D+ link, the J9 east VBUS and the +3V3 trunk via). Only use it on a temp copy and read its output.
- Not done (optional items): M3 GND clearance r 2.1, IPC-4761 fields, stale mechanical exports, B.Cu hot-loop check,
  edge-fence wording.
- 2026-12-07 ~19:40: confirmation review said ORDER. Last items done: C56 moved 0.23 mm west (x -0.98), so C52.1
  (+1V1) to C56.2 (GND) is 0.253 mm (was 0.145). New gate pad_spacing.py (make_fab.sh): SMD pads of different parts on
  different nets ≥ 0.2 mm, courtyards ignored; U1 NC pins 7/23 vs C23/C22 are the named exceptions. ORDER_PCBWAY 52
  fitted lines; ORDER.md: live-stock check for C720477 / C495552 / C51499. build/final regenerated, fab rerun.

## RESUME 8 (2026-12-12, D-31): R6 committed, independent review ORDER

- The 2026-12-08 work was build/final copied over the project files (never committed) plus two C58 property texts
  hidden on F.Silkscreen; no re-route. Committed as the R6 board; the tracked board before that was the old
  rear-extension layout (15 unconnected). The .kicad_pro had picked up r5_work's names; renamed back.
- Zones refilled and saved (`kicad-cli pcb drc --refill-zones --save-board`; one B.Cu fill near C56 had been stale).
  make_fab.sh: DRC 0/0/0, power / EMI / pad spacing 0, CPL 120/120, $18.08.
- Independent review 2026-12-12: ORDER. Applied: tab window 2–6 mm from the corner chamfers (In2 +5V 0.6 mm from the
  edge at the front-left chamfer), PCB-quantity wording, panel ≈ 105 × 84, no via count in the remark, accepted
  tight pad gaps listed, green mask. Notes left: D6 WS2812C data margin (≈3.2 V V_IH after two Schottkys; swap D8 for
  a 1N4148 if it misbehaves), schematic parity warnings (net-name prefixes, fields) not affecting fab.
- Stock (JLC BOM match 2026-12-13): U2 C1858395 1/5, U3/U4 C36365 2/10. Drop-ins checked pin by pin (datasheets +
  JLC footprints): LMR36520ADDAR C2879422 (auto PFM; regulation −1.5/+2.5 % at light load → 5.09–5.30 V),
  74AHCT125T14-13 C176917. John's decision; not applied.
