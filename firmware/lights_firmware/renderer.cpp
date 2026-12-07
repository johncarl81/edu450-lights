#include "renderer.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#define MAX_TOKENS 8
#define ALL_LEDS -1

static const Color OFF = {0, 0, 0};

// R on ALL rotates FR -> BR -> BL -> FL, so a chase seen from above goes clockwise. Both tables are in arm index
// order (renderer.h): BL, BR, FR, FL.
static const uint8_t CHASE_ROTATION_POSITION[ARM_COUNT] = {2, 1, 0, 3};
static const char *ARM_NAMES[ARM_COUNT] = {"BL", "BR", "FR", "FL"};

struct Target {
  int arm;  // -1 = every arm
  int led;  // ALL_LEDS = every LED of the arm
};

static bool parseNumber(const char *text, long minimum, long maximum, long *value) {
  size_t length = strlen(text);
  bool valid = length > 0 && length <= 6;
  long parsed = 0;
  for (size_t i = 0; valid && i < length; i++) {
    if (text[i] < '0' || text[i] > '9') {
      valid = false;
    } else {
      parsed = parsed * 10 + (text[i] - '0');
    }
  }
  if (valid && parsed >= minimum && parsed <= maximum) {
    *value = parsed;
    return true;
  }
  return false;
}

static int hexDigit(char digit) {
  if (digit >= '0' && digit <= '9') {
    return digit - '0';
  }
  if (digit >= 'A' && digit <= 'F') {
    return digit - 'A' + 10;
  }
  return -1;
}

static bool parseColor(const char *text, Color *color) {
  if (strlen(text) != 6) {
    return false;
  }
  uint8_t channels[3];
  bool valid = true;
  for (int i = 0; i < 3; i++) {
    int high = hexDigit(text[2 * i]);
    int low = hexDigit(text[2 * i + 1]);
    valid = valid && high >= 0 && low >= 0;
    channels[i] = (uint8_t) ((high << 4) | low);
  }
  if (valid) {
    color->red = channels[0];
    color->green = channels[1];
    color->blue = channels[2];
  }
  return valid;
}

static int armNamed(const char *text) {
  for (int arm = 0; arm < ARM_COUNT; arm++) {
    if (strncmp(text, ARM_NAMES[arm], 2) == 0) {
      return arm;
    }
  }
  return -1;
}

static bool parseTarget(const char *text, Target *target) {
  if (strcmp(text, "ALL") == 0) {
    target->arm = -1;
    target->led = ALL_LEDS;
    return true;
  }
  if (strlen(text) < 2) {
    return false;
  }
  int arm = armNamed(text);
  long led = ALL_LEDS;
  bool valid = arm >= 0 && (text[2] == '\0' || parseNumber(text + 2, 0, MAX_LEDS_PER_ARM - 1, &led));
  if (valid) {
    target->arm = arm;
    target->led = (int) led;
  }
  return valid;
}

static Color scaled(Color color, uint32_t numerator, uint32_t denominator) {
  Color result;
  result.red = (uint8_t) ((color.red * numerator + denominator / 2) / denominator);
  result.green = (uint8_t) ((color.green * numerator + denominator / 2) / denominator);
  result.blue = (uint8_t) ((color.blue * numerator + denominator / 2) / denominator);
  return result;
}

// Where t sits in a repeating period that is shifted later by phase.
static uint32_t cyclePosition(uint64_t nowMs, uint32_t periodMs, uint32_t phaseMs) {
  return (uint32_t) ((nowMs % periodMs + periodMs - phaseMs % periodMs) % periodMs);
}

static void encodeLed(uint32_t *words, int arm, int led, Color color) {
  uint32_t bits = 0x1000000UL | ((uint32_t) color.blue << 16) | ((uint32_t) color.red << 8) | color.green;
  for (int bit = 0; bit < PROFILED_BITS_PER_LED; bit++) {
    if ((bits >> (PROFILED_BITS_PER_LED - 1 - bit)) & 1) {
      size_t bitTime = (size_t) led * PROFILED_BITS_PER_LED + bit;
      words[bitTime / BITS_PER_WORD] |= 1UL << ((bitTime % BITS_PER_WORD) * ARM_COUNT + arm);
    }
  }
}

