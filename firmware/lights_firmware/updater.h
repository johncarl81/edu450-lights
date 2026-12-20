// Firmware update over the Pi link: the receiving end of `edu450-lights flash` (pi/src/edu450_lights/flash.py).
//
// The Pi sends `U*HH` (a normal protocol line); the board answers OK, prints "UPDATE READY" and switches the
// UART to binary frames until the update is committed, aborted or times out:
//
//   A5 5A | type u8 | seq u16 | length u16 | payload[length] | crc32 u32      (little-endian; the CRC32 is
//                                                                             over type..payload)
//   BEGIN  seq 0, payload: image length u32, image CRC32 u32. Starts (or restarts) a session.
//   DATA   payload: offset u32 + 1..1024 image bytes, in order.
//   END    the whole image has been sent: the board reads the staged copy back and checks its CRC32.
//   COMMIT hand the verified image to the core's OTA stage, which copies it into place on the next boot.
//   ABORT  discard the staged image and go back to rendering.
//
// Every frame gets one ASCII reply line: `ACK <seq>` (END: `ACK <seq> crc=XXXXXXXX`) or
// `NAK <expected seq> <reason>`. A frame repeated after a lost ACK is ACKed again without being reapplied.
//
// The image is the whole flash image (firmware.bin, from 0x10000000). Its first RESIDENT_BYTES, boot2 and
// the OTA stage, must equal what is already in flash: those are never rewritten over the UART, so no power
// cut can leave the board without the stage that recovers it. A different stage needs USB (BOOTSEL).
//
// Nothing here touches hardware; UpdateStorage is the staging area (LittleFS on the board, files on the PC).

#ifndef UPDATER_H
#define UPDATER_H

#include <stddef.h>
#include <stdint.h>

#define UPDATE_MAGIC_0 0xA5
#define UPDATE_MAGIC_1 0x5A
#define UPDATE_HEADER_BYTES 7
#define UPDATE_CRC_BYTES 4
#define UPDATE_MAX_CHUNK 1024
#define UPDATE_OFFSET_BYTES 4
#define UPDATE_MAX_PAYLOAD (UPDATE_OFFSET_BYTES + UPDATE_MAX_CHUNK)
#define UPDATE_IDLE_TIMEOUT_MS 10000
// A pause this long inside a frame means bytes were lost: drop the partial frame (the Pi resends after its
// reply timeout, so the resend starts clean instead of filling the hole).
#define UPDATE_FRAME_GAP_MS 100
#define UPDATE_READBACK_CHUNK 256
#define UPDATE_REPLY_MAX_CHARS 48

// Every lights firmware image contains this (IMAGE_MARKER in lights_firmware.ino). END refuses a staged image
// without it, so an unrelated Arduino-Pico image that happens to share the resident stage is never installed.
#define UPDATE_IMAGE_MARKER "EDU450-LIGHTS fw="

// boot2 (256 bytes) and the Arduino-Pico OTA stage: the app starts at 0x10003000.
#define RESIDENT_BYTES 0x3000

#define FRAME_BEGIN 1
#define FRAME_DATA 2
#define FRAME_END 3
#define FRAME_COMMIT 4
#define FRAME_ABORT 5

enum UpdateOutcome {
  UPDATE_RUNNING,
  UPDATE_COMMITTED,
  UPDATE_ABORTED
};

// Standard CRC-32 (IEEE 802.3, zlib's crc32): pass 0 to start, feed the result back in to continue.
uint32_t crc32Continue(uint32_t crc, const uint8_t *data, size_t length);

class UpdateStorage {
 public:
  virtual ~UpdateStorage() {}
  virtual bool begin(uint32_t imageLength) = 0;
  virtual bool write(uint32_t offset, const uint8_t *data, size_t length) = 0;
  virtual bool read(uint32_t offset, uint8_t *data, size_t length) = 0;
  virtual bool residentMatches(uint32_t offset, const uint8_t *data, size_t length) = 0;
  virtual bool commit(uint32_t imageLength) = 0;
  virtual void discard() = 0;
};

class UpdateReceiver {
 public:
  void begin(UpdateStorage *storage, uint64_t nowMs);

  // Feed one received byte. Returns true when it completed a frame; reply() then holds the answer.
  bool receive(uint8_t received, uint64_t nowMs);
  const char *reply() const { return replyText; }

  // Call regularly: gives up (and discards the staging) after UPDATE_IDLE_TIMEOUT_MS without a frame.
  UpdateOutcome poll(uint64_t nowMs);
  UpdateOutcome outcome() const { return state; }
  uint32_t receivedBytes() const { return received; }

 private:
  UpdateStorage *storage;
  UpdateOutcome state;
  uint8_t frame[UPDATE_HEADER_BYTES + UPDATE_MAX_PAYLOAD + UPDATE_CRC_BYTES];
  size_t framePosition;
  size_t frameLength;
  uint64_t lastFrameMs;
  uint64_t lastByteMs;
  bool sessionOpen;
  bool verified;
  uint32_t imageLength;
  uint32_t imageCrc;
  uint32_t received;
  uint16_t expectedSequence;
  char replyText[UPDATE_REPLY_MAX_CHARS];
  char lastReply[UPDATE_REPLY_MAX_CHARS];

  void resetParser();
  void handleFrame(uint8_t type, uint16_t sequence, const uint8_t *payload, uint16_t length);
  void handleBegin(const uint8_t *payload, uint16_t length);
  void handleData(const uint8_t *payload, uint16_t length);
  void handleEnd();
  void handleCommit();
  void accept(uint16_t sequence);
  void reject(const char *reason);
};

#endif
