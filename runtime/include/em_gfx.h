/*
 * Origin: extermination-port/src/em_gfx.h @ 61ae64aa
 * Status: reference
 * Adapt:  The graphics contract as it grew with one game: a legacy GPU path (skinned meshes,
 *         overlay canvases, light rigs, shadow passes, object units) plus the GS-frame path.
 *         Reuse the GS-frame subset as is (EmGfxGsVertex/EmGfxGsPrim/EmGfxGsEnv,
 *         em_gfx_gs_world_*, em_gfx_gs_display_store, em_gfx_gs_field_read,
 *         em_gfx_request_capture, begin/end_frame); the rest names Extermination functions and
 *         addresses and is a worked example of how a contract documents each call's original
 *         owner.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gfx.h — graphics backend interface for the Extermination native port.
 *
 * Clean-room: implemented per platform on the OS-native GPU API (Metal on
 * macOS, Direct3D 12 on Windows, Vulkan on Linux). NO third-party libraries.
 * Implementation files live under src/gfx/<api>/.
 *
 * It began as create/destroy + a clear-and-present frame; it now carries the
 * whole draw API below (meshes, textures, overlays, fog, rigs and the GS-frame
 * hooks the CPU GS model draws through). Metal implements all of it; the
 * offscreen backend draws GS fields only; d3d12 and Vulkan are skeletons.
 */
#ifndef EM_GFX_H
#define EM_GFX_H

#include "em_platform.h"

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct EmGfx     EmGfx;
typedef struct EmGfxMesh EmGfxMesh;

/* Create a graphics device bound to the window's native surface. NULL on
 * failure. */
EmGfx *em_gfx_create(EmWindow *win);
void   em_gfx_destroy(EmGfx *gfx);

/* Begin a frame: acquire the next swapchain image and start a render pass.
 *
 * THE GAME FRAME IS 4:3 (2026-06-11, engine-projection adoption): the
 * PS2 renders a 512x448 frame displayed at 4:3, and the world projection
 * (em_mat4_perspective_gs) bakes that aspect. The backend letterboxes/
 * pillarboxes: every draw of the frame — 3D, beams, overlay canvases —
 * maps NDC onto the largest centered 4:3 rect of the drawable (viewport
 * + scissor), exactly how PCSX2 presents the same game. The rect clears
 * to (r,g,b,a); the bars outside it are black. A 4:3 window (the default
 * 960x720) has no bars and is covered edge to edge. */
void em_gfx_begin_frame(EmGfx *gfx, float r, float g, float b, float a);

/* Draw a test triangle (gradient-colored) inside the current frame. Proves the
 * draw path: a render pipeline built from a RUNTIME-COMPILED shader (no offline
 * shader toolchain) + a vertex buffer + a draw call. A scaffold for the real
 * draw API (the translated PS2 GS/VU1 pipeline) that grows on top. */
void em_gfx_draw_test_triangle(EmGfx *gfx);

/* Texture descriptor for mesh creation: RGBA8 rows top-down at `offset`
 * into the texel blob (matches EmModelTex in em_model.h). */
typedef struct {
    uint32_t width, height, offset, reserved;
} EmGfxTexDesc;

/* Mesh creation flags (mirrors EM_MODEL_FLAG_* in em_model.h). */
#define EM_GFX_MESH_VCOLOR 1u  /* "normal" slot carries a baked RGB vertex
                                  color: shade = texture * color (the PS2
                                  level data ships prebaked lighting; the
                                  level kernel submits floor(128*c), so
                                  1.0 = GS 128, the modulate identity).
                                  Without it the slot is the authored
                                  object-kernel normal, lit only through
                                  em_gfx_char_rig (FIRST_LEVEL_AUDIT H18). */

/* EM_GFX_MESH_GSMAT: every EmGfxTexDesc.reserved carries that texture's
 * ORIGINAL GS draw-state code (FIRST_LEVEL_AUDIT R10/R25; the decode and
 * its evidence are in docs/LEVEL_MATERIALS.md). The exporter
 * (export_level.py --gs-materials) writes it together with a per-texture
 * JSON record of the raw register values. The code keeps the fields a
 * backend needs:
 *
 *   bits  0..13  TEST_1 bits 0..13 (ATE, ATST, AREF, AFAIL)
 *   bit  14      PRIM.ABE of the kernel's GIF template (VU1 dmem 0x3FC)
 *   bits 15..22  ALPHA_1 bits 0..7 (the A, B, C, D selectors)
 *   bit  23      TEX0.TCC
 *   bits 24..25  TEX0.TFX
 *   bit  26      TEX1.MMAG
 *   bits 27..29  TEX1.MMIN
 *   bits 30..31  CLAMP_1 wrap mode (WMS; the exporter requires WMT == WMS)
 *
 * Every AREA11 level texture decodes to the depth-tested class-0 state:
 * the packet 001D0F20 builds at arena+0xBA0+0x5A0 (D_00815360) plus the
 * level kernel's template PRIM. That is TEST 0x5000D (alpha GREATER than
 * AREF 0, fail = KEEP), PRIM ABE 0 (no blending), ALPHA 0xA8 (unused while
 * ABE is 0), TEX1 0x60 (bilinear, no mipmaps) and CLAMP 0 (REPEAT). A
 * backend rejects a code with fields it does not implement; it does not
 * approximate them. Meshes without this flag (actors) are drawn opaque
 * with the same class-0 alpha test, because every textured opaque
 * object-kernel draw in the captures (0023C750/0023C480) uses it.
 * The flag is bit 3, not bit 1: binaries that predate it OR the mesh flags
 * into the shader mode word, where bits 1 and 2 select glow and lit
 * shading; bit 3 is inert there. */
#define EM_GFX_MESH_GSMAT 8u
#define EM_GFX_GSMAT_TEST(c)  ((uint32_t)(c) & 0x3FFFu)
#define EM_GFX_GSMAT_ABE(c)   (((uint32_t)(c) >> 14) & 1u)
#define EM_GFX_GSMAT_ALPHA(c) (((uint32_t)(c) >> 15) & 0xFFu)
#define EM_GFX_GSMAT_TCC(c)   (((uint32_t)(c) >> 23) & 1u)
#define EM_GFX_GSMAT_TFX(c)   (((uint32_t)(c) >> 24) & 3u)
#define EM_GFX_GSMAT_MMAG(c)  (((uint32_t)(c) >> 26) & 1u)
#define EM_GFX_GSMAT_MMIN(c)  (((uint32_t)(c) >> 27) & 7u)
#define EM_GFX_GSMAT_WRAP(c)  (((uint32_t)(c) >> 30) & 3u)
/* Sub-fields of EM_GFX_GSMAT_TEST (GS TEST_1 layout). */
#define EM_GFX_GS_TEST_ATE(t)   ((uint32_t)(t) & 1u)
#define EM_GFX_GS_TEST_ATST(t)  (((uint32_t)(t) >> 1) & 7u)
#define EM_GFX_GS_TEST_AREF(t)  (((uint32_t)(t) >> 4) & 0xFFu)
#define EM_GFX_GS_TEST_AFAIL(t) (((uint32_t)(t) >> 12) & 3u)

/* Per-vertex bone-word layout: low24 bits = palette slot, bit31 = the
 * EM_MODEL_VERT_BILLBOARD glow vertex, and bit30 = native face-draw metadata.
 * For glow vertices the position is the anchor point (bone-local) and the
 * "normal" slot is the camera-plane corner offset in world units (x =
 * camera right, y = camera up). Mesh creation partitions triangles so the
 * glow set draws LAST in a second pass: additive blend (the PS2 draws
 * these with GS ALPHA Cv = Cs*(FIX 0x80/128) + Cd), depth test on, depth
 * write off (ZMSK=1) — camera right/up are extracted from the view rows
 * of the draw's viewproj matrix. */
#define EM_GFX_VERT_BONE_MASK 0x00FFFFFFu
#define EM_GFX_VERT_BILLBOARD 0x80000000u
#define EM_GFX_VERT_FACE_LIGHT 0x40000000u /* separately submitted original face */

/* Create a static skinned mesh. `verts` is vert_count records of 10 32-bit
 * words: float pos[3], float normal[3], float uv[2], uint32 bone, uint32
 * tex — the layout the EMDL asset stores (see em_model.h). Indices are u32
 * triangle lists. `texs`/`texels` carry tex_count embedded RGBA8 textures
 * (may be NULL/0: the mesh draws with flat lit shading). All data is
 * copied into GPU objects; the caller may free it. */
EmGfxMesh *em_gfx_mesh_create(EmGfx *gfx, const float *verts,
                              uint32_t vert_count, const uint32_t *indices,
                              uint32_t index_count,
                              const EmGfxTexDesc *texs, uint32_t tex_count,
                              const uint8_t *texels, uint32_t flags);
void em_gfx_mesh_destroy(EmGfx *gfx, EmGfxMesh *mesh);
/* Replace only positions (packed xyz triples), preserving the mesh's exact
 * vertex order, normals, UVs, bone/texture indices and triangle partition.
 * Returns0 on invalid size/allocation failure, leaving the old mesh intact.
 * In-flight draws retain their previous vertex buffer. */
int em_gfx_mesh_update_positions(EmGfx *gfx, EmGfxMesh *mesh,
                                const float *positions, uint32_t vert_count);

/* Draw a skinned mesh inside the current frame.
 *
 * This is the translated PS2 skinning model: per-bone object-space vertices
 * transformed by a bone-matrix palette (what the game DMAs into VU1 dmem),
 * then by the camera. `palette` is bone_count column-major 4x4 world
 * matrices (16 floats each); `viewproj` is one column-major 4x4. Textured
 * vertices sample the mesh's embedded textures (REPEAT addressing — the
 * PS2 data tiles past 1) modulated by directional lighting; untextured
 * ones fall back to flat lit grey. */
void em_gfx_draw_skinned(EmGfx *gfx, EmGfxMesh *mesh, const float *viewproj,
                         const float *palette, uint32_t bone_count);

