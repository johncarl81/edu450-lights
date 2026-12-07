# Installation

Two ways to fit the board:

- **(a) A stock EDU-450.** Keep the kit's Hexsoon PDB-40A for the ESCs. The board takes over the arm lights, and
  optionally powers the Pi and backs up the flight controller.
- **(b) A 6S rebuild with any 30.5 mm 4-in-1 ESC.** The board sits under the ESC and takes over all of the PDB's
  other jobs. This is the layout it was designed for.

> **Props off, battery out** while you wire. Read [safety](safety.md) first.

## Connectors

Seen from above, front edge up; positions in the kit frame (x right, y forward, board centre at 0, 44.4 × 41 mm).
Full detail, with part numbers: [`hardware/README.md`](../hardware/README.md#connectors-and-pinouts).

| Ref | Where | Connector | Pins |
|---|---|---|---|
| J1 | top, rear edge, right (x +7.5 / +10.6) | 2 solder pads, 2.2 × 2.6 mm, 3.1 mm pitch, silk **− 6S +** | battery in: + outboard (right), − inboard. 18 AWG |
| J2 | top, front edge, right (x +7.5 / +10.6) | the same pads, silk **− 5V +** | +5 V out to the Pi: + outboard (right), − inboard. 18 AWG |
| J3 POWER2 | top, rear edge, just left of centre, mouth rearward | JST-GH 6-pin | 1–2 +5 V backup, 3 NC, 4 battery voltage sense, 5–6 GND (the Cube POWER order), through the [adapter lead](#power2-adapter-lead) |
| J4 | top, front edge, centre | 3 solder pads, 2 mm pitch, silk **TX RX G** | named from the Pi's side: TX ← Pi TX (into the board), RX → Pi RX (out of the board), G = GND. 3.3 V logic, 115200 8N1. 26 AWG |
| J5 / J8 | right edge, front / rear | JST-GH 7-pin | 1 +5 V, 2 CLK, 3 DATA, 4–6 NC, 7 GND (Hexsoon PDB-40A LED-port order) |
| J6 / J7 | left edge, front / rear | JST-GH 7-pin | as J5 |
| J9 | underside, rear edge, under J3, mouth rearward | USB-C | firmware flashing only; powers the RP2040, not the arm lights |
| SW1 | top, front edge, left | button | BOOTSEL, the backup way into USB flashing ([firmware updates](flashing.md)) |

**Arm ports:** J5 front right (FR), J6 front left (FL), J7 back left (BL), J8 back right (BR); each faces its arm.

> **J1 and J2 look the same. Don't swap them.** They are identical pads with + on the outboard side. **J1** (rear
> edge, silk **− 6S +**) takes the battery; **J2** (front edge, silk **− 5V +**) gives 5 V to the Pi. A battery
> lead on J2 puts up to 25 V on the 5 V rail and destroys the Pi and the board's logic. Read the silk before you
> solder, and before the Pi goes on, check with a meter that J2 gives about 5.1 V.

### POWER2 adapter lead

J3 is a JST-GH 6-pin; the Cube's POWER2 socket is a 6-pin Molex CLIK-Mate. The lead between them is wired **pin for
pin** (1–1, 2–2, … 6–6), about 120 mm long, 26 AWG.

| Pin | Signal |
|---|---|
| 1, 2 | +5 V backup (two contacts share the current; the board limits it to 1 A) |
| 3 | not connected |
| 4 | battery voltage sense (divided 1/13, for `BATT2`) |
| 5, 6 | GND |

Two ways to make it:

- **Splice (no crimping).** Cut a spare Cube power lead, keeping its CLIK-Mate end, and a pre-crimped JST-GH 6-pin
  lead. Join wire *n* of one to wire *n* of the other, with heat-shrink over each joint.
- **Crimp.** A JST GHR-06V-S housing with SSHL-002T-P0.2 contacts (26–30 AWG) at the board end, and the CLIK-Mate
  housing and contacts that mate with your Cube's POWER socket at the other (check those part numbers against the
  Cube's documentation).

Either way, before plugging it into the Cube: check continuity pin for pin, then power the board and check with a
meter that pins 1–2 read about 5.2 V to pins 5–6 at the Cube end.

## (a) Stock EDU-450

![Wiring for a stock EDU-450: the PDB's battery pads through a 5 A inline fuse to J1 at the rear right, J2 at the
front right and the J4 pads at the front to the Raspberry Pi, J3 through the adapter lead to the flight controller's
POWER2, the four arm LED leads to J5 to J8](images/wiring_stock_edu450.png)

1. **Mount.** Four Ø3.2 mm holes on the 30.5 × 30.5 mm pattern. Use M3 nylon standoffs at least 5 mm tall under the
   board (the regulators and the USB-C are on the underside). A printable adapter plate that puts a 30.5 mm mount on
   the stock frame is planned; **its STL is to come**. Leave the rear (J1, J3, USB-C) and the front (J2, J4, SW1)
   reachable.
2. **Arm lights.** Unplug the four arm LED plugs from the PDB's LED ports. Plug each into the board port nearest its
   arm: FR → J5, FL → J6, BL → J7, BR → J8. The pinout is the same as the PDB's, so they plug straight in. If a lead
   is short, add a 1:1 JST-GH 7-pin extension.
3. **Battery (J1, rear edge), with the fuse.** Solder an inline 5 A blade-fuse holder into the + lead, as close to
   the battery end as you can. Solder that end to the PDB's battery input pads and the other end to **J1** (silk
   **− 6S +**): + to the outboard pad, − to the inboard one. 18 AWG. The board has reverse-polarity protection, but
   check anyway. **Not J2** (see the warning above).
