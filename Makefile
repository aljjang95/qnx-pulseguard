# QNX-PulseGuard v2.0 Makefile (QNX SDP 8.0 Target + Host Twin Daemon & 14-Test Suite)
QNX_ARCH ?= gcc_ntox86_64
QCC ?= qcc
HOST_CC ?= gcc
CFLAGS := -std=c11 -Wall -Wextra -Werror -O2 -Iinclude

.PHONY: all qnx qnx-arm64 host-twin test audit clean

all: qnx

# Build native QNX Neutrino 8.0 Resource Manager for QEMU x86_64
qnx:
	$(QCC) -V$(QNX_ARCH) $(CFLAGS) -o qnx_pulseguard_resmgr src/qnx_pulseguard_resmgr.c

# Build native QNX Neutrino 8.0 Resource Manager for Raspberry Pi 5 / ARM64 (aarch64le)
qnx-arm64:
	$(QCC) -Vgcc_ntoaarch64le $(CFLAGS) -o qnx_pulseguard_resmgr_aarch64 src/qnx_pulseguard_resmgr.c

# Build deterministic POSIX Host Twin Daemon (Linux / WSL2 / macOS)
host-twin:
	$(HOST_CC) $(CFLAGS) -pthread -o pulseguard_host_twin src/qnx_pulseguard_resmgr.c

audit:
	python3 tools/qnx_pulseguard_workbench.py --audit

test: host-twin
	python3 tests/test_pulseguard_suite.py

clean:
	rm -f qnx_pulseguard_resmgr qnx_pulseguard_resmgr_aarch64 pulseguard_host_twin