/* em_gfx_draw_skinned with a per-draw RGBA color modulation — the native
 * translation of the engine's actor RGB multiplier (the GS RGBAQ
 * vertex-color modulate path, FINDINGS.md): the fragment output of every
 * shading mode (textured, baked vertex color, flat lit, glow) is
 * multiplied by `rgba` (each component in [0,1]).
 *
 * Consumers:
 *   - TENDRIL SPIKE tint: the spike mesh is colored entirely by the
 *     engine's actor RGB multiplier — room tint (6,92,1)/128 green —
 *     plus an alpha fade.
 *   - GIB / CORPSE DESPAWN fade: the engine fades dead-actor pieces out
 *     by walking the actor alpha down before freeing them.
 *
 * THRESHOLD RULE: rgba[3] >= 1.0 draws OPAQUE — the exact
 * em_gfx_draw_skinned state: the decoded GS class 0 (EM_GFX_MESH_GSMAT
 * above) with blending off, depth write on and the TEST_1 alpha test that
 * drops only texels whose filtered alpha is 0. rgba[3] < 1.0 draws
 * TRANSLUCENT: fragment alpha < 1 goes through standard alpha blending,
 * and the depth WRITE is disabled for the draw (depth TEST stays on) —
 * the GS ZMSK=1 state of the engine's faded actor draws, so a fading gib
 * never occludes the scene behind it; this path keeps the port's alpha
 * 0.5 cutout (its GS state is not decoded). em_gfx_draw_skinned is a
 * wrapper passing opaque white. */
void em_gfx_draw_skinned_tinted(EmGfx *gfx, EmGfxMesh *mesh,
                                const float *viewproj, const float *palette,
                                uint32_t bone_count, const float rgba[4]);

/* --- 2D overlay pass (HUD) ------------------------------------------- */

/* Overlay coordinates live on a VIRTUAL CANVAS — origin top-left, y
 * down, stretched to the 4:3 GAME FRAME (the letterboxed viewport —
 * see em_gfx_begin_frame). Resolution-independent and
 * period-faithful: HUD code lays out in the same screen space the
 * original GS sprites used. The DEFAULT canvas is 640x448 (the PS2's
 * NTSC full frame); the engine's STATUS SCREEN composes on a 512x448
 * canvas (GS offsets 0x700/0x790 — FINDINGS.md "STATUS SCREEN LAYOUT"),
 * selectable per-frame with em_gfx_overlay_canvas below. */
#define EM_GFX_OVERLAY_W 640.0f
#define EM_GFX_OVERLAY_H 448.0f
#define EM_GFX_STATUS_W  512.0f   /* the status screen's UI canvas */
#define EM_GFX_STATUS_H  448.0f

/* Select the virtual canvas that SUBSEQUENT overlay primitives lay out
 * on (it only changes the queue-time coordinate mapping — already-queued
 * primitives keep theirs, so one frame can mix canvases). Reset to the
 * 640x448 default at every em_gfx_begin_frame; a caller that switches
 * (em_hud uses 512x448) restores the default when done so later callers
 * (crosshair, screen fade) are unaffected. Non-positive sizes ignored. */
void em_gfx_overlay_canvas(EmGfx *gfx, float w, float h);

/* Queue one solid screen-space rectangle for this frame's overlay pass.
 * (x, y, w, h) in virtual-canvas units; `rgba` each in [0,1] (alpha
 * blended). Queued primitives are flushed automatically inside
 * em_gfx_end_frame, AFTER every 3D draw: one orthographic pass, depth
 * test off, standard alpha blend — the native stand-in for the engine's
 * GS sprite HUD pass at the end of the frame's packet chain. Call
 * between begin_frame and end_frame; with nothing queued the pass does
 * not run (frame output is bit-identical to pre-overlay builds). The
 * per-frame budget is EM_GFX_OVERLAY_MAX quads (one rect = one quad, one
 * arc = one quad per tessellation segment); overflow is dropped. */
#define EM_GFX_OVERLAY_MAX 1024
/* Original MAIN's ordered arcs, marker lines and cursor require 2,376
 * decor records in the captured first-level fixture. Keep its capacity
 * separate from the untextured and font queues. */
#define EM_GFX_DECOR_MAX 4096
void em_gfx_overlay_rect(EmGfx *gfx, float x, float y, float w, float h,
                         const float rgba[4]);

/* Queue one REVERSE-SUBTRACT screen-space rectangle: every covered
 * pixel becomes max(0, dst - rgb), saturating per channel; the source
 * has no alpha (dst alpha is left untouched). The native translation of
 * the engine's SCREEN-FADE sprite blend (GS ALPHA_2 = 0xA1 / FIX 0x80:
 * Cv = (Cd - Cs)*128>>7 = Cd - Cs, saturating at 0 — decomp FINDINGS
 * "SCREEN-FADE BLEND"; CONFIRMED (audit, re-checked a second time
 * 2026-07-31) directly in the recovered C: func_001AE900 (BYTE-MATCHED)
 * initialises each fade display-list block with the 64-bit literal
 * `*((long long *)(hdr + 0x20)) = 0xA1 | (0x80LL << 0x20)`, and
 * func_001AEE70 (NEARMISS) packs the same value there per frame,
 * selecting it with `*(signed char *)(p + 0xC2) == 0` — and +0xC2 is
 * written straight from the second argument of func_001AEE10
 * (BYTE-MATCHED: `D_0028A9A2[0] = a1`), which is what makes the colour
 * argument the subtract/add selector. 0xA1 = A:Cd B:Cs C:FIX D:0,
 * i.e. Cv = (Cd - Cs)*FIX>>7, and FIX 0x80 makes the factor exactly 1.
 * The GREY is engine truth too: func_001AEE70 stores the SAME short
 * (p+0xC4, the fade level) into all three of the block's
 * +0x30/+0x34/+0x38 RGB words, so r=g=b by construction): a GREY rect
 * with
 * r=g=b=level SUBTRACTS the level from the frame, so shadows crush to
 * black early and highlights survive longest ("exposure pulled down"),
 * NOT a black cover dissolving in. (x, y, w, h) in virtual-canvas
 * units like em_gfx_overlay_rect; own EM_GFX_OVERLAY_SUB_MAX quad
 * budget. Flushed LAST in the overlay sequence — after the untextured
 * rects/arcs, the decor sprites AND the font glyphs: the engine's fade
 * owns the whole GS frame, darkening the HUD with the scene. With
 * nothing queued the draw does not run (frame output stays
 * byte-identical to pre-subtract builds). Additive rectangles below
 * share this queue; mixed subtract/add calls preserve their order. */
#define EM_GFX_OVERLAY_SUB_MAX 16
void em_gfx_overlay_rect_sub(EmGfx *gfx, float x, float y, float w, float h,
                             const float rgb[3]);

/* Same subtractive blend, after the scene but before UI/text. Used by
 * the original letterbox effect; subtitles must remain visible over it. */
void em_gfx_overlay_rect_sub_before_text(EmGfx *gfx, float x, float y,
                                        float w, float h, const float rgb[3]);

/* Queue a saturating ADDITIVE rectangle, min(1, dst + rgb), with
 * destination alpha preserved. Original transition colour!=0 selects
 * GS ALPHA 0x68/FIX 0x80. Same final-pass queue/budget as _rect_sub. */
void em_gfx_overlay_rect_add(EmGfx *gfx, float x, float y, float w, float h,
                             const float rgb[3]);

/* Queue one ANNULAR-ARC segment (ring sector) — the native translation
 * of the engine's UI arc primitive func_002082B0, which consumes a
 * 0x60-byte block: center, start/end angle, inner/outer radius, and a
 * 4-color gradient (FINDINGS.md "STATUS SCREEN LAYOUT"). Drives the
 * status screen's circular health gauge and the pager-diamond rings.
 *
 * (cx, cy) center and r_in/r_out radii in virtual-canvas units; a0/a1
 * angles in DEGREES, 0 = straight up (12 o'clock), increasing CLOCKWISE
 * on screen (y-down canvas); a1 may exceed 360 for wrapped sweeps (the
 * engine passes 180..540 for a full ring). The four colors sit at the
 * arc's corners: rgba_is/rgba_os = inner/outer edge at the START angle,
 * rgba_ie/rgba_oe at the END angle — radial and angular gradients in one
 * (matching the block's 4 RGBA slots). Triangulated on the CPU as a fan
 * of quads (<= 6 degrees per segment) through the same overlay vertex
 * path and budget as em_gfx_overlay_rect; same pass, blend and flush
 * rules. Degenerate sweeps/radii (a1 <= a0 or r_out <= r_in) queue
 * nothing. */
void em_gfx_overlay_arc4(EmGfx *gfx, float cx, float cy,
                         float r_in, float r_out, float a0, float a1,
                         const float rgba_is[4], const float rgba_os[4],
                         const float rgba_ie[4], const float rgba_oe[4]);

/* Flat-color convenience wrapper: em_gfx_overlay_arc4 with all four
 * gradient corners set to `rgba`. */
void em_gfx_overlay_arc(EmGfx *gfx, float cx, float cy,
                        float r_in, float r_out, float a0, float a1,
                        const float rgba[4]);

/* --- textured overlay (UI font + UI decor sheets) ---------------------- */

/* TWO overlay texture slots, mirroring the engine's two resident UI
 * texture sources: the streamed font strip (GS block 0x1B00) and the
 * boot-resident status-screen decor sprites (title/legend/icons, GS
 * blocks 0x1D40..0x22F6 — FINDINGS.md "STATUS SCREEN UI TEXTURES"). */
#define EM_GFX_OVERLAY_TEX_FONT 0   /* sampled by em_gfx_overlay_glyph  */
#define EM_GFX_OVERLAY_TEX_UI   1   /* sampled by em_gfx_overlay_sprite */

/* Register one overlay texture slot. `rgba` is w*h RGBA8 texels, rows
 * top-down; the data is copied into a GPU texture (the caller may free
 * it). Replaces any texture previously registered in that slot. Returns
 * 1 on success, 0 on failure (no device / bad slot / bad args) —
 * callers fall back to untextured primitives so a missing asset never
 * regresses the frame. */
int em_gfx_overlay_texture_set(EmGfx *gfx, int slot, const uint8_t *rgba,
                               uint32_t w, uint32_t h);

/* Queue one TEXTURED overlay quad sampling the FONT slot: (x, y, w, h)
 * in virtual-canvas units like em_gfx_overlay_rect; (u0, v0)-(u1, v1)
 * in TEXELS of the registered texture (the engine's text vocabulary —
 * its glyph sprites carry 12.4 texel UVs). Sampled BILINEAR, or
 * NEAREST after em_gfx_overlay_glyph_nearest(gfx, 1) (the message glyph
 * strips: their packets set TEX1_1 = 0), and modulated by `rgba` (TFX
 * modulate), standard alpha blend. Counts against its
 * own EM_GFX_OVERLAY_MAX quad budget; glyph quads flush in one draw
 * LAST in the overlay pass (text composites over panels/gauges AND
 * decor sprites queued the same frame). No-op without a registered
 * texture. */