static size_t clearFrame(uint32_t *words, int ledsPerArm) {
  size_t bitTimes = (size_t) PROFILED_BITS_PER_LED * (ledsPerArm + PROFILED_END_FRAMES);
  size_t wordCount = (bitTimes + BITS_PER_WORD - 1) / BITS_PER_WORD;
  memset(words, 0, wordCount * sizeof(uint32_t));
  return wordCount;
}

// An all-zero 25-bit frame has no start bit and changes nothing, so "off" is sent as a start bit and black.
size_t encodeDarkFrame(uint32_t *words) {
  size_t wordCount = clearFrame(words, MAX_LEDS_PER_ARM);
  for (int arm = 0; arm < ARM_COUNT; arm++) {
    for (int led = 0; led < MAX_LEDS_PER_ARM; led++) {
      encodeLed(words, arm, led, OFF);
    }
  }
  return wordCount;
}

void Renderer::begin(bool requireChecksum) {
  memset(&state, 0, sizeof(state));
  for (int arm = 0; arm < ARM_COUNT; arm++) {
    state.ledCount[arm] = DEFAULT_LEDS_PER_ARM;
  }
  state.brightnessPercent = DEFAULT_BRIGHTNESS_PERCENT;
  state.clockKhz = DEFAULT_CLOCK_KHZ;
  lineLength = 0;
  lineOverflow = false;
  lineBadCharacter = false;
  lineXor = 0;
  xorBeforeLastStar = 0;
  checksumRequired = requireChecksum;
  replyText[0] = '\0';
  anyCommand = false;
  dirty = true;
  powerGood = false;
  imageCrc = 0;
  updateRequested = false;
  lastFrameMs = 0;
  lastReplyMs = 0;
  anyReply = false;
  lastReplyError = false;
  memset(blankCount, 0, sizeof(blankCount));
}

bool Renderer::receive(char received, uint64_t nowMs) {
  if (received == '\n') {
    finishLine(nowMs);
    if (replyText[0] != '\0') {
      lastReplyMs = nowMs;
      anyReply = true;
      lastReplyError = replyText[0] == 'E';
      return true;
    }
    return false;
  }
  if (received == '*') {
    xorBeforeLastStar = lineXor;
  }
  lineXor ^= (uint8_t) received;
  if (received == '\r' || received == '\t') {
    received = ' ';
  }
  if (received < ' ' || received > '~') {
    lineBadCharacter = true;
  } else if (lineLength >= LINE_MAX_CHARS) {
    lineOverflow = lineOverflow || received != ' ';
  } else {
    char upper = received;
    if (upper >= 'a' && upper <= 'z') {
      upper = (char) (upper - 'a' + 'A');
    }
    line[lineLength++] = upper;
  }
  return false;
}

void Renderer::finishLine(uint64_t nowMs) {
  line[lineLength] = '\0';
  replyText[0] = '\0';
  bool blank = strspn(line, " ") == lineLength;
  if (lineOverflow) {
    setError(ERR_LINE_TOO_LONG);
  } else if (lineBadCharacter) {
    setError(ERR_BAD_CHARACTER);
  } else if (!blank) {
    bool statusRequested = false;
    bool updateRequest = false;
    staged = state;
    int error = checkChecksum();
    if (error == 0) {
      error = applyLine(line, &statusRequested, &updateRequest);
    }
    if (error != 0) {
      setError(error);
    } else {
      for (int arm = 0; arm < ARM_COUNT; arm++) {
        if (staged.ledCount[arm] < state.ledCount[arm] && state.ledCount[arm] > blankCount[arm]) {
          blankCount[arm] = state.ledCount[arm];
        }
      }
      state = staged;
      anyCommand = true;
      dirty = true;
      updateRequested = updateRequested || updateRequest;
      if (statusRequested) {
        snprintf(replyText, sizeof(replyText), "OK fw=%d L=%u clk=%u pg=%d up=%llu img=%08lX", FIRMWARE_VERSION,
                 state.brightnessPercent, state.clockKhz, powerGood ? 1 : 0, (unsigned long long) (nowMs / 1000),
                 (unsigned long) imageCrc);
      } else {
        strcpy(replyText, "OK");
      }
    }
  }
  lineLength = 0;
  lineOverflow = false;
  lineBadCharacter = false;
  lineXor = 0;
  xorBeforeLastStar = 0;
}

