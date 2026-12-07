# Installation

Two ways to fit the board:

- **(a) A stock EDU-450.** Keep the kit's Hexsoon PDB-40A for the ESCs. The board takes over the arm lights, and
  optionally powers the Pi and backs up the flight controller.
- **(b) A 6S rebuild with any 30.5 mm 4-in-1 ESC.** The board sits under the ESC and takes over all of the PDB's
  other jobs. This is the layout it was designed for.

> **Props off, battery out** while you wire. Read [safety](safety.md) first.

## Connectors

Seen from above, front edge up. Full detail, with part numbers: [`hardware/README.md`](../hardware/README.md#connectors-and-pinouts).

| Ref | Where | Connector | Pins |
|---|---|---|---|
| J1 | top, rear edge of the extension, left side | 2 solder pads, 18 AWG | 1 = battery + (outboard pad, further left), 2 = GND |
| J2 | top, front edge, left | 2 solder pads, 18 AWG | 1 = +5 V out (outboard pad), 2 = GND |
| J3 POWER2 | underside, rear extension | Molex CLIK-Mate 6-pin, Cube POWER order | 1–2 = +5 V backup, 3 = NC, 4 = battery voltage sense, 5–6 = GND |
| J4 | top, front edge, right; right-angle, mouth forward | JST-GH 3-pin | 1 = UART into the board, 2 = UART out of the board, 3 = GND. 3.3 V logic, 115200 8N1 |
| J5 / J8 | right edge, front / rear | JST-GH 7-pin | 1 +5 V, 2 CLK, 3 DATA, 4–6 NC, 7 GND (Hexsoon PDB-40A LED-port order) |
| J6 / J7 | left edge, front / rear | JST-GH 7-pin | as J5 |
| J9 | rear extension, edge | USB-C | firmware flashing only; powers the RP2040, not the arm lights |
| SW1 | beside J9 | button | BOOTSEL, for USB flashing |

**Arm ports:** J5 front right (FR), J6 front left (FL), J7 back left (BL), J8 back right (BR); each faces its arm.

## (a) Stock EDU-450

![Wiring for a stock EDU-450: battery to the PDB as before, the PDB's battery pads through a 5 A inline fuse to J1,
J2 and J4 to the Raspberry Pi, J3 to the flight controller's POWER2, the four arm LED leads to J5 to J8](images/wiring_stock_edu450.png)

1. **Mount.** Four Ø3.2 mm holes on the 30.5 × 30.5 mm pattern. Use M3 nylon standoffs at least 5 mm tall under the
   board (the regulators and J3 are on the underside). A printable adapter plate that puts a 30.5 mm mount on the
   stock frame is planned; **its STL is to come**. Leave the rear (J1, J3, USB-C) and the front (J2, J4) reachable.
2. **Arm lights.** Unplug the four arm LED plugs from the PDB's LED ports. Plug each into the board port nearest its
   arm: FR → J5, FL → J6, BL → J7, BR → J8. The pinout is the same as the PDB's, so they plug straight in. If a lead
   is short, add a 1:1 JST-GH 7-pin extension.
3. **Battery (J1), with the fuse.** Solder an inline 5 A blade-fuse holder into the + lead, as close to the battery
   end as you can. Solder that end to the PDB's battery input pads and the other end to J1: pin 1 (outboard pad) +,
   pin 2 GND. 18 AWG. The board has reverse-polarity protection, but check anyway. 
   J1's pads sit right above J3's plastic housing on the underside: keep each solder joint to 1–2 s so the housing doesn't melt.
4. **Raspberry Pi power (J2, optional).** If the board powers the Pi: 18 AWG from J2 pin 1 (+5 V) to **both** Pi 5 V
   pins (2 and 4), and from J2 pin 2 to two GND pins (6 and 9). Keep the leads short. **Check polarity before you
   plug in**: 5 V on the GPIO header bypasses the Pi's input protection. **Never power the Pi from its USB-C at the
   same time.** If the Pi has its own supply, leave J2 unconnected.
5. **Pi UART (J4).** J4 pin 1 → Pi GPIO4 (header pin 7, UART3 TX), J4 pin 2 → Pi GPIO5 (pin 29, UART3 RX), J4 pin 3
   → a Pi GND (pin 30). Enable UART3 ([using it with a Pi](pi.md#set-up-the-pi)).
6. **Flight-controller backup (J3, optional).** A Cube's own POWER2 lead (6-pin CLIK-Mate) plugs straight into J3.
   POWER1 stays on the PDB. Then set the BATT2 parameters ([ArduPilot setup](ardupilot.md)). For a flight
   controller with a JST-GH power port, make an adapter: +5 V to its 5 V pins, J3 pin 4 to its voltage-sense pin,
   GND to GND; check its pinout first.
7. **Autopilot LED outputs.** If ArduPilot drove the arm lights through the PDB before, turn that off
   ([ArduPilot setup](ardupilot.md#what-not-to-set)).

## (b) 6S rebuild: 4-in-1 ESC stack

![Wiring for a 4-in-1 stack, with the ESC turned 180° so its battery input is at the rear beside J1: battery to the
power module, a fused tap from the power module's battery side to J1,
the power module to the ESC and POWER1, J3 to POWER2, J2 and J4 to the Pi, arm LED leads to J5 to J8](images/wiring_4in1_stack.png)

1. **Turn the ESC 180°.** Its battery leads then come off at the **rear**, beside the board's J1 pads, so both power
   inputs are on the same side. The lights board is not turned: its rear extension carries J1, USB-C and (below) J3;
   J2 and J4 are at the front edge. Turning the ESC swaps its motor outputs diagonally (the output that drove the front-right motor now sits at
   the back left). Wire the motors to the nearest outputs, then remap the motor order, either in ArduPilot
   (`SERVOn_FUNCTION`: swap Motor1 ↔ Motor2 and Motor3 ↔ Motor4 on the outputs, which are diagonal pairs on a quad X)
   or in the ESC's own motor order. With **props off**, check every motor's position and direction with the motor
   test before the first flight.
2. **Move the ESC's capacitor.** Relocate its low-ESR input capacitor so it lies on top of the ESC, clear of the
   board and the battery leads.
3. **Stack.** The board goes on the frame's 30.5 mm ESC mount, under the ESC. 4 × M3 × 8 male-female hex standoffs
   go through the board, and the ESC sits on its 2 mm grommets on top, held by M3 × 8 screws into the standoffs.
   That leaves 10 mm from the board's top to the ESC's underside. The board's tallest top-side parts are 4.5 mm, so
   check that the parts on your ESC's underside leave air between the two.
4. **Battery (J1), with the fuse.** Tap from the battery side of the power module (between the battery connector and
   the power module's input), through the inline 5 A fuse, to J1. The ESC's own battery leads leave from the
   same rear side, beside J1. J1's pads sit right above J3's plastic housing on the underside: keep each solder joint to 1–2 s so the housing doesn't melt.
5. **Flight controller.** POWER1 stays on the power module; the Cube's POWER2 lead goes to J3. The board's backup
   regulator takes over if POWER1 drops out.
6. **Arm lights.** Each arm's LED lead runs out of its arm tube straight to the port facing it (FR → J5, FL → J6,
   BL → J7, BR → J8), with no plug in between. The leads need JST-GH 7-pin plugs in the PDB-40A order
   ([connectors](#connectors)).
7. **Pi power, Pi UART:** as in (a), steps 4 and 5.
8. **Access when assembled.** The arm ports are reachable between the arm roots. At the rear: USB-C, BOOTSEL and J3
   face backwards, and J1's pads are on the extension's rear edge, beside the ESC's battery input. At the front: J4
   plugs in from the front (right-angle, mouth forward) and J2's pads are on the front edge, under the ESC's
   outline. Both pairs of pads can be soldered with the ESC fitted (fine conical tip, at a low angle), but it is
   easier before; *to be confirmed on the first build*. Dress the rear arms' LED leads outboard of the rear
   extension, clear of the J1 lead and the POWER2 lead.

## Standalone (no Pi)

Planned, not available yet: J4 then goes to a flight-controller TELEM port. See [standalone.md](standalone.md).

## After wiring

Go through the [bring-up checklist](bring-up.md) before the first flight.
