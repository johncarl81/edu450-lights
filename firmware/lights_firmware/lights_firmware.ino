// EDU-450 lights + power board firmware: a renderer for the Pi.
//
// The Pi (edu450-lights run, on /dev/ttyAMA3) decides what the arms show and sends it as text commands
// on UART0; this firmware only draws them on the four ProfiLED arms and keeps drawing the last scene if the
// Pi goes quiet. The protocol, pattern maths and frame encoding are in renderer.cpp, which also builds on a PC
// for the simulator (../host/). This file is only the RP2040 glue: UART, PIO, status LED, and the firmware
// update path (updater.cpp, flash_staging.h).
//
// Start-up, in order, so that a broken renderer can still be replaced over the UART:
//   1. "BOOT fw=<version> img=<CRC32 of this image>" on the UART.
//   2. A BOOT_WINDOW_MS window that only parses lines, so `U*HH` can enter update mode before any rendering.
//   3. The renderer. A watchdog reboots the board if the main loop ever stalls, which lands back in the window.
//
// Build: Arduino-Pico core (earlephilhower), board "Generic RP2040" with 2 MB flash; see ../README.md.

#include <hardware/clocks.h>
#include <hardware/pio.h>

#include "flash_staging.h"
#include "lights.pio.h"
#include "renderer.h"
#include "updater.h"

// RP2040 pin map, hardware/README.md
#define LED_DATA_BASE_PIN 26  // GP26..29 = BL, BR, FR, FL data (board rotated 180°; renderer.h), via 74AHCT125
#define LED_CLOCK_PIN 15
#define POWER_GOOD_PIN 14     // LMR36520 PG, open drain with R5 pull-up: high = Cube backup supply good
#define PI_TX_PIN 0           // MCU_TX -> Pi GPIO5 RXD3
#define PI_RX_PIN 1           // MCU_RX <- Pi GPIO4 TXD3
#define STATUS_LED_PIN 16

#define PI_BAUD 115200
#define PI_RX_BUFFER_BYTES 512

#define PROFILED_CYCLES_PER_BIT 4
#define WS2812_CYCLES_PER_BIT (ws2812_T1 + ws2812_T2 + ws2812_T3)
#define WS2812_HZ 800000

#define STATUS_FRAME_MS 20

#define BOOT_WINDOW_MS 500
// Bytes handled per pass of the main or update loop, so a flood on the UART can't starve rendering or the
// watchdog.
#define READ_BUDGET_BYTES 64
#define UPDATE_READ_BUDGET_BYTES 256
// TX is unbuffered (a write blocks on the 32-byte UART FIFO, and availableForWrite() only says whether one byte
// fits), so replies beyond this many per pass are dropped: about 22 ms of blocking at most.
#define REPLIES_PER_PASS 4
#define WATCHDOG_MS 4000
#define UPDATE_REBOOT_DELAY_MS 50

// Update mode on the status LED: dim magenta, white flash per accepted frame, red per rejected one.
#define UPDATE_STATUS_LEVEL 12
#define UPDATE_FLASH_LEVEL 40
#define UPDATE_FLASH_MS 30

extern uint8_t __flash_binary_end;

#define STRINGIFY(value) #value
#define TO_STRING(value) STRINGIFY(value)

// edu450-lights flash only sends images containing this marker, and the build time gives every build its own CRC32.
const char IMAGE_MARKER[] = "EDU450-LIGHTS fw=" TO_STRING(FIRMWARE_VERSION) " built " __DATE__ " " __TIME__;

PIO lightsPio = pio0;
uint profiledMachine;
uint statusMachine;
uint16_t appliedClockKhz = 0;

Renderer renderer;
uint32_t frameWords[FRAME_MAX_WORDS];
UpdateReceiver updater;
FlashStaging staging;
uint32_t imageCrc = 0;

uint64_t lastStatusMs = 0;