// Checks and strips the *HH suffix. Trailing spaces (a CR from a terminal) after it are allowed.
int Renderer::checkChecksum() {
  char *star = strrchr(line, '*');
  if (star == NULL) {
    return checksumRequired ? ERR_MISSING_CHECKSUM : 0;
  }
  size_t digits = strcspn(star + 1, " ");
  bool valid = digits == 2 && strspn(star + 1 + digits, " ") == strlen(star + 1 + digits);
  int high = valid ? hexDigit(star[1]) : -1;
  int low = valid ? hexDigit(star[2]) : -1;
  if (high < 0 || low < 0 || ((high << 4) | low) != xorBeforeLastStar) {
    return ERR_BAD_CHECKSUM;
  }
  *star = '\0';
  return 0;
}

void Renderer::setError(int code) {
  static const char *REASONS[] = {"", "unknown command", "bad target", "bad colour", "bad number",
                                  "wrong argument count", "line too long", "bad character", "bad checksum",
                                  "missing checksum", "no command"};
  snprintf(replyText, sizeof(replyText), "ERR %d %s", code, REASONS[code]);
}

// Every command on the line is applied to a staged copy; the line takes effect only if all of them parse,
// so a corrupted line never leaves half a scene behind.
int Renderer::applyLine(char *text, bool *statusRequested, bool *updateRequest) {
  int error = strspn(text, " ;") == strlen(text) ? ERR_NO_COMMAND : 0;
  char *savedCommand = NULL;
  for (char *command = strtok_r(text, ";", &savedCommand); command != NULL && error == 0;
       command = strtok_r(NULL, ";", &savedCommand)) {
    char *tokens[MAX_TOKENS + 1];
    int tokenCount = 0;
    char *savedToken = NULL;
    for (char *token = strtok_r(command, " ", &savedToken); token != NULL && tokenCount <= MAX_TOKENS;
         token = strtok_r(NULL, " ", &savedToken)) {
      tokens[tokenCount++] = token;
    }
    if (tokenCount > MAX_TOKENS) {
      error = ERR_ARGUMENT_COUNT;
    } else if (tokenCount > 0 && strcmp(tokens[0], "?") == 0) {
      *statusRequested = true;
      error = tokenCount == 1 ? 0 : ERR_ARGUMENT_COUNT;
    } else if (tokenCount > 0 && strcmp(tokens[0], "U") == 0) {
      *updateRequest = true;
      error = tokenCount == 1 ? 0 : ERR_ARGUMENT_COUNT;
    } else if (tokenCount > 0) {
      error = applyCommand(tokens, tokenCount);
    }
  }
  return error;
}

