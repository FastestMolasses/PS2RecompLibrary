/*
 * Origin: extermination-port/src/gs/gpu/em_gs_gpu_live.m @ aaa50ba1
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
#include <string.h>
#include "em_gs_gpu.h"
#include "../em_gs_world.h"

typedef struct {
    EmGsGpu *g;
    EmGsGpuPack pk;
    EmGs cpu;                          /* the CPU model for the spans the kernel does not take */
} Live;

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
    *mem = em_gs_gpu_memory(v->g);
    memset(*mem, 0, EM_GS_MEM_BYTES);
    em_gs_init(&v->cpu, *mem);
    v->cpu.tc_off = 1;
    return v;
}

static int live_draw(void *ctx, const EmGsList *l, uint32_t s0)
{
    Live *v = ctx;
    EmGsGpuTimes t;
    v->pk.first_span = s0;
    if (em_gs_gpu_pack(&v->pk, l) < 0) return -1;
    return em_gs_gpu_draw(v->g, &v->pk, l, &v->cpu, UINT32_MAX, UINT32_MAX, &t);
}

static void live_destroy(void *ctx)
{
    Live *v = ctx;
    em_gs_release(&v->cpu);
    em_gs_gpu_pack_free(&v->pk);
    em_gs_gpu_destroy(v->g);
    free(v);
}

static const EmGsWorldGpu hooks = {live_create, live_draw, live_destroy};

__attribute__((constructor)) static void em_gs_gpu_live_register(void) { em_gs_world_gpu = &hooks; }
