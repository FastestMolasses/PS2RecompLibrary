/*
 * Origin: extermination-port/src/gs/gpu/em_gs_gpu_kern.metal @ 61ae64aa
 * Status: generic
 * Adapt:  The tile kernel (one thread a pixel, integer fragment pipeline). Compile offline with
 *         -fno-fast-math -ffp-contract=off. Takes only the states the packer routes to it; the
 *         CPU model draws the rest.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gs_gpu_kern - the GPU GS model's tile kernel (docs/GS_GPU_DESIGN.md
 * section 18): one thread a pixel of the dispatch's target; the thread walks
 * its tile's primitives in list order and takes each through
 * em_gs_raster.c's fragment pipeline (plot), in integers. The pixel's frame
 * word and Z word are written by this thread only. */
#include <metal_stdlib>
using namespace metal;
#pragma METAL fp contract(off)
#include "em_gs_gpu_types.h"

#define MEMW 0xFFFFFu
/* Negative controls (tools/test_gs_gpu.py --mutants): EM_GS_GPU_MUTANT 1..7
 * each plant one wrong rule; the replay must report every one. */
/* Cost probes (not exact; measurement only, GS_GPU_DESIGN.md 18.4): 1 no
 * triangle STQ divide, 2 no texture sample, 3 the tiles' lists walked and
 * nothing shaded, 4 nothing after the Z test. */
#ifndef EM_GS_GPU_PROBE
#define EM_GS_GPU_PROBE 0
#endif
#ifndef EM_GS_GPU_MUTANT
#define EM_GS_GPU_MUTANT 0
#endif

constant uchar k_blk32[32] = {0, 1, 4, 5, 16, 17, 20, 21, 2, 3, 6, 7, 18, 19, 22, 23,
                              8, 9, 12, 13, 24, 25, 28, 29, 10, 11, 14, 15, 26, 27, 30, 31};
constant uchar k_blkz32[32] = {24, 25, 28, 29, 8, 9, 12, 13, 26, 27, 30, 31, 10, 11, 14, 15,
                               16, 17, 20, 21, 0, 1, 4, 5, 18, 19, 22, 23, 2, 3, 6, 7};
constant uchar k_col32[16] = {0, 1, 4, 5, 8, 9, 12, 13, 2, 3, 6, 7, 10, 11, 14, 15};
constant uchar k_blk16[32] = {0, 2, 8, 10, 1, 3, 9, 11, 4, 6, 12, 14, 5, 7, 13, 15,
                              16, 18, 24, 26, 17, 19, 25, 27, 20, 22, 28, 30, 21, 23, 29, 31};
constant uchar k_blk16s[32] = {0, 2, 16, 18, 1, 3, 17, 19, 8, 10, 24, 26, 9, 11, 25, 27,
                               4, 6, 20, 22, 5, 7, 21, 23, 12, 14, 28, 30, 13, 15, 29, 31};
constant uchar k_col16[32] = {0, 2, 8, 10, 16, 18, 24, 26, 1, 3, 9, 11, 17, 19, 25, 27,
                              4, 6, 12, 14, 20, 22, 28, 30, 5, 7, 13, 15, 21, 23, 29, 31};

