// The lights board's RP2040 in rp2040js, with what the stock emulator lacks for this firmware:
//
// - PIO on simulated time. rp2040js runs PIO from its own setTimeout loop, blind to clkdiv and [delay]; here
//   each state machine is stepped every clkdiv system cycles and charged its delay cycles.
// - The W25Q16 flash. rp2040js reads flash, but its SSI ignores flash commands and IO_QSPI reads as all ones,
//   which makes the ROM's flash_put_get abort every erase and program at once (it checks IO_QSPI 0x1c bits
//   16-17). Here IO_QSPI holds what is written to it, the SSI keeps a receive FIFO (one byte back per byte
//   sent; RXFLR is its level, which flash_put_get counts), and FlashChip answers while the ROM forces QSPI CS
//   low through the SS override: page program, sector/block erase, read, status, JEDEC ID and unique ID.
// - Power cuts. powerCut = {boot, afterErases} cuts the power right after that many flash erases during that
//   boot (counting the first power-up as boot 1), before anything is written into the erased sector, and
//   starts the board again. It's for testing the OTA stage's recovery from a cut mid-copy.
// - Reboot. A watchdog trigger or timeout (rp2040.reboot(), the OTA stage, a stalled main loop) makes a fresh
//   RP2040 with the same flash; time carries on from where it was.
//
// The boot ROM is Raspberry Pi's B1, from the rp2040js demo, fetched once into .cache/.

import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { BasePeripheral, ConsoleLogger, GPIOPinState, LogLevel, RP2040 } from 'rp2040js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
// Pinned: rp2040js's demo copy of the B1 ROM at a fixed commit, checked against its SHA-256 before use.
const BOOTROM_COMMIT = 'a4068f7b65aafd313a9bf41c1256252f7a0df0c6';
const BOOTROM_URL = `https://raw.githubusercontent.com/wokwi/rp2040js/${BOOTROM_COMMIT}/demo/bootrom.ts`;
const BOOTROM_SHA256 = '99f8a1f813ce3aa9415884de3fb6c5b962d3c6fa0394b05413ad3c7b3c39ec62';
const BOOTROM_CACHE = path.join(HERE, '.cache', 'bootrom_b1.ts');
export const FLASH_START = 0x10000000;
const FLASH_BYTES = 2 * 1024 * 1024;
const UF2_BLOCK_BYTES = 512;
const UF2_MAGIC_START0 = 0x0a324655;
const SSI_TXFLR = 0x20;
const SSI_RXFLR = 0x24;
const SSI_DR0 = 0x60;
const SSI_FIFO_DEPTH = 16;
const IO_QSPI_SS_CTRL = 0x0c;
const SS_OUTOVER_LOW = 2;
const MAX_IDLE_TICK_NS = 1_000;
const XOSC_HZ = 12_000_000;

const FLASH_PAGE_PROGRAM = 0x02;
const FLASH_READ = 0x03;
const FLASH_FAST_READ = 0x0b;
const FLASH_READ_STATUS_1 = 0x05;
const FLASH_READ_STATUS_2 = 0x35;
const FLASH_SECTOR_ERASE = 0x20;
const FLASH_BLOCK_ERASE_32K = 0x52;
const FLASH_BLOCK_ERASE_64K = 0xd8;
const FLASH_JEDEC_ID = 0x9f;
const FLASH_UNIQUE_ID = 0x4b;
const W25Q16_JEDEC = [0xef, 0x40, 0x15];
const STATUS_2_QUAD_ENABLE = 0x02;

export async function loadBootrom() {
  if (!fs.existsSync(BOOTROM_CACHE)) {
    const response = await fetch(BOOTROM_URL);
    if (!response.ok) {
      throw new Error(`boot ROM download failed: ${response.status}`);
    }
    fs.mkdirSync(path.dirname(BOOTROM_CACHE), { recursive: true });
    fs.writeFileSync(BOOTROM_CACHE, await response.text());
  }
  const text = fs.readFileSync(BOOTROM_CACHE, 'utf8');
  const digest = createHash('sha256').update(text).digest('hex');
  if (digest !== BOOTROM_SHA256) {
    throw new Error(`${BOOTROM_CACHE} has SHA-256 ${digest}, expected ${BOOTROM_SHA256}; delete it to fetch again`);
  }
  // The file is a TypeScript Uint32Array literal; take the numbers only, never run it.
  const body = text.split('new Uint32Array([')[1].split('])')[0];
  return new Uint32Array(body.match(/0x[0-9a-fA-F]+/g).map((word) => Number.parseInt(word, 16)));
}

