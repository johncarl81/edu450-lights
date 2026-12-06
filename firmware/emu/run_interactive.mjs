// The emulated board with its UART on stdin/stdout, so a real program (lights-flash) can talk to it.
//
//   node run_interactive.mjs <firmware.uf2> <flash-out.bin> [<boot>:<erases>]
//
// The optional power cut (board_emulator.mjs) cuts power after <erases> flash erases during boot <boot>.
//
// stdin -> UART0 RX at 115200 baud of simulated time; UART0 TX -> stdout. The emulator runs as fast as it can
// (about 1/16 of real time at 200 MHz). When stdin closes it writes the board's flash (2 MB) to flash-out.bin
// and prints "boots=<n>" on stderr. Flash writes, the OTA stage and reboots are modelled in board_emulator.mjs.

import fs from 'node:fs';
import { setImmediate as yieldToEvents } from 'node:timers/promises';
import { BoardEmulator, loadBootrom, uf2ToFlash } from './board_emulator.mjs';

const UART_BYTE_NS = (10 * 1e9) / 115200;
const SLICE_NS = 200_000;
const FLASH_BYTES = 2 * 1024 * 1024;

async function main() {
  const [uf2Path, flashOutPath, cut] = process.argv.slice(2);
  const powerCut = cut ? { boot: Number(cut.split(':')[0]), afterErases: Number(cut.split(':')[1]) } : null;
  const board = new BoardEmulator(await loadBootrom(), uf2ToFlash(fs.readFileSync(uf2Path)), powerCut);
  board.onUartByte = (value) => {
    process.stdout.write(Buffer.from([value]));
  };
  const incoming = [];
  let open = true;
  process.stdin.on('data', (chunk) => incoming.push(...chunk));
  process.stdin.on('end', () => {
    open = false;
  });

  let nextByteNs = 0;
  while (open) {
    const sliceEnd = board.nanos + SLICE_NS;
    while (board.nanos < sliceEnd) {
      if (incoming.length > 0 && board.nanos >= nextByteNs) {
        board.feedUart(incoming.shift());
        nextByteNs = board.nanos + UART_BYTE_NS;
      }
      board.runUntil(incoming.length > 0 ? Math.min(sliceEnd, Math.max(nextByteNs, board.nanos + 1000)) : sliceEnd);
    }
    if (process.env.LIGHTS_EMU_PROGRESS) {
      fs.appendFileSync(process.env.LIGHTS_EMU_PROGRESS,
        `${(board.nanos / 1e6).toFixed(1)} ms boots=${board.boots} writes=${board.chip.writes} erases=${board.chip.erases} pending=${incoming.length}\n`);
    }
    await yieldToEvents();
  }
  fs.writeFileSync(flashOutPath, board.flash.subarray(0, FLASH_BYTES));
  process.stderr.write(`boots=${board.boots} power_cuts=${board.powerCuts} writes=${board.chip.writes} erases=${board.chip.erases}\n`);
  process.exit(0);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
