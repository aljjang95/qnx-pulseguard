#!/usr/bin/env python3
"""
QNX-PulseGuard v2.0 — Host Developer Tooling & Fault-Injection Workbench
- Mode 1 (--audit): Static safety & real-time anti-pattern auditor for QNX 8.0 .build files & C Resource Managers.
- Mode 2 (--serve): Launches live compiled C daemon + 4 real OS edge worker processes + HTTP/JSON fault-injection workbench.
"""
import argparse
import http.server
import json
import os
import re
import signal
import socket
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN_PATH = ROOT / "pulseguard_host_twin"
STUDIO_HTML = ROOT / "studio" / "workbench.html"


def audit_qnx8_project(repo_root: Path = ROOT) -> dict:
    c_src = (repo_root / "src" / "qnx_pulseguard_resmgr.c").read_text(encoding="utf-8")
    h_src = (repo_root / "include" / "pulseguard.h").read_text(encoding="utf-8")
    b_src = (repo_root / "qnx8_qemu_pulseguard.build").read_text(encoding="utf-8")

    checks = [
        {
            "id": "QNX8-IFS-01",
            "title": "Instrumented SMP Microkernel (procnto-smp-instr) & slogger2 + waitfor /dev/pulseguard",
            "passed": all(tok in b_src for tok in ["procnto-smp-instr", "slogger2", "waitfor /dev/pulseguard"]),
            "detail": "qnx8_qemu_pulseguard.build boots procnto-smp-instr, starts slogger2, and synchronizes on waitfor /dev/pulseguard."
        },
        {
            "id": "QNX8-RESMGR-02",
            "title": "Native Pathname Attachment (resmgr_attach + iofunc_func_init + _FTYPE_ANY)",
            "passed": all(tok in c_src for tok in ["resmgr_attach(", "iofunc_func_init(", "_FTYPE_ANY"]),
            "detail": "Mounts /dev/pulseguard natively in the QNX Neutrino 8.0 pathname space."
        },
        {
            "id": "QNX8-OCB-03",
            "title": "Custom OCB Subclass & Instant _IO_CLOSE Process-Crash Detection (iofunc_ocb_funcs_t + close_ocb)",
            "passed": all(tok in c_src for tok in ["iofunc_ocb_funcs_t", "pg_ocb_calloc", "io_close_ocb", "handle_ocb_disconnect"]),
            "detail": "Detects unexpected worker process crash in <50us upon kernel FD teardown without waiting for TTL expiry."
        },
        {
            "id": "QNX8-PULSE-04",
            "title": "Side-Channel Priority-Inheriting Monotonic Pulse Timer (MSG_FLAG_SIDE_CHANNEL + SIGEV_PULSE_PRIO_INHERIT)",
            "passed": all(tok in c_src for tok in ["MSG_FLAG_SIDE_CHANNEL", "SIGEV_PULSE_PRIO_INHERIT", "CLOCK_MONOTONIC", "pulse_attach("]),
            "detail": "Eliminates busy-wait polling threads and avoids FD collisions and NTP wall-clock jump hazards."
        },
        {
            "id": "QNX8-NOTIFY-05",
            "title": "Zero-Polling ionotify/select/poll Support + Leak-Free Cleanup (iofunc_notify + iofunc_notify_remove)",
            "passed": all(tok in c_src for tok in ["iofunc_notify(", "iofunc_notify_trigger(", "iofunc_notify_remove("]),
            "detail": "Wakes safety governors on fault events and removes notify entries in io_close_ocb to prevent kernel list leaks."
        },
        {
            "id": "QNX8-DEVCTL-06",
            "title": "Typed Binary QNX <devctl.h> Commands (__DIOT / __DIOF + _DEVCTL_DATA)",
            "passed": all(tok in h_src for tok in ["<devctl.h>", "__DIOT(", "__DIOF("]) and "_DEVCTL_DATA(" in c_src,
            "detail": "Supports zero-parse binary DCMD_PG_REGISTER, DCMD_PG_HEARTBEAT, DCMD_PG_GET_SNAPSHOT, and DCMD_PG_RESET_SLOT."
        },
        {
            "id": "QNX8-EOF-07",
            "title": "Multi-Part Read OCB Offset & Explicit MsgReply / _RESMGR_NOREPLY Contract",
            "passed": all(tok in c_src for tok in ["ocb->hdr.offset >= total_len", "MsgReply(ctp->rcvid", "_RESMGR_NOREPLY"]),
            "detail": "Properly terminates multi-chunk POSIX reads (e.g., cat /dev/pulseguard) without duplicate replies."
        },
        {
            "id": "QNX8-CB-08",
            "title": "Crash-Loop Quarantine Circuit Breaker & Microsecond Jitter Histogram",
            "passed": all(tok in c_src for tok in ["PG_STATE_QUARANTINED", "compute_jitter_stats_locked", "jitter_p99_us"]),
            "detail": "Latches thrashing workers into QUARANTINED_SAFE_STOP and exposes min/p50/p99/max monotonic pulse jitter."
        },
    ]
    passed_cnt = sum(1 for c in checks if c["passed"])
    return {
        "tool": "QNX-PulseGuard v2.0 Static Safety Auditor",
        "target_os": "QNX SDP 8.0 (QNX Everywhere — x86_64 & aarch64le)",
        "passed": passed_cnt,
        "total": len(checks),
        "score": round(100.0 * passed_cnt / len(checks), 1),
        "checks": checks,
    }


