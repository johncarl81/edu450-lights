# Quick start

From a bare board to lit arms in five steps. Everything here is expanded in the other guides; the links say where.

> **Not built yet.** No board has been made at the time of writing. Values marked *to be confirmed on the first
> boards* come from the design and the simulator, not from hardware.

## What's on the board

The board comes assembled: every part is placed by the fab. You solder only the battery and Pi 5 V wires to pads.

| Connector | What plugs in |
|---|---|
| J1 (pads, rear edge, silk 6S IN 25V, + inboard) | battery in, 3S–6S, through an inline fuse |
| J2 (pads, front edge, silk PI 5V OUT, + inboard) | +5 V out to a Raspberry Pi (optional) |
| J3 POWER2 (JST-GH 6-pin, rear) | backup power to the flight controller (optional), through an adapter lead |
| J4 (JST-GH 3-pin, front) | the Pi's UART (or, later, a flight-controller TELEM port) |
| J5–J8 | the four arm-light leads |
| J9 USB-C (under the rear edge), SW1 BOOTSEL (front left) | firmware flashing |

**Don't swap J1 and J2** (3.1 mm vs 4.0 mm pitch, read the silk): the battery on J2 destroys the Pi
([installation](installation.md#connectors)).

## What else you need

- **An inline 5 A blade fuse and holder** (ATO/ATC or mini-blade, 18 AWG leads). Not optional: nothing else protects
  the battery lead.
- **18 AWG silicone wire** in red and black for J1 (and J2 if the board powers the Pi).
- **JST-GH 7-pin 1:1 leads**, only if the kit's arm LED leads don't reach the board.
- **A JST-GH 6-pin to CLIK-Mate 6-pin lead**, pin for pin, about 120 mm, if you want POWER2 backup power: make it
  from a spare Cube power lead and a pre-crimped GH lead ([how](installation.md#power2-adapter-lead)).
- **A JST-GH 3-pin to Dupont lead** for J4 to the Pi's header ([pinout](installation.md#pi-uart-lead)), or, for
  standalone mode later, a GH 6-pin to GH 3-pin TELEM lead ([standalone.md](standalone.md)).
- M3 standoffs and screws for the 30.5 mm mount, and for a stock EDU-450 the printable adapter plate (STL to come).
- A bench power supply with a current limit, for the first power-on.

## Five steps to lights on

1. **Flash the firmware over USB.** Hold BOOTSEL, plug in USB-C, copy `firmware.uf2` to the `RPI-RP2` drive. The
   status LED breathes blue. ([firmware updates](flashing.md))
2. **Bench test.** Bench supply on J1 at 12 V, 0.3 A limit: check the 5 V rails, then the reverse-polarity test.
   ([bring-up](bring-up.md))
3. **Install.** Mount the board (on a stock EDU-450's frame, or under any 30.5 mm 4-in-1 ESC), plug the arm LED
   leads into J5–J8, wire J1 (rear) through the fuse, J2 and J4 (front) to the Pi, J3 to the Cube through the
   adapter lead. ([installation](installation.md))
4. **Set up the Pi.** `dtoverlay=uart3`, then `uv tool install ./pi` and `edu450-lights send "?"`.
   ([using it with a Pi](pi.md))
5. **Lights on.** `edu450-lights scene ready` for a quick look, then run `edu450-lights run` as a service so the
   arms follow the autopilot. ([using it with a Pi](pi.md#follow-the-autopilot))

**Props off** for all of it. Read [safety](safety.md) before connecting a battery.
