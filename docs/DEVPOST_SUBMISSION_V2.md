# Devpost Submission Update Payload — QNX-PulseGuard v2.0 (`Submission #1343037`)

## 1. Reply to Katie Schultz (`https://qnx.devpost.com/submissions/1343037-qnx-pulseguard-microkernel-resource-manager-watchdog/messages`)
Hi Katie,

Thank you very much for reviewing our submission early and flagging the demo video requirement! We have completely replaced the static slide video with real-time live execution footage (< 1 minute, 1080p30, publicly visible on YouTube with zero third-party trademarks or copyrighted music) showing QNX-PulseGuard v2.0 compiling with zero warnings, running our QNX SDP 8.0 Static Safety Auditor (`8/8 PASS`), streaming live 10Hz telemetry from 4 real OS edge/robotics worker processes (`vision-infer-0`, `lidar-fusion-1`, `canbus-actuate-2`, `slam-localizer-3`), and handling live `kill -9` instant OCB crash teardown, `SIGSTOP` monotonic pulse deadlock detection, and 3-strike `QUARANTINED_SAFE_STOP` circuit-breaker recovery in the Host Fault-Injection Workbench. We also deleted our unfinished duplicate draft (`#1343048`) to keep a single clean entry.

Thank you again for your help!
Gyeongryeol Yang

## 2. Updated Devpost Description Summary
- **Project Name**: `QNX-PulseGuard: Dual-Path QNX 8.0 Resource-Manager & Workbench`
- **Elevator Pitch**: `Dual-path QNX Neutrino 8.0 resource manager (/dev/pulseguard) + Host Fault-Injection Workbench combining <50us _IO_CLOSE OCB crash teardown, zero-polling CLOCK_MONOTONIC pulses, devctl, and ionotify.`
- **Category**: `Developer Tooling & Host Tools`
- **Codelab URL**: `https://github.com/aljjang95/qnx-pulseguard/blob/main/docs/CODELAB_QNX8_RESOURCE_MANAGER.md`
- **Repository URL**: `https://github.com/aljjang95/qnx-pulseguard`
