# Design

How the board, its firmware and the companion-computer software are put together, and why. Numbers come from
[`hardware/design.py`](../hardware/design.py), the single source for parts, nets and values, and from
[`hardware/README.md`](../hardware/README.md), which has the full working (datasheet tables, derating, clearances).

## Block diagram

```
 battery ──[5 A blade fuse, in the lead]── J1
                                            │
                    Q1 AO4485 reverse-polarity P-FET (D1 12 V Vgs clamp)
                                            │ VBAT
                    D2 SMBJ26A TVS ─────────┤──── C1/C2 input ceramics
                         ┌──────────────────┴──────────────────┐
                     F1 3 A                                 F2 1 A
                         │                                     │
              U1 LM76005 5 V / 5 A                  U2 LMR36520 5 V / 2 A ──► R3/R4 120k/10k sense
                         │ +5V (5.13 V)                        │ +5V_CUBE (5.17 V)            │
   ┌──────────┬──────────┼───────────────┐                     ├──► J3 POWER2 pins 1–2 ◄──────┘ pin 4
   J2 Pi    D3 ──► +5V_MCU ◄── D7 ◄── J9 USB VBUS              └──► PG ──► RP2040 GP14
            │        │
            │      U7 XC6206 3.3 V ──► U5 RP2040 + U6 2 MB flash + Y1 12 MHz
            │                             │ GP26–29 data, GP15 clock          │ GP0/GP1 UART0 ── J4 (1 kΩ series)
   R26 50 mΩ ── F3 1.5 A PTC ── +5V_LED   │                                    │ GP16 ── D6 WS2812C status LED
                    │                U3/U4 74AHCT125 (5 V) ── 33 Ω ── J5–J8 arm ports
                    └─────────────────────────────────────────────── pin 1 of each arm port
```

## Power tree

| Rail | Source | Loads | Peak | Typical |
|---|---|---|---|---|
| +5V, 5.13 V | U1 LM76005 behind F1 3 A | Pi 4 on J2 | 3.0 A | 0.6–1.3 A |
| | | Arm LEDs via R26 and F3 | ≤ 1.0 A budget (to measure) | ~0.3 A |
| | | RP2040, flash, LDO, two 74AHCT125, LEDs | 0.08 A | 0.04 A |
| | | **Total** | **≈ 4.1 A of 5 A** | ≈ 1.5 A |
| +5V_CUBE, 5.17 V | U2 LMR36520 behind F2 1 A | Flight controller, GPS, receiver, only when POWER1 drops out | ≈ 1.0 A of 2 A | 0 A |
| +3V3 | U7 XC6206 from +5V_MCU | RP2040 IO, flash, PG pull-up | | |
| +1V1 | RP2040 internal regulator | RP2040 core | | |

At 6S and 18 V (3.0 V/cell, worst case) the board draws about 1.3 A for the main rail plus 0.3 A for the backup.
The whole board draws at most about 2 A from the pack, so the 5 A lead fuse has margin and still blows on a short.

## Regulators

**LM76005 (main 5 V).** 60 V, 5 A, synchronous, internally compensated. Values from TI SNVSBK5A Table 8-1 and
§8.2.2:

- RT and SS/TRK open: 400 kHz, 6.3 ms soft start. EN tied to VIN; SYNC/MODE to GND (PFM at light load).
- L1 6.8 µH Sunlord MWSA1004S, Isat 12 A (TI asks over 8 A), 25 mΩ.
- Output 4 × 47 µF 16 V 1210 X5R. Input 2 × 10 µF 50 V plus 47 nF at the PVIN pins.
- BOOT 470 nF, VCC 2.2 µF, BIAS from VOUT through 10 Ω with 1 µF.
- Feedback R22/R23 = 82 k / 20 k: 1.006 V × 5.10 = **5.13 V**. V_FB 0.987–1.017 V gives 5.03–5.19 V; with 1 %
  resistors 4.95–5.27 V. Both are JLC basic parts; 100 k / 24 k would reach 5.255 V at the high V_FB.
