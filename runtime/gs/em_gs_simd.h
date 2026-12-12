/*
 * Origin: extermination-port/src/gs/em_gs_simd.h @ 61ae64aa
 * Status: generic
 * Adapt:  None; compiler generic vectors only (GCC >= 12 or clang, arm64 or x86-64, little endian),
 *         else EM_GS_SIMD is 0 and only the scalar loops exist. Build with -ffp-contract=off.
 *         Used by em_gs_raster.c section 9c. (PS2RecompLibrary copy: not compiled or tested here;
 *         the port's tests/gs_simd_test.c, which compares it against the scalar loops, is not copied.)
 */
/* The CPU GS model's vector layer (docs/PERFORMANCE.md L1, Progress P25).
 *
 * The specialized span loops (em_gs_raster.c section 9c) draw four pixels at
 * a time through the types and helpers below. They are the compiler's
 * generic vectors (GCC and clang: vector_size, the C operators lane by lane,
 * __builtin_convertvector and __builtin_shufflevector), not one instruction
 * set's intrinsics: every lane operation is the C operation the scalar loop
 * performs on one pixel (integer wraparound on unsigned lanes, arithmetic
 * right shifts on signed lanes, IEEE binary32 / binary64 operations with
 * -ffp-contract=off), so the same source is NEON on arm64 and SSE2 / AVX on
 * x86-64, and it gives the scalar loop's bytes by construction. The few
 * places where one instruction does better than the generic form are marked
 * EM_GS_SIMD_NATIVE and keep the generic form beside them
 * (EM_GS_SIMD_GENERIC=1 compiles only the generic forms; tests/gs_simd_test.c
 * runs both against the scalar loops).
 *
 * No float -> integer conversion here is ever out of range (the loops clamp
 * first), and no lane divides integers: the two places C leaves to the
 * machine.
 *
 * EM_GS_SIMD is 1 where the layer is compiled; 0 (other compilers, other
 * machines, EM_GS_NO_SIMD defined): only the scalar loops exist. */
#ifndef EM_GS_SIMD_H
#define EM_GS_SIMD_H

#include <stdint.h>
#include <string.h>

#if !defined(EM_GS_NO_SIMD) && (defined(__clang__) || (defined(__GNUC__) && __GNUC__ >= 12)) \
    && (defined(__aarch64__) || defined(__x86_64__)) && defined(__BYTE_ORDER__) \
    && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
#define EM_GS_SIMD 1
#else
#define EM_GS_SIMD 0
#endif

#if EM_GS_SIMD

#if defined(__aarch64__) && defined(__ARM_NEON) && !defined(EM_GS_SIMD_GENERIC)
#include <arm_neon.h>
#define EM_GS_SIMD_NATIVE 1
#else
#define EM_GS_SIMD_NATIVE 0
#endif

/* four pixels: one lane a pixel */
typedef uint32_t sv4u32 __attribute__((vector_size(16)));
typedef int32_t sv4s32 __attribute__((vector_size(16)));
typedef int16_t sv4s16 __attribute__((vector_size(8)));
typedef float sv4f32 __attribute__((vector_size(16)));
typedef double sv4f64 __attribute__((vector_size(32)));
typedef int64_t sv4s64 __attribute__((vector_size(32)));
typedef uint64_t sv4u64 __attribute__((vector_size(32)));
/* four pixels: one lane a channel (R, G, B, A of pixel 0, then pixel 1 ...),
 * the byte order of a PSMCT32 word on a little-endian host */
typedef uint8_t sv16u8 __attribute__((vector_size(16)));
typedef uint16_t sv16u16 __attribute__((vector_size(32)));
typedef int16_t sv16s16 __attribute__((vector_size(32)));
typedef int32_t sv16s32 __attribute__((vector_size(64)));
typedef int16_t sv8s16 __attribute__((vector_size(16)));

#define SV_INLINE static inline __attribute__((always_inline))
#define SV_CONV(T, v) __builtin_convertvector((v), T)
/* lane select: m's lanes are all ones or zero, of a's and b's type */
#define SV_SEL(m, a, b) (((a) & (m)) | ((b) & ~(m)))

