# QNX-PulseGuard Makefile (QNX SDP 8.0 Target + Host Simulation Self-Test)
QNX_ARCH ?= gcc_ntox86_64
QCC ?= qcc
HOST_CC ?= gcc
CFLAGS := -Wall -Wextra -O2

.PHONY: all qnx qnx-arm64 host-sim test clean

all: qnx

# Build native QNX Neutrino 8.0 Resource Manager for QEMU x86_64
qnx:
	$(QCC) -V$(QNX_ARCH) $(CFLAGS) -o qnx_pulseguard_resmgr src/qnx_pulseguard_resmgr.c

# Build native QNX Neutrino 8.0 Resource Manager for Raspberry Pi 5 / ARM64 (aarch64le)
qnx-arm64:
	$(QCC) -Vgcc_ntoaarch64le $(CFLAGS) -o qnx_pulseguard_resmgr_aarch64 src/qnx_pulseguard_resmgr.c

# Build and run POSIX host self-test simulation (Linux / WSL / macOS)
host-sim:
	$(HOST_CC) $(CFLAGS) -pthread -o pulseguard_host_sim src/qnx_pulseguard_resmgr.c

test: host-sim
	./pulseguard_host_sim

clean:
	rm -f qnx_pulseguard_resmgr qnx_pulseguard_resmgr_aarch64 pulseguard_host_sim
