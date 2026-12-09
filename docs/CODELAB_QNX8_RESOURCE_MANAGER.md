# Codelab: Build Your First Pulse-Driven QNX 8.0 Resource Manager in 15 Minutes

**Level**: Intermediate C / Embedded Systems  
**Duration**: 15 Minutes  
**Target OS**: QNX Software Development Platform (SDP) 8.0 (QNX Everywhere) on QEMU `x86_64` or Raspberry Pi 5 (`aarch64le`)  

---

## 1. What You Will Learn
In monolithic operating systems, writing a device driver that exposes `/dev/mydevice` requires kernel-mode code where a single null-pointer bug crashes the entire machine.

In **QNX Neutrino 8.0**, **Resource Managers** run as ordinary, memory-protected user-space processes while registering pathnames directly in the microkernel namespace. When a client calls `open("/dev/pulseguard")`, `write()`, or `read()`, the QNX microkernel routes synchronous IPC messages (`MsgSend` -> `MsgReceive` -> `MsgReply`) straight to your process.

By the end of this 15-minute Codelab, you will build, compile, and test **QNX-PulseGuard** (`/dev/pulseguard`), combining three signature QNX 8.0 primitives:
1. **Pathname Namespace Registration (`resmgr_attach`)**
2. **Synchronous Zero-Copy IPC (`resmgr_msgread` & `MsgReply`)**
3. **Non-Blocking Kernel Timer Pulses (`SIGEV_PULSE_INIT` + `pulse_attach` + `CLOCK_MONOTONIC`)**

---

## 2. Step 1 — Set Up QNX SDP 8.0 Environment (2 mins)

After installing QNX SDP 8.0 via QNX Everywhere, source the environment script so `qcc` and QNX 8.0 system headers (`<sys/neutrino.h>`, `<sys/resmgr.h>`, `<sys/dispatch.h>`) are active:

```bash
source ~/qnx800/qnxsdp-env.sh
which qcc
```

Clone the repository:
```bash
git clone https://github.com/aljjang95/qnx-pulseguard.git
cd qnx-pulseguard
```

---

## 3. Step 2 — Register `/dev/pulseguard` with `resmgr_attach` (4 mins)

Open `src/qnx_pulseguard_resmgr.c` and inspect how QNX 8.0 initializes default POSIX I/O handlers and overrides only `read` and `write`:

```c
dispatch_t *dpp = dispatch_create_channel(-1, DISPATCH_FLAG_NOLOCK);

iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &g_connect_funcs,
                 _RESMGR_IO_NFUNCS, &g_io_funcs);
g_io_funcs.read = io_read;
g_io_funcs.write = io_write;
iofunc_attr_init(&g_attr, S_IFNAM | 0666, 0, 0);

int id = resmgr_attach(dpp, &rattr, "/dev/pulseguard", _FTYPE_ANY, 0,
                       &g_connect_funcs, &g_io_funcs, &g_attr);
```

**Why this matters**: By calling `iofunc_func_init()`, QNX automatically handles POSIX permissions, `stat()`, `close()`, and Open Control Block (`ocb`) lifecycle for you. You only write the business logic for `_IO_READ` and `_IO_WRITE`.

---

## 4. Step 3 — Handle Client `read()` and `write()` via Synchronous IPC (4 mins)

When any application writes `HB vision-infer-0 1042 3000` to `/dev/pulseguard`, QNX invokes `io_write()`:

```c
size_t copy_len = nbytes < (sizeof(payload) - 1) ? nbytes : (sizeof(payload) - 1);
resmgr_msgread(ctp, payload, copy_len, sizeof(msg->i));
payload[copy_len] = '\0';
```

Notice `sizeof(msg->i)` as the offset: in QNX IPC, the message buffer begins with the `io_write_t` header (`msg->i`), followed immediately by the client's payload bytes.

When an operator runs `cat /dev/pulseguard`, `io_read()` formats live JSON telemetry, replies directly to the blocked client via `MsgReply(ctp->rcvid, nbytes, json + ocb->offset, nbytes)`, advances `ocb->offset`, and returns `_RESMGR_NOREPLY` (since we already replied explicitly!). When `cat` performs its second `read()` to check for EOF, `ocb->offset >= total_len` returns `0` bytes cleanly.

---

## 5. Step 4 — Eliminate Polling Loops with QNX Pulses (3 mins)

Instead of spawning a polling thread with `usleep()`, QNX lets a kernel timer inject a lightweight 4-byte code + value **Pulse** into the exact same `dispatch_block()` loop that processes client I/O:

```c
int pulse_code = pulse_attach(dpp, MSG_FLAG_ALLOC_PULSE, 0, pulse_sweep_handler, NULL);
int coid = message_connect(dpp, MSG_FLAG_SIDE_CHANNEL);

struct sigevent ev;
SIGEV_PULSE_INIT(&ev, coid, SIGEV_PULSE_PRIO_INHERIT, pulse_code, 0);

timer_t tid;
timer_create(CLOCK_MONOTONIC, &ev, &tid);
```

- `MSG_FLAG_SIDE_CHANNEL` ensures the self-connection FD does not collide with normal POSIX file descriptors (`0..OPEN_MAX`).
- `CLOCK_MONOTONIC` guarantees wall-clock NTP jumps never trigger false watchdog failovers.
- `SIGEV_PULSE_PRIO_INHERIT` preserves real-time scheduling priority discipline.

---

## 6. Step 5 — Compile & Test Live on QNX 8.0 QEMU (2 mins)

Compile for QNX 8.0 `x86_64`:
```bash
qcc -Vgcc_ntox86_64 -Wall -Wextra -O2 -o qnx_pulseguard_resmgr src/qnx_pulseguard_resmgr.c
```

Transfer `qnx_pulseguard_resmgr` to your QNX 8.0 QEMU VM and run:
```sh
./qnx_pulseguard_resmgr &
echo "HB lidar-node 2048 2500" > /dev/pulseguard
cat /dev/pulseguard
sleep 3
cat /dev/pulseguard
```

Within 3 seconds, the monotonic kernel pulse sweeps the expired lease and transitions `lidar-node` from `"HEALTHY"` to `"STALE_RECOVERED"` with zero CPU busy-waiting!

---

## 7. Next Steps & Production Extensions
- **Restart Supervision**: Pair `sweep_stale_leases()` with QNX `posix_spawn()` or `ham` (High Availability Manager) notifications.
- **Multi-Node Qnet / Socket Telemetry**: Expose `/dev/pulseguard` JSON directly to an HTTP dashboard or autonomous fleet orchestrator.
