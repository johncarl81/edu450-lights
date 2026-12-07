# EDU-450 lights + power board: firmware and simulation

Firmware for the RP2040 on the lights + power board (`hardware/`), the Pi side that drives it,
and a simulator that proves, with no board, that the arms show exactly what the Pi asks for.

- **The board is a renderer.** It parses the Pi's commands and draws them on the four ProfiLED arms. It keeps
  drawing the last scene if the Pi goes quiet, and has no vehicle logic.
- **The Pi decides everything.** `edu450-lights run` turns MAVLink state into scenes
  (`../pi/src/edu450_lights/scenes.py`).

| Path | What |
|---|---|
| `lights_firmware/lights_firmware.ino` | RP2040 glue: UART0 to the Pi, PIO setup, status LED, main loop |
| `lights_firmware/renderer.{h,cpp}` | Protocol parser, per-LED patterns, ProfiLED frame encoder. No hardware calls, so it also builds on a PC |
| `lights_firmware/lights.pio`, `lights.pio.h` | PIO programs (`profiled`: 4 arms on one clock; `ws2812`: status LED) and their pioasm output |
| `platformio.ini` | RP2040 build to UF2 |
| `host/` | PC build of the renderer: `lights_host` (the board behind a pseudo-terminal) and `librenderer.so` (ctypes) |
| `../sim/` | ProfiLED decoder, protocol reference model, scripted-flight scenario, renderer, and the tests |
| `emu/` | Runs the real `firmware.uf2` in the rp2040js emulator and records the pins |
| `../pi/` | The Pi side: the `edu450_lights` package and `edu450-lights` command |

## Firmware

**Toolchain: Arduino-Pico (earlephilhower), not bare pico-sdk.**

- **PIO is available either way.** Arduino-Pico includes the pico-sdk, so `hardware/pio.h` works as in C.
- **The timing is easy.** At 400 kHz a two-instruction PIO program does all the bit timing. The CPU only fills the
  FIFO (13 words for 2 LEDs per arm, 0.25 ms), so nothing needs cycle counting or DMA.
- **The build is one command.** PlatformIO from pip builds Arduino-Pico straight to a UF2, with no CMake or SDK
  checkout to keep in step.

**Pins** (board README, "RP2040 pin map"):

| Pin | Use |
|---|---|
| GP26–29 | Data for FR, FL, BL, BR: one state machine drives all four with `out pins, 4` |
| GP15 | Clock: side-set on the same state machine |
| GP0 / GP1 | UART0 TX / RX to the Pi's UART3, 115200 8N1 |
| GP16 | WS2812 status LED: a second state machine |
| GP14 | Cube backup-supply power-good, read for `?` (R5 pulls it up) |

**ProfiLED output.** This is ArduPilot's encoding from `RCOutput.cpp`.

- **Per LED:** a start bit of 1, then blue, red and green, each MSB first.
- **End of update:** two all-zero LED frames.
- **Clock timing:** the data changes while the clock is low; the LEDs sample on the rising edge, half a bit later.
- **Idle:** the clock rests low, the same level as the board's 10 kΩ pull-downs during boot. Each bit-time is 4 PIO
  cycles, and the clock divider is recomputed from `clk_sys` for `CLK`.
- **Arms with fewer LEDs** than the longest arm get trailing zeros, which read as extra end frames.

**Refresh:**

- A new command draws at once.
- Anything animating redraws at 100 Hz; a static scene once a second, so a glitch on the long leads can't stick.

**Boot state:**

- Every LED starts off, so the arms get dark frames once a second.
- The status LED breathes dim blue until the first accepted line, then blinks dim green once a second.
- It flashes white for 30 ms on each accepted line and red on each rejected one.

### Protocol details

The protocol, with the checksum, `K`'s background colour, 250-character lines and board-clock pattern timing, is
in the board README's "Pi → board protocol". These details are only here:

- **Checksum suffix.** It is computed over the raw bytes before the last `*`; spaces or a CR may follow it. The hex
  digits may be either case.
  - XOR catches every single-bit error. The test flips each bit of a full scene line and checks that it is
    rejected or harmless.
  - The only flips that get through change a checksum letter's case, which reads as the same digit.