static inline uint addr32(uint bp, uint bw, uint x, uint y, bool z)
{
    x &= 2047u; y &= 2047u;
    uint page = (y >> 5) * bw + (x >> 6);
    uint i = ((y >> 3) & 3u) * 8u + ((x >> 3) & 7u);
    uint blk = (bp + page * 32u + (z ? (uint)k_blkz32[i] : (uint)k_blk32[i])) & 16383u;
    return blk * 64u + ((y >> 1) & 3u) * 16u + (uint)k_col32[(y & 1u) * 8u + (x & 7u)];
}
static inline uint addr16(uint bp, uint bw, uint x, uint y, bool s)
{
    x &= 2047u; y &= 2047u;
    uint page = (y >> 6) * bw + (x >> 6);
    uint i = ((y >> 3) & 7u) * 4u + ((x >> 4) & 3u);
    uint blk = (bp + page * 32u + (s ? (uint)k_blk16s[i] : (uint)k_blk16[i])) & 16383u;
    return blk * 128u + ((y >> 1) & 3u) * 32u + (uint)k_col16[(y & 1u) * 16u + (x & 15u)];
}
static inline uint in_block8(uint x, uint y)
{
    uint r = y & 3u, j = (x & 7u) ^ ((((r >> 1) ^ (y >> 2)) & 1u) * 4u);
    return ((y >> 2) & 3u) * 64u + (j & 1u) * 4u + (j >> 1) * 16u + ((x >> 3) & 1u) * 2u + (r & 1u) * 8u + (r >> 1);
}
static inline uint in_block4(uint x, uint y)
{
    uint r = y & 3u, j = (x & 7u) ^ ((((r >> 1) ^ (y >> 2)) & 1u) * 4u);
    return ((y >> 2) & 3u) * 128u + (j & 1u) * 8u + (j >> 1) * 32u + ((x >> 3) & 3u) * 2u + (r & 1u) * 16u + (r >> 1);
}
static inline uint addr8(uint bp, uint bw, uint x, uint y)
{
    x &= 2047u; y &= 2047u;
    uint ppr = (bw >> 1) != 0u ? bw >> 1 : 1u;
    uint page = (y >> 6) * ppr + (x >> 7);
    uint blk = (bp + page * 32u + (uint)k_blk32[((y >> 4) & 3u) * 8u + ((x >> 4) & 7u)]) & 16383u;
    return blk * 256u + in_block8(x & 15u, y & 15u);
}
static inline uint addr4(uint bp, uint bw, uint x, uint y)
{
    x &= 2047u; y &= 2047u;
    uint ppr = (bw >> 1) != 0u ? bw >> 1 : 1u;
    uint page = (y >> 7) * ppr + (x >> 7);
    uint blk = (bp + page * 32u + (uint)k_blk16[((y >> 4) & 7u) * 4u + ((x >> 5) & 3u)]) & 16383u;
    return blk * 512u + in_block4(x & 31u, y & 15u);
}
static inline uint rd8(device const uint *mem, uint byte) { return (mem[(byte >> 2) & MEMW] >> ((byte & 3u) * 8u)) & 255u; }
static inline uint rd16(device const uint *mem, uint hw) { return (mem[(hw >> 1) & MEMW] >> ((hw & 1u) * 16u)) & 0xFFFFu; }

static inline int clampi(int v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : v; }

static inline int wrap1(uint mode, uint size, int mn, int mx, int u)
{
    switch (mode) {
    case 0: return u & ((1 << size) - 1);
    case 1: return clampi(u, 0, (1 << size) - 1);
    case 2: return clampi(u, mn, mx);
    default: return (u & mn) | mx;
    }
}

/* fetch_rgba: the texel at wrapped indices (u, v), as RGBA */
static uint fetch_rgba(device const uint *mem, device const uint *clut, device const GState &s, int u, int v)
{
    uint c, idx;
    const uint aem = s.flags & GF_AEM;
    bool pal8 = false;
    switch (s.tpsm) {
    case 0x00: return mem[addr32(s.tbp, s.tbw, (uint)u, (uint)v, false) & MEMW];
    case 0x01:
        c = mem[addr32(s.tbp, s.tbw, (uint)u, (uint)v, false) & MEMW] & 0xFFFFFFu;
        return c | ((aem != 0u && c == 0u) ? 0u : s.ta0 << 24);
    case 0x02: case 0x0A: {
        c = rd16(mem, addr16(s.tbp, s.tbw, (uint)u, (uint)v, s.tpsm == 0x0A));
        uint r = (c & 31u) << 3, g = ((c >> 5) & 31u) << 3, b = ((c >> 10) & 31u) << 3;
        uint a = (c & 0x8000u) != 0u ? s.ta1 : ((aem != 0u && (c & 0x7FFFu) == 0u) ? 0u : s.ta0);
        return r | g << 8 | b << 16 | a << 24;
    }
    case 0x13: idx = rd8(mem, addr8(s.tbp, s.tbw, (uint)u, (uint)v)); pal8 = true; break;
    case 0x14: {
        uint n = addr4(s.tbp, s.tbw, (uint)u, (uint)v);
        idx = (rd8(mem, n >> 1) >> ((n & 1u) * 4u)) & 15u;
        break;
    }
    case 0x1B: idx = mem[addr32(s.tbp, s.tbw, (uint)u, (uint)v, false) & MEMW] >> 24; pal8 = true; break;
    case 0x24: idx = (mem[addr32(s.tbp, s.tbw, (uint)u, (uint)v, false) & MEMW] >> 24) & 15u; break;
    case 0x2C: idx = mem[addr32(s.tbp, s.tbw, (uint)u, (uint)v, false) & MEMW] >> 28; break;
    default: return 0u;
    }
    if (s.cpsm == 0x00 || s.cpsm == 0x01) {
        uint e = pal8 ? idx : (s.csa & 15u) * 16u + idx;
        c = clut[s.clut + (e & 255u)];
        if (s.cpsm == 0x01)
            c = (c & 0xFFFFFFu) | (((aem != 0u && (c & 0xFFFFFFu) == 0u) ? 0u : s.ta0) << 24);
        return c;
    }
    uint e = (pal8 ? idx : s.csa * 16u + idx) & 511u;
    c = (clut[s.clut + (e & 255u)] >> ((e >> 8) * 16u)) & 0xFFFFu;
    uint r = (c & 31u) << 3, g = ((c >> 5) & 31u) << 3, b = ((c >> 10) & 31u) << 3;
    uint a = (c & 0x8000u) != 0u ? s.ta1 : ((aem != 0u && (c & 0x7FFFu) == 0u) ? 0u : s.ta0);
    return r | g << 8 | b << 16 | a << 24;
}

