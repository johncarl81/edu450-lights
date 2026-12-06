// Runs the real RP2040 firmware (firmware.uf2) in rp2040js and records what it does to the pins.
//
//   node run_firmware.mjs <firmware.uf2> <script.json> <output.json>
//
// script.json: {"duration_ms": 3000, "send": [{"at_ms": 500, "line": "L 100;C ALL FF0000"}, ...]}
// Lines are fed into UART0 RX (GP1) at 115200 baud, one byte every 86.8 us of simulated time.
//
// output.json:
//   frames   one entry per burst on the arm clock (GP15): {start_ms, bit_ns, nibbles}, where nibbles[i] is
//            GP26..29 (FR, FL, BL, BR) sampled at the i-th rising clock edge
//   status   the WS2812 status LED (GP16) decoded from pulse widths: {at_ms, rgb}
//   replies  text the firmware sent on UART0 TX (GP0)
//   clk_sys_hz
//
// The boot ROM (Raspberry Pi B1, from the rp2040js demo) is fetched once into .cache/.
//
// rp2040js runs PIO from its own setTimeout loop, unrelated to the simulated clock and ignoring clock dividers.
// This harness never yields to that loop; it steps each state machine itself, once every clkdiv system
// cycles, so PIO timing follows simulated time the way the hardware's does. rp2040js executes one instruction
// per step() and only counts an instruction's delay ([n]) in machine.cycles, so each step is charged for the
// cycles it used.

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ConsoleLogger, GPIOPinState, LogLevel, RP2040 } from 'rp2040js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BOOTROM_URL = 'https://raw.githubusercontent.com/wokwi/rp2040js/main/demo/bootrom.ts';
const BOOTROM_CACHE = path.join(HERE, '.cache', 'bootrom_b1.ts');
const FLASH_START = 0x10000000;
const UF2_BLOCK_BYTES = 512;
const UF2_MAGIC_START0 = 0x0a324655;
const UART_BAUD = 115200;
const UART_BYTE_NS = (10 * 1e9) / UART_BAUD;  // 8N1: 10 bits per byte
const ARM_CLOCK_PIN = 15;
const ARM_DATA_PINS = [26, 27, 28, 29];
const STATUS_PIN = 16;
const FRAME_GAP_NS = 50_000;                  // a pause this long on a clock or status line ends the burst
const WS2812_ONE_MIN_NS = 600;                // WS2812 bit: ~0.4 us high = 0, ~0.8 us high = 1
const STEP_NS = 100_000;
const MAX_IDLE_TICK_NS = 1_000;              // so PIO edges during WFI still get accurate timestamps

function makePioStepper(mcu) {
  const debt = mcu.pio.map((pio) => pio.machines.map(() => 0));
  return (cycles) => {
    mcu.pio.forEach((pio, pioIndex) => {
      pio.machines.forEach((machine, machineIndex) => {
        if (machine.enabled) {
          const divider = Math.max(1, machine.clockDivInt + machine.clockDivFrac / 256);
          debt[pioIndex][machineIndex] += cycles;
          while (debt[pioIndex][machineIndex] >= divider) {
            const cyclesBefore = machine.cycles;
            machine.step();
            pio.checkChangedPins();
            debt[pioIndex][machineIndex] -= Math.max(1, machine.cycles - cyclesBefore) * divider;
          }
        }
      });
    });
  };
}

async function loadBootrom() {
  if (!fs.existsSync(BOOTROM_CACHE)) {
    const response = await fetch(BOOTROM_URL);
    if (!response.ok) {
      throw new Error(`boot ROM download failed: ${response.status}`);
    }
    fs.mkdirSync(path.dirname(BOOTROM_CACHE), { recursive: true });
    fs.writeFileSync(BOOTROM_CACHE, await response.text());
  }
  // The file is a TypeScript Uint32Array literal; take the numbers only, never run it.
  const body = fs.readFileSync(BOOTROM_CACHE, 'utf8').split('new Uint32Array([')[1].split('])')[0];
  return new Uint32Array(body.match(/0x[0-9a-fA-F]+/g).map((word) => Number.parseInt(word, 16)));
}