export function uf2ToFlash(uf2) {
  const flash = new Uint8Array(FLASH_BYTES).fill(0xff);
  for (let offset = 0; offset + UF2_BLOCK_BYTES <= uf2.length; offset += UF2_BLOCK_BYTES) {
    const block = new DataView(uf2.buffer, uf2.byteOffset + offset, UF2_BLOCK_BYTES);
    if (block.getUint32(0, true) === UF2_MAGIC_START0) {
      const address = block.getUint32(12, true);
      const size = block.getUint32(16, true);
      flash.set(uf2.subarray(offset + 32, offset + 32 + size), address - FLASH_START);
    }
  }
  return flash;
}

// The W25Q16 on the QSPI bus, for the ROM's direct-mode flash routines.
class FlashChip {
  constructor(flash) {
    this.flash = flash;
    this.selected = false;
    this.command = [];
    this.writes = 0;
    this.erases = 0;
    this.onErase = () => {};
  }

  select() {
    this.selected = true;
    this.command = [];
  }

  deselect() {
    if (this.selected) {
      this.execute();
    }
    this.selected = false;
  }

  address() {
    return (this.command[1] << 16) | (this.command[2] << 8) | this.command[3];
  }

  // Full duplex: every byte clocked out clocks one back; returns it.
  exchange(byte) {
    this.command.push(byte);
    const index = this.command.length - 1;
    const opcode = this.command[0];
    let reply = 0;
    if (opcode === FLASH_READ_STATUS_1) {
      reply = 0;
    } else if (opcode === FLASH_READ_STATUS_2) {
      reply = STATUS_2_QUAD_ENABLE;
    } else if (opcode === FLASH_JEDEC_ID && index >= 1 && index <= 3) {
      reply = W25Q16_JEDEC[index - 1];
    } else if (opcode === FLASH_UNIQUE_ID && index >= 5) {
      reply = 0x10 + index;
    } else if (opcode === FLASH_READ && index >= 4) {
      reply = this.flash[(this.address() + index - 4) % FLASH_BYTES];
    } else if (opcode === FLASH_FAST_READ && index >= 5) {
      reply = this.flash[(this.address() + index - 5) % FLASH_BYTES];
    }
    return reply;
  }

  execute() {
    const opcode = this.command[0];
    if (opcode === FLASH_PAGE_PROGRAM && this.command.length > 4) {
      const address = this.address();
      const page = address & ~0xff;
      this.command.slice(4).forEach((value, index) => {
        const target = page | ((address + index) & 0xff);
        this.flash[target] &= value;  // programming only clears bits
      });
      this.writes++;
    } else if (opcode === FLASH_SECTOR_ERASE || opcode === FLASH_BLOCK_ERASE_32K || opcode === FLASH_BLOCK_ERASE_64K) {
      const size = opcode === FLASH_SECTOR_ERASE ? 4096 : opcode === FLASH_BLOCK_ERASE_32K ? 32768 : 65536;
      const start = this.address() & ~(size - 1);
      this.flash.fill(0xff, start, start + size);
      this.erases++;
      this.onErase();
    }
  }
}

// The QSPI pad controls: registers hold what was written (reset value 0); SS_CTRL's output override is the
// flash chip's CS.
class QSPIPins extends BasePeripheral {
  constructor(rp2040, chip) {
    super(rp2040, 'IO_QSPI');
    this.chip = chip;
    this.registers = new Map();
  }

  readUint32(offset) {
    return this.registers.get(offset) ?? 0;
  }

  writeUint32(offset, value) {
    this.registers.set(offset, value);
    if (offset === IO_QSPI_SS_CTRL) {
      if (((value >> 8) & 3) === SS_OUTOVER_LOW) {
        this.chip.select();
      } else {
        this.chip.deselect();
      }
    }
  }
}