int Renderer::applyCommand(char **tokens, int tokenCount) {
  const char *name = tokens[0];
  long value = 0;

  if (strcmp(name, "L") == 0) {
    if (tokenCount != 2) {
      return ERR_ARGUMENT_COUNT;
    }
    if (!parseNumber(tokens[1], 0, 100, &value)) {
      return ERR_BAD_NUMBER;
    }
    staged.brightnessPercent = (uint8_t) value;
    return 0;
  }
  if (strcmp(name, "CLK") == 0) {
    if (tokenCount != 2) {
      return ERR_ARGUMENT_COUNT;
    }
    if (!parseNumber(tokens[1], MIN_CLOCK_KHZ, MAX_CLOCK_KHZ, &value)) {
      return ERR_BAD_NUMBER;
    }
    staged.clockKhz = (uint16_t) value;
    return 0;
  }
  if (strcmp(name, "N") == 0) {
    if (tokenCount != 3) {
      return ERR_ARGUMENT_COUNT;
    }
    int arm = strlen(tokens[1]) == 2 ? armNamed(tokens[1]) : -1;
    if (arm < 0) {
      return ERR_BAD_TARGET;
    }
    if (!parseNumber(tokens[2], 0, MAX_LEDS_PER_ARM, &value)) {
      return ERR_BAD_NUMBER;
    }
    staged.ledCount[arm] = (uint8_t) value;
    return 0;
  }

  Pattern pattern;
  memset(&pattern, 0, sizeof(pattern));
  int minimumArguments;
  int maximumArguments;
  if (strcmp(name, "C") == 0) {
    pattern.kind = PATTERN_STEADY;
    minimumArguments = maximumArguments = 3;
  } else if (strcmp(name, "K") == 0) {
    pattern.kind = PATTERN_BLINK;
    minimumArguments = 5;
    maximumArguments = 7;
  } else if (strcmp(name, "F") == 0) {
    pattern.kind = PATTERN_BREATHE;
    minimumArguments = 4;
    maximumArguments = 5;
  } else if (strcmp(name, "R") == 0) {
    pattern.kind = PATTERN_CHASE;
    minimumArguments = 4;
    maximumArguments = 5;
  } else if (strcmp(name, "X") == 0) {
    pattern.kind = PATTERN_OFF;
    minimumArguments = maximumArguments = 2;
  } else {
    return ERR_UNKNOWN_COMMAND;
  }
  if (tokenCount < minimumArguments || tokenCount > maximumArguments) {
    return ERR_ARGUMENT_COUNT;
  }

  Target target;
  if (!parseTarget(tokens[1], &target)) {
    return ERR_BAD_TARGET;
  }
  if (pattern.kind != PATTERN_OFF && !parseColor(tokens[2], &pattern.color)) {
    return ERR_BAD_COLOUR;
  }

  long numbers[3] = {0, 0, 0};
  if (pattern.kind == PATTERN_BLINK) {
    bool valid = parseNumber(tokens[3], 0, MAX_DURATION_MS, &numbers[0])
        && parseNumber(tokens[4], 0, MAX_DURATION_MS, &numbers[1])
        && (tokenCount < 6 || parseNumber(tokens[5], 0, MAX_DURATION_MS, &numbers[2]))
        && numbers[0] + numbers[1] > 0;
    if (!valid) {
      return ERR_BAD_NUMBER;
    }
    if (tokenCount == 7 && !parseColor(tokens[6], &pattern.background)) {
      return ERR_BAD_COLOUR;
    }
    pattern.onMs = (uint16_t) numbers[0];
    pattern.offMs = (uint16_t) numbers[1];
    pattern.phaseMs = (uint16_t) numbers[2];
  } else if (pattern.kind == PATTERN_BREATHE) {
    bool valid = parseNumber(tokens[3], 50, MAX_DURATION_MS, &numbers[0])
        && (tokenCount < 5 || parseNumber(tokens[4], 0, 100, &numbers[1]));
    if (!valid) {
      return ERR_BAD_NUMBER;
    }
    pattern.periodMs = (uint16_t) numbers[0];
    pattern.minPercent = (uint8_t) numbers[1];
  } else if (pattern.kind == PATTERN_CHASE) {
    numbers[1] = 1;
    bool valid = parseNumber(tokens[3], 10, MAX_DURATION_MS, &numbers[0])
        && (tokenCount < 5 || parseNumber(tokens[4], 1, MAX_LEDS_PER_ARM, &numbers[1]));
    if (!valid) {
      return ERR_BAD_NUMBER;
    }
    pattern.stepMs = (uint16_t) numbers[0];
    pattern.width = (uint8_t) numbers[1];
  }

  for (int arm = 0; arm < ARM_COUNT; arm++) {
    for (int led = 0; led < MAX_LEDS_PER_ARM; led++) {
      bool selected = (target.arm < 0 || target.arm == arm) && (target.led == ALL_LEDS || target.led == led);
      if (selected) {
        Pattern placed = pattern;
        if (target.arm < 0) {
          placed.position = CHASE_ROTATION_POSITION[arm];
          placed.positionCount = ARM_COUNT;
        } else if (target.led != ALL_LEDS) {
          placed.position = 0;
          placed.positionCount = 1;
        }
        // positionCount 0: chase along the arm, over however many LEDs N says it has when drawn.
        staged.patterns[arm][led] = placed;
      }
    }
  }
  return 0;
}

