# Using it with a Raspberry Pi

The board draws; the Pi decides. The `edu450-lights` command on the Pi reads the autopilot's state over MAVLink and
sends the board a scene for it. It also sends hand-written patterns and updates the board's firmware. Any Linux
computer with a 3.3 V UART works the same way; only the setup below is Pi-specific.

## Set up the Pi

1. **Enable UART3.** Add to `/boot/firmware/config.txt` (Raspberry Pi OS Bookworm; `/boot/config.txt` on older
   releases), then reboot:

   ```
   dtoverlay=uart3
   ```

   UART3 is GPIO4 (TX, header pin 7) and GPIO5 (RX, pin 29), and appears as `/dev/ttyAMA3`. Connect it to J4 with the
   [Pi UART lead](installation.md#pi-uart-lead).
2. **Serial-port access.** Your user must be in the `dialout` group: `sudo usermod -aG dialout $USER`, then log in
   again.
3. **Install the package** (Python 3.11 or newer), from a copy of this repository:

   ```bash
   uv tool install ./pi          # or: pip install ./pi
   edu450-lights --help
   ```

4. **Check the link:** `edu450-lights send "?"` should print `?  ->  OK fw=… L=30 clk=400 pg=1 up=… img=…`, and
   the board's status LED flashes white.

## The command

| Command | What it does |
|---|---|
| `edu450-lights run` | follow the autopilot over MAVLink and keep the arms showing its state, until stopped |
| `edu450-lights scene STATUS` | show one status's scene once, as `run` would; `--list` names them |
| `edu450-lights send LINE…` | send command lines ([protocol](protocol.md)); the checksum is added, each reply printed |
| `edu450-lights flash IMAGE` | update the board's firmware over the UART ([firmware updates](flashing.md)) |

`send` and `scene` take the board for a moment: a running `edu450-lights run` lets go of the port while they talk to
the board (so it can't swallow the replies), then carries on, and its 2 s refresh restores its own scene. To keep
yours, stop the service first (`sudo systemctl stop edu450-lights`).

Common options: `--port` (the board's UART, default `/dev/ttyAMA3`), `--lock-path` (the lock every program using
the board shares, default `/run/lock/lights-board.lock`), `--scheme freefly|aviation` and
`--brightness 0-100` (for `run` and `scene`).

## Follow the autopilot

```bash
edu450-lights run --mavlink /dev/serial0 --baud 921600
```

`--mavlink` takes a serial device or any pymavlink connection string. Only one program can read a serial port, so if
something else on the Pi also talks to the autopilot, put a MAVLink router in front of it and connect through that,
for example `--mavlink tcp:127.0.0.1:5760` or `--mavlink udpin:0.0.0.0:14550`. `--baud` must match the autopilot's
`SERIALn_BAUD` for that port (default 57600).

What it does:

- Until the autopilot's first heartbeat, and whenever heartbeats stop for 3 s, the arms breathe magenta.
- **Which autopilot.** It follows the first flight controller it hears (component 1, not a ground station or
  companion computer). If a second autopilot is on the same link within 2 s, as on a multi-vehicle radio network, it
  refuses to start: pass `--sysid` with your aircraft's `MAV_SYSID`. Later strays are ignored with a warning.
- Once the autopilot answers, the arms show "not ready" while its parameters load (a second or two).
- At start it reads the autopilot's emergency-stop channel (`RCn_OPTION` 31 or 165) and battery thresholds
  (`BATT_LOW_VOLT`, `BATT_ARM_VOLT`), and asks for the telemetry it needs every 10 s (ArduPilot 4.7 streams nothing
  unasked), and again as soon as heartbeats return after a gap (an autopilot reboot forgets the requests).
- It sends the current scene on every change and every 2 s. The full status table is in
  [protocol.md](protocol.md#what-edu450-lights-run-sends).
- When it stops, the board keeps showing the last scene: a vehicle that is still flying keeps its lights.
- While `edu450-lights flash` runs, it lets go of the port and resumes afterwards.

### Run it at boot (systemd)

`/etc/systemd/system/edu450-lights.service`, adjusted for your user, install path and autopilot connection:

```ini
[Unit]
Description=EDU-450 arm lights
After=network-online.target

[Service]
User=pi
SupplementaryGroups=dialout
ExecStart=/home/pi/.local/bin/edu450-lights run --mavlink /dev/serial0 --baud 921600
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now edu450-lights
journalctl -u edu450-lights -f          # [edu450-lights] armed, battery low, ...
```

`systemctl stop` ends it cleanly (SIGTERM), leaving the arms on their last scene.

## Colours, schemes and brightness

- **Orientation scheme:** `--scheme freefly` (default: front arms green, rear arms red, so two greens means it faces
  you) or `--scheme aviation` (left red, right green, the outer rear LEDs white, like aircraft position lights).
- **Brightness:** `--brightness 40` (percent, default 40). Full brightness is very bright at night and draws more
  current; see the LED budget in [bring-up](bring-up.md).
- **Different colours or patterns for a status:** the scenes are plain Python in
  [`pi/src/edu450_lights/scenes.py`](../pi/src/edu450_lights/scenes.py): colour constants at the top, one branch per
  status in `scene_for()`. Edit, reinstall (`uv tool install --force ./pi`), and run `uv run pytest` from the
  repository root to check every scene still fits one line.

## Writing your own patterns

Stop `edu450-lights run` first: it resends its own scene every 2 s. Then `edu450-lights send` the
[protocol](protocol.md) commands. Each LED is addressed as arm + number, `FR0` at the arm root and `FR1` outboard;
an arm name alone means all its LEDs, `ALL` means every LED.

| You want | Send |
|---|---|
| Front-right blinks once a second | `K FR FFFFFF 100 900` (100 ms on, 900 ms off) |
| A flash that walks round the aircraft | `K FR FFFFFF 100 900 0;K BR FFFFFF 100 900 250;K BL FFFFFF 100 900 500;K FL FFFFFF 100 900 750` (phase offsets of a quarter period) |
| A white strobe over a green orientation light | `C FR0 00FF00;K FR1 FFFFFF 40 1960 0 00FF00` (the last colour shows between flashes) |
| Everything breathes blue every 3 s, never below 10 % | `F ALL 0000FF 3000 10` |
| Green chasing round the arms | `R ALL 00FF00 120 1` |
| Dimmer | `L 20` |
| All off | `X ALL` |
| One daisy chain of 8 LEDs on the FR port | `N FR 8;N FL 0;N BL 0;N BR 0` |
| Ask the board how it is | `?` |

Commands on one line, separated by `;`, take effect together; if any of them is wrong, none does. Patterns are timed
from the board's own clock, so sending the same line again doesn't restart them.
