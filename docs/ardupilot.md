# ArduPilot setup

Nothing on the autopilot is needed for the arm lights except a MAVLink port for the Pi. POWER2 backup power needs
three battery parameters if you want its voltage reported. Parameter names are ArduPilot 4.7's.

## The Pi's MAVLink port

On the TELEM port the Pi is wired to (`n` is its SERIAL number, e.g. TELEM2 = `SERIAL2`):

| Parameter | Value | Why |
|---|---|---|
| `SERIALn_PROTOCOL` | 2 | MAVLink 2: the battery failsafe level only arrives in a MAVLink 2 field |
| `SERIALn_BAUD` | 921 (or 57 default) | must match `edu450-lights run --baud` (921600, or 57600) |

No stream-rate parameters (`SRn_*`) are needed: `edu450-lights run` asks for the messages it uses itself and repeats
the request every 10 s, so it survives an autopilot reboot.

## What the lights read from the autopilot

`edu450-lights run` reads these at start and uses them; you don't set anything for the lights:

| Parameter | Used for |
|---|---|
| `RCn_OPTION = 31` (Motor Emergency Stop) or `165` (Arm/Emergency Stop) | the channel whose switch turns the arms steady red: 31 when high; 165 when low while armed (low is also its normal disarmed position) |
| `BATT_LOW_VOLT` | battery-low warning while armed |
| `BATT_ARM_VOLT` | battery-low warning while disarmed (the autopilot refuses to arm below it) |

The battery failsafe levels themselves come from the autopilot (`BATTERY_STATUS`), so the lights agree with it.

## POWER2 backup power (J3)

The board's backup rail feeds the flight controller only if POWER1 drops out; nothing needs setting for that. To have
the autopilot also report the battery voltage the board measures on POWER2 (J3 pin 4, through the
[adapter lead](installation.md#power2-adapter-lead) to the Cube's POWER2 pin 4, through a 120 kΩ / 10 kΩ
divider):

| Parameter | Value | Note |
|---|---|---|
| `BATT2_MONITOR` | 3 | analog voltage only; reboot after setting it |
| `BATT2_VOLT_PIN` | 13 on a Cube Black or Orange | the POWER2 voltage pin; for other flight controllers see their documentation |
| `BATT2_VOLT_MULT` | 13.0 | (120 k + 10 k) / 10 k; then calibrate it against a meter on the battery |

Leave `BATT2_CURR_PIN` unset: the board does not measure current. The sense voltage is 1.94 V at 25.2 V (6S full) and
is clamped below 3.3 V, so it is safe for the flight controller's ADC.

## Motor order with the ESC turned (4-in-1 stack)

In the 4-in-1 build the ESC is turned 180° (its battery input at the rear), so its motor outputs swap diagonally
([installation](installation.md#b-6s-rebuild-4-in-1-esc-stack)). With the motors wired to the nearest outputs, swap
Motor1 ↔ Motor2 and Motor3 ↔ Motor4 in `SERVOn_FUNCTION` (33 ↔ 34, 35 ↔ 36) for those outputs, or change the ESC's
own motor order instead. Then, **props off**, run the motor test and check that each motor is in the right place and
spins the right way before flying.

## What not to set

- **No ProfiLED outputs on the autopilot.** The board drives the arm lights; ArduPilot's own ProfiLED driver
  (`NTF_LED_TYPES` ProfiLED, and `SERVOn_FUNCTION` set to the ProfiLED or ProfiLED-clock functions on AUX outputs)
  is not needed. If the aircraft had them set up for the PDB's LED ports, turn them off so those outputs are free.
- **No LED Lua script.** If a Hexsoon LED script was installed in `APM/scripts`, remove it.
- **Don't share the Pi's serial port** with another program on the Pi; use a MAVLink router (see
  [using it with a Pi](pi.md#follow-the-autopilot)).