void em_gfx_overlay_glyph(EmGfx *gfx, float x, float y, float w, float h,
                          float u0, float v0, float u1, float v1,
                          const float rgba[4]);

/* The font quads queued after this call sample NEAREST (on != 0) or
 * bilinear (0, the default; reset at every begin_frame). The message
 * glyph strips of 001CC3B0 set it: their prebuilt packets D_002510C0 and
 * D_00251140 write TEX1_1 = 0 (MMAG and MMIN nearest) before the passes
 * (docs/MESSAGE_GLYPH.md "The draw boundary"). */
void em_gfx_overlay_glyph_nearest(EmGfx *gfx, int on);

/* One column run of a message glyph strip's sprite pass (001CC3B0's
 * passes, em_hud_glyph_strip), drawn as the GS draws it into the field
 * (docs/GS_EXACT.md 3.4, 10.4): the sprite's corners and UV as its packet
 * gives them, X in 1/16 pixel from OFX 1792 (0x7000) and Y in 1/16 line
 * from OFY 1936.0 (0x7900), U and V in 1/16 texel of the strip. Every
 * field pixel (x, y) takes the GS sample at the integer point of its row
 * under the field's draw offset (OFY 1936.5 on a half-line field: the
 * line the overlay pass is placed at): covered when x0 <= 16 x < x1 and
 * y0 <= 16 y (+ 8 on a half line) < y1; its U and V the floor of the
 * exact affine values in 1/16 texel (the column and row rules of 3.4 for
 * these dyadic row gradients); the strip texel (U >> 4, V >> 4) is drawn
 * when its column lies in [col0, col1) and its row below `rows`, from the
 * font sheet at (column + atlas_du, row + atlas_dv), nearest (the passes
 * set TEX1_1 = 0): a texel the sheet covers is `ink` (the CLUT colour of
 * the strip's ink texels, RGBA with 1.0 for the GS's 0x80), any other the
 * CLUT's transparent entry 0; modulated by `rgba`, standard alpha blend.
 * Queued with the font quads (their order and budget). The overlay canvas
 * must be the 512x448 one (em_gfx_overlay_canvas). */
typedef struct {
    int32_t x0, x1, y0, y1;
    int32_t u0, u1, v0, v1;
    int32_t col0, col1;
    int32_t atlas_du, atlas_dv;
    int32_t rows;
    float ink[4];
} EmGfxGsGlyph;
void em_gfx_overlay_glyph_gs(EmGfx *gfx, const EmGfxGsGlyph *q, const float rgba[4]);

/* Same font quad, with its top edge shifted right by top_skew pixels.
 * Original 001CC3B0 uses this parallelogram for message markup tag 3. */
void em_gfx_overlay_glyph_skew(EmGfx *gfx, float x, float y, float w, float h,
                              float top_skew,
                              float u0, float v0, float u1, float v1,
                              const float rgba[4]);

/* Queue one TEXTURED overlay quad sampling the UI-DECOR slot — same
 * parameters, sampling and blend as em_gfx_overlay_glyph, own
 * EM_GFX_DECOR_MAX quad budget. Decor records preserve their submission
 * and blend order after untextured overlay primitives and before glyphs.
 * Original untextured Gouraud UI geometry also uses this ordered queue
 * through a white helper texel. No-op without
 * a registered UI texture. */
void em_gfx_overlay_sprite(EmGfx *gfx, float x, float y, float w, float h,
                           float u0, float v0, float u1, float v1,
                           const float rgba[4]);

/* Original00207D00 UI modes. Mixed calls preserve sprite submission order,
 * including clamps between additive/subtractive draws. Subtract and opaque
 * retain the original TEST alpha>0 cutout; opaque replaces destination RGBA. */
typedef enum {
    EM_GFX_UI_ALPHA=0,    /* GS ALPHA44: Cs*As+Cd*(1-As) */
    EM_GFX_UI_ADD=1,      /* GS ALPHA68/FIX80: Cs+Cd */
    EM_GFX_UI_SUBTRACT=2, /* GS ALPHA62/FIX80: Cd-Cs */
    EM_GFX_UI_OPAQUE=3    /* GS ALPHAA8/FIX80: Cs */
} EmGfxOverlayBlend;
void em_gfx_overlay_sprite_blend(EmGfx *gfx,float x,float y,float w,float h,
    float u0,float v0,float u1,float v1,const float rgba[4],EmGfxOverlayBlend blend);

/* One Gouraud triangle in the same ordered decor stream. Sampling one
 * white atlas texel carries an originally untextured GS triangle without
 * changing its per-vertex color or blend mode. Returns0 on queue failure. */
int em_gfx_overlay_triangle(EmGfx *gfx, const float xy[3][2],
    const float rgba[3][4], float white_u, float white_v, EmGfxOverlayBlend blend);

/* --- overlay BACKDROP layer (the animated UI background) -------------- */

/* The engine draws every status/UI screen over an ANIMATED FULL-SCREEN
 * BACKGROUND (the universal drawer func_0020A7A0: scrolling tiled +
 * zooming layers of one per-screen 128x64 texture over the black
 * UI-camera frame) BEFORE the screen's panels — FINDINGS.md "STATUS
 * SCREEN BACKGROUND". The overlay pass's fixed flush order (untextured
 * -> sprites -> glyphs) cannot put a textured layer UNDER the untextured
 * panels, so the backdrop is its own bottom queue: the backdrop fill +
 * backdrop quads flush FIRST in the overlay sequence, before everything
 * else queued this frame. With nothing queued the pass does not run. */

/* Per-frame backdrop quad budget (the background pass is ~40 tiles). */
#define EM_GFX_BACKDROP_MAX 64

/* Queue a full-FRAME solid fill at the very bottom of the overlay pass —
 * the black frame behind the background layers. Drawn before any
 * backdrop quads, covering the whole drawable. One per frame (the last
 * call wins). */
void em_gfx_overlay_backdrop_fill(EmGfx *gfx, const float rgba[4]);

/* Queue one TEXTURED backdrop quad sampling the UI-DECOR slot — same
 * parameters, sampling and blend as em_gfx_overlay_sprite, but flushed
 * FIRST in the overlay pass (under the untextured primitives, the decor
 * sprites and the glyphs), after the backdrop fill. Own
 * EM_GFX_BACKDROP_MAX quad budget. No-op without a registered UI
 * texture. */
void em_gfx_overlay_backdrop(EmGfx *gfx, float x, float y, float w, float h,
                             float u0, float v0, float u1, float v1,
                             const float rgba[4]);

/* The ordered 2D layer: draw the backdrop fill and quads queued so far
 * NOW, in call order with the frame's 3D draws, instead of at the start
 * of end_frame's overlay pass. The status hub needs it: 0020CDC0 phase 1
 * step 1 emits 0020A7A0's background sprites, then 001B0000's model
 * packets (the menu player and the equipment models, drawn with
 * em_gfx_draw_skinned right after this call), then 00209DF0's 2D layer
 * (the ordinary overlay queues, still flushed by end_frame after every 3D
 * draw). Depth is neither tested nor written, so the models composite
 * over the backdrop. The flushed queues are empty afterwards, so
 * end_frame does not draw them twice. No-op outside begin/end_frame or
 * with nothing queued. */
void em_gfx_overlay_backdrop_flush(EmGfx *gfx);

/* The whole ordered 2D layer so far: em_gfx_overlay_backdrop_flush, then
 * the UI decor queue (sprites, rectangles and triangles, in call order)
 * drawn NOW; glyphs stay in end_frame's pass. The status MAP page needs it:
 * 0020F950 puts its frame sprites, then 001B0000's model packets, then its
 * markers on one GS list (slot 1), so the models (em_gfx_draw_skinned right
 * after this call) composite over the sprites and the later overlays over
 * the models. Depth is neither tested nor written by the flushed quads. The
 * flushed queues are empty afterwards. No-op outside begin/end_frame. */
void em_gfx_overlay_decor_flush(EmGfx *gfx);

/* A scissor for the following 3D draws: rect = x0, y0, x1, y1 (half-open)
 * on the current overlay canvas (em_gfx_overlay_canvas); NULL restores the
 * whole game frame (begin_frame's). The status MAP page's SCISSOR_1
 * (00207D90) also clips its models, which share the page's GS list. An
 * empty rect is the caller's to skip (the backend keeps at least a pixel). */
void em_gfx_draw_scissor(EmGfx *gfx, const float rect[4]);

/* --- Forward spot term ---------------------------------------------------- */

/* Set THIS frame's single forward SPOT LIGHT, applied only by the baked
 * vertex-colour LEVEL path of the skinned draws (mesh flag
 * EM_GFX_MESH_VCOLOR); normal-carrying (actor) draws never take it. Reset
 * OFF at em_gfx_begin_frame; with no call the frame output is
 * bit-identical (the shader adds exactly 0). `pos` / `dir` world space
 * (dir normalised by the caller); `rgb` the light colour (components may
 * exceed 1); `range` the falloff distance (quadratic fade to 0);
 * `cos_inner` / `cos_outer` the cone (full inside cos_inner, smoothstep
 * to 0 at cos_outer).
 *
 * A port stand-in, not a translation: the original lights no level
 * geometry dynamically (func_001D89D0's per-actor light matrix lights
 * characters only). Its one remaining user is the menu turntable's
 * rig-less fill (em_render_frame.c, a scene without a room rig). The gun
 * light no longer feeds it: the lamp is the original's since 2026-10-02
 * (00187780's flare 00187690; its cone 001D9530 is skipped in AREA11 by
 * D_008106C8's 0x20000000; AIM_FIRE.md section 10). */
void em_gfx_spot_light(EmGfx *gfx, const float pos[3], const float dir[3],
                       const float rgb[3], float range,
                       float cos_inner, float cos_outer);

/* --- Character light rig (the per-actor VU1 light matrix) -------------- */

