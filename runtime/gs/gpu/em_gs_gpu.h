/*
 * Origin: extermination-port/src/gs/gpu/em_gs_gpu.h @ aaa50ba1
 * Status: generic
 * Adapt:  GPU GS experiment (Metal compute), API of the runner. Depends only on the CPU model.
 *         Experiment status: byte-identical on every dumped frame tried, off by default; see
 *         knowledge/recomp/render_architecture.md.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gs_gpu - the GPU GS model's Metal runner (docs/GS_GPU_DESIGN.md
 * section 18): the 4 MiB local memory as one shared buffer, a packed frame
 * (em_gs_gpu_pack.h) drawn into it by the tile kernel, the CPU model
 * drawing the spans the kernel does not take, in list order. */
#ifndef EM_GS_GPU_H
#define EM_GS_GPU_H
#include "em_gs_gpu_pack.h"

typedef struct EmGsGpu EmGsGpu;
typedef struct {
    double upload_ns, encode_ns, wait_ns;   /* host wall time: buffer copies, encoding, waiting for the GPU */
    double gpu_ns;                          /* the command buffers' GPU time (GPUEndTime - GPUStartTime)  */
    double cpu_steps_ns;                    /* the CPU model's spans                                      */
    uint32_t command_buffers, dispatches;
    uint64_t buffer_bytes;                  /* the frame's GPU buffers (without the 4 MiB memory)         */
} EmGsGpuTimes;

/* metallib: the built kernel library's path. NULL (err filled) on failure. */
EmGsGpu *em_gs_gpu_create(const char *metallib, char *err, size_t err_bytes);
void em_gs_gpu_destroy(EmGsGpu *g);
/* The local memory (EM_GS_MEM_BYTES, shared with the GPU): the CPU may
 * touch it only between em_gs_gpu_draw calls. */
uint8_t *em_gs_gpu_memory(EmGsGpu *g);
/* Draws the packed frame k of list l: steps below max_steps, in the last of
 * them the packed primitives below prim_limit (UINT32_MAX both: the whole
 * frame). cpu: an EmGs over em_gs_gpu_memory (tc_off 1) for the CPU steps.
 * 0, or -1 (a command buffer failed). */
int em_gs_gpu_draw(EmGsGpu *g, const EmGsGpuPack *k, const EmGsList *l, EmGs *cpu, uint32_t max_steps,
                   uint32_t prim_limit, EmGsGpuTimes *t);
#endif
