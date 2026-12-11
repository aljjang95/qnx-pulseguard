# QNX-PulseGuard v2.0 (`/dev/pulseguard`)

**Dual-Path QNX Neutrino 8.0 Microkernel Resource-Manager Watchdog & Host Fault-Injection Workbench**

[![License: MIT](https://img.shields.io/badge/License-MIT-emerald.svg)](LICENSE)
[![QNX SDP](https://img.shields.io/badge/QNX_SDP-8.0-blue.svg)](https://www.qnx.com/products/everywhere/)
[![Target](https://img.shields.io/badge/Target-QNX_8.0_QEMU_x86__64_%7C_Raspberry_Pi_5_aarch64le_%7C_Host_Workbench-orange.svg)](#build--run-instructions)
[![Tests](https://img.shields.io/badge/Verification-14%2F14_Deterministic_PASS-brightgreen.svg)](tests/test_pulseguard_suite.py)

Built for the **QNX Global Hackathon** (**Primary Category**: `Developer Tooling & Host Tools` | **Bonus Tracks**: `Best use of QNX-specific Technologies` + `Best Codelab / Tutorial`).
- 15-Minute Hands-On Codelab: [`docs/CODELAB_QNX8_RESOURCE_MANAGER.md`](docs/CODELAB_QNX8_RESOURCE_MANAGER.md)

## Why Dual-Path Microkernel Supervision?

Conventional user-space watchdog scripts (`ps`, socket heartbeats, or Python polling loops) waste CPU cycles and suffer from a fundamental trade-off: **short timeouts cause false restarts under burst load, while multi-second timeouts leave a crashed actuator or ADAS worker undetected for seconds**.

**QNX-PulseGuard v2.0** solves both failure modes inside the **QNX Neutrino 8.0 microkernel pathname space (`/dev/pulseguard`)** paired with a **Host Static Safety Auditor & Live Fault-Injection Workbench**:

1. **Path A — Instant Process-Crash Teardown (`< 50 µs` via Custom OCB & `_IO_CLOSE`)**:
   - Subclasses `iofunc_ocb_t` (`pulseguard_ocb_t` via `iofunc_ocb_funcs_t` and `g_io_funcs.close_ocb`).
   - When a supervised C, C++, Rust, or Python worker crashes (`SIGSEGV` / `SIGKILL`), `procnto-smp-instr` immediately closes its file descriptor and invokes `io_close_ocb()`. If the worker did not issue `UNREG`, `/dev/pulseguard` transitions the slot to `CRASH_OCB_TEARDOWN` in microseconds—**zero wait for lease TTL expiry**.
2. **Path B — Zero-Polling Silent-Deadlock Sweep (`CLOCK_MONOTONIC` + `SIGEV_PULSE_PRIO_INHERIT`)**:
   - When a worker stays alive (FD remains open) but deadlocks on a mutex or stalls on DMA/NPU I/O, a kernel `CLOCK_MONOTONIC` timer fires priority-inheriting QNX pulses via `MSG_FLAG_SIDE_CHANNEL` directly into `dispatch_block()`, transitioning expired slots to `STALE_RECOVERED` while computing a live microsecond timer jitter histogram (`min / p50 / p99 / max µs`).
3. **Crash-Loop Quarantine Circuit Breaker (`QUARANTINED_SAFE_STOP`)**:
   - Workers exceeding their `max_restarts` fault budget automatically latch into `QUARANTINED_SAFE_STOP` (ignoring stray heartbeats until explicit operator `RESET` or `DCMD_PG_RESET_SLOT`), preventing infinite restart storms on safety-critical buses.
4. **Zero-CPU Event Notification (`iofunc_notify` + `select()` / `poll()` / `ionotify()`) & Typed `<devctl.h>`**:
   - Safety governors block at `0.0%` CPU and wake immediately on `_NOTIFY_COND_INPUT | _NOTIFY_COND_OBAND` upon any worker fault, with `iofunc_notify_remove()` in `io_close_ocb()` preventing kernel notify-list leaks.
   - Supports both typed binary `<devctl.h>` commands (`DCMD_PG_REGISTER`, `DCMD_PG_HEARTBEAT`, `DCMD_PG_GET_SNAPSHOT`, `DCMD_PG_RESET_SLOT`) and language-agnostic POSIX `write()` / `read()` JSON telemetry.
5. **Host Developer Tooling (`tools/qnx_pulseguard_workbench.py` + `studio/workbench.html`)**:
   - **QNX 8.0 Static Safety Auditor (`--audit`)**: Audits `mkifs` `.build` files and C resource managers across 8 QNX 8.0 real-time safety invariants (`8/8 PASS`).
   - **Live Host Twin & Fault-Injection Workbench (`--serve`)**: Compiles the exact same C11 codebase on Linux/macOS/WSL2 (`gcc -std=c11 -Wall -Wextra -Werror -O2`), spawns 4 real OS edge workers (`vision-infer-0`, `lidar-fusion-1`, `canbus-actuate-2`, `slam-localizer-3`), and lets engineers inject live `kill -9`, `SIGSTOP`, and crash-loop faults in real time before flashing QNX 8.0 QEMU or Raspberry Pi 5 hardware.

## Evidence of Native QNX 8.0 Technologies

| QNX SDP 8.0 Primitive / Header | File & Function | Engineering Purpose |
| :--- | :--- | :--- |
| `<sys/resmgr.h>` · `resmgr_attach()` | `src/qnx_pulseguard_resmgr.c` (`main`) | Mounts `/dev/pulseguard` (`_FTYPE_ANY`) in the QNX 8.0 pathname space. |
| `<sys/iofunc.h>` · `iofunc_ocb_funcs_t` | `pg_ocb_calloc`, `pg_ocb_free`, `io_close_ocb` | Custom per-FD OCB detecting unexpected worker process crash in `<50 µs` on `_IO_CLOSE`. |
| `<sys/iofunc.h>` · `iofunc_notify()` | `io_notify`, `trigger_fault_notify_locked`, `io_close_ocb` | Zero-polling `select()`/`poll()`/`ionotify()` wakeup + leak-free `iofunc_notify_remove()`. |
| `<devctl.h>` · `__DIOT` / `__DIOF` | `include/pulseguard.h`, `io_devctl` | Typed binary `_IO_DEVCTL` commands via `_DEVCTL_DATA(msg->i)`. |
| `<sys/dispatch.h>` · `pulse_attach()` | `main`, `pulse_sweep_handler` | Private `MSG_FLAG_SIDE_CHANNEL` pulse handler inside `dispatch_block()`. |
| `SIGEV_PULSE_INIT` + `CLOCK_MONOTONIC` | `main` | Non-blocking `SIGEV_PULSE_PRIO_INHERIT` kernel timer sweeps + microsecond jitter ring. |
| `<sys/slog.h>` · `slogf()` + `slogger2` | `append_audit_locked`, `qnx8_qemu_pulseguard.build` | Writes deterministic fault & quarantine records to QNX system logger and ring buffer. |
| `mkifs` Bootable IFS Buildfile | `qnx8_qemu_pulseguard.build` | Packages `procnto-smp-instr`, `slogger2`, and `/proc/boot/qnx_pulseguard_resmgr`. |

## Build & Run Instructions

### A. Host Developer Workbench & 14-Test Verification Suite (Linux / WSL2 / macOS)
```bash
git clone https://github.com/aljjang95/qnx-pulseguard.git
cd qnx-pulseguard

# 1. Run QNX SDP 8.0 static buildfile & C safety gate (8/8 checks)
make audit

# 2. Compile C11 Host Twin (-Werror, 0 warnings) & run 14/14 multi-process fault-injection tests
make test

# 3. Launch live Interactive Host Fault-Injection Workbench on http://127.0.0.1:8765
python3 tools/qnx_pulseguard_workbench.py --serve --port 8765
```

### B. QNX SDP 8.0 Cross-Compilation & Target Execution (QEMU `x86_64` or Raspberry Pi 5 `aarch64le`)
```bash
source ~/qnx800/qnxsdp-env.sh

# Cross-compile for QNX 8.0 QEMU x86_64 (or `make qnx-arm64` for Raspberry Pi 5 aarch64le)
make qnx

# Optional: Build bootable QNX 8.0 IFS image
mkifs qnx8_qemu_pulseguard.build qnx8_pulseguard.ifs

# On QNX 8.0 target shell:
/proc/boot/qnx_pulseguard_resmgr --sweep-ms 100 &
echo "BIND vision-infer-0 1042 3000 3 3" > /dev/pulseguard
echo "HB lidar-fusion-1 1088 15000 2450" > /dev/pulseguard
cat /dev/pulseguard
```

## License
Released under the [MIT License](LICENSE).