void startProfiledMachine() {
  uint offset = pio_add_program(lightsPio, &profiled_program);
  profiledMachine = pio_claim_unused_sm(lightsPio, true);
  for (uint pin = LED_DATA_BASE_PIN; pin < LED_DATA_BASE_PIN + ARM_COUNT; pin++) {
    pio_gpio_init(lightsPio, pin);
  }
  pio_gpio_init(lightsPio, LED_CLOCK_PIN);
  pio_sm_set_pins_with_mask(lightsPio, profiledMachine, 0, (0xFu << LED_DATA_BASE_PIN) | (1u << LED_CLOCK_PIN));
  pio_sm_set_consecutive_pindirs(lightsPio, profiledMachine, LED_DATA_BASE_PIN, ARM_COUNT, true);
  pio_sm_set_consecutive_pindirs(lightsPio, profiledMachine, LED_CLOCK_PIN, 1, true);

  pio_sm_config config = profiled_program_get_default_config(offset);
  sm_config_set_sideset_pins(&config, LED_CLOCK_PIN);
  sm_config_set_out_pins(&config, LED_DATA_BASE_PIN, ARM_COUNT);
  // Shift right with autopull: the lowest nibble of each word goes out first (see Renderer::encodeFrame).
  sm_config_set_out_shift(&config, true, true, 32);
  sm_config_set_fifo_join(&config, PIO_FIFO_JOIN_TX);
  pio_sm_init(lightsPio, profiledMachine, offset, &config);
  pio_sm_set_enabled(lightsPio, profiledMachine, true);
}

void startStatusMachine() {
  uint offset = pio_add_program(lightsPio, &ws2812_program);
  statusMachine = pio_claim_unused_sm(lightsPio, true);
  pio_gpio_init(lightsPio, STATUS_LED_PIN);
  pio_sm_set_consecutive_pindirs(lightsPio, statusMachine, STATUS_LED_PIN, 1, true);

  pio_sm_config config = ws2812_program_get_default_config(offset);
  sm_config_set_sideset_pins(&config, STATUS_LED_PIN);
  sm_config_set_out_shift(&config, false, true, 24);
  sm_config_set_fifo_join(&config, PIO_FIFO_JOIN_TX);
  sm_config_set_clkdiv(&config, (float) clock_get_hz(clk_sys) / (WS2812_HZ * WS2812_CYCLES_PER_BIT));
  pio_sm_init(lightsPio, statusMachine, offset, &config);
  pio_sm_set_enabled(lightsPio, statusMachine, true);
}

// The clock is only changed between frames, once the previous frame has fully left the FIFO and the
// output shift register (one word = 8 bit-times).
void applyProfiledClock() {
  while (!pio_sm_is_tx_fifo_empty(lightsPio, profiledMachine)) {
    tight_loop_contents();
  }
  if (appliedClockKhz != 0) {
    delayMicroseconds(1000 * BITS_PER_WORD / appliedClockKhz + 1);
  }
  appliedClockKhz = renderer.clockKhz();
  float divider = (float) clock_get_hz(clk_sys) / (appliedClockKhz * 1000.0f * PROFILED_CYCLES_PER_BIT);
  pio_sm_set_clkdiv(lightsPio, profiledMachine, divider);
}

// Milliseconds since reset, 64-bit: millis() is 32-bit and wraps after 49.7 days.
uint64_t nowMs() {
  return time_us_64() / 1000;
}

// The WS2812 latches a colour after its data line has been idle low for at least 50 us (280 us on newer
// parts). Writing only into an empty FIFO, and at most every STATUS_FRAME_MS, leaves it that gap.
void showStatus(uint8_t red, uint8_t green, uint8_t blue) {
  // WS2812 wants GRB, MSB first, in the top 24 bits.
  uint32_t grb = ((uint32_t) green << 16) | ((uint32_t) red << 8) | blue;
  if (pio_sm_is_tx_fifo_empty(lightsPio, statusMachine)) {
    pio_sm_put(lightsPio, statusMachine, grb << 8);
  }
}

void updateStatusLed(uint64_t now) {
  if (now - lastStatusMs >= STATUS_FRAME_MS) {
    lastStatusMs = now;
    Color color = renderer.statusColor(now);
    showStatus(color.red, color.green, color.blue);
  }
}

void sendLine(const char *text) {
  Serial1.print(text);
  Serial1.print('\n');
}

void pushFrame(size_t wordCount) {
  for (size_t i = 0; i < wordCount; i++) {
    pio_sm_put_blocking(lightsPio, profiledMachine, frameWords[i]);
  }
}

// Every LED any arm can have goes dark, whatever N currently says.
void pushDarkFrame() {
  pushFrame(encodeDarkFrame(frameWords));
}

