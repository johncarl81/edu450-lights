// Orientation lights on the EDU-450 arm LEDs (ProfiLED, 5 V logic).
//
// LIGHT_SCHEME selects the colours:
//   SCHEME_FREEFLY  - Freefly Astro default: front arms green, rear arms red. Two greens
//                     means the drone faces you, two reds means it faces away.
//   SCHEME_AVIATION - FAA/ICAO position lights: red on the left (port) side, green on the
//                     right (starboard) side, white facing aft.
// A white double flash every STROBE_PERIOD_MS acts as the anti-collision strobe.
//
// Status from the Pi (cube-status-led --arm-leds), one character per line at SERIAL_BAUD:
//   N - normal: steady lights
//   B - battery low: slow blink, like the Astro
//   E - error (failsafe, emergency stop, Cube link lost): fast blink
// The Pi resends every 0.5 s. With no command for COMMAND_TIMEOUT_MS the lights return to
// steady, so a lost link never leaves the arms dark or stuck blinking.
//
// At power-up each chain position lights blue in turn while its index prints on the
// serial port (SERIAL_BAUD). Note which arm lights for each index and set the *_LED defines
// below, then set IDENTIFY_AT_BOOT to 0.
//
// Wiring: CLOCK_PIN -> CLK_IN, DATA_PIN -> DATA_IN, GND -> GND (PDB Signal_in 4, 5, 7).

#define CLOCK_PIN 3
#define DATA_PIN 4
#define LED_COUNT 4
#define HALF_BIT_US 5

#define FRONT_LEFT_LED 0
#define FRONT_RIGHT_LED 1
#define REAR_RIGHT_LED 2
#define REAR_LEFT_LED 3

#define SCHEME_FREEFLY 0
#define SCHEME_AVIATION 1
#define LIGHT_SCHEME SCHEME_FREEFLY

#define IDENTIFY_AT_BOOT 1
#define IDENTIFY_STEP_MS 1500

#define STROBE_ENABLED 1
#define STROBE_PERIOD_MS 1200
#define STROBE_FLASH_MS 60
#define STROBE_GAP_MS 120
#define FRAME_MS 20

#define SERIAL_BAUD 9600
#define COMMAND_TIMEOUT_MS 3000
#define BATTERY_BLINK_PERIOD_MS 1000
#define ERROR_BLINK_PERIOD_MS 250

enum Status {
  STATUS_NORMAL,
  STATUS_BATTERY_LOW,
  STATUS_ERROR
};

Status status = STATUS_NORMAL;
unsigned long lastCommandMs = 0;

struct Color {
  uint8_t red;
  uint8_t green;
  uint8_t blue;
};

const Color RED = {255, 0, 0};
const Color GREEN = {0, 255, 0};
const Color BLUE = {0, 0, 255};
const Color WHITE = {255, 255, 255};
const Color OFF = {0, 0, 0};

Color frame[LED_COUNT];

// Data changes while the clock is low; the LED samples it on the rising edge,
// so the clock idles high between frames.
void sendBit(bool bit) {
  digitalWrite(CLOCK_PIN, LOW);
  digitalWrite(DATA_PIN, bit ? HIGH : LOW);
  delayMicroseconds(HALF_BIT_US);
  digitalWrite(CLOCK_PIN, HIGH);
  delayMicroseconds(HALF_BIT_US);
}

void sendByte(uint8_t value) {
  for (int8_t bit = 7; bit >= 0; bit--) {
    sendBit((value >> bit) & 1);
  }
}

// One LED frame is 25 bits: a start bit of 1, then blue, red, green, MSB first.
void sendLed(Color color) {
  sendBit(1);
  sendByte(color.blue);
  sendByte(color.red);
  sendByte(color.green);
}

// An all-zero frame has no start bit, so the chain treats it as idle.
void sendBlankFrame() {
  for (int i = 0; i < 25; i++) {
    sendBit(0);
  }
}

void showFrame() {
  sendBlankFrame();
  for (int led = 0; led < LED_COUNT; led++) {
    sendLed(frame[led]);
  }
  sendBlankFrame();
  sendBlankFrame();
  digitalWrite(DATA_PIN, LOW);
}

void fill(Color color) {
  for (int led = 0; led < LED_COUNT; led++) {
    frame[led] = color;
  }
}

void identifyArms() {
  for (int led = 0; led < LED_COUNT; led++) {
    fill(OFF);
    frame[led] = BLUE;
    showFrame();
    Serial.print("chain index ");
    Serial.println(led);
    delay(IDENTIFY_STEP_MS);
  }
}

void setOrientationLights() {
  if (LIGHT_SCHEME == SCHEME_AVIATION) {
    frame[FRONT_LEFT_LED] = RED;
    frame[FRONT_RIGHT_LED] = GREEN;
    frame[REAR_RIGHT_LED] = WHITE;
    frame[REAR_LEFT_LED] = WHITE;
  } else {
    frame[FRONT_LEFT_LED] = GREEN;
    frame[FRONT_RIGHT_LED] = GREEN;
    frame[REAR_RIGHT_LED] = RED;
    frame[REAR_LEFT_LED] = RED;
  }
}

// Double flash at the start of each strobe period: on, gap, on, then dark.
bool strobeOn(unsigned long now) {
  unsigned long phase = now % STROBE_PERIOD_MS;
  bool firstFlash = phase < STROBE_FLASH_MS;
  bool secondFlash = phase >= STROBE_FLASH_MS + STROBE_GAP_MS
      && phase < 2 * STROBE_FLASH_MS + STROBE_GAP_MS;
  return STROBE_ENABLED && (firstFlash || secondFlash);
}

void readCommands(unsigned long now) {
  while (Serial.available() > 0) {
    char command = Serial.read();
    if (command == 'N') {
      status = STATUS_NORMAL;
      lastCommandMs = now;
    } else if (command == 'B') {
      status = STATUS_BATTERY_LOW;
      lastCommandMs = now;
    } else if (command == 'E') {
      status = STATUS_ERROR;
      lastCommandMs = now;
    }
  }
  if (status != STATUS_NORMAL && now - lastCommandMs > COMMAND_TIMEOUT_MS) {
    status = STATUS_NORMAL;
  }
}

// Square-wave blink: lit for the first half of each period, dark for the second.
bool statusLit(unsigned long now) {
  bool lit = true;
  if (status == STATUS_BATTERY_LOW) {
    lit = now % BATTERY_BLINK_PERIOD_MS < BATTERY_BLINK_PERIOD_MS / 2;
  } else if (status == STATUS_ERROR) {
    lit = now % ERROR_BLINK_PERIOD_MS < ERROR_BLINK_PERIOD_MS / 2;
  }
  return lit;
}

void setup() {
  pinMode(CLOCK_PIN, OUTPUT);
  pinMode(DATA_PIN, OUTPUT);
  digitalWrite(CLOCK_PIN, HIGH);
  digitalWrite(DATA_PIN, LOW);
  Serial.begin(SERIAL_BAUD);
  Serial.println("EDU-450 orientation lights");
  if (IDENTIFY_AT_BOOT) {
    identifyArms();
  }
}

void loop() {
  unsigned long now = millis();
  readCommands(now);
  if (strobeOn(now)) {
    fill(WHITE);
  } else if (statusLit(now)) {
    setOrientationLights();
  } else {
    fill(OFF);
  }
  showFrame();
  delay(FRAME_MS);
}
