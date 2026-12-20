# EDU-450 lights + power board

An open-hardware lights and power board for the Hexsoon EDU-450 quadcopter (and other 30.5 mm stacks). An RP2040
drives the four ProfiLED arm-light modules, a 5 V / 5 A buck powers a companion computer such as a Raspberry Pi, and
a second 5 V / 2 A buck gives the flight controller a backup supply on its POWER2 port. The companion computer
reads the autopilot's state over MAVLink and tells the board what to show: orientation colours, an anti-collision
strobe, and arming, mode, failsafe, battery and GPS/EKF status.

> **Status: not built yet.** The v1 board (R6: 6 layers, 44.4 × 41 mm) is designed, routed and DRC-clean, and has
> passed independent electrical and fabrication reviews. Fabrication files for JLCPCB and PCBWay are in
> [`hardware/fab_jlcpcb/`](hardware/fab_jlcpcb/) and [`hardware/fab_pcbway/`](hardware/fab_pcbway/) ([ordering](hardware/ORDER.md)),
> but no board has been fabricated or tested yet. The firmware and the companion-computer software are complete and
> pass their tests against a simulator and an RP2040 emulator, not yet against real hardware. Treat everything here
> as a work in progress.

## Pictures

![The lights + power board, top side, three-quarter view: RP2040 in the middle, four 7-pin arm ports on the side
edges, the POWER2 connector and the battery pads at the rear edge, the Pi UART connector, the Pi 5 V pads and the BOOTSEL
button at the front edge](docs/renders/board_top.png)

*Top side: RP2040, the four arm-light ports (JST-GH 7-pin) on the side edges. Rear edge: POWER2 (JST-GH 6-pin) and the
battery pads. Front edge: BOOTSEL, the Pi UART (JST-GH 3-pin) and the Pi 5 V pads.*

![The board's underside: the two buck regulators with their inductors, and the USB-C connector at the rear edge,
under POWER2](docs/renders/board_bottom.png)

*Underside: the 5 V / 5 A and 5 V / 2 A buck regulators, and the USB-C for flashing at the rear edge.*

![The board fitted under a 4-in-1 ESC in the EDU-450 frame, seen from the front: the Pi UART and Pi 5 V leads and
the BOOTSEL button at the board's front edge, the arm-light leads running from the arm tubes into the side
ports](docs/renders/board_in_frame.png)

*In the frame, seen from the front, under a 30.5 mm 4-in-1 ESC turned so its battery leads come in from the rear.
POWER2, the USB-C and the battery pads are at the rear; the Pi UART plug, the Pi 5 V pads and BOOTSEL are at the front.*

![Top-down view of a stock EDU-450 frame with the ESC lifted out: the board between the four arm roots, each arm's
LED lead coming out of its arm tube into the port facing it](docs/renders/board_top_down_no_esc.png)

*Top down, ESC lifted out: each arm's LED lead comes out of its arm tube and plugs into the port facing it.*

![Animation of the EDU-450 from above, its four arms' lights through a simulated flight: disarmed, armed with a
strobe, autonomous, failsafe, battery low, landing](docs/renders/lights_sim_edu450.gif)

*A simulated flight on the EDU-450's real top view (arms A–D as on the kit), drawn from the colours decoded out of
the real firmware's output (2× speed). [One panel per step](docs/renders/lights_sim_edu450_strip.png): dot = resting
colour, ring = flash colour.*

## What it does

- **Arm lights.** Four ProfiLED ports, each with its own buffered 5 V clock and data line, wired in the Hexsoon
  PDB-40A LED-port order so the kit's arm plugs fit 1:1. Steady, blink, breathe and chase patterns per LED, timed on
  the board's own clock.
- **Companion-computer power.** 3S–6S in, 5.13 V at up to 5 A out on two solder pads, with a TVS on the output.
- **Flight-controller backup power.** 5.17 V at up to 2 A on a Cube-style POWER2 connector, with battery voltage
  sensing on pin 4.
- **One UART for everything.** The companion computer sends scenes as checksummed text lines, and updates the
  firmware over the same three wires (a JST-GH 3-pin).
- **The board decides nothing.** It draws what it was last told and keeps drawing it if the companion computer goes
  quiet. All vehicle logic is in the Python package, where it is easy to test and change.

## Repository layout

| Path | What |
|---|---|
| [`hardware/`](hardware/) | KiCad project, generated from `design.py` (parts, nets) and `layout.py` (placement); fab outputs in `fab_jlcpcb/` (JLCPCB) and `fab_pcbway/`; ordering notes; early prototypes in `prototypes/` (Arduino, and the Cube Lua script the board replaced) |
| [`firmware/`](firmware/) | RP2040 firmware (Arduino-Pico, PlatformIO), its PC build for the simulator, and an rp2040js harness that runs the real binary |
| [`pi/`](pi/) | `edu450_lights`, the Python package and `edu450-lights` command for the companion computer |
| [`sim/`](sim/) | Simulator and its tests: the Pi code driving the firmware's own renderer, decoded back to LED colours |
| [`docs/`](docs/) | User guide, engineering docs, wiring diagrams, renders ([index](docs/README.md)) |

## Quick start

On the companion computer (Raspberry Pi: enable UART3 with `dtoverlay=uart3` in `/boot/firmware/config.txt`):

```bash
uv tool install ./pi
edu450-lights scene --list
edu450-lights send "?"                                   # OK fw=2 L=30 clk=400 pg=1 up=12 img=...
edu450-lights run --mavlink /dev/serial0 --baud 921600   # the arms follow the autopilot
```

For development, from the repository root:

```bash
uv run pytest -m "not slow"     # Pi package, firmware renderer on a virtual clock, end to end over a pty (~1 min)
uv run pytest -m slow           # scripted flight and the emulator (several minutes; see firmware/README.md)
cd firmware && PLATFORMIO_CORE_DIR=$PWD/.pio-core uv run --with platformio pio run   # firmware.uf2
```

## Documentation

**Using it:** [quick start](docs/quick-start.md) · [installation and wiring](docs/installation.md) ·
[first power-up](docs/bring-up.md) · [with a Raspberry Pi](docs/pi.md) · [standalone mode](docs/standalone.md)
(coming) · [ArduPilot setup](docs/ardupilot.md) · [firmware updates](docs/flashing.md) ·
[troubleshooting](docs/troubleshooting.md) · [safety](docs/safety.md) · [protocol](docs/protocol.md)

**Engineering:** [requirements](docs/REQUIREMENTS.md) · [design](docs/DESIGN.md) · [validation](docs/VALIDATION.md) ·
[building](docs/BUILDING.md) · [hardware notes](hardware/README.md) · [ordering](hardware/ORDER.md) ·
[firmware and simulator](firmware/README.md)

## Licence

Hardware under [CERN-OHL-P-2.0](LICENSES/CERN-OHL-P-2.0.txt), software and firmware under [MIT](LICENSES/MIT.txt).
[LICENSE.md](LICENSE.md) says which applies where. Contributions: [CONTRIBUTING.md](CONTRIBUTING.md).

This is a hobby design for a flying machine with a LiPo battery. Build and fly it at your own risk.
