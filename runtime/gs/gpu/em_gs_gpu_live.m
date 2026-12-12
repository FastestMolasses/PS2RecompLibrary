/*
 * Origin: extermination-port/src/gs/gpu/em_gs_gpu_live.m @ 61ae64aa
 * Status: needs-config
 * Adapt:  Registers the GPU model with em_gs_world through a constructor. Adapt the metallib
 *         path (build/gs_gpu/em_gs_gpu.metallib) to your build layout.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gs_gpu_live - EM_GS_GPU=1 (an experiment, off by default;
 * docs/GS_GPU_DESIGN.md section 18): the GPU GS model as em_gs_world's
 * drawer. Linked into the macOS program, it registers itself with
 * em_gs_world (em_gs_world_gpu); the world uses it only under the switch. */
#import <Foundation/Foundation.h>
#include <stdio.h>
#include <stdlib.h>
#include <pthread.h>
#include <string.h>
#include <time.h>
#include "em_gs_gpu.h"
#include "../em_gs_world.h"

typedef struct {
    EmGsGpu *g;
    /* Two packs. A draw (the worker's thread) holds one from its start to
     * its end; the next frame's pack is prepared into the other
     * (live_prepare, the game's thread), and that may begin before the
     * draw of the frame before has claimed its pack. So the claims are
     * made under a lock: cur is the pack the last draw claimed, prep the
     * one a prepare claimed (preparing: it is being packed; ready: it holds
     * that list, packed from ready_s0). A draw takes the prepared pack when
     * it is its list's, else the pack no prepare holds. */
    EmGsGpuPack pk[2];
    pthread_mutex_t lock;
    int cur, prep, preparing;
    const EmGsList *ready;
    uint32_t ready_s0;
    uint64_t prepared;
    EmGs cpu;                          /* the CPU model for the spans the kernel does not take */
    /* EM_GS_GPU_STATS=1: sums over the frames drawn, printed at the end (a
     * diagnostic: it changes nothing drawn) */
    int stats;
    uint64_t frames, cmdbufs, dispatches, cpu_spans, gpu_spans;
    double pack_ns, fill_ns, upload_ns, encode_ns, wait_ns, gpu_ns, cpu_steps_ns, bytes;
} Live;

static double live_now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec * 1e9 + (double)t.tv_nsec;
}

/* (also every 1,000 frames: a run that is stopped never reaches the end) */
static void live_stats(const Live *v)
{
    if (v->stats && v->frames) {
        const double n = (double)v->frames * 1e6;
        fprintf(stderr, "em_gs_gpu: %llu frames, ms a frame: pack %.3f (fill %.3f), upload %.3f, encode %.3f, wait %.3f, "
                        "GPU busy %.3f, CPU spans %.3f; command buffers %.2f, dispatches %.2f, buffers %.2f MiB a frame; "
                        "spans on the CPU %llu of %llu; %llu packs prepared\n", (unsigned long long)v->frames, v->pack_ns / n, v->fill_ns / n,
                v->upload_ns / n, v->encode_ns / n, v->wait_ns / n, v->gpu_ns / n, v->cpu_steps_ns / n,
                (double)v->cmdbufs / (double)v->frames, (double)v->dispatches / (double)v->frames,
                v->bytes / (double)v->frames / 1048576.0, (unsigned long long)v->cpu_spans,
                (unsigned long long)(v->cpu_spans + v->gpu_spans), (unsigned long long)v->prepared);
    }
}

