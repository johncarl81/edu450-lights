# Building

How to reproduce or modify everything in this repository: the board files, the firmware, the simulator and tests.
To fit and use a finished board, see the [README](../README.md) instead.

## Tools

| Tool | Version | Used for |
|---|---|---|
| KiCad | 10 (outputs were made with 10.0.8) | Schematic, board, DRC, Gerbers. The scripts call the Flathub flatpak `org.kicad.KiCad`; with a native install, replace the `flatpak run …` prefixes in `make_fab.sh` and below with `kicad-cli` and KiCad's own `python3` |
| Python | 3.11+, managed with [uv](https://docs.astral.sh/uv/) | Generators, Python package, simulator |
| numpy, scipy | any recent, pulled in by `uv run --with` | `route.py` |
| cadquery, matplotlib | pulled in by `uv run --with` | `stack.py` (stack STEP and drawing) |
| Blender `bpy` | 4.2 on Python 3.11 | `render_stack.py` (renders; optional) |
| Freerouting | 1.9.0, on Java 17 | Routing the full board |
| KiKit | 1.8.1 (optional) | Our own panel; JLC's "Panel by JLCPCB" is the recommended order instead |
| poppler-utils (`pdfunite`) | any | PCBWay assembly drawing in `make_fab.sh` |
| PlatformIO | from pip, via `uv run --with platformio` | Firmware: Arduino-Pico (earlephilhower) through the maxgerhardt `platform-raspberrypi` |
| g++, make | C++17 | Host build of the renderer for the simulator |
| Node.js | 22 (tested) | rp2040js emulator tests |

Freerouting 1.9.0:

```bash
curl -L -o freerouting-1.9.0.jar \
  https://github.com/freerouting/freerouting/releases/download/v1.9.0/freerouting-1.9.0.jar
sha256sum freerouting-1.9.0.jar
# 9084a4888937a7f31f857ecc12aa7a37407f51160e4d2892dff9c9bb47ae3102
```

## Board pipeline

Everything is generated from [`design.py`](../hardware/design.py) (parts, values, footprints, nets) and
[`layout.py`](../hardware/layout.py) (placement). **Edit those, not the KiCad files.** Run from `hardware/`:

```bash
K="flatpak run --filesystem=/tmp --filesystem=$PWD --command=python3 org.kicad.KiCad"
KC="flatpak run --filesystem=$PWD --command=kicad-cli org.kicad.KiCad"

# Schematic, checked against design.py
python3 make_footprints.py                              # project footprints (wire pads, ...)
python3 make_schematic.py                               # .kicad_sch + .kicad_sym from design.py
$KC sch erc lights_power_board.kicad_sch                # expect 0 violations
$KC sch export netlist --format kicadsexpr -o build/board.net lights_power_board.kicad_sch
python3 check_netlist.py build/board.net                # "netlist matches design"

# Board: placement, hand power copper, routing
$K make_pcb.py place                                    # board FROM SCRATCH: parts, placement checks, GND planes
$K power_copper.py                                      # TI-layout regulator copper, locked
$K make_pcb.py dsn                                      # build/lights_power_board.dsn (In1 = GND plane only)
java -jar freerouting-1.9.0.jar -de build/lights_power_board.dsn -do build/lights_power_board.ses -mp 100
$K make_pcb.py finish                                   # import the .ses, silk, zone fill
$K jlc_prepare.py                                       # JLC rules, mask web, silkscreen, refill; never re-places

# Fab outputs
./make_fab.sh                                           # DRC first; then Gerbers, drill, positions, STEP,
                                                        # BOM/CPL, CPL check, PCBWay package
```

> **Never run `make_pcb.py place` on a routed board.** It rebuilds the board from scratch and throws the routing
> away. After routing, change values in place and use only `jlc_prepare.py` and `make_fab.sh`. Re-place only when
> you mean to re-route everything.

- **`make_fab.sh` refuses to write Gerbers while DRC has errors or unconnected items.** `--force` writes a review
  copy; never order from one.
- **`verify_jlc_cpl.py`** fetches JLC's footprints for every LCSC part from EasyEDA's public API into
  `build/easyeda/` on first run (network needed), then checks every CPL line by pin, and diodes/LEDs by pin name.
  `make_fab.sh` stops if any part fails.
- **`route.py`**, a purpose-written grid router, is the alternative to Freerouting
  (`$K make_pcb.py geometry`, then `uv run --no-project --with numpy --with scipy python route.py`, then
  `$K make_pcb.py import`). It routed the earlier, less dense versions; it stalls on the full-assembly board, which
  Freerouting routes.
- **Panel (optional):** `PANEL=1 KIKIT_PATH=<kikit lib dir> ./make_fab.sh` writes `fab_panel/` (`make_panel.py`).
- **Stack model and renders (optional):**
  `uv run --no-project --with cadquery --with matplotlib python stack.py build/board_3d.step`, then
  `uv run --no-project --python 3.11 --with "bpy==4.2.*" python render_stack.py <ESC-mount STL dir> build/meshes renders`.
  The ESC-mount and frame meshes come from a separate airframe model that is not in this repository.

Board files committed: the KiCad project, `fab/` (JLC: `gerbers.zip`, `jlc_bom.csv`, `jlc_cpl.csv`,
`drc_report.txt`), `fab_pcbway/`, outline DXF/STEP, schematic PDF. `build/` is not committed.

## Firmware

From `firmware/`. The toolchain lands in `firmware/.pio-core/` (git-ignored); the first build downloads it (about
7 minutes).

```bash
PLATFORMIO_CORE_DIR=$PWD/.pio-core uv run --with platformio pio run
# -> .pio/build/lights_board/firmware.uf2 and firmware.bin
```

- After editing `lights.pio`, regenerate its header and commit both (the Arduino-Pico build doesn't run pioasm):
  `.pio-core/packages/tool-pioasm-rp2040-earlephilhower/pioasm lights_firmware/lights.pio lights_firmware/lights.pio.h`
- A bench build that accepts lines without a checksum: add `-DALLOW_LINES_WITHOUT_CHECKSUM=1` to `build_flags`.
  Don't fly it.
- Flashing, over USB (BOOTSEL) or the UART: [flashing.md](flashing.md).

## Simulator and tests

From the repository root, with uv (it installs `pi/` editable plus pytest and pillow):

```bash
uv run pytest -m "not slow"      # Python package, renderer on a virtual clock, end to end over a pty (~1 min)
uv run pytest -m slow            # scripted flight (~85 s) and the firmware binary in rp2040js
```

- The host build of the renderer (`firmware/host/`, `make`) is built by the tests as needed.
- The emulator tests need `firmware.uf2` built (above) and `npm install` in `firmware/emu`; they skip otherwise. The
  RP2040 boot ROM downloads on the first run.
- A scripted flight with logs and a video:
  `uv run python sim/scenario.py` (writes `sim/runs/flight/`), then
  `uv run python sim/render_lights.py sim/runs/flight` (writes into `docs/renders/`).
- CI runs the same: [`.github/workflows/tests.yml`](../.github/workflows/tests.yml).

## Ordering

- JLCPCB, 5 boards minimum: [`hardware/ORDER.md`](../hardware/ORDER.md): PCB and assembly options, Panel by JLCPCB,
  via-in-pad fill, the placement-preview rotations to check, the extended parts.
- PCBWay turnkey, from 1 board: [`hardware/ORDER_PCBWAY.md`](../hardware/ORDER_PCBWAY.md).

`hardware/fab/` holds the R6 board's files, which passed the final independent review on 2026-12-12
([VALIDATION.md](VALIDATION.md#independent-reviews)). Follow ORDER.md's checklist before paying (live stock, JLCDFM,
the placement preview).

## Updating from the design repository

Until the design moves here for good, it is edited in a larger private repository and brought over with
`tools/extract_from_drone_test.sh`, one commit per update; see [`tools/README.md`](../tools/README.md).