/* the pixel masks (all ones / zero a lane) as four bits, lane 0 the lowest */
SV_INLINE unsigned sv_bits(sv4u32 m)
{
#if EM_GS_SIMD_NATIVE
    return vaddvq_u32(vandq_u32(m, (sv4u32){1u, 2u, 4u, 8u}));
#else
    return (m[0] & 1u) | (m[1] & 2u) | (m[2] & 4u) | (m[3] & 8u);
#endif
}

/* a pixel's alpha lane (lane 3 of its four) in all four of its lanes */
SV_INLINE sv16s16 sv_alpha_lanes(sv16s16 v)
{
    return __builtin_shufflevector(v, v, 3, 3, 3, 3, 7, 7, 7, 7, 11, 11, 11, 11, 15, 15, 15, 15);
}

/* a value a pixel in the pixel's four channel lanes */
SV_INLINE sv16s16 sv_pixel_lanes(sv4s16 v)
{
    return __builtin_shufflevector(v, v, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3);
}

/* a channel-lane mask's alpha lanes as a pixel mask */
SV_INLINE sv4u32 sv_alpha_mask(sv16s16 m)
{
    const sv4s16 a = __builtin_shufflevector(m, m, 3, 7, 11, 15);
    return (sv4u32)SV_CONV(sv4s32, a);
}

/* Three products of 16-bit lanes, shifted right (arithmetic: the floor), each
 * for operands in the range its caller has (section 9c, spv_src4):
 *   SV_MULSHR14(t, m): t in 0..255, m in 0..32767; (t * m) >> 14
 *   SV_MULSHR15(d, f): d in -255..255, f in 0..32767; (d * f) >> 15
 *   SV_MULSHR7(d, c):  d in -255..255, c in 0..255; (d * c) >> 7
 * The generic form multiplies in 32-bit lanes. The native form is one
 * doubling multiply that returns the high half, floor(2 a b / 2^16) (NEON
 * SQRDMULH's unrounded twin SQDMULH; on SSE2 PMULHW of a and 2 b): with the
 * operands scaled so that 2 a b / 2^16 is the wanted quotient exactly
 * ((2 t) m / 2^15, d f / 2^15, (32 d) (8 c) / 2^15), within 16 bits, and
 * never both -32768 (its only saturating case). */
#define SV_MULSHR_GENERIC(a, b, n) SV_CONV(sv16s16, (SV_CONV(sv16s32, (a)) * SV_CONV(sv16s32, (b))) >> (n))
#if EM_GS_SIMD_NATIVE
SV_INLINE sv16s16 sv_dmulh(sv16s16 a, sv16s16 b)
{
    const sv8s16 lo = (sv8s16)vqdmulhq_s16((int16x8_t)__builtin_shufflevector(a, a, 0, 1, 2, 3, 4, 5, 6, 7),
                                           (int16x8_t)__builtin_shufflevector(b, b, 0, 1, 2, 3, 4, 5, 6, 7));
    const sv8s16 hi = (sv8s16)vqdmulhq_s16((int16x8_t)__builtin_shufflevector(a, a, 8, 9, 10, 11, 12, 13, 14, 15),
                                           (int16x8_t)__builtin_shufflevector(b, b, 8, 9, 10, 11, 12, 13, 14, 15));
    return __builtin_shufflevector(lo, hi, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15);
}
#define SV_MULSHR14(t, m) sv_dmulh((t) * 2, (m))
#define SV_MULSHR15(d, f) sv_dmulh((d), (f))
#define SV_MULSHR7(d, c) sv_dmulh((d) * 32, (c) * 8)
#else
#define SV_MULSHR14(t, m) SV_MULSHR_GENERIC(t, m, 14)
#define SV_MULSHR15(d, f) SV_MULSHR_GENERIC(d, f, 15)
#define SV_MULSHR7(d, c) SV_MULSHR_GENERIC(d, c, 7)
#endif

#endif /* EM_GS_SIMD */
#endif
