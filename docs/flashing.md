# Firmware updates

Build it first (the first build downloads the toolchain into `firmware/.pio-core/`, about 7 minutes):

```bash
cd firmware
PLATFORMIO_CORE_DIR=$PWD/.pio-core uv run --with platformio pio run
# -> .pio/build/lights_board/firmware.uf2 and firmware.bin
```

## Over USB (first flash, or recovery)

A new board has no firmware, and only USB can install the first one. No tools are needed: the RP2040's boot ROM
mounts as a USB drive.

1. Hold **BOOTSEL** (SW1, at the front edge, left).
2. Plug a USB-C cable into J9 (under the board's rear edge, mouth rearward), then release the
   button. A drive called `RPI-RP2` appears.
3. Copy `firmware.uf2` onto it. The board reboots into the firmware and its status LED starts a slow blue breath.

If the board is already powered, hold BOOTSEL and short the RUN test pad (TP14) to GND for a moment instead of
replugging.

Once the board runs this firmware, the button should rarely be needed: updates go over the UART (below), and over
USB `picotool load -f firmware.uf2` can reboot a running board into its bootloader without it. *That USB path is to be
confirmed on the first boards*; BOOTSEL is the backup that always works.

USB powers only the RP2040. The arm lights are on the main 5 V rail, so they stay dark until the battery input (J1)
is powered.

## Over the UART (in the aircraft)

Once the board runs this firmware, it can update itself over J4, from the companion computer, with the stack
assembled:

```bash
edu450-lights flash firmware.uf2           # or firmware.bin
```

1. `edu450-lights flash` takes the board lock, so a running `edu450-lights run` lets go of the port.
2. It sends `U`; the board darkens the arms and answers `UPDATE READY`.
3. The image goes in 1 kB frames, each with a sequence number and CRC32, each acknowledged; a lost or damaged frame
   is resent.
4. The board reads its staged copy back and must report the same CRC32; then the flasher commits, the board
   reboots, a small resident stage copies the image into place, and the new firmware reports
   `BOOT fw=<n> img=<CRC32> len=<bytes>`. The CRC of the file's first `len` bytes must match, and anything after
   them must be padding (a UF2 is padded to whole 256-byte blocks).
5. If anything fails before the commit, or you press Ctrl-C, the flasher tells the board to abort, and it goes back
   to drawing at once. A COMMIT that is lost or damaged is sent again.

A power cut at any point leaves either the old firmware or a committed image that is installed on the next boot.

**If the running firmware is broken** (it no longer answers `U`), catch it in its 500 ms boot window:

```bash
edu450-lights flash firmware.uf2 --recover     # then power-cycle the board
```

**Limits.** The image's first 12 kB (the RP2040's second-stage bootloader and the resident update stage) must match
the board's, or the board refuses it. Changing those, or updating a board whose firmware predates the UART updater,
needs USB.

Details: [`pi/src/edu450_lights/flash.py`](../pi/src/edu450_lights/flash.py) and
[`firmware/lights_firmware/updater.h`](../firmware/lights_firmware/updater.h).
