/*
 * Origin: extermination-port/src/gs/gpu/em_gs_gpu_model.h @ 61ae64aa
 * Status: generic
 * Adapt:  Renames the CPU model's public functions (emgp_*) so the packer can compile
 *         em_gs_raster.c into itself and still link beside the model. Add a line for every
 *         public function you add to em_gs_raster.h.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gs_gpu_model - the GPU GS model's own copy of the CPU model
 * (docs/GS_GPU_DESIGN.md section 18). em_gs_gpu_pack.c compiles
 * ../em_gs_raster.c into itself, so the packer computes every setup value
 * with the model's own code; this header gives that copy's public functions
 * their own names (emgp_*), so a program may link it beside the model. */
#ifndef EM_GS_GPU_MODEL_H
#define EM_GS_GPU_MODEL_H
#define em_gs_init emgp_init
#define em_gs_write_ends_span emgp_write_ends_span
#define em_gs_flush emgp_flush
#define em_gs_span_break emgp_span_break
#define em_gs_release emgp_release
#define em_gs_write emgp_write
#define em_gs_gif emgp_gif
#define em_gs_addr32 emgp_addr32
#define em_gs_addr16 emgp_addr16
#define em_gs_addr8 emgp_addr8
#define em_gs_addr4 emgp_addr4
#define em_gs_swz_addr emgp_swz_addr
#define em_gs_read_pixel emgp_read_pixel
#define em_gs_write_pixel emgp_write_pixel
#define em_gs_memory_written emgp_memory_written
#define em_gs_list_create emgp_list_create
#define em_gs_list_destroy emgp_list_destroy
#define em_gs_list_clear emgp_list_clear
#define em_gs_list_spans emgp_list_spans
#define em_gs_list_failed emgp_list_failed
#define em_gs_list_rows emgp_list_rows
#define em_gs_list_draw emgp_list_draw
#define em_gs_list_pass emgp_list_pass
#define em_gs_list_prior emgp_list_prior
#define em_gs_list_drain emgp_list_drain
#define em_gs_block_pixels emgp_block_pixels
#include "../em_gs_raster.h"
#endif