function loadUF2(mcu, uf2) {
  for (let offset = 0; offset + UF2_BLOCK_BYTES <= uf2.length; offset += UF2_BLOCK_BYTES) {
    const block = new DataView(uf2.buffer, uf2.byteOffset + offset, UF2_BLOCK_BYTES);
    if (block.getUint32(0, true) === UF2_MAGIC_START0) {
      const address = block.getUint32(12, true);
      const size = block.getUint32(16, true);
      mcu.flash.set(uf2.subarray(offset + 32, offset + 32 + size), address - FLASH_START);
    }
  }
}

function recordArmFrames(mcu, clock) {
  const frames = [];
  let current = null;
  let lastEdge = -Infinity;
  mcu.gpio[ARM_CLOCK_PIN].addListener((state, oldState) => {
    if (state === GPIOPinState.High && oldState !== GPIOPinState.High) {
      const now = clock.nanos;
      if (current === null || now - lastEdge > FRAME_GAP_NS) {
        current = { start_ms: now / 1e6, first_ns: now, bit_ns: 0, nibbles: [] };
        frames.push(current);
      }
      const nibble = ARM_DATA_PINS.reduce((value, pin, bit) => value | (mcu.gpio[pin].outputValue ? 1 << bit : 0), 0);
      current.nibbles.push(nibble);
      current.bit_ns = (now - current.first_ns) / Math.max(1, current.nibbles.length - 1);
      lastEdge = now;
    }
  });
  return frames;
}

function recordStatusLed(mcu, clock) {
  const status = [];
  let bits = [];
  let risingAt = 0;
  let lastFall = -Infinity;
  mcu.gpio[STATUS_PIN].addListener((state, oldState) => {
    const now = clock.nanos;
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
  const mcu = new RP2040();  // on a SimulationClock: time advances only as instructions execute
  const { clock } = mcu;
  mcu.logger = new ConsoleLogger(LogLevel.Error);
  mcu.loadBootrom(await loadBootrom());
  loadUF2(mcu, fs.readFileSync(uf2Path));
  mcu.core.PC = FLASH_START;

  let replies = '';
  mcu.uart[0].onByte = (value) => {
    replies += String.fromCharCode(value);
  };
  const frames = recordArmFrames(mcu, clock);
  const status = recordStatusLed(mcu, clock);

  const pending = [];
  for (const { at_ms: atMs, line } of script.send) {
    [...Buffer.from(`${line}\n`, 'latin1')].forEach((byte, index) => {
      pending.push({ atNs: atMs * 1e6 + index * UART_BYTE_NS, byte });
    });
  }
  pending.sort((a, b) => a.atNs - b.atNs);

  const stepPio = makePioStepper(mcu);
  const endNs = script.duration_ms * 1e6;
  while (clock.nanos < endNs) {
    const stepEnd = Math.min(clock.nanos + STEP_NS, endNs);
    while (clock.nanos < stepEnd) {
      while (pending.length > 0 && pending[0].atNs <= clock.nanos) {
        mcu.uart[0].feedByte(pending.shift().byte);
      }
      const cycleNs = 1e9 / mcu.clkSys;
      if (mcu.core.waiting) {
        const idleNs = Math.min(clock.nanosToNextAlarm, stepEnd - clock.nanos, MAX_IDLE_TICK_NS);
        clock.tick(idleNs);
        stepPio(idleNs / cycleNs);
      } else {
        const cycles = mcu.core.executeInstruction();
        clock.tick(cycles * cycleNs);
        stepPio(cycles);
      }
    }
  }

  frames.forEach((frame) => delete frame.first_ns);
  fs.writeFileSync(outputPath, JSON.stringify({ clk_sys_hz: mcu.clkSys, frames, status, replies }));
  // rp2040js leaves timers behind that would keep Node running.
  process.exit(0);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
