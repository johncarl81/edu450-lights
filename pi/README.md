# edu450-lights (Python package)

Drives the EDU-450 lights + power board from a companion computer (a Raspberry Pi, or anything with a 3.3 V
UART). It turns the autopilot's MAVLink state into arm-light scenes, sends them over the board's J4 UART, and
updates the board's firmware over the same wire.

```bash
uv tool install ./pi            # or: pip install ./pi
edu450-lights run --mavlink /dev/serial0 --baud 921600 --port /dev/ttyAMA3
edu450-lights scene --list
edu450-lights scene armed
edu450-lights send "L 40;C ALL FF0000" "?"
edu450-lights flash firmware.uf2
```

| Module | What |
|---|---|
| `protocol.py` | Line format, checksum, port and baud |
| `mavlink_state.py` | The autopilot's state from MAVLink messages: link, arming, mode, failsafes, navigation, battery |
| `scenes.py` | Status, most urgent first, and the scene (one command line) that shows it |
| `link.py` | Keeps the board showing the current scene; reconnects, refreshes, logs rejected lines |
| `autopilot.py` | Finding the autopilot, reading its parameters, requesting telemetry |
| `flash.py`, `board_lock.py` | Firmware updates over the UART, and the lock that pauses `run` while one is in progress |
| `cli.py` | The `edu450-lights` command |

The protocol is in [`../docs/protocol.md`](../docs/protocol.md); the whole project in [`../README.md`](../README.md).
Tests: `uv run pytest` here, or from the repository root for these and the simulator's.

MIT licence; see [`LICENSE`](LICENSE).
