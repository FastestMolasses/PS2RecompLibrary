/*
 * Origin: extermination-port/src/gs/gpu/em_gs_gpu_pack.h @ 61ae64aa
 * Status: generic
 * Adapt:  Packer API: a parsed frame (EmGsList) to kernel records, with the per-reason CPU
 *         fallback counts.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gs_gpu_pack - a parsed frame (EmGsList) packed for the GPU GS model's
 * tile kernel (docs/GS_GPU_DESIGN.md section 18). */
#ifndef EM_GS_GPU_PACK_H
#define EM_GS_GPU_PACK_H
#include "em_gs_gpu_model.h"
#include "em_gs_gpu_types.h"

/* One step of the frame, in order: a GPU dispatch (a grid of tiles over one
 * target, primitives p0 .. p1 - 1), or spans s0 .. s1 - 1 the CPU model
 * draws (a state the kernel does not take). */
typedef struct {
    int gpu;
    uint32_t s0, s1, p0, p1;
    GDisp disp;
    uint32_t gw, gh;                   /* the grid, in pixels */
} EmGsGpuStep;

enum { EM_GS_GPU_WHY_KIND, EM_GS_GPU_WHY_FRAME, EM_GS_GPU_WHY_Z, EM_GS_GPU_WHY_TEX, EM_GS_GPU_WHY_ALIAS,
       EM_GS_GPU_WHY_FEEDBACK, EM_GS_GPU_WHY_STQ, EM_GS_GPU_WHY_N };

typedef struct {
    uint32_t *src;                     /* each packed primitive's index in the list */
    GPrim *prims; GState *states; GRow *rows; int64_t *tab; uint32_t *clut, *tile_off, *tile_list, *stq;
    EmGsGpuStep *steps;
    uint32_t nprims, nstates, nrows, ntab, nclut, ntile_off, ntile_list, nsteps, nstq;
    uint32_t cprims, cstates, crows, ctab, cclut, ctile_off, ctile_list, csteps, cstq;
    /* the route: primitives and spans given to the kernel / left to the CPU
     * model, the latter by reason */
    uint32_t gpu_prims, gpu_spans, cpu_prims, cpu_spans, dispatches, why[EM_GS_GPU_WHY_N];
    uint32_t tri_mode[3];              /* packed triangles by texel rule (GT_NONE, GT_AFFINE, GT_STEP) */
    int failed;                        /* no memory */
    uint32_t first_span;               /* the spans before it are drawn already (set by the caller; 0) */
    /* The triangles' rows are filled after the frame's route and tiles are
     * known, each triangle on its own (pack_fill): by `threads` threads
     * (set by the caller; 0 or 1: the caller's alone). The same bytes for
     * every count. */
    uint32_t threads;
    void *pool;
    double fill_ns;                    /* the fill's wall time in the last pack */
} EmGsGpuPack;

/* Packs l (its storage in k is kept and reused). 0, or -1 (no memory). */
int em_gs_gpu_pack(EmGsGpuPack *k, const EmGsList *l);
void em_gs_gpu_pack_free(EmGsGpuPack *k);
/* The CPU model's draw of spans s0 .. s1 - 1 of l, of the last span only the
 * primitives below prim_end (a list index; UINT32_MAX: all): the debugging
 * bisect's reference. */
void em_gs_gpu_cpu_draw(EmGs *gs, const EmGsList *l, uint32_t s0, uint32_t s1, uint32_t prim_end);

/* A dumped frame stream's ops (em_gs_world.c EM_GS_STREAM_DIR). */
typedef struct { uint32_t op, reg; uint64_t value; } EmGsGpuOp;
/* Runs a dumped frame's head and ops through gs (a parser: gs->list set),
 * as em_gs_world.c's parse does. 0, or -1 (the stream failed). */
int em_gs_gpu_replay_parse(EmGs *gs, const uint8_t *env, size_t env_bytes, const uint8_t *clear, size_t clear_bytes,
                           const EmGsGpuOp *ops, size_t op_count, const uint8_t *gif);
#endif
