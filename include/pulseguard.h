/*
 * QNX-PulseGuard v2.0 — Shared QNX Neutrino 8.0 <devctl.h> & Telemetry Contract
 * License: MIT (Copyright (c) 2026 The Luxury Lord / Gyeong-ryeol Yang)
 */
#ifndef QNX_PULSEGUARD_H
#define QNX_PULSEGUARD_H

#include <stdint.h>
#include <sys/types.h>

#ifdef __QNX__
#include <devctl.h>
#endif

#define PULSEGUARD_DEV_PATH        "/dev/pulseguard"
#define PULSEGUARD_VERSION         "2.0.0"
#define MAX_SUPERVISED_WORKERS     16
#define DEFAULT_LEASE_MS           3000ULL
#define DEFAULT_SWEEP_INTERVAL_MS  100ULL
#define DEFAULT_MAX_RESTARTS       3U
#define JITTER_RING_CAP            256U
#define AUDIT_LOG_RING_CAP         32U

typedef enum {
    PG_STATE_IDLE              = 0,
    PG_STATE_HEALTHY           = 1,
    PG_STATE_STALE_RECOVERED   = 2, /* FD open, silent deadlock/hang caught by CLOCK_MONOTONIC pulse sweep */
    PG_STATE_CRASH_OCB_CLOSED  = 3, /* Process crashed; caught immediately (<50us) on _IO_CLOSE OCB teardown */
    PG_STATE_QUARANTINED       = 4  /* Exceeded max_restarts fault budget -> latched safe-stop circuit breaker */
} pg_worker_state_t;

typedef struct {
    char     name[48];
    int32_t  pid;
    uint64_t lease_ttl_ms;
    uint32_t max_restarts;
    uint32_t criticality; /* 1=advisory, 2=control, 3=safety-critical */
} pg_register_cmd_t;

typedef struct {
    char     name[48];
    int32_t  pid;
    uint64_t lease_ttl_ms;
    uint64_t last_infer_us;
    uint64_t seq;
} pg_heartbeat_cmd_t;

typedef struct {
    char     name[48];
    int32_t  pid;
    uint64_t age_ms;
    uint64_t lease_ttl_ms;
    uint64_t last_infer_us;
    uint64_t heartbeats;
    uint32_t recoveries;
    uint32_t ocb_crashes;
    uint32_t max_restarts;
    uint32_t criticality;
    int32_t  bound_fd_active;
    int32_t  state;
} pg_worker_View_t;

typedef struct {
    uint64_t uptime_ms;
    uint64_t total_heartbeats;
    uint64_t total_lease_recoveries;
    uint64_t total_ocb_crashes;
    uint64_t total_quarantines;
    uint64_t total_pulse_sweeps;
    uint64_t jitter_min_us;
    uint64_t jitter_p50_us;
    uint64_t jitter_p99_us;
    uint64_t jitter_max_us;
    uint32_t active_workers;
    pg_worker_View_t workers[MAX_SUPERVISED_WORKERS];
} pg_snapshot_t;

#ifdef __QNX__
#define _DCMD_PULSEGUARD           _DCMD_MISC
#define DCMD_PG_REGISTER           __DIOT(_DCMD_PULSEGUARD,  0x41, pg_register_cmd_t)
#define DCMD_PG_HEARTBEAT          __DIOT(_DCMD_PULSEGUARD,  0x42, pg_heartbeat_cmd_t)
#define DCMD_PG_GET_SNAPSHOT       __DIOF(_DCMD_PULSEGUARD,  0x43, pg_snapshot_t)
#define DCMD_PG_RESET_SLOT         __DIOT(_DCMD_PULSEGUARD,  0x44, pg_register_cmd_t)
#endif

#endif /* QNX_PULSEGUARD_H */