/* The native translation of the engine's per-actor lighting model
 * (decomp FINDINGS "PER-ROOM LIGHT RIGS DECODED", 2026-06-11).
 *
 * PROVENANCE, SPLIT (audit-2, 2026-07-31 — the previous audit deferred
 * this and mis-attributed the EE side):
 *   SOURCE-DERIVED. The EE half IS recovered, and it is NOT
 *   func_001D89D0. Correcting that attribution:
 *     - func_001D7B30 (BYTE-MATCHED) is the ROOM-RIG LOOKUP: a linear
 *       search of D_00251C50 for the first of up to 0x2D entries of
 *       stride 0x78 whose first word equals the area key
 *       ((D_00810700 << 8) + D_00810701, or 0xF00 when func_001D2910(8)
 *       is nonzero); NO MATCH FALLS BACK TO THE TABLE BASE rather than
 *       failing — so every area always gets a rig.
 *     - func_001D8130 (BYTE-MATCHED) loads it: 22 floats from that
 *       entry into the active record D_00275688 = &D_00817BC0, zeroing
 *       +0xB0 and writing 128.0f at +0x12C (the modulate identity the
 *       0..128 scale below refers to).
 *     - func_001D8340 (BYTE-MATCHED) composes the rig: THREE slots of
 *       stride 0x10; slot 0 with the live flag set folds the inverted
 *       D_00810610 matrix into its quat (the CAMERA fill), slots 1-2
 *       take the rig eulers; then it scans the 32-entry, 0x80-stride
 *       dynamic pool at D_00275670 and, per entry with weight
 *       (+0x24C) > 0, accumulates a direction and a colour from that
 *       light's position (+0x10) and colour (+0x20).
 *     - func_001D7FA0 (BYTE-MATCHED) registers those dynamic point
 *       lights and caps the pool at 32 verbatim: `if (idx >= 0x20)
 *       return -1;`. So "3 light slots" and "<=32 dynamic point
 *       lights" are engine truth, not observation.
 *     - func_001D89D0 (NEARMISS) is the per-MODE DISPATCHER that drives
 *       all of the above (modes 1/3/4/5/6 tail into func_001D8C30;
 *       the default mode runs the load/compose chain). Calling it "the
 *       rig builder" was wrong: it never touches D_00251C50 or the
 *       light pool itself.
 *   NOT SOURCE-DERIVED. The EQUATIONS below still are not: they are
 *   read out of VU1 MICROCODE at 0x23C780, a separate ISA the decomp
 *   does not target, and there is no Extermination/src/func_*.c for the
 *   kernel. Treat them as MICROCODE-OBSERVED: the
 *   skinning kernel (VU1 0x23C780) lights every CHARACTER vertex as
 *
 *   I_i  = max(dot(dir_i, N), 0)            (3 light slots)
 *   rgb  = min(amb + sum I_i * col_i, 255)  (col/amb on the 0..128
 *   shade = tex * rgb / 128                  GS-modulate scale)
 *
 * from the 4-qw color matrix at VU1 dmem 0x3F5 + the direction rows
 * folded into each node's normal matrix (fed by the EE chain named
 * above: func_001D7B30 room-rig lookup -> func_001D8130 load ->
 * func_001D8340 camera fill in slot 0 + dynamic point-light fold).
 * The "3 light slots" here is func_001D8340's own slot count.
 * The CALLER composes the rig per draw (em_game's LIGHTING
 * hunks own the room-rig lookup, the camera-fill rotation and the
 * lamp fold — the engine does all three on the EE/VU0 too); this
 * struct is the composed, world-space result.
 *
 * dir rows are world-space (not necessarily unit — the engine's slot-0
 * fold normalizes, slots 1/2 come unit from the rig table); col/amb on
 * the engine 0..128 scale (128 = modulate identity; values above 128
 * over-brighten toward the 255 clamp, exactly the GS headroom).
 *
 * CALLER CONTRACT (verified per vertex against executed 001D89D0 and the
 * captured AREA11 DMA units, tools/test_actor_lighting_reference.py,
 * docs/ACTOR_LIGHTING.md): the rig is the bound 001D89D0's output
 * (em_actor_light_001D89D0, the one translation, with 001D8270's gate,
 * 001D8690's actor RGB, the glow and 001D8C30's modes inside it), as
 * em_status_models derives it:
 *   - dir rows = A's three columns (the slot directions);
 *   - col rows = B's three colour rows;
 *   - amb = B's ambient row less the 8388608 bias (em_lighting_matrices
 *     adds it back exactly);
 *   - every normal-carrying mesh vertex is lit with its own node's world
 *     matrix (the palette slot the vertex names).
 * In the first level only the status hub's (001CB4F0) and the MAP page's
 * (001CB480) models take this path; em_render_frame.c's char_rig_build
 * (no gate, no actor RGB, no glow) faults there. */
typedef struct {
    float dir[3][4];   /* light directions, slots 0..2 (w unused) */
    float col[3][4];   /* light colors, 0..128 scale (w unused)   */
    float amb[4];      /* ambient row, 0..128 scale (w unused)    */
} EmGfxCharRig;

/* Set the rig consumed by SUBSEQUENT skinned draws' character path
 * (mesh without EM_GFX_MESH_VCOLOR; the baked-vertex-color LEVEL path
 * and the glow pass never take it — engine truth: level geometry is
 * never dynamically lit). NULL disables it again. Reset to NULL at
 * em_gfx_begin_frame. A normal-carrying mesh drawn without a rig is NOT
 * drawn (its opaque set is rejected; the diagnostic prints once per
 * mesh): the original always has a rig (001D7B30 falls back to table
 * entry 0), and the former rig-less 0.30 + 0.70*N.L stand-in was
 * invented (H18). The
 * flashlight spot applies only to the LEVEL path. */
void em_gfx_char_rig(EmGfx *gfx, const EmGfxCharRig *rig);

/* Original faces use 001D88B0: camera fill enabled, dynamic light folding
 * disabled. Publish this after the body rig for a mesh with FACE_LIGHT
 * vertices. Setting the body rig clears this override. */
void em_gfx_char_face_rig(EmGfx *gfx, const EmGfxCharRig *rig);

/* --- Distance fog (the per-area GS fog) -------------------------------- */

/* The native translation of the engine's GS distance fog
 * (src/gfx/metal/em_fog_gs.h has the full original chain). 001D8FD0 reads
 * the per-area 0x78-byte record from D_00251C50 — rec+4/+8 = fog near/far,
 * rec+0xC/10/14 = fog colour ints — and 0021B970/0021B920 store the VU
 * coefficients A = 255*far/(far-near), B = -255/(far-near) at ctx+0xA0,
 * while 0021BA80 packs the ints into GS FOGCOL (0..255 framebuffer
 * units). The VU1 kernel at 0023C780 computes F = clamp(A + B*clip_w,
 * 0, 255) per VERTEX and writes floor(F) into XYZF2; the GS interpolates
 * F across the primitive and blends out = FOGCOL + ((Cs - FOGCOL) * F >> 8)
 * (measured: em_fog_gs_blend, docs/GS_EXACT.md 5.2).
 * AREA-11 (key 0x0B00) uses near = -209, far = 304, FOGCOL (48,48,48).
 * The NEGATIVE near means geometry at the camera (clip_w = 0) is already
 * partly fogged (F = A ~ 151); the near term is not clamped to 0. clip_w
 * is the port's clip-space w (the GS-shaped projection), so the vertex
 * shader evaluates F from it directly.
 *
 * Per-frame state (like em_gfx_spot_light), reset OFF at begin_frame:
 * applies to BOTH the LEVEL path (baked vertex color) and the CHARACTER
 * path of the skinned shader. `rgb` is FOGCOL in 0..255 GS units; the
 * backend stores channel / 255 (em_fog_gs_color_unit). A scene with NO
 * fog record never calls this, so fog-less scenes (office, drawbridge)
 * stay byte-identical. Checked by tools/test_area11_fog_reference.py. */
void em_gfx_fog(EmGfx *gfx, float near_z, float far_z, const float rgb[3]);

/* The same fog from the coefficients themselves: coef = (A, B) as the
 * render context holds them (+0xA8 / +0xAC, the pair 001D30A0 copies into
 * the skin records the VU1 kernel reads) and rgb = FOGCOL in 0..255 GS units
 * (context +0xB0, the GS block 001D1C50 REFs). The first level's world
 * frames use this (em_rcl_frame_fog); em_gfx_fog stays for scenes without
 * the render context. */
void em_gfx_fog_coefficients(EmGfx *gfx, const float coef[2], const float rgb[3]);

/* Disable distance fog again (begin_frame also resets to OFF). Fog-off
 * frames run the EXACT pre-fog shader arithmetic — byte-identical. */
void em_gfx_fog_off(EmGfx *gfx);

/* --- Player drop shadow: the GS side of 001DA6A0 ------------------------ */

/* The draws the original chain 001DA6A0 builds (docs/SHADOW_ORIGINAL.md,
 * src/gfx/metal/em_shadow_gs.h for the register values and the kernel
 * arithmetic). src/game/em_shadow_original computes every input; each
 * call below is one of its workers and must be made in its worker order,
 * inside a frame, after the level and the walked actors and before the
 * player's own draw (gameplay 001AE5E0 calls 001DA6A0 at 0x1AE654 after
 * 001AFD70(0)):
 *
 *   w_alpha_clear      -> em_gfx_shadow_alpha_clear
 *   w_box (x2)         -> em_gfx_shadow_box
 *   w_silhouette       -> em_gfx_shadow_silhouette
 *   w_receiver_begin   -> em_gfx_shadow_receiver_begin
 *   w_receiver (each)  -> em_gfx_shadow_receiver(gfx, strips, object->cls)
 *   w_receiver_end     -> em_gfx_shadow_receiver_end
 *
 * The guard-band clip kernels 00239C90 (run by 001DA310 after every box)
 * and 0023E8A0 (001D5C80's re-pass of a class-2 receiver: 001D4FB0,
 * 001D1F80(0,2,6), 001D4B50, 001D4CD0) are translated in
 * src/game/em_vu1_shadow_clip.h. em_gfx_shadow_box and a class-2
 * em_gfx_shadow_receiver run them on the CPU and draw what they kick after
 * the kernel's own triangles; a class 0/1 receiver has no re-pass and never
 * draws those triangles.
 *
 * Original matrices are passed as the 16 floats of their memory (rows
 * contiguous, row-vector convention, exactly as em_shadow_original's plan
 * holds them). The box and the receivers are positioned from the words
 * their kernels kick (GS X / Y through em_background_gs_ndc, Z through the
 * object units' depth mapping, w = 1), as the static world's triangles
 * are (em_gfx_gs_opaque): a receiver meets the level surface it shades at
 * the same depth, and the box's faces meet the level's depth as the GS
 * compares them. `viewproj` (the frame's native column-major P*V) is kept
 * in the calls for the callers; no pass positions a vertex with it any
 * more. Every call returns 0, or -1
 * when it cannot draw exactly what the original draws (outside a frame, a
 * missing input, a GPU without framebuffer fetch, receivers without the
 * frame's fog, a clip-kernel fault, the per-frame
 * target budget); the reason is printed once per session. There is no
 * stand-in: a caller turns -1 into its fault. */

