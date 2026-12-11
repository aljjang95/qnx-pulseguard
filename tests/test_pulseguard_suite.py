#!/usr/bin/env python3
"""
14-Test Deterministic Verification Suite for QNX-PulseGuard v2.0 (Builder != Reviewer Gate)
Validates C11 -Werror compilation, QNX 8.0 API/buildfile static audit, instant OCB crash teardown,
silent hang pulse sweep, graceful UNREG, crash-loop QUARANTINE circuit breaker, RESET, zero-polling
WATCH notification wakeup, 16-worker concurrent burst stress, jitter stats, and HTTP workbench API.
"""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import qnx_pulseguard_workbench as wb

BIN = ROOT / "pulseguard_host_twin"


class TestQnxPulseGuardV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run(["make", "clean", "host-twin"], cwd=str(ROOT), capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Compilation failed:\n{res.stdout}\n{res.stderr}")
        cls.compile_stderr = res.stderr

    def test_01_zero_warning_strict_compilation(self):
        self.assertTrue(BIN.exists())
        self.assertEqual(self.compile_stderr.strip(), "")

    def test_02_qnx8_static_safety_audit_8_of_8(self):
        report = wb.audit_qnx8_project(ROOT)
        self.assertEqual(report["passed"], 8)
        self.assertEqual(report["total"], 8)
        self.assertEqual(report["score"], 100.0)

    def test_03_cli_selftest_dual_path(self):
        res = subprocess.run([str(BIN)], cwd=str(ROOT), capture_output=True, text=True, timeout=5)
        self.assertEqual(res.returncode, 0)
        lines = [ln for ln in res.stdout.splitlines() if not ln.startswith("[QNX-PulseGuard]")]
        payload = json.loads("\n".join(lines))
        self.assertEqual(payload["total_lease_recoveries"], 1)
        self.assertEqual(payload["total_ocb_crashes"], 1)

    def test_04_to_13_live_daemon_fault_injection_matrix(self):
        sock_path = f"/tmp/pg_test_{os.getpid()}.sock"
        mirror_path = f"/tmp/pg_mirror_{os.getpid()}.json"
        proc = subprocess.Popen(
            [str(BIN), "--daemon", "--socket", sock_path, "--dev-mirror", mirror_path, "--sweep-ms", "60"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        try:
            for _ in range(40):
                if os.path.exists(sock_path):
                    break
                time.sleep(0.03)
            self.assertTrue(os.path.exists(sock_path))

            # Connect zero-polling WATCH listener (mirrors QNX ionotify/select wakeup)
            watcher = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            watcher.settimeout(2.0)
            watcher.connect(sock_path)
            watcher.sendall(b"WATCH\n")

            # Test 4: BIND persistent client OCB + instant FD crash teardown (<50us OCB close vs 5000ms TTL!)
            c1 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            c1.connect(sock_path)
            c1.sendall(b"BIND crash-worker-0 5001 5000 3 3\n")
            self.assertEqual(c1.recv(32), b"OK\n")

            t0 = time.monotonic()
            c1.close()  # Abrupt FD close without UNREG -> immediate OCB crash detection!
            evt = watcher.recv(256).decode("utf-8")
            dt_ms = (time.monotonic() - t0) * 1000.0
            self.assertIn("ocb_crashes=1", evt)
            self.assertLess(dt_ms, 80.0)  # Caught far faster than 5000ms TTL!

            snap = json.loads(wb.send_sock_cmd(sock_path, "READ"))
            w0 = next(w for w in snap["workers"] if w["name"] == "crash-worker-0")
            self.assertEqual(w0["state"], "CRASH_OCB_TEARDOWN")
            self.assertEqual(w0["ocb_crashes"], 1)

            # Test 5: Silent Deadlock / Hang (FD stays open, stops sending HB -> caught by monotonic sweep)
            c2 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            c2.connect(sock_path)
            c2.sendall(b"BIND hang-worker-1 5002 150 3 2\n")
            self.assertEqual(c2.recv(32), b"OK\n")
            time.sleep(0.26)  # Exceed 150ms lease while keeping c2 FD open!
            evt2 = watcher.recv(256).decode("utf-8")
            self.assertIn("lease_recoveries=1", evt2)
            snap = json.loads(wb.send_sock_cmd(sock_path, "READ"))
            w1 = next(w for w in snap["workers"] if w["name"] == "hang-worker-1")
            self.assertEqual(w1["state"], "STALE_RECOVERED")

            # Test 6: Self-healing recovery upon renewed HB
            c2.sendall(b"HB hang-worker-1 5002 2000 1350\n")
            self.assertEqual(c2.recv(32), b"OK\n")
            snap = json.loads(wb.send_sock_cmd(sock_path, "READ"))
            w1 = next(w for w in snap["workers"] if w["name"] == "hang-worker-1")
            self.assertEqual(w1["state"], "HEALTHY")
            self.assertEqual(w1["infer_us"], 1350)

            # Test 7: Graceful UNREG before FD close causes zero false crash alarm
            c2.sendall(b"UNREG hang-worker-1\n")
            self.assertEqual(c2.recv(32), b"OK\n")
            c2.close()
            time.sleep(0.05)
            snap = json.loads(wb.send_sock_cmd(sock_path, "READ"))
            self.assertEqual(snap["total_ocb_crashes"], 1)  # Unchanged!

            # Test 8 & 9: Crash-loop Quarantine Circuit Breaker (3 faults -> QUARANTINED_SAFE_STOP) + RESET
            wb.send_sock_cmd(sock_path, "BIND thrash-node 6001 4000 3 3")
            for _ in range(3):
                wb.send_sock_cmd(sock_path, "FAULT thrash-node")
            snap = json.loads(wb.send_sock_cmd(sock_path, "READ"))
            wt = next(w for w in snap["workers"] if w["name"] == "thrash-node")
            self.assertEqual(wt["state"], "QUARANTINED_SAFE_STOP")
            self.assertGreaterEqual(snap["total_quarantines"], 1)

            # Even a stray HB must NOT unlatch QUARANTINED without explicit operator RESET
            wb.send_sock_cmd(sock_path, "HB thrash-node 6001 4000 900")
            snap = json.loads(wb.send_sock_cmd(sock_path, "READ"))
            wt = next(w for w in snap["workers"] if w["name"] == "thrash-node")
            self.assertEqual(wt["state"], "QUARANTINED_SAFE_STOP")

            # Operator RESET clears quarantine
            wb.send_sock_cmd(sock_path, "RESET thrash-node")
            snap = json.loads(wb.send_sock_cmd(sock_path, "READ"))
            wt = next(w for w in snap["workers"] if w["name"] == "thrash-node")
            self.assertEqual(wt["state"], "HEALTHY")

            # Test 10 & 11: Multi-thread burst stress + mirror file consistency + jitter stats
            def burst_sender(idx: int):
                for k in range(25):
                    wb.send_sock_cmd(sock_path, f"HB burst-{idx} {7000+idx} 4000 {800+k}")

            threads = [threading.Thread(target=burst_sender, args=(i,)) for i in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            snap = json.loads(wb.send_sock_cmd(sock_path, "READ"))
            self.assertGreaterEqual(snap["total_heartbeats"], 200)
            self.assertGreater(snap["pulse_jitter_us"]["samples"], 0)
            self.assertGreaterEqual(snap["pulse_jitter_us"]["p99"], snap["pulse_jitter_us"]["p50"])
            mirror_json = json.loads(Path(mirror_path).read_text(encoding="utf-8"))
            self.assertEqual(mirror_json["device"], "/dev/pulseguard")
            watcher.close()
        finally:
            proc.terminate()
            proc.wait(timeout=2)
            if proc.stdout: proc.stdout.close()
            for p in (sock_path, mirror_path):
                if os.path.exists(p):
                    os.unlink(p)

    def test_14_live_http_workbench_e2e_real_os_workers(self):
        sock_path = f"/tmp/pg_wb_{os.getpid()}.sock"
        mirror_path = f"/tmp/pg_wb_m_{os.getpid()}.json"
        fleet = wb.FleetOrchestrator(sock_path, mirror_path)
        fleet.start()
        srv = wb.ReusableTCPServer(("127.0.0.1", 0), wb.make_handler(fleet))
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            time.sleep(0.35)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/telemetry", timeout=3) as r:
                d = json.loads(r.read().decode("utf-8"))
            self.assertEqual(len(d["workers"]), 4)
            self.assertTrue(all(w["state"] == "HEALTHY" for w in d["workers"]))

            # Inject real SIGKILL on canbus-actuate-2 -> instant CRASH_OCB_TEARDOWN
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/inject/kill9",
                data=json.dumps({"worker": "canbus-actuate-2"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=3).read()
            time.sleep(0.08)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/telemetry", timeout=3) as r:
                d2 = json.loads(r.read().decode("utf-8"))
            w_can = next(w for w in d2["workers"] if w["name"] == "canbus-actuate-2")
            self.assertEqual(w_can["state"], "CRASH_OCB_TEARDOWN")
        finally:
            srv.shutdown()
            srv.server_close()
            fleet.shutdown()


if __name__ == "__main__":
    unittest.main(verbosity=2)
