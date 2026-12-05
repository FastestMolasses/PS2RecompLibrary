/*
 * Origin: extermination-port/src/game/em_area01_overlay.h @ aaa50ba1
 * Origin: extermination-port/src/game/em_area01_overlay_internal.h @ aaa50ba1
 * Origin: extermination-port/src/game/em_area01_runtime.h @ aaa50ba1
 * Origin: extermination-port/src/game/em_area01_runtime_overlay.inc @ aaa50ba1
 * Origin: extermination-port/src/game/em_area01_runtime_dispatch.inc @ aaa50ba1
 * Origin: extermination-port/src/game/em_area01_runtime.c @ aaa50ba1
 *         (TRIMMED EXCERPTS of six files, joined in one file; one Origin line per source
 *         file, because tools/sync_sources.py reads them line by line)
 * Status: reference
 * Adapt:  This is the SHAPE of how one runtime overlay's translated functions are bound, not a
 *         buildable unit and not game logic. Rename the prefix, generate one hook per callee of
 *         your overlay's translated functions, one adapter per hook and one dispatch case per
 *         entry point (the port generated these from the translated modules' prototypes; see
 *         knowledge/ps2/overlays_and_module_loading.md "Generated tables"). The addresses are
 *         Extermination's (boot ELF 0x0010xxxx..0x0023xxxx, overlay arena 0x00823500..).
 * (PS2RecompLibrary copy: not compiled or tested here. Nothing below is a translation of an
 *  original function body; the per-area translations and the generated tables were NOT copied.)
 */
#ifndef PS2LIB_OVERLAY_BINDING_PATTERN_H
#define PS2LIB_OVERLAY_BINDING_PATTERN_H

#include <stdint.h>
#include <string.h>

/* ======================================================================================
 * 1. The module contract (from em_area01_overlay.h)
 *
 * Memory model: the module owns no state. Every read and write of original memory (actor
 * records, globals, overlay data, scratchpad 0x70000000..) goes through `bytes` / `view`,
 * which maps an original address range to native bytes laid out as the original
 * (little-endian, original offsets). Pointers stored in records are original 32-bit
 * addresses and are resolved through the view again, exactly where the original
 * dereferences them.
 *
 * Callees: every boot function, every overlay function outside this set, and the actor's
 * callback are hooks named by original address. Pointer arguments are original addresses.
 * A hook returns >= 0 on success; its original result (when the original has one) is
 * written to *result. The module never simulates a callee.
 *
 * Fail-stop: a NULL mapping, a reached NULL hook or a negative hook result latches a fault
 * (address + code); from then on no hook is called, writes are discarded, the latched fault
 * is kept and the entry returns -1.
 * ====================================================================================== */

enum {
    EM_AREA01_OVL_FAULT_NONE = 0,
    EM_AREA01_OVL_FAULT_NULL_WORKER = 1,   /* reached hook is NULL */
    EM_AREA01_OVL_FAULT_WORKER_FAILED = 2, /* hook returned < 0 */
    EM_AREA01_OVL_FAULT_BAD_ADDRESS = 5    /* the view could not map an address */
};

typedef struct {
    uint32_t address; /* original callee, or the unmapped data address */
    int32_t code;     /* EM_AREA01_OVL_FAULT_* */
} EmArea01OvlFault;

typedef struct {
    void *ctx;
    /* Original memory view: native bytes for [address, address + size), or NULL when the
     * range is not mapped (fault). */
    uint8_t *(*bytes)(void *ctx, uint32_t address, uint32_t size);

    /* ---- boot callees: one hook per original callee (the real table has 53) ---------- */
    int (*w_00102760)(void *ctx, uint32_t dst, uint32_t src);
    int (*w_0011DBB8)(void *ctx, float x, float *result);
    int (*w_00122BB8)(void *ctx, int32_t *result);
    /* ... */

    /* ---- overlay callees outside this module ---------------------------------------- */
    int (*w_008282F0)(void *ctx, uint32_t actor, uint32_t matrix, int32_t *result);

    /* ---- the actor's own callback: the function-pointer WORD stored in the record (an
     * original address), called with the actor. The module never turns it into a host
     * pointer; the dispatcher resolves it (section 4). */
    int (*w_callback)(void *ctx, uint32_t function, uint32_t actor);
    /* Optional canonical view. When present it is authoritative, including a NULL refusal;
     * bytes is used only when view is NULL. write is 0 for each original load and 1 for
     * each store, even an unchanged store. */
    uint8_t *(*view)(void *ctx, uint32_t address, uint32_t size, int write);
} EmArea01OvlHooks;

