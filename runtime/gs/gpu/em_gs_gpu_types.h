/*
 * Origin: extermination-port/src/gs/gpu/em_gs_gpu_types.h @ aaa50ba1
 * Status: generic
 * Adapt:  Records shared by the packer (C) and the tile kernel (MSL). Keep 8-byte fields first
 *         so both languages lay them out alike.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gs_gpu_types - the records the GPU GS model's packer (C) and its tile
 * kernel (Metal) share (docs/GS_GPU_DESIGN.md section 18). Every field is a
 * 4- or 8-byte scalar, the 8-byte ones first, so both languages lay the
 * records out the same way (the host checks the sizes at start-up). */
#ifndef EM_GS_GPU_TYPES_H
#define EM_GS_GPU_TYPES_H
#include "em_gs_gpu_fx.h"

/* GState.flags */
#define GF_TME 1u
#define GF_FST 2u
#define GF_IIP 4u
#define GF_FOG 8u
#define GF_ABE 16u
#define GF_PABE 32u
#define GF_FBA 64u
#define GF_COLCLAMP 128u
#define GF_DATE 256u
#define GF_DATM 512u
#define GF_ZTE 1024u
#define GF_ZMSK 2048u
#define GF_BIL 4096u
#define GF_TCC 8192u
#define GF_AEM 16384u
#define GF_ATE 32768u
#define GF_F24 65536u
#define GF_Z24 131072u

/* The draw state of a run of primitives (em_gs_raster.c's Draw). */
typedef struct {
    u32 flags;
    u32 tests;      /* ZTST | ATST << 2 | AFAIL << 5 | TFX << 7 | SCANMSK << 9 | A << 11 | B << 13 | C << 15 |
                       D << 17 | WMS << 19 | WMT << 21 */
    u32 aref, fix;
    u32 fbp, fbw, zbp, fbmsk;
    u32 fogcol;     /* R | G << 8 | B << 16 */
    u32 tbp, tbw, tpsm, tw, th, cpsm, csa;
    i32 minu, maxu, minv, maxv;
    u32 ta0, ta1;
    u32 clut;       /* the CLUT snapshot: its first word in the CLUT buffer (256 words, entry | entry + 256 << 16) */
    u32 pad;
} GState;

/* One primitive. kind 0: a sprite (x0..x1 by y0..y1, U16 per column at
 * tab[tab_u + x - x0], V16 per row at tab[tab_v + y - y0]); kind 1: a
 * triangle (rows y0..y1 at rows[tab_u + y - y0]). */
typedef struct {
    u64 zstep;              /* triangle: the model's binary64 dZ/dx              */
    u64 ra, rv;             /* triangle STQ: the area's reciprocal (Recip)       */
    i64 unx, uny, vnx, vny, area;   /* triangle UV: the planes' numerators, A    */
    u32 kind, state;
    i32 x0, x1, y0, y1;
    u32 rgba, f, z;         /* sprite / flat colour; sprite fog weight and Z     */
    u32 tab_u, tab_v;
    i32 cstep[4], fstep;    /* triangle colour and fog: block steps, lanes 1..3  */
    i32 cl[12], fl[3];
    i32 X0, Y0, dY20, dX20, dX10, dY10;
    i32 La; u32 sA;
    u32 vm[9]; i32 ve[9];   /* triangle STQ: [channel * 3 + vertex] significand, exponent */
    u32 vsc;                /* 3 bits each: sign, class                          */
    u32 nonfinite;          /* bit c: channel c has a non-finite vertex value    */
    i32 ua0, va0;
    u32 pad[2];
} GPrim;

/* One row of a triangle: lo..hi drawn (lo > hi: none), the colour and fog
 * row starts (their low 32 bits), the model's binary64 Z row start. */
typedef struct {
    u64 zrow;
    i32 lo, hi;
    i32 cacc[4], facc;
    u32 pad;
} GRow;

/* The tile: GS_TILE x GS_TILE pixels (a threadgroup). */
#ifndef GS_TILE_SHIFT
#define GS_TILE_SHIFT 4
#endif
#define GS_TILE (1 << GS_TILE_SHIFT)

/* One dispatch: a grid of tiles from (ox, oy). */
typedef struct {
    u32 tile_base, tiles_w;
    i32 ox, oy;
    u32 prim_limit, pad;    /* primitives from prim_limit on are not drawn (a debugging bisect) */
} GDisp;
#endif
