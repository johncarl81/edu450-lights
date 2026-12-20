// Staging area for a firmware update on the board: a file in LittleFS (the last 512 kB of flash), handed to
// the Arduino-Pico OTA stage on commit. That stage sits at the start of flash, runs before the app on every
// boot, and copies a committed image into place. A power cut during the copy just means it copies again on the
// next boot, since the command page is only erased once the copy is complete.

#ifndef FLASH_STAGING_H
#define FLASH_STAGING_H

#include <LittleFS.h>
#include <PicoOTA.h>

#include "updater.h"

#define STAGING_FILE "lights.bin"
#define STAGING_SPARE_BLOCKS 4  // LittleFS metadata and the OTA command page

class FlashStaging : public UpdateStorage {
 public:
  bool begin(uint32_t imageLength) override {
    if (!LittleFS.begin()) {
      return false;
    }
    discard();
    FSInfo info;
    LittleFS.info(info);
    // Compared as free space less the spare, so a huge imageLength can't wrap the sum.
    size_t freeBytes = info.totalBytes - info.usedBytes;
    size_t spareBytes = STAGING_SPARE_BLOCKS * info.blockSize;
    if (freeBytes <= spareBytes || imageLength > freeBytes - spareBytes) {
      return false;
    }
    file = LittleFS.open(STAGING_FILE, "w");
    writing = (bool) file;
    return writing;
  }

  bool write(uint32_t offset, const uint8_t *data, size_t length) override {
    return writing && file.position() == offset && file.write(data, length) == length;
  }

  bool read(uint32_t offset, uint8_t *data, size_t length) override {
    if (writing) {
      file.close();
      writing = false;
      file = LittleFS.open(STAGING_FILE, "r");
    }
    return file && file.seek(offset) && (size_t) file.read(data, length) == length;
  }

  bool residentMatches(uint32_t offset, const uint8_t *data, size_t length) override {
    return memcmp(data, (const void *) (XIP_BASE + offset), length) == 0;
  }

  // Only the app part is copied: boot2 and the OTA stage below RESIDENT_BYTES already match (checked as the
  // data arrived) and are never rewritten from here.
  bool commit(uint32_t imageLength) override {
    file.close();
    picoOTA.begin();
    return picoOTA.addFile(STAGING_FILE, RESIDENT_BYTES, XIP_BASE + RESIDENT_BYTES, imageLength - RESIDENT_BYTES)
        && picoOTA.commit();
  }

  void discard() override {
    if (file) {
      file.close();
    }
    writing = false;
    LittleFS.remove(STAGING_FILE);
  }

 private:
  File file;
  bool writing = false;
};

#endif