/* One entry per translated original function, named by its RUNTIME address. A placement
 * owner takes the actor's original address; a script callback also returns a value. */
int em_area01_ovl_00823580(const EmArea01OvlHooks *h, uint32_t self, EmArea01OvlFault *fault);
int em_area01_ovl_00825130(const EmArea01OvlHooks *h, uint32_t self, uint32_t block,
                           uint32_t record, int32_t *result, EmArea01OvlFault *fault);

/* ======================================================================================
 * 2. Shared plumbing of the translations (from em_area01_overlay_internal.h): the memory
 *    view, the fault latch and the hook-call helpers.
 * ====================================================================================== */

typedef struct {
    const EmArea01OvlHooks *h;
    EmArea01OvlFault *fault;
    uint8_t sink[16]; /* reads/writes after a fault land here */
} A01Ovl;

static inline int a01_latch(A01Ovl *o, uint32_t address, int32_t code)
{
    if (o->fault->code == EM_AREA01_OVL_FAULT_NONE) {
        o->fault->address = address;
        o->fault->code = code;
    }
    return -1;
}

static inline int a01_failed(const A01Ovl *o) { return o->fault->code != EM_AREA01_OVL_FAULT_NONE; }

static inline uint8_t *a01_at(A01Ovl *o, uint32_t address, uint32_t size, int write)
{
    uint8_t *p = NULL;
    if (!a01_failed(o)) {
        if (size && (uint64_t)address + size <= UINT64_C(0x100000000))
            p = o->h->view ? o->h->view(o->h->ctx, address, size, write) :
                o->h->bytes ? o->h->bytes(o->h->ctx, address, size) : NULL;
        if (!p) a01_latch(o, address, EM_AREA01_OVL_FAULT_BAD_ADDRESS);
    }
    if (!p) {
        memset(o->sink, 0, sizeof o->sink);
        p = o->sink;
    }
    return p;
}

static inline uint32_t a01_u8(A01Ovl *o, uint32_t a) { return *a01_at(o, a, 1, 0); }
static inline uint32_t a01_u32(A01Ovl *o, uint32_t a)
{
    uint32_t v;
    memcpy(&v, a01_at(o, a, 4, 0), 4);
    return v;
}
static inline void a01_w8(A01Ovl *o, uint32_t a, uint32_t v)
{
    uint8_t b = (uint8_t)v;
    memcpy(a01_at(o, a, 1, 1), &b, 1);
}
static inline void a01_w32(A01Ovl *o, uint32_t a, uint32_t v) { memcpy(a01_at(o, a, 4, 1), &v, 4); }
/* (the real header also has s8/u16/s16/f32 readers and w16/wf writers; floats go through
 *  the EE float model's bit helpers, never host float arithmetic) */

/* One wrapper per hook. Arguments are evaluated by the caller before the wrapper runs, so
 * a fault latched while reading an argument stops the call. Each returns 0 on success, -1
 * when skipped or failed. */
static inline int a01_c_00102760(A01Ovl *o, uint32_t dst, uint32_t src)
{
    if (a01_failed(o)) return -1;
    if (!o->h->w_00102760) return a01_latch(o, 0x00102760u, EM_AREA01_OVL_FAULT_NULL_WORKER);
    return o->h->w_00102760(o->h->ctx, dst, src) < 0 ? a01_latch(o, 0x00102760u, EM_AREA01_OVL_FAULT_WORKER_FAILED) : 0;
}

static inline int a01_c_0011DBB8(A01Ovl *o, float x, float *result)
{
    if (a01_failed(o)) return -1;
    if (!o->h->w_0011DBB8) return a01_latch(o, 0x0011DBB8u, EM_AREA01_OVL_FAULT_NULL_WORKER);
    return o->h->w_0011DBB8(o->h->ctx, x, result) < 0 ? a01_latch(o, 0x0011DBB8u, EM_AREA01_OVL_FAULT_WORKER_FAILED) : 0;
}

/* ======================================================================================
 * 3. The composition's call record and host (from em_area01_runtime.h). One dispatcher
 *    resolves every original address for the area that is loaded; the host owns every
 *    byte and every shared worker; missing mappings/workers fail.
 * ====================================================================================== */

