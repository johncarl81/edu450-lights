# Protocol: companion computer → board

The firmware is a renderer. It parses command lines and draws them on the arm lights. It has no timeout on the link
(a silent sender leaves the last scene showing), no vehicle logic and no state beyond the current pattern of each
LED. Its only watchdog guards its own main loop. What the lights mean is decided by the sender
(`edu450-lights run`, [`pi/src/edu450_lights/scenes.py`](../pi/src/edu450_lights/scenes.py)).

## Link

- J4, 3.3 V UART, **115200 8N1**. On a Raspberry Pi: UART3, `/dev/ttyAMA3`.
- ASCII lines ending in `\n`, at most **250 characters** including the checksum. Spaces or a CR after the 250th
  character don't count.
- **Checksum.** Every line ends in `*HH`, NMEA style: the XOR of all the bytes before the last `*`, as two hex
  digits (either case). Spaces or a CR may follow it. Lines without one are rejected (a bench build can accept them:
  `-DALLOW_LINES_WITHOUT_CHECKSUM=1`; don't fly it).
- Several commands can share a line, separated by `;`. They take effect in the same frame.
- **A line is atomic.** If any command on it fails, none of it applies.
- Commands are case-insensitive; CR and tab count as spaces. Blank lines get no reply.
- **Every non-blank line gets one reply**, without a checksum: `OK`, or `ERR <code> <reason>`:

| Code | Reason |
|---|---|
| 1 | unknown command |
| 2 | bad target |
| 3 | bad colour |
| 4 | bad number |
| 5 | wrong argument count |
| 6 | line too long |
| 7 | bad character |
| 8 | bad checksum |
| 9 | missing checksum |
| 10 | no command (`*00`, or only `;` before the checksum) |

**What the checksum can't catch.** XOR is cheap and catches every single-bit error, but not every lost-byte error:
dropping two identical bytes (a UART overrun loses contiguous bytes) leaves the XOR unchanged, so `L 100` can arrive
as `L 1`. The sender's full refresh every 2 s puts any such line right within 2 s. A CRC-8 would close this; it is
not worth a protocol change while the refresh bounds the damage.

At boot the firmware sends every LED dark (all 16 an arm can have, whatever `N` says), prints
`BOOT fw=<version> img=<CRC32> len=<bytes>` (the CRC covers the first `len` bytes of flash, the firmware's own
binary), then for 500 ms only parses lines, so an update can start before anything is drawn
([firmware updates](flashing.md)). When `N` shrinks, the next frame sends the dropped LEDs dark once.

## Targets and colours

- `ALL`, an arm (`FR`, `FL`, `BL`, `BR`: the aircraft's arms, front right and so on; the firmware maps them to the
  ports J5–J8 for the board's 180° fit), or one LED: `FR0`, `FR1`, … counted from the arm root outward (up to
  `FR15`).
- Colours are `RRGGBB` hex.
- A new command on a target replaces whatever pattern its LEDs had.
- **Patterns run on the board's own clock**, not from when the command arrived: blink, breathe and chase phases
  come from the board's uptime. Resending a scene is idempotent and does not restart its blinks, so the sender can
  repeat the current scene as often as it likes.

## Commands

| Command | Meaning | Example |
|---|---|---|
| `C <target> <rgb>` | steady colour | `C FL FF0000` |
| `K <target> <rgb> <on_ms> <off_ms> [phase_ms] [bg_rgb]` | blink; shows `bg_rgb` (default off) between flashes, so a strobe can sit on an orientation colour | `K BL1 FFFFFF 40 1960 0 FF0000` |
| `F <target> <rgb> <period_ms> [min_pct]` | breathe: a raised cosine, dimmest at the start of each period | `F ALL 0000FF 2000 10` |
| `R <target> <rgb> <step_ms> [width]` | chase; on `ALL` it lights whole arms in turn FR → BR → BL → FL, on one arm it runs along the LEDs | `R ALL 00FF00 120 1` |
| `X <target>` | off | `X ALL` |
| `L <0-100>` | global brightness, % (default 30) | `L 40` |
| `N <arm> <count>` | LEDs on that arm's port, 0–16 (default 2) | `N FR 8;N FL 0;N BL 0;N BR 0` |
| `CLK <kHz>` | ProfiLED clock, 50–500 kHz (default 400) | `CLK 250` |
| `U` | enter firmware-update mode ([flashing](flashing.md)); not for hand use | |
| `?` | status | `?` → `OK fw=2 L=30 clk=400 pg=1 up=1234 img=BFAAE9E4` |

In the `?` reply, `fw` is the firmware version, `pg` the backup supply's power-good, `up` the board's uptime in
seconds and `img` the CRC32 of the running image.

**Limits.** Durations up to 60000 ms. `F` period at least 50 ms; `R` step at least 10 ms. Blink is lit when
`(now - phase) mod (on + off) < on`.

**`N FR 0` leaves FR's LEDs showing their last colour**, because nothing is clocked into them any more. Send `X FR`
first if they should go dark.

## Output

- **ProfiLED encoding** (as ArduPilot's `RCOutput`): per LED a start bit of 1, then blue, red and green, MSB first;
  two all-zero LED frames end each update. Data changes while the clock is low; the LEDs sample on the rising edge.
- **Refresh:** a new command draws at once; anything animating redraws at 100 Hz, a static scene once a second, so a
  glitch on the long leads can't stick.
- Keep the clock at or below 500 kHz: the arm leads are about 250 mm of unshielded wire beside the motor phase
  wires.

## Boot state

- **Arms:** off, with dark frames once a second. Lit arms before the companion computer is up would look like "ready"
  navigation lights.
- **Status LED:** breathes dim blue until the first accepted line, then blinks dim green once a second. It flashes
  white on each accepted line and red on each rejected one.

## What `edu450-lights run` sends

The current scene as one line (`L <brightness>` first), on every change and again every 2 s. The repeat recovers a
board that rebooted; the board needs no other keep-alive.

- **Root LEDs (0)** always carry the orientation colours: `freefly` (front green, rear red) or `aviation` (left red,
  right green, outer rear LEDs white).
- **Outer LEDs (1)** carry the status, blinking over their own orientation colour.

| Status (`edu450-lights scene …`) | When | Arms |
|---|---|---|
| `link-lost` | no autopilot heartbeat for 3 s (or none yet) | all breathe magenta, 2 s |
| `emergency-stop` | the RC switch set to Motor Emergency Stop (option 31) is high, or Arm/Emergency Stop (165) is low while armed | all steady red |
| `failsafe` | autopilot `MAV_STATE_CRITICAL`/`EMERGENCY` not explained by a low battery (or with an unhealthy RC receiver, attitude estimate or fence in `SYS_STATUS`), or battery critical | all blink red 100/100 ms |
| `battery-low` | smoothed voltage under `BATT_LOW_VOLT` (`BATT_ARM_VOLT` when disarmed), or the autopilot's battery failsafe at its low level | outer: amber 500/500 |
| `navigation-bad` | armed without a 3D fix, or the EKF can't navigate | outer: yellow 100/400 |
| `returning` | RTL, SMART_RTL, AUTO_RTL, LAND | outer: white 250/250 |
| `autonomous` | AUTO, GUIDED, GUIDED_NOGPS, CIRCLE, FOLLOW, ZIGZAG, and BRAKE and AVOID_ADSB (entered by the autopilot) | outer: cyan strobe 40/960, so a pilot can tell who is flying |
| `armed` | any other mode | outer: white strobe 40/1960 |
| `ready` | disarmed, pre-arm checks pass, 3D fix, EKF good | steady orientation colours |
| `not-ready` | disarmed otherwise | orientation colours breathe, 3 s |

Telemetry that stops arriving is not trusted: a GPS fix, EKF state, pre-arm result, voltage or charge state not
refreshed for 1.5 s (three request intervals) counts as unknown or bad. **GPS is required:** an aircraft that
navigates without GPS (optical flow, motion capture) shows `not-ready` on the ground and `navigation-bad` armed.

## From a shell

```bash
stty -F /dev/ttyAMA3 115200 raw -echo
cat /dev/ttyAMA3 &                                    # replies
lights() {                                            # appends the *HH checksum
  local line="$1" checksum=0 i
  for ((i = 0; i < ${#line}; i++)); do checksum=$((checksum ^ $(printf '%d' "'${line:i:1}"))); done
  printf '%s*%02X\n' "${line}" "${checksum}" > /dev/ttyAMA3
}
lights "L 40;C FL FF0000;C BL FF0000;C FR 00FF00;C BR 00FF00"
lights "K ALL FFFFFF 40 1960"                         # anti-collision strobe
lights "?"
```

Or `edu450-lights send "L 40;C ALL FF0000" "?"`, which adds the checksum and prints each reply.
