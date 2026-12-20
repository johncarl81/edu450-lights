// ProfiLED gate test for the EDU-450 arm LEDs, driven at 5 V logic.
//
// Cycles every arm LED through red, green, blue, white and off, one second each.
// If the arms change colour, the modules are ProfiLED and 3.3 V logic was the problem.
// If they stay solid white, the modules are not ProfiLED.
//
// Wiring (common ground is required):
//   CLOCK_PIN -> CLK_IN  (arm pin 2, or PDB Signal_in pin 4)
//   DATA_PIN  -> DATA_IN (arm pin 3, or PDB Signal_in pin 5)
//   GND       -> GND     (arm pin 7, or PDB Signal_in pin 7)
//   5V        -> VCC     (arm pin 1, only when testing an arm without the PDB)

#define CLOCK_PIN 3
#define DATA_PIN 4
#define LED_COUNT 4
#define STEP_MS 1000
#define HALF_BIT_US 5

struct Color {
  uint8_t red;
  uint8_t green;
  uint8_t blue;
};

const Color SEQUENCE[] = {
  {255, 0, 0},
  {0, 255, 0},
  {0, 0, 255},
  {255, 255, 255},
  {0, 0, 0},
};
const char *SEQUENCE_NAMES[] = {"red", "green", "blue", "white", "off"};
const int SEQUENCE_LENGTH = sizeof(SEQUENCE) / sizeof(SEQUENCE[0]);

int step = 0;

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

void showAll(Color color) {
  sendBlankFrame();
  for (int led = 0; led < LED_COUNT; led++) {
    sendLed(color);
  }
  sendBlankFrame();
  sendBlankFrame();
  digitalWrite(DATA_PIN, LOW);
}

void setup() {
  pinMode(CLOCK_PIN, OUTPUT);
  pinMode(DATA_PIN, OUTPUT);
  digitalWrite(CLOCK_PIN, HIGH);
  digitalWrite(DATA_PIN, LOW);
  Serial.begin(115200);
  Serial.println("ProfiLED gate test");
}

void loop() {
  Serial.println(SEQUENCE_NAMES[step]);
  showAll(SEQUENCE[step]);
  step = (step + 1) % SEQUENCE_LENGTH;
  delay(STEP_MS);
}