- C30 47 pF C0G feed-forward. With 82 k the zero moves from 34 to 41 kHz and the pole from 173 to 210 kHz: about 3°
  less phase boost at the ~15 kHz crossover. 56 pF would restore it but is only an extended part.

**LMR36520A (backup 5 V).** 65 V, 2 A, synchronous, 400 kHz, auto PFM at light load (the forced-PWM FA was out of stock, 2026-12-17). TI SNVSBF0C Table 8-1:

- L2 10 µH Sunlord SWPA6045S, Isat 3.5 A. Output 2 × 22 µF, plus 2 × 47 µF hold-up (a Cube's POWER2 wants
  100–220 µF). Input 2 × 4.7 µF + 220 nF. BOOT 100 nF, VCC 1 µF. EN tied to VIN; PG to the RP2040 with a 10 kΩ pull-up.
- Feedback R24/R25 = 100 k / 24 k: **5.167 V**. V_FB 0.985–1.015 V gives 5.09–5.24 V; with 1 % resistors
  5.01–5.33 V. Raised from 5.02 V so the takeover dip stays above the Cube's 4.9 V even at the low tolerance.

**Output capacitance check (paper).** DC-bias derating is typical for the class, not part-specific: 47 µF 16 V X5R
1210 keeps 45–55 % at 5 V, 22 µF 25 V X5R 1206 keeps 55–65 %, then −15 % at 85 °C.

| | 5 V rail | Backup rail |
|---|---|---|
| Effective C_OUT, 25 °C / 85 °C | 85–105 / 72–89 µF | 66–81 / 56–69 µF |
| Minimum or maximum | TI Eq. 20 minimum for a 2.5 A step within 150 mV: 38 µF | Maximum for stability ≈ 440 µF |
| Ripple, full load | ≈ 6 mV p-p at 25.2 V | ≈ 6 mV p-p at 25.2 V |
| Worst step | 2.5 A (LED strobe + Pi boot): dip ≈ 130 mV | 0 → 1 A takeover: 75–110 mV |
| Worst case at the load | Pi 4.86 V (4.78 V with 1 % resistors) | Cube 4.98 V (4.90 V) |

## Protection

In order from the battery:

1. **Inline 5 A blade fuse in the J1 lead**, at the battery tap, off-board. Nothing on the board protects that lead.
2. **Q1 AO4485 P-FET** for reverse polarity: −40 V, about 15 mΩ. Its body diode starts it; R1 pulls the gate low and
   D1 (BZT52C12) clamps Vgs to about 12 V against the 20 V maximum (about 13 V estimated at 25.2 V; to verify on
   the first boards).
3. **D2 SMBJ26A TVS**, unidirectional: 26 V standoff, 28.9 V breakdown, 42.1 V clamp at 14.3 A. That is under the
   LM76005's 65 V, the LMR36520's 70 V and the 50 V input capacitors.
   - SMBJ30A was considered: it clamps at 48.4 V, too close to the 50 V caps, and gains nothing at 25.2 V.
   - For 6S LiHV (26.1 V full) fit SMBJ28A (45.4 V clamp). The POWER2 sense then reads 3.49 V briefly during a surge.
4. **F1 3 A and F2 1 A** (1206, 72 V), one per regulator branch, so a fault on one rail does not take the other.
5. **F3 1.5 A PTC** on the arm LED rail (trip 3 A). It stops a lasting arm-lead short from cooking the wiring, but it
   trips in seconds; until then the LM76005 current-limits and the Pi can brown out. True isolation would need a
   current-limit switch.

There is no electrolytic input capacitor (no room). Input bulk is three 10 µF 50 V ceramics plus each regulator's own
input capacitors; the TVS clamps hot-plug ringing.

## RP2040

Follows Raspberry Pi's *Hardware design with RP2040* minimal design. Differences:

| Item | Here | Reference / why |
|---|---|---|
| Flash | W25Q16JVUXIQ, 2 MB USON-8 | The Pico's part |
| Crystal | ABM8-272-T3 12 MHz, 15 pF load caps, 1 kΩ in XOUT | The guide's crystal |
| 3.3 V | XC6206 LDO from +5V_MCU | Small; 200 mA is plenty |
| USB series | 22 Ω | Guide says 27 Ω; 22 Ω is a JLC basic part and fine at full speed. D+/D− about 8 mm, not impedance-controlled |
| USB-C | GCT USB4110-GF-A, all-SMD, 5.1 kΩ CC pull-downs | All-SMD, so it fits on the underside under the POWER2 connector |
| USB ESD | USBLC6-2SC6 (U8) between the connector and the 22 Ω resistors | The port is plugged by hand at the field; cheap insurance |
| USB power | VBUS → D7 → +5V_MCU; D3 stops it reaching +5V | Flash with USB alone, without powering the arms or the Pi |
| Reset/boot | BOOTSEL button (TS-1088) via 1 kΩ to QSPI_SS; RUN 10 kΩ pull-up; SWD and RUN on test pads | Recovery without the UART |
| Status LED | WS2812C-2020 on GP16, supplied through two diodes, D3 Schottky + D8 1N4148W (~4.1 V) | 3.3 V data must clear 0.7 × VDD |

**Pin map.** GP26–29 arm data FR, FL, BL, BR (consecutive, so one PIO `out pins, 4` drives all four); GP15 the
shared clock (PIO side-set); GP0/GP1 UART0 to J4; GP14 backup power-good; GP16 status LED; GP4/8/9 spare on test pads.

**Flash layout.** The first 12 kB (0x3000) hold the second-stage bootloader and Arduino-Pico's OTA stage; the UART
updater never rewrites them. The application follows. The last 512 kB are a LittleFS area that stages a firmware
update until it is committed.

## Level shifting and arm ports

- **74AHCT125** (TI, TSSOP-14): TTL input thresholds, so 3.3 V logic in gives clean 5 V out. Outputs always enabled.
  U3 drives FL and BL, U4 FR and BR; gates 1–2 face the rear and drive the rear arm.
- One clock, buffered once per arm, plus one data line per arm: arms need not be daisy-chained.
- 33 Ω series resistors at every buffer output for the ~250 mm leads beside the phase wires. 47 pF C0G caps
  (C10–C17) at the connectors, fitted: 33 Ω × 47 pF ≈ 1.6 ns against a 2.5 µs bit, and they take the edge off
  hand-plug ESD.
- 10 kΩ pull-downs on clock and data keep the buffers' inputs low while the RP2040 boots.
- J4 has 1 kΩ in series on both lines, so neither side back-feeds the other when one is unpowered.

## Connectors

| Ref | Part | Pins |
|---|---|---|
| J1 | 2 SMD pads, 2.2 × 2.6 mm, 3.1 mm pitch, 18 AWG; bold silk 6S IN 25V, a filled + block | + inboard: battery +; − outboard (GND by the standoff, where a stray strand is harmless) |
| J2 | 2 SMD pads, 4.0 mm pitch; bold silk PI 5V OUT; D9 SMF6.0A TVS beside it | + inboard: +5 V to the Pi; − outboard |
| J3 | JST-GH SM06B-GHS-TB (C133065), right angle, top, mouth rearward | 1–2 +5V_CUBE, 3 NC, 4 battery sense, 5–6 GND (Cube POWER order); to the Cube's CLIK-Mate through a pin-for-pin adapter lead |
| J4 | JST-GH SM03B-GHS-TB (C514175), right angle, top, front edge, mouth forward; silk PI UART, G RX TX | 1 TX into the board (Pi TX), 2 RX out of the board (Pi RX), 3 GND; names from the Pi's side |
| J5–J8 | JST-GH SM07B-GHS-TB, right angle | 1 +5 V, 2 CLK, 3 DATA, 4 CLK_OUT NC, 5 DATA_OUT NC, 6 NC, 7 GND |
| J9 | GCT USB4110-GF-A, underside, under J3, shell flush with the rear edge | USB 2.0 full speed, flashing |

