/*
 * Origin: extermination-port/src/gs/gpu/em_gs_gpu.m @ 61ae64aa
 * Status: generic
 * Adapt:  Metal runner of the GPU GS experiment (macOS; shared 4 MiB buffer, one compute
 *         encoder a frame). A Vulkan/D3D12 runner would replace this file only.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gs_gpu - the GPU GS model's Metal runner (em_gs_gpu.h). */
#import <Metal/Metal.h>
#include <mach/mach_time.h>
#include <string.h>
#include "em_gs_gpu.h"

/* (the game is built without ARC, the replay with it) */
#if __has_feature(objc_arc)
#define REL(x) ((void)0)
#else
#define REL(x) [(x) release]
#endif

enum { B_PRIMS, B_STATES, B_ROWS, B_TAB, B_CLUT, B_TOFF, B_TLIST, B_STQ, B_N };
/* the kernel's buffer index of each (index 8 is the dispatch record) */
static const NSUInteger k_slot[B_N] = {1, 2, 3, 4, 5, 6, 7, 9};

struct EmGsGpu {
    id<MTLDevice> dev;
    id<MTLCommandQueue> queue;
    id<MTLComputePipelineState> pipe;
    id<MTLBuffer> mem;
    id<MTLBuffer> buf[B_N];
};

static double now_ns(void)
{
    static mach_timebase_info_data_t tb;
    if (!tb.denom) mach_timebase_info(&tb);
    return (double)mach_absolute_time() * tb.numer / tb.denom;
}

EmGsGpu *em_gs_gpu_create(const char *metallib, char *err, size_t err_bytes)
{
    @autoreleasepool {
        EmGsGpu *g = calloc(1, sizeof *g);
        if (!g) return NULL;
        NSError *e = nil;
        g->dev = MTLCreateSystemDefaultDevice();
        id<MTLLibrary> lib = g->dev ? [g->dev newLibraryWithURL:[NSURL fileURLWithPath:@(metallib)] error:&e] : nil;
        id<MTLFunction> fn = lib ? [lib newFunctionWithName:@"k_tile"] : nil;
        g->pipe = fn ? [g->dev newComputePipelineStateWithFunction:fn error:&e] : nil;
        g->queue = g->dev ? [g->dev newCommandQueue] : nil;
        g->mem = g->dev ? [g->dev newBufferWithLength:EM_GS_MEM_BYTES options:MTLResourceStorageModeShared] : nil;
        if (!g->pipe || !g->queue || !g->mem) {
            snprintf(err, err_bytes, "%s", !g->dev ? "no Metal device" : e ? e.localizedDescription.UTF8String
                                                                           : "no kernel, queue or memory");
            em_gs_gpu_destroy(g);
            return NULL;
        }
        return g;
    }
}

void em_gs_gpu_destroy(EmGsGpu *g)
{
    if (!g) return;
    for (int i = 0; i < B_N; i++) { REL(g->buf[i]); g->buf[i] = nil; }
    REL(g->pipe); REL(g->queue); REL(g->mem); REL(g->dev);
    g->pipe = nil; g->queue = nil; g->mem = nil; g->dev = nil;
    free(g);
}

uint8_t *em_gs_gpu_memory(EmGsGpu *g) { return g->mem.contents; }

static int put(EmGsGpu *g, int i, const void *p, size_t bytes, uint64_t *total)
{
    if (bytes < 16) bytes = 16;
    if (!g->buf[i] || g->buf[i].length < bytes) {
        size_t cap = 1u << 16;
        while (cap < bytes) cap *= 2;
        REL(g->buf[i]);
        g->buf[i] = [g->dev newBufferWithLength:cap options:MTLResourceStorageModeShared];
        if (!g->buf[i]) return -1;
    }
    if (p) memcpy(g->buf[i].contents, p, bytes);
    *total += bytes;
    return 0;
}

int em_gs_gpu_draw(EmGsGpu *g, const EmGsGpuPack *k, const EmGsList *l, EmGs *cpu, uint32_t max_steps,
                   uint32_t prim_limit, EmGsGpuTimes *t)
{
    @autoreleasepool {
        memset(t, 0, sizeof *t);
        double t0 = now_ns();
        if (put(g, B_PRIMS, k->prims, (size_t)k->nprims * sizeof(GPrim), &t->buffer_bytes) < 0 ||
            put(g, B_STATES, k->states, (size_t)k->nstates * sizeof(GState), &t->buffer_bytes) < 0 ||
            put(g, B_ROWS, k->rows, (size_t)k->nrows * sizeof(GRow), &t->buffer_bytes) < 0 ||
            put(g, B_TAB, k->tab, (size_t)k->ntab * 8u, &t->buffer_bytes) < 0 ||
            put(g, B_CLUT, k->clut, (size_t)k->nclut * 4u, &t->buffer_bytes) < 0 ||
            put(g, B_TOFF, k->tile_off, (size_t)k->ntile_off * 4u, &t->buffer_bytes) < 0 ||
            put(g, B_TLIST, k->tile_list, (size_t)k->ntile_list * 4u, &t->buffer_bytes) < 0 ||
            put(g, B_STQ, k->stq, (size_t)k->nstq * 4u, &t->buffer_bytes) < 0)
            return -1;
        t->upload_ns = now_ns() - t0;
        const uint32_t n = k->nsteps < max_steps ? k->nsteps : max_steps;
        uint32_t i = 0;
        while (i < n) {
            if (!k->steps[i].gpu) {
                t0 = now_ns();
                em_gs_gpu_cpu_draw(cpu, l, k->steps[i].s0, k->steps[i].s1, UINT32_MAX);
                t->cpu_steps_ns += now_ns() - t0;
                i++;
                continue;
            }
            t0 = now_ns();
            id<MTLCommandBuffer> cb = [g->queue commandBuffer];
            id<MTLComputeCommandEncoder> en = [cb computeCommandEncoder];
            [en setComputePipelineState:g->pipe];
            [en setBuffer:g->mem offset:0 atIndex:0];
            for (int b = 0; b < B_N; b++) [en setBuffer:g->buf[b] offset:0 atIndex:k_slot[b]];
            int first = 1;
            for (; i < n && k->steps[i].gpu; i++) {
                GDisp d = k->steps[i].disp;
                d.prim_limit = i + 1 == n ? prim_limit : UINT32_MAX;
                if (!first) [en memoryBarrierWithScope:MTLBarrierScopeBuffers];
                first = 0;
                [en setBytes:&d length:sizeof d atIndex:8];
                [en dispatchThreads:MTLSizeMake(k->steps[i].gw, k->steps[i].gh, 1)
                    threadsPerThreadgroup:MTLSizeMake(GS_TILE, GS_TILE, 1)];
                t->dispatches++;
            }
            [en endEncoding];
            [cb commit];
            t->encode_ns += now_ns() - t0;
            t0 = now_ns();
            [cb waitUntilCompleted];
            t->wait_ns += now_ns() - t0;
            if (cb.status != MTLCommandBufferStatusCompleted) return -1;
            t->gpu_ns += (cb.GPUEndTime - cb.GPUStartTime) * 1e9;
            t->command_buffers++;
        }
        return 0;
    }
}
