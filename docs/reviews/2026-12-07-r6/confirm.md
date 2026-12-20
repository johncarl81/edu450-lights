# R6 lights + power board: confirmation review of the r6 fix pass

Board: `build/final/lights_power_board.kicad_pcb` (sha256 08608fa6…), fix commit 63cd22c, compared with c6f0fb7's
board (aaeae5a7…, the one electrical.md and fab.md reviewed). All work was on copies in `~/.cache/confrev_r6/`, using
KiCad 10.0.8 (flatpak) kicad-cli and pcbnew python. No design or fab file was written.

Coordinates are KiCad board mm (y down). Kit = (x − 100, 100 − y).

## Verdict: **ORDER**, after one optional nudge (S1)

- Every previous finding that was meant to be fixed is closed on the real board.
- The Gerbers are this board, byte for byte.
- BOM, CPL and board agree: 120 placements, 72 top and 48 bottom.
- No copper was lost: 0 unconnected, the same 9 dangling tracks and 2 dangling vias as before, and no new GND island
  with fewer than 2 vias.
- There are no BLOCKERs.
- One new SHOULD (S1): a 0.144 mm +1V1-to-GND pad gap between C52 and C56. It is the same class of risk as the
  previous fab S1. It is a 0.1 mm move, and I would make it before paying. If John accepts it, he should check +1V1
  to GND for a short on the first board.

## What I ran

- **DRC:** `kicad-cli pcb drc --severity-all --schematic-parity`. Results:
  - 0 unconnected;
  - 2 errors, both the known excluded J9-peg/J3 courtyard pair;
  - parity: only the 199 `/` prefix conflicts, plus "Exclude from BOM" on J1/J2 (it was 10 refs; the C10–C17 entries
    are gone).
- **Gerbers:** re-exported with make_fab.sh's exact options and diffed against `fab/gerbers.zip`, ignoring dates.
  All 13 layers, PTH, NPTH and the job file are identical. After a `ZONE_FILLER` refill, the filled area per layer
  and net is unchanged.
- **Board diff against c6f0fb7:**
  - 87 tracks added, 122 removed;
  - 23 vias added, 15 removed;
  - footprint moves listed;
  - every added item checked against the In2/In3 hot-loop keep-outs and against SW1/SW2/FB1/FB2 copper.
