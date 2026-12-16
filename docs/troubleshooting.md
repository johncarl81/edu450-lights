# Troubleshooting and FAQ

**The arms stay dark on USB power.** Expected. USB-C powers only the RP2040 (for flashing); the arm lights run from
the main 5 V rail, which needs the battery input (J1).

**The arms are dark and the status LED breathes blue.** The firmware is running but hasn't received a valid command
since it started. Check the UART wiring (J4 pin 1, TX, goes to the Pi's TX, GPIO4; pin 2, RX, to its RX, GPIO5), that UART3 is enabled
(`ls /dev/ttyAMA3`), and that `edu450-lights run` is running (`journalctl -u edu450-lights`).

**The status LED is off.** No firmware running: no power, the board is in BOOTSEL (USB drive) mode, or it has never
been flashed. See [firmware updates](flashing.md).

**The arms breathe magenta.** The Pi has no heartbeat from the autopilot: check `--mavlink` and `--baud` against the
autopilot's port, and `SERIALn_PROTOCOL 2` ([ArduPilot setup](ardupilot.md)).

**The log says "no reply to the last 5 lines".** `edu450-lights run` is sending but hears nothing back: the board
is unpowered, the wire from J4's RX pin (board → Pi) is open, or `--port` is wrong. It logs again when the board answers.

**`edu450-lights send` prints `no reply`.** Nothing came back within 0.5 s: wiring, baud (the board is fixed at
115200), the wrong `--port`, or the board unpowered.

**`ERR` replies.** The board rejected the whole line; nothing on it was applied.

| Code | Meaning | Usual cause |
|---|---|---|
| 1 | unknown command | a typo, or a command this firmware doesn't have |
| 2 | bad target | not `ALL`, `FR`/`FL`/`BL`/`BR`, or an LED number past 15 |
| 3 | bad colour | not six hex digits |
| 4 | bad number | out of range: durations up to 60000 ms, `F` period ≥ 50 ms, `R` step ≥ 10 ms, `L` 0–100, `N` 0–16, `CLK` 50–500 |
| 5 | wrong argument count | missing or extra values |
| 6 | line too long | over 250 characters with the checksum |
| 7 | bad character | binary noise on the line |
| 8 | bad checksum | line damaged on the wire, or a hand-made checksum is wrong |
| 9 | missing checksum | typed without `*HH`: use `edu450-lights send`, which adds it |
| 10 | no command | nothing but `;` before the checksum |

**"Checksum?"** Every line ends in `*HH`: the XOR of all bytes before the `*`, as two hex digits. It stops noise on
the long wire from changing a colour. `edu450-lights send` and `run` add it; for a shell, see
[protocol.md](protocol.md#from-a-shell).

**The colours are wrong (red shows as blue, and so on).** The board sends the ProfiLED order ArduPilot uses: blue,
red, green. If your modules expect another order they are probably not ProfiLED-compatible. *To be confirmed on the
first boards* with the EDU-450 kit's own modules.

**Flicker or random colours on one arm.** The leads are long and run beside the motor wires. Try a slower clock
(`edu450-lights send "CLK 250"`), check the plug, or change that port's filter capacitors (C10–C17, 47 pF, fitted
at every connector) to 100 pF.

**One LED of an arm is dark.** The board drives 2 LEDs per arm by default. For longer arms or a daisy chain, set the
count: `N FR 4`.

**A pattern I sent disappears after 2 s.** `edu450-lights run` is still running and resends its own scene; stop it
first.

**The Pi reports undervoltage** (`vcgencmd get_throttled` not `0x0`, or a lightning bolt). Use 18 AWG for J2, as
short as possible, to both 5 V pins and two GND pins; the 5 V rail is set high (5.13 V) to allow for the lead. Don't
also power the Pi from USB-C. *To be confirmed on the first boards.*

**The firmware update fails.** See [firmware updates](flashing.md): `--recover` for a board that doesn't answer,
USB and BOOTSEL as the last resort. A failed update leaves the old firmware in place.

**Who decides what the lights mean?** The Pi, always. The board only draws what it was last told, and keeps drawing
it if the Pi goes quiet, so the lights never go dark in flight because the Pi crashed.
