# Standalone mode (coming)

> **Not available yet.** This page describes the plan. Today the board needs a companion computer to tell it what
> to show ([using it with a Pi](pi.md)).

Standalone mode is for aircraft without a companion computer: the board reads the autopilot's MAVLink itself and
shows the same scenes `edu450-lights run` would.

## What it will show

The same as with a Pi ([status table](protocol.md#what-edu450-lights-run-sends)): orientation colours on the root
LEDs; on the outer LEDs a white strobe when armed, cyan when the autopilot is flying a mission or GUIDED, and the
warnings (battery low amber, GPS/EKF bad yellow, returning white); all red for a failsafe or emergency stop, magenta
breathing when the autopilot is silent.

## Wiring

A lead from a flight-controller TELEM port (JST-GH 6-pin, Pixhawk standard) to J4 (JST-GH 3-pin). J4's pins are
named from a Pi's side, so the flight controller's TX goes where the Pi's TX would:

![TELEM to J4: TELEM pin 2 TX to the J4 TX pad, TELEM pin 3 RX to the RX pad, TELEM pin 6 GND to the G pad; TELEM
+5V, CTS and RTS not connected](images/telem_adapter.png)

| TELEM pin | Signal | J4 pin |
|---|---|---|
| 1 | +5 V | **not connected**: the board has its own supply |
| 2 | TX (out of the flight controller) | 1 TX (into the board) |
| 3 | RX (into the flight controller) | 2 RX (out of the board) |
| 4, 5 | CTS, RTS | not connected |
| 6 | GND | 3 G |

## ArduPilot settings

For that TELEM port (`n` is its SERIAL number): `SERIALn_PROTOCOL 2` (MAVLink 2) and `SERIALn_BAUD 115` (115200, the
board's rate).

## How it will work

- The firmware parses MAVLink 2 on J4 instead of command lines: `HEARTBEAT`, `SYS_STATUS`, `GPS_RAW_INT`,
  `EKF_STATUS_REPORT`, `BATTERY_STATUS`, `RC_CHANNELS`.
- The decisions are a C++ port of [`mavlink_state.py`](../pi/src/edu450_lights/mavlink_state.py) and
  [`scenes.py`](../pi/src/edu450_lights/scenes.py); the simulator will run both on the same inputs and require the
  same scenes.
- It asks the autopilot for those messages and reads the e-stop channel and battery thresholds from its parameters.
- A build option, or MAVLink detected on J4, selects the mode. Firmware updates use USB in this mode.