static inline uint texel(device const uint *mem, device const uint *clut, device const GState &s, int u, int v)
{
    const uint wms = (s.tests >> 19) & 3u, wmt = (s.tests >> 21) & 3u;
    return fetch_rgba(mem, clut, s, wrap1(wms, s.tw, s.minu, s.maxu, u), wrap1(wmt, s.th, s.minv, s.maxv, v));
}

/* sample: nearest or bilinear from 1/16-texel coordinates */
static uint sample(device const uint *mem, device const uint *clut, device const GState &s, long U16, long V16)
{
    if ((s.flags & GF_BIL) == 0u)
        return texel(mem, clut, s, (int)(U16 >> 4), (int)(V16 >> 4));
    const uint wms = (s.tests >> 19) & 3u, wmt = (s.tests >> 21) & 3u;
    long Ub = U16 - 8, Vb = V16 - 8;
    int iu = (int)(Ub >> 4), iv = (int)(Vb >> 4), fu = (int)(Ub & 15), fv = (int)(Vb & 15);
#if EM_GS_GPU_MUTANT == 1
    fu ^= 1;
#endif
    const int u0 = wrap1(wms, s.tw, s.minu, s.maxu, iu), u1 = wrap1(wms, s.tw, s.minu, s.maxu, iu + 1);
    const int v0 = wrap1(wmt, s.th, s.minv, s.maxv, iv), v1 = wrap1(wmt, s.th, s.minv, s.maxv, iv + 1);
    uint t00 = fetch_rgba(mem, clut, s, u0, v0), t10 = fetch_rgba(mem, clut, s, u1, v0);
    uint t01 = fetch_rgba(mem, clut, s, u0, v1), t11 = fetch_rgba(mem, clut, s, u1, v1);
    uint o = 0u;
    for (uint k = 0u; k < 32u; k += 8u) {
        int a = (int)((t00 >> k) & 255u), b = (int)((t10 >> k) & 255u);
        int c = (int)((t01 >> k) & 255u), e = (int)((t11 >> k) & 255u);
        int top = a + (((b - a) * fu) >> 4);
        int bot = c + (((e - c) * fu) >> 4);
        int val = top + (((bot - top) * fv) >> 4);
        o |= (uint)(val & 255) << k;
    }
    return o;
}

struct Frag { int r, g, b, a, f; uint z; long U16, V16; };

static inline long floordiv64(long a, long b)
{
    long q = a / b, r = a % b;
    return (r != 0 && ((r < 0) != (b < 0))) ? q - 1 : q;
}

/* plot (em_gs_raster.c plot_dst + plot_src) for the fragment at (x, y); the
 * attributes other than Z are computed after the tests that need none */
