// The board's flash for the PC build, as files in one directory:
//   installed.bin  the image "in flash" (what the OTA stage last installed); its first RESIDENT_BYTES are the
//                  resident boot2 + OTA stage that an update must match
//   staged.bin     the LittleFS staging file
//   ota.cmd        present once an update is committed; holds the image length, like the OTA command page
//   installed.len  the length of the image last installed, which the app's CRC covers (its __flash_binary_end)
// bootFlash() plays the OTA stage: on boot it copies a committed image's app part over installed.bin, leaving
// whatever was beyond the new image's end (as flash does), records the new length and removes ota.cmd. Killing
// the process at any point is a power cut.

#ifndef HOST_STAGING_H
#define HOST_STAGING_H

#include <stdio.h>
#include <string.h>

#include <algorithm>
#include <string>
#include <vector>

#include "updater.h"

class HostStaging : public UpdateStorage {
 public:
  explicit HostStaging(const std::string &directory) : directory(directory) {}

  bool begin(uint32_t imageLength) override {
    discard();
    staged = fopen(path("staged.bin").c_str(), "w+b");
    return staged != NULL && imageLength <= capacity;
  }

  bool write(uint32_t offset, const uint8_t *data, size_t length) override {
    return staged != NULL && fseek(staged, offset, SEEK_SET) == 0 && fwrite(data, 1, length, staged) == length
        && fflush(staged) == 0;
  }

  bool read(uint32_t offset, uint8_t *data, size_t length) override {
    return staged != NULL && fseek(staged, offset, SEEK_SET) == 0 && fread(data, 1, length, staged) == length;
  }

  bool residentMatches(uint32_t offset, const uint8_t *data, size_t length) override {
    std::vector<uint8_t> installed = readFile(path("installed.bin"));
    return installed.size() >= offset + length && memcmp(installed.data() + offset, data, length) == 0;
  }

  bool commit(uint32_t imageLength) override {
    closeStaged();
    FILE *command = fopen(path("ota.cmd").c_str(), "w");
    bool written = command != NULL && fprintf(command, "%u\n", imageLength) > 0;
    return command != NULL && fclose(command) == 0 && written;
  }

  void discard() override {
    closeStaged();
    remove(path("staged.bin").c_str());
  }

  struct Installed {
    uint32_t crc;
    uint32_t length;
  };

  // The OTA stage at reset, then the app's own CRC32 over its image, as BOOT reports them.
  Installed bootFlash() {
    closeStaged();
    FILE *command = fopen(path("ota.cmd").c_str(), "r");
    unsigned imageLength = 0;
    if (command != NULL && fscanf(command, "%u", &imageLength) == 1) {
      std::vector<uint8_t> image = readFile(path("installed.bin"));
      std::vector<uint8_t> update = readFile(path("staged.bin"));
      if (update.size() >= imageLength && image.size() >= RESIDENT_BYTES) {
        if (image.size() < imageLength) {
          image.resize(imageLength, 0xFF);
        }
        std::copy(update.begin() + RESIDENT_BYTES, update.begin() + imageLength, image.begin() + RESIDENT_BYTES);
        writeFile(path("installed.bin"), image);
        FILE *length = fopen(path("installed.len").c_str(), "w");
        if (length != NULL) {
          fprintf(length, "%u\n", binaryEnd(update, imageLength));
          fclose(length);
        }
      }
    }
    if (command != NULL) {
      fclose(command);
      remove(path("ota.cmd").c_str());
    }
    std::vector<uint8_t> installed = readFile(path("installed.bin"));
    unsigned length = installed.size();
    FILE *lengthFile = fopen(path("installed.len").c_str(), "r");
    if (lengthFile != NULL) {
      if (fscanf(lengthFile, "%u", &length) != 1 || length > installed.size()) {
        length = installed.size();
      }
      fclose(lengthFile);
    }
    return {crc32Continue(0, installed.data(), length), length};
  }

 private:
  static const uint32_t capacity = 512 * 1024 - 4 * 4096;
  std::string directory;
  FILE *staged = NULL;

  // Where the firmware's own binary ends (its __flash_binary_end), as the board reports it in BOOT len=. A UF2
  // pads the last 256-byte block with zeros, which the PC can't tell from the binary, so trailing zeros (fewer
  // than one block) are taken as padding.
  static uint32_t binaryEnd(const std::vector<uint8_t> &image, uint32_t length) {
    uint32_t end = length;
    while (end > RESIDENT_BYTES && length - end < 255 && image[end - 1] == 0) {
      end--;
    }
    return end;
  }

  std::string path(const char *name) const {
    return directory + "/" + name;
  }

  void closeStaged() {
    if (staged != NULL) {
      fclose(staged);
      staged = NULL;
    }
  }

  static std::vector<uint8_t> readFile(const std::string &name) {
    std::vector<uint8_t> bytes;
    FILE *file = fopen(name.c_str(), "rb");
    if (file != NULL) {
      uint8_t buffer[4096];
      size_t count = fread(buffer, 1, sizeof(buffer), file);
      while (count > 0) {
        bytes.insert(bytes.end(), buffer, buffer + count);
        count = fread(buffer, 1, sizeof(buffer), file);
      }
      fclose(file);
    }
    return bytes;
  }

  static void writeFile(const std::string &name, const std::vector<uint8_t> &bytes) {
    std::string temporary = name + ".tmp";
    FILE *file = fopen(temporary.c_str(), "wb");
    if (file != NULL) {
      fwrite(bytes.data(), 1, bytes.size(), file);
      fclose(file);
      rename(temporary.c_str(), name.c_str());
    }
  }
};

#endif