4. **Raspberry Pi power (J2, front edge, optional).** If the board powers the Pi: 18 AWG from J2's + pad (outboard,
   silk **− 5V +**) to **both** Pi 5 V pins (2 and 4), and from its − pad to two GND pins (6 and 9). Keep the leads
   short. **Check polarity, and that it reads about 5.1 V, before you plug in**: 5 V on the GPIO header bypasses the
   Pi's input protection. **Never power the Pi from its USB-C at the same time.** If the Pi has its own supply,
   leave J2 unconnected.
5. **Pi UART (J4 pads, front edge).** Three 26 AWG wires, named from the Pi's side on the silk: **TX** → Pi GPIO4,
   header pin 7 (UART3 TX); **RX** → Pi GPIO5, pin 29 (UART3 RX); **G** → a Pi GND, pin 30. Enable UART3
   ([using it with a Pi](pi.md#set-up-the-pi)).
6. **Flight-controller backup (J3, optional).** The [adapter lead](#power2-adapter-lead) goes from J3 to the Cube's
   POWER2. POWER1 stays on the PDB. Then set the BATT2 parameters ([ArduPilot setup](ardupilot.md)). For a flight
   controller with a JST-GH power port, make a lead to its pinout instead: +5 V to its 5 V pins, J3 pin 4 to its
   voltage-sense pin, GND to GND.
7. **Autopilot LED outputs.** If ArduPilot drove the arm lights through the PDB before, turn that off
   ([ArduPilot setup](ardupilot.md#what-not-to-set)).

## (b) 6S rebuild: 4-in-1 ESC stack

![Wiring for a 4-in-1 stack, with the ESC turned 180° so its battery input is at the rear beside J1: battery to the
power module, a fused tap from the power module's battery side to J1 at the rear right, the power module to the ESC
and POWER1, J3 through the adapter lead to POWER2, J2 and the J4 pads at the front to the Pi, arm LED leads to J5 to
J8](images/wiring_4in1_stack.png)

1. **Turn the ESC 180°.** Its battery leads then come off at the **rear**, beside the board's J1 pads, so both power
   inputs are on the same side. The lights board is not turned. Turning the ESC swaps its motor outputs diagonally
   (the output that drove the front-right motor now sits at the back left). Wire the motors to the nearest outputs,
   then remap the motor order, either in ArduPilot (`SERVOn_FUNCTION`: swap Motor1 ↔ Motor2 and Motor3 ↔ Motor4 on
   the outputs, which are diagonal pairs on a quad X) or in the ESC's own motor order. With **props off**, check
   every motor's position and direction with the motor test before the first flight.
2. **Move the ESC's capacitor.** Remount its low-ESR input capacitor wherever it fits, clear of the board, the rear
   connectors and the battery leads (for example on top of the ESC).
3. **Notch the ESC frame.** The USB-C (J9) sits under the board's rear edge and pokes 0.3 mm past it, over the
   printed ESC frame. The frame needs a 1.0 mm-deep relief notch at x −8.5 … +6.0, y −21.5 … −11.5 (kit frame,
   millimetres).
4. **Stack.** The board goes on the frame's 30.5 mm ESC mount, under the ESC. 4 × M3 × 8 male-female hex standoffs
   go through the board, and the ESC sits on its 2 mm grommets on top, held by M3 × 8 screws into the standoffs.
   That leaves 10 mm from the board's top to the ESC's underside. The board's tallest top-side parts are 4.5 mm, so
   check that the parts on your ESC's underside leave air between the two.
5. **Battery (J1), with the fuse.** Tap from the battery side of the power module (between the battery connector and
   the power module's input), through the inline 5 A fuse, to **J1** at the rear right (silk **− 6S +**). The ESC's
   own battery leads leave from the same rear side.
6. **Flight controller.** POWER1 stays on the power module; the [adapter lead](#power2-adapter-lead) goes from J3 to
   the Cube's POWER2. The board's backup regulator takes over if POWER1 drops out.
7. **Arm lights.** Each arm's LED lead runs out of its arm tube straight to the port facing it (FR → J5, FL → J6,
   BL → J7, BR → J8), with no plug in between. The leads need JST-GH 7-pin plugs in the PDB-40A order
   ([connectors](#connectors)).
8. **Pi power, Pi UART:** as in (a), steps 4 and 5. Dress the three J4 wires sideways under the ESC.
9. **Access when assembled.** The arm ports are reachable between the arm roots. At the rear: J3 and the USB-C face
   backwards, and J1's pads are at the right, beside the ESC's battery input. At the front: the J4 and J2 pads and
   SW1 are on the front edge, under the ESC's outline. The pads can be soldered with the ESC fitted (fine conical
   tip, at a low angle), but it is easier before; *to be confirmed on the first build*. Dress the rear arms' LED
   leads clear of the J1 lead and the POWER2 lead.

## Standalone (no Pi)

Planned, not available yet: the J4 pads are then wired to a flight-controller TELEM port. See [standalone.md](standalone.md).

## After wiring

Go through the [bring-up checklist](bring-up.md) before the first flight.
