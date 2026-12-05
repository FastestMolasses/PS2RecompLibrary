/*
 * Origin: extermination-port/src/gfx/metal/em_fog_gs.h @ aaa50ba1
 * Status: reference
 * Adapt:  The measured GS fog blend (em_fog_gs_blend7 / em_fog_gs_blend and the shader copy) is
 *         PS2-generic; the coefficient helper calls this game's translated fog-constant
 *         function (game/em_packet_chain_original.h) and the context address is this game's.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_fog_gs.h — the original GS distance-fog arithmetic, shared by the Metal
 * backend (em_gfx_metal.m), em_shadow_gs.h, tools/test_area11_fog_reference.py
 * and tools/test_gs_fog_conformance.py.
 *
 * Original chain (all addresses in the boot ELF):
 *   - 001D8FD0 (byte-matched) reads the per-area light/fog record: rec+4/+8
 *     near/far floats, rec+0xC/10/14 fog colour INTS.
 *   - 0021B970 -> 0021B920 stores the VU fog constants at render-ctx +0xA0:
 *     (255.0, 2048.0, far * s, -s) with s = 255 / (far - near). The one
 *     translation of 0021B920 is em_packet_chain_0021B920
 *     (em_packet_chain_original.c, docs/PACKET_CHAIN.md): SUB.S and MUL.S
 *     chop, DIV.S rounds to nearest. em_fog_gs_coefficients below is a thin
 *     call of it; it used to recompute the pair in host binary32, which
 *     differs from the EE result by up to 3 ulp for most (near, far) pairs
 *     (PACKET_CHAIN.md 6.4).
 *   - 0021BA80 packs the ints into GS FOGCOL (r | g << 8 | b << 16) at
 *     render-ctx +0xB0; 001D1C50 puts it in the frame's register list.
 *   - The VU1 skinning kernel at 0023C780 evaluates, per vertex,
 *     F = min(A + B * clip_w, 255), then max(F, 0), then ftoi4 into the
 *     XYZF2 F field (bits 4..11 of the fixed-point value = floor(F)).
 *   - The GS then blends each pixel toward FOGCOL with F interpolated
 *     linearly across the primitive at 1/128 precision (the 8.7 weight F7):
 *     C' = FOGCOL + ((C - FOGCOL) * F7 >> 15) with a floor shift, after the
 *     texture function; for a constant F, F7 = F << 7. F = 0 gives pure
 *     FOGCOL; F = 255 still leaves 1/256 of FOGCOL. This is the MEASURED
 *     rule (decomp docs/GS_CONFORMANCE.md 5.5, port docs/GS_EXACT.md 3.2 and
 *     5.2); em_fog_gs_blend7 / em_fog_gs_blend below and EM_FOG_GS_MSL (their
 *     one shader copy) hold it.
 * AREA11 (key 0x0B00): near -209, far 304, FOGCOL 48,48,48; RAM captures
 * hold exactly these constants and the opening GS state holds FOGCOL
 * 0x303030 (checked by tools/test_area11_fog_reference.py).
 */
#ifndef EM_FOG_GS_H
#define EM_FOG_GS_H

#include <math.h>
#include <stdint.h>
#include <string.h>

#include "game/em_packet_chain_original.h"

/* The render context address the route captures hold in D_00275670. The
 * block below is private to one call; the address only names it for the
 * translation's region check. */
#define EM_FOG_GS_CONTEXT 0x00811CC0u

/* 0021B920(near, far) through its translation, on a private context block;
 * out[0] = A (+0xA8), out[1] = B (+0xAC), bit for bit. Returns 0, or -1 if
 * the translation faulted (it cannot: the block it addresses is mapped),
 * leaving out[] unwritten. */
static inline int em_fog_gs_coefficients(float near_z, float far_z, float out[2])
{
    uint8_t block[EM_PACKET_CHAIN_CONTEXT_SPAN];
    memset(block, 0, sizeof block);
    const EmPacketChainRegion region = { EM_FOG_GS_CONTEXT, (uint32_t)sizeof block, block };
    EmPacketChain chain;
    uint32_t near_bits, far_bits;
    memcpy(&near_bits, &near_z, sizeof near_bits);
    memcpy(&far_bits, &far_z, sizeof far_bits);
    em_packet_chain_init(&chain, &region, 1u, EM_FOG_GS_CONTEXT, 0u);
    if (em_packet_chain_0021B920(&chain, near_bits, far_bits) != 0) return -1;
    memcpy(&out[0], block + EM_PACKET_CHAIN_FOG + 8u, sizeof out[0]);
    memcpy(&out[1], block + EM_PACKET_CHAIN_FOG + 12u, sizeof out[1]);
    return 0;
}