- **Pattern maths.**
  - Blink is lit when `(now - phase) mod (on + off) < on`.
  - Breathe is a raised cosine, dimmest at the start of each period.
  - Chase steps every `step_ms`. `R ALL` lights whole arms in the order FR → BR → BL → FL; on one arm it runs
    along the LEDs.
- **Parsing.** Commands are case-insensitive; CR and tab count as spaces. Blank lines get no reply.
- **Limits:**
  - `N` takes 0–16 LEDs per arm.
  - Single-LED targets are `FR0` to `FR15`.
  - Durations are up to 60000 ms.
  - `F` period is 50 ms or more; `R` step is 10 ms or more.
- **`N FR 0` leaves FR's LEDs showing their last colour.** Nothing is clocked into them any more. Send `X FR`
  first if they should go dark.
- **Replies carry no checksum.** The Pi only counts and logs `ERR` replies.

### Build

The toolchain lands in `.pio-core/`, inside this directory and git-ignored:

```bash
cd firmware
PLATFORMIO_CORE_DIR=$PWD/.pio-core uv run --with platformio pio run
# -> .pio/build/lights_board/firmware.uf2 and firmware.bin   (77 kB flash, 14 kB RAM)
```

For a bench board that also takes bare lines typed without a checksum, add
`-DALLOW_LINES_WITHOUT_CHECKSUM=1` to `build_flags` in `platformio.ini`. Don't fly that build.

**The toolchain is pinned** in `platformio.ini`: the platform at commit `b106a27` and the Arduino-Pico core at
`5ff4b2e` (1.60400.0).

- **Why:** the first 12 kB of every image (boot2, the OTA stage and the LittleFS bounds) come from the core, and a
  serial update must match the board's.
- **The cost of changing it:** a rebuild on another core version would be refused over the UART and need USB.
  Move the pins only together with a BOOTSEL flash.

The first build downloads the toolchain, which takes about 7 minutes. Later builds take seconds.

After editing `lights.pio`, regenerate its header and commit both:

```bash
.pio-core/packages/tool-pioasm-rp2040-earlephilhower/pioasm lights_firmware/lights.pio lights_firmware/lights.pio.h
```

### Flash

No tools are needed: the RP2040's boot ROM mounts as a USB drive.

1. Hold **BOOTSEL**, the TS-1088 at the front edge, left.
2. Plug a USB-C cable into J9 (under the rear edge), then release the button. A drive called `RPI-RP2` appears.
3. Copy `firmware.uf2` onto it. The board reboots into the firmware, and the status LED starts its blue breath.

If the board is already powered, hold BOOTSEL and short TP14 (RUN) to GND for a moment instead of replugging.

**USB alone powers only the RP2040** (VBUS → D7 → +5V_MCU). The 74AHCT125 buffers and the arm LEDs are on the
main +5 V, so the arms stay dark until a battery is in.

From the Pi, without the full service:

```bash
stty -F /dev/ttyAMA3 115200 raw -echo
cat /dev/ttyAMA3 &
# lights() appends the checksum: see the board README's "From a Pi shell"
lights "L 40;C FL FF0000;C BL FF0000;C FR 00FF00;C BR 00FF00"
lights "?"                        # OK fw=1 L=40 clk=400 pg=1 up=12
```

## Pi side

```bash
edu450-lights run --mavlink tcp:127.0.0.1:5760 --port /dev/ttyAMA3 [--scheme freefly|aviation] [--brightness 40]
```

UART3 needs `dtoverlay=uart3` in `/boot/firmware/config.txt`: GPIO4 is TX and GPIO5 is RX.

**What the Pi sends.** `arm_status_for()` picks a status, most urgent first, and `scene_for()` turns it into one
line. The line is sent on every change and again every 2 s.

- **Root LEDs (0)** always carry the orientation colours.
  - freefly: front green, rear red.
  - aviation: left red, right green, and the outer rear LEDs white.
- **Outer LEDs (1)** carry the status over their own orientation colour.

