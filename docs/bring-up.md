# First power-up and bring-up checklist

For a newly assembled board. Bench first, with a current-limited supply instead of a battery; the aircraft and its
battery come last. Expected values come from the design; they are **to be confirmed on the first boards**.

> **Props off** whenever the board is in the aircraft. **Fuse in the J1 lead** before it ever sees a battery.

Test points (net names from [`hardware/design.py`](../hardware/design.py)): TP1 `VBAT`, TP2 `+5V`, TP4 `+5V_CUBE`
(the POWER2 backup rail), TP5 `GND`, TP6 `CUBE_VSENSE` (POWER2 battery sense), TP11 `+5V_LED_SW`.

## Status LED

The small RGB LED on the board says what the firmware is doing.

| Status LED | Meaning |
|---|---|
| off | no firmware running: no power, in BOOTSEL (USB drive mode), or no firmware yet |
| slow dim **blue** breath | firmware running, no command received yet (arms dark) |
| dim **green** blink, once a second | running, has received commands |
| short **white** flash | a command line accepted |
| short **red** flash | a command line rejected (see `ERR` codes in [troubleshooting](troubleshooting.md)) |
| steady dim white, brighter flashes | firmware update in progress over the UART ([firmware updates](flashing.md)) |

## 1. Look before power

- [ ] Both sides: no solder bridges or tombstoned parts, especially round the RP2040, the two regulators and the
      USB-C.
- [ ] Resistance from TP1, TP2 and TP4 to GND (TP5): no shorts (the reading climbs as the capacitors charge).

## 2. USB only: the RP2040

- [ ] Hold BOOTSEL, plug in USB-C (J9). A drive called `RPI-RP2` appears.
- [ ] Copy `firmware.uf2` onto it ([firmware updates](flashing.md)). The status LED breathes blue.
- [ ] Optional: a 3.3 V USB-serial adapter on J4 through a GH 3-pin lead (adapter TX → pin 1 TX, RX → pin 2 RX, GND → pin 3 G), then
      `edu450-lights send "?" --port /dev/ttyUSB0` answers `OK fw=… pg=0 …` (`pg=0`: the backup supply is off on
      USB power).

The arm lights stay dark on USB alone: they run from the main 5 V rail.

## 3. Bench supply, 12 V at 0.3 A

Supply on J1, current limit 0.3 A, nothing on J2, J3 or the arm ports.

| Check | Expect |
|---|---|
| Supply current, idle | well under the limit, a few tens of mA |
| TP2, +5 V | 5.13 V (5.03–5.19 V) |
| TP4, +5 V backup | 5.17 V (5.09–5.24 V) |
| +3.3 V and +1.1 V (RP2040 supplies) | 3.3 V and 1.1 V |
| TP6, battery sense | supply ÷ 13 (0.92 V at 12 V) |
| `edu450-lights send "?"` | `pg=1` |
| Touch test after a minute | nothing warm |

## 4. Reverse polarity

- [ ] Swap the bench leads briefly, still at 0.3 A: no current flows, nothing changes. The input MOSFET blocks it.

## 5. Bench supply, 25 V at 2 A

- [ ] The checks from step 3 again (TP6 reads 1.92 V at 25 V).
- [ ] Load steps, with an oscilloscope if you have one:
  - +5 V: an electronic load on J2 stepping 0.5 → 3 A. The rail at the load stays above 4.85 V.
  - Backup: 0 → 1 A on J3 (pins 1–2 to 5–6). The rail stays above 4.9 V, the Cube's minimum.
- [ ] Arm lights: plug in the arm modules and send `edu450-lights send "L 100;C ALL FFFFFF"` (all white, full
      brightness). The LED current is the voltage from TP2 to TP11 at **50 mV per amp**: it must stay under 1 A
      total. Then a strobe over the colours (`edu450-lights scene armed`) while you watch the +5 V ripple.
- [ ] After 10 minutes at about 3 A on J2 with the arms lit, nothing is too hot to touch.

## 6. In the aircraft, on its battery

- [ ] Props off. Wire it up ([installation](installation.md)), with the 5 A fuse in the J1 lead.
- [ ] Check J2 polarity with a meter before the Pi goes on it.
- [ ] J1's negative is tapped at the power module's battery negative, on the battery side of any current shunt
      ([one battery-negative tie](installation.md#before-the-first-flight-one-battery-negative-tie)).
- [ ] Each arm shows its own colour on its own port: `edu450-lights send "C FR FF0000;C FL 00FF00;C BL 0000FF;C BR FFFF00"`.
- [ ] `edu450-lights run` ([using it with a Pi](pi.md)): the arms breathe magenta until the autopilot's first
      heartbeat, then breathe (not ready) or hold (ready) their orientation colours.
- [ ] Walk the statuses against the table in [protocol.md](protocol.md#what-edu450-lights-run-sends): arm (white
      strobe), GUIDED or AUTO (cyan strobe), RTL or LAND (white blink), the emergency-stop switch (steady red), the
      transmitter off for an RC failsafe (red blink), and a battery threshold set just above the pack's voltage
      (amber). Put back every parameter you changed.
- [ ] POWER2 takeover: with the board powering J3, unplug POWER1. The flight controller keeps running.
- [ ] Stop `edu450-lights run`: the arms keep the last scene. Power-cycle the board: arms dark, status LED blue,
      until `run` sends again (within 2 s).
- [ ] Update the firmware once over the UART (`edu450-lights flash firmware.uf2`) while USB is still easy to reach.
