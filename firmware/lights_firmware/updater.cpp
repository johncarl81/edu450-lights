#include "updater.h"

#include <stdio.h>
#include <string.h>

#define CRC32_POLYNOMIAL 0xEDB88320UL

static uint32_t readLittleEndian32(const uint8_t *bytes) {
  return (uint32_t) bytes[0] | ((uint32_t) bytes[1] << 8) | ((uint32_t) bytes[2] << 16) | ((uint32_t) bytes[3] << 24);
}

static uint16_t readLittleEndian16(const uint8_t *bytes) {
  return (uint16_t) (bytes[0] | (bytes[1] << 8));
}

// Bitwise rather than table-driven: the image is checked once per update, and 1 kB of table costs more than
// the few milliseconds saved.
uint32_t crc32Continue(uint32_t crc, const uint8_t *data, size_t length) {
  crc = ~crc;
  for (size_t i = 0; i < length; i++) {
    crc ^= data[i];
    for (int bit = 0; bit < 8; bit++) {
      crc = (crc & 1) ? (crc >> 1) ^ CRC32_POLYNOMIAL : crc >> 1;
    }
  }
  return ~crc;
}

void UpdateReceiver::begin(UpdateStorage *staging, uint64_t nowMs) {
  storage = staging;
  state = UPDATE_RUNNING;
  lastFrameMs = nowMs;
  lastByteMs = nowMs;
  sessionOpen = false;
  verified = false;
  imageLength = 0;
  imageCrc = 0;
  received = 0;
  expectedSequence = 0;
  replyText[0] = '\0';
  lastReply[0] = '\0';
  resetParser();
}

void UpdateReceiver::resetParser() {
  framePosition = 0;
  frameLength = 0;
}

bool UpdateReceiver::receive(uint8_t byte, uint64_t nowMs) {
  if (state != UPDATE_RUNNING) {
    return false;
  }
  if (framePosition > 0 && nowMs - lastByteMs > UPDATE_FRAME_GAP_MS) {
    resetParser();
  }
  lastByteMs = nowMs;
  if (framePosition == 0) {
    framePosition = byte == UPDATE_MAGIC_0 ? 1 : 0;
    frame[0] = byte;
    return false;
  }
  if (framePosition == 1) {
    // Hunting for the magic: A5 A5 5A must still find the frame that starts at the second A5.
    framePosition = byte == UPDATE_MAGIC_1 ? 2 : (byte == UPDATE_MAGIC_0 ? 1 : 0);
    frame[1] = byte;
    return false;
  }
  frame[framePosition++] = byte;
  if (framePosition == UPDATE_HEADER_BYTES) {
    uint16_t payloadLength = readLittleEndian16(frame + 5);
    frameLength = UPDATE_HEADER_BYTES + payloadLength + UPDATE_CRC_BYTES;
    if (payloadLength > UPDATE_MAX_PAYLOAD) {
      resetParser();
    }
    return false;
  }
  if (framePosition < UPDATE_HEADER_BYTES || framePosition < frameLength) {
    return false;
  }

  uint16_t payloadLength = readLittleEndian16(frame + 5);
  uint32_t expectedCrc = readLittleEndian32(frame + UPDATE_HEADER_BYTES + payloadLength);
  uint32_t actualCrc = crc32Continue(0, frame + 2, UPDATE_HEADER_BYTES - 2 + payloadLength);
  if (actualCrc != expectedCrc) {
    reject("crc");
  } else {
    handleFrame(frame[2], readLittleEndian16(frame + 3), frame + UPDATE_HEADER_BYTES, payloadLength);
  }
  lastFrameMs = nowMs;
  resetParser();
  return true;
}

UpdateOutcome UpdateReceiver::poll(uint64_t nowMs) {
  if (state == UPDATE_RUNNING && nowMs - lastFrameMs > UPDATE_IDLE_TIMEOUT_MS) {
    storage->discard();
    state = UPDATE_ABORTED;
  }
  return state;
}