static void shade(device uint *mem, device const uint *clut, device const long *tab, device const GRow *rows,
                  device const uint *stq, device const GPrim &p, device const GState &s, int x, int y)
{
    const uint fl = s.flags;
    const uint scan = (s.tests >> 9) & 3u;
    if ((scan == 2u && (y & 1) == 0) || (scan == 3u && (y & 1) != 0)) return;
    Frag fr;
    device const GRow &rw = rows[p.kind == 1u ? p.tab_u + (uint)(y - p.y0) : 0u];
    if (p.kind == 1u) {
        if (x < rw.lo || x > rw.hi) return;
#if EM_GS_GPU_MUTANT == 7
        fr.z = stq[rw.zw + (uint)(x - rw.lo)] + 1u;                          /* (Z one too far) */
#else
        fr.z = stq[rw.zw + (uint)(x - rw.lo)];
#endif
    } else {
        fr.z = p.z;
    }
    /* Z test */
    const bool zte = (fl & GF_ZTE) != 0u, z24 = (fl & GF_Z24) != 0u, f24 = (fl & GF_F24) != 0u;
    const uint ztst = s.tests & 3u;
    uint zval = z24 ? min(fr.z, 0xFFFFFFu) : fr.z;
    uint zaddr = 0u;
    if (zte) {
        if (ztst == 0u) return;
        zaddr = addr32(s.zbp, s.fbw, (uint)x, (uint)y, true) & MEMW;
        if (ztst >= 2u) {
            uint zb = mem[zaddr];
            if (z24) zb &= 0xFFFFFFu;
#if EM_GS_GPU_MUTANT == 3
            if (zval <= zb) return;                  /* (GEQUAL as GREATER) */
#else
            if (ztst == 2u ? zval < zb : zval <= zb) return;
#endif
        }
    }
    if (EM_GS_GPU_PROBE == 4) return;
    const uint faddr = addr32(s.fbp, s.fbw, (uint)x, (uint)y, false) & MEMW;
    const uint fword = mem[faddr];
    if ((fl & GF_DATE) != 0u) {
        uint dbit = f24 ? 0u : fword >> 31;
        if (dbit != ((fl & GF_DATM) != 0u ? 1u : 0u)) return;
    }
    /* the attributes */
    if (p.kind == 1u) {
        const int xr = rw.lo & ~3, jd = rw.lo - xr;
#if EM_GS_GPU_MUTANT == 2
        const int kb = (x - rw.lo) >> 2, j = (x - xr) & 3, ld = j - jd;      /* (anchored at the row's start) */
#else
        const int kb = (x - xr) >> 2, j = (x - xr) & 3, ld = j - jd;
#endif
        if ((fl & GF_IIP) != 0u) {
            int c[4];
            for (int q = 0; q < 4; q++) {
                int lane = ld == 0 ? 0 : ld > 0 ? p.cl[q * 3 + ld - 1] : -p.cl[q * 3 - ld - 1];
                c[q] = clampi((int)((uint)rw.cacc[q] + (uint)kb * (uint)p.cstep[q] + (uint)lane), 0, 0x7FFF);
            }
            fr.r = c[0]; fr.g = c[1]; fr.b = c[2]; fr.a = c[3];
        } else {
            fr.r = (int)(p.rgba & 255u) << 7; fr.g = (int)((p.rgba >> 8) & 255u) << 7;
            fr.b = (int)((p.rgba >> 16) & 255u) << 7; fr.a = (int)(p.rgba >> 24) << 7;
        }
        {
            int lane = ld == 0 ? 0 : ld > 0 ? p.fl[ld - 1] : -p.fl[-ld - 1];
            fr.f = clampi((int)((uint)rw.facc + (uint)kb * (uint)p.fstep + (uint)lane), 0, 0x7FFF);
        }
        fr.U16 = 0; fr.V16 = 0;
        if ((fl & GF_TME) != 0u) {
            if (p.tmode == GT_AFFINE) {
                /* stq_row_uv's affine rule: groups of four from the row's start */
                const int ar = rw.lo & 3, off = x - (rw.lo - ar), ln = (off & 3) - ar + 3;
#if EM_GS_GPU_MUTANT == 6
                const long g4 = (long)(off >> 2) + 1, add = (fl & GF_BIL) != 0u ? 8 : 0;   /* (one group on) */
#else
                const long g4 = (long)(off >> 2), add = (fl & GF_BIL) != 0u ? 8 : 0;
#endif
                fr.U16 = floordiv64(rw.aw[0] + p.alane[ln] + p.ag4[0] * g4, 4096) + add;
                fr.V16 = floordiv64(rw.aw[1] + p.alane[7 + ln] + p.ag4[1] * g4, 4096) + add;
            } else if (EM_GS_GPU_PROBE != 1) {
                /* the row's stepped S, T, Q at this pixel's block and lane, then stq_div */
                const int sh = p.tshift, bx = x - (rw.lo & ~((1 << sh) - 1));
                const uint at = rw.stq + ((uint)((bx >> sh) * 3) << sh) + (uint)(bx & ((1 << sh) - 1));
#if EM_GS_GPU_MUTANT == 5
                const u32 Q = stq[at + (2u << sh)] ^ 1u;                     /* (Q's last bit) */
#else
                const u32 Q = stq[at + (2u << sh)];
#endif
                StqOut a = fx_stq_div(stq[at], Q, (i32)s.tw), b = fx_stq_div(stq[at + (1u << sh)], Q, (i32)s.th);
                fr.U16 = a.U; fr.V16 = b.U;
            }
        }
    } else {
        fr.r = (int)(p.rgba & 255u) << 7; fr.g = (int)((p.rgba >> 8) & 255u) << 7;
        fr.b = (int)((p.rgba >> 16) & 255u) << 7; fr.a = (int)(p.rgba >> 24) << 7;
        fr.f = (int)p.f << 7;
        fr.U16 = 0; fr.V16 = 0;
        if ((fl & GF_TME) != 0u) {
            fr.U16 = tab[p.tab_u + (uint)(x - p.x0)];
            fr.V16 = tab[p.tab_v + (uint)(y - p.y0)];
        }
    }
    /* the source colour */
    int r, g, b, a;
    if ((fl & GF_TME) != 0u) {
        uint t = EM_GS_GPU_PROBE == 2 ? 0x80808080u : sample(mem, clut, s, fr.U16, fr.V16);
        int tr = (int)(t & 255u), tg = (int)((t >> 8) & 255u), tb = (int)((t >> 16) & 255u), ta = (int)(t >> 24);
        int af = fr.a >> 7;
        const bool tcc = (fl & GF_TCC) != 0u;
        switch ((s.tests >> 7) & 3u) {
        case 0:
            r = (tr * fr.r) >> 14; g = (tg * fr.g) >> 14; b = (tb * fr.b) >> 14;
            a = tcc ? (ta * fr.a) >> 14 : af;
            break;
        case 1:
            r = tr; g = tg; b = tb;
            a = tcc ? ta : af;
            break;
        case 2:
            r = ((tr * fr.r) >> 14) + af; g = ((tg * fr.g) >> 14) + af; b = ((tb * fr.b) >> 14) + af;
            a = tcc ? ta + af : af;
            break;
        default:
            r = ((tr * fr.r) >> 14) + af; g = ((tg * fr.g) >> 14) + af; b = ((tb * fr.b) >> 14) + af;
            a = tcc ? ta : af;
            break;
        }
        r = min(r, 255); g = min(g, 255); b = min(b, 255); a = min(a, 255);
    } else {
        r = fr.r >> 7; g = fr.g >> 7; b = fr.b >> 7; a = fr.a >> 7;
    }
    if ((fl & GF_FOG) != 0u) {
        const int f = fr.f;
        const int fr0 = (int)(s.fogcol & 255u), fg0 = (int)((s.fogcol >> 8) & 255u), fb0 = (int)((s.fogcol >> 16) & 255u);
        r = fr0 + (((r - fr0) * f) >> 15);
        g = fg0 + (((g - fg0) * f) >> 15);
        b = fb0 + (((b - fb0) * f) >> 15);
    }
    bool write_rgb = true, write_a = true, write_z = (fl & GF_ZMSK) == 0u;
    if ((fl & GF_ATE) != 0u) {
        bool pass;
        const int aref = (int)s.aref;
        switch ((s.tests >> 2) & 7u) {
        case 0: pass = false; break;
        case 1: pass = true; break;
        case 2: pass = a < aref; break;
        case 3: pass = a <= aref; break;
        case 4: pass = a == aref; break;
        case 5: pass = a >= aref; break;
        case 6: pass = a > aref; break;
        default: pass = a != aref; break;
        }
        if (!pass) {
            switch ((s.tests >> 5) & 3u) {
            case 0: return;
            case 1: write_z = false; break;
            case 2: write_rgb = false; write_a = false; break;
            default: write_a = false; write_z = false; break;
            }
        }
    }
    int dr = (int)(fword & 255u), dg = (int)((fword >> 8) & 255u), db = (int)((fword >> 16) & 255u);
    int da = f24 ? 0x80 : (int)(fword >> 24);
    if ((fl & GF_ABE) != 0u && ((fl & GF_PABE) == 0u || (a & 0x80) != 0)) {
        const uint ba = (s.tests >> 11) & 3u, bb = (s.tests >> 13) & 3u, bc = (s.tests >> 15) & 3u, bd = (s.tests >> 17) & 3u;
        int cs[3] = {r, g, b}, cd[3] = {dr, dg, db}, o[3];
        int cc = bc == 0u ? a : bc == 1u ? da : (int)s.fix;
        for (int q = 0; q < 3; q++) {
            int A = ba == 0u ? cs[q] : ba == 1u ? cd[q] : 0;
            int B = bb == 0u ? cs[q] : bb == 1u ? cd[q] : 0;
            int D = bd == 0u ? cs[q] : bd == 1u ? cd[q] : 0;
            o[q] = (((A - B) * cc) >> 7) + D;
        }
        r = o[0]; g = o[1]; b = o[2];
    }
    if ((fl & GF_COLCLAMP) != 0u) {
        r = clampi(r, 0, 255); g = clampi(g, 0, 255); b = clampi(b, 0, 255);
    } else {
        r &= 255; g &= 255; b &= 255;
    }
    int oa = a & 255;
    if ((fl & GF_FBA) != 0u) oa |= 0x80;
    if (write_rgb || write_a) {
        uint src = (uint)r | (uint)g << 8 | (uint)b << 16 | (uint)oa << 24;
        uint keep = s.fbmsk;
        if (!write_a) keep |= 0xFF000000u;
        if (!write_rgb) keep |= 0x00FFFFFFu;
        if (f24) keep |= 0xFF000000u;
        mem[faddr] = (fword & keep) | (src & ~keep);
    }
    if (zte && write_z)
        mem[zaddr] = z24 ? (mem[zaddr] & 0xFF000000u) | zval : zval;
}

