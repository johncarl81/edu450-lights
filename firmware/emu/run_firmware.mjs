// Runs the real RP2040 firmware (firmware.uf2) in rp2040js and records what it does to the pins.
//
//   node run_firmware.mjs <firmware.uf2> <script.json> <output.json>
//
// script.json: {"duration_ms": 3000, "send": [{"at_ms": 500, "line": "L 100;C ALL FF0000"}, ...]}
// Lines are fed into UART0 RX (GP1) at 115200 baud, one byte every 86.8 us of simulated time.
//
// output.json:
//   frames   one entry per burst on the arm clock (GP15): {start_ms, bit_ns, nibbles}, where nibbles[i] is
//            GP26..29 (arms BL, BR, FR, FL) sampled at the i-th rising clock edge
//   status   the WS2812 status LED (GP16) decoded from pulse widths: {at_ms, rgb}
//   replies  text the firmware sent on UART0 TX (GP0)
//   boots    how many times the board started (1 + reboots)
//
// The board model (PIO timing, flash chip, reboots) is in board_emulator.mjs.

import fs from 'node:fs';
import { BoardEmulator, GPIOPinState, loadBootrom, uf2ToFlash } from './board_emulator.mjs';

const UART_BAUD = 115200;
const UART_BYTE_NS = (10 * 1e9) / UART_BAUD;  // 8N1: 10 bits per byte
const ARM_CLOCK_PIN = 15;
const ARM_DATA_PINS = [26, 27, 28, 29];
const STATUS_PIN = 16;
const FRAME_GAP_NS = 50_000;                  // a pause this long on a clock or status line ends the burst
const WS2812_ONE_MIN_NS = 600;                // WS2812 bit: ~0.4 us high = 0, ~0.8 us high = 1
const STEP_NS = 100_000;

export function recordArmFrames(board) {
  const frames = [];
  let current = null;
  let lastEdge = -Infinity;
  board.addPinListener(ARM_CLOCK_PIN, (state, oldState, now) => {
    if (state === GPIOPinState.High && oldState !== GPIOPinState.High) {
      if (current === null || now - lastEdge > FRAME_GAP_NS) {
        current = { start_ms: now / 1e6, first_ns: now, bit_ns: 0, nibbles: [] };
        frames.push(current);
      }
      const nibble = ARM_DATA_PINS.reduce(
        (value, pin, bit) => value | (board.mcu.gpio[pin].outputValue ? 1 << bit : 0), 0);
      current.nibbles.push(nibble);
      current.bit_ns = (now - current.first_ns) / Math.max(1, current.nibbles.length - 1);
      lastEdge = now;
    }
  });
  return frames;
}

export function recordStatusLed(board) {
  const status = [];
  let bits = [];
  let risingAt = 0;
  let lastFall = -Infinity;
  board.addPinListener(STATUS_PIN, (state, oldState, now) => {
    if (state === GPIOPinState.High && oldState !== GPIOPinState.High) {
      if (now - lastFall > FRAME_GAP_NS) {
        bits = [];
      }
      risingAt = now;
    } else if (state === GPIOPinState.Low && oldState === GPIOPinState.High) {
      bits.push(now - risingAt >= WS2812_ONE_MIN_NS ? 1 : 0);
      lastFall = now;
      if (bits.length === 24) {
        const grb = bits.reduce((value, bit) => (value << 1) | bit, 0);
        status.push({ at_ms: now / 1e6, rgb: [(grb >> 8) & 0xff, (grb >> 16) & 0xff, grb & 0xff] });
        bits = [];
      }
    }
  });
  return status;
}

async function main() {
  const [uf2Path, scriptPath, outputPath] = process.argv.slice(2);
  const script = JSON.parse(fs.readFileSync(scriptPath, 'utf8'));
  const board = new BoardEmulator(await loadBootrom(), uf2ToFlash(fs.readFileSync(uf2Path)));
  let replies = '';
  board.onUartByte = (value) => {
    replies += String.fromCharCode(value);
  };
  const frames = recordArmFrames(board);
  const status = recordStatusLed(board);

  const pending = [];
  for (const { at_ms: atMs, line } of script.send) {
    [...Buffer.from(`${line}\n`, 'latin1')].forEach((byte, index) => {
      pending.push({ atNs: atMs * 1e6 + index * UART_BYTE_NS, byte });
    });
  }
  pending.sort((a, b) => a.atNs - b.atNs);

  const endNs = script.duration_ms * 1e6;
  while (board.nanos < endNs) {
    while (pending.length > 0 && pending[0].atNs <= board.nanos) {
      board.feedUart(pending.shift().byte);
    }
    board.runUntil(Math.min(board.nanos + STEP_NS, endNs, pending.length > 0 ? pending[0].atNs : endNs));
  }

  frames.forEach((frame) => delete frame.first_ns);
  fs.writeFileSync(outputPath, JSON.stringify({ frames, status, replies, boots: board.boots }));
  // rp2040js leaves timers behind that would keep Node running.
  process.exit(0);
}

if (process.argv[1] && process.argv[1].endsWith('run_firmware.mjs')) {
  main().catch((error) => {
    console.error(error);
    process.exit(1);
  });
}
