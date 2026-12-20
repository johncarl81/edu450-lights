// The lights board on a PC: the firmware's renderer core behind a pseudo-terminal instead of UART0.
//
//   lights_host <frames-file>          makes its own pty and prints "PTY <path>": open that path as the board's
//                                      serial port, exactly as the Pi opens /dev/ttyAMA3
//   lights_host <frames-file> <fd>     uses an already open pty master (the simulator's, so the Pi's end stays
//                                      open while the board reboots)
//
// Everything the board does goes to the frames file, one record per line:
//
//   B <monotonic_ms>                    boot, on the host's CLOCK_MONOTONIC (Python's time.monotonic())
//   F <board_ms> <word0> <word1> ...    a frame as pushed into the PIO FIFO, hex; ../sim/ decodes it
//   S <board_ms> <red> <green> <blue>   the WS2812 status LED, when it changes
//   R <board_ms> <hex bytes>            a received line, without its newline
//   A <board_ms> <reply>                the reply sent for it
//   U <board_ms> <reply>                a reply in firmware-update mode
//
// board_ms starts at 0 like millis() after a reset, so killing and restarting this process is a reboot (a
// power cut). A committed firmware update reboots in-process: a new B record, and BOOT on the UART.
//
// Flash: the directory holding the frames file is the board's flash (see host_staging.h): installed.bin is
// the running image, whose CRC32 the board reports in BOOT and `?`.
// SIGTERM or SIGINT exits cleanly.

#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#include <string>

#include "host_staging.h"
#include "renderer.h"
#include "updater.h"

#define POLL_MS 1
#define STATUS_FRAME_MS 20

static volatile sig_atomic_t running = 1;

static void stopRunning(int) {
  running = 0;
}

