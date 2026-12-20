# Requirements

What the board must do, and why. Each requirement has a status and says where it is checked.

- **Met:** designed and checked by the means listed (paper, DRC, simulation). Not yet on a real board unless it says so.
- **Partly:** designed, but a check is missing or a known issue is open.
- **Not yet:** not designed, or waiting for the first boards.

No board has been built. Every hardware requirement below still needs the bench tests in
[VALIDATION.md](VALIDATION.md#hardware-bring-up-test-plan). The current layout state: the power stages were re-placed
after the first independent review and the board is **not routed**; `hardware/fab_jlcpcb/` still holds the previous routed
board, which must not be ordered ([`hardware/TODO.md`](../hardware/TODO.md)).

## Functional

| # | Requirement | Why | Status | Where checked |
|---|---|---|---|---|
| F1 | Drive four ProfiLED arm modules (clock + data), each arm on its own buffered clock and data line | The kit modules may or may not be daisy-chained; separate lines work either way | Met | Schematic/netlist ([`design.py`](../hardware/design.py)); bitstream in simulation and in the emulator |
| F2 | Patterns per LED: steady, blink (with background colour), breathe, chase, off; global brightness; LEDs per arm; clock rate | Orientation colours with a strobe on top, status blinks, bench tests | Met | [`sim/tests/test_firmware.py`](../sim/tests/test_firmware.py), reference model agreement |
| F3 | Patterns timed on the board's own clock, so resending a scene is idempotent | The sender refreshes every 2 s to recover a rebooted board without restarting blinks | Met | `test_firmware.py`, `test_end_to_end.py` |
| F4 | Keep drawing the last scene if the sender goes quiet; dark arms at boot | A vehicle may still be flying when the companion computer dies; lit arms before orders would look like "ready" | Met | `test_end_to_end.py`, `test_scenario.py` (silent Pi, power cycle) |
| F5 | Reject corrupted command lines | Noise on a 3-wire UART beside motor wiring must not change a colour | Met | Checksum on every line; every single-bit flip of a scene line rejected or harmless (`test_firmware.py`) |
| F6 | Pi-driven mode: the companion computer turns MAVLink state into scenes | Keeps vehicle logic testable in Python | Met (software) | [`pi/tests/`](../pi/tests/), scripted flight in [`sim/scenario.py`](../sim/scenario.py) |
| F7 | Standalone mode: the board reads MAVLink from a flight-controller TELEM port itself | Aircraft without a companion computer | Not yet | Planned: [standalone.md](standalone.md) |
| F8 | Field-updatable firmware over J4, power-cut safe | The stack must not need disassembly to update | Met (simulated) | [`sim/tests/test_update.py`](../sim/tests/test_update.py), [`test_flash.py`](../sim/tests/test_flash.py); USB BOOTSEL as recovery |
| F9 | Report backup-supply power-good to the sender | Lets the companion computer see that the flight controller's backup is up | Met (design) | LMR36520 PG on GP14, `pg=` in the `?` reply |

## Electrical

| # | Requirement | Why | Status | Where checked |
|---|---|---|---|---|
| E1 | Input 3S–6S (designed for 6S, 25.2 V full), surviving hot-plug surges and reverse polarity | The board taps the battery directly | Partly | Q1 AO4485 reverse-polarity P-FET with D1 12 V Vgs clamp, D2 SMBJ26A TVS (42.1 V clamp, under the regulators' 65/70 V and the 50 V input caps). Paper only; bench reverse-polarity test pending. 6S LiHV needs SMBJ28A |
| E2 | The J1 lead is protected | A short in the lead or on the input side would otherwise see only the battery's limit | Met (design) | Inline 5 A blade fuse at the battery tap, off-board ([`hardware/README.md`](../hardware/README.md#power)) |
| E3 | 5 V / 5 A for a Raspberry Pi 4, the logic and the arm LEDs, Pi ≥ 4.75 V worst case at the end of its lead | Pi 4 undervoltage threshold | Met (paper) | LM76005 at 5.13 V typ (5.03–5.19 V from V_FB tolerance; 4.95–5.27 V with 1 % resistors); worst case at the Pi 4.86 V (4.78 V with resistor tolerance) after a 2.5 A step and ≈ 15 mΩ of lead. Bench load step pending |
| E4 | Independent backup supply for the flight controller's POWER2, 4.9–5.5 V through a 0 → 1 A takeover step | A Cube needs 4.9 V minimum; POWER2 takes over when POWER1 drops out | Met (paper) | LMR36520 at 5.167 V; worst case 4.98 V (4.90 V with 1 % resistors). Own 1 A fuse (F2). Bench takeover step pending |
| E5 | POWER2 battery sense ≤ 3.3 V, including at the TVS clamp | The Cube's ADC range | Met (SMBJ26A) | 120k/10k: 1.94 V at 25.2 V, 3.24 V at the 42.1 V clamp. With the SMBJ28A option: 3.49 V briefly during a surge, current-limited by the 9.2 kΩ source |
| E6 | Arm-light drive at 5 V logic, with the arm LED rail current-limited and measurable | The modules need 5 V logic (3.3 V is not enough); a shorted arm lead must not take the Pi down for long | Partly | 74AHCT125 (TTL inputs) with 33 Ω source terminations; F3 1.5 A PTC and R26 50 mΩ sense. F3 trips in seconds, so the Pi can still brown out first; true isolation needs a current-limit switch (not yet) |
| E7 | Arm-light power budget ≤ 1 A total | Leaves the rail ≈ 4.1 A of 5 A at peak | Not yet | Measure all-white current on the first boards (TP2–TP11, 50 mV/A) |
| E8 | Arms stay dark while the RP2040 boots or sits in BOOTSEL | No random colours at power-up | Met (design) | 10 kΩ pull-downs on clock and data ahead of the buffers |
| E9 | USB alone powers the RP2040 for flashing without back-feeding the board | Flash on the bench with no battery | Met (design) | D7 VBUS → +5V_MCU, D3 blocks +5V_MCU → +5V |

## Mechanical

| # | Requirement | Why | Status | Where checked |
|---|---|---|---|---|
| M1 | 30.5 × 30.5 mm M3 stack pattern, directly under a 4-in-1 ESC | One coherent stack on the ESC mount | Met | [`design.py`](../hardware/design.py) holes, placement checks in `make_pcb.py place` |
| M2 | Outline 44.4 × 41.0 mm, the ESC's own, with no extension | Matches the ESC; nothing reaches past it towards the arm-root MT60 clips | Met (design) | `design.py` outline. The USB-C's shell is flush with the rear edge; the printed ESC frame needs a 1.0 mm relief notch so a plug fits |
| M3 | Stack height: M3 × 8 standoffs plus the ESC's 2 mm grommets; parts under the ESC ≤ 4.5 mm | 10 mm from board top to ESC underside; leaves about 3.5 mm of air if the ESC has 2 mm of parts underneath | Partly | Per-region height checks in `make_pcb.py place`. The ESC's underside part height is still to measure |
| M4 | Underside parts within the mount's clearances: ≤ 6.5 mm over the frame window, ≤ 2.5 mm over the frame ring, nothing on the insert bosses | The regulators sit over the plate's 40 mm hole | Met | `make_pcb.py place` region checks |
| M5 | Connectors reachable after assembly: J3, USB-C and the J1 pads at the rear edge, beside the ESC's battery input; J4 (GH3, mouth forward), the J2 pads and SW1 at the front edge | No disassembly to plug in, flash or solder the leads | Partly | R5/R6 placement. To re-check on the first build: J1 beside the ESC's battery leads and the rear clips, J2 soldering and the J4 plug under the ESC's front edge, and the relocated ESC capacitor |
| M6 | Arm ports in the PDB-40A 7-pin JST-GH LED-port order (1 +5 V, 2 CLK, 3 DATA, 4–5 chain outputs NC, 6 NC, 7 GND) | The kit's arm plugs fit 1:1 | Met (design) | Pinout from the PDB-40A manual; the 1.25 mm GH pitch measured on a real plug (7.43 mm across the end pins) |
| M7 | Mounting on a stock EDU-450 (PDB kept) | Fit without the 4-in-1 rebuild | Not yet | Printable adapter planned; STL to be made |

## Manufacturing

| # | Requirement | Why | Status | Where checked |
|---|---|---|---|---|
| P1 | Fully machine-assembled (JLC PCBA, both sides); only the J1/J2 lead wires are hand-soldered | Repeatable builds, no fine-pitch hand soldering | Met (design) | BOM/CPL generated from `design.py`; every part has an LCSC number |
| P2 | Inside JLC 6-layer capabilities, checked by KiCad DRC with JLC's rules | Fab acceptance | Met (design) | Rules in `make_pcb.BOARD_RULES` / `.kicad_dru`; R6 DRC 0 violations / 0 unconnected / 0 parity; independent fab review 2026-12-12: order. JLCDFM by hand at ordering |
| P3 | Every placement (pin 1, polarity, origin) matches JLC's own footprints | JLC places with its footprints, not KiCad's | Met (120/120 on R6) | [`verify_jlc_cpl.py`](../hardware/verify_jlc_cpl.py), diodes and LEDs by pin name |
| P4 | A turnkey alternative that assembles a single board | Fewer boards for a first build | Met | `fab_pcbway/` ([`ORDER_PCBWAY.md`](../hardware/ORDER_PCBWAY.md)) |
| P5 | Every KiCad file generated from source | Schematic, board and BOM cannot drift apart | Met | `check_netlist.py` compares the exported netlist with `design.py` |