static void *live_create(uint8_t **mem)
{
    char err[256] = "";
    Live *v = calloc(1, sizeof *v);
    if (!v) return NULL;
    v->g = em_gs_gpu_create("build/gs_gpu/em_gs_gpu.metallib", err, sizeof err);
    if (!v->g) {
        fprintf(stderr, "em_gs_gpu: %s\n", err);
        free(v);
        return NULL;
    }
    pthread_mutex_init(&v->lock, NULL);
    *mem = em_gs_gpu_memory(v->g);
    memset(*mem, 0, EM_GS_MEM_BYTES);
    em_gs_init(&v->cpu, *mem);
    v->cpu.tc_off = 1;
    /* EM_GS_GPU_PACK_THREADS=<n> (1..9): the pack's fill threads (the same
     * bytes for every count) */
    const char *st = getenv("EM_GS_GPU_STATS");
    v->stats = st && st[0] == '1';
    const char *pt = getenv("EM_GS_GPU_PACK_THREADS");
    const long n = pt && *pt ? strtol(pt, NULL, 10) : 2;
    v->pk[0].threads = v->pk[1].threads = n < 1 ? 1u : n > 9 ? 9u : (uint32_t)n;
    return v;
}

static int live_draw(void *ctx, const EmGsList *l, uint32_t s0)
{
    Live *v = ctx;
    EmGsGpuTimes t;
    pthread_mutex_lock(&v->lock);
    const int taken = !v->preparing && v->ready == l && v->ready_s0 == s0;
    const int slot = taken ? v->prep : (v->preparing || v->ready) ? v->prep ^ 1 : v->cur ^ 1;
    if (taken) v->ready = NULL;
    v->cur = slot;
    pthread_mutex_unlock(&v->lock);
    EmGsGpuPack *pk = &v->pk[slot];
    const double t0 = v->stats ? live_now() : 0;
    if (!taken) {
        pk->first_span = s0;
        if (em_gs_gpu_pack(pk, l) < 0) return -1;
    } else if (pk->failed) {
        return -1;
    }
    const double t1 = v->stats ? live_now() : 0;
    const int rc = em_gs_gpu_draw(v->g, pk, l, &v->cpu, UINT32_MAX, UINT32_MAX, &t);
    if (v->stats) {
        v->frames++; v->cmdbufs += t.command_buffers; v->dispatches += t.dispatches;
        v->cpu_spans += pk->cpu_spans; v->gpu_spans += pk->gpu_spans;
        v->pack_ns += t1 - t0; v->fill_ns += pk->fill_ns; v->upload_ns += t.upload_ns; v->encode_ns += t.encode_ns;
        v->wait_ns += t.wait_ns; v->gpu_ns += t.gpu_ns; v->cpu_steps_ns += t.cpu_steps_ns;
        v->bytes += (double)t.buffer_bytes;
        if (v->frames % 1000u == 0) live_stats(v);
    }
    return rc;
}

/* The next frame's pack, made while the frame before is drawn (the game's
 * thread; em_gs_world calls it before it waits for that frame and hands
 * this one over, so the draw that takes it comes after). */
static void live_prepare(void *ctx, const EmGsList *l, uint32_t s0)
{
    Live *v = ctx;
    pthread_mutex_lock(&v->lock);
    v->prep = v->cur ^ 1;
    v->preparing = 1;
    v->ready = NULL;
    pthread_mutex_unlock(&v->lock);
    EmGsGpuPack *pk = &v->pk[v->prep];
    pk->first_span = s0;
    (void)em_gs_gpu_pack(pk, l);       /* (a failure is the draw's to report) */
    pthread_mutex_lock(&v->lock);
    v->preparing = 0;
    v->ready = l;
    v->ready_s0 = s0;
    v->prepared++;
    pthread_mutex_unlock(&v->lock);
}

static void live_destroy(void *ctx)
{
    Live *v = ctx;
    live_stats(v);
    em_gs_release(&v->cpu);
    em_gs_gpu_pack_free(&v->pk[0]);
    em_gs_gpu_pack_free(&v->pk[1]);
    pthread_mutex_destroy(&v->lock);
    em_gs_gpu_destroy(v->g);
    free(v);
}

static const EmGsWorldGpu hooks = {live_create, live_draw, live_destroy, live_prepare};

__attribute__((constructor)) static void em_gs_gpu_live_register(void) { em_gs_world_gpu = &hooks; }