/* The VU1 vertex lists of the original models: `qw3` holds vertex_count
 * position qwords in kick order (x, y, z as floats, then the vertex's data
 * word, whose bits carry the ADC flags and whose float value is the strip
 * winding sign); every EM_GFX_SHADOW_BATCH vertices are one GS packet of
 * the kernel (NLOOP 32). */
#define EM_GFX_SHADOW_BATCH 32u
#define EM_GFX_SHADOW_TARGET_MAX 8u   /* silhouettes per frame */
typedef struct {
    const float *qw3;
    uint32_t vertex_count;   /* a multiple of EM_GFX_SHADOW_BATCH */
} EmGfxShadowStrips;

/* 001DA290: destination alpha of the whole game frame becomes 0; colour
 * and depth are kept. */
int em_gfx_shadow_alpha_clear(EmGfx *gfx);

/* 001DA310: one box model (the chunk27 library model 0x14 or 0x15, as
 * its original strips) through kernel 00237180's cull: its triangles
 * write destination alpha = the A byte of `rgbaq` where they lie in front
 * of the frame's depth (GEQUAL, no depth write); colour is kept. `world`
 * is the box plan's W (placement, not needed: the kicked words place the
 * triangles), `clip` its (W x V) x P (the kernel's dmem 0..3, which decides
 * the cull and the words), then 00239C90's clipped triangles.
 * Returns -1 only when a kernel faults (a strip start that would need
 * another program's registers, an FTOI outside int32) or a data word names
 * a matrix other than dmem 0. */
int em_gfx_shadow_box(EmGfx *gfx, const EmGfxShadowStrips *model,
                      const float world[16], const float clip[16],
                      uint32_t rgbaq, const float viewproj[16]);

/* 001D9EE0: clear a 128x128 target to (128,128,128,0) and draw the proxy
 * mesh in it with the flat colour (128,255,255,255): vertex i of `verts`
 * (EMDL records, EM_GFX_VERT_BONE_MASK = node slot) goes through
 * node[slot] (+0x90 of the actor's node, row-vector 16 floats) x `vp`
 * (D_70003AC0 of the call) exactly as 001C7420 + kernel 0023C750 compute
 * it, then to the GS 12.4 grid; triangles with a vertex outside the
 * kernel's guard band are not drawn (kernel ADC). The receivers of this
 * frame's next em_gfx_shadow_receiver_begin sample this target. */
int em_gfx_shadow_silhouette(EmGfx *gfx, const float *verts, uint32_t vert_count,
                             const uint32_t *indices, uint32_t index_count,
                             const float *nodes, uint32_t node_count,
                             const float vp[16]);

/* 001D4CD0: bind the receiver pass. `uv` = ctx+0x24B0 (dmem 8), `camera`
 * = D_70003AC0 (dmem 0; it gives Q and fog F per vertex). Needs the
 * frame's em_gfx_fog (the template fog row and FOGCOL). */
int em_gfx_shadow_receiver_begin(EmGfx *gfx, const float uv[16],
                                 const float camera[16],
                                 const float viewproj[16]);

/* 001D4FB0 for one receiver object of class `cls` (em_shadow_original's
 * receiver clip class: 0 on screen, 1 inside the guard band, 2 leaving
 * it): redraw the level object's original strips with kernel 0023C200's
 * per-vertex ST,
 * RGBAQ (0,0,0,A) and F, sampling the silhouette target with the GS pixel
 * pipeline: bilinear MODULATE, fog, alpha test A > 0, destination alpha
 * bit 7 set, depth GEQUAL without write, Cv = (Cs - Cd) * As >> 7 + Cd,
 * written alpha As. The positions are the kicked XYZF2 words (the level's
 * own words for the same vertex: the same camera D_70003AC0 and the same
 * arithmetic), so the level's depth passes; S, T and Q are interpolated
 * screen-linearly and divided per pixel (the GS's STQ). Triangles with a vertex outside the guard band are not
 * drawn by 0023C200; for cls 2 the original then runs 0023E8A0 over the
 * same strips, and its clipped triangles are drawn after the object's own
 * (-1 only on the faults named for the box). cls > 2 returns -1. */
int em_gfx_shadow_receiver(EmGfx *gfx, const EmGfxShadowStrips *object,
                           uint32_t cls);

/* 001D1FF0(0, 1): end the receiver pass. */
int em_gfx_shadow_receiver_end(EmGfx *gfx);

/* Test hook: after em_gfx_end_frame, copy the last silhouette target of
 * that frame as 128x128 RGBA8 rows (target pixel (x, y) = GS window
 * (1984 + x, 1984 + y)). Returns 0, or -1 when no silhouette was drawn. */
int em_gfx_shadow_target_read(EmGfx *gfx, uint8_t *rgba);

/* --- The chain page D_007635C0: GS primitives (docs/CHAIN_PAGE.md) --------
 * em_chain_page (src/game/em_chain_page.h) walks the page 001CB800 spliced
 * at the frame close exactly as the DMA does, runs its VIF codes, the two
 * VU1 programs it CALLs (em_vu1_page_programs.h) and its GIF packets, and
 * hands the renderer every primitive the GS would draw, in GS order: the
 * PRIM register, the drawing state the page set before it and its
 * vertices (the register words, verbatim). The effects, head sprites,
 * glint, glow markers, ring lanes and the 0015BF90 drop-shadow decal all
 * reach the GS this way. */
typedef struct {
    uint16_t x, y;         /* XYZF2 / XYZ2 X, Y (12.4, primitive space)       */
    uint32_t z;            /* XYZF2: 24 bits; XYZ2: 32 bits                   */
    uint8_t f;             /* XYZF2 F (XYZ2: 0, and `has_f` 0)                */
    uint8_t has_f;
    uint8_t rgba[4];       /* RGBAQ R, G, B, A                                */
    uint32_t q;            /* RGBAQ Q (binary32 word; PACKED ST sets it)       */
    uint32_t s, t;         /* ST (binary32 words)                             */
    uint16_t u, v;         /* UV (14 bits)                                    */
} EmGfxGsVertex;

/* EmGfxGsPrim.set bits: the state registers the page wrote before the
 * primitive (a register the page never wrote is the frame's, which the
 * renderer does not model: a primitive that needs one it lacks is not
 * drawn and faults). */
#define EM_GFX_GS_TEX0     0x01u
#define EM_GFX_GS_CLAMP    0x02u
#define EM_GFX_GS_TEX1     0x04u
#define EM_GFX_GS_ALPHA    0x08u
#define EM_GFX_GS_TEST     0x10u
#define EM_GFX_GS_COLCLAMP 0x20u
typedef struct {
    uint32_t prim;         /* PRIM (11 bits): type 0..6, IIP, TME, FGE, ABE,
                              AA1, FST, CTXT, FIX                             */
    uint32_t set;          /* EM_GFX_GS_* of the fields below                */
    uint64_t tex0, clamp, tex1, alpha, test, colclamp;
    uint32_t count;        /* 1 point, 2 line / sprite, 3 triangle            */
    EmGfxGsVertex v[3];
} EmGfxGsPrim;

/* Draw `count` primitives in order with the GS pixel path of the states the
 * captured pages hold (docs/CHAIN_PAGE.md section 5):
 *   PRIM      lines of a line strip (IIP 1, untextured); triangles (of a fan
 *             or strip; IIP 1, TME); sprites (TME): the GS sprite takes Z,
 *             F and RGBA from its second vertex and S / Q, T / Q at each
 *             corner; FST 0 (STQ) only, CTXT 0, AA1 0, FIX 0;
 *   texture   the TEX0 through em_gfx_gs_texture (PSMT4 / PSMT8 through a
 *             CT32 CLUT, TCC 1), TFX MODULATE, TEX1 0x60 (bilinear, GS
 *             4-bit weights), CLAMP 0 (REPEAT);
 *   fog       FGE: FOGCOL + ((C - FOGCOL) * F >> 8) (the measured rule,
 *             em_fog_gs_blend) with the frame's FOGCOL;
 *   test      TEST 0x53001 (alpha NEVER with AFAIL RGB_ONLY: RGB written, no
 *             alpha and no Z; depth GEQUAL);
 *   blend     ABE with ALPHA 0x44 ((Cs - Cd) * As >> 7 + Cd) or
 *             0x8000000068 (Cs * 0x80 >> 7 + Cd), COLCLAMP 1, on the frame
 *             pixel (framebuffer fetch).
 * X / Y go through the object units' GS-to-NDC mapping and Z through their
 * depth mapping. Returns 0, or -1 when a primitive needs anything else (the
 * reason is printed once): there is no stand-in. */
int em_gfx_gs_prims(EmGfx *gfx, const EmGfxGsPrim *prims, uint32_t count);

/* --- Level background (the textured "sky" grid behind the level) ------- */

/* The original does not clear the colour buffer per frame (the frame
 * clear 001D2300 REFs is a Z-only sprite). Behind the level it draws a
 * full-screen textured grid first in the world chain: 001E1E60 (render
 * channel 3, CALLed by 001D2300 right after the Z clear) uploads the
 * camera matrix and grid constants, and the VU1 grid program 0x0023C990
 * turns them into 31 triangle strips whose ST come from the view direction
 * of each grid point (docs/BACKGROUND.md). The game walks that list
 * (em_background_live: em_chain_page's call mode and the program's
 * translation, em_vu1_grid_program_mscal) and hands the triangles here.
 *
 * em_gfx_background_load reads the asset the decomp's
 * `export_level.py --background` writes (the scene manifest's
 * `background <file>` line: its texels, the disc's, and the GS state the
 * list must draw with) and returns 0, or a negative value when the file is
 * missing or invalid, or when its GS state is one the backend does not
 * reproduce (src/gfx/metal/em_background_gs.h; the reason is printed). It
 * replaces any previous background. unload drops it (scene switch to an
 * area without one). ready reports whether one is loaded. */
int  em_gfx_background_load(EmGfx *gfx, const char *path);
void em_gfx_background_unload(EmGfx *gfx);
int  em_gfx_background_ready(EmGfx *gfx);
/* The loaded asset's GS state (its TEX0 and RGBAQ colour word) for the
 * caller's check against the render context (ctx+0x1D0 / ctx+0x1C0, which
 * 001C1F50's 001E2260 / 001E2270 store). 1, or 0 when none is loaded. */
int  em_gfx_background_state(EmGfx *gfx, uint64_t *tex0, uint32_t *rgbaq);

