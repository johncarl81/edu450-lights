#!/usr/bin/env bash
# JLCPCB fab outputs for the lights + power board: DRC first, then Gerbers, drill, positions, STEP, BOM/CPL.
# Refuses to write Gerbers while DRC has errors (unrouted nets count) unless run with --force (review copies only).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# LIGHTS_BOARD=<copy.kicad_pcb>: gate a board copy (its .kicad_pro/.kicad_sch beside it); outputs still go to fab_jlcpcb/.
board="$(realpath "${LIGHTS_BOARD:-${here}/lights_power_board.kicad_pcb}")"
fab="${here}/fab_jlcpcb"
kicad_cli=(flatpak run --filesystem=/tmp --filesystem="${here}" --command=kicad-cli org.kicad.KiCad)
kicad_python=(flatpak run --filesystem="${here}" --env=LIGHTS_BOARD="${board}" --command=python3 org.kicad.KiCad)
force="${1:-}"

mkdir -p "${fab}" "${here}/build"
# Netlist: the schematic against design.py (nets, footprints, and every part on the board).
"${kicad_cli[@]}" sch export netlist --format kicadsexpr -o "${here}/build/lights_power_board.net" \
  "${here}/lights_power_board.kicad_sch" >/dev/null
(cd "${here}" && python3 check_netlist.py build/lights_power_board.net) || { echo "check_netlist.py failed" >&2; exit 1; }

# DRC with pours refilled. A fresh report every run, and all three summary lines must be present and zero
# (violations, unconnected pads, schematic-parity footprint errors), or nothing is written.
report="${fab}/drc_report.txt"
rm -f "${report}"
"${kicad_cli[@]}" pcb drc --severity-error --schematic-parity --refill-zones --format report \
  -o "${report}" "${board}" >/dev/null || true          # its exit code is not the gate; the report below is
[[ -s "${report}" ]] || { echo "DRC wrote no report" >&2; exit 1; }
count() { grep -E "^\*\* Found [0-9]+ $1" "${report}" | grep -oE '[0-9]+' | head -1; }
errors="$(count 'DRC violations')"; unconnected="$(count 'unconnected pads')"; parity="$(count 'Footprint errors')"
if [[ -z "${errors}" || -z "${unconnected}" || -z "${parity}" ]]; then
  echo "DRC report is missing a summary line (violations/unconnected/footprint errors): ${report}" >&2
  exit 1
fi
echo "DRC: ${errors} violations, ${unconnected} unconnected pads, ${parity} footprint (parity) errors (${report})"
if [[ "${errors}" != "0" || "${unconnected}" != "0" || "${parity}" != "0" ]] && [[ "${force}" != "--force" ]]; then
  echo "Not writing Gerbers: fix DRC first (or --force for a review copy, never for ordering)." >&2
  exit 1
fi

# Power integrity (net-class audit, current-capacity paths, In1 / In4 plane continuity): any failure stops the build.
if ! "${kicad_python[@]}" "${here}/power_checks.py" \
    | grep -v -i debug | tee "${here}/build/power_checks.txt"; then
  echo "power_checks.py failed: see build/power_checks.txt" >&2
  exit 1
fi
# EMI: GND pours bonded to the planes (>= 2 vias per fragment, <= 5 mm to a via; stitch_ground.py adds them), hot
# loops and FB nodes clear on the inner layers.
if ! "${kicad_python[@]}" "${here}/emi_checks.py" \
    | grep -v -i debug | tee "${here}/build/emi_checks.txt"; then
  echo "emi_checks.py failed: run stitch_ground.py on the routed board; see build/emi_checks.txt" >&2
  exit 1
fi
for plane in In1.Cu In2.Cu In3.Cu In4.Cu F.Cu B.Cu; do
  "${kicad_cli[@]}" pcb export pdf --mode-single --layers "${plane},Edge.Cuts" --scale 0 --black-and-white \
    -o "${here}/build/plane_${plane%.Cu}.pdf" "${board}" >/dev/null
  pdftoppm -r 200 -png -singlefile "${here}/build/plane_${plane%.Cu}.pdf" "${here}/build/plane_${plane%.Cu}"
done
echo "plane renders: build/plane_{In1,In2,In3,In4,F,B}.png"
# Pad-to-pad spacing between parts on different nets (>= 0.2 mm), which the courtyard exemptions hide from DRC.
if ! "${kicad_python[@]}" "${here}/pad_spacing.py" "${board}" | grep -v -i debug | tee "${here}/build/pad_spacing.txt"; then
  echo "pad_spacing.py failed: see build/pad_spacing.txt" >&2
  exit 1
