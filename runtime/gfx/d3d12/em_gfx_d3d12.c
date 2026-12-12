/*
 * Origin: extermination-port/src/gfx/d3d12/em_gfx_d3d12.c @ 61ae64aa
 * Status: reference
 * Adapt:  SKELETON, not implemented: every contract entry returns -1 ("cannot draw exactly") or
 *         does nothing. Useful only as the list of entry points a new backend must provide and
 *         for its implementation plan comment.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gfx_d3d12.c — Windows graphics backend on Direct3D 12.
 *
 * Clean-room, no third-party libraries; only the D3D12/DXGI headers in the
 * Windows SDK. SKELETON — not yet implemented. Plan:
 *   - D3D12CreateDevice, command queue, DXGI swapchain on the HWND.
 *   - RTV heap for the back buffers; per-frame command allocator/list.
 *   - begin_frame: transition to RT, ClearRenderTargetView.
 *   - end_frame: transition to present, ExecuteCommandLists, Present.
 *   - Runtime HLSL: D3DCompile at runtime (no offline fxc dependency) once
 *     the translated draw pipeline needs shaders.
 */
#include "em_gfx.h"
#include <stddef.h>

void em_gfx_char_face_rig(EmGfx *gfx, const EmGfxCharRig *rig)
{ (void)gfx; (void)rig; } /* TODO */

EmGfx *em_gfx_create(EmWindow *win) { (void)win; return NULL; } /* TODO */
void   em_gfx_destroy(EmGfx *gfx) { (void)gfx; }
void   em_gfx_begin_frame(EmGfx *gfx, float r, float g, float b, float a)
{ (void)gfx; (void)r; (void)g; (void)b; (void)a; }
void   em_gfx_end_frame(EmGfx *gfx) { (void)gfx; }
int em_gfx_mesh_update_positions(EmGfx *gfx, EmGfxMesh *mesh,
                                const float *positions, uint32_t count)
{ (void)gfx; (void)mesh; (void)positions; (void)count; return 0; } /* TODO */
/* Reverse-subtract overlay rect (the screen-fade blend, em_gfx.h) —
 * D3D12: D3D12_BLEND_OP_REV_SUBTRACT with ONE/ONE on RGB, dst alpha
 * kept, once the overlay pass exists here. */
void   em_gfx_overlay_rect_sub(EmGfx *gfx, float x, float y, float w,
                               float h, const float rgb[3])
{ (void)gfx; (void)x; (void)y; (void)w; (void)h; (void)rgb; } /* TODO */
void em_gfx_overlay_rect_sub_before_text(EmGfx *gfx, float x, float y,
                                        float w, float h, const float rgb[3])
{ (void)gfx; (void)x; (void)y; (void)w; (void)h; (void)rgb; } /* TODO */
void   em_gfx_overlay_rect_add(EmGfx *gfx, float x, float y, float w,
                               float h, const float rgb[3])
{ (void)gfx; (void)x; (void)y; (void)w; (void)h; (void)rgb; } /* TODO */

/* Object units (em_gfx.h): not implemented on this backend; -1 is the
 * contract's "cannot draw exactly" (the caller faults). */
int em_gfx_object_unit(EmGfx *gfx, const EmGfxObjectUnit *unit)
{ (void)gfx; (void)unit; return -1; }
int em_gfx_world_textures_reset(EmGfx *gfx)
{ (void)gfx; return -1; }
int em_gfx_object_texture(EmGfx *gfx, uint64_t tex0, const uint8_t *rgba,
                          uint32_t width, uint32_t height)
{ (void)gfx; (void)tex0; (void)rgba; (void)width; (void)height; return -1; }
int em_gfx_gs_opaque(EmGfx *gfx, const EmGfxGsPrim *prims, uint32_t count)
{ (void)gfx; (void)prims; (void)count; return -1; }
/* Player drop shadow and its decal (em_gfx.h): not implemented on this
 * backend; -1 is the contract's "cannot draw exactly" (the caller faults). */
