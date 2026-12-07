# Installation

Two ways to fit the board:

- **(a) A stock EDU-450.** Keep the kit's Hexsoon PDB-40A for the ESCs. The board takes over the arm lights, and
  optionally powers the Pi and backs up the flight controller.
- **(b) A 6S rebuild with any 30.5 mm 4-in-1 ESC.** The board sits under the ESC and takes over all of the PDB's
  other jobs. This is the layout it was designed for.

> **Props off, battery out** while you wire. Read [safety](safety.md) first.

## Connectors

**The board is fitted turned 180°:** its extension (J3, J4, USB-C) faces **forward** and the J1/J2 pads face the
**rear**. Positions below are as fitted, seen from above with the aircraft's front up. The hardware files describe
the same board with the extension at the rear, as it was drawn; because of the turn, each arm port serves the arm
diagonally opposite its design name. Full detail, with part numbers:
[`hardware/README.md`](../hardware/README.md#connectors-and-pinouts).

| Ref | Where | Connector | Pins |
|---|---|---|---|
| J1 | top, rear edge, left | 2 solder pads, 18 AWG | 1 = battery + (outboard pad), 2 = GND |
| J2 | top, rear edge, right | 2 solder pads, 18 AWG | 1 = +5 V out (outboard pad), 2 = GND |
| J3 POWER2 | underside of the extension, front | Molex CLIK-Mate 6-pin, Cube POWER order | 1–2 = +5 V backup, 3 = NC, 4 = battery voltage sense, 5–6 = GND |
| J4 | top of the extension, right | JST-GH 3-pin | 1 = UART into the board, 2 = UART out of the board, 3 = GND. 3.3 V logic, 115200 8N1 |
| J5 / J8 | left edge, rear / front | JST-GH 7-pin | 1 +5 V, 2 CLK, 3 DATA, 4–6 NC, 7 GND (Hexsoon PDB-40A LED-port order) |
| J6 / J7 | right edge, rear / front | JST-GH 7-pin | as J5 |
| J9 | front edge of the extension | USB-C | firmware flashing only; powers the RP2040, not the arm lights |
| SW1 | beside J9 | button | BOOTSEL, for USB flashing |

**Arm ports, as fitted:** J5 back left (BL), J6 back right (BR), J7 front right (FR), J8 front left (FL); each faces
its arm. The firmware maps each port to its arm, so the arm names in commands (`FR`, `BL`, ...) mean the arms.

## (a) Stock EDU-450

![Wiring for a stock EDU-450: battery to the PDB as before, the PDB's battery pads through a 5 A inline fuse to J1,
J2 and J4 to the Raspberry Pi, J3 to the flight controller's POWER2, the four arm LED leads to J5 to J8](images/wiring_stock_edu450.png)

1. **Mount.** Four Ø3.2 mm holes on the 30.5 × 30.5 mm pattern. Use M3 nylon standoffs at least 5 mm tall under the
   board (the regulators and J3 are on the underside). A printable adapter plate that puts a 30.5 mm mount on the
   stock frame is planned; **its STL is to come**. Fit the board with its extension forward, and leave that end
   (J3, J4, USB-C) reachable.
2. **Arm lights.** Unplug the four arm LED plugs from the PDB's LED ports. Plug each into the board port nearest its
   arm: BL → J5, BR → J6, FR → J7, FL → J8. The pinout is the same as the PDB's, so they plug straight in. If a lead
   is short, add a 1:1 JST-GH 7-pin extension.
3. **Battery (J1), with the fuse.** Solder an inline 5 A blade-fuse holder into the + lead, as close to the battery
   end as you can. Solder that end to the PDB's battery input pads and the other end to J1: pin 1 (outboard pad) +,
   pin 2 GND. 18 AWG. The board has reverse-polarity protection, but check anyway.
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

![Wiring for a 4-in-1 stack, board and ESC both turned so the extension faces forward: battery to the power
module, the ESC's battery input at the rear beside J1, a fused tap from the power module's battery side to J1,
the power module to the ESC and POWER1, J3 to POWER2, J2 and J4 to the Pi, arm LED leads to J5 to J8](images/wiring_4in1_stack.png)

1. **Turn the ESC too.** The ESC sits the same way round as the board: both power inputs, the ESC's battery leads
   and the board's J1/J2 pads, are at the **rear**, on the same side, and the board's extension plugs face the front.
   Turning the ESC 180° swaps its motor outputs diagonally (the output that drove the front-right motor now sits at
   the back left). Wire the motors to the nearest outputs, then remap the motor order, either in ArduPilot
   (`SERVOn_FUNCTION`: swap Motor1 ↔ Motor2 and Motor3 ↔ Motor4 on the outputs, which are diagonal pairs on a quad X)
   or in the ESC's own motor order. With **props off**, check every motor's position and direction with the motor
   test before the first flight.
2. **Stack.** The board goes on the frame's 30.5 mm ESC mount, under the ESC. 4 × M3 × 8 male-female hex standoffs
   go through the board, and the ESC sits on its 2 mm grommets on top, held by M3 × 8 screws into the standoffs.
   That leaves 10 mm from the board's top to the ESC's underside. The board's tallest top-side parts are 4.5 mm, so
   check that the parts on your ESC's underside leave air between the two.
3. **Battery (J1), with the fuse.** Tap from the battery side of the power module (between the battery connector and
   the power module's input), through the inline 5 A fuse, to J1. The ESC's own battery leads leave from the
   same rear side, beside J1. The tap is about 30 mm from the board.
4. **Flight controller.** POWER1 stays on the power module; the Cube's POWER2 lead goes to J3. The board's backup
   regulator takes over if POWER1 drops out.
5. **Arm lights.** Each arm's LED lead runs out of its arm tube straight to the port facing it (BL → J5, BR → J6,
   FR → J7, FL → J8), with no plug in between. The leads need JST-GH 7-pin plugs in the PDB-40A order
   ([connectors](#connectors)).
6. **Pi power, Pi UART:** as in (a), steps 4 and 5.
7. **Access when assembled.** The arm ports are reachable between the arm roots. J4 plugs in from above, beside the
   ESC. USB-C, BOOTSEL and J3 face forward. J1 and J2 are pads at the rear edge, under the ESC's outline: you can
   solder them with the ESC fitted (fine conical tip, from the rear, at a low angle), but it is easier before; *to be
   confirmed on the first build* with the board turned. Dress the front arms' LED leads outboard of the extension,
   clear of the J4 plug and the POWER2 lead.

## Standalone (no Pi)

Planned, not available yet: J4 then goes to a flight-controller TELEM port. See [standalone.md](standalone.md).

## After wiring

Go through the [bring-up checklist](bring-up.md) before the first flight.
