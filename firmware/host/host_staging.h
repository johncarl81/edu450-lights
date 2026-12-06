// The board's flash for the PC build, as files in one directory:
//   installed.bin  the image "in flash" (what the OTA stage last installed); its first RESIDENT_BYTES are the
//                  resident boot2 + OTA stage that an update must match
//   staged.bin     the LittleFS staging file
//   ota.cmd        present once an update is committed; holds the image length, like the OTA command page
// bootFlash() plays the OTA stage: on boot it copies a committed image's app part into installed.bin, then
// removes ota.cmd. Killing the process at any point is a power cut.

#ifndef HOST_STAGING_H
#define HOST_STAGING_H

#include <stdio.h>
#include <string.h>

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

  // The OTA stage at reset. Returns the CRC32 of the installed image, as the app reports it.
  uint32_t bootFlash() {
    closeStaged();
    FILE *command = fopen(path("ota.cmd").c_str(), "r");
    unsigned imageLength = 0;
    if (command != NULL && fscanf(command, "%u", &imageLength) == 1) {
      std::vector<uint8_t> image = readFile(path("installed.bin"));
      std::vector<uint8_t> update = readFile(path("staged.bin"));
      if (update.size() >= imageLength && image.size() >= RESIDENT_BYTES) {
        image.resize(RESIDENT_BYTES);
        image.insert(image.end(), update.begin() + RESIDENT_BYTES, update.begin() + imageLength);
        writeFile(path("installed.bin"), image);
      }
    }
    if (command != NULL) {
      fclose(command);
      remove(path("ota.cmd").c_str());
    }
    std::vector<uint8_t> installed = readFile(path("installed.bin"));
    return crc32Continue(0, installed.data(), installed.size());
  }

 private:
  static const uint32_t capacity = 512 * 1024 - 4 * 4096;
  std::string directory;
  FILE *staged = NULL;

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
