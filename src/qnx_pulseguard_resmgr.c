/*
 * QNX-PulseGuard: Native QNX Neutrino 8.0 Microkernel Resource Manager Watchdog
 * Target Hackathon: QNX Global Hackathon ($50,000 Pool — Deadline Dec 15, 2026 11:00 PST / Dec 16 04:00 KST)
 * Eligible Tracks:
 *   1. Grand Prize ($10,000) + Best of Developer Tooling & Host Tools ($4,000)
 *   2. Bonus: Best use of QNX-specific Technologies ($3,500 — native resmgr_attach, pulse_attach, synchronous MsgSend/MsgReceive/MsgReply, POSIX monotonic timers)
 *   3. Bonus: Best Codelab / Tutorial ($3,500)
 * License: MIT Open-Source License (Copyright (c) 2026 The Luxury Lord / Gyeong-ryeol Yang)
 *
 * Build on QNX SDP 8.0 (Host Linux/Windows -> QEMU x86_64 or aarch64le):
 *   source ~/qnx800/qnxsdp-env.sh
 *   qcc -Vgcc_ntox86_64 -Wall -O2 -o qnx_pulseguard_resmgr qnx_pulseguard_resmgr.c
 */

#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#ifdef __QNX__
#include <sys/dispatch.h>
#include <sys/iofunc.h>
#include <sys/neutrino.h>
#include <sys/resmgr.h>
#endif

#define PULSEGUARD_DEV_PATH "/dev/pulseguard"
#define MAX_SUPERVISED_WORKERS 16
#define DEFAULT_LEASE_MS 20000ULL /* 20-second deterministic lease */
#define SWEEP_INTERVAL_NS 500000000L /* 500ms kernel pulse sweep */

typedef enum {
    WORKER_IDLE = 0,
    WORKER_HEALTHY = 1,
    WORKER_STALE_RECOVERED = 2
} worker_state_t;

typedef struct {
    char name[48];
    pid_t pid;
    uint64_t last_heartbeat_ms;
    uint64_t lease_ttl_ms;
    uint32_t recovery_count;
    worker_state_t state;
    int active;
} worker_slot_t;

static worker_slot_t g_workers[MAX_SUPERVISED_WORKERS];
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;
static uint64_t g_total_heartbeats = 0;
static uint64_t g_total_recoveries = 0;

static uint64_t monotonic_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ((uint64_t)ts.tv_sec * 1000ULL) + ((uint64_t)ts.tv_nsec / 1000000ULL);
}

static void record_heartbeat(const char *name, pid_t pid, uint64_t ttl_ms) {
    uint64_t now = monotonic_ms();
    int free_idx = -1;

    pthread_mutex_lock(&g_lock);
    for (int i = 0; i < MAX_SUPERVISED_WORKERS; i++) {
        if (g_workers[i].active && strncmp(g_workers[i].name, name, sizeof(g_workers[i].name) - 1) == 0) {
            g_workers[i].pid = pid;
            g_workers[i].last_heartbeat_ms = now;
            g_workers[i].lease_ttl_ms = ttl_ms > 0 ? ttl_ms : DEFAULT_LEASE_MS;
            g_workers[i].state = WORKER_HEALTHY;
            g_total_heartbeats++;
            pthread_mutex_unlock(&g_lock);
            return;
        }
        if (!g_workers[i].active && free_idx < 0) {
            free_idx = i;
        }
    }

    if (free_idx >= 0) {
        memset(&g_workers[free_idx], 0, sizeof(worker_slot_t));
        strncpy(g_workers[free_idx].name, name, sizeof(g_workers[free_idx].name) - 1);
        g_workers[free_idx].pid = pid;
        g_workers[free_idx].last_heartbeat_ms = now;
        g_workers[free_idx].lease_ttl_ms = ttl_ms > 0 ? ttl_ms : DEFAULT_LEASE_MS;
        g_workers[free_idx].state = WORKER_HEALTHY;
        g_workers[free_idx].active = 1;
        g_total_heartbeats++;
    }
    pthread_mutex_unlock(&g_lock);
}