## Layout

- **Stack-up:** 6 layers, 1.6 mm, JLC's default stack. F.Cu signals + GND pour, **In1.Cu solid GND plane**, In2.Cu
  signals + power lanes + GND pour, In3.Cu signals + GND pour, **In4.Cu solid GND plane**, B.Cu signals + GND pour.
  In1 and In4 are exported to the router as power planes, so no track is ever routed on them. Four layers left the
  last nets routable only through long multi-via detours. All vias are epoxy filled and capped (JLC's default on
  6 layers), so vias in pads are fine.
- **Placement by region** ([`layout.py`](../hardware/layout.py)): RP2040 and its support on top in the centre; the
  buffers on the side strips; arm ports at the side edges facing their arms. No rear extension: a plain
  44.4 × 41 mm board. Rear edge: J3 on top at x −1.2 with J9 under it, and J1 at the right (x +7.45 / +10.55),
  beside the turned ESC's battery input. Front edge: J4 (GH3) in the centre, SW1 at the left, J2 at the right. J1
  (3.1 mm pitch) and J2 (4.0 mm) differ in pitch and bold silk; both regulators on the underside over the mount's window and the plate's
  hole, where the 4–4.5 mm inductors fit.
- **TI layout rules for the regulators** (SNVSBK5A §10, SNVSBF0C §10), drawn by hand and locked
  ([`power_copper.py`](../hardware/power_copper.py)): a 2 mm SW1 track from U1's SW pins over C23's pad into L1; a 1.6
  mm SW2 track into L2; C22 and C20 straight across PVIN/PGND; feedback parts at the FB pins with a thin sense line
  from L1's output node, away from SW1; 9 vias from L1's output to the top-side output caps.
- **Net classes** ([`make_pcb.py`](../hardware/make_pcb.py)), with a DRC rule failing any power track narrower than
  its class:

| Class | Track | Clearance | Nets |
|---|---|---|---|
| Battery | 0.8 mm | 0.15 | VBAT_IN, VBAT, VIN_PI |
| Rail5V | 1.0 | 0.15 | +5V, +5V_CUBE |
| Switch | 1.0 | 0.2 | SW1, SW2 |
| LED | 0.8 | 0.15 | +5V_LED_SW, +5V_LED |
| Power | 0.5 | 0.15 | VIN_BKP, +5V_MCU |
| Supply | 0.3 | 0.1 | +3V3, +1V1, VBUS, STATUS_VDD |
| Ground | 0.25 | 0.1 | GND |
| Default | 0.15 | 0.1 | signals |

  Signal clearance 0.10 mm is needed for the RP2040's 0.4 mm-pitch QFN (JLC allows 0.09). Power clearance 0.15 mm
  follows IPC-2221 B4 (0.13 mm up to 50 V, external under mask), with the TVS clamping at 42 V.
- **Thermal:** exposed-pad vias into In1 under U1, U2 and the RP2040; the regulators face the plate hole; the ESC's
  MOSFETs are above, and their heat rises away from the board.

## Firmware

Arduino-Pico (earlephilhower) through PlatformIO, built to UF2. Why not bare pico-sdk: PIO is available either way,
the timing is easy at 400 kHz, and the build is one command with no SDK checkout to keep in step.

| File | Role |
|---|---|
| [`lights_firmware.ino`](../firmware/lights_firmware/lights_firmware.ino) | RP2040 glue: UART0, PIO set-up, status LED, boot window, watchdog |
| [`renderer.cpp`/`.h`](../firmware/lights_firmware/renderer.cpp) | Protocol parser, per-LED patterns, ProfiLED frame encoder. No hardware calls, so it also builds on a PC |
| [`updater.cpp`/`.h`](../firmware/lights_firmware/updater.h) | Firmware-update frames over the UART; also hardware-free |
| [`flash_staging.h`](../firmware/lights_firmware/flash_staging.h) | Update staging in LittleFS, handed to the OTA stage on commit |
| [`lights.pio`](../firmware/lights_firmware/lights.pio) | `profiled`: four data lines plus side-set clock, 4 cycles per bit; `ws2812`: the status LED |

