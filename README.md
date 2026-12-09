# QNX-PulseGuard (`/dev/pulseguard`)

**Zero-Overhead QNX Neutrino 8.0 Microkernel Resource-Manager Fleet Watchdog for Edge AI & Robotics**

[![License: MIT](https://img.shields.io/badge/License-MIT-emerald.svg)](LICENSE)
[![QNX SDP](https://img.shields.io/badge/QNX_SDP-8.0-blue.svg)](https://www.qnx.com/products/everywhere/)
[![Target](https://img.shields.io/badge/Target-QEMU_x86__64_%7C_Raspberry_Pi_5_aarch64le-orange.svg)](#build--run-on-qnx-80-qemu-or-raspberry-pi-5)

> Built for the **QNX Global Hackathon** (`Developer Tooling & Host Tools` + `Best use of QNX-specific Technologies` + `Best Codelab / Tutorial`).
> Step-by-step developer Codelab: **[`docs/CODELAB_QNX8_RESOURCE_MANAGER.md`](docs/CODELAB_QNX8_RESOURCE_MANAGER.md)**

---

## Why QNX-PulseGuard?

Edge AI inference pipelines, LIDAR fusion nodes, and autonomous robotics controllers frequently rely on user-space polling scripts (`ps`, socket pings, or Python watchdog loops) to detect hung worker processes. User-space polling wastes CPU cycles, introduces non-deterministic recovery jitter, and breaks language portability.

**QNX-PulseGuard** moves worker lease supervision directly into the **QNX Neutrino 8.0 microkernel pathname space** by mounting a native POSIX-accessible device at **`/dev/pulseguard`**:

- **Language-Agnostic Lease Registration (`_IO_WRITE`)**: Any C, C++, Rust, Python, or shell worker renews its deterministic lease with a standard POSIX `write()` — e.g., `echo "HB vision-infer-0 1042 3000" > /dev/pulseguard`. Zero custom client SDKs or shared-memory race conditions.
- **Zero-Polling Kernel Pulse Sweeps (`SIGEV_PULSE_INIT` + `pulse_attach`)**: A `CLOCK_MONOTONIC` kernel timer delivers non-blocking 500ms QNX pulses directly into the resource manager's `dispatch_block()` loop with priority inheritance (`SIGEV_PULSE_PRIO_INHERIT`).
- **Instant JSON Telemetry (`_IO_READ` + `MsgReply`)**: Operators, host tools, or remote SSH probes inspect real-time worker health and failover counts via `cat /dev/pulseguard`.

---

## Evidence of Native QNX 8.0 Technologies Used

| QNX 8.0 Microkernel API / Header | File & Function | Role in QNX-PulseGuard |
| :--- | :--- | :--- |
| `<sys/resmgr.h>` · `resmgr_attach()` | `src/qnx_pulseguard_resmgr.c` (`main`) | Registers `/dev/pulseguard` into the QNX pathname space (`_FTYPE_ANY`). |
| `<sys/iofunc.h>` · `iofunc_func_init()` | `src/qnx_pulseguard_resmgr.c` (`io_read`, `io_write`) | Handles POSIX `open()`, `read()`, and `write()` messages deterministically. |
| `<sys/neutrino.h>` · `MsgReply()` / `resmgr_msgread()` | `src/qnx_pulseguard_resmgr.c` (`io_read`, `io_write`) | Zero-copy synchronous IPC message payload read and JSON telemetry reply. |
| `<sys/dispatch.h>` · `pulse_attach()` & `message_connect()` | `src/qnx_pulseguard_resmgr.c` (`main`, `pulse_sweep_handler`) | Attaches a private side-channel pulse handler to the dispatch loop. |
| `SIGEV_PULSE_INIT` + `CLOCK_MONOTONIC` | `src/qnx_pulseguard_resmgr.c` (`main`) | Fires jitter-free monotonic kernel pulses (`SIGEV_PULSE_PRIO_INHERIT`) every 500ms without busy-waiting. |
| `mkifs` System Buildfile | `qnx8_qemu_pulseguard.build` | Packages `procnto-smp-instr` and `qnx_pulseguard_resmgr` into a bootable QNX 8.0 IFS image. |

---

## Build & Run on QNX 8.0 (QEMU or Raspberry Pi 5)

### Prerequisites
1. Install **QNX SDP 8.0** via **QNX Everywhere** (non-commercial license).
2. Activate the QNX SDP 8.0 environment on your Linux, Windows, or macOS host:
   ```bash
   source ~/qnx800/qnxsdp-env.sh
   ```

### 1. Cross-Compile with `qcc`
For **QEMU `x86_64`**:
```bash
make qnx
# Runs: qcc -Vgcc_ntox86_64 -Wall -Wextra -O2 -o qnx_pulseguard_resmgr src/qnx_pulseguard_resmgr.c
```

For **Raspberry Pi 5 (`aarch64le`)**:
```bash
make qnx-arm64
# Runs: qcc -Vgcc_ntoaarch64le -Wall -Wextra -O2 -o qnx_pulseguard_resmgr_aarch64 src/qnx_pulseguard_resmgr.c
```

### 2. Deploy & Run Inside QNX 8.0 Target (QEMU `x86_64`)
Copy the binary to your running QNX 8.0 QEMU target via `scp` (or build an IFS image with `mkifs qnx8_qemu_pulseguard.build qnx8_pulseguard.ifs`):
```bash
scp qnx_pulseguard_resmgr root@<QNX_QEMU_IP>:/tmp/
ssh root@<QNX_QEMU_IP>
```

On the QNX 8.0 shell:
```sh
# 1. Start the microkernel resource manager
/tmp/qnx_pulseguard_resmgr &
# Output: [QNX-PulseGuard] Native QNX 8.0 Resource Manager online at /dev/pulseguard

# 2. Register two supervised edge workers (3s lease vs 15s lease)
echo "HB vision-infer-0 1042 3000" > /dev/pulseguard
echo "HB lidar-fusion-1 1088 15000" > /dev/pulseguard

# 3. Inspect live JSON telemetry via synchronous MsgReply()
cat /dev/pulseguard

# 4. Simulate a hung vision worker by waiting 4 seconds without heartbeat renewal
sleep 4
# Kernel pulse sweep triggers:
# [QNX-PulseGuard] STALE_LEASE detected on worker=vision-infer-0 pid=1042 elapsed=4012ms -> Autonomous failover triggered

cat /dev/pulseguard
```

### 3. Optional Host POSIX Simulation Self-Test
Before booting QEMU, you can validate the deterministic lease sweep state machine on any POSIX host (`gcc` / `clang`):
```bash
make test
```

---

## Developer Codelab Tutorial
New to QNX 8.0 microkernel programming? Follow our 15-minute hands-on tutorial:
- **[Build Your First Pulse-Driven QNX 8.0 Resource Manager in 15 Minutes](docs/CODELAB_QNX8_RESOURCE_MANAGER.md)**

## License
Released under the [MIT License](LICENSE).
