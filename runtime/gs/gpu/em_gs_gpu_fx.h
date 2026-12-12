/*
 * Origin: extermination-port/src/gs/gpu/em_gs_gpu_fx.h @ 61ae64aa
 * Status: generic
 * Adapt:  The exact arithmetic layer: fp64-free integer formulations of the CPU model's
 *         binary64/binary32 steps, one source for C and MSL. Self-contained; reusable in any
 *         shader language with 64-bit integers, mulhi and clz.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gs_gpu_fx - the exact arithmetic layer of the GPU GS model
 * (docs/GS_GPU_DESIGN.md sections 4.3, 7 and 18): fp64-free formulations of
 * the CPU GS model's per-pixel binary64 / binary32 steps (em_gs_raster.c's
 * triangle STQ chain, stq_div and the triangle Z step). A self-contained
 * component: it depends on nothing but this file. One source for C (the CPU proof) and
 * MSL (the Metal kernel). Only integer arithmetic carries the result;
 * binary32 hardware float appears in ONE place (fx_stq_div's quotient
 * estimate) and is corrected there by an exact integer test, so its
 * rounding mode, flush-to-zero and fast-math error cannot change a bit.
 *
 * Formulations
 *   FX-E  exact emulation of the model's binary64 chain, specialised:
 *         values stay unpacked (sign, 53-bit significand, exponent) across
 *         the chain; RN64(N/A) by a per-triangle reciprocal and an exact
 *         remainder; the products RN64(w * s) from one 53x24-bit product.
 *   FX-C  certified fixed point: X = s0 + W1 d1 + W2 d2 in 64-bit units of
 *         sigma = 2^(Emax-60) as c_row + k * b (one multiply per channel);
 *         when no binary32 rounding boundary lies within MARGIN of it, the
 *         model's RN32 equals RN32 of it; otherwise FX-E decides.
 *   fx_stq_div  stq_div exactly: correctly rounded binary32 S/Q, then the
 *         floor and the +-2^40 clamp.
 *   fx_zpix     the Z step: RN64(zrow + lane), then RN64(+ zg4) once per
 *               block; floor, clamp (em_gs_raster.c z_row / z_pix). */
#ifndef EM_GS_GPU_FX_H
#define EM_GS_GPU_FX_H

#ifdef __METAL_VERSION__
typedef ulong u64; typedef long i64; typedef uint u32; typedef int i32;
#define FX static inline
#define MULHI64(a, b) mulhi((u64)(a), (u64)(b))
#define CLZ64(a) ((i32)clz((u64)(a)))
#else
#include <stdint.h>
typedef uint64_t u64; typedef int64_t i64; typedef uint32_t u32; typedef int32_t i32;
#define FX static inline
#define MULHI64(a, b) ((u64)(((unsigned __int128)(u64)(a) * (u64)(b)) >> 64))
#define CLZ64(a) ((a) ? (i32)__builtin_clzll((u64)(a)) : 64)
#endif

/* value = (-1)^s * m * 2^e; m == 0 or m in [2^52, 2^53) */
typedef struct { u64 m; i32 e; u32 s; } UD;
/* binary32 unpacked: value = (-1)^s * m * 2^e, m in [2^23, 2^24) (subnormals
 * normalised); cls 0 zero, 1 finite, 2 inf or NaN */
typedef struct { u32 m; i32 e; u32 s; u32 cls; } UF;

FX UF uf_unpack(u32 b)
{
    UF r;
    r.s = b >> 31;
    u32 ex = (b >> 23) & 0xFF, fr = b & 0x7FFFFF;
    if (ex == 0xFF) { r.m = 0; r.e = 0; r.cls = 2; return r; }
    if (ex == 0) {
        if (fr == 0) { r.m = 0; r.e = 0; r.cls = 0; return r; }
        i32 sh = CLZ64((u64)fr) - 40;        /* bring the top bit to 23 */
        r.m = fr << sh; r.e = -149 - sh; r.cls = 1; return r;
    }
    r.m = fr | 0x800000u; r.e = (i32)ex - 150; r.cls = 1;
    return r;
}

/* round R * 2^eu (R > 0, possibly with a jam bit at 0 when its top bit is
 * >= 62) to 53 bits, nearest-even */
FX UD ud_round(u64 R, i32 eu, u32 s)
{
    UD d; d.s = s;
    i32 p = 63 - CLZ64(R);
    if (p <= 52) { d.m = R << (52 - p); d.e = eu - (52 - p); return d; }
    i32 sh = p - 52;
    u64 m = R >> sh, rem = R & ((((u64)1) << sh) - 1), hf = ((u64)1) << (sh - 1);
    if (rem > hf || (rem == hf && (m & 1))) m++;
    if (m >> 53) { m >>= 1; sh++; }
    d.m = m; d.e = eu + sh;
    return d;
}