- **ProfiLED encoding**, as ArduPilot's `RCOutput`: per LED a start bit, then blue, red, green MSB first; two blank
  LED frames end an update. The CPU only fills the PIO FIFO (13 words for 2 LEDs per arm, 0.25 ms at 400 kHz).
- **Refresh:** a new command draws at once; animations at 100 Hz; a static scene once a second, so a glitch cannot
  stick.
- **Protocol:** ASCII lines, up to 250 characters, each with an NMEA-style XOR checksum; several commands per line,
  applied atomically; one reply per line. Reference: [protocol.md](protocol.md).
- **Boot:** sends all 16 LEDs per arm dark, prints `BOOT fw=<n> img=<CRC32> len=<bytes>`, then a 500 ms window that
  only parses lines, so an update can start before any rendering. A 4 s watchdog reboots a stalled main loop back
  into that window. The main loop handles at most 64 received bytes and 4 replies per pass, so a flood on the UART
  can't starve rendering or the watchdog.
- **Updates:** `U` enters binary-frame mode: `A5 5A | type | seq | length | payload | CRC32`, BEGIN / DATA (1 kB) /
  END (read-back CRC) / COMMIT / ABORT, each ACKed or NAKed. The image's first 12 kB must match what is in flash, so no
  power cut can remove the stage that recovers the board. A different stage needs USB.

## Companion-computer package

[`pi/src/edu450_lights/`](../pi/src/edu450_lights/), the `edu450-lights` command:

| Module | Role |
|---|---|
| `protocol.py` | Line format, checksum, default port and baud |
| `mavlink_state.py` | Vehicle state from MAVLink 2: link, arming, mode, failsafe, GPS/EKF, battery (smoothed voltage and the autopilot's charge state), RC emergency stop |
| `scenes.py` | Status, most urgent first, and the one-line scene for each |
| `link.py` | Sends a scene on change and every 2 s; reopens the port; logs rejected lines; pauses while a firmware update holds the lock |
| `autopilot.py` | Finds the autopilot's heartbeat, reads e-stop channel and battery thresholds, requests the message streams every 10 s |
| `flash.py`, `board_lock.py` | UART firmware update, and the lock that keeps `run` off the port meanwhile |
| `cli.py` | `run`, `scene`, `send`, `flash` |

All vehicle meaning lives here, not in the firmware, so it can be unit-tested and checked end to end in the simulator.

## Generators

| Script | Does |
|---|---|
| [`design.py`](../hardware/design.py) | Parts, values, footprints, nets, board geometry and stack heights |
| [`layout.py`](../hardware/layout.py) | Placement per part and side |
| [`make_footprints.py`](../hardware/make_footprints.py), [`make_schematic.py`](../hardware/make_schematic.py) | Project footprints; schematic and symbols from `design.py` |
| [`make_pcb.py`](../hardware/make_pcb.py) | Board from scratch (`place`), router inputs (`geometry`, `dsn`), router results back in (`import`, `finish`), net classes and DRC rules |
| [`power_copper.py`](../hardware/power_copper.py) | Hand-drawn, locked regulator copper |
| [`route.py`](../hardware/route.py) | Purpose-written A* grid router (rip-up and reroute, ground via stitching); Freerouting is used for the full-PnP board |
| [`jlc_prepare.py`](../hardware/jlc_prepare.py) | JLC rules, mask web, silkscreen clean-up, pour refill; never re-places |
| [`make_bom.py`](../hardware/make_bom.py), [`verify_jlc_cpl.py`](../hardware/verify_jlc_cpl.py) | BOM and CPL, and the CPL checked against JLC's own footprints |
| [`make_fab.sh`](../hardware/make_fab.sh) | DRC, then Gerbers, drill, positions, STEP, BOM/CPL, CPL verification, PCBWay package |