Color Renderer::ledColor(int arm, int led, uint64_t nowMs) const {
  const Pattern &pattern = state.patterns[arm][led];
  Color color = OFF;
  if (pattern.kind == PATTERN_STEADY) {
    color = pattern.color;
  } else if (pattern.kind == PATTERN_BLINK) {
    uint32_t periodMs = (uint32_t) pattern.onMs + pattern.offMs;
    color = cyclePosition(nowMs, periodMs, pattern.phaseMs) < pattern.onMs ? pattern.color : pattern.background;
  } else if (pattern.kind == PATTERN_BREATHE) {
    // Raised cosine: dimmest (min_pct) at the start of each period, full brightness half way through.
    float angle = 2.0f * (float) M_PI * (float) (nowMs % pattern.periodMs) / (float) pattern.periodMs;
    float level = (float) pattern.minPercent + (100.0f - pattern.minPercent) * 0.5f * (1.0f - cosf(angle));
    color = scaled(pattern.color, (uint32_t) (level * 10.0f + 0.5f), 1000);
  } else if (pattern.kind == PATTERN_CHASE) {
    uint32_t count = pattern.positionCount > 0 ? pattern.positionCount : state.ledCount[arm];
    uint32_t position = pattern.positionCount > 0 ? pattern.position : (uint32_t) led;
    if (count > 0) {
      uint32_t head = (uint32_t) ((nowMs / pattern.stepMs) % count);
      // The head and width - 1 places trailing behind it are lit.
      color = (head + count - position % count) % count < pattern.width ? pattern.color : OFF;
    }
  }
  return scaled(color, state.brightnessPercent, 100);
}

bool Renderer::takeUpdateRequest() {
  bool requested = updateRequested;
  updateRequested = false;
  return requested;
}

Color Renderer::statusColor(uint64_t nowMs) const {
  Color color = OFF;
  if (anyReply && nowMs - lastReplyMs < STATUS_FLASH_MS) {
    color.red = STATUS_FLASH_LEVEL;
    color.green = lastReplyError ? 0 : STATUS_FLASH_LEVEL;
    color.blue = lastReplyError ? 0 : STATUS_FLASH_LEVEL;
  } else if (!anyCommand) {
    // Triangle wave, 0 -> peak -> 0 over the period.
    uint32_t position = (uint32_t) (nowMs % STATUS_WAITING_PERIOD_MS);
    uint32_t rising = position < STATUS_WAITING_PERIOD_MS / 2 ? position : STATUS_WAITING_PERIOD_MS - position;
    color.blue = (uint8_t) (STATUS_WAITING_PEAK * rising / (STATUS_WAITING_PERIOD_MS / 2));
  } else if (nowMs % STATUS_HEARTBEAT_PERIOD_MS < STATUS_HEARTBEAT_ON_MS) {
    color.green = STATUS_HEARTBEAT_LEVEL;
  }
  return color;
}

bool Renderer::animating() const {
  bool moving = false;
  for (int arm = 0; arm < ARM_COUNT; arm++) {
    for (int led = 0; led < state.ledCount[arm]; led++) {
      PatternKind kind = state.patterns[arm][led].kind;
      moving = moving || kind == PATTERN_BLINK || kind == PATTERN_BREATHE || kind == PATTERN_CHASE;
    }
  }
  return moving;
}

bool Renderer::frameDue(uint64_t nowMs) const {
  uint64_t sinceLast = nowMs - lastFrameMs;
  return dirty || sinceLast >= STATIC_FRAME_MS || (animating() && sinceLast >= ANIMATED_FRAME_MS);
}

// One PIO word carries 8 bit-times; each nibble is one bit-time with bit n = arm n's data line, lowest
// nibble first (the state machine shifts right). Arms with fewer LEDs than the longest just get more zeros,
// which read as extra end frames. After N shrinks, the first frame also sends the dropped LEDs dark.
size_t Renderer::encodeFrame(uint64_t nowMs, uint32_t *words) {
  int longest = 0;
  for (int arm = 0; arm < ARM_COUNT; arm++) {
    int sent = state.ledCount[arm] > blankCount[arm] ? state.ledCount[arm] : blankCount[arm];
    longest = sent > longest ? sent : longest;
  }
  size_t wordCount = clearFrame(words, longest);

  for (int arm = 0; arm < ARM_COUNT; arm++) {
    for (int led = 0; led < state.ledCount[arm]; led++) {
      encodeLed(words, arm, led, ledColor(arm, led, nowMs));
    }
    for (int led = state.ledCount[arm]; led < blankCount[arm]; led++) {
      encodeLed(words, arm, led, OFF);
    }
    blankCount[arm] = 0;
  }
  dirty = false;
  lastFrameMs = nowMs;
  return wordCount;
}
