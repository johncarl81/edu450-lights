# Documentation

## Using the board

1. [Quick start](quick-start.md): what you need and the five steps to lights on
2. [Installation](installation.md): a stock EDU-450 (keeping its PDB), or a 6S 4-in-1 ESC stack; wiring diagrams
3. [First power-up and bring-up](bring-up.md): bench checklist, and what the status LED means
4. [Using it with a Raspberry Pi](pi.md): install, the `edu450-lights` command, running it as a service, your own
   patterns
5. [Standalone mode](standalone.md) (coming): the board reads MAVLink from the flight controller itself
6. [ArduPilot setup](ardupilot.md): the Pi's MAVLink port, POWER2 battery parameters, what not to set
7. [Firmware updates](flashing.md): over the UART from the Pi, or USB-C + BOOTSEL
8. [Troubleshooting and FAQ](troubleshooting.md)
9. [Safety](safety.md)

Reference: [protocol](protocol.md), the command lines the board understands.

## Engineering

- [Requirements](REQUIREMENTS.md): what the board must do and why, and which requirements are met
- [Design](DESIGN.md): the design and its rationale, from the power tree to the firmware
- [Validation](VALIDATION.md): how it is checked, from DRC to simulation to the first-board test plan
- [Building](BUILDING.md): tools and the full pipeline to regenerate, fabricate, build and test

Source-level notes: [`hardware/README.md`](../hardware/README.md), [`hardware/ORDER.md`](../hardware/ORDER.md),
[`firmware/README.md`](../firmware/README.md), [`pi/README.md`](../pi/README.md).

Images: renders in [`renders/`](renders/), wiring diagrams in [`images/`](images/) (regenerate with
`uv run --with matplotlib python docs/diagrams/make_wiring_diagrams.py`).