void UpdateReceiver::handleFrame(uint8_t type, uint16_t sequence, const uint8_t *payload, uint16_t length) {
  if (type == FRAME_BEGIN && sequence == 0) {
    handleBegin(payload, length);
  } else if (!sessionOpen) {
    reject("no session");
  } else if ((uint16_t) (sequence + 1) == expectedSequence) {
    // Already applied; the Pi missed the ACK. Answer the same again.
    strcpy(replyText, lastReply);
  } else if (sequence != expectedSequence) {
    reject("sequence");
  } else if (type == FRAME_DATA) {
    handleData(payload, length);
  } else if (type == FRAME_END) {
    handleEnd();
  } else if (type == FRAME_COMMIT) {
    handleCommit();
  } else if (type == FRAME_ABORT) {
    storage->discard();
    sessionOpen = false;
    accept(sequence);
    state = UPDATE_ABORTED;
  } else {
    reject("type");
  }
}

void UpdateReceiver::handleBegin(const uint8_t *payload, uint16_t length) {
  sessionOpen = false;
  verified = false;
  received = 0;
  expectedSequence = 0;
  if (length != 8) {
    reject("begin");
    return;
  }
  imageLength = readLittleEndian32(payload);
  imageCrc = readLittleEndian32(payload + 4);
  if (imageLength <= RESIDENT_BYTES || !storage->begin(imageLength)) {
    reject("length");
    return;
  }
  sessionOpen = true;
  accept(0);
}

void UpdateReceiver::handleData(const uint8_t *payload, uint16_t length) {
  if (length <= UPDATE_OFFSET_BYTES) {
    reject("data");
    return;
  }
  uint32_t offset = readLittleEndian32(payload);
  const uint8_t *data = payload + UPDATE_OFFSET_BYTES;
  uint32_t dataLength = length - UPDATE_OFFSET_BYTES;
  if (offset != received) {
    reject("offset");
    return;
  }
  if (offset + dataLength > imageLength) {
    reject("length");
    return;
  }
  if (offset < RESIDENT_BYTES) {
    uint32_t residentLength = RESIDENT_BYTES - offset < dataLength ? RESIDENT_BYTES - offset : dataLength;
    if (!storage->residentMatches(offset, data, residentLength)) {
      reject("resident");
      return;
    }
  }
  if (!storage->write(offset, data, dataLength)) {
    reject("write");
    return;
  }
  received += dataLength;
  verified = false;
  accept(expectedSequence);
}

// Checks the staged copy as stored, not the bytes as they arrived, so a bad flash write is caught too.
void UpdateReceiver::handleEnd() {
  if (received != imageLength) {
    reject("incomplete");
    return;
  }
  static const char MARKER[] = UPDATE_IMAGE_MARKER;
  const size_t markerLength = sizeof(MARKER) - 1;
  uint8_t chunk[UPDATE_READBACK_CHUNK];
  uint32_t crc = 0;
  bool readable = true;
  size_t matched = 0;
  for (uint32_t offset = 0; offset < imageLength && readable; offset += UPDATE_READBACK_CHUNK) {
    size_t length = imageLength - offset < UPDATE_READBACK_CHUNK ? imageLength - offset : UPDATE_READBACK_CHUNK;
    readable = storage->read(offset, chunk, length);
    crc = crc32Continue(crc, chunk, length);
    // The marker's first character appears nowhere else in it, so a mismatch restarts the match at this byte.
    for (size_t i = 0; i < length && matched < markerLength; i++) {
      matched = chunk[i] == (uint8_t) MARKER[matched] ? matched + 1 : (chunk[i] == (uint8_t) MARKER[0] ? 1 : 0);
    }
  }
  if (!readable) {
    reject("read");
    return;
  }
  if (crc != imageCrc) {
    reject("image crc");
    return;
  }
  if (matched < markerLength) {
    reject("not lights");
    return;
  }
  verified = true;
  snprintf(replyText, sizeof(replyText), "ACK %u crc=%08lX", expectedSequence, (unsigned long) crc);
  strcpy(lastReply, replyText);
  expectedSequence++;
}

void UpdateReceiver::handleCommit() {
  if (!verified) {
    reject("unverified");
    return;
  }
  if (!storage->commit(imageLength)) {
    reject("commit");
    return;
  }
  accept(expectedSequence);
  state = UPDATE_COMMITTED;
}

void UpdateReceiver::accept(uint16_t sequence) {
  snprintf(replyText, sizeof(replyText), "ACK %u", sequence);
  strcpy(lastReply, replyText);
  expectedSequence = (uint16_t) (sequence + 1);
}

void UpdateReceiver::reject(const char *reason) {
  snprintf(replyText, sizeof(replyText), "NAK %u %s", expectedSequence, reason);
}
