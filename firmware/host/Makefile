# Host (PC) build of the firmware's renderer core, for the simulator and the tests.
#   make            -> build/lights_host (pty board) and build/librenderer.so (ctypes)

CORE_DIR := ../lights_firmware
BUILD_DIR := build
CXXFLAGS := -std=c++17 -O2 -Wall -Wextra -Werror -I$(CORE_DIR)

all: $(BUILD_DIR)/lights_host $(BUILD_DIR)/librenderer.so

CORE_SOURCES := $(CORE_DIR)/renderer.cpp $(CORE_DIR)/updater.cpp
CORE_HEADERS := $(CORE_DIR)/renderer.h $(CORE_DIR)/updater.h host_staging.h

$(BUILD_DIR)/lights_host: host_main.cpp $(CORE_SOURCES) $(CORE_HEADERS) | $(BUILD_DIR)
	$(CXX) $(CXXFLAGS) -o $@ host_main.cpp $(CORE_SOURCES)

$(BUILD_DIR)/librenderer.so: renderer_capi.cpp $(CORE_SOURCES) $(CORE_HEADERS) | $(BUILD_DIR)
	$(CXX) $(CXXFLAGS) -fPIC -shared -o $@ renderer_capi.cpp $(CORE_SOURCES)

$(BUILD_DIR):
	mkdir -p $@

clean:
	rm -rf $(BUILD_DIR)

.PHONY: all clean