fi
# Vias in SMD pads and the via sizes, for ORDER.md's POFV note (recount after every re-route).
"${kicad_python[@]}" "${here}/via_in_pad.py" "${board}" | grep -v -i debug > "${here}/build/via_in_pad.txt"
head -2 "${here}/build/via_in_pad.txt"

# A fresh Gerber folder every run: a stale set (another board name, or the old 4-layer stack) must not reach the zip.
rm -rf "${fab}/gerbers"
"${kicad_cli[@]}" pcb export gerbers --layers F.Cu,In1.Cu,In2.Cu,In3.Cu,In4.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts \
  --subtract-soldermask -o "${fab}/gerbers/" "${board}"
"${kicad_cli[@]}" pcb export drill --format excellon --excellon-separate-th -o "${fab}/gerbers/" "${board}"
"${kicad_cli[@]}" pcb export pos --format csv --units mm --side both --exclude-dnp -o "${fab}/positions.csv" "${board}"
"${kicad_cli[@]}" pcb export step --user-origin 100x100mm --subst-models --force -o "${here}/build/board_3d.step" "${board}"
(cd "${fab}" && rm -f gerbers.zip && zip -qr gerbers.zip gerbers)
(cd "${here}" && python3 make_bom.py)
# Every CPL line against JLC's own footprint for that part: pin 1, polarity and origin (fetches into build/easyeda).
"${kicad_python[@]}" "${here}/verify_jlc_cpl.py" \
  | grep -vE "^ok " || { echo "jlc_cpl.csv failed verify_jlc_cpl.py: do not upload it" >&2; exit 1; }
echo "fab_jlcpcb/gerbers.zip, fab_jlcpcb/jlc_bom.csv, fab_jlcpcb/jlc_cpl.csv written"

# PCBWay turnkey package (ORDER_PCBWAY.md): same Gerbers, MPN BOM, KiCad-native centroid, assembly drawing.
(cd "${here}" && python3 make_pcbway.py)
"${kicad_python[@]}" "${here}/pcbway_drawing.py" | grep -v -i debug || true
pdfunite "${here}/fab_pcbway/build_top.pdf" "${here}/fab_pcbway/build_bottom.pdf" "${here}/fab_pcbway/assembly_drawing.pdf"
rm -f "${here}/fab_pcbway/build_top.pdf" "${here}/fab_pcbway/build_bottom.pdf"
echo "fab_pcbway/: gerbers.zip, pcbway_bom.xlsx/.csv, pcbway_centroid.csv, assembly_drawing.pdf written"

# ── Optional: the JLC Standard PCBA panel (2 x 2, rails, tooling holes, fiducials; see make_panel.py) ──────
# Needs KiKit 1.8 importable by KiCad's Python, e.g. installed with
#   flatpak run --filesystem=/tmp --command=python3 org.kicad.KiCad -m pip install --target /tmp/kikit-lib kikit==1.8.1
# Run: PANEL=1 KIKIT_PATH=/tmp/kikit-lib ./make_fab.sh
if [[ "${PANEL:-0}" == "1" ]]; then
  kikit_python=(flatpak run --filesystem=/tmp --filesystem="${here}" --env=PYTHONPATH="${KIKIT_PATH:-/tmp/kikit-lib}"
                --command=python3 org.kicad.KiCad)
  mkdir -p "${here}/build/panel" "${here}/fab_panel"
  "${kikit_python[@]}" "${here}/make_panel.py" "${board}" "${here}/build/panel/lights_power_board_panel.kicad_pcb"
  "${kicad_cli[@]}" pcb drc --severity-error --format report -o "${here}/fab_panel/drc_report.txt" \
    "${here}/build/panel/lights_power_board_panel.kicad_pcb" || true
  # KiKit's JLC exporter: Gerbers + drill zip, BOM and CPL for all four boards, LCSC numbers from the schematic.
  "${kikit_python[@]}" -m kikit.ui fab jlcpcb --assembly --no-drc --schematic "${here}/lights_power_board.kicad_sch" \
    --field LCSC "${here}/build/panel/lights_power_board_panel.kicad_pcb" "${here}/fab_panel"
  echo "fab_panel/ written (gerbers.zip, bom.csv, pos.csv); check fab_panel/drc_report.txt"
fi