FX UD ud_zero(void) { UD d; d.m = 0; d.e = 0; d.s = 0; return d; }
FX UD ud_one(void) { UD d; d.m = ((u64)1) << 52; d.e = -52; d.s = 0; return d; }
FX UD ud_neg(UD a) { a.s ^= 1; return a; }

/* RN64(a + b) for normal-range values (the chain's domain never makes a
 * binary64 subnormal or overflow: GS_GPU_DESIGN.md 4.3). The sign of a zero
 * result is not kept; no outcome of the chain depends on it. */
FX UD ud_add(UD a, UD b)
{
    if (a.m == 0) return b;
    if (b.m == 0) return a;
    if (b.e > a.e || (b.e == a.e && b.m > a.m)) { UD t = a; a = b; b = t; }
    i32 d = a.e - b.e;
    u64 A = a.m << 10, B = b.m << 10;
    if (d > 0) {
        if (d >= 63) B = (u64)(B != 0);
        else B = (B >> d) | (u64)((B << (64 - d)) != 0);
    }
    u64 R = (a.s == b.s) ? A + B : A - B;
    if (R == 0) return ud_zero();
    return ud_round(R, a.e - 10, a.s);
}

/* RN64(w * s), s a finite nonzero binary32 */
FX UD ud_mul_f(UD w, UF s)
{
    if (w.m == 0 || s.cls == 0) return ud_zero();
    u64 lo = w.m * (u64)s.m, hi = MULHI64(w.m, (u64)s.m);   /* product in [2^75, 2^77) */
    u64 R = (hi << 51) | (lo >> 13) | (u64)((lo & 0x1FFF) != 0);
    return ud_round(R, w.e + s.e + 13, w.s ^ s.s);
}

/* per triangle: a = |A| (1 <= a < 2^37), La = bit length of a,
 * v = floor(2^(64+La) / a) - 2^64, clamped to 2^64 - 1 (a a power of two) */
typedef struct { u64 a; u64 v; i32 La; u32 sA; } Recip;

/* RN64(N / A) for an integer N, |N| < 2^37 */
FX UD ud_div_int(i64 N, Recip r)
{
    if (N == 0) return ud_zero();
    u32 sN = N < 0 ? 1u : 0u;
    u64 n = sN ? (u64)(-N) : (u64)N;
    i32 Ln = 64 - CLZ64(n);
    u64 np = n << (63 - Ln);                       /* top bit at 62 */
    u64 q = MULHI64(np, r.v) + np;                 /* floor(np 2^La / a) - {0,1,2,3} */
    u64 rm = (np << r.La) - q * r.a;               /* the exact remainder, mod 2^64 */
    if (rm >= r.a) { q++; rm -= r.a; }
    if (rm >= r.a) { q++; rm -= r.a; }
    if (rm >= r.a) { q++; rm -= r.a; }
    return ud_round(q | (u64)(rm != 0), -(63 - Ln + r.La), sN ^ r.sA);
}

/* RN32 of a UD, as binary32 bits (the model's (float) of a double) */
FX u32 ud_to_f32(UD d)
{
    u32 sg = d.s << 31;
    if (d.m == 0) return sg;
    i32 E = d.e + 52;                              /* d in [2^E, 2^(E+1)) */
    if (E > 127) return sg | 0x7F800000u;
    i32 drop = 29;
    if (E < -126) drop += -126 - E;
    if (drop > 54) return sg;
    u64 m = d.m >> drop, rem = d.m & ((((u64)1) << drop) - 1), hf = ((u64)1) << (drop - 1);
    if (rem > hf || (rem == hf && (m & 1))) m++;
    /* m now holds the significand with its implicit bit for a normal
     * result; adding it to the biased exponent field carries correctly
     * (subnormal -> normal, 2^24 -> next binade, FLT_MAX -> inf) */
    u32 bexp = E < -126 ? 0u : (u32)(E + 127 - 1);
    if (E < -126) return sg | (u32)m;
    return sg | ((bexp << 23) + (u32)m);
}

/* the three products and two sums, in the model's order, then RN32 */
FX u32 fx_chain(UD w0, UD w1, UD w2, UF s0, UF s1, UF s2)
{
    UD p0 = ud_mul_f(w0, s0), p1 = ud_mul_f(w1, s1), p2 = ud_mul_f(w2, s2);
    return ud_to_f32(ud_add(ud_add(p0, p1), p2));
}

/* ---- stq_div ------------------------------------------------------------- */
#define FX_TWO40 (((i64)1) << 40)

/* the significand of RN(ms 2^p / mq), p in {23, 24}; est is any estimate;
 * returns M with a flag in bit 31 when the 3 correction steps were not
 * enough (then the caller's slow path decides) */
