# Contributing

Issues and pull requests are welcome: bug reports, build reports (photos and measurements especially), fixes, and
support for other frames or flight controllers.

## Before you change things

- **Hardware.** The KiCad files are generated. Change `hardware/design.py` (parts, nets, footprints) or
  `hardware/layout.py` (placement) and regenerate, as described in
  [`hardware/README.md`](hardware/README.md#fab-outputs-and-rebuilding), rather than editing the schematic or board
  in KiCad. Commit the regenerated KiCad files and fab outputs with the change, and say in the pull request whether
  ERC and DRC are clean.
- **Firmware.** `renderer.cpp` and `updater.cpp` have no hardware calls, so the simulator tests them on a PC. Keep it
  that way: hardware access belongs in `lights_firmware.ino`. After editing `lights.pio`, regenerate `lights.pio.h`
  (see [`firmware/README.md`](firmware/README.md)) and commit both.
- **Protocol.** A change to the command lines touches the firmware, [`docs/protocol.md`](docs/protocol.md), the
  reference model in `sim/reference.py` and the Python package together; the tests compare all of them.

## Tests

```bash
uv run pytest -m "not slow"     # about a minute: Pi package, firmware renderer, end to end over a pty
uv run pytest -m slow           # several minutes: scripted flight, and the real firmware in rp2040js
```

The emulator tests need the firmware built (`firmware/`, PlatformIO) and `npm install` in `firmware/emu`; they skip
otherwise. CI runs all of them.

## Style

Match the code around your change: 4-space indentation, lines up to about 120 characters, descriptive names,
comments that explain why rather than what. Python 3.11+, managed with uv.

## Licence of contributions

By contributing you agree that your contribution is licensed like the part of the repository it changes: CERN-OHL-P-2.0
for `hardware/`, MIT for everything else (see [LICENSE.md](LICENSE.md)).