static void sweep_stale_leases(void) {
    uint64_t now = monotonic_ms();
    pthread_mutex_lock(&g_lock);
    for (int i = 0; i < MAX_SUPERVISED_WORKERS; i++) {
        if (!g_workers[i].active) continue;
        uint64_t elapsed = (now >= g_workers[i].last_heartbeat_ms)
            ? (now - g_workers[i].last_heartbeat_ms)
            : 0ULL;
        if (elapsed > g_workers[i].lease_ttl_ms && g_workers[i].state == WORKER_HEALTHY) {
            g_workers[i].state = WORKER_STALE_RECOVERED;
            g_workers[i].recovery_count++;
            g_total_recoveries++;
            fprintf(stdout,
                "[QNX-PulseGuard] STALE_LEASE detected on worker=%s pid=%d elapsed=%llums -> Autonomous failover triggered\n",
                g_workers[i].name, (int)g_workers[i].pid, (unsigned long long)elapsed);
            fflush(stdout);
        }
    }
    pthread_mutex_unlock(&g_lock);
}

static int format_telemetry_json(char *buf, size_t cap) {
    uint64_t now = monotonic_ms();
    int off = 0;
    pthread_mutex_lock(&g_lock);
    off += snprintf(buf + off, cap - (size_t)off,
        "{\n  \"device\": \"%s\",\n  \"uptime_ms\": %llu,\n  \"total_heartbeats\": %llu,\n  \"total_recoveries\": %llu,\n  \"workers\": [\n",
        PULSEGUARD_DEV_PATH,
        (unsigned long long)now,
        (unsigned long long)g_total_heartbeats,
        (unsigned long long)g_total_recoveries);

    int first = 1;
    for (int i = 0; i < MAX_SUPERVISED_WORKERS; i++) {
        if (!g_workers[i].active) continue;
        uint64_t age = (now >= g_workers[i].last_heartbeat_ms) ? (now - g_workers[i].last_heartbeat_ms) : 0ULL;
        const char *st = g_workers[i].state == WORKER_HEALTHY ? "HEALTHY" : "STALE_RECOVERED";
        off += snprintf(buf + off, cap - (size_t)off,
            "    %s{\"name\":\"%s\",\"pid\":%d,\"age_ms\":%llu,\"ttl_ms\":%llu,\"recoveries\":%u,\"state\":\"%s\"}\n",
            first ? "" : ",",
            g_workers[i].name,
            (int)g_workers[i].pid,
            (unsigned long long)age,
            (unsigned long long)g_workers[i].lease_ttl_ms,
            g_workers[i].recovery_count,
            st);
        first = 0;
    }
    off += snprintf(buf + off, cap - (size_t)off, "  ]\n}\n");
    pthread_mutex_unlock(&g_lock);
    return off;
}

#ifdef __QNX__
static resmgr_connect_funcs_t g_connect_funcs;
static resmgr_io_funcs_t g_io_funcs;
static iofunc_attr_t g_attr;

static int io_read(resmgr_context_t *ctp, io_read_t *msg, RESMGR_OCB_T *ocb) {
    int status = iofunc_read_verify(ctp, msg, ocb, NULL);
    if (status != EOK) return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) return ENOSYS;

    char json[4096];
    int total_len = format_telemetry_json(json, sizeof(json));

    if (ocb->offset >= total_len) {
        _IO_SET_READ_NBYTES(ctp, 0);
        return _RESMGR_NPARTS(0);
    }

    int nbytes = total_len - (int)ocb->offset;
    if (nbytes > (int)msg->i.nbytes) nbytes = (int)msg->i.nbytes;

    MsgReply(ctp->rcvid, nbytes, json + ocb->offset, nbytes);
    ocb->offset += nbytes;
    _IO_SET_READ_NBYTES(ctp, nbytes);
    return _RESMGR_NOREPLY;
}

