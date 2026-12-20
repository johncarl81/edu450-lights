# R5 lights + power board: fabrication, assembly and mechanical review (fresh eyes)

Board: `lights-board/hardware/lights_power_board/build/r5_work.kicad_pcb` (placement final, ~53 connections unrouted).
Reviewed on 2026-12-07 from a copy in `/tmp/r5-review-fab/`. Nothing in the repo was written.

Coordinates are KiCad board mm (y down). The board spans x 77.8–122.2 and y 79.5–120.5. The rear edge is y 120.5
(J1/J3/J9) and the front edge is y 79.5 (J2/J4/SW1).

What I ran:
- `kicad-cli pcb drc` (all severities, parity)
- drill export
- `kicad-cli pcb export pos`, then `make_bom.jlc_placement`, giving a fresh R5 CPL and BOM in `/tmp`
- the repo's `verify_jlc_cpl.py` against that CPL, with C133065's JLC footprint fetched into a `/tmp` cache
- a pin-NAME comparison of the KiCad schematic pins against JLC's symbol pins
- pcbnew scripts for via-in-pad, courtyard and body overlaps, copper round the M3 holes, silk, paste and zone
  connection

---

## BLOCKER

### B1. J2 (Pi 5 V) silk polarity is reversed relative to the copper

- **Where:** J2, front edge, (109.0, 81.75), rotation 0.
- **Evidence:**
  - The footprint `WirePads_SMD_2x_P3.1` has pad 1 at −1.55 mm. At rotation 0 that puts pad 1 = **+5V at x 107.45
    (inboard)** and pad 2 = **GND at x 110.55 (outboard)**.
  - The silk is "−" at x 107.45 and "+" at x 110.55, so **"+" sits over the GND pad**.
  - `layout.py:66` says "laid out as J1: pad 1 (+) outboard at x +10.55". J1 does that because it is at 180°. J2
    was left at 0°.
  - README, J2 row: "+ = +5 V to the Pi, outboard at x +10.55". The copper doesn't match.
- **Consequence:** if the Pi lead is soldered per the silk, the Pi's 5 V pins get GND and its GND pins get +5.13 V.
  That is reverse polarity straight into the Pi 4 rail, which has no protection on the GPIO-header 5 V pins.
