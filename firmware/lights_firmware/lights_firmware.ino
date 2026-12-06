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
#define LED_DATA_BASE_PIN 26  // GP26..29 = FR, FL, BL, BR data, through the 74AHCT125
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

uint32_t lastStatusMs = 0;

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

void showStatus(uint8_t red, uint8_t green, uint8_t blue) {
  // WS2812 wants GRB, MSB first, in the top 24 bits.
  uint32_t grb = ((uint32_t) green << 16) | ((uint32_t) red << 8) | blue;
  pio_sm_put(lightsPio, statusMachine, grb << 8);
}

void updateStatusLed(uint32_t nowMs) {
  if (nowMs - lastStatusMs >= STATUS_FRAME_MS) {
    lastStatusMs = nowMs;
    Color color = renderer.statusColor(nowMs);
    showStatus(color.red, color.green, color.blue);
  }
}

void sendLine(const char *text) {
  Serial1.print(text);
  Serial1.print('\n');
}

void pushDarkFrame() {
  static Renderer dark;
  dark.begin();
  size_t wordCount = dark.encodeFrame(0, frameWords);
  for (size_t i = 0; i < wordCount; i++) {
    pio_sm_put_blocking(lightsPio, profiledMachine, frameWords[i]);
  }
}

// Feeds the UART into the parser and answers each line; returns true once a `U` line has been accepted.
bool readCommands(uint32_t nowMs) {
  while (Serial1.available() > 0) {
    if (renderer.receive((char) Serial1.read(), nowMs)) {
      sendLine(renderer.reply());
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
  updater.begin(&staging, millis());
  uint32_t flashUntilMs = 0;
  bool flashIsError = false;
  while (updater.poll(millis()) == UPDATE_RUNNING) {
    rp2040.wdt_reset();
    while (Serial1.available() > 0 && updater.outcome() == UPDATE_RUNNING) {
      if (updater.receive((uint8_t) Serial1.read(), millis())) {
        sendLine(updater.reply());
        flashIsError = updater.reply()[0] == 'N';
        flashUntilMs = millis() + UPDATE_FLASH_MS;
      }
    }
    uint8_t level = (int32_t) (flashUntilMs - millis()) > 0 ? UPDATE_FLASH_LEVEL : UPDATE_STATUS_LEVEL;
    bool flashing = level == UPDATE_FLASH_LEVEL;
    showStatus(level, flashing && !flashIsError ? level : 0, flashing && flashIsError ? 0 : level);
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
  imageCrc = crc32Continue(0, (const uint8_t *) XIP_BASE, (uint32_t) &__flash_binary_end - XIP_BASE);
  renderer.begin();
  renderer.setImageCrc(imageCrc);
  startProfiledMachine();
  startStatusMachine();
  applyProfiledClock();

  Serial1.setTX(PI_TX_PIN);
  Serial1.setRX(PI_RX_PIN);
  Serial1.setFIFOSize(PI_RX_BUFFER_BYTES);
  Serial1.begin(PI_BAUD);

  char boot[40];
  snprintf(boot, sizeof(boot), "BOOT fw=%d img=%08lX", FIRMWARE_VERSION, (unsigned long) imageCrc);
  sendLine(boot);
  uint32_t windowStartMs = millis();
  while (millis() - windowStartMs < BOOT_WINDOW_MS) {
    rp2040.wdt_reset();
    if (readCommands(millis())) {
      runUpdate();
    }
  }
}

void loop() {
  uint32_t nowMs = millis();
  rp2040.wdt_reset();
  if (readCommands(nowMs)) {
    runUpdate();
  }
  renderer.setPowerGood(digitalRead(POWER_GOOD_PIN) == HIGH);
  if (renderer.clockKhz() != appliedClockKhz) {
    applyProfiledClock();
  }
  // Boot state needs no special case: every pattern starts off, so the arms get dark frames once a second.
  if (renderer.frameDue(nowMs)) {
    size_t wordCount = renderer.encodeFrame(nowMs, frameWords);
    for (size_t i = 0; i < wordCount; i++) {
      pio_sm_put_blocking(lightsPio, profiledMachine, frameWords[i]);
    }
  }
  updateStatusLed(nowMs);
}
