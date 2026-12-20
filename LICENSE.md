# Licences

This repository holds an open hardware design and the software that runs on and around it, under two
permissive licences. Both texts are in [`LICENSES/`](LICENSES/).

| Path | What | Licence |
|---|---|---|
| `hardware/` | KiCad project, footprints and symbols, the Python generators that produce them, fabrication outputs (Gerbers, BOM, CPL, drawings), outline DXF/STEP, printable parts | [CERN-OHL-P-2.0](LICENSES/CERN-OHL-P-2.0.txt) |
| `docs/renders/` | Renders and photos of the hardware | [CERN-OHL-P-2.0](LICENSES/CERN-OHL-P-2.0.txt) |
| `firmware/` | RP2040 firmware, its host build and the emulator harness | [MIT](LICENSES/MIT.txt) |
| `pi/` | The `edu450_lights` Python package and its command-line tool | [MIT](LICENSES/MIT.txt) |
| `sim/` | Simulator and end-to-end tests | [MIT](LICENSES/MIT.txt) |
| `tools/`, `.github/` | Repository tooling | [MIT](LICENSES/MIT.txt) |
| Everything else (READMEs, `docs/` text) | Documentation | [MIT](LICENSES/MIT.txt) |

Copyright (c) 2026 John Ericksen.

## Hardware notice

> This source describes Open Hardware and is licensed under the CERN-OHL-P v2.
>
> You may redistribute and modify this source and make products using it under the terms of the CERN-OHL-P v2
> (https://ohwr.org/cern_ohl_p_v2.txt). This source is distributed WITHOUT ANY EXPRESS OR IMPLIED WARRANTY,
> INCLUDING OF MERCHANTABILITY, SATISFACTORY QUALITY AND FITNESS FOR A PARTICULAR PURPOSE. Please see the
> CERN-OHL-P v2 for applicable conditions.

The board carries a LiPo-powered switching supply and drives lights on a flying aircraft. Building one, and
flying with one, is at your own risk.