- **Copper paths:** Dijkstra over the real track/via/pad graph (the electrical reviewer's method).
- **Pad gaps:** pad-to-pad gaps by pcbnew shape collision.
- **Vias:** via-in-pad by drill radius.
- **EP paste:** aperture sizes.
- **GND islands:** on F and B, old board against new.
- **CPL:** `verify_jlc_cpl.py` offline against this board (120 ok). U8 was also placed by hand from the cached JLC
  footprint (C7519.json).

## Previous findings

| Finding | Status | Evidence |
|---|---|---|
| E-S1 BL_CLK 68 mm stub to C14 | **CLOSED** | All 54 BL_CLK stub tracks and 5 vias are deleted. Net total is 3.4 mm. C14 (0402, B) has a via shared by its pad 1 and J7.2's pad, so J7.2 → C14.1 is 0 mm. |
| E-S2 FR_CLK 30 mm stub through U2's input loop | **CLOSED** | The B.Cu run under U2 and between C33 and VIN is gone. FR_CLK has 0 B.Cu copper. C10 is on F at (113.6, 91.3); its branch is 4.05 mm off R11.2 (J5.2 → C10.1 = 6.6 mm), at x 114.3, y 92–94.4, more than 4 mm from U2. U2's B GND island grew from 370 to 433 mm². |
| E-S3 IOVDD 48/49 and flash decoupling | **CLOSED** | C56: 1.12 mm from U5.48 and 1.73 mm from U5.49. Its GND is about 2.4 mm of 0.3 mm B track to C52's via, which is acceptable. C57 is 0.0 mm (pad to pad) from U6.8, with a GND via in its pad. But see S1. |
| E-S4 VREG_VIN cap / EP vias | **CLOSED** | C47 is 1 µF at 3.28 mm from U5.44 (1.44 mm from pin 42). U5's EP has **6** GND vias, all 0.5/0.3. |
| E-S5 inner power copper | **CLOSED / accepted** | +5V_CUBE is 1.5 mm only on about 3.6 mm near J3; the rest stays 1.0–1.04 mm. VBAT is still 0.8 mm on In2. My judgement on VBAT is below. |
| E-S6 ESD | **CLOSED** | C10–C17 are fitted at 47 pF C0G (C1671 / C1567). U8 USBLC6-2SC6 is added; see item 2. |
| E-N7 RUN cap | **CLOSED** | C58 is 100 nF. The copper path from U5.26 is 6.4 mm (the designer said about 4 mm), with a via and In3. That is still effective for reset noise. |
| E-N16 U4 GND via | **CLOSED** | New GND via at (115.35, 101.8). It lands in U2's EP on B and is GND, so it is harmless inside U2's In2/In3 keep-out. |
| F-B1 J4 text | **CLOSED** | ORDER.md header, §2, §3 and §4 and the remark, and ORDER_PCBWAY.md §3 and the remark, all say J4 is an assembled GH3. Nothing still says "no J4". |
| F-S1 pad gaps C8/C9, R7/R8 | **CLOSED** | U3.13–C8.1 is 0.415 mm. U4.13–C9.1 is 0.473 mm. R8.1 (MCU_TX)–J4.3 (GND) is 0.297 mm; the same-net pairs are 0.295 mm. |
| F-S2 1.0/0.6 vias | **CLOSED** | Each was replaced by a pair of 0.8/0.4 vias. PTH.drl has only T1 0.300 and T2 0.400 (386 holes = 386 vias). Via sizes: 0.5/0.3 ×328, 0.6/0.3 ×21, 0.6/0.4 ×8, 0.8/0.4 ×29. |
| F-S3 POFV remark | **CLOSED** | The remark now reads as fab.md suggested. Independent count: **97** vias with the drill in or touching SMD-pad copper (87 × 0.30, 10 × 0.40), plus 14 that touch with the ring only. That matches ORDER.md's 97 and its size split. |
| F-S4 U2 EP paste | **CLOSED** | Pad 9 sub-pads have ratio −0.1 (0.964 × 1.24 apertures), which is 64 % coverage. |
| F-S5 panel quantity / MOQ | **CLOSED** | ORDER.md says the field counts panels ("enter 3 for 12 boards") and that Standard PCBA starts at 2 pieces. |
| F-N1 extended list | **CLOSED** | 24 types listed. All 24 show "Extended Part" in the cached EasyEDA records, and every other BOM line shows "Basic Part". C7519 is extended. C720477 (SW1) is **Basic** in the cache; ORDER.md still says its type is unknown (N4). |
| F-N9 silk ID | **CLOSED** | B.SilkS reads "LPB R6 6L". The bottom render reads correctly. |
| F-N8 via_in_pad.py | **CLOSED** | Copper-less paste pads are skipped, with one line per via. |
| F-N3 DNP paste | **Moot** | C10–C17 are fitted. |
| E-N4 XOUT, E-N8 J1 gap, F-N5 M3 clearance, F-N12 IPC-4761 fields, F-N13 stale mechanical exports | **OPEN, accepted** | Listed as not done in TODO.md. None of them blocks the order. |

## Designer's claims, item by item

1. **Arm-port caps.** Branch lengths from the connector pin, by copper:

   | Cap | Path from connector pin |
   |---|---|
   | C10 | 6.6 mm (4.05 mm branch off R11.2) |
   | C11 | 3.8 mm |
   | C12 | 3.4 mm |
   | C13 | 4.9 mm |
   | C14 | 0 mm |
   | C15 | 5.8 mm |
   | C16 | 2.3 mm |
   | C17 | 2.6 mm |

   All are short against a 400 kHz clock. Nothing new crosses the U1/U2 hot loops, SW or FB on any layer, with one
   exception: the new BL_CLK via at (82.7, 104.15) lies inside the In2/In3 U1-hot keep-out. That keep-out bans tracks
   only, not vias. The via is 2.5 mm south of the C22/PVIN loop and 1.46 mm from R23.1 (FB1). With the edge slowed
   by 33 Ω and 47 pF, it is negligible (NOTE N1).

2. **U8.**
   - **Pinout:** the USBLC6-2SC6 is 1 I/O1, 2 GND, 3 I/O2, 4 I/O2, 5 VBUS, 6 I/O1. The datasheet's functional
     diagram ties 1↔6 and 3↔4 inside the part, so leaving 4 and 6 open is valid. The footprint pads sit as SOT-23-6
     standard (6 across from 1, 4 across from 3, 5 across from 2), and the nets match.
   - **CPL:** U8 is Bottom, rot 0 (180 − 90 + 270). Placing JLC's own C7519 footprint (SOT-23-6 "BL", pin 1
     bottom-left) mirrored puts JLC pads 1–6 on KiCad pads 1–6 within 0.012 mm.
   - **Signal path:** D+ is J9.A6/B6 → tee → R29 (3.9 mm), with U8.1 on a 0.9 mm stub (1.85 mm to R29.1). D− is
     J9.A7/B7 → tee → R30 (2.1 mm), with U8.3 on a 1.0 mm stub. The clamp therefore sits connector-side of the 22 Ω
     resistors, as intended. R → MCU is 2.6 / 1.9 mm. The D+/D− mismatch of about 1.8 mm is irrelevant at full speed.
   - **GND:** U8.2 → GND via is 1.4 mm of 0.25 mm track (U8.2 is not in the B pour). That is about 1.5 nH; acceptable.
   - **VBUS:** U8.5 reaches J9 over 8.0 mm of 0.3 mm track. Fine: the VBUS pin is only a bias reference.

