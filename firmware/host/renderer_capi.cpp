// C entry points to the firmware's renderer core, for the Python tests (ctypes). Time is whatever the test
// says it is, so blink and breathe timing can be checked to the millisecond without waiting.

#include <string.h>

#include "host_staging.h"
#include "renderer.h"
#include "updater.h"

extern "C" {

Renderer *renderer_new(int require_checksum) {
  Renderer *renderer = new Renderer();
  renderer->begin(require_checksum != 0);
  return renderer;
}

void renderer_free(Renderer *renderer) {
  delete renderer;
}

// Sends bytes as if they arrived on the UART at now_ms. Copies the last reply into reply_out (empty if none).
void renderer_receive(Renderer *renderer, const char *bytes, int length, unsigned long long now_ms, char *reply_out) {
  reply_out[0] = '\0';
  for (int i = 0; i < length; i++) {
    if (renderer->receive(bytes[i], now_ms)) {
      strncpy(reply_out, renderer->reply(), REPLY_MAX_CHARS);
    }
  }
}

int renderer_frame_due(Renderer *renderer, unsigned long long now_ms) {
  return renderer->frameDue(now_ms) ? 1 : 0;
}

int renderer_encode_frame(Renderer *renderer, unsigned long long now_ms, unsigned *words) {
  return (int) renderer->encodeFrame(now_ms, words);
}

void renderer_status_color(Renderer *renderer, unsigned long long now_ms, unsigned char *rgb) {
  Color color = renderer->statusColor(now_ms);
  rgb[0] = color.red;
  rgb[1] = color.green;
  rgb[2] = color.blue;
}

void renderer_set_power_good(Renderer *renderer, int good) {
  renderer->setPowerGood(good != 0);
}

int renderer_frame_max_words() {
  return FRAME_MAX_WORDS;
}

int renderer_take_update_request(Renderer *renderer) {
  return renderer->takeUpdateRequest() ? 1 : 0;
}

void renderer_set_image_crc(Renderer *renderer, unsigned crc) {
  renderer->setImageCrc(crc);
}

// The update receiver over a directory-backed flash (host_staging.h).
struct HostUpdater {
  HostStaging staging;
  UpdateReceiver receiver;
  explicit HostUpdater(const char *directory) : staging(directory) {}
};

HostUpdater *updater_new(const char *directory, unsigned long long now_ms) {
  HostUpdater *updater = new HostUpdater(directory);
  updater->receiver.begin(&updater->staging, now_ms);
  return updater;
}

void updater_free(HostUpdater *updater) {
  delete updater;
}

// Feeds bytes; every reply they produced goes into replies_out, one per line.
void updater_receive(HostUpdater *updater, const unsigned char *bytes, int length, unsigned long long now_ms,
                     char *replies_out, int replies_size) {
  int used = 0;
  replies_out[0] = '\0';
  for (int i = 0; i < length; i++) {
    if (updater->receiver.receive(bytes[i], now_ms)) {
      used += snprintf(replies_out + used, used < replies_size ? replies_size - used : 0, "%s\n",
                       updater->receiver.reply());
    }
  }
}

int updater_poll(HostUpdater *updater, unsigned long long now_ms) {
  return (int) updater->receiver.poll(now_ms);
}

unsigned updater_boot_flash(HostUpdater *updater) {
  return updater->staging.bootFlash().crc;
}

int renderer_encode_dark_frame(unsigned *words) {
  return (int) encodeDarkFrame(words);
}
}