/* GS FOGCOL channel (0..255, framebuffer units) as the native [0,1] colour
 * the Metal target stores (1.0 == GS 255). */
static inline float em_fog_gs_color_unit(float fogcol_channel)
{
    return fogcol_channel / 255.0f;
}

/* The F field the 0023C780 kernel emits for one vertex, with the VU's
 * binary32 truncation of the product and the sum. The Metal vertex shader
 * mirrors this formula with ordinary rounding, which can differ by one F
 * step exactly at an integer boundary. */
static inline float em_fog_gs_vu_trunc(double value)
{
    float result = (float)value;
    if (fabs((double)result) > fabs(value)) {
        unsigned int bits;
        memcpy(&bits, &result, sizeof bits);
        bits -= 1u;
        memcpy(&result, &bits, sizeof result);
    }
    return result;
}

static inline float em_fog_gs_factor(const float coef[2], float clip_w)
{
    float f = em_fog_gs_vu_trunc((double)coef[0] +
                                 (double)em_fog_gs_vu_trunc(
                                     (double)coef[1] * clip_w));
    f = fminf(f, 255.0f);
    f = fmaxf(f, 0.0f);
    return floorf(f);
}

/* The GS fog blend of one 8-bit channel with the 8.7 fog weight F7, as
 * measured in PCSX2's software GS (port docs/GS_EXACT.md 3.2 / 5.2):
 *     C' = FOGCOL + ((C - FOGCOL) * F7 >> 15)    (arithmetic shift: floor)
 * computed here in its equal non-negative form
 *     C' = (F7 * C + (32768 - F7) * FOGCOL) >> 15.
 * `c` and `fogcol` are 0..255, `f7` is 0..32640 (255 << 7). For a
 * triangle F7 is the Gouraud weight at 1/128 precision (GS_EXACT 3.2); for
 * a constant F (sprites, flat shading) it is F << 7. Evidence: decomp
 * build/b16 gscap3 p3_start fog_* (Gouraud F; tools/test_gs_fog_conformance.py
 * part C) and GSCAP fog_cols / fog_tex (constant F; parts A and B,
 * decomp docs/GS_CONFORMANCE.md 5.5). */
static inline uint32_t em_fog_gs_blend7(uint32_t c, uint32_t f7, uint32_t fogcol)
{
    return (f7 * c + (32768u - f7) * fogcol) >> 15;
}

/* The same rule for a constant 8-bit F (F7 = F << 7):
 *     C' = FOGCOL + ((C - FOGCOL) * F >> 8) = (F * C + (256 - F) * FOGCOL) >> 8.
 * The form (F * C + (255 - F) * FOGCOL) >> 8 the port used before matches
 * only 1,040 of the 4,096 flat-F pixels (GS_CONFORMANCE.md 5.5). */
static inline uint32_t em_fog_gs_blend(uint32_t c, uint32_t f, uint32_t fogcol)
{
    return em_fog_gs_blend7(c, f << 7, fogcol);
}

/* The 8.7 weight of an interpolated F (0..255 as a float): floor(128 * F),
 * with 0.01 of a 1/128 step added so that a vertex or constant F that
 * Metal's float interpolation returns a few ulp below its integer keeps
 * its value (|error| <= about 0.004 steps for F <= 255). On the p3_start
 * fog_* tests (the exact plane at each sample point) this epsilon costs 13
 * of 342,831 channel values against none (tools/test_gs_fog_conformance.py
 * part C records both). */
static inline uint32_t em_fog_gs_weight7(float f)
{
    const float w = floorf(f * 128.0f + 0.01f);
    return w <= 0.0f ? 0u : w >= 32640.0f ? 32640u : (uint32_t)w;
}

/* The same rules as Metal shading-language source, spliced into every
 * shader that fogs integer GS colours (em_gfx_metal.m: the object units
 * and the static world, the chain page's primitives and the shadow
 * receivers), so the backend holds one copy of them. c and fc are 0..255
 * per channel, f 0..255, f7 0..32640; em_fog_gs_weight7 takes the
 * interpolated F. */
#define EM_FOG_GS_MSL \
    "static uint3 em_fog_gs_blend7(uint3 c, uint f7, uint3 fc) {\n" \
    "    return (c * f7 + fc * (32768u - f7)) >> 15;\n" \
    "}\n" \
    "static uint3 em_fog_gs_blend(uint3 c, uint f, uint3 fc) {\n" \
    "    return em_fog_gs_blend7(c, f << 7, fc);\n" \
    "}\n" \
    "static uint em_fog_gs_weight7(float f) {\n" \
    "    return uint(clamp(floor(f * 128.0 + 0.01), 0.0, 32640.0));\n" \
    "}\n"

#endif /* EM_FOG_GS_H */