int em_gfx_shadow_alpha_clear(EmGfx *gfx) { (void)gfx; return -1; }
int em_gfx_shadow_box(EmGfx *gfx, const EmGfxShadowStrips *model, const float world[16],
                      const float clip[16], uint32_t rgbaq, const float viewproj[16])
{ (void)gfx; (void)model; (void)world; (void)clip; (void)rgbaq; (void)viewproj; return -1; }
int em_gfx_shadow_silhouette(EmGfx *gfx, const float *verts, uint32_t vert_count,
                             const uint32_t *indices, uint32_t index_count,
                             const float *nodes, uint32_t node_count, const float vp[16])
{
    (void)gfx; (void)verts; (void)vert_count; (void)indices; (void)index_count;
    (void)nodes; (void)node_count; (void)vp;
    return -1;
}
int em_gfx_shadow_receiver_begin(EmGfx *gfx, const float uv[16], const float camera[16],
                                 const float viewproj[16])
{ (void)gfx; (void)uv; (void)camera; (void)viewproj; return -1; }
int em_gfx_shadow_receiver(EmGfx *gfx, const EmGfxShadowStrips *object, uint32_t cls)
{ (void)gfx; (void)object; (void)cls; return -1; }
int em_gfx_shadow_receiver_end(EmGfx *gfx) { (void)gfx; return -1; }
int em_gfx_shadow_target_read(EmGfx *gfx, uint8_t *rgba) { (void)gfx; (void)rgba; return -1; }
int em_gfx_gs_prims(EmGfx *gfx, const EmGfxGsPrim *prims, uint32_t count)
{ (void)gfx; (void)prims; (void)count; return -1; }
int em_gfx_gs_texture(EmGfx *gfx, uint64_t tex0, const uint8_t *rgba, uint32_t width, uint32_t height)
{ (void)gfx; (void)tex0; (void)rgba; (void)width; (void)height; return -1; }
/* The GS frame (em_gfx.h): not implemented on this backend (the caller faults). */
int em_gfx_gs_frame(EmGfx *gfx, const EmGfxGsPrim *prims, const EmGfxGsEnv *envs, uint32_t count,
                    uint64_t display_frame, uint64_t display_scissor)
{
    (void)gfx; (void)prims; (void)envs; (void)count; (void)display_frame; (void)display_scissor;
    return -1;
}
int em_gfx_gs_gif_frame(EmGfx *gfx, const void *gif, size_t bytes, uint64_t display_frame,
                        uint64_t display_scissor)
{
    (void)gfx; (void)gif; (void)bytes; (void)display_frame; (void)display_scissor;
    return -1;
}
int em_gfx_gs_memory_gif(EmGfx *gfx, const void *gif, size_t bytes)
{ (void)gfx; (void)gif; (void)bytes; return 1; }   /* no GS frame model here */
int em_gfx_gs_memory_wanted(EmGfx *gfx) { (void)gfx; return 0; }
int em_gfx_gs_store_image(EmGfx *gfx, uint32_t sbp, uint32_t sbw, unsigned spsm, uint32_t ssax, uint32_t ssay,
                          uint32_t rrw, uint32_t rrh, uint8_t *out, size_t cap)
{
    (void)gfx; (void)sbp; (void)sbw; (void)spsm; (void)ssax; (void)ssay; (void)rrw; (void)rrh; (void)out; (void)cap;
    return 1;   /* no GS frame model here */
}
int em_gfx_gs_surface_read(EmGfx *gfx, uint32_t fbp, uint32_t fbw, uint32_t height, uint8_t *rgba)
{ (void)gfx; (void)fbp; (void)fbw; (void)height; (void)rgba; return -1; }

/* The status MAP page's ordered 2D flush and 3D scissor (em_gfx.h): not
 * implemented on this backend yet. */
void em_gfx_overlay_decor_flush(EmGfx *gfx) { (void)gfx; }
void em_gfx_draw_scissor(EmGfx *gfx, const float rect[4]) { (void)gfx; (void)rect; }

/* The Original profile's GS frame (em_gfx.h): not built on this backend
 * yet. The CPU GS model (src/gs/em_gs_world.h) is platform-independent; this
 * backend has to present its field. Until then the GS frame refuses. */
