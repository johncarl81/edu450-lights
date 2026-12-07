// Renderer core for the EDU-450 lights + power board: the Pi -> board protocol parser, the per-LED pattern
// state and the ProfiLED frame encoder.
//
// Nothing here touches hardware, so the same file builds into the RP2040 firmware (lights_firmware.ino) and
// into the host simulator (../host/). The protocol is in hardware/README.md,
// "Pi -> board protocol"; the one extension, K's background colour, is in ../README.md.
//
// Arm index = data bit in the PIO output nibble = GPIO offset from GP26. The board mounts rotated 180° in the
// frame (USB-C and J3/J4 forward), so its ports reach the diagonally opposite arms:
//   0 = GP26 = J5 = BL,  1 = GP27 = J6 = BR,  2 = GP28 = J7 = FR,  3 = GP29 = J8 = FL.
// Protocol targets (FR, FL, BL, BR) always mean the physical arms.

#ifndef RENDERER_H
#define RENDERER_H

#include <stddef.h>
#include <stdint.h>

#define FIRMWARE_VERSION 2

#define ARM_COUNT 4
#define ARM_BL 0
#define ARM_BR 1
#define ARM_FR 2
#define ARM_FL 3

#define MAX_LEDS_PER_ARM 16
#define DEFAULT_LEDS_PER_ARM 2
#define DEFAULT_BRIGHTNESS_PERCENT 30
#define DEFAULT_CLOCK_KHZ 400
#define MIN_CLOCK_KHZ 50
#define MAX_CLOCK_KHZ 500

// Status LED: before the first command a slow, dim blue breath ("alive, no orders"); after it a dim green
// blink once a second, with a short white flash for each accepted line and red for each rejected one.
#define STATUS_WAITING_PERIOD_MS 3000
#define STATUS_WAITING_PEAK 12
#define STATUS_HEARTBEAT_PERIOD_MS 1000
#define STATUS_HEARTBEAT_ON_MS 60
#define STATUS_HEARTBEAT_LEVEL 10
#define STATUS_FLASH_MS 30
#define STATUS_FLASH_LEVEL 40

// The README asks for 120; the orientation-plus-strobe scenes need about 180 (see ../README.md).
#define LINE_MAX_CHARS 250
#define REPLY_MAX_CHARS 64
#define MAX_DURATION_MS 60000

// 100 Hz while anything animates; once a second when static, so a glitch on a long lead can't stick.
#define ANIMATED_FRAME_MS 10
#define STATIC_FRAME_MS 1000

// Per LED: a start bit of 1, then blue, red and green, MSB first. Two all-zero LED frames end each update.
#define PROFILED_BITS_PER_LED 25
#define PROFILED_END_FRAMES 2
#define BITS_PER_WORD 8
#define FRAME_MAX_WORDS \
  ((PROFILED_BITS_PER_LED * (MAX_LEDS_PER_ARM + PROFILED_END_FRAMES) + BITS_PER_WORD - 1) / BITS_PER_WORD)

#define ERR_UNKNOWN_COMMAND 1
#define ERR_BAD_TARGET 2
#define ERR_BAD_COLOUR 3
#define ERR_BAD_NUMBER 4
#define ERR_ARGUMENT_COUNT 5
#define ERR_LINE_TOO_LONG 6
#define ERR_BAD_CHARACTER 7
#define ERR_BAD_CHECKSUM 8
#define ERR_MISSING_CHECKSUM 9
#define ERR_NO_COMMAND 10

// Every line ends in *HH: the XOR of all the line's bytes before the '*', two hex digits (NMEA style). Build
// with ALLOW_LINES_WITHOUT_CHECKSUM=1 to also take bare lines, for typing at the board on the bench.
#ifndef ALLOW_LINES_WITHOUT_CHECKSUM
#define ALLOW_LINES_WITHOUT_CHECKSUM 0
#endif

struct Color {
  uint8_t red;
  uint8_t green;
  uint8_t blue;
};

enum PatternKind {
  PATTERN_OFF,
  PATTERN_STEADY,
  PATTERN_BLINK,
  PATTERN_BREATHE,
  PATTERN_CHASE
};

struct Pattern {
  PatternKind kind;
  Color color;
  Color background;  // K only: shown during the off part of the blink
  uint16_t onMs;
  uint16_t offMs;
  uint16_t phaseMs;
  uint16_t periodMs;
  uint8_t minPercent;
  uint16_t stepMs;
  uint8_t width;
  uint8_t position;       // R only: this LED's place in the chase
  uint8_t positionCount;  // R only: how many places the chase runs over
};

struct LightState {
  Pattern patterns[ARM_COUNT][MAX_LEDS_PER_ARM];
  uint8_t ledCount[ARM_COUNT];
  uint8_t brightnessPercent;
  uint16_t clockKhz;
};

// A frame that turns off every LED any arm can have (MAX_LEDS_PER_ARM, each a start bit and zero colour, then
// the end frames), whatever N says. Used at boot and before a firmware update. Returns the word count.
size_t encodeDarkFrame(uint32_t *words);

class Renderer {
 public:
  void begin(bool requireChecksum = !ALLOW_LINES_WITHOUT_CHECKSUM);

  // Times are milliseconds since reset, 64-bit so nothing wraps (32-bit millis() does after 49.7 days).
  // Feed one received byte. Returns true when it completed a line; reply() then holds the line's answer.
  bool receive(char received, uint64_t nowMs);
  const char *reply() const { return replyText; }

  bool frameDue(uint64_t nowMs) const;
  size_t encodeFrame(uint64_t nowMs, uint32_t *words);

  Color ledColor(int arm, int led, uint64_t nowMs) const;
  Color statusColor(uint64_t nowMs) const;
  bool commanded() const { return anyCommand; }
  uint16_t clockKhz() const { return state.clockKhz; }
  void setPowerGood(bool good) { powerGood = good; }
  void setImageCrc(uint32_t crc) { imageCrc = crc; }

  // True once after an accepted `U` line: the app then switches the UART to firmware-update frames.
  bool takeUpdateRequest();
  bool updateRequestPending() const { return updateRequested; }
  const LightState &lights() const { return state; }

 private:
  LightState state;
  LightState staged;
  char line[LINE_MAX_CHARS + 1];
  size_t lineLength;
  bool lineOverflow;
  bool lineBadCharacter;
  uint8_t lineXor;
  uint8_t xorBeforeLastStar;
  bool checksumRequired;
  char replyText[REPLY_MAX_CHARS];
  bool anyCommand;
  bool dirty;
  bool powerGood;
  uint32_t imageCrc;
  bool updateRequested;
  uint64_t lastFrameMs;
  uint64_t lastReplyMs;
  bool anyReply;
  bool lastReplyError;
  uint8_t blankCount[ARM_COUNT];  // LEDs to send dark once after N shrinks, so the dropped ones go off

  void finishLine(uint64_t nowMs);
  int checkChecksum();
  int applyLine(char *text, bool *statusRequested, bool *updateRequest);
  int applyCommand(char **tokens, int tokenCount);
  bool animating() const;
  void setError(int code);
};

#endif