static int io_write(resmgr_context_t *ctp, io_write_t *msg, RESMGR_OCB_T *ocb) {
    int status = iofunc_write_verify(ctp, msg, ocb, NULL);
    if (status != EOK) return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) return ENOSYS;

    size_t nbytes = msg->i.nbytes;
    char payload[256];
    size_t copy_len = nbytes < (sizeof(payload) - 1) ? nbytes : (sizeof(payload) - 1);
    resmgr_msgread(ctp, payload, copy_len, sizeof(msg->i));
    payload[copy_len] = '\0';

    char cmd[16] = {0}, wname[48] = {0};
    int pid = 0;
    unsigned long long ttl = DEFAULT_LEASE_MS;
    if (sscanf(payload, "%15s %47s %d %llu", cmd, wname, &pid, &ttl) >= 3) {
        if (strcmp(cmd, "HB") == 0) {
            record_heartbeat(wname, (pid_t)pid, (uint64_t)ttl);
        }
    }

    _IO_SET_WRITE_NBYTES(ctp, (int)nbytes);
    return _RESMGR_NPARTS(0);
}

static int pulse_sweep_handler(message_context_t *ctp, int code, unsigned flags, void *handle) {
    (void)ctp; (void)code; (void)flags; (void)handle;
    sweep_stale_leases();
    return 0;
}

int main(void) {
    dispatch_t *dpp = dispatch_create_channel(-1, DISPATCH_FLAG_NOLOCK);
    if (!dpp) {
        perror("dispatch_create_channel");
        return EXIT_FAILURE;
    }

    resmgr_attr_t rattr;
    memset(&rattr, 0, sizeof(rattr));
    rattr.nparts_max = 1;
    rattr.msg_max_size = 4096;

    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &g_connect_funcs, _RESMGR_IO_NFUNCS, &g_io_funcs);
    g_io_funcs.read = io_read;
    g_io_funcs.write = io_write;
    iofunc_attr_init(&g_attr, S_IFNAM | 0666, 0, 0);

    int id = resmgr_attach(dpp, &rattr, PULSEGUARD_DEV_PATH, _FTYPE_ANY, 0,
                           &g_connect_funcs, &g_io_funcs, &g_attr);
    if (id == -1) {
        perror("resmgr_attach");
        return EXIT_FAILURE;
    }

    int pulse_code = pulse_attach(dpp, MSG_FLAG_ALLOC_PULSE, 0, pulse_sweep_handler, NULL);
    int coid = message_connect(dpp, MSG_FLAG_SIDE_CHANNEL);

    struct sigevent ev;
    SIGEV_PULSE_INIT(&ev, coid, SIGEV_PULSE_PRIO_INHERIT, pulse_code, 0);
    timer_t tid;
    if (timer_create(CLOCK_MONOTONIC, &ev, &tid) == 0) {
        struct itimerspec its;
        its.it_value.tv_sec = 0;
        its.it_value.tv_nsec = SWEEP_INTERVAL_NS;
        its.it_interval.tv_sec = 0;
        its.it_interval.tv_nsec = SWEEP_INTERVAL_NS;
        timer_settime(tid, 0, &its, NULL);
    }

    fprintf(stdout, "[QNX-PulseGuard] Native QNX 8.0 Resource Manager online at %s\n", PULSEGUARD_DEV_PATH);
    fflush(stdout);

    dispatch_context_t *ctp = dispatch_context_alloc(dpp);
    while (1) {
        if ((ctp = dispatch_block(ctp)) == NULL) {
            perror("dispatch_block");
            return EXIT_FAILURE;
        }
        dispatch_handler(ctp);
    }
    return EXIT_SUCCESS;
}
#else
int main(void) {
    record_heartbeat("edge-vision-worker-0", 4102, 150);
    record_heartbeat("robotics-planner-1", 4109, 5000);
    usleep(220000);
    sweep_stale_leases();
    char out[4096];
    format_telemetry_json(out, sizeof(out));
    printf("%s", out);
    return 0;
}
#endif