3. **Decaps.**
   - C56 and C57 are as claimed.
   - The J9 east VBUS via sits fully inside the 0.6 × 1.15 mm A4/B9 pad (0.5 mm ring). Once POFV (filled and copper
     capped, then ENIG) is applied, the via is flat copper: it neither wicks nor voids. JLC allows via-in-pad on any
     SMD pad under POFV, so it is acceptable. It is covered by the "ALL 0.30 mm" remark.
   - C47 is 1 µF at 3.3 mm.
   - U5's EP has 6 vias.
   - C58: see the table.
   - The pre-existing +3V3 via at (99.45, 107.83) touches U5.48's toe with its drill. It is capped, so it is fine.

4. **VBAT 0.8 mm on In2, about 28 mm long: acceptable.**
   - **Estimated input current through this run (to F1 → U1):**

     | Case | Load at 5 V | Battery voltage | Efficiency | Input current |
     |---|---|---|---|---|
     | Designer's case | 3 A (15 W) | 22 V nominal | 0.9 | ≈ 0.75 A |
     |  | 3 A (15 W) | 19.8 V (3.3 V/cell) | 0.9 | ≈ 0.85 A |
     | README worst case | 4.1 A (21 W) | 18 V | 0.9 | ≈ 1.3 A |
     | U1's own current limit (the absolute ceiling) | 5 A | 18 V | 0.9 | ≈ 1.6 A |
     | Typical flight | about 1.5 A | 22 V | 0.9 | ≈ 0.4 A |

   - **Resistance and loss:** 40 mΩ, so 40 mV and 40 mW at 1 A.
   - **Temperature rise** (IPC-2221 external curve): 1.0 A gives about 8 °C, 1.3 A about 14 °C, and 1.6 A about 23 °C.
     IPC-2152 with an adjacent plane gives less.
   - No widening is needed. Keep the LED firmware cap at about 1 A, as before.

5. **Fab:** all items are verified (see the table).
   - BOM/CPL/board: 52 BOM lines, 120 designators, no duplicates. The BOM equals the CPL, which equals the board
     minus H1–H4, J1, J2 and the TPs.
   - The zip is dated 19:05, after the board's 19:02. It is identical to a fresh export, with 6 copper layers in
     order L1–L6 (F, In1–In4, B). The job file says 6 layers, 1.6 mm, ENIG.

6. **Regressions.**
   - **Removed copper:** every removed power-net segment has a replacement. +5V_MCU was rerouted via (94.05, 109.85);
     VBUS moved to a west B run plus In3; the +3V3 U6 drop was rerouted.
   - **DRC:** 0 unconnected, and the dangling list is unchanged.
   - **GND islands:** none with 0 or 1 via. One new island with 2 vias, (98.3–99.5, 101.8–103.5) on B, has no pads.
   - **Silk:** see N2.

## New findings

### SHOULD

**S1. C52.1 (+1V1) and C56.2 (GND) pads are 0.144 mm apart on B.**
- **Location:** under U5. C52 is at (100.6, 106.2), C56 at (99.25, 106.95).
- **Evidence:**
  - The pads are staggered corner to corner: 0.13 mm in y, with about 0.17 mm of x overlap.
  - The mask web is 0.144 mm (pad_to_mask 0). That is printable, but it is below the 0.18 mm 0603–0603 figure that
    fab.md S1 applied.
  - The pair is hidden by the new `("C52", "C56")` courtyard exemption in the −1 mm rule.
- **Effect:** a paste bridge shorts the RP2040 core rail to GND. AOI should catch it, but this is the same class of
  risk that fab S1 asked to remove.
- **Fix:** move C56 0.1–0.15 mm west, to x ≈ 99.1 (kit −0.9). That gives a gap of 0.2 mm or more. Its +3V3 track to
  the (99.45, 107.83) via only gets shorter. Re-run DRC and the fab gate.
- **If John accepts it instead:** ohm +1V1 to GND on the first board before power.

### NOTE

1. **BL_CLK via inside the In2/In3 U1-hot keep-out** at (82.7, 104.15). The keep-out allows vias, the via is outside
   the PVIN/PGND loop, and the edge is slowed by C14. No action.
2. **Silk:** 7 new cosmetic DRC warnings: C58 ×4 (silk to silk 0–0.14 mm), R16, R18, and U6's outline clipped by
   mask. JLC clips silk to mask, so there is no fab impact.
3. **ORDER_PCBWAY.md §3** still says "49 fitted lines in the BOM". `pcbway_bom.csv` has 52 YES lines (120 parts).
4. **ORDER.md §5** says C720477 (SW1)'s library type is unknown; the cached EasyEDA record says Basic. Stock was 0 in
   the offline snapshot, so check it live at checkout. The same goes for C495552 and C51499.
5. **USB:** C55 (VBUS 1 µF) is now 4.6 mm from J9.A9/B4 by copper (it was 4.8 mm), and its GND via is in its pad.
   Fine.