FX u32 fx_rnq(u32 ms, u32 mq, i32 p, u32 est)
{
    i64 num = ((i64)ms) << (p + 1), den = (i64)mq;
    i64 M = (i64)est;
    for (int i = 0; i < 3; i++) {
        i64 D = num - 2 * M * den;                 /* 2 mq (v - M) */
        if (D > den || (D == den && (M & 1))) M++;
        else if (D < -den || (D == -den && (M & 1))) M--;
        else return (u32)M;
    }
    i64 D = num - 2 * M * den;
    if (D > den || (D == den && (M & 1)) || D < -den || (D == -den && (M & 1)))
        return 0x80000000u;
    return (u32)M;
}

/* exact long division (the slow path): RN(ms 2^p / mq) */
FX u32 fx_rnq_slow(u32 ms, u32 mq, i32 p)
{
    u64 num = ((u64)ms) << (p + 1);
    u64 q = 0, r = 0;
    for (int i = 63; i >= 0; i--) {
        r = (r << 1) | ((num >> i) & 1);
        q <<= 1;
        if (r >= mq) { r -= mq; q |= 1; }
    }
    /* q = floor(2v), r the remainder: v = (q + r/mq) / 2 */
    u64 M = q >> 1;
    int odd = (int)(q & 1);
    if (odd && (r != 0 || (M & 1))) M++;
    return (u32)M;
}

typedef struct { i64 U; u32 slow; } StqOut;

/* floor(RN32(S/Q) * 2^(4 + (size & 15))), clamped to +-2^40; 0 when Q is
 * not > 0 or S, Q are not finite (the model's stq_div) */
FX StqOut fx_stq_div(u32 Sb, u32 Qb, i32 size_log2)
{
    StqOut o; o.U = 0; o.slow = 0;
    UF S = uf_unpack(Sb), Q = uf_unpack(Qb);
    if (Q.cls != 1 || Q.s || S.cls == 2 || S.cls == 0) return o;
    i32 k = 4 + (size_log2 & 15);
    i32 de = S.e - Q.e;                    /* |S/Q| in (2^(de-1), 2^(de+1)) */
    if (de + 2 + k <= 0) {
        /* |RN32(S/Q)| * 2^k <= 1/2: the floor is 0, or -1 for a negative
         * quotient that does not round to zero (|S/Q| > 2^-150) */
        if (!S.s) return o;
        i32 t = de + 150;                  /* |S/Q| > 2^-150  <=>  ms 2^t > mq */
        int nz;
        if (t >= 1) nz = 1;
        else if (t <= -25) nz = 0;
        else nz = (((u64)S.m) << (t + 25)) > (((u64)Q.m) << 25);
        o.U = nz ? -1 : 0;
        return o;
    }
    i32 p = S.m >= Q.m ? 23 : 24;
    /* the estimate: both significands are exact binary32 values in
     * [2^23, 2^24), so the quotient is normal whatever the GPU's rounding */
    float f = (float)S.m / (float)Q.m;
    float fe = f * (p == 23 ? 8388608.0f : 16777216.0f);
    u32 est = (fe >= 1.0f && fe < 67108864.0f) ? (u32)fe : (u32)(1u << 23);
    u32 M = fx_rnq(S.m, Q.m, p, est);
    if (M & 0x80000000u) { M = fx_rnq_slow(S.m, Q.m, p); o.slow = 1; }
    i32 E2 = de - p + k;                   /* RN32 = M 2^(de - p) */
    i64 U;
    if (E2 >= 0) {
        if (E2 >= 17) U = FX_TWO40;
        else { U = ((i64)M) << E2; if (U > FX_TWO40) U = FX_TWO40; }
        if (S.s) U = -U;
    } else {
        i32 sh = -E2;
        if (sh >= 26) U = S.s ? -1 : 0;
        else if (!S.s) U = (i64)(M >> sh);
        else U = -(i64)((M + ((1u << sh) - 1)) >> sh);
    }
    o.U = U;
    return o;
}

/* ---- Z ------------------------------------------------------------------- */
FX UD ud_unpack64(u64 b)
{
    UD d; d.s = (u32)(b >> 63);
    u32 ex = (u32)((b >> 52) & 0x7FF);
    u64 fr = b & 0xFFFFFFFFFFFFFull;
    if (ex == 0) {
        if (fr == 0) { d.m = 0; d.e = 0; return d; }
        i32 sh = CLZ64(fr) - 11;
        d.m = fr << sh; d.e = -1074 - sh; return d;
    }
    d.m = fr | (((u64)1) << 52); d.e = (i32)ex - 1075;
    return d;
}

/* a finite binary32 as binary64 (exact) */
FX UD ud_of_f32(u32 b)
{
    UF u = uf_unpack(b);
    UD d;
    if (u.cls != 1u) { d.m = 0; d.e = 0; d.s = 0; return d; }
    d.m = ((u64)u.m) << 29; d.e = u.e - 29; d.s = u.s;
    return d;
}

