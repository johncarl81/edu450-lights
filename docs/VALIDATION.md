# Validation

How the board, firmware and software are checked, and what has not been checked yet. Honest version: **no board has
been built**. Everything below is automated checks, simulation, paper analysis and review. The bench plan at the end
is what the first boards must pass.

## Automated hardware checks

| Check | What it catches | Tool | Status |
|---|---|---|---|
| ERC | Schematic errors | `kicad-cli sch erc` | 0 violations |
| Netlist parity | The schematic drifting from the source | [`check_netlist.py`](../hardware/check_netlist.py) against `design.nets()` | Matches: 76 nets, 139 parts |
| Placement checks | Courtyards, hole and boss keep-outs, per-region height limits (top under the ESC, bottom over the mount's window and ring), connectors facing out | `make_pcb.py place` | 0 problems |
| KiCad DRC with JLC rules | Track/space 0.10, hole-to-copper 0.20, annular rings, copper-to-edge 0.30, silk 0.15, mask web 0.10, unconnected items, schematic parity | `make_fab.sh` (refuses Gerbers unless clean) | R6: 0 violations, 0 unconnected, 0 parity errors (two documented exclusions: J9's plastic pegs inside J3's courtyard) |
| Power-width rules | Any power track narrower than its net class (Battery, Rail5V, Switch, LED, Power) | DRC rules written by `make_pcb.py` | Clean on R6 |
| CPL against JLC's footprints | Pin 1, rotation, origin; diodes and LEDs by the pad JLC **names** cathode, not by number | [`verify_jlc_cpl.py`](../hardware/verify_jlc_cpl.py), run by `make_fab.sh` | 120/120 on R6 (72 top, 48 bottom) |
| Net-class audit | A power net missing from the class table (how the 0.15 mm switch nodes got through) | [`power_checks.py`](../hardware/power_checks.py), run by `make_fab.sh` | 0 failures on R6 |
| Current-capacity path check | Every high-current path wide enough end to end, vias included (max-flow over the copper, IPC-2152) | `power_checks.py` | 0 failures on R6 |
| Ground-plane continuity | In1 and In4 solid GND planes, one piece each, no tracks or splits | `power_checks.py` | 0 failures on R6 |
| EMI layout | Hot loops with ground under them on the inner layers, no tracks under the switch nodes or feedback copper, every pour fragment stitched | [`emi_checks.py`](../hardware/emi_checks.py) | 0 failures on R6 |
| Pad spacing | SMD pads of different parts on different nets ≥ 0.2 mm | [`pad_spacing.py`](../hardware/pad_spacing.py) | 0 failures on R6 (two named U1 NC-pin exceptions) |
| JLC DFM | Fab's own check on the Gerbers | JLCDFM, by hand before ordering | Not yet |

## Simulation

All of it runs without hardware: `uv run pytest -m "not slow"` and `-m slow` from the repository root.

| Layer | What runs | Checked against | Tests |
|---|---|---|---|
| Renderer on a virtual clock | The firmware's own `renderer.cpp`, built for the PC; output read through a model of the PIO program and a ProfiLED decoder | A decoder that knows only ArduPilot's framing, and `sim/reference.py`, the protocol written again in Python; 150 random command lines must agree | [`test_firmware.py`](../sim/tests/test_firmware.py) (36) |
| Checksum | Every single-bit flip of a full scene line | Rejected or harmless (the only flips that pass change a hex letter's case) | `test_firmware.py` |
| Companion computer ↔ board | The real `ArmLightLink` talking to the firmware host build behind a pseudo-terminal, in real time | Decoded colours; a silent sender, noise, a reboot recovered by the 2 s refresh | [`test_end_to_end.py`](../sim/tests/test_end_to_end.py) (4) |
| Firmware updates | `updater.cpp` on the PC, and the full flasher over a lossy pty: resends, recovery in the boot window, the lock against `run` | CRCs, staged image, power-cut points | [`test_update.py`](../sim/tests/test_update.py) (21), [`test_flash.py`](../sim/tests/test_flash.py) (7) |
| Scripted flight | A fake autopilot packs real MAVLink 2; the real state tracker, scene logic, link and renderer follow it through boot, arming, GUIDED, EKF glitch, RC failsafe, battery sag and failsafe, landing, silent sender, line noise, board power cycle | Every decoded frame equals the reference model; status at each step; ~100 Hz hold while silent; `ERR` for every noise line | [`test_scenario.py`](../sim/tests/test_scenario.py) (slow, ~85 s) |
| Real binary in an emulator | The PlatformIO `firmware.uf2` booted in rp2040js from the B1 boot ROM; GP26–29 sampled on each GP15 rising edge, GP16 decoded as WS2812 | Pin map, PIO side-set and shift direction, clock divider (2500 ns bits at 400 kHz, 4000 ns after `CLK 250`), UART pins and baud, `millis()`, status LED | [`test_emulator.py`](../sim/tests/test_emulator.py) (slow) |

Plus unit tests of the Python package (scenes, state tracking, link, CLI): [`pi/tests/`](../pi/tests/).

**Known gap.** The emulator test expects the pre-updater start-up and fails 3 of 7 checks against firmware that
prints a `BOOT` line first; an updated harness is in progress. The emulator runs PIO from its own timer, so the harness
steps each state machine on simulated time itself.

A bug the simulation found: when the autopilot's battery failsafe fired, the arms showed the red failsafe for 2.5 s,
because the 5 s-smoothed voltage still read above the threshold. A failsafe with the latest voltage under the
threshold now counts as battery low.

## Paper analysis

From the TI datasheets (SNVSBK5A, SNVSBF0C), worked in [`hardware/README.md`](../hardware/README.md#power):

- Output capacitance after DC-bias and temperature derating, against TI's minimum and maximum.
- Ripple at full load, at 25.2 V and 18 V in.
- Load-step dips: 2.5 A on the 5 V rail (≈ 130 mV), 0 → 1 A takeover on the backup rail (75–110 mV, from PWM; the LMR36520A idles in PFM, so step 9 measures it).
- Worst-case voltage at the load with V_FB and resistor tolerances: Pi 4.86 V (4.78 V), Cube 4.98 V (4.90 V).
  This check moved the backup setpoint from 5.02 V, where the worst case was 4.83 V, under the Cube's 4.9 V.
- TVS clamp against the regulators' and capacitors' ratings, and the POWER2 sense voltage at the clamp.

Derating figures are typical for the capacitor class, not the specific parts. The bench must confirm them.

## Independent reviews

The 2026-12-07 R5 and R6 reports are in [reviews/](reviews/).

Before ordering, the routed board went to separate electrical and fabrication reviews by reviewers who had not
designed it. The first round stopped the order:

| Finding | Why the checks missed it | Change |
|---|---|---|
| Both switch nodes (SW1, SW2) routed at 0.15 mm, SW1 about 25 mm long, SW2 partly on the In1 ground plane | SW1/SW2 were in no net class, so they got the 0.15 mm default, and DRC only checks the minimum | Power stages re-placed per TI's layout guides, switch nodes and other critical copper drawn by hand and locked (`power_copper.py`); Switch and LED net classes; DRC rules that fail any power track under its class width |
| Feedback dividers and C30 away from the FB pins; sense not at the output caps | Placement rules didn't express it | FB parts at the FB pins, a thin sense line from the output node, away from SW |
| D4/D5 (C2286) would be placed reversed: a 180° correction assumed JLC's pin 1 was the cathode, but it is the anode | Pad numbers matched | `verify_jlc_cpl.py` now checks diodes and LEDs by the pad JLC names cathode |
| 13 nets routed on In1 | The router was allowed to use it | In1 exported as a power layer: plane only |
| Vias in SMT pads | | Order with epoxy fill and capping on all vias |
| F3 described as protecting the Pi from an arm short | | Description corrected: it trips in seconds; a current-limit switch would be needed |

Recommendations taken: an inline fuse ahead of Q1 (the J1 lead fuse). Considered and not taken: SMBJ30A (see
[DESIGN.md](DESIGN.md#protection)).

Later rounds, each by fresh reviewers given the files rather than the designer's conclusions:

| Round | Board | Verdict | What it found, and what changed |
|---|---|---|---|
| R5 electrical + fab (2026-12-07) | R5 placement | Fix first | J2's polarity reversed against J1; In2 tracks under U1's switch node and feedback. J1/J2 now both + inboard, J2 at 4.0 mm pitch with bold silk, a 5 V TVS (D9) at J2, keep-outs under the hot loops |
| R6 electrical + fab (2026-12-07) | 6 layers, routed | Fix first | No electrical blockers. Long stubs to the arm-port caps, extra RP2040/flash decoupling, the order sheet still calling J4 wire pads. Fixed; USB ESD (U8) added and C10–C17 fitted |
| R6 confirmation (2026-12-07) | R6 after fixes | Order | One pad-to-pad gap (C52/C56) widened; a pad-spacing gate added to `make_fab.sh` |
| R6 final (2026-12-12) | committed R6 board | Order | Fresh Gerber export identical to `hardware/fab_jlcpcb/`; every limit inside JLC's 6-layer rules; all earlier findings closed. Order-sheet fixes: stamp-hole tabs 2–6 mm from the corner chamfers, quantity wording. Notes: the status LED's data margin (≈ 3.2 V needed from 3.3 V), schematic field mismatches that don't reach the fab files |

## Hardware bring-up test plan

Props off throughout. Step-by-step instructions: [bring-up.md](bring-up.md). Each step must pass before the next.

| # | Test | Set-up | Pass |
|---|---|---|---|
| 1 | Visual | Both sides, magnifier | No bridges or tombstones; D4/D5, D1–D3, D7, D8 the right way round |
| 2 | Shorts | Meter, unpowered | TP1, TP2, TP4 not shorted to GND |
| 3 | USB only | USB-C, BOOTSEL | `RPI-RP2` drive appears; UF2 flashes; status LED breathes blue; `?` answers over J4 |
| 4 | Low-voltage power-up | Bench 12 V, 0.3 A limit, on J1 | +5V 5.03–5.19 V (TP2), +5V_CUBE 5.09–5.24 V (TP4), 3.3 V and 1.1 V present, `pg=1`, nothing warm |
| 5 | Reverse polarity | Bench leads swapped briefly, 0.3 A limit | No current (Q1) |
| 6 | Full voltage | Bench 25 V, 2 A limit | Rails as in step 4 |
| 7 | 5 V load step | Electronic load on J2, 0.5 → 3 A | Rail at the load stays ≥ 4.85 V; ripple recorded |
| 8 | Ripple under the arms' worst case | All arms white at `L 100`, strobing (`K ALL FFFFFF 40 1960`) | +5V ripple and dips recorded; LED current (TP2–TP11, 50 mV/A) ≤ 1 A |
| 9 | POWER2 takeover | Load on J3, 0 → 1 A from idle (U2 in PFM), at 18 V and 25.2 V | +5V_CUBE stays ≥ 4.9 V |
| 10 | Battery sense | J3 pin 4 at 25.2 V in | 1.94 V ± resistor tolerance |
| 11 | Thermal | 3 A on J2 for 10 minutes | Temperatures of U1, L1, U2, Q1 recorded; limits to be confirmed on the first boards |
| 12 | Arm patterns | One module per port | Each arm its own colour on the port facing it; blink, breathe, chase, `N`, `CLK 250` |
| 13 | UART update | `edu450-lights flash`, and `--recover` | New image boots, `img=` matches |
| 14 | In the aircraft, from the pack through the fuse | `edu450-lights run` against the autopilot | Every status in the scene table shows as specified |

## Results from the first boards

To fill in. One row per board per test.

| Board | Test # | Date | Result | Measured | Notes |
|---|---|---|---|---|---|
| | | | | | |