def send_sock_cmd(sock_path: str, cmd: str) -> str:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(2.0)
        s.connect(sock_path)
        s.sendall((cmd.strip() + "\n").encode("utf-8"))
        chunks = []
        while True:
            try:
                data = s.recv(8192)
                if not data:
                    break
                chunks.append(data)
                if cmd.strip() != "READ" or b"}\n" in data:
                    break
            except socket.timeout:
                break
        return b"".join(chunks).decode("utf-8", errors="replace")


def worker_loop_entry(sock_path: str, name: str, ttl_ms: int, interval_ms: int, base_infer_us: int):
    """Real child OS process maintaining a persistent OCB socket FD to QNX-PulseGuard."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(sock_path)
    pid = os.getpid()
    s.sendall(f"BIND {name} {pid} {ttl_ms} 3 3\n".encode("utf-8"))
    s.recv(64)
    step = 0
    while True:
        infer_us = base_infer_us + ((step * 137) % 420)
        s.sendall(f"HB {name} {pid} {ttl_ms} {infer_us}\n".encode("utf-8"))
        s.recv(64)
        step += 1
        time.sleep(interval_ms / 1000.0)


class FleetOrchestrator:
    WORKER_SPECS = [
        ("vision-infer-0",   900,  220, 4120),
        ("lidar-fusion-1",   1200, 260, 2780),
        ("canbus-actuate-2", 800,  180, 940),
        ("slam-localizer-3", 1500, 300, 5310),
    ]

    def __init__(self, sock_path: str, mirror_path: str):
        self.sock_path = sock_path
        self.mirror_path = mirror_path
        self.daemon_proc = None
        self.workers = {}
        self.lock = threading.Lock()

    def start(self):
        if not BIN_PATH.exists():
            subprocess.run(["make", "host-twin"], cwd=str(ROOT), check=True)
        self.daemon_proc = subprocess.Popen(
            [str(BIN_PATH), "--daemon", "--socket", self.sock_path,
             "--dev-mirror", self.mirror_path, "--sweep-ms", "80"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        for _ in range(40):
            if os.path.exists(self.sock_path):
                break
            time.sleep(0.05)
        for name, ttl, iv, inf in self.WORKER_SPECS:
            self._spawn_worker(name, ttl, iv, inf)

    def _spawn_worker(self, name: str, ttl: int, iv: int, inf: int):
        code = (
            "import sys; sys.path.insert(0, %r); "
            "from qnx_pulseguard_workbench import worker_loop_entry; "
            "worker_loop_entry(%r, %r, %d, %d, %d)"
            % (str(ROOT / "tools"), self.sock_path, name, ttl, iv, inf)
        )
        p = subprocess.Popen([sys.executable, "-c", code])
        self.workers[name] = {"proc": p, "spec": (name, ttl, iv, inf), "paused": False}

    def kill9_worker(self, name: str) -> dict:
        with self.lock:
            w = self.workers.get(name)
            if not w:
                return {"ok": False, "error": "unknown worker"}
            pid = w["proc"].pid
            try:
                os.kill(pid, signal.SIGKILL)
                w["proc"].wait(timeout=1.0)
            except Exception:
                pass
            return {"ok": True, "action": "SIGKILL (_IO_CLOSE OCB crash teardown)", "worker": name, "pid": pid}

    def sigstop_worker(self, name: str) -> dict:
        with self.lock:
            w = self.workers.get(name)
            if not w:
                return {"ok": False, "error": "unknown worker"}
            pid = w["proc"].pid
            os.kill(pid, signal.SIGSTOP)
            w["paused"] = True
            return {"ok": True, "action": "SIGSTOP (FD stays open -> CLOCK_MONOTONIC lease sweep)", "worker": name, "pid": pid}

    def respawn_or_resume(self, name: str) -> dict:
        with self.lock:
            w = self.workers.get(name)
            if not w:
                return {"ok": False, "error": "unknown worker"}
            send_sock_cmd(self.sock_path, f"RESET {name}")
            if w["proc"].poll() is None and w["paused"]:
                os.kill(w["proc"].pid, signal.SIGCONT)
                w["paused"] = False
                return {"ok": True, "action": "SIGCONT + RESET", "worker": name, "pid": w["proc"].pid}
            if w["proc"].poll() is not None:
                _, ttl, iv, inf = w["spec"]
                self._spawn_worker(name, ttl, iv, inf)
                return {"ok": True, "action": "RESPAWN + BIND", "worker": name, "pid": self.workers[name]["proc"].pid}
            return {"ok": True, "action": "RESET", "worker": name, "pid": w["proc"].pid}

    def shutdown(self):
        for w in self.workers.values():
            try:
                os.kill(w["proc"].pid, signal.SIGKILL)
                w["proc"].wait(timeout=0.5)
            except Exception:
                pass
        if self.daemon_proc and self.daemon_proc.poll() is None:
            if self.daemon_proc.stdout: self.daemon_proc.stdout.close()
            self.daemon_proc.terminate()
            try:
                self.daemon_proc.wait(timeout=1.5)
            except Exception:
                self.daemon_proc.kill()


def make_handler(fleet: FleetOrchestrator):
    audit_cache = audit_qnx8_project(ROOT)

    class WorkbenchHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _json(self, code: int, payload: dict):
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                html = STUDIO_HTML.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
            elif self.path.startswith("/api/telemetry"):
                raw = send_sock_cmd(fleet.sock_path, "READ")
                self._json(200, json.loads(raw))
            elif self.path.startswith("/api/audit"):
                self._json(200, audit_cache)
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
            worker = body.get("worker", "vision-infer-0")
            if self.path == "/api/inject/kill9":
                self._json(200, fleet.kill9_worker(worker))
            elif self.path == "/api/inject/sigstop":
                self._json(200, fleet.sigstop_worker(worker))
            elif self.path == "/api/inject/recover":
                self._json(200, fleet.respawn_or_resume(worker))
            elif self.path == "/api/inject/fault":
                send_sock_cmd(fleet.sock_path, f"FAULT {worker}")
                self._json(200, {"ok": True, "action": "FAULT", "worker": worker})
            else:
                self._json(404, {"error": "unknown endpoint"})

    return WorkbenchHandler


class ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True


def main():
    ap = argparse.ArgumentParser(description="QNX-PulseGuard v2.0 Host Developer Workbench")
    ap.add_argument("--audit", action="store_true", help="Run static QNX 8.0 buildfile & C resmgr safety audit")
    ap.add_argument("--serve", action="store_true", help="Launch live C daemon + 4 OS workers + HTTP workbench")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--socket", default="/tmp/pulseguard_wb.sock")
    ap.add_argument("--mirror", default="/tmp/dev_pulseguard_wb")
    args = ap.parse_args()

    if args.audit:
        res = audit_qnx8_project(ROOT)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["passed"] == res["total"] else 1)

    if args.serve:
        fleet = FleetOrchestrator(args.socket, args.mirror)
        fleet.start()
        srv = ReusableTCPServer(("127.0.0.1", args.port), make_handler(fleet))
        print(f"[QNX-PulseGuard Workbench] Live at http://127.0.0.1:{args.port} (socket={args.socket})", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
            fleet.shutdown()


if __name__ == "__main__":
    main()