/* Draw the grid's triangles now, in order, with the loaded asset's texels
 * and state. Called once per world frame BEFORE any other 3D draw (the
 * original draws it first and later draws cover it); it tests and writes
 * no depth (TEST ZTST ALWAYS, ZBUF ZMSK 1, which the asset carries and the
 * walk checks). Each primitive must be a triangle with the asset's PRIM,
 * TEX0, CLAMP_1, TEX1_1 and TEST_1, the asset's RGBAQ colour and Q 1.0;
 * X / Y map through the GS pixel footprint (em_background_gs_ndc), S / T
 * are the register words. Returns 0, or -1 (no asset, or a primitive the
 * asset does not describe: the reason is printed, nothing is drawn). */
int em_gfx_background_prims(EmGfx *gfx, const EmGfxGsPrim *prims, uint32_t count);

/* --- Opaque class-0 GS triangles: the static world's run ------------------
 * em_static_world_draw (src/game/em_static_world_draw.h) walks the static
 * world's channel-0 run as the DMA sends it, runs the level kernel 00237180
 * and its guard-band clip kernel 00239C90 (their translations) and hands
 * the renderer every triangle the GS draws, in GS order, with the state in
 * force (docs/STATIC_WORLD.md section 7). Each primitive must be a
 * triangle (count 3) with PRIM type 3 or 4, IIP 1, TME 1, FGE 1, ABE 0,
 * AA1 0, FST 0, CTXT 0, and the GS state 001D1F80(0, 1, 0) sends (set 1,
 * class 0, em_object_unit_gs_state_check): TEST_1 0x5000D, TEX1_1 0x60,
 * CLAMP_1 0, COLCLAMP 1 (ZBUF ZMSK 0 is checked by the walk); its TEX0 must
 * be registered through em_gfx_object_texture with TCC 1 and TFX MODULATE
 * (0) or HIGHLIGHT (2). They draw with the object units' pixel path
 * (em_gfx_object_unit above: the same position and depth mapping, the
 * bilinear REPEAT sampling, the alpha test, the fog and no blending), with
 * the TEX0's texture function:
 *   MODULATE   Cv = min(Ct * Cf >> 7, 255), Av = min(At * Af >> 7, 255);
 *   HIGHLIGHT  as em_gfx_object_unit.
 * Returns 0, or -1 when a primitive needs anything else (the reason is
 * printed once): there is no stand-in. */
int em_gfx_gs_opaque(EmGfx *gfx, const EmGfxGsPrim *prims, uint32_t count);

/* The TEX0 -> texture binding of the chain page, as em_gfx_object_texture's
 * (CLD ignored; raw CLUT entries R, G, B, A with the GS alpha 0..0xFF; the
 * sizes 2^TW x 2^TH), for any TFX. Returns 0, or -1. */
int em_gfx_gs_texture(EmGfx *gfx, uint64_t tex0, const uint8_t *rgba, uint32_t width,
                      uint32_t height);

/* --- The GS frame: a frame the GS list draws whole (docs/LOAD_VEIL_PARTICLES.md) --
 * A frame whose whole image comes from its GS list (the load veil's: step
 * V's draw environment and clear, the veil's channel-0 packets, the empty
 * page and channel 1's environment REFs) is drawn at the GS's own
 * resolution into GS memory, then shown. em_chain_page's list mode walks
 * the list and hands every primitive with the environment the list set
 * before it (EmGfxGsEnv: context 1, and the context-2 registers slot 1's
 * letterbox and fade sprites draw with, which only the GS model path
 * replays).
 *
 * GS memory is modelled as surfaces: one per frame buffer base (FBP, FBW)
 * the list draws into, PSMCT32 only, width FBW * 64, height the SCISSOR's.
 * A texture read (TEX0 TBP0, TBW, PSMCT32) reads the surface of the same
 * byte address and buffer width (TBP0 * 256 == FBP * 8192, TBW == FBW):
 * the same pixels, as the GS's memory layout is the same for the same PSM
 * and width. Anything else faults. Surfaces persist across frames (GS
 * memory does). */
#define EM_GFX_GS_ENV_FRAME      0x001u
#define EM_GFX_GS_ENV_ZBUF       0x002u
#define EM_GFX_GS_ENV_XYOFFSET   0x004u
#define EM_GFX_GS_ENV_SCISSOR    0x008u
#define EM_GFX_GS_ENV_PRMODECONT 0x010u
#define EM_GFX_GS_ENV_DTHE       0x020u
#define EM_GFX_GS_ENV_FBA        0x040u
#define EM_GFX_GS_ENV_PABE       0x080u
#define EM_GFX_GS_ENV_TEXA       0x100u
#define EM_GFX_GS_ENV_SCANMSK    0x200u
/* Context 2 (PRIM CTXT 1: the letterbox bars and the fade, 001AEBE0 /
 * 001AEE70's sprites; GS_EXACT.md section 9 "Slot 1"): the _2 registers the
 * list wrote, replayed to the GS model only (the Metal list path refuses
 * CTXT 1). */
#define EM_GFX_GS_ENV_FRAME2     0x400u
#define EM_GFX_GS_ENV_ZBUF2      0x800u
#define EM_GFX_GS_ENV_XYOFFSET2  0x1000u
#define EM_GFX_GS_ENV_SCISSOR2   0x2000u
#define EM_GFX_GS_ENV_TEST2      0x4000u
#define EM_GFX_GS_ENV_ALPHA2     0x8000u
typedef struct {
    uint64_t frame, zbuf, xyoffset, scissor, prmodecont, dthe, fba, pabe, texa, scanmsk;
    uint64_t frame2, zbuf2, xyoffset2, scissor2, test2, alpha2;
    uint32_t set;          /* EM_GFX_GS_ENV_* the list wrote before the primitive */
} EmGfxGsEnv;

/* Draw `count` primitives in GS order into GS memory with the pixel path
 * of the GS (evaluated per pixel at the GS's integer sample points, window
 * position = XYZ - XYOFFSET, within SCISSOR):
 *   PRIM      points are refused; lines (Gouraud or flat), triangles of
 *             lists, strips and fans, sprites (colour, Z of the second
 *             vertex); TME with FST 0 (S / Q, T / Q per pixel) or FST 1
 *             (UV); CTXT 0, AA1 0; FGE refused;
 *   texture   a PSMCT32 surface (above); TFX MODULATE, DECAL, HIGHLIGHT,
 *             HIGHLIGHT2 with TCC; TEX1 MMAG == MMIN nearest or bilinear
 *             (GS 4-bit weights at U - 0.5), MXL 0; CLAMP_1 REPEAT, CLAMP,
 *             REGION_CLAMP, REGION_REPEAT on each texel coordinate;
 *   test      ATE with the eight ATST and the four AFAIL modes; DATE 0; Z
 *             test ALWAYS only (no primitive of such a frame depends on Z,
 *             so Z is not stored);
 *   blend     ABE: ((A - B) * C >> 7) + D with A, B, D in Cs / Cd / 0 and
 *             C in As / Ad / FIX; COLCLAMP clamp or wrap; FBA; FRAME's
 *             FBMSK; the written alpha is Af (PABE 0, DTHE 0, PRMODECONT 1,
 *             SCANMSK 0 required);
 * then show surface (display_frame's FBP, FBW) of the height display_scissor
 * gives in the frame's 4:3 game rectangle, nearest-neighbour (its rows
 * spread over the rectangle's height as every GS-mapped draw of the port).
 * Rasterization is Metal's at that resolution (float interpolation, Metal's
 * line rule), not the GS DDA. Returns 0, or -1 when a primitive or state is
 * outside the above (the reason is printed once): there is no stand-in. */
int em_gfx_gs_frame(EmGfx *gfx, const EmGfxGsPrim *prims, const EmGfxGsEnv *envs, uint32_t count,
                    uint64_t display_frame, uint64_t display_scissor);

/* The main loop's GS local -> host transfer (step K, 001D7410's Z read-back,
 * em_gs_world_store_image): rrw x rrh pixels of (sbp, sbw, spsm) at (ssax,
 * ssay) as the GS sends them, from the Original profile's GS frame after the
 * frames kicked so far are drawn. 0; 1 when no GS frame model draws the
 * world (it is off, or the headless raster skip: nothing written); -1. */
int em_gfx_gs_store_image(EmGfx *gfx, uint32_t sbp, uint32_t sbw, unsigned spsm, uint32_t ssax, uint32_t ssay,
                          uint32_t rrw, uint32_t rrh, uint8_t *out, size_t cap);

/* Test hook: after em_gfx_end_frame, copy `height` rows of the surface
 * (fbp, fbw) as RGBA8 (the GS bytes R, G, B, A), width fbw * 64. 0, or -1
 * (no such surface, or it is shorter). */
int em_gfx_gs_surface_read(EmGfx *gfx, uint32_t fbp, uint32_t fbw, uint32_t height, uint8_t *rgba);

/* --- Object units: the VU1 object kernel, its clip pass, the face morph -- */

/* One draw unit (docs/OWNER_DRAW.md sections 3 and 7) as the VU1 receives
 * it: the pieces its DMA tags upload, taken from the unit itself
 * (src/game/em_object_unit.h parses a unit into this form). A 001CA990 unit
 * CALLs the object kernel 0x0023C750 (and, when `clip`, the clip program
 * 0x002354A0 over the same blocks after it); a 001D3E40 face unit CALLs
 * the face morph program 0x0023C480. The backend runs the ORIGINAL
 * programs' translations on the CPU (src/game/em_vu1_object_kernel.h,
 * em_vu1_object_clip.h, em_vu1_face_morph.h; em_object_unit_run) and
 * rasterizes exactly the triangles they kick, in kick order:
 *   position  the kicked XYZF2 X, Y (GS 12.4, field window XYOFFSET (1792,
 *             1936)) mapped to NDC as em_background_gs_ndc does, and Z (24
 *             bits) turned into the port's depth for the same view depth;
 *   colour    the kicked RGBAQ bytes, Gouraud (screen-linear);
 *   texture   S, T, Q screen-linear with the per-pixel divide (GS STQ),
 *             the vertex's TEX0 through em_gfx_object_texture, GS bilinear
 *             (TEX1 0x60) with REPEAT (CLAMP 0), TFX HIGHLIGHT with TCC 1:
 *             Cv = min((Ct * Cf >> 7) + Af, 255), Av = min(At + Af, 255);
 *   test      TEST 0x5000D: alpha GREATER than 0 (fail KEEP), depth GEQUAL
 *             (the port's less-equal), depth written;
 *   fog       F screen-linear, Cv = FOGCOL + ((Cv - FOGCOL) * F >> 8) with
 *             the frame's FOGCOL (em_gfx_fog / em_gfx_fog_coefficients);
 *   blending  none (PRIM 0x03C / 0x03B, ABE 0); no face culling.
 * The GS state these assume is the class-0 set the unit's REF 9 names
 * (001D1F80(0, 1, 0): D_00815360, set 1 class 0 of 001D0F20's boot packets,
 * whose bytes are that set in every AREA11 capture); em_object_unit_parse
 * refuses a unit whose REF names another class.
 *
 * Returns 0, or -1 when it cannot draw exactly what the original draws
 * (outside a frame, a missing or malformed piece, a kernel fault, a GIF
 * template other than PRIM 0x03C, a TEX0 with no registered texture, no
 * frame fog while a vertex has F < 255); the reason is printed once per
 * reason. There is no stand-in: a caller turns -1 into its fault. */