// Feeds up to READ_BUDGET_BYTES from the UART into the parser and answers each line. Stops as soon as a `U`
// line is accepted, leaving the bytes after it for the updater. Returns true once that has happened.
bool readCommands(uint64_t now) {
  int budget = READ_BUDGET_BYTES;
  int replies = 0;
  while (budget > 0 && Serial1.available() > 0 && !renderer.updateRequestPending()) {
    budget--;
    if (renderer.receive((char) Serial1.read(), now)) {
      rp2040.wdt_reset();
      if (replies++ < REPLIES_PER_PASS) {
        sendLine(renderer.reply());
      }
    }
  }
  return renderer.takeUpdateRequest();
}

// Update mode: the arms go dark and the UART carries update frames until the image is committed (reboot into
// the OTA stage, which installs it), aborted, or the Pi goes quiet for UPDATE_IDLE_TIMEOUT_MS.
void runUpdate() {
  pushDarkFrame();
  char ready[48];
  snprintf(ready, sizeof(ready), "UPDATE READY chunk=%d resident=%d", UPDATE_MAX_CHUNK, RESIDENT_BYTES);
  sendLine(ready);
  updater.begin(&staging, nowMs());
  uint64_t flashUntilMs = 0;
  bool flashIsError = false;
  while (updater.poll(nowMs()) == UPDATE_RUNNING) {
    rp2040.wdt_reset();
    int budget = UPDATE_READ_BUDGET_BYTES;
    int replies = 0;
    while (budget > 0 && Serial1.available() > 0 && updater.outcome() == UPDATE_RUNNING) {
      budget--;
      if (updater.receive((uint8_t) Serial1.read(), nowMs())) {
        rp2040.wdt_reset();
        if (replies++ < REPLIES_PER_PASS) {
          sendLine(updater.reply());
        }
        flashIsError = updater.reply()[0] == 'N';
        flashUntilMs = nowMs() + UPDATE_FLASH_MS;
      }
    }
    uint64_t now = nowMs();
    if (now - lastStatusMs >= STATUS_FRAME_MS) {
      lastStatusMs = now;
      bool flashing = now < flashUntilMs;
      uint8_t level = flashing ? UPDATE_FLASH_LEVEL : UPDATE_STATUS_LEVEL;
      showStatus(level, flashing && !flashIsError ? level : 0, flashing && flashIsError ? 0 : level);
    }
  }
  if (updater.outcome() == UPDATE_COMMITTED) {
    Serial1.flush();
    delay(UPDATE_REBOOT_DELAY_MS);
    rp2040.reboot();
  }
  sendLine("UPDATE ABORTED");
}

void setup() {
  // Keeps the marker through --gc-sections without changing any behaviour.
  asm volatile("" : : "r"(IMAGE_MARKER));
  rp2040.wdt_begin(WATCHDOG_MS);
  pinMode(POWER_GOOD_PIN, INPUT);
  uint32_t imageLength = (uint32_t) &__flash_binary_end - XIP_BASE;
  imageCrc = crc32Continue(0, (const uint8_t *) XIP_BASE, imageLength);
  renderer.begin();
  renderer.setImageCrc(imageCrc);
  startProfiledMachine();
  startStatusMachine();
  applyProfiledClock();
  // After a reboot without a power cut (watchdog, update) the LEDs still show their last colours, and the
  // renderer only drives the first N per arm.
  pushDarkFrame();

  Serial1.setTX(PI_TX_PIN);
  Serial1.setRX(PI_RX_PIN);
  Serial1.setFIFOSize(PI_RX_BUFFER_BYTES);
  Serial1.begin(PI_BAUD);

  // len= is the image length the CRC covers: edu450-lights flash checks it against the file it sent, which may
  // be longer (a UF2 is padded to whole 256-byte blocks).
  char boot[56];
  snprintf(boot, sizeof(boot), "BOOT fw=%d img=%08lX len=%lu", FIRMWARE_VERSION, (unsigned long) imageCrc,
           (unsigned long) imageLength);
  sendLine(boot);
  uint64_t windowStartMs = nowMs();
  while (nowMs() - windowStartMs < BOOT_WINDOW_MS) {
    rp2040.wdt_reset();
    if (readCommands(nowMs())) {
      runUpdate();
    }
    updateStatusLed(nowMs());
  }
}

void loop() {
  uint64_t now = nowMs();
  rp2040.wdt_reset();
  if (readCommands(now)) {
    runUpdate();
  }
  renderer.setPowerGood(digitalRead(POWER_GOOD_PIN) == HIGH);
  if (renderer.clockKhz() != appliedClockKhz) {
    applyProfiledClock();
  }
  if (renderer.frameDue(now)) {
    pushFrame(renderer.encodeFrame(now, frameWords));
  }
  updateStatusLed(now);
}