| Status | When | Arms |
|---|---|---|
| autopilot link lost | no heartbeat for 3 s (or none yet) | all breathe magenta, 2 s |
| motor emergency stop | the RC switch set to Motor Emergency Stop (option 31) is high, or Arm/Emergency Stop (165) is low while armed | all steady red |
| failsafe | autopilot `MAV_STATE_CRITICAL`/`EMERGENCY` not explained by a low battery (or with an unhealthy RC receiver, attitude estimate or fence in `SYS_STATUS`), or battery critical | all blink red 100/100 |
| battery low | smoothed voltage < `BATT_LOW_VOLT` (`BATT_ARM_VOLT` disarmed), Cube battery failsafe at its low level, or a Cube failsafe with the latest voltage under the threshold | outer: amber 500/500 |
| armed, GPS/EKF bad | no 3D fix, or the EKF can't navigate | outer: yellow 100/400 |
| returning / landing | RTL, SMART_RTL, AUTO_RTL, LAND | outer: white 250/250 |
| armed, computer flying | AUTO, GUIDED, GUIDED_NOGPS, CIRCLE, FOLLOW, ZIGZAG, and BRAKE and AVOID_ADSB (entered by the autopilot) | outer: cyan strobe 40/960, so a pilot can tell who is flying |
| armed | any other mode | outer: white strobe 40/1960 |
| disarmed, ready | pre-arm OK, 3D fix, EKF good | steady orientation colours |
| disarmed, not ready | otherwise | orientation colours breathe, 3 s |

**MAVLink and battery state.**

- **The Pi side runs MAVLink 2.** `edu450_lights` sets `MAVLINK20=1` before pymavlink loads, so the `charge_state`
  extension of `BATTERY_STATUS` arrives with the Cube's failsafe level.
- **If the link ever falls back to MAVLink 1,** battery low comes from the voltage alone. That uses the same
  `BATT_LOW_VOLT` that trips ArduPilot's low failsafe.

**If the Pi quits,** `edu450-lights run` closes the port and leaves the last scene showing. It does not blank the
arms of a vehicle that may still be flying.

## Simulation

Nothing here needs hardware. There are three layers, each checked against something written independently of
the firmware.

1. **Renderer core on a virtual clock** (`sim/tests/test_firmware.py`, about 1 s).
   - **How it runs:** `librenderer.so` from the firmware's own `renderer.cpp`. Every check reads colours back
     through the PIO model and the ProfiLED decoder (`../sim/profiled_decoder.py`).
   - **The decoder** knows only the ArduPilot framing.
   - **What it covers:** frame format, each pattern to the millisecond, the parser and its errors, atomic lines,
     random garbage, refresh rates, the status LED, and every scene the Pi can send.
   - **Reference model:** `../sim/reference.py` is the README protocol written again in Python, and it must agree
     with the firmware on 150 random command lines.
2. **Pi code to board over a pty, in real time** (`sim/tests/test_end_to_end.py`, about 10 s).
   - **The Pi side** is the real `ArmLightLink`.
   - **The board** is `host/build/lights_host` behind a pseudo-terminal the simulator owns, so a reboot really
     loses what was sent while the board was down.
   - **What it covers:** armed with strobe, a silent Pi, noise, and a reboot while the Pi runs (dark, then
     restored by the 2 s refresh).
3. **Scripted flight** (`sim/scenario.py`, `sim/tests/test_scenario.py`, about 85 s, marked `slow`).
   - **The fake Cube** packs real MAVLink frames, and pymavlink parses them back into the Pi's real
     `update_state` → `arm_status_for` → `scene_for` → `ArmLightLink`.
   - **The script:** boot, Pi start, Cube up, GPS/EKF ready, arm, GUIDED, EKF glitch, RC failsafe, LOITER, battery
     sag, Cube battery failsafe, LAND, disarm, Pi silent, line noise, board power cycle, Pi restart.
   - **Checks:**
     - every decoded frame equals the reference model replaying the lines the board received;
     - the Pi's decision and the board's last line at the end of each step;
     - hold at about 100 Hz with nothing received;
     - every noise line gets `ERR`;
     - after the power cycle, dark arms and a blue status breath until the Pi's line arrives.

