# Lights + power board, 6-layer (R6): fabrication and assembly review (fresh eyes)

Board: `lights-board/hardware/lights_power_board/build/final/lights_power_board.kicad_pcb`
(sha256 aaeae5a777c1…, matches the brief), with the .kicad_dru/.kicad_pro beside it. Reviewed 2026-12-07 from a copy
in `~/.cache/fabrev_r6/`. Nothing in the repo was written.

Coordinates are KiCad board mm (y down): x 77.8–122.2, y 79.5–120.5. The rear edge is y 120.5 (J1/J3/J9). The front
edge is y 79.5 (J2/J4/SW1).

## What I ran

- **DRC:** `kicad-cli pcb drc --severity-all --schematic-parity` on the copy.
- **Gerbers and drill:**
  - Re-exported with make_fab.sh's exact options and diffed against `fab/gerbers.zip`, ignoring date lines.
  - Refilled every zone with `ZONE_FILLER` and re-exported the copper to check for stale fills.
- **BOM/CPL:**
  - A cross-check against the board's footprints.
  - Every LCSC number checked against the cached EasyEDA records (`build/easyeda/`): MPN and package.
  - `verify_jlc_cpl.py`, run offline against the final board.
- **pcbnew scripts:**
  - via drill inside or touching pad copper, with paste;
  - courtyard intersections and body (Fab) gaps;
  - pad-to-pad gaps between parts;
  - copper and pour round the M3 and NPTH holes;
  - wire-pad nets against their silk;
  - J9's edge marker;
  - silk text sizes;
  - EP paste coverage;
  - DNP paste.
- **JLC pages read on 2026-12-07:**
  - PCB capabilities;
  - "PCB via covering";
  - the "Free via in pad on 6–20 layer PCBs with POFV" post;
  - "Minimum spacing for SMD components";
  - the PCBA pages (MOQ).

---

## Verdict: **FIX FIRST**

The Gerber set is complete and correct:

- 6 copper layers in the right order;
- byte-identical to the board, with current zone fills;
- 0 DRC errors (the 2 excluded J9 peg findings aside).

The BOM and CPL are 108/108 consistent, and every pin passes against JLC's own footprints.

**One blocker:** the order text contradicts the upload files on J4. The remark you paste tells JLC that J4 is a bare
wire pad with no part. The BOM and CPL place a GH3 connector there. That will at best put the order on hold for
an engineering question, and at worst leave J4 unfitted. It is a text fix.

The SHOULDs are:

- two different-net pad gaps (0.18 mm and 0.215 mm) that can bridge +5V to GND or MCU_TX to GND;
- the two 1.0/0.6 vias, which are outside JLC's fill range;
- the POFV remark, which should name the hole sizes;
- U2's exposed-pad paste, cut to about 36 %;
- the panel quantity unit.

---

## BLOCKER

### B1. J4 is an assembled GH3, but ORDER.md, the JLC remark and the PCBWay remark say it is a bare wire pad with no part

- **Where:**
  - `ORDER.md`:
    - line 6–7: "After regenerating, the CPL has … no J4";
    - line 60: "the J2/J4 wire pads";
    - line 70, **inside the remark to paste**: "Paste on the J1/J2/J4 wire pads is intended (no part)";
    - line 82, §3: "Not assembled: J1, J2 and J4 (Pi UART) are bare solder pads…".
  - `ORDER_PCBWAY.md`:
    - §3: "Not populated: J1, J2, J4";
    - the remark: "J1, J2, J4 and C10-C17 are not populated".
- **Evidence:**
  - The board has J4 = `JST_GH_SM03B-GHS-TB_1x03-1MP_P1.25mm_Horizontal`, top, (100.0, 82.55), 180°, LCSC
    C514175.
  - It is in `fab/jlc_bom.csv` ("Pi UART3 SM03B-GHS-TB(LF)(SN),J4,…,C514175") and in `fab/jlc_cpl.csv`
    (J4, Top, 180).
  - It is also in `pcbway_bom.csv` (line 50, "YES") and `pcbway_centroid.csv`.
  - README's J4 row and TODO.md both say J4 is now a GH3 plug. ORDER.md was not updated.
  - JLC's engineers read the remark. "J4 … no part" against a BOM line for J4 is a direct conflict.