#define EM_GFX_OBJECT_KERNEL 0x0023C750u   /* the object kernel CALL target */
#define EM_GFX_OBJECT_FACE   0x0023C480u   /* the face morph program CALL target */
#define EM_GFX_OBJECT_TEX_MAX 1024u        /* complete per-area texture catalogs */
typedef struct {
    uint32_t program;                /* EM_GFX_OBJECT_KERNEL or EM_GFX_OBJECT_FACE */
    const uint32_t *color;           /* 16 words: dmem 1013..1016 (the colour CNT) */
    const uint32_t *nodes;           /* 32 words per node: dmem 0 .. 8n-1 */
    uint32_t node_count;
    const uint32_t *weights;         /* face: 8 words, dmem 1011..1012 (001CB2C0's
                                        morph weights); NULL for the object kernel */
    const uint32_t *constants;       /* 28 words: dmem 1017..1023 (the skin record's
                                        UNPACK; dmem 1021 already replaced by the
                                        fog-off REF 2 row when the unit carries it) */
    const uint32_t *clip_constants;  /* skin record 1 (28 words, same rule), or NULL */
    const uint8_t *blocks;           /* the model REF target (model + 0x40, or the
                                        face resource + 0x40): block_count blocks of
                                        0x82 qwords (object) or 0x163 (face), VIF
                                        codes included */
    uint32_t block_count;
    uint32_t clip;                   /* object only: 001CA7B0 flags & 1, the
                                        0x002354A0 pass runs */
    uint32_t gs_class;               /* object only: 0, the GS state of
                                        001D1F80(0, 1, 0) (set 1 class 0) and the
                                        channel-0 skin records (template PRIM
                                        0x03C); 2, 001D1F80(3, 2, 2)'s set 2 class
                                        2 and the channel-3 skin records D_00816B40
                                        / D_00816E40 (PRIM 0x07C / 0x07B: ABE, the
                                        FIX 0x80 additive blend, no Z write), drawn
                                        on the chain page (CHAIN_PAGE.md section 6),
                                        never by em_gfx_object_unit; 1, AREA02's
                                        001D1F80(3, 2, 1) set 2 class 1 and the
                                        skin records D_00816D40 / D_00816E40 (ABE,
                                        ALPHA 0x44, no Z write), on the chain page
                                        as class 2; 3, 001CACC0's 001D1F80(3, 2, 3)
                                        set 2 class 3 and D_00816C40 / D_00816E40
                                        (ABE, ALPHA 0x8000000062: Cd - Cs, no Z
                                        write), on the chain page as class 2 */
} EmGfxObjectUnit;
int em_gfx_object_unit(EmGfx *gfx, const EmGfxObjectUnit *unit);

/* The TEX0 -> texture binding for object units and em_gfx_gs_opaque (TCC 1,
 * TFX MODULATE or HIGHLIGHT). `tex0` is the register
 * value with CLD (bits 61..63) ignored; `rgba` holds width x height texels,
 * rows top-down, each the CLUT entry's four bytes as GS memory holds them
 * (R, G, B and the GS alpha 0..0xFF, where 0x80 is 1.0: NOT rescaled). The
 * sizes must be 2^TW x 2^TH of the TEX0. Registering a TEX0 again replaces
 * its texture. Returns 0, or -1 (bad input, GPU allocation failure). */
int em_gfx_object_texture(EmGfx *gfx, uint64_t tex0, const uint8_t *rgba,
                          uint32_t width, uint32_t height);

/* Drop the shared object-unit / chain-page TEX0 registry at area resource
 * delivery. Other texture owners (UI, backdrop and GS surfaces) are
 * independent. Call before registering the delivered world's catalog,
 * outside a world draw. Returns 0, or -1 if the backend cannot do this. */
int em_gfx_world_textures_reset(EmGfx *gfx);

/* --- The Original profile's GS frame (src/gs/em_gs_world.h; docs/GS_EXACT.md
 * section 9) ---------------------------------------------------------------
 * With the GS frame enabled (the Original profile; em_settings.h), a world
 * frame is not drawn by the GPU: its GS draws (em_gfx_background_prims_env,
 * em_gfx_gs_opaque, em_gfx_object_unit, em_gfx_shadow_*, em_gfx_gs_prims and
 * the frame's FOGCOL) are recorded as the GS register writes they are and
 * run, at the kick, through the CPU GS model in strict mode, which draws the
 * 512x224 field into GS local memory exactly as the measured GS rules say.
 * The backend only presents that field (em_gfx_field_presentation) and
 * draws the 2D overlay pass over it. A list frame (em_gfx_gs_frame, the
 * load veil) runs through the same model. Without the GS frame (the
 * Enhanced profile, and the GPU fixtures) every call draws with the GPU as
 * documented above.
 *
 * The state blocks a world draw's list REFs are original memory the game
 * owns (the boot builder's GS blocks D_00275674 and the ELF's D_002531D0):
 * the backend reads them by address through `read`, at the addresses the
 * calls above name (D_00815360 for the class-0 set of em_gfx_gs_opaque and
 * em_gfx_object_unit; for the shadow D_00815E10 (2,9), D_00814DC0 (the
 * silhouette's set), D_00815C60 (2,6) and the CLAMP block D_008146C0;
 * D_002531D0, the alpha-clear strip). */
typedef const uint8_t *(*EmGfxGsRead)(void *ctx, uint32_t address, uint32_t size);
/* Enable (on != 0) or disable the GS frame. Enabling creates the model.
 * 0, or -1 (no memory, or a backend without it). */
int em_gfx_gs_world_enable(EmGfx *gfx, int on, EmGfxGsRead read, void *read_ctx);
int em_gfx_gs_world_enabled(EmGfx *gfx);
/* The headless raster skip (docs/PERFORMANCE.md P18; em_gs_world.h
 * em_gs_world_create_raster): raster 0, set before the GS frame is first
 * enabled, makes the model record and parse every frame without drawing
 * it; a picture read (em_gfx_gs_surface_read, em_gfx_shadow_target_read,
 * em_gfx_gs_field_read) or a capture of a GS frame then fail-stops. A
 * backend starts with the raster on; the game's main() sets the switch
 * (em_gs_world_raster_wanted). 0, or -1 (the model exists with the other
 * setting). */
int em_gfx_gs_world_raster(EmGfx *gfx, int raster);
/* Hold the presentation: 1 draws each frame as usual but takes no drawable and
 * shows nothing (the fast-forward start's window waits hidden, game/em_fast.h),
 * 0 presents again from the next frame. A headless backend never presents. */
void em_gfx_present_hold(EmGfx *gfx, int hold);
/* Install the GS memory image of the boot's library upload (the EMGM file
 * of tools/export_gs_memory.py: module 0x1B, which the port's boot does not
 * load) once. 0, or -1 (reported). */
int em_gfx_gs_memory_load(EmGfx *gfx, const char *path);
/* An upload the game's loader sends to the GS (the area load's A sections
 * at 001FFCD0 state 4, the player texture packet 00200890 at state 7): the
 * VIF1 source chain as delivered (em_gs_world_upload_chain). With the GS
 * frame enabled the model's local memory takes it; otherwise 0 (the GPU
 * path draws its textures from the exports). 0, or -1 (reported). */
int em_gfx_gs_upload(EmGfx *gfx, const uint8_t *chain, size_t bytes);
/* The frame being built is a world frame (the frame close's world flush,
 * 001D1EA0(1)): with the GS frame enabled its GS draws are recorded from
 * here to the kick. 1 (recording), 0 (the GS frame is off: the GPU draws),
 * -1 (a fault, reported: em_gfx_gs_world_fault). */
int em_gfx_gs_world_frame(EmGfx *gfx);
/* 1 while a world frame is being recorded for the GS frame (from
 * em_gfx_gs_world_frame to its kick or drop), else 0. */
int em_gfx_gs_world_recording(EmGfx *gfx);
/* The chain page's depth-of-field pass (001DDE10's slot-0xFFF CALL;
 * docs/CHAIN_PAGE.md section 6.2), walked by em_chain_page's pass mode, in
 * a recorded world frame: `count` primitives in GS order with the
 * environment the pass set before each (envs, EmGfxGsEnv, context 1: its
 * copy target's FRAME_1, ZBUF_1, XYOFFSET_1, SCISSOR_1, PRMODECONT, DTHE and
 * TEXA), and the pass's REFs of the frame's draw environment (001D1F20,
 * which the GS reads after the kick): again[k] (ascending, at most count) is
 * the index of the primitive before which the GS model sends the kick's
 * environment packet again (count: after the last). field_frame /
 * field_scissor are that environment block's FRAME_1 and SCISSOR_1 (bank A
 * of the GS blocks: constant per slot), the field the pass reads and blends
 * into: it is declared to the model first (em_gs_world_field_declare; the
 * kick checks it against its head). Everything else is em_gfx_gs_prims's
 * recording. Without the GS frame (the GPU renderer, the d3d12 / Vulkan
 * backends) the pass is not drawn: -1 (reported), and the caller walks over
 * it instead. 0, or -1. */
int em_gfx_gs_page_pass(EmGfx *gfx, const EmGfxGsPrim *prims, const EmGfxGsEnv *envs, uint32_t count,
                        const uint32_t *again, uint32_t again_count, uint64_t field_frame,
                        uint64_t field_scissor);
/* A list frame given as the GIF data of the whole kicked list, transfers
 * included (the status pages' frames: their lists are VIF DIRECT data only,
 * the glyph texel uploads in the list; docs/STATUS_FIELD.md section 3d), in
 * the Original profile's GS frame: em_gs_world_gif_frame (checked as a world
 * frame's draws are, run whole through the model, strict mode), its field
 * (display_frame's FBP, FBW; display_scissor's height) presented as a list
 * frame's, with the overlay pass over it at end_frame. Not inside a recorded
 * world frame. 0, or -1 (a fault, reported; also without the GS frame: the
 * GPU renderer and the d3d12 / Vulkan backends draw the pages themselves). */