- **Fix, before the autorouter run** (J2's pads are symmetric, so only the hook-up changes):
  - Either set J2 to 180° in `layout.py`, or (preferred, see S5) keep J2's copper as it is and make **GND outboard
    on both J1 and J2**. That means turning J1 to 0° and changing both silk labels to "+ 6S −" / "+ 5V −".
  - Then re-check by script that each "+" glyph sits within 1 mm (in x) of the pad whose net is VBAT_IN / +5V.

### B2. The upload set in `fab/` (and `fab_pcbway/`) is the pre-R5 board, and ORDER.md tells John to upload it

- **Evidence:**
  - `fab/jlc_cpl.csv` places J3 on the **Bottom** at (100.0, −123.93), J9 on the **Top**, J4 as an assembled part
    and SW1 at (108.9, −124.0). The R5 board has J3 on top at (98.8, 117.45), J9 on the bottom and SW1 at
    (91.5, 81.4).
  - `fab/jlc_bom.csv` still lists **C587930 CLIK-Mate** for J3 and **C161691 BM03B** for J4.
  - `gerbers.zip` dates from 13:22 (the tab outline).
  - `fab_pcbway/pcbway_bom.csv` and `pcbway_centroid.csv` are the same old set.
  - ORDER.md §1 says to upload `fab/gerbers.zip`, `fab/jlc_bom.csv` and `fab/jlc_cpl.csv`.
- **Fix:**
  - Add "do not upload until `make_fab.sh` has regenerated fab/ from the routed R5 board" at the top of ORDER.md
    and ORDER_PCBWAY.md.
  - After regenerating, check that the CPL has 105 lines (61 top / 44 bottom), J3 Top / J9 Bottom, and no J4.
  - For reference, the R5 CPL I generated (`/tmp/r5-review-fab/pos/jlc_cpl.csv`) passes `verify_jlc_cpl`
    105/105, J3 included.

---

## SHOULD-FIX

### S1. J9's mouth is 0.2 mm *inside* the rear edge, not 0.3 mm proud

- **Evidence:**
  - KiCad's USB4110 footprint draws its "PCB Edge" marker (User.Drawings) at y 120.30, and its fab body ends at
    120.36. The board edge is at 120.5.
  - JLC's own footprint for C5143397 (EasyEDA silk) puts the shell front 7.35 mm from the pin-pad row. The pins are
    at y 112.95, so the front is at 120.30. The two libraries agree.
  - The "0.3 mm proud" figure matches the **courtyard** (120.83), not the body.
  - The plug overmold extends above the receptacle's top face, into the board-thickness band. It will meet the PCB
    edge 0.2 mm before the plug's own stop, so the plug can't seat fully: latch detents and contact wipe are short.
- **Limits on moving J9:**
  - The peg holes (Ø0.65 NPTH, drilled right through to the top) sit at y 114.025. That is 0.40 mm (hole edge to
    copper) in front of J3's pins 1 and 6 (pads from y 114.75).
  - J9 can move rearward by at most **0.2 mm**, which makes it flush and leaves hole-to-pad at exactly the 0.20 JLC
    minimum.
  - J3 can't move rearward: its MP tabs are 0.35 mm from the edge.
- **Fix:**
  - Move J9 +0.2 mm in y (flush), and plug a real cable into a 3D/printed check.
  - Or accept a 0.2 mm recess after testing John's actual cables (SWD on TP12–14 is the fallback flashing path).
  - Either way, correct the README, design.py, ORDER and ORDER_PCBWAY text ("overhangs 0.3 mm"). It also changes
    the panel reasoning in S7.

### S2. L2 and U2 bodies touch on the bottom side

- **Evidence:**
  - L2 (SWPA6045S, 6.0 × 6.0 body) fab outline ends at x 113.85.
  - U2 (HSOIC-8, body 4.9 along x at −90°) fab outline starts at x 113.78. Nominal gap ≈ 0 (−0.07 with the line
    widths); the ±0.1–0.2 body tolerances make it an overlap.
  - Courtyard overlap is 3.08 mm². It is hidden by the blanket `courtyard_clearance -1mm` rule for "L2 && U2" in
    the .kicad_dru.
  - JLC's DFM flags component-body overlaps, and the second placement can strike the first.
- **Fix:**
  - Move L2 0.3–0.4 mm toward −x. Its pad 2 to TP8 still clears by ≥1.8 mm.
  - Or move U2 +0.3 mm.
  - Then drop the pair from the −1 mm rule.
  - Also nearly touching: C20 (1206, 1.8 mm tall) and U1, 0.13 mm body to body. That is acceptable, but nudge it if
    you're in there.

### S3. Heavy bottom parts on the second reflow: nothing in ORDER.md

- **Evidence:**
  - Bottom: 44 placements (top: 61). JLC normally runs the side with fewer parts first, so **the bottom side rides
    upside down through the top-side reflow**.
  - L1 (MWSA1004S, 11 × 10 × 4 mm molded, roughly 2 g) sits on two 4.1 × 4.1 pads = 33.6 mm² = 0.052 in². Against
    the usual ≤ 30 g/in² rule, that allows about 1.6 g, so L1 is over the limit.
  - L2 (≈0.5 g on 19.4 mm²) and J9 are fine.
  - The 2026-12-06 handoff list (TODO.md) said "glue L1 (bottom)". It never reached ORDER.md.
- **Fix:** add to the PCBA remark: "Please reflow the TOP side first and the BOTTOM side (L1, L2, J9, U1, U2, D2)
  last. If the bottom must go first, glue L1 (red SMT adhesive)."

### S4. The via-in-pad statement is stale, and the routing is about to add more

- **Evidence:**
  - On the current copper, **46 vias have their drill inside SMD-pad copper**, not 14:
    - U1 EP ×4 plus pin 25; U2 EP 9 ×7 plus pin 1 ×2; U5 EP ×1
    - **U5 pin 43 (+3V3, on the 0.4 mm-pitch QFN)**
    - **L1 pad 2 ×9 (0.8/0.4, under the heaviest part)**
    - D2 ×2; C1, C5, C20, C21, C26, C29, C32, C36, C37 ×1 each; C10, C14, C15 (C10, C14 and C15 are DNP pads)
    - J1 pad 2; J5.7; J6.1; J7.7 ×2; Y1 ×2; TP5
  - Without fill and cap, the L1 and RP2040 joints are starved by wicking.
  - Also: 5 vias are 1.0/0.6. Confirm that JLC's resin plug covers 0.6 mm holes. If it doesn't, they come back open
    while the order says "all".
- **Fix:**
  - Keep "Epoxy filled & capped" as the board-wide via option (already in the table).
  - Rewrite the remark without a count ("All vias, including those in SMD pads, epoxy filled and copper capped
    (POFV)").
  - Re-run the via-in-pad finder after routing.
  - Ask JLC about the 0.6 mm holes, or swap those five for 2 × 0.8/0.4.

### S5. J1's 25 V pad is 0.8 mm from the M3 standoff hex; make GND the outboard pad on both J1 and J2

- **Evidence:** J1's + pad corner (111.65, 116.95) is 3.98 mm from H4's centre. A 5.5 AF hex standoff reaches
  3.18 mm, which leaves 0.8 mm. J2 sits likewise against H2.
- **Why it matters:** the standoffs carry the ESC screws. If the ESC's mounting rings are GND, a splayed strand or
  solder bulge on 18 AWG puts the unfused-on-board battery straight onto ground. Only the inline blade fuse stops it.
- **Fix:**
  - "−" outboard (next to the standoff) and "+" inboard on **both** pads. J2's copper is already that way (B1), so
    only J1 turns to 0°.
  - This also makes J1 and J2 read identically ("+ xx −").

### S6. Silk: J1/J2 labelling is too weak, and it contradicts the README's turned-board scheme

**J1/J2 labels:**

- Everything is 1.0 mm / 0.15 mm stroke. JLC's stated minimums are 1.0 mm height and 0.153 mm width with a 1:6
  stroke-to-height ratio, so 0.15 at 1.0 is just under.
- "6S" and "5V" are 1 mm glyphs that differ by one character, and a swap puts 25 V on the Pi rail.
- `silk_overlap` warning: "6S" is 0.116 mm from D5's outline.
- **Mistake-proofing:**
  - Make "6S IN 25V" and "PI 5V OUT" ≥1.5 mm with a 0.25 mm stroke. Add a filled silk block (knockout text) beside
    J1 only.
  - Give J1 a visibly different land from J2, for example 4.0 mm pitch or a third "keying" dummy pad, so a pre-built
    lead can't be mistaken.
  - Put an arrow or "BATT" next to J1 on B.Silk as well.

**Turned-board scheme:**

- README (2026-12-06) says the board is turned 180°, "the silkscreen is turned 180° … with a 'FRONT' mark at the rear
  edge", and that the arm silk shows **physical** arms (J5 = BL, J6 = BR, J7 = FR, J8 = FL).
- The board has every text at 0°, **no FRONT mark**, and arm labels FR/FL/BL/BR at J5/J6/J7/J8 (port names).
- `design.py:105` still says "the board is mounted unturned … so port = arm".
- Whichever is true, a plugger following the silk will cross the nav-light colours if the firmware follows the other.
- **Fix:** settle the mounting fact. Then make design.ARM_POSITION, the silk (`SILK_LABELS`) and the README agree,
  and add the FRONT mark if the board is turned.

**Housekeeping:**

- J4's reference text sits at y 78.9, **off the board** (`silk_edge_clearance`). Hide it.
- J3's reference overlaps R8's silk. Hide it as well; every other reference is hidden.

### S7. ORDER remarks and panel instructions are partly wrong

- **Overhang:**
  - The panel remark says the USB-C "overhangs the rear edge by 0.3 mm". Per S1 nothing overhangs: J9 is 0.2 mm
    inside and J3's body is 0.55 mm inside.
  - "Rotate the top row 180° so the rear edges face the open panel edges" puts J9 on **both** conveyor
    leading/trailing edges, the worst place if anything did overhang. The board stopper would hit it.
- **Proposed remark:** "2 × 2, rails on all 4 sides (or left/right), ≥2 mm routed gap round every board,
  stamp-hole tabs only on the 41 mm side edges, within 6 mm of the corners (y 81–86.8 and 113.2–119 board-local).
  No tabs or V-cuts on the 44.4 mm edges. Fiducials and tooling holes on the rails, both sides."
- **Side-edge tab space:** the free side-edge length per corner is about 5.9 mm (the J5–J8 bodies span y 87.45–112.55).
  Tabs fit there.
- **Missing from the remarks:** the reflow-order/glue line (S3), rail fiducials on BOTH sides, and the via text from
  S4.
- **Non-ASCII:** the remark contains "×" characters. Use "x"; JLC's form fields mangle non-ASCII.
- **ORDER.md §4 is stale:**
  - It still says D4/D5 get "180° (they were reversed)". make_bom now applies **no** correction for C2286. I confirmed
    by pin name that JLC's "K" pad (its pad 2) lands on KiCad pad 1 at the uncorrected angle, so the current CPL is
    right.
  - John checking the preview against the stale note could "fix" a correct part into a reversed one. Update the
    table.

### S8. Copper under the standoffs, and no keep-outs for the pending autorouter run

- **Evidence:**
  - H4 has an F.Cu track (LED_DAT_BR) at r 2.90 mm and a +5V_LED via at r 3.18 mm. Both are under the hex footprint
    (r 2.75–3.18), under mask only.
  - The GND pour runs to r 1.8 on all 4 layers. GND is acceptable, but it isn't a deliberate choice.
  - No rule areas exist round H1–H4. The DSN only has LIGHT_BRANCH and FB*_SENSE, so the remaining 53 connections
    can route under the hexes. On B.Cu they can also route under the Ø14 insert bosses, which is tolerable but
    clamped.
- **Fix:** before the autorouter run, add a keep-out (tracks + vias, non-GND) of r 3.6 mm on F.Cu round each hole,
  and move the LED_DAT_BR segment and the +5V_LED via at H4.

### S9. Hand-soldering J4 isn't possible with the ESC fitted

- **Evidence:**
  - README: the ESC's Ø12.5 low-ESR can lies just beyond the front edge, level with the board, at |x| < 6.2. J4
    (x 97–103) is inside that shadow.
  - J1/J2's GND pads also have a via-in-pad to In1 plus 0.6 mm thermal spokes into 4 planes. A "fine conical tip"
    won't wet 18 AWG on them.
- **Fix:**
  - Make it the procedure: solder all three leads (J1, J2, J4) before the ESC goes on.
  - Use a ≥2.4 mm chisel tip at 380 °C+.
  - Pre-tin the pads (they do get stencil paste, which helps).

### S10. Parts and stock can't be confirmed offline; the extended-part counts disagree

- **BOM (regenerated from R5) is clean:**
  - 48 lines, 105 placements, every line with an LCSC number.
  - C133065 present; C587930 and C161691 gone.
- **Extended count:** ORDER.md §5 lists 21 types. README still says 22 / $66. Fix the README.
- **C720477 (TS-1088-AR02016):** not in ORDER's extended list. I could not confirm its library type offline.
- **Stock:**
  - No jlcparts snapshot is on disk. The EasyEDA caches show LCSC (not JLC) stock: C133065 505 (fetched today),
    C495552 0, C720477 0, C51499 0.
  - Check every line on JLC's BOM page at checkout, and pre-order or global-source anything short. Order quantity
    is 4 × GH7 per board.

---

## NIT

- **Ordering safety:** DRC on the work copy shows 2 errors (J9 peg `npth_inside_courtyard`; `jlc_prepare` excludes
  them), 24 dangling tracks, 1 dangling +5V_MCU via at (99.05, 111.84), 6 silk-over-mask and 6 silk-overlap
  warnings. Clean these after routing.
- **Stale courtyard pairs:** the −1 mm courtyard rule still lists pairs from older layouts (J1×J9, J9×SW1, J3×R4,
  J3×TP6, C7×J3). Prune it so it can't hide a real overlap later.
- **Test points:**
  - The README's bring-up step checks +3V3 and +1V1, but neither has a TP (probe C41/C42 or C49/C50).
  - SWD is split: SWCLK/SWDIO/GND on top, RUN (TP14) on the bottom. A TC2030-NL footprint or a 1.27 mm row
    (3V3, SWCLK, SWDIO, RUN, GND) on one side would allow a pogo fixture.
  - TP2 (+5V, bottom) and TP11 (+5V_LED_SW, top) for the R26 current reading are on opposite sides, and TP2 is
    unreachable once the board is on the frame.
- **Fiducials:** there are none on the board. Rail fiducials are fine for Standard PCBA, but say "both sides" in the
  remark (S7). Add 2 local Ø1 mm fiducials per side only if a spot frees up near U5 (0.4 mm pitch).
- **No board ID:** the board carries no name or revision silk. After depanelling, R5 boards can't be told from later
  revisions. Add "LPB R5" in ≥1 mm B.Silk.
- **U2 paste:** U2's exposed pad gets 100 % paste (4 split pads, full aperture). TI suggests 50–80 % to stop the
  HSOIC floating. U1 (62 %) and U5 (63 %) are fine.
- **Stencil on wire pads:** J1/J2/J4 pads carry F.Paste with no part. That gives useful pre-tinning, but JLC may
  query it. Mention it in the remark ("paste on J1/J2/J4 intended, no part").
- **Standoff tooling:** J5–J8 bodies are 3.5 mm from the hole centres. A 5.5 mm nut-driver or socket (OD ≈ 8 mm)
  won't fit over the hex next to a GH housing. Use a thin open-end 5.5 mm wrench, and note it in the assembly steps.
- **ESC gap:**
  - The brief says 5.5 mm. design.py says 10.0 mm (M3 × 8 + 2 mm grommet); the README's 5.5 is the air above the
    4.5 mm parts.
  - Tallest top parts: J3/J5–J8 4.25 mm and the 1210s 2.7 mm. They pass either way, but against 5.5 mm only 1.25 mm
    is left for the ESC's underside parts (MEASURE item 5).
  - The GH latches under the ESC edge need a pick to release.
- **Bottom heights:** all bottom parts pass the 3.0 mm frame (2.5 limit over the ring; tallest there C1/C20/C21 at
  1.8 mm). J9 (3.31 mm) is in the 4.0 mm notch with 0.69 mm to spare. D2 (2.45 mm) lies inside the window. Boss
  keep-out 7.3 mm: closest is J9's courtyard at 7.31 mm from H3, pads 7.85 mm. All pass.
- **USB-C overmold:** a plug overmold thicker than about 6.6 mm will meet J3's lead above the board and needs room
  about 5 mm below the board face (plate top at 6 mm). Test with the cable John uses.
- **Panel quantity:** confirm whether JLC's "Panel by JLCPCB" quantity counts panels or pieces.

---

## Checked and OK

- **JLC 4-layer rules, from DRC and scripts:**
  - Tracks ≥0.15 mm; clearance 0.10 against JLC's 0.09.
  - Vias 0.5/0.3 ×200, 0.6/0.3 ×6, 0.6/0.4 ×9, 0.8/0.4 ×5, 1.0/0.6 ×5. Every via ring ≥0.10 (vias are not plated
    pads, so the 0.15 pad-ring rule doesn't apply).
  - Hole-to-copper ≥0.20; copper-to-edge ≥0.30 (J3 MP tabs 0.35, J4 pads 0.5); silk-to-pad 0.15.
  - Mask web ≥0.1 at the RP2040 and USB-C (0 mask expansion, 0.2 mm gaps). Keep green mask: other colours need
    0.13 mm.
  - NPTH: 2 × 0.65 (J9 pegs) and 4 × 3.2.
- **J9 vs J3:**
  - J9's peg holes match JLC's footprint holes to 0.002 mm.
  - The pegs clear J3's pins 1 and 6 by 0.40 mm hole-to-copper. J3's MP tabs and J9's shell pads are on opposite
    faces.
- **CPL** (R5, regenerated in `/tmp`): `verify_jlc_cpl` passes 105/105, including J3 with C133065's JLC footprint
  (fetched; the 0.2 mm origin guess holds, worst error 0.12 mm). By pin NAME:
  - D1 (K = VBAT), D2 SMBJ26A (K = VBAT, A = GND), D3/D7/D8 ("−" = K) and D4/D5 (JLC pad 2 = K onto KiCad pad 1)
    are correct.
  - D6 DO/GND/DI/VDD, Q1 S1-3/G4/D5-8 (drain on VBAT_IN is right for reverse protection), U7 GND/VOUT/VIN, U2, U1
    (all 31), U5 (all 57), U6, U3/U4 (OE#, A, Y), Y1, SW1, J3 1–6, J5–J8 1–7 and J9 (DP1/DN1/CC1/CC2) all match.
- **Heights against the ESC and frame limits:** see the ESC-gap and bottom-height NITs.