int em_gfx_gs_world_enable(EmGfx *gfx, int on, EmGfxGsRead read, void *read_ctx)
{ (void)gfx; (void)read; (void)read_ctx; return on ? -1 : 0; }
int em_gfx_gs_world_enabled(EmGfx *gfx) { (void)gfx; return 0; }
int em_gfx_gs_world_raster(EmGfx *gfx, int raster) { (void)gfx; (void)raster; return 0; }
void em_gfx_present_hold(EmGfx *gfx, int hold) { (void)gfx; (void)hold; }
int em_gfx_gs_memory_load(EmGfx *gfx, const char *path) { (void)gfx; (void)path; return -1; }
int em_gfx_gs_world_frame(EmGfx *gfx) { (void)gfx; return 0; }
int em_gfx_gs_upload(EmGfx *gfx, const uint8_t *chain, size_t bytes) { (void)gfx; (void)chain; (void)bytes; return 0; }
void em_gfx_gs_world_drop(EmGfx *gfx) { (void)gfx; }
int em_gfx_gs_world_recording(EmGfx *gfx) { (void)gfx; return 0; }
int em_gfx_gs_page_pass(EmGfx *gfx, const EmGfxGsPrim *prims, const EmGfxGsEnv *envs, uint32_t count,
                        const uint32_t *again, uint32_t again_count, uint64_t field_frame, uint64_t field_scissor)
{
    (void)gfx; (void)prims; (void)envs; (void)count; (void)again; (void)again_count; (void)field_frame;
    (void)field_scissor;
    return -1;   /* no GS frame on this backend: the pass is walked over */
}
int em_gfx_gs_world_kick(EmGfx *gfx, const void *env, size_t env_bytes, const void *clear, size_t clear_bytes)
{ (void)gfx; (void)env; (void)env_bytes; (void)clear; (void)clear_bytes; return 0; }
/* Frames that draw nothing present as drawn here: this backend keeps no
 * frame of a display buffer to show again (em_gfx.h em_gfx_gs_head; not built). */
int em_gfx_gs_head(EmGfx *gfx, const void *env, size_t env_bytes, const void *clear, size_t clear_bytes,
                   uint64_t dispfb)
{ (void)gfx; (void)env; (void)env_bytes; (void)clear; (void)clear_bytes; (void)dispfb; return 0; }
void em_gfx_present_tag(EmGfx *gfx, uint64_t tag) { (void)gfx; (void)tag; }
int em_gfx_gs_world_gif(EmGfx *gfx, const void *gif, size_t bytes) { (void)gfx; (void)gif; (void)bytes; return -1; }
int em_gfx_gs_world_tail(EmGfx *gfx, const void *gif, size_t bytes) { (void)gfx; (void)gif; (void)bytes; return -1; }
const char *em_gfx_gs_world_fault(EmGfx *gfx) { (void)gfx; return NULL; }
int em_gfx_gs_field_read(EmGfx *gfx, uint8_t *rgba, uint64_t *frame) { (void)gfx; (void)rgba; (void)frame; return -1; }
int em_gfx_gs_memory_read(EmGfx *gfx, uint8_t *out) { (void)gfx; (void)out; return -1; }
int em_gfx_gs_world_cost(EmGfx *gfx, EmGfxGsCost *out) { (void)gfx; (void)out; return -1; }
int em_gfx_present_cost(EmGfx *gfx, EmGfxPresentCost *out) { (void)gfx; (void)out; return -1; }
int em_gfx_background_prims_env(EmGfx *gfx, const EmGfxGsPrim *prims, const EmGfxGsEnv *envs, uint32_t count)
{ (void)gfx; (void)prims; (void)envs; (void)count; return -1; }
void em_gfx_field_presentation(EmGfx *gfx, EmGfxFieldPresentation mode) { (void)gfx; (void)mode; }
/* Step U's display registers: this backend does not present the GS field,
 * so it does not place a picture by them (the Original profile does not
 * start here; the GPU renderer keeps the picture centred). */
int em_gfx_gs_display_store(EmGfx *gfx, uint32_t address, uint64_t value)
{
    (void)gfx; (void)value;
    switch (address) {
    case 0x12000000u: case 0x12000020u: case 0x12000070u: case 0x12000080u:
    case 0x12000090u: case 0x120000A0u: case 0x120000C0u: case 0x120000E0u: return 0;
    default: return -1;
    }
}
void em_gfx_gs_display_release(EmGfx *gfx) { (void)gfx; }