typedef struct {
    uint32_t function, sp;   /* original address called; the caller's stack pointer */
    uint64_t a[8];           /* integer argument lanes (a0..), sign-extended words   */
    uint32_t f[8], na, nf;   /* float argument lanes (binary32 bits); counts given   */
    uint64_t v0;             /* integer result                                       */
    uint32_t f0;             /* float result (bits)                                  */
} EmArea01Call;

typedef struct {
    void *ctx;
    uint8_t *(*bytes)(void *, uint32_t address, uint32_t size, int write);
    /* A shared native worker, with the argument lanes the caller supplied. Return 0 on
     * success, -1 on a missing/failing worker. */
    int (*worker)(void *, EmArea01Call *);
} EmArea01RuntimeHost;

typedef struct EmArea01Runtime EmArea01Runtime;   /* holds the hook tables, sp, fault, area */
int em_area01_runtime_bind_area(EmArea01Runtime *r, const EmArea01RuntimeHost *host, unsigned area);
/* Named original entry or worker; recursive module calls use this same dispatcher. The
 * first failure stays latched until a new binding. */
int em_area01_runtime_call(EmArea01Runtime *r, EmArea01Call *call);

/* ======================================================================================
 * 4. Generated adapters and dispatch (from em_area01_runtime_overlay.inc, _dispatch.inc and
 *    em_area01_runtime.c). Shown as comments because they need the full runtime struct.
 *
 * (a) One typed adapter per hook turns the hook's C signature back into a call record and
 *     re-enters the dispatcher, so a translated function's callee is found by ADDRESS:
 *
 *     static int ovl_00102760(void *ctx, uint32_t dst, uint32_t src)
 *     {
 *         EmArea01Runtime *r = ctx;
 *         EmArea01Call c = {.function = 0x00102760u, .sp = r->sp, .na = 2, .nf = 0};
 *         c.a[0] = (uint64_t)(int64_t)(int32_t)dst;
 *         c.a[1] = (uint64_t)(int64_t)(int32_t)src;
 *         return em_area01_runtime_call(r, &c);
 *     }
 *     static int ovl_0011DBB8(void *ctx, float x, float *result)
 *     {
 *         EmArea01Runtime *r = ctx;
 *         EmArea01Call c = {.function = 0x0011DBB8u, .sp = r->sp, .na = 0, .nf = 1};
 *         c.f[0] = em_ee_bits(x);
 *         int rc = em_area01_runtime_call(r, &c);
 *         if (rc == 0 && result) *result = em_ee_float(c.f0);
 *         return rc;
 *     }
 *     static void overlay_workers(EmArea01Runtime *r)
 *     {
 *         r->overlay.w_00102760 = ovl_00102760;
 *         r->overlay.w_0011DBB8 = ovl_0011DBB8;
 *         ...one line per hook...
 *     }
 *
 * (b) The actor callback keeps the stored word as an address:
 *
 *     static int overlay_callback(void *ctx, uint32_t function, uint32_t actor)
 *     {
 *         EmArea01Runtime *r = ctx;
 *         EmArea01Call c = {.function = function, .sp = r->sp, .a = {actor}, .na = 1};
 *         return em_area01_runtime_call(r, &c);
 *     }
 *
 * (c) One dispatch case per translated entry (generated from the modules' prototypes):
 *     the argument-count check, the typed call, the result written back:
 *
 *     case 0x001C25E0u:
 *         if (c->na < 2) return fail(r, c->function);
 *         rc = em_area01_math_001C25E0(&r->math, (uint32_t)c->a[0], (uint32_t)c->a[1], &u32);
 *         if (rc == 0) c->v0 = (uint64_t)(int64_t)(int32_t)u32;
 *         break;
 *
 * (d) Overlay addresses OVERLAP between areas (every overlay loads at the same arena
 *     base), so the dispatcher is keyed by (loaded area, address): the area's own overlay
 *     switch is tried first for an address at or above the arena base, and an unknown
 *     overlay address may reach only that area's explicit host workers, never another
 *     area's translation. An address nobody binds ends in the host's worker hook, which
 *     tries the generated "later" fallback (boot-ELF functions translated for other
 *     levels) and then fail-stops with the address.
 * ====================================================================================== */

#endif /* PS2LIB_OVERLAY_BINDING_PATTERN_H */
