# PhantomMask Portable ISO C11 Library Makefile
# Supports x86_64, ARM64, RISC-V on Linux, macOS, and Windows (MinGW)

CC      ?= cc
CFLAGS  := -std=c11 -O2 -Wall -Wextra -Werror
LDFLAGS := -lm

ifeq ($(OS),Windows_NT)
  EXT_DLL := .dll
  SHARED_FLAGS := -DPM_BUILD_DLL -shared
else
  UNAME_S := $(shell uname -s)
  ifeq ($(UNAME_S),Darwin)
    EXT_DLL := .dylib
    SHARED_FLAGS := -fPIC -dynamiclib
  else
    EXT_DLL := .so
    SHARED_FLAGS := -fPIC -shared
  endif
endif

BUILD := build

.PHONY: all clean test

all: $(BUILD)/phantom_mask$(EXT_DLL) $(BUILD)/libphantom_mask.a

$(BUILD):
	mkdir -p $(BUILD)

$(BUILD)/phantom_mask$(EXT_DLL): core/phantom_mask.c core/phantom_mask.h core/phantom_mask_fonts.h | $(BUILD)
	$(CC) $(CFLAGS) $(SHARED_FLAGS) core/phantom_mask.c -o $@ $(LDFLAGS)

$(BUILD)/libphantom_mask.a: core/phantom_mask.c core/phantom_mask.h core/phantom_mask_fonts.h | $(BUILD)
	$(CC) $(CFLAGS) -fPIC -c core/phantom_mask.c -o $(BUILD)/phantom_mask.o
	ar rcs $@ $(BUILD)/phantom_mask.o

test: all
	python3 tests/test_security_and_perf.py

clean:
	rm -rf $(BUILD)