- **Consequences:**
  - The order is put on hold, or J4 is left off.
  - John may also "correct" a right CPL during the preview, because ORDER says it should have no J4.
- **Fix:**
  - **JLC remark:** "Paste on the J1/J2 wire pads (and on the DNP pads C10-C17) is intended (no part)."
  - **ORDER.md:**
    - delete the header's "no J4" sentence;
    - §2 panel text: "the front edge carries J2's wire pads, J4's GH3 and SW1";
    - §3: J4 is assembled (GH3, top, front edge, mouth forward);
    - §4: add J4 to the preview table ("C514175: 6 pads, the 3 signal leads on the pads, tabs on the MP pads, mouth
      at the front edge");
    - update the placement counts: 108 = 63 top + 45 bottom.
  - **ORDER_PCBWAY.md:**
    - "Not populated: J1, J2, C10–C17";
    - "63 top, 45 bottom, 108";
    - fix the remark to match.

---

## SHOULD

### S1. Two different-net pad gaps that a paste bridge turns into a rail short or a dead UART

- **Evidence**, pad copper to pad copper on F.Cu (script):

  | Pair | Nets | Gap |
  |---|---|---|
  | U3.13 – C8.1 | GND – **+5V** | **0.215 mm** |
  | C9.1 – U4.13 | **+5V** – GND | 0.297 mm |
  | R8.1 – J4.3 | **MCU_TX** – GND | **0.180 mm** |
  | R7.1 – J4.1, R8.2 – J4.2 | same net | 0.175 mm |

  - The courtyards overlap: U3/C8 0.41 mm², C9/U4 0.33 mm², J4/R8 1.54 mm², J4/R7 0.63 mm². All are hidden by the
    blanket `courtyard_clearance -1mm` rule in the .kicad_dru.
  - JLC's "Minimum spacing for SMD components" table recommends **0.4 mm** from 0603 to SOP/SOIC. It has no row for
    connectors; 0603 to 0603 is 0.18.
  - The pads face each other square on, with only a 0.1 mm mask web between them.
- **Consequence:**
  - A bridge at C8 shorts the 5 V rail to GND at first power-up.
  - A bridge at R8 ties the RP2040's TX pin to GND.
- **Fix:**
  - Move C8 and C9 about 0.2 mm further from the TSSOP toes, giving ≥0.4 mm. Their decoupling loop gets only
    0.2 mm longer.
  - Move R7 and R8 about 0.15 mm south (≥0.3 mm to J4's pads).
  - Take these pairs out of the −1 mm rule so DRC guards them again.
  - If you would rather not re-route now, accept the risk knowingly. JLC's AOI usually catches bridges, and the
    first board should be checked for 5 V-to-GND resistance before power.

### S2. The two 1.0/0.6 vias are outside JLC's fill range, and the remark asks for "all vias" filled

- **Evidence:**
  - PTH drill tool T3 is 0.600, with 2 hits:
    - (81.00, 109.37), +5V_LED;
    - (94.90, 108.25), +5V_LED_SW.
  - Neither is in a pad.
  - JLC's via-covering page says epoxy-filled holes "should not exceed 0.5 mm … filling may be uneven or
    incomplete … no complaints accepted".
  - The POFV post gives 0.2–0.5 mm.
  - ORDER.md §2 lists only "0.5/0.3, 0.6/0.3 and 0.8/0.4". The board also has 0.6/0.4 ×8 (all in L1's pad 2) and
    1.0/0.6 ×2.
- **Fix, either of:**
  - Replace each 1.0/0.6 with two 0.8/0.4 vias (preferred; then the whole board fills cleanly).
  - Or write in the remark: "Epoxy fill and cap the 0.30 and 0.40 mm via holes; the two 0.60 mm via holes need
    tenting only."
- Also correct ORDER.md's via-size list.

### S3. The POFV remark should name the hole sizes and ask for production-file confirmation

- **Evidence:**
  - JLC's via-covering page asks for "the plugging diameter in the order remarks", for all vias of a given
    diameter, and for "Confirm production files" to be selected.
  - The POFV post marks 0.3 mm as the free size. 0.4 mm is inside the 0.2–0.5 range, but the free tier for it isn't
    stated.
- **Where POFV is load-bearing:** 78 vias have their drill inside or straddling SMD-pad copper. Paste is printed
  directly over many of them:
  - U1's windowpane apertures sit on the EP vias at y 98.2, 99.1, 100.9 and 101.8;
  - L1 pad 2 has 8× 0.6/0.4 under 4.1 × 4.1 mm of paste;
  - C28.1 has a 0.8/0.4 fully in the pad, with paste;
  - **C52.1 (0402, +1V1) has a 0.5/0.3 fully in a 0.54 mm-wide pad, with paste.** That 0402 tombstones if the via
    is left open.
  - **Partial (straddling) vias:** U2.1 ×2, U2 EP, U5 EP, Y1.2, D6.2, J3.5, J5.7, J5/J7 MP, SW1.2, R14.1, R23.2,
    R25.2, C20.2, C24.2, C32.2, TP5/C37.
  - Capped, all of these are fine. Open, they wick.
- **Fix:** remark text:

  > "Via covering: epoxy filled and copper capped (POFV) for ALL 0.30 mm and 0.40 mm via holes, including those in
  > SMD pads (78 vias are in or touching pads). Please confirm production files."

  Also tick "Confirm production files". Then check in JLC's file confirmation that the in-pad vias show as capped.

### S4. U2's exposed-pad paste is about 36 % (over-corrected from r5's 100 %)

- **Evidence:**
  - U2 pad 9 is 4 sub-pads of 1.21 × 1.55 mm, each with paste ratio −0.2 (margin −0.241/−0.310 per side).
  - That gives 4 × 0.73 × 0.93 = 2.71 mm² of paste on about 7.5 mm² of copper.
  - For comparison: U1 66 %, U5 65 %.
  - The EP vias are capped (S3), so there is nothing to wick. The usual 50–80 % target applies.
- **Fix:** set the ratio to about −0.1 (a 0.97 × 1.24 aperture, about 64 %).

### S5. Panel quantity unit and MOQ

- **Evidence:**
  - JLC's shortage guide says that for panelised orders "the quantity refers to the number of panels".
  - ORDER.md says "5 is JLC's PCBA minimum … 12 = 3 panels × 4". Typing 12 could order 12 panels (48 boards).
  - JLC lists Standard PCBA from 2 pcs, not 5.
- **Fix:** in ORDER.md, say "the quantity field counts panels (4 boards each): enter 3 for 12 boards; PCBA quantity
  can be fewer than the PCB quantity". Check the unit on the quote page before paying.

---

## NOTE

1. **Extended-part list is incomplete.**
   - ORDER.md §5 lists 22 types. C514175 (SM03B-GHS-TB, J4) is missing, so it is ≥23 (+$3).
   - C720477's library type is still unknown.
   - README still says 22 / $66.
   - Offline LCSC stock showed 0 for C495552 (4 per board), C720477 and C51499. Check JLC's live stock at
     checkout; JLC's part page didn't show a figure.
2. **Courtyard / pad gaps to U1 (bottom WQFN):**
   - C23 is 0.10 mm from U1 pads 4 and 7.
   - C22 is 0.13–0.19 mm from U1 pads 20–25.
   - JLC's table wants 1.0 mm from QFN to chip parts.
   - All of these pairs are the same net, or U1 NC pins 7 and 23, so a bridge is electrically harmless. Expect a DFA
     flag and some skew risk. It was kept for the switching loop, which I accept.
   - L2/U2 (r5 S2) now have a 0.275 mm body gap: closed, though the courtyard still overlaps 1.08 mm² under the
     −1 mm rule.
   - Prune the −1 mm rule to pairs that really need it.
3. **DNP pads C10–C17 have paste apertures.** They print solder domes on 16 bare pads. That is harmless, but JLC may
   query it, and it makes later hand-fitting slightly harder. Add them to the remark (B1 text) or drop their paste.
4. **J9 peg holes vs J3:**
   - The Ø0.65 NPTH holes at (95.91 / 101.69, 114.225) are **0.20 mm** from J3's top pads 1 (+5V_CUBE) and 6 (GND).
     That is exactly JLC's NPTH-to-track minimum.
   - NPTH registration can nick the pad toe. That is cosmetic unless it reaches the joint.
   - The pegs do not reach the top surface (jlc_prepare's 0.62 mm note), so J3's housing over them is fine.
5. **M3 holes:** GND pour sits at r 1.80 on all 6 layers, i.e. 0.20 mm from the hole wall. That is at JLC's minimum.
   - Raise it to r ≥ 2.1 (0.5 mm) to keep screw threads and NPTH tear-out off copper. GND vias at r 2.6 are fine.
   - The only non-GND copper is In2's +5V_CUBE track at r 2.29 at H4, which is inner and harmless.
6. **Order number:** "Specify a location" means a JLCJLCJLCJLC silk marker in the Gerbers. The board has none, so a
   remark asking for "on the rails" will be queried. Choose "Remove order number" (or let them put it on the rail
   if the form offers that).
7. **Layer order:** the job file and the names are standard KiCad (L1 gtl, L2–L5 g1–g4, L6 gbl) and JLC recognises
   them. Add one line to the remark anyway: "Layer order: F_Cu.gtl, In1_Cu.g1 (GND), In2_Cu.g2, In3_Cu.g3,
   In4_Cu.g4 (GND), B_Cu.gbl; JLC06161H-3313 stack-up."
8. **`build/via_in_pad.txt` miscounts:**
   - It counts U1's and U5's paste-only aperture pads as "F" copper pads, which gives the 13 "U1. (F, )" / "U5. (F, )"
     lines.
   - It lists vias twice where U2's EP is split into sub-pads.
   - It includes ring-only overlaps.
   - Distinct vias with the drill in or touching pad copper: **78**. Pass only copper-layer SMD pads (skip pads with
     no copper layer) in via_in_pad.py.
9. **Board ID silk reads "LPB R5"** on a 6-layer board that differs from the 4-layer R5. Make it "LPB R6".
10. **Hand-solder access, J1/J2:**
    - Both are on top at the edges and clear of tall parts. J1 runs from x 106.35; J3's MP ends at 104.28.
    - The GND pads are 0.8 mm from the 5.5 mm hex standoffs, and each has 3 via-in-pad into 6 layers of GND.
    - Solder the leads before the standoffs go in, with a ≥2.4 mm chisel at about 380 °C.
11. **Schematic parity** (not a fab issue):
    - 199 net-name conflicts ("/GND" vs "GND"), plus 10 "Exclude from BOM differs" (C10–C17, J1, J2).
    - The board isn't synced from the regenerated schematic, and anything that builds a BOM from the schematic (the
      KiKit panel path) would include the DNP caps.
    - Also: 9 dangling tracks and 2 dangling vias on power nets, and 7 silk overlaps. These are cosmetic.
12. **Board file's IPC-4761 via fields say filling/capping "no"** (`kicad_pcb` setup). The Gerbers aren't affected.
    Set them to yes so the board file (and any ODB++ export) agrees with the order.
13. **Stale mechanical exports:** `lights_power_board_outline_points.csv` (and presumably the .dxf/.step from
    2026-12-06 09:39) still place J3 on the bottom and J9 "at the rear tab notch". They are not in the upload, but
    regenerate them before anyone designs the frame from them.
14. **Panel tabs:** the corners are 1.5 × 1.5 chamfers, so the straight side edge runs from y 81.0 to 119.0. The free
    stretch per corner is 81.0–87.45 and 112.55–119.0 (6.45 mm), which fits "within 6 mm of the corners". Tab nubs
    stay clear of the J5–J8 mouths.

---

## r5 findings: status

| r5 | Status |
|---|---|
| B1 J2 silk polarity | **Closed.** J1 and J2: pad 1 (+) inboard, GND outboard; "+" and "−" silk beside the matching pads |
| B2 stale fab set | **Closed.** The zip equals a fresh export of the final board, and fills are current. ORDER's header text is stale (B1) |
| S1 J9 0.2 mm inside | **Closed.** The footprint's PCB-edge marker is at y 120.505, on the edge (120.5) |
| S2 L2/U2 touching | **Closed.** 0.275 mm body gap |
| S3 reflow/glue note | **Closed.** In the remark and §3 |
| S4 via statement | **Mostly closed.** Remark has no count, but the 1.0/0.6 vias remain and sizes aren't named (S2, S3) |
| S5 GND outboard | **Closed** |
| S6 silk | **Mostly closed.** Wire-pad labels now 0.25 stroke, references hidden, board ID added (NOTE 9). The FRONT-mark / arm-naming question is not a fab item; not re-checked |
| S7 remarks/panel | **Closed.** ASCII only; tabs on the side edges; same orientation; both-side fiducials. J4 text wrong (B1) |
| S8 copper under standoffs | **Closed.** Only GND within r 2.75 on the outer layers |
| S9 J4 hand-solder | **Moot.** J4 is now a GH3 |
| S10 extended count | **Open.** C514175 missing (NOTE 1) |
| NIT U2 paste 100 % | **Over-corrected** to 36 % (S4) |

---

## Checked and OK

- **Gerbers:**
  - 13 layers + PTH + NPTH + job file.
  - Copper L1–L6 = F / In1 / In2 / In3 / In4 / B. In1 and In4 are solid GND planes (87.6 % each).
  - The job file stack-up matches ORDER.md: 3313 0.0994 / core 0.55 / 2116 0.1164 / core 0.55 / 3313 0.0994;
    35 µm outer, 15.2 µm inner; 1.6 mm; ENIG.
  - Masks, paste, silk and Edge.Cuts are present.
  - No stale or 4-layer files. `fab_pcbway/gerbers.zip` is identical.
- **Rules against JLC's multilayer limits:**
  - track/space 0.10 (≥0.09);
  - vias 0.5/0.3 ×321, 0.6/0.3 ×22, 0.6/0.4 ×8, 0.8/0.4 ×25, 1.0/0.6 ×2, ring ≥0.10 (≥0.05);
  - via hole-to-hole ≥0.205 (≥0.2);
  - via hole to copper, inner layers included, 0.20 (≥0.2);
  - no component PTH, so the 0.3 inner-PTH rule doesn't apply;
  - copper to edge 0.30 (≥0.2 routed);
  - NPTH 0.65 and 3.2 (≥0.5);
  - capped vias ≥0.615 from any NPTH (≥0.45);
  - mask web ≥0.10, green;
  - silk text ≥1.0 mm / 0.18 mm stroke.
  - DRC with all severities: 0 errors apart from the 2 excluded J9-peg/J3 courtyard items.
- **Outline:** 44.4 × 41.0 with 1.5 mm chamfers. M3 holes at ±15.25.
- **BOM/CPL:**
  - 50 lines, 108 designators in both, no duplicates. Equal to the board's non-excluded footprints.
  - C10–C17, J1, J2, H1–H4 and the TPs are excluded.
  - Every LCSC number's cached MPN and package match the footprint, including:
    - C5143397 USB4110-GF-A;
    - C133065 / C514175 / C495552 GH 6/3/7;
    - C19077499 SMF6.0A SOD-123FL on D_SOD-123F;
    - C2866241 WQFN-30 4×6;
    - C408485 MWSA1004S;
    - C20625731 ABM8 3225.
  - `verify_jlc_cpl.py` offline against the final board: **108 ok, 0 failed, 0 unverified**. This includes:
    - QFN/WQFN/USON pin 1;
    - SOIC/TSSOP/HSOIC;
    - SOT-23;
    - diode and LED cathodes by pin name;
    - the crystal;
    - the GH and USB-C origins.
- **Sides:** 63 top, 45 bottom; all SMD. Reflow order and the L1 glue fallback are in the remark.
- **Fiducials:** none on the board. The rails are requested with fiducials and tooling holes on both sides.
- **Wire pads:** J1 VBAT_IN/GND and J2 +5V/GND match the silk.