kernel void k_tile(device uint *mem [[buffer(0)]], device const GPrim *prims [[buffer(1)]],
                   device const GState *states [[buffer(2)]], device const GRow *rows [[buffer(3)]],
                   device const long *tab [[buffer(4)]], device const uint *clut [[buffer(5)]],
                   device const uint *tile_off [[buffer(6)]], device const uint *tile_list [[buffer(7)]],
                   constant GDisp &dp [[buffer(8)]], device const uint *stq [[buffer(9)]],
                   uint2 gid [[thread_position_in_grid]])
{
    const uint t = dp.tile_base + (gid.y >> GS_TILE_SHIFT) * dp.tiles_w + (gid.x >> GS_TILE_SHIFT);
    const int x = dp.ox + (int)gid.x, y = dp.oy + (int)gid.y;
    const uint i1 = tile_off[t + 1u];
    for (uint i = tile_off[t]; i < i1; i++) {
#if EM_GS_GPU_MUTANT == 4
        const uint pi = tile_list[tile_off[t] + (i1 - 1u - i)];              /* (the tile's list backwards) */
#else
        const uint pi = tile_list[i];
#endif
        if (pi >= dp.prim_limit) break;
        device const GPrim &p = prims[pi];
        if (y < p.y0 || y > p.y1 || x < p.x0 || x > p.x1) continue;
        if (EM_GS_GPU_PROBE == 3) continue;
        shade(mem, clut, tab, rows, stq, p, states[p.state], x, y);
    }
}
