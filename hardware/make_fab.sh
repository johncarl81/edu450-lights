#!/usr/bin/env bash
# JLCPCB fab outputs for the lights + power board: DRC first, then Gerbers, drill, positions, STEP, BOM/CPL.
# Refuses to write Gerbers while DRC has errors (unrouted nets count) unless run with --force (review copies only).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
board="${here}/lights_power_board.kicad_pcb"
fab="${here}/fab"
kicad_cli=(flatpak run --filesystem=/tmp --filesystem="${here}" --command=kicad-cli org.kicad.KiCad)
force="${1:-}"

mkdir -p "${fab}" "${here}/build"
"${kicad_cli[@]}" pcb drc --severity-error --schematic-parity --format report \
  -o "${fab}/drc_report.txt" "${board}" || true
errors="$(grep -E '^\*\* Found [0-9]+ DRC violations' "${fab}/drc_report.txt" | grep -oE '[0-9]+' || echo 0)"
unconnected="$(grep -E '^\*\* Found [0-9]+ unconnected' "${fab}/drc_report.txt" | grep -oE '[0-9]+' || echo 0)"
echo "DRC: ${errors} violations, ${unconnected} unconnected items (fab/drc_report.txt)"
if [[ "${errors}" != "0" || "${unconnected}" != "0" ]] && [[ "${force}" != "--force" ]]; then
  echo "Not writing Gerbers: fix DRC first (or --force for a review copy, never for ordering)." >&2
  exit 1
fi

# Power integrity (net-class audit, current-capacity paths, In1 continuity): any failure stops the build.
if ! flatpak run --filesystem="${here}" --command=python3 org.kicad.KiCad "${here}/power_checks.py" \
    | grep -v -i debug | tee "${here}/build/power_checks.txt"; then
  echo "power_checks.py failed: see build/power_checks.txt" >&2
  exit 1
fi
for plane in In1.Cu F.Cu B.Cu; do
  "${kicad_cli[@]}" pcb export pdf --mode-single --layers "${plane},Edge.Cuts" --scale 0 --black-and-white \
    -o "${here}/build/plane_${plane%.Cu}.pdf" "${board}" >/dev/null
  pdftoppm -r 200 -png -singlefile "${here}/build/plane_${plane%.Cu}.pdf" "${here}/build/plane_${plane%.Cu}"
done
echo "plane renders: build/plane_In1.png, build/plane_F.png, build/plane_B.png"

"${kicad_cli[@]}" pcb export gerbers --layers F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts \
  --subtract-soldermask -o "${fab}/gerbers/" "${board}"
"${kicad_cli[@]}" pcb export drill --format excellon --excellon-separate-th -o "${fab}/gerbers/" "${board}"
"${kicad_cli[@]}" pcb export pos --format csv --units mm --side both --exclude-dnp -o "${fab}/positions.csv" "${board}"
"${kicad_cli[@]}" pcb export step --user-origin 100x100mm --subst-models --force -o "${here}/build/board_3d.step" "${board}"
(cd "${fab}" && rm -f gerbers.zip && zip -qr gerbers.zip gerbers)
(cd "${here}" && python3 make_bom.py)
# Every CPL line against JLC's own footprint for that part: pin 1, polarity and origin (fetches into build/easyeda).
flatpak run --filesystem="${here}" --command=python3 org.kicad.KiCad "${here}/verify_jlc_cpl.py" \
  | grep -vE "^ok " || { echo "jlc_cpl.csv failed verify_jlc_cpl.py: do not upload it" >&2; exit 1; }
echo "fab/gerbers.zip, fab/jlc_bom.csv, fab/jlc_cpl.csv written"

# PCBWay turnkey package (ORDER_PCBWAY.md): same Gerbers, MPN BOM, KiCad-native centroid, assembly drawing.
(cd "${here}" && python3 make_pcbway.py)
flatpak run --filesystem="${here}" --command=python3 org.kicad.KiCad "${here}/pcbway_drawing.py" | grep -v -i debug || true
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