static uint64_t monotonicMs() {
  struct timespec now;
  clock_gettime(CLOCK_MONOTONIC, &now);
  return (uint64_t) now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static int openBoardPty() {
  int master = posix_openpt(O_RDWR | O_NOCTTY);
  if (master < 0 || grantpt(master) != 0 || unlockpt(master) != 0) {
    perror("posix_openpt");
    exit(1);
  }
  struct termios settings;
  tcgetattr(master, &settings);
  cfmakeraw(&settings);
  tcsetattr(master, TCSANOW, &settings);
  return master;
}

struct Board {
  FILE *frames;
  int master;
  Renderer renderer;
  UpdateReceiver updater;
  HostStaging *staging;
  bool updating;
  uint64_t bootMs;
  uint64_t lastStatusMs;
  Color shownStatus;
};

static void sendLine(Board &board, const char *text) {
  std::string line = std::string(text) + "\n";
  ssize_t written = write(board.master, line.data(), line.size());
  (void) written;
}

static void logFrame(Board &board, uint64_t nowMs, const uint32_t *words, size_t wordCount) {
  fprintf(board.frames, "F %llu", (unsigned long long) nowMs);
  for (size_t i = 0; i < wordCount; i++) {
    fprintf(board.frames, " %08x", words[i]);
  }
  fputc('\n', board.frames);
}

// Reset: the OTA stage installs any committed image, then the app starts and announces itself.
static void boot(Board &board) {
  HostStaging::Installed installed = board.staging->bootFlash();
  board.renderer.begin();
  board.renderer.setPowerGood(true);
  board.renderer.setImageCrc(installed.crc);
  board.updating = false;
  board.bootMs = monotonicMs();
  board.lastStatusMs = 0;
  board.shownStatus = {255, 255, 255};
  fprintf(board.frames, "B %llu\n", (unsigned long long) board.bootMs);
  // As the firmware does: every LED any arm can have goes dark at boot.
  static uint32_t words[FRAME_MAX_WORDS];
  logFrame(board, 0, words, encodeDarkFrame(words));
  char announce[56];
  snprintf(announce, sizeof(announce), "BOOT fw=%d img=%08X len=%u", FIRMWARE_VERSION, installed.crc,
           installed.length);
  sendLine(board, announce);
}

static void enterUpdate(Board &board, uint64_t nowMs) {
  static uint32_t words[FRAME_MAX_WORDS];
  logFrame(board, nowMs, words, encodeDarkFrame(words));
  char ready[48];
  snprintf(ready, sizeof(ready), "UPDATE READY chunk=%d resident=%d", UPDATE_MAX_CHUNK, RESIDENT_BYTES);
  sendLine(board, ready);
  board.updater.begin(board.staging, nowMs);
  board.updating = true;
}

int main(int argc, char **argv) {
  if (argc != 2 && argc != 3) {
    fprintf(stderr, "usage: %s <frames-file> [pty-master-fd]\n", argv[0]);
    return 2;
  }
  static Board board;
  board.frames = fopen(argv[1], "w");
  if (board.frames == NULL) {
    perror(argv[1]);
    return 1;
  }
  signal(SIGTERM, stopRunning);
  signal(SIGINT, stopRunning);

  board.master = argc == 3 ? atoi(argv[2]) : openBoardPty();
  if (argc == 2) {
    printf("PTY %s\n", ptsname(board.master));
    fflush(stdout);
  }
  std::string framesPath = argv[1];
  size_t slash = framesPath.rfind('/');
  HostStaging staging(slash == std::string::npos ? "." : framesPath.substr(0, slash));
  board.staging = &staging;
  boot(board);

  static uint32_t words[FRAME_MAX_WORDS];
  static char receivedLine[1024];
  size_t receivedLength = 0;

  while (running) {
    struct pollfd waiting = {board.master, POLLIN, 0};
    int ready = poll(&waiting, 1, POLL_MS);
    uint64_t nowMs = monotonicMs() - board.bootMs;
    uint8_t received[256];
    ssize_t count = ready > 0 && (waiting.revents & POLLIN) ? read(board.master, received, sizeof(received)) : 0;
    for (ssize_t i = 0; i < count; i++) {
      if (board.updating) {
        if (board.updater.outcome() == UPDATE_RUNNING && board.updater.receive(received[i], nowMs)) {
          sendLine(board, board.updater.reply());
          fprintf(board.frames, "U %llu %s\n", (unsigned long long) nowMs, board.updater.reply());
        }
      } else {
        if (received[i] == '\n') {
          fprintf(board.frames, "R %llu ", (unsigned long long) nowMs);
          for (size_t j = 0; j < receivedLength; j++) {
            fprintf(board.frames, "%02x", (unsigned char) receivedLine[j]);
          }
          fputc('\n', board.frames);
          receivedLength = 0;
        } else if (receivedLength < sizeof(receivedLine)) {
          receivedLine[receivedLength++] = received[i];
        }
        if (board.renderer.receive((char) received[i], nowMs)) {
          sendLine(board, board.renderer.reply());
          fprintf(board.frames, "A %llu %s\n", (unsigned long long) nowMs, board.renderer.reply());
        }
        if (board.renderer.takeUpdateRequest()) {
          enterUpdate(board, nowMs);
        }
      }
    }
    if (board.updating) {
      UpdateOutcome outcome = board.updater.poll(nowMs);
      if (outcome == UPDATE_COMMITTED) {
        boot(board);
      } else if (outcome == UPDATE_ABORTED) {
        board.updating = false;
        sendLine(board, "UPDATE ABORTED");
      }
    } else {
      if (board.renderer.frameDue(nowMs)) {
        logFrame(board, nowMs, words, board.renderer.encodeFrame(nowMs, words));
      }
      if (nowMs - board.lastStatusMs >= STATUS_FRAME_MS) {
        board.lastStatusMs = nowMs;
        Color status = board.renderer.statusColor(nowMs);
        if (memcmp(&status, &board.shownStatus, sizeof(status)) != 0) {
          fprintf(board.frames, "S %llu %u %u %u\n", (unsigned long long) nowMs, status.red, status.green,
                  status.blue);
          board.shownStatus = status;
        }
      }
    }
    fflush(board.frames);
  }
  fclose(board.frames);
  close(board.master);
  return 0;
}
