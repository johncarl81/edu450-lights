# Ordering the lights + power board from PCBWay (turnkey assembly)

> **DO NOT ORDER.** The board is being re-routed. The files in `fab/` and `fab_pcbway/` are stale: they don't
> match the committed `.kicad_pcb` (a fresh DRC shows unconnected pads) and the CPL places D4/D5 reversed. They
> will be regenerated from the final routed board.

**Not ordered yet.** This is the alternative to JLC (ORDER.md). PCBWay assembles from a single board, where JLC's
PCBA minimum is 5. The files are generated next to JLC's by `./make_fab.sh`, and JLC's files in `fab/` are
unchanged.

Before ordering, do the same checks as for JLC: the arm-plug GH pitch (README Open items 1), and a look over
PCBWay's DFM report.

## 1. What to upload where

| PCBWay step | File |
|---|---|
| PCB quote: "Upload Gerber" | `fab_pcbway/gerbers.zip` (identical to `fab/gerbers.zip`: 6 copper layers, paste, silk, mask, outline, plated and non-plated drill) |
| Assembly: BOM | `fab_pcbway/pcbway_bom.xlsx` (same content as `pcbway_bom.csv`) |
| Assembly: centroid / pick-and-place | `fab_pcbway/pcbway_centroid.csv`: Designator, Mid X, Mid Y, Layer, Rotation; **millimetres**, y up, KiCad's own rotations (not JLC's corrected ones) |
| Assembly: drawing | `fab_pcbway/assembly_drawing.pdf`: page 1 top, page 2 bottom seen from below. It shows part outlines, reference designators and every pad with its number (pin 1, diode cathode = pad 1). DNP parts are crossed out, and J3 is called out |

## 2. PCB options

| Option | Setting |
|---|---|
| Layers | 6 |
| Size | 44.4 × 41.0 mm; single boards, **no panel** |
| Quantity | John's choice: 1–2 assembled (PCBWay builds from 1). Bare boards usually come in 5s; leave the rest unassembled |
| Material | FR-4, **TG150 or higher** |
| Thickness | 1.6 mm |
| Copper | 1 oz outer, 0.5 oz inner |
| Min track / space | 0.10 / 0.10 mm |
| Min hole | 0.3 mm (vias 0.5/0.3, 0.6/0.3, 0.6/0.4, 0.8/0.4 mm; holes 0.30 and 0.40 mm only) |
| Surface finish | **ENIG** (0.4 mm-pitch QFN, 0.5 mm USON and WQFN) |
| Solder mask / silkscreen | green / white |
| Via process | **Via-in-pad, resin filled and capped** (POFV) for all vias: 97 have their drill in or touching SMT-pad copper (`build/via_in_pad.txt`, recount after routing) |
| Impedance control | none (USB full speed, ~8 mm) |

## 3. Assembly options

| Option | Setting |
|---|---|
| Service | **Turnkey** (PCBWay sources every part by manufacturer part number) |
| Sides | **Both**: 72 placements on the top, 48 on the bottom, 120 in all, all SMD (R6) |
| Unique parts | 52 fitted lines in the BOM (R6) |
| Quantity | 1–2 boards |
| Inspection | **X-ray** for the QFN/WQFN/USON exposed pads: U5 RP2040 QFN-56, U1 LM76005 WQFN-30, U6 W25Q16 USON-8, U2's PowerPAD |
| Not populated | J1, J2 (bare solder pads for lead wires, soldered later). J4 (GH3) and C10–C17 are fitted since R6 |
| Programming | none (the RP2040 is flashed over USB-C afterwards) |

**Parts to watch in the quote.**
- The BOM gives an LCSC alternative for every line. The LCSC stock column is from a 2026-12-03 catalogue snapshot,
  and it shows 0 for the W25Q16JVUXIQ (U6) and the SN74AHCT125PWR (U3/U4). Both are common parts that JLC's live
  search showed in stock on 2026-12-06. Digi-Key and Mouser stock has not been checked: PCBWay's quote will say
  if anything can't be sourced.
- Check PCBWay's quote for a substitute on any part they mark unavailable. Passives can be any equivalent. ICs and
  connectors must be the exact MPN.

## 4. Order remark to paste

> 6-layer (F, In1 GND, In2, In3, In4 GND, B), ENIG. All 0.30 mm and 0.40 mm via holes, including those in SMD pads (97 in or touching pads), resin filled and copper capped; please confirm production files. Assembly on both sides, top side
> first (glue L1 on the bottom if the bottom goes first); please X-ray the QFN/WQFN exposed pads. The USB-C
> receptacle J9 is on the BOTTOM side, flush with the rear board edge. J3 (JST SM06B-GHS-TB) is on the top with its
> mouth at the rear edge; J4 (JST SM03B-GHS-TB) is on the top with its mouth at the front edge. J1 and J2 are not
> populated (paste on their wire pads is intended). The centroid file uses millimetres and KiCad's
> rotations; please align parts to the pads and the assembly drawing (pad 1 / cathode = pin 1).
