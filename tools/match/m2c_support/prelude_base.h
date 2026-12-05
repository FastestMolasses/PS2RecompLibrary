/* prelude_base.h: the project half of the m2c prelude.
 *
 * Origin: <decomp>/tools/m2c/exterm_prelude.h @ 61be81f3 working tree (our own
 *         header; it lived in the untracked m2c checkout). The block of macro
 *         definitions it carried verbatim from m2c's m2c_macros.h is NOT here:
 *         make_prelude.py appends that block from YOUR m2c checkout.
 * Status: generic (EE/R5900 type widths; no game knowledge)
 * Adapt:  add nothing game-specific. Matched sources do not include a shared header,
 *         and a per-game struct or extern here would make m2c output compile for
 *         the wrong reason. If your project does keep headers, add them through
 *         m2c --context instead (measured to HURT under mwcc: see knowledge/compilers/m2c.md).
 *
 * The finished prelude (prelude.h, generated) is inlined ahead of
 * `m2c --valid-syntax` output so it compiles under CodeWarrior mwcc for PS2 with no
 * system headers. Base int/float widths first, then m2c's own fallback macros.
 * Local tooling only: it is trimmed back out of any file that gets committed
 * (trim_prelude.py), and later waves wrote plain C without it.
 */
#ifndef PS2_M2C_PRELUDE_H
#define PS2_M2C_PRELUDE_H

typedef signed char        s8;
typedef unsigned char      u8;
typedef short              s16;
typedef unsigned short     u16;
typedef int                s32;
typedef unsigned int       u32;
typedef long long          s64;
typedef unsigned long long u64;
typedef float              f32;
typedef double             f64;
/* decomp-permuter preprocesses base.c with `cpp -DPERMUTER` and parses it with
 * pycparser, which cannot handle GCC mode() attributes: give it a parseable struct
 * there. The real compile (no -DPERMUTER) gets the true 128-bit type. */
#ifdef PERMUTER
typedef struct { int _q0, _q1, _q2, _q3; } s128;
typedef struct { unsigned _q0, _q1, _q2, _q3; } u128;
#else
typedef int   s128 __attribute__((mode(TI)));
typedef unsigned u128 __attribute__((mode(TI)));
#endif

#ifndef NULL
#define NULL ((void *)0)
#endif

extern void *memcpy(void *, const void *, unsigned int);

/* @M2C_MACROS@  make_prelude.py replaces this line with the body of your m2c
 * checkout's m2c_macros.h (the M2C_UNK typedefs and the M2C_FIELD / M2C_ERROR / ...
 * fallback macros that --valid-syntax output uses). */

#endif /* PS2_M2C_PRELUDE_H */