int em_gfx_gs_gif_frame(EmGfx *gfx, const void *gif, size_t bytes, uint64_t display_frame,
                        uint64_t display_scissor);
/* Step V in a frame that presents no picture of its own (no GPU draw, no
 * world frame recorded, no list frame: the head-alone frames of
 * em_gfx_gs_head, the status screen's close frame with its transition
 * fade): the GIF data of the kicked list the port holds (the head, then slot
 * 1) through the Original profile's GS model onto its local memory alone
 * (em_gs_world_gif_memory); the field and what is presented stay as
 * em_gfx_gs_head decided. The original's GS runs every list, and a later
 * transfer out of local memory reads what it wrote (001D7410's Z read-back).
 * 0, 1 (nothing done: no GS frame, or the frame drew a picture), or -1 (a
 * fault, reported). */
int em_gfx_gs_memory_gif(EmGfx *gfx, const void *gif, size_t bytes);
/* 1 when em_gfx_gs_memory_gif would run this frame's list onto the GS
 * model's memory (a GS model, and a frame that drew no picture), else 0:
 * asked before the list is walked, so a frame that drew its picture some
 * other way (the GPU renderer's draws, a list frame, a world frame) is not
 * walked for a memory it does not reach (docs/GS_EXACT.md section 11). */
int em_gfx_gs_memory_wanted(EmGfx *gfx);
/* The recorded world frame is never kicked: the blocking movie 00203350
 * took the main iteration (001AAE40 with D_00821058 == 1), and after it
 * returns 001D1C10 runs 001D1AE0, which restarts the frame's list before
 * step V's 001D2300 kicks it, with render flag 4 (the movie frame) set.
 * The world draws recorded before the movie are dropped; nothing faults. */
void em_gfx_gs_world_drop(EmGfx *gfx);
/* Step V's kick of a recorded world frame: the GIF data of its draw
 * environment and clear (em_rcl_kick_head). Runs the frame through the
 * model; end_frame presents the field. 0 (done, or no world frame was
 * recorded), or -1 (a fault, reported). */
int em_gfx_gs_world_kick(EmGfx *gfx, const void *env, size_t env_bytes, const void *clear,
                         size_t clear_bytes);
/* Step V's kick in every iteration once the render context is bound, with
 * either renderer, before em_gfx_gs_world_kick: the GIF data of the kicked
 * list's head (its draw environment and clear, em_rcl_kick_head) and the
 * DISPFB2 of the display environment that scans the buffer the list draws
 * (the one D_00810E80 selects at the next step U; the head's FRAME_1 must
 * name that buffer, PSMCT32, at DBX = DBY = 0). The renderer keeps the last
 * frame it presented of each display buffer (the picture, and in the
 * Original profile the GS field with its half line and placement). A frame
 * that draws no picture (no GPU draw, no world frame recorded, no list
 * frame; the overlay pass does not count) whose head leaves the buffer's
 * colour (the head alone through the GS model, em_gs_head_probe: 001D2300's
 * Z-only clear) presents that buffer's last frame again, as the display
 * scans it: the picture drawn two iterations before, with the frame's own
 * overlay pass drawn over it at end_frame (the panel entry's letterbox
 * bars). A head that writes the colour must leave it black (the black
 * clear); that frame is presented as drawn. A list that CALLs the
 * background in such an iteration has it drawn before this call
 * (em_render_kick_background), so it is a drawn frame.
 * docs/GS_EXACT.md section 11 "Frames that draw nothing". 0, or -1 (a
 * fault, reported: a buffer the display does not scan, a buffer never
 * presented, a field the GS model no longer holds). */
int em_gfx_gs_head(EmGfx *gfx, const void *env, size_t env_bytes, const void *clear, size_t clear_bytes,
                   uint64_t dispfb);
/* EM_PRESENT_LOG's tag (a diagnostic): the frame loop's main-loop counter
 * at the frame's begin, written with the frame's line (em_gfx_metal.m). */
void em_gfx_present_tag(EmGfx *gfx, uint64_t tag);
/* The kicked list's slot-1 packets in a recorded world frame (main-loop
 * step V; em_status_gs_page em_sgp_world_slot1, docs/GS_EXACT.md section 9
 * "Slot 1"): em_gfx_gs_world_gif records register packets (PACKED, no
 * transfer) into the body before the kick (em_gs_world_gif); a stream with
 * transfers, REGLIST or IMAGE packets goes to em_gfx_gs_world_tail right
 * after the kick instead (em_gs_world_tail: the body drawn, then the stream
 * on the same model, the field read again). 0, or -1 (a fault, reported;
 * also on a backend without the GS frame). */
int em_gfx_gs_world_gif(EmGfx *gfx, const void *gif, size_t bytes);
int em_gfx_gs_world_tail(EmGfx *gfx, const void *gif, size_t bytes);
/* The latched fault of the GS frame (a refused primitive, a span fault, a
 * draw the GS frame cannot take), or NULL. */
const char *em_gfx_gs_world_fault(EmGfx *gfx);
/* The field the frame being ended presents (after the kick or a list
 * frame): rgba = 512 x 224 x 4 bytes (R, G, B, A as GS memory holds them),
 * *frame = its FRAME_1. 0, or -1 (this frame shows no GS field). */
int em_gfx_gs_field_read(EmGfx *gfx, uint8_t *rgba, uint64_t *frame);
/* The GS model's whole local memory after the frame being ended is drawn
 * (4 MiB in the GS's own layout, as a PCSX2 gs_vram holds it): a
 * comparison aid (EM_GS_DUMP_MEM, em_start_at.c). 0, or -1 (no model). */
int em_gfx_gs_memory_read(EmGfx *gfx, uint8_t *out);
/* The model's last frame (a diagnostic for the frame cost, EM_FRAME_TIMING):
 * its wall time, the busiest worker's and all workers' CPU time, the pixels
 * drawn, and the count of frames run so far. 0, or -1. */
typedef struct {
    double wall_ns, cpu_max_ns, cpu_sum_ns;
    uint64_t pixels, runs;
    uint32_t workers;
} EmGfxGsCost;
int em_gfx_gs_world_cost(EmGfx *gfx, EmGfxGsCost *out);
/* What the frame loop waited for at presentation (a diagnostic for
 * EM_FRAME_TIMING), totals since the backend was created: the time the game
 * thread was blocked acquiring a window drawable, the time it waited for the
 * GS model's field before committing a field frame, and the frames committed.
 * Headless runs acquire no drawable (display_wait_ns stays 0). 0, or -1. */
typedef struct {
    double display_wait_ns, field_wait_ns;
    uint64_t frames;
} EmGfxPresentCost;
int em_gfx_present_cost(EmGfx *gfx, EmGfxPresentCost *out);

/* em_gfx_background_prims with the environment the channel-3 list set before
 * each triangle (EmGfxGsEnv, em_chain_page's call mode: its ZBUF_1 ZMSK 1),
 * which the GS frame records. Without the GS frame it is
 * em_gfx_background_prims. */
int em_gfx_background_prims_env(EmGfx *gfx, const EmGfxGsPrim *prims, const EmGfxGsEnv *envs,
                                uint32_t count);

/* How the platform layer shows a 512x224 field at 4:3 (the Original
 * profile; the user's decision of 2026-10-09, docs/LAUNCHER_OPTIONS.md):
 * EM_GFX_FIELD_INTERLACED line-doubles each field to the 448 lines of the
 * picture and places it at its interlaced height: a field drawn with a
 * half-line OFY (step V's 1936.5) one line lower, decided per field from
 * the XYOFFSET_1 that drew it, so the half-line draw offset cancels; the
 * line it uncovers shows BGCOLOR. The picture is placed by the display
 * registers step U stored (em_gfx_gs_display_store; the options' SCREEN
 * ADJUST moves DISPLAY2 DX / DY), BGCOLOR where it uncovers the game
 * rectangle, the far edge cropped; the 2D overlay pass moves with it, on a
 * field frame with that field's line too (em_gs_display_viewport).
 * Nearest neighbour, no smoothing, no CRT simulation (src/gs/em_gs_display.h
 * is the mapping). It is the only mode. */
typedef enum {
    EM_GFX_FIELD_INTERLACED = 0
} EmGfxFieldPresentation;
void em_gfx_field_presentation(EmGfx *gfx, EmGfxFieldPresentation mode);

/* Main-loop step U's stores: 00100550 puts a display environment into the
 * GS privileged registers (PMODE 0x12000000, SMODE2 0x12000020, DISPFB1 /
 * DISPLAY1 0x12000070 / 80, DISPFB2 / DISPLAY2 0x12000090 / A0, EXTDATA
 * 0x120000C0, BGCOLOR 0x120000E0). The backend keeps them; with the GS
 * frame enabled (the Original profile) it places the picture by them
 * (src/gs/em_gs_display.h). 0, or -1 (another address). */
int em_gfx_gs_display_store(EmGfx *gfx, uint32_t address, uint64_t value);
/* The blocking movie (main-loop step M, 00203350, a boundary the port
 * replaces with its own movie presentation) takes the iteration: the
 * display is no longer what step U stored. The original's movie driver
 * stores its own environment (00205050: 001002E0 with offset 0, then
 * 00100550), so the movie shows at the default DX 636 / DY 50 with
 * BGCOLOR 0 whatever SCREEN ADJUST holds (docs/GS_EXACT.md section 11).
 * The stored registers are dropped and the frame's picture, from now on,
 * is not placed (the game rectangle as is, the default position) until
 * step U stores again. */
void em_gfx_gs_display_release(EmGfx *gfx);


/* End the frame: flush the overlay
 * (backdrop fill + backdrop quads, then untextured rects/arcs, then
 * decor sprites, then font glyphs, then the reverse-subtract rects —
 * the screen fade covers everything), then present the swapchain
 * image. */
void em_gfx_end_frame(EmGfx *gfx);

/* Capture the NEXT completed frame to a 24-bit BMP at `path`. Returns
 * immediately; the write happens inside that frame's end_frame. Intended
 * for headless verification (screenshot-based regression checks) — not a
 * gameplay feature. */
void em_gfx_request_capture(EmGfx *gfx, const char *path);

#ifdef __cplusplus
}
#endif

#endif /* EM_GFX_H */