```bash
# from the repository root
uv run pytest -m "not slow"                  # all tests but the scripted flight and the emulator
uv run pytest sim/tests/test_scenario.py
uv run python sim/scenario.py        # writes sim/runs/flight/
uv run python sim/export_timeline.py sim/runs/flight
# -> docs/renders/lights_sim_timeline.csv (+ .json): every LED's decoded colour at 30 fps
uv run --with pillow python sim/render_edu450.py
# -> docs/renders/lights_sim_edu450.gif and lights_sim_edu450_strip.png: the run drawn on the EDU-450's real top
#    view (sim/edu450_topview.json, made from the kit CAD by sim/make_edu450_topview.py)
```

The renders draw only decoded colours. Each GIF frame shows the brightest colour each LED had during the stretch of
flight it covers, so strobe flashes are never skipped between frames. `sim/render_lights.py` draws the same run as a
plain four-arm diagram (MP4, GIF and strip), for runs without the EDU-450 model.

4. **The real binary in an emulator** (`emu/run_firmware.mjs`, `sim/tests/test_emulator.py`, about 45 s,
   marked `slow`).
   - **How it runs:** the PlatformIO `firmware.uf2` boots in [rp2040js](https://github.com/wokwi/rp2040js),
     starting from the Raspberry Pi B1 boot ROM.
   - **Inputs:** lines are fed into UART0 RX at 115200 baud.
   - **Outputs:** the harness records GP26–29 at every rising edge of GP15, decodes the status LED on GP16 from its
     WS2812 pulse widths, and captures the UART0 replies.
   - **What it covers:** the parts the host build can't, namely the pin map, PIO side-set and shift direction, the
     clock divider, UART pins and baud, and `millis()`.
   - **Checks:** the Pi's real scenes, noise, `?` and `CLK 250`. Every frame matches the reference model; bits are
     2500 ns at 400 kHz and 4000 ns after `CLK 250`; the arms are dark until the first command; animations run at
     100 Hz; the status LED breathes blue and then blinks green.
   - **Emulator caveat:** rp2040js runs PIO from its own timer, unrelated to the simulated clock and blind to the
     clock divider and `[delay]`. The harness instead steps each state machine on simulated time, charging each
     instruction its delay cycles.
   - **Speed:** about 12 M instructions/s, roughly 15 s of wall time per simulated second at 200 MHz.

```bash
cd firmware
PLATFORMIO_CORE_DIR=$PWD/.pio-core uv run --with platformio pio run   # firmware.uf2
(cd emu && npm install)                                               # rp2040js; the boot ROM downloads on first run
cd .. && uv run pytest sim/tests/test_emulator.py                     # from the repository root
```

## Results (2026-12-06)

- **Unit, end-to-end and emulator tests:** 119 pass, including the slow ones. One is skipped: `test_cube_status_led.py` needs RPi.GPIO; it passes with a GPIO stub.
- **Scripted flight:** `sim/runs/flight`, freefly scheme, L 40.
  - **Bitstream:** all 6,900 frames decoded from the firmware's bitstream match the protocol reference exactly.
  - **Status:** all 14 checkpoints pass.
  - **Silent Pi:** the board held the battery-low scene at 99.5 Hz and received nothing.
  - **Noise:** all 5 noise lines got `ERR`: 7, 6, 9, 9, 7 (binary, run-on, then two lines with no checksum: a cut-off scene and a bogus command, then a binary prefix).
  - **Power cycle:** 5 dark frames and a blue status breath followed, then the scene was back within 1 ms of the Pi
    reopening the port.
- **Renders:** `docs/renders/lights_sim_edu450.gif` (the flight on the EDU-450's top view, 2× speed) and
  `lights_sim_edu450_strip.png` (one panel per step: dot = resting colour, ring = flash colour).
- **A bug the simulation found and fixed.** When the Cube's battery failsafe fired, the Pi showed the red failsafe
  for 2.5 s. Its 5 s-smoothed voltage still read above `BATT_LOW_VOLT`. A Cube failsafe with the latest voltage
  under the threshold now counts as battery low.