/* min(floor(v), 2^32 - 1), 0 when <= 0, with v = RN64(zrow + lane) and then
 * v = RN64(v + zg4) once per block, kb times (em_gs_raster.c z_row / z_pix:
 * the four lanes stepped block by block); kb = blocks after the row's start
 * block, lane the binary32 offset */
FX u32 fx_zpix(u64 zrow_b, u64 zg4_b, u32 kb, u32 lane_b)
{
    UD zs = ud_unpack64(zg4_b);
    UD zz = ud_add(ud_unpack64(zrow_b), ud_of_f32(lane_b));
    if (zs.m != 0)
        for (u32 k = 0; k < kb; k++) zz = ud_add(zz, zs);
    if (zz.m == 0 || zz.s) return 0;
    if (zz.e >= 0) return 0xFFFFFFFFu;     /* >= 2^52 */
    i32 sh = -zz.e;
    if (sh >= 64) return 0;
    u64 f = zz.m >> sh;
    return f > 0xFFFFFFFFull ? 0xFFFFFFFFu : (u32)f;
}

/* ---- FX-C: the certified fixed-point S, T or Q ----------------------------
 * Y = c_row + k * b approximates X = s0 + W1 (s1 - s0) + W2 (s2 - s0) in
 * units 2^se with |Y - X| <= 1025.5 units; the model's binary64 chain is
 * within 2560.3 units of X (GS_GPU_DESIGN.md 4.3); MARGIN = 8192 > 3586.
 * Returns the binary32 bits, or 0xFFFFFFFF ("not certified"). */
#define FX_MARGIN 8192
FX u32 fx_cert(i64 Y, i32 se)
{
    u32 sg = Y < 0 ? 0x80000000u : 0u;
    u64 a = Y < 0 ? (u64)(-Y) : (u64)Y;
    i32 L = 64 - CLZ64(a);
    if (L < 40) return 0xFFFFFFFFu;
    i32 r = L - 24;
    u64 rem = a & ((((u64)1) << r) - 1), hf = ((u64)1) << (r - 1);
    u64 dist = rem > hf ? rem - hf : hf - rem;
    if (dist <= FX_MARGIN) return 0xFFFFFFFFu;
    u64 M = (a >> r) + (u64)(rem > hf);
    if (M >> 24) { M >>= 1; r++; }
    i32 Ex = r + se + 23;                  /* the value is M 2^(r + se) */
    if (Ex > 127) return sg | 0x7F800000u;
    if (Ex < -126) return 0xFFFFFFFFu;
    return sg | ((u32)(Ex + 127) << 23) | ((u32)M & 0x7FFFFFu);
}
/* ---- FX-P: the certified value with no row data ---------------------------
 * Y = s0' + floor((N1 d1 + N2 d2) / a), d1, d2 with A's sign folded in, all
 * in units 2^se: |Y - X| < 1.5 units. The 128-bit numerator is built from
 * 64x64 products; the floor division uses the triangle's reciprocal. */
typedef struct { u64 hi, lo; } U128;
FX U128 smul128(i64 x, i64 y)          /* x * y, two's complement */
{
    u64 ax = x < 0 ? (u64)0 - (u64)x : (u64)x, ay = y < 0 ? (u64)0 - (u64)y : (u64)y;
    U128 r; r.lo = ax * ay; r.hi = MULHI64(ax, ay);
    if ((x < 0) != (y < 0)) { r.lo = (u64)0 - r.lo; r.hi = ~r.hi + (u64)(r.lo == 0); }
    return r;
}
FX U128 add128(U128 a, U128 b) { U128 r; r.lo = a.lo + b.lo; r.hi = a.hi + b.hi + (u64)(r.lo < a.lo); return r; }

/* floor(Q / a) for a signed 128-bit Q with |Q / a| < 2^62 */
FX i64 floordiv128_recip(U128 Q, Recip rc)
{
    u32 neg = (u32)(Q.hi >> 63);
    U128 M = Q;
    if (neg) { M.lo = (u64)0 - Q.lo; M.hi = ~Q.hi + (u64)(M.lo == 0); }
    u64 Mp = (M.hi << (64 - rc.La)) | (M.lo >> rc.La);
    u64 q = MULHI64(Mp, rc.v) + Mp;
    u64 rm = M.lo - q * rc.a;
    for (int i = 0; i < 5; i++) if (rm >= rc.a) { q++; rm -= rc.a; }
    return neg ? -(i64)q - (i64)(rm != 0) : (i64)q;
}

FX i64 fx_ypix(i64 N1, i64 N2, i64 s0p, i64 d1, i64 d2, Recip rc)
{
    return s0p + floordiv128_recip(add128(smul128(N1, d1), smul128(N2, d2)), rc);
}
#endif