function attachFlashChip(mcu, chip) {
  mcu.peripherals[0x40018] = new QSPIPins(mcu, chip);
  const ssi = mcu.peripherals[0x18000];
  const write = ssi.writeUint32.bind(ssi);
  const read = ssi.readUint32.bind(ssi);
  const received = [];
  ssi.writeUint32 = (offset, value) => {
    if (offset === SSI_DR0) {
      received.push(chip.selected ? chip.exchange(value & 0xff) : 0);
    }
    write(offset, value);
  };
  ssi.readUint32 = (offset) => {
    if (offset === SSI_DR0) {
      return received.length > 0 ? received.shift() : read(offset);
    }
    if (offset === SSI_RXFLR) {
      return Math.min(received.length, SSI_FIFO_DEPTH);
    }
    if (offset === SSI_TXFLR) {
      return 0;
    }
    return read(offset);
  };
}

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

// The board: survives reboots, keeps its flash, and keeps one time base (nanos) across them.
export class BoardEmulator {
  constructor(bootrom, flash, powerCut = null) {
    this.bootrom = bootrom;
    this.chip = new FlashChip(flash);
    this.powerCut = powerCut;
    this.powerCuts = 0;
    this.chip.onErase = () => {
      this.erasesThisBoot++;
      if (this.powerCut && this.powerCuts === 0 && this.boots === this.powerCut.boot
          && this.erasesThisBoot === this.powerCut.afterErases) {
        this.powerCuts++;
        this.rebootRequested = true;
      }
    };
    this.timeOffsetNs = 0;
    this.boots = 0;
    this.pinListeners = [];
    this.onUartByte = () => {};
    this.reset();
  }

  get nanos() {
    return this.timeOffsetNs + this.mcu.clock.nanos;
  }

  get flash() {
    return this.chip.flash;
  }

  // Listeners are re-attached after every reboot: (pin, (state, oldState, nanos) => void).
  addPinListener(pin, listener) {
    this.pinListeners.push([pin, listener]);
    this.mcu.gpio[pin].addListener((state, oldState) => listener(state, oldState, this.nanos));
  }

  reset() {
    if (this.mcu) {
      this.timeOffsetNs += this.mcu.clock.nanos;
    }
    this.chip.deselect();
    const mcu = new RP2040();
    mcu.logger = new ConsoleLogger(LogLevel.Error);
    mcu.loadBootrom(this.bootrom);
    // The emulator reads flash from mcu.flash: share the chip's array so programs show up in XIP reads.
    mcu.flash.set(this.chip.flash);
    this.chip.flash = mcu.flash;
    attachFlashChip(mcu, this.chip);
    mcu.uart[0].onByte = (value) => this.onUartByte(value);
    const watchdog = mcu.peripherals[0x40058];
    watchdog.onWatchdogTrigger = () => {
      // Stop it at once: rp2040js keeps the watchdog's periodic alarm armed, and inside one clock tick it would
      // fire again and again. The chip is reset before this MCU runs another instruction anyway.
      watchdog.alarm.enable = false;
      watchdog.timer.enable = false;
      this.rebootRequested = true;
    };
    mcu.core.PC = FLASH_START;
    this.mcu = mcu;
    this.stepPio = makePioStepper(mcu);
    this.rebootRequested = false;
    this.erasesThisBoot = 0;
    this.boots++;
    for (const [pin, listener] of this.pinListeners) {
      mcu.gpio[pin].addListener((state, oldState) => listener(state, oldState, this.nanos));
    }
  }

  feedUart(byte) {
    this.mcu.uart[0].feedByte(byte);
  }

  // Runs until the shared clock reaches untilNs (or a reboot request, which is then carried out).
  runUntil(untilNs) {
    while (this.nanos < untilNs && !this.rebootRequested) {
      const { mcu } = this;
      // clk_sys reads 0 while the clock tree is being switched (the OTA stage's ota_clocks.c does this); time must
      // still pass, at the 12 MHz crystal rate.
      const cycleNs = mcu.clkSys > 0 ? 1e9 / mcu.clkSys : 1e9 / XOSC_HZ;
      if (mcu.core.waiting) {
        // At least one cycle: an alarm that is already due would otherwise leave time standing still.
        const idleNs = Math.max(cycleNs, Math.min(mcu.clock.nanosToNextAlarm, untilNs - this.nanos, MAX_IDLE_TICK_NS));
        mcu.clock.tick(idleNs);
        this.stepPio(idleNs / cycleNs);
      } else {
        const cycles = mcu.core.executeInstruction();
        mcu.clock.tick(cycles * cycleNs);
        this.stepPio(cycles);
      }
    }
    if (this.rebootRequested) {
      this.reset();
    }
  }
}

export { GPIOPinState };
