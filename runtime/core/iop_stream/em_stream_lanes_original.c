/*
 * Origin: extermination-port/src/game/em_stream_lanes_original.c @ 61ae64aa
 * Status: reference
 * Adapt:  Game logic translation (this game's music/voice lane state machine), kept for the technique:
 *         one storage for the original bytes, worker table for every callee, integer-only EE float
 *         helpers, fail-stop on rows outside the supplied tables. Not reusable as code.
 * (PS2RecompLibrary copy: not compiled or tested here; it includes game-side headers
 *  (game/em_*.h) that are not all in the library. See knowledge/ps2/iop_and_disc_streams.md.)
 */
/* Original EE stream lanes (see em_stream_lanes_original.h and
 * docs/STREAM_LANES.md). Every function below is the original of the same
 * address; comments cite original addresses and offsets. Float constants
 * are the original bit patterns and every COP1 operation follows the EE
 * rules of docs/EE_FLOAT_MODEL.md (bit-exact, on raw binary32 words). */
#include "game/em_stream_lanes_original.h"

#include "game/em_ee_float.h"

#include <string.h>

#define F_16383 0x467FFC00u    /* 16383.0: fade numerator, 001FABF0 fade-0 step */
#define F_M16383 0xC67FFC00u   /* -16383.0: 001FAD70 fade-0 step */
#define F_TICKS 0x3D98EAD6u    /* 0.074666664 (001FA790) */
#define F_60 0x42700000u       /* 60.0 */
#define F_30 0x41F00000u       /* 30.0 */
#define F_2 0x40000000u        /* 2.0 (lane 0 only) */

/* D_0025DD30 music rows before D_0025E170 (the voice table). */
#define EM_STREAM_MUSIC_ROWS 68u

/* ------------------------------------------------------------------------
 * EE COP1 (docs/EE_FLOAT_MODEL.md section 2): every single-precision add,
 * subtract, multiply, divide, int-to-float conversion, negation and compare
 * below is the shared integer-only model in game/em_ee_float.h (section 6),
 * on raw binary32 words. No host float operation is performed in this module. */

/* Exponent field, for the integer soft-float leaves below (not COP1). */
static uint32_t fexp(uint32_t b) { return (b >> 23) & 0xFFu; }

/* ------------------------------------------------------------------------
 * 001278C0 (soft-float unpack) as used by 001281C0 / 00128250: exponent
 * field 0 is class 2 (zero; the fraction is ignored), 255 with fraction 0
 * is class 4 (Inf), 255 otherwise class 0/1 (NaN); else class 3 with
 * exponent e - 127 and fraction (f << 7) | 0x40000000. */

/* 001281C0 float_to_int: class 2 / NaN -> 0; Inf and exponent >= 31
 * saturate by sign; exponent < 0 -> 0; else fraction >> (30 - exponent),
 * negated when the sign is set. */
int32_t em_stream_lanes_001281C0(uint32_t b)
{
    uint32_t e = fexp(b), sign = b >> 31, frac;
    int32_t x;
    uint32_t v;
    if (e == 0)
        return 0;
    if (e == 0xFF) {
        if (b & 0x7FFFFFu)
            return 0;
        return sign ? (int32_t)0x80000000u : 0x7FFFFFFF;
    }
    x = (int32_t)e - 127;
    if (x < 0)
        return 0;
    if (x >= 31)
        return sign ? (int32_t)0x80000000u : 0x7FFFFFFF;
    frac = ((b & 0x7FFFFFu) << 7) | 0x40000000u;
    v = frac >> (30 - x);
    return sign ? (int32_t)(0u - v) : (int32_t)v;
}

/* 00128250 float -> unsigned (its a0 is not read): class 2 / NaN / sign set
 * -> 0; Inf -> 0xFFFFFFFF; exponent < 0 -> 0; >= 32 -> 0xFFFFFFFF; 31 ->
 * fraction << 1; else fraction >> (30 - exponent). */
uint32_t em_stream_lanes_00128250(uint32_t b)
{
    uint32_t e = fexp(b), frac;
    int32_t x;
    if (e == 0)
        return 0;
    if (e == 0xFF && (b & 0x7FFFFFu))
        return 0;
    if (b >> 31)
        return 0;
    if (e == 0xFF)
        return 0xFFFFFFFFu;
    x = (int32_t)e - 127;
    if (x < 0)
        return 0;
    if (x >= 32)
        return 0xFFFFFFFFu;
    frac = ((b & 0x7FFFFFu) << 7) | 0x40000000u;
    if (x == 31)
        return frac << 1;
    return frac >> (30 - x);
}

/* ------------------------------------------------------------------------ */

static int fault(EmStreamLanes *L, uint32_t address, int32_t code)
{
    if (L->fault.code == EM_STREAM_FAULT_NONE) {
        L->fault.address = address;
        L->fault.code = code;
    }
    return -1;
}

static int latched(const EmStreamLanes *L) { return L->fault.code != EM_STREAM_FAULT_NONE; }

static int leave(EmStreamLanes *L, uint32_t callee, int result)
{
    return result < 0 ? fault(L, callee, EM_STREAM_FAULT_WORKER_FAILED) : 0;
}

static int lane_ok(EmStreamLanes *L, uint32_t fn, int32_t lane)
{
    return (lane >= 0 && lane < EM_STREAM_LANES) ? 0 : fault(L, fn, EM_STREAM_FAULT_BAD_INDEX);
}

static EmStreamLanesGlobals *globals(EmStreamLanes *L, uint32_t fn)
{
    if (!L->globals)
        fault(L, fn, EM_STREAM_FAULT_NULL_WORKER);
    return L->globals;
}

void em_stream_lanes_bind(EmStreamLanes *L, const EmStreamLanesData *data,
                          EmStreamLanesGlobals *g, const EmStreamLanesWorkers *w)
{
    L->data = data;
    L->globals = g;
    if (w)
        L->workers = *w;
    else
        memset(&L->workers, 0, sizeof L->workers);
    L->fault.address = 0;
    L->fault.code = EM_STREAM_FAULT_NONE;
}

/* 001157F0 through its worker. */
static int iop(EmStreamLanes *L, int32_t cmd, int32_t a1, int32_t a2, int32_t a3)
{
    if (!L->workers.w_001157F0)
        return fault(L, 0x001157F0u, EM_STREAM_FAULT_NULL_WORKER);
    return leave(L, 0x001157F0u, L->workers.w_001157F0(L->workers.ctx, cmd, a1, a2, a3));
}

/* 0011A608(mask, a1, a2): 001157F0(0x40, mask & 0xFFFFFF,
 * (mask >> 24) & 0xFFFFFF (dsrl), (a1 << 16) | a2). */
static int cmd_0011A608(EmStreamLanes *L, uint64_t mask, int32_t a1, int32_t a2)
{
    return iop(L, EM_STREAM_CMD_0011A608, (int32_t)(mask & 0xFFFFFFu),
               (int32_t)((mask >> 24) & 0xFFFFFFu), (int32_t)(((uint32_t)a1 << 16) | (uint32_t)a2));
}

/* 0011A6A0 / 0011A6E8(mask): 001157F0(0x42 / 0x43, lo24, hi24, 0). */
static int cmd_mask(EmStreamLanes *L, int32_t cmd, uint64_t mask)
{
    return iop(L, cmd, (int32_t)(mask & 0xFFFFFFu), (int32_t)((mask >> 24) & 0xFFFFFFu), 0);
}

int em_stream_lanes_0011A608(EmStreamLanes *L, uint64_t mask, int32_t a1, int32_t a2)
{
    if (latched(L))
        return -1;
    return cmd_0011A608(L, mask, a1, a2);
}

int em_stream_lanes_00119828(EmStreamLanes *L, int32_t a0, int32_t a1, int32_t a2)
{
    if (latched(L))
        return -1;
    return iop(L, EM_STREAM_CMD_00119828, a0, a1, a2);
}

/* 0011A730(voice): word[voice] of D_00281880 when (unsigned)voice < 0x30. */
static int voice_status(EmStreamLanes *L, uint32_t fn, int32_t voice, int32_t *out)
{
    EmStreamLanesGlobals *g = globals(L, fn);
    *out = 0;
    if (!g)
        return -1;
    if ((uint32_t)voice >= EM_STREAM_VOICE_STATUS)
        return 0;
    if (!g->d281880)
        return fault(L, 0x00281880u, EM_STREAM_FAULT_NULL_WORKER);
    *out = g->d281880[voice];
    return 0;
}

/* ------------------------------------------------------------------------ */

/* 001FAAC0(lane): when active, 0011A6E8(+0x08); active = 0; cue = 0;
 * +0x03 = 0. */
static int lane_release(EmStreamLanes *L, int32_t lane)
{
    EmStreamLanesState *s = &L->state;
    if (lane_ok(L, 0x001FAAC0u, lane))
        return -1;
    if (s->active[lane] == 0)
        return 0;
    if (cmd_mask(L, EM_STREAM_CMD_0011A6E8, s->lane[lane].voice_mask))
        return -1;
    s->active[lane] = 0;
    s->cue[lane] = 0;
    s->lane[lane].load = 0;
    return 0;
}

int em_stream_lanes_001FAAC0(EmStreamLanes *L, int32_t lane)
{
    return latched(L) ? -1 : lane_release(L, lane);
}

static int fade_in(EmStreamLanes *L, int32_t lane, int32_t cue, int32_t fade, int32_t enable);

/* 001FA790(lane, cue). */
static int lane_start(EmStreamLanes *L, int32_t lane, int32_t cue)
{
    EmStreamLanesState *s = &L->state;
    EmStreamLanesGlobals *g;
    EmStreamLane *r;
    const EmStreamClip *row;
    uint32_t f, half, size;

    if (lane_ok(L, 0x001FA790u, lane))
        return -1;
    if (s->active[lane] != 0 || cue == 0)
        return 0;
    s->cue[lane] = cue;                      /* stored to D_00282178[lane] */
    if (!L->data)
        return fault(L, 0x001FA790u, EM_STREAM_FAULT_NULL_WORKER);
    if (!(g = globals(L, 0x001FA790u)))
        return -1;
    r = &s->lane[lane];
    if (lane != 0) {
        if (!L->data->voice || cue < 0 || (uint32_t)cue >= L->data->voice_count)
            return fault(L, 0x0025E170u, EM_STREAM_FAULT_BAD_INDEX);
        row = &L->data->voice[cue];
        r->base_sector = s->voice_sector + (uint32_t)row->sector;
        r->start_time = g->d810E90;
        f = em_ee_cvt_s_w_bits(em_ee_int_word(row->size >> 11)); /* arithmetic shift: sectors */
        f = em_ee_sub_bits(em_ee_mul_bits(F_60, em_ee_mul_bits(F_TICKS, f)), F_30);
    } else {
        /* The original reads D_0025DD30 + 16 * cue with no bound. The music
         * table has exactly EM_STREAM_MUSIC_ROWS rows and the voice table
         * D_0025E170 starts right after it (0x25DD30 + 16 * 68 = 0x25E170),
         * so a cue past the music rows is the voice row cue - 68. Anything
         * beyond both supplied tables faults. */
        if (!L->data->music || cue < 0)
            return fault(L, 0x0025DD30u, EM_STREAM_FAULT_BAD_INDEX);
        if ((uint32_t)cue < L->data->music_count)
            row = &L->data->music[cue];
        else if (L->data->music_count == EM_STREAM_MUSIC_ROWS && L->data->voice &&
                 (uint32_t)cue - EM_STREAM_MUSIC_ROWS < L->data->voice_count)
            row = &L->data->voice[(uint32_t)cue - EM_STREAM_MUSIC_ROWS];
        else
            return fault(L, 0x0025DD30u, EM_STREAM_FAULT_BAD_INDEX);
        s->music_clip = cue;                                 /* D_00275B2C */
        r->base_sector = s->music_sector + (uint32_t)row->sector;
        r->start_time = g->d810E90;
        f = em_ee_cvt_s_w_bits(em_ee_int_word(row->size >> 11));
        f = em_ee_div_bits(em_ee_mul_bits(F_TICKS, f), F_2);
        f = em_ee_sub_bits(em_ee_mul_bits(F_60, f), F_30);
    }
    r->duration = em_stream_lanes_00128250(f);               /* D_0028201C */
    r->loop = row->loop;                                     /* row +0xC */
    r->loop_sector = r->base_sector;
    r->end_sector = (uint32_t)((int32_t)((uint32_t)row->size + 0x7FFu) >> 11) + r->base_sector;
    r->state = 1;
    r->last_half = 1;
    r->half = 2;
    r->load = 1;
    r->read_addr = r->buffer;
    r->read_sector = r->base_sector;
    half = r->buffer_size >> 1;
    size = (uint32_t)row->size;
    if (half < size)
        r->read_count = (half + 0x7FFu) >> 11;                        /* srl */
    else
        r->read_count = (uint32_t)((int32_t)(size + 0x7FFu) >> 11);   /* sra */
    s->active[lane] = 1;
    return fade_in(L, lane, cue, 0, 0);
}

int em_stream_lanes_001FA790(EmStreamLanes *L, int32_t lane, int32_t cue)
{
    return latched(L) ? -1 : lane_start(L, lane, cue);
}

/* 001FABF0(lane, cue, fade, enable). With enable: only for an inactive lane,
 * +0x58 = 0, 001FA790(lane, cue), 0011A608(+0x08, 0, 0). Then (or, without
 * enable, for an active lane) +0x5C = 0 and +0x54 = 16383 / fade (16383.0
 * for fade 0). */
static int fade_in(EmStreamLanes *L, int32_t lane, int32_t cue, int32_t fade, int32_t enable)
{
    EmStreamLanesState *s = &L->state;
    EmStreamLane *r;
    if (lane_ok(L, 0x001FABF0u, lane))
        return -1;
    r = &s->lane[lane];
    if (enable != 0) {
        if (s->active[lane] != 0)
            return 0;
        r->volume = 0;
        if (lane_start(L, lane, cue))
            return -1;
        if (cmd_0011A608(L, r->voice_mask, 0, 0))
            return -1;
    } else if (s->active[lane] == 0) {
        return 0;
    }
    r->release = 0;
    r->fade_step = fade != 0 ? em_ee_div_bits(F_16383, em_ee_cvt_s_w_bits(em_ee_int_word(fade))) : F_16383;
    return 0;
}

int em_stream_lanes_001FABF0(EmStreamLanes *L, int32_t lane, int32_t cue, int32_t fade, int32_t enable)
{
    return latched(L) ? -1 : fade_in(L, lane, cue, fade, enable);
}

/* 001FAD70(lane, fade, release): for an active lane, +0x5C = (s8)release and
 * +0x54 = -(16383 / fade) (-16383.0 for fade 0). */
int em_stream_lanes_001FAD70(EmStreamLanes *L, int32_t lane, int32_t fade, int32_t release)
{
    EmStreamLane *r;
    if (latched(L) || lane_ok(L, 0x001FAD70u, lane))
        return -1;
    if (L->state.active[lane] == 0)
        return 0;
    r = &L->state.lane[lane];
    r->release = (int8_t)release;
    r->fade_step = fade != 0 ? em_ee_neg_bits(em_ee_div_bits(F_16383, em_ee_cvt_s_w_bits(em_ee_int_word(fade)))) : F_M16383;
    return 0;
}

/* 001FAB50: 001FAAC0(0); D_008106F4 = 0. */
static int music_release(EmStreamLanes *L)
{
    EmStreamLanesGlobals *g;
    if (lane_release(L, 0))
        return -1;
    if (!(g = globals(L, 0x001FAB50u)))
        return -1;
    g->d8106F4 = 0;
    return 0;
}

int em_stream_lanes_001FAB50(EmStreamLanes *L) { return latched(L) ? -1 : music_release(L); }

/* 001FAB80: 001FAAC0(1); 001FAAC0(2); D_008106F5 = 0. */
static int voice_release(EmStreamLanes *L)
{
    EmStreamLanesGlobals *g;
    if (lane_release(L, 1) || lane_release(L, 2))
        return -1;
    if (!(g = globals(L, 0x001FAB80u)))
        return -1;
    g->d8106F5 = 0;
    return 0;
}

int em_stream_lanes_001FAB80(EmStreamLanes *L) { return latched(L) ? -1 : voice_release(L); }

/* 001FA570: 00121A28(D_00281CF0, 0xFF, 0x40) (every slot -1);
 * D_00275B34 = 0; D_00275B30 = 0. */
static void ring_reset(EmStreamLanesState *s)
{
    memset(s->ring, 0xFF, sizeof s->ring);
    s->ring_tail = 0;
    s->ring_head = 0;
}

int em_stream_lanes_001FA570(EmStreamLanes *L)
{
    if (latched(L))
        return -1;
    ring_reset(&L->state);
    return 0;
}

/* 001FABB0: 001FA570; 001FAB50; 001FAB80; D_00282157 = 0. */
static int stop_all(EmStreamLanes *L)
{
    ring_reset(&L->state);
    if (music_release(L) || voice_release(L))
        return -1;
    L->state.read_phase = 0;
    return 0;
}

int em_stream_lanes_001FABB0(EmStreamLanes *L) { return latched(L) ? -1 : stop_all(L); }

/* 001FD470(mask): bit 0 -> 001FBC50(); bit 1 -> 001FABB0(). */
int em_stream_lanes_001FD470(EmStreamLanes *L, int32_t mask)
{
    if (latched(L))
        return -1;
    if (mask & 1) {
        if (!L->workers.w_001FBC50)
            return fault(L, 0x001FBC50u, EM_STREAM_FAULT_NULL_WORKER);
        if (leave(L, 0x001FBC50u, L->workers.w_001FBC50(L->workers.ctx)))
            return -1;
    }
    if (mask & 2)
        return stop_all(L);
    return 0;
}

/* 001FAE70(a0) (byte-matched C). */
static int music_select(EmStreamLanes *L, int32_t a0)
{
    EmStreamLanesState *s = &L->state;
    EmStreamLanesGlobals *g;
    int32_t s0, s2, rng;

    if (!L->workers.w_001FC280)
        return fault(L, 0x001FC280u, EM_STREAM_FAULT_NULL_WORKER);
    if (leave(L, 0x001FC280u, L->workers.w_001FC280(L->workers.ctx)))
        return -1;
    if (!(g = globals(L, 0x001FAE70u)))
        return -1;
    s0 = (int32_t)((uint32_t)g->d8106C8 & 0xFF00u) >> 8;
    if (g->d810D38 != 0) {
        s0 &= 0x80;
        s0 |= g->d810D38;
    }
    if (g->d810700 != 0x15 && g->d810D38 != 0xB && g->d810D38 != 0xC && g->d810D38 != 0x17 &&
        g->d8104E4 == 1) {
        if (s->cue[0] != 0x18) {
            if (lane_release(L, 0))
                return -1;
            return fade_in(L, 0, 0x18, 0x40, 1);
        }
        return 0;
    }
    if (!L->workers.w_00122BB8)
        return fault(L, 0x00122BB8u, EM_STREAM_FAULT_NULL_WORKER);
    rng = 0;
    if (leave(L, 0x00122BB8u, L->workers.w_00122BB8(L->workers.ctx, &rng)))
        return -1;
    s2 = (rng >> 16) & 0x7F;
    if (a0 != 0) {
        if (music_release(L))
            return -1;
        s0 &= 0x7F;
        if (s0 != 0)
            return fade_in(L, 0, s0, s2 + 0x10E, 1);
        return 0;
    }
    s0 &= 0x7F;
    if (s0 == 0)
        return music_release(L);
    if (s->active[0] == 0 || s->cue[0] != s0) {
        if (music_release(L))
            return -1;
        return fade_in(L, 0, s0, s2 + 0x10E, 1);
    }
    return 0;
}

int em_stream_lanes_001FAE70(EmStreamLanes *L, int32_t a0) { return latched(L) ? -1 : music_select(L, a0); }

/* 001FAFD0 (byte-matched C): only while 0x70003B90 is set and 0x70003B8D
 * is clear. With D_008104E4 == 1: when the lane-0 cue D_00282178 is below
 * 0x1D, D_00810D38 is none of 0xB / 0xC / 0x17 and D_00810700 is not 0x15,
 * and the cue is not already 0x18, 001FAAC0(0) then 001FABF0(0, 0x18, 0xB4,
 * 1). Otherwise, when the cue is 0x18, 001FAE70(1). */
int em_stream_lanes_001FAFD0(EmStreamLanes *L, uint8_t spad3B90, uint8_t spad3B8D)
{
    EmStreamLanesGlobals *g;
    if (latched(L))
        return -1;
    if (spad3B90 == 0 || spad3B8D != 0)
        return 0;
    if (!(g = globals(L, 0x001FAFD0u)))
        return -1;
    const int32_t cue = L->state.cue[0];
    if (g->d8104E4 == 1) {
        if (!(cue < 0x1D && g->d810D38 != 0xB && g->d810D38 != 0xC && g->d810D38 != 0x17 &&
              g->d810700 != 0x15))
            return 0;
        if (cue == 0x18)
            return 0;
        if (lane_release(L, 0))
            return -1;
        return fade_in(L, 0, 0x18, 0xB4, 1);
    }
    if (cue == 0x18)
        return music_select(L, 1);
    return 0;
}

/* 001FB0B0(cue): D_00810D38 = cue; 001FAE70(1). */
int em_stream_lanes_001FB0B0(EmStreamLanes *L, int32_t cue)
{
    EmStreamLanesGlobals *g;
    if (latched(L))
        return -1;
    if (!(g = globals(L, 0x001FB0B0u)))
        return -1;
    g->d810D38 = cue;
    return music_select(L, 1);
}

/* 001FA5F0: pop the ring slot at D_00275B34 into the first idle voice lane
 * (1, then 2); a consumed slot becomes -1 and the pop index advances. */
static int ring_pop(EmStreamLanes *L)
{
    EmStreamLanesState *s = &L->state;
    int32_t v;
    if (s->ring_tail < 0 || s->ring_tail >= EM_STREAM_RING)
        return fault(L, 0x00275B34u, EM_STREAM_FAULT_BAD_INDEX);
    v = s->ring[s->ring_tail];
    if (v == -1)
        return 0;
    if (s->active[1] == 0) {
        if (lane_start(L, 1, v))
            return -1;
        v = -1;
    } else if (s->active[2] == 0) {
        if (lane_start(L, 2, v))
            return -1;
        v = -1;
    }
    if (v == -1) {
        s->ring[s->ring_tail] = v;
        s->ring_tail = (int8_t)((s->ring_tail + 1) & 0xF);
    }
    return 0;
}

int em_stream_lanes_001FA5F0(EmStreamLanes *L) { return latched(L) ? -1 : ring_pop(L); }

/* 001FA0D0: the disc read sequencer over D_00282157 (phase) and D_00282158
 * (lane). */
static int read_step(EmStreamLanes *L)
{
    EmStreamLanesState *s = &L->state;
    const EmStreamLanesWorkers *w = &L->workers;
    int32_t idx, result;
    uint8_t mode[3];

    switch (s->read_phase) {
    case 0:
        idx = s->read_lane;
        while (idx < 3) {
            if (idx < 0)
                return fault(L, 0x001FA0D0u, EM_STREAM_FAULT_BAD_INDEX);
            if (s->lane[idx].load == 1) {
                s->read_phase = (int8_t)(s->read_phase + 1);
                s->read_lane = (int8_t)idx;
                break;
            }
            idx = (int8_t)(idx + 1);
        }
        if (s->read_phase == 0)
            s->read_lane = 0;
        return 0;
    case 1:
        idx = s->read_lane;
        if (idx < 0 || idx >= 3)
            return fault(L, 0x001FA0D0u, EM_STREAM_FAULT_BAD_INDEX);
        if (s->lane[idx].load != 1) {
            idx = (int8_t)(idx + 1);
            s->read_phase = 0;
            s->read_lane = (int8_t)(idx < 3 ? idx : 0);
            return 0;
        }
        if (!w->w_00113280)
            return fault(L, 0x00113280u, EM_STREAM_FAULT_NULL_WORKER);
        result = 0;
        if (leave(L, 0x00113280u, w->w_00113280(w->ctx, 1, &result)))
            return -1;
        if (result != 2)
            return 0;
        mode[0] = mode[1] = mode[2] = 0;
        if (!w->w_00112610)
            return fault(L, 0x00112610u, EM_STREAM_FAULT_NULL_WORKER);
        result = 0;
        if (leave(L, 0x00112610u,
                  w->w_00112610(w->ctx, s->lane[idx].read_sector, s->lane[idx].read_count,
                                s->lane[idx].read_addr, mode, &result)))
            return -1;
        if (result != 0)
            s->read_phase = (int8_t)(s->read_phase + 1);
        return 0;
    case 2:
        idx = s->read_lane;
        if (idx < 0 || idx >= 3)
            return fault(L, 0x001FA0D0u, EM_STREAM_FAULT_BAD_INDEX);
        if (s->lane[idx].load != 1) {
            if (!w->w_00113478)
                return fault(L, 0x00113478u, EM_STREAM_FAULT_NULL_WORKER);
            if (leave(L, 0x00113478u, w->w_00113478(w->ctx, 1)))
                return -1;
            s->read_phase = 0;
            idx = (int8_t)(idx + 1);
            s->read_lane = (int8_t)(idx < 3 ? idx : 0);
            return 0;
        }
        if (!w->w_00112D18)
            return fault(L, 0x00112D18u, EM_STREAM_FAULT_NULL_WORKER);
        result = 0;
        if (leave(L, 0x00112D18u, w->w_00112D18(w->ctx, 1, &result)))
            return -1;
        if (result == 0) {
            s->read_phase = 0;
            s->lane[idx].load = 2;
            idx = (int8_t)(idx + 1);
            s->read_lane = (int8_t)(idx < 3 ? idx : 0);
        }
        return 0;
    default:
        return 0;
    }
}

int em_stream_lanes_001FA0D0(EmStreamLanes *L) { return latched(L) ? -1 : read_step(L); }

/* 001FA330: per active lane with a nonzero +0x54, step +0x58 toward the cap
 * (0x3FFF; 0x3000 for lane 0 while D_0028215B != 0) or down to 0 (then
 * 001FAAC0 when +0x5C != 0), and send the volume words. */
static int volume_step(EmStreamLanes *L)
{
    EmStreamLanesState *s = &L->state;
    int32_t i, cap, a, b;
    for (i = 0; i < EM_STREAM_LANES; i++) {
        EmStreamLane *r = &s->lane[i];
        cap = i != 0 ? 0x3FFF : (s->mono != 0 ? 0x3000 : 0x3FFF);
        if (s->active[i] == 0)
            continue;
        if (em_ee_c_eq_bits(r->fade_step, 0))
            continue;
        r->volume = em_ee_add_bits(r->volume, r->fade_step);
        if (!em_ee_c_le_bits(r->fade_step, 0)) {
            uint32_t capf = em_ee_cvt_s_w_bits(em_ee_int_word(cap));
            if (!em_ee_c_lt_bits(r->volume, capf)) {
                r->fade_step = 0;
                r->volume = capf;
            }
        } else if (em_ee_c_le_bits(r->volume, 0)) {
            r->fade_step = 0;
            r->volume = 0;
            if (r->release != 0 && lane_release(L, i))
                return -1;
        }
        if (i != 0) {
            a = em_stream_lanes_001281C0(r->volume);
            b = em_stream_lanes_001281C0(r->volume);
            if (cmd_0011A608(L, r->voice_mask, a, b))
                return -1;
        } else if (s->mono == 0) {
            b = em_stream_lanes_001281C0(r->volume);
            if (cmd_0011A608(L, (uint64_t)1 << ((uint32_t)r->voice & 63u), 0, b))
                return -1;
            a = em_stream_lanes_001281C0(r->volume);
            if (cmd_0011A608(L, (uint64_t)1 << ((uint32_t)s->voice_right & 63u), a, 0))
                return -1;
        } else {
            a = em_stream_lanes_001281C0(r->volume);
            b = em_stream_lanes_001281C0(r->volume);
            if (cmd_0011A608(L, (uint64_t)1 << ((uint32_t)r->voice & 63u), a, b))
                return -1;
            a = em_stream_lanes_001281C0(r->volume);
            b = em_stream_lanes_001281C0(r->volume);
            if (cmd_0011A608(L, (uint64_t)1 << ((uint32_t)s->voice_right & 63u), a, b))
                return -1;
        }
    }
    return 0;
}

int em_stream_lanes_001FA330(EmStreamLanes *L) { return latched(L) ? -1 : volume_step(L); }

/* 001F9CF0: per lane the timer end, the half-buffer switch 0/1/2 and the
 * hold bytes (D_008106F4 for lane 0, D_008106F5 for 1/2); then 001FA0D0,
 * 001FA5F0, 001FA330; then 0011A6E8 for every inactive lane whose voice
 * status is nonzero. */
static int service(EmStreamLanes *L)
{
    EmStreamLanesState *s = &L->state;
    EmStreamLanesGlobals *g = globals(L, 0x001F9CF0u);
    int32_t i, v0;
    uint32_t v1, a0, a1, last;
    if (!g)
        return -1;
    for (i = 0; i < EM_STREAM_LANES; i++) {
        EmStreamLane *r = &s->lane[i];
        uint8_t *hold = i != 0 ? &g->d8106F5 : &g->d8106F4;
        if (s->active[i] == 0)
            continue;
        if (s->active[i] == 2 && r->loop == 0) {
            last = r->start_time;
            if (g->d810E90 < last) {
                a1 = g->d810E90;
                r->remaining = (int32_t)(r->duration - ((0xFFFFFFFFu - last) + g->d810E90));
            } else {
                a1 = g->d810E90 - last;
                r->remaining = (int32_t)(r->duration - a1);
            }
            if (!(a1 < r->duration)) {
                if (lane_release(L, i))
                    return -1;
                continue;
            }
        }
        if (r->state == 2) {
            if (*hold != 0)
                continue;
            r->state = 0;
            s->active[i] = (int8_t)(s->active[i] + 1);
            r->start_time = g->d810E90;
            if (cmd_mask(L, EM_STREAM_CMD_0011A6A0, r->voice_mask))
                return -1;
            continue;
        }
        if (r->state != 1) {
            if (r->state != 0)
                continue;
            if (voice_status(L, 0x001F9CF0u, r->voice, &v0))
                return -1;
            if (v0 == 0)
                continue;
            if ((uint32_t)v0 < (r->buffer_size >> 1)) {
                r->half = 1;
                r->read_addr = r->buffer + (r->buffer_size >> 1);
            } else {
                r->half = 2;
                r->read_addr = r->buffer;
            }
            if (r->last_half == r->half)
                continue;
            r->state = 1;
            r->load = 1;
            v1 = r->end_sector - r->read_sector;
            a0 = ((r->buffer_size >> 1) + 0x7FFu) >> 11;
            r->read_count = a0 < v1 ? a0 : v1;
        }
        /* state 1 (and the state-0 fall-through) */
        if (r->load != 2)
            continue;
        r->read_addr += r->read_count << 11;
        a1 = r->half == 1 ? r->buffer + r->buffer_size : r->buffer + (r->buffer_size >> 1);
        if (r->read_addr != a1) {
            r->load = 1;
            r->read_sector = r->loop_sector;
            v1 = r->end_sector - r->loop_sector;
            a0 = a1 - r->read_addr;
            /* sltu (v1 << 11), a0: the smaller of the two (the NEARMISS C
             * has these two arms swapped; the .s is followed). */
            r->read_count = (v1 << 11) < a0 ? v1 : (a0 + 0x7FFu) >> 11;
            continue;
        }
        r->state = 0;
        r->load = 0;
        r->last_half = r->half;
        r->read_sector += r->read_count;
        if (!(r->read_sector < r->end_sector))
            r->read_sector = r->loop_sector + (r->read_sector - r->end_sector);
        if (s->active[i] != 1)
            continue;
        if (*hold != 0) {
            r->state = 2;
            *hold = 1;
            continue;
        }
        s->active[i] = (int8_t)(s->active[i] + 1);
        r->start_time = g->d810E90;
        if (cmd_mask(L, EM_STREAM_CMD_0011A6A0, r->voice_mask))
            return -1;
    }
    if (read_step(L) || ring_pop(L) || volume_step(L))
        return -1;
    for (i = 0; i < EM_STREAM_LANES; i++) {
        if (s->active[i] != 0)
            continue;
        if (voice_status(L, 0x001F9CF0u, s->lane[i].voice, &v0))
            return -1;
        if (v0 != 0) {
            if (cmd_mask(L, EM_STREAM_CMD_0011A6E8, s->lane[i].voice_mask))
                return -1;
            s->cue[i] = 0;
            s->lane[i].load = 0;
        }
    }
    return 0;
}

int em_stream_lanes_001F9CF0(EmStreamLanes *L) { return latched(L) ? -1 : service(L); }

/* ------------------------------------------------------------------------
 * 001F9820: the lanes' initial state (run once from 001AAE40's start-up and
 * again at the end of 001F9BF0). Translated from the .s; its NEARMISS C has
 * the same stores and calls. */

/* 1 << voice as a 32-bit shift (the shift amount is taken mod 32), the
 * width the lane masks are built with before their sign extension. */
static uint32_t bit32(int32_t voice) { return 1u << ((uint32_t)voice & 31u); }

/* 1 << voice as a 64-bit shift (mod 64): the masks passed to the packers. */
static uint64_t bit64(int32_t voice) { return (uint64_t)1 << ((uint32_t)voice & 63u); }

static uint64_t sext32(uint32_t v) { return (uint64_t)(int64_t)(int32_t)v; }

/* 0011A4E8(p): p = {voice, flags, a, b, c, d}. Each of the low 16 flag bits
 * is visited from bit 0 up; bit 0 sets and bit 1 clears the voice's bit
 * (a 64-bit 1 << voice) in D_0027F740, the others do nothing. Then
 * 001157F0(0x3E, (voice << 24) | (flags & 0xFF0000) | (d & 0xFF00) |
 * ((c & 0xFF0000) >> 16), (c << 16) | ((b >> 8) & 0xFFFF),
 * (b << 24) | (a & 0xFFFFFF)); the shifts are 32-bit and unsigned. */
static int cmd_0011A4E8(EmStreamLanes *L, const int32_t p[6])
{
    EmStreamLanesGlobals *g = globals(L, 0x0011A4E8u);
    uint32_t v = (uint32_t)p[0], flags = (uint32_t)p[1], a = (uint32_t)p[2];
    uint32_t b = (uint32_t)p[3], c = (uint32_t)p[4], d = (uint32_t)p[5];
    if (!g)
        return -1;
    if (flags & 1u)
        g->d27F740 |= bit64(p[0]);
    if (flags & 2u)
        g->d27F740 &= ~bit64(p[0]);
    return iop(L, EM_STREAM_CMD_0011A4E8,
               (int32_t)((v << 24) | (flags & 0xFF0000u) | (d & 0xFF00u) | ((c & 0xFF0000u) >> 16)),
               (int32_t)((c << 16) | ((b >> 8) & 0xFFFFu)),
               (int32_t)((b << 24) | (a & 0xFFFFFFu)));
}

int em_stream_lanes_0011A4E8(EmStreamLanes *L, const int32_t p[6])
{
    return latched(L) ? -1 : cmd_0011A4E8(L, p);
}

/* 0011A658(mask, a1): 001157F0(0x41, mask & 0xFFFFFF, (mask >> 24) &
 * 0xFFFFFF (64-bit shift), a1). */
static int cmd_0011A658(EmStreamLanes *L, uint64_t mask, int32_t a1)
{
    return iop(L, EM_STREAM_CMD_0011A658, (int32_t)(mask & 0xFFFFFFu),
               (int32_t)((mask >> 24) & 0xFFFFFFu), a1);
}

/* One voice's set-up: 0011A4E8(block), 0011A608(1 << voice, l, r),
 * 0011A658(1 << voice, 0xBB80). */
static int voice_setup(EmStreamLanes *L, const int32_t block[6], int32_t l, int32_t r)
{
    if (cmd_0011A4E8(L, block) || cmd_0011A608(L, bit64(block[0]), l, r))
        return -1;
    return cmd_0011A658(L, bit64(block[0]), 0xBB80);
}

int em_stream_lanes_001F9820(EmStreamLanes *L)
{
    EmStreamLanesState *s = &L->state;
    EmStreamLanesGlobals *g;
    int32_t v[4];
    int i;
    if (latched(L) || !(g = globals(L, 0x001F9820u)))
        return -1;
    if (iop(L, EM_STREAM_CMD_0011A4B8, 0, 0, 0))                   /* 0011A4B8 */
        return -1;
    s->active[0] = s->active[1] = s->active[2] = 0;                /* D_00282154..56 */
    s->music_clip = 0;                                             /* D_00275B2C */
    for (i = 0; i < 4; i++) {                                      /* four 0011A2B0(0) */
        if (!L->workers.w_0011A2B0)
            return fault(L, 0x0011A2B0u, EM_STREAM_FAULT_NULL_WORKER);
        if (leave(L, 0x0011A2B0u, L->workers.w_0011A2B0(L->workers.ctx, 0, &v[i])))
            return -1;
    }
    {   /* lane 0, first voice: block {v0, 0x20002, D_00275B28 + 0x400, 0x10000,
         * 0x5010, 0x4000}, volume words (0x3FFF, 0) */
        const int32_t block[6] = {v[0], 0x20002, (int32_t)(g->d275B28 + 0x400u), 0x10000,
                                  0x5010, 0x4000};
        if (voice_setup(L, block, 0x3FFF, 0))
            return -1;
    }
    s->lane[0].voice = v[0];
    s->lane[0].voice_mask = sext32(bit32(v[0]) | bit32(v[1]));     /* both lane-0 voices */
    s->lane[0].buffer = g->d275B28;
    s->lane[0].buffer_size = 0x10000;
    s->lane[0].volume = F_16383;
    {   /* lane 0, second voice: {v1, 0x20002, D_00275B28, 0x10000, 0x9010, 0x4000},
         * volume words (0, 0x3FFF); D_002820F4 = v1 before the set-up */
        const int32_t block[6] = {v[1], 0x20002, (int32_t)g->d275B28, 0x10000, 0x9010, 0x4000};
        s->voice_right = v[1];
        if (voice_setup(L, block, 0, 0x3FFF))
            return -1;
    }
    {   /* lane 1: {v2, 0x10000, D_00275B24, 0x10000, 0xD010, 0x4000} */
        const int32_t block[6] = {v[2], 0x10000, (int32_t)g->d275B24, 0x10000, 0xD010, 0x4000};
        if (voice_setup(L, block, 0x3FFF, 0x3FFF))
            return -1;
    }
    s->lane[1].voice = v[2];
    s->lane[1].voice_mask = sext32(bit32(v[2]));
    s->lane[1].buffer = g->d275B24;
    s->lane[1].buffer_size = 0x10000;
    s->lane[1].volume = F_16383;
    {   /* lane 2: {v3, 0x10000, D_00275B20, 0x10000, 0x11010, 0x4000} */
        const int32_t block[6] = {v[3], 0x10000, (int32_t)g->d275B20, 0x10000, 0x11010, 0x4000};
        if (voice_setup(L, block, 0x3FFF, 0x3FFF))
            return -1;
    }
    s->lane[2].voice = v[3];
    s->lane[2].voice_mask = sext32(bit32(v[3]));
    s->lane[2].buffer = g->d275B20;
    s->lane[2].buffer_size = 0x10000;
    s->lane[2].volume = F_16383;
    ring_reset(s);                                                 /* 001FA570(D_00275B20) */
    return 0;
}

/* ------------------------------------------------------------------------
 * The movie player's sound prologue 001F9B20 and epilogue 001F9BF0 (00203350
 * calls the first before the movie and the second after its two closing
 * vblank waits). Both byte-matched C in the decomp. */

/* 00119890(0, voice): 1, 2 or 4 when the record's +0x00 is 1 and its +0x1A
 * is 1, 2 or 3; else 0 (its a0 = 1 arm reads the tracks and is not reached
 * from here). */
static int voice_status0(EmStreamLanes *L, int32_t voice, int32_t *out)
{
    uint16_t state = 0, kind = 0;
    if (voice < 0 || voice >= EM_STREAM_VOICE_STATUS)
        return fault(L, 0x00119890u, EM_STREAM_FAULT_BAD_INDEX);
    if (!L->workers.w_voice_get)
        return fault(L, 0x00119890u, EM_STREAM_FAULT_NULL_WORKER);
    if (leave(L, 0x00119890u, L->workers.w_voice_get(L->workers.ctx, voice, &state, &kind)))
        return -1;
    *out = state != 1 ? 0 : kind == 1 ? 1 : kind == 2 ? 2 : kind == 3 ? 4 : 0;
    return 0;
}

/* 0011A470(voice): for voice < 0x30 whose +0x1A is 3 (a voice 0011A2B0
 * took), +0x00 = +0x1A = 0. Its result (-1 otherwise) is not read here. */
static int voice_free(EmStreamLanes *L, int32_t voice)
{
    uint16_t state = 0, kind = 0;
    if (voice < 0 || voice >= EM_STREAM_VOICE_STATUS)
        return fault(L, 0x0011A470u, EM_STREAM_FAULT_BAD_INDEX);
    if (!L->workers.w_voice_get || !L->workers.w_voice_set)
        return fault(L, 0x0011A470u, EM_STREAM_FAULT_NULL_WORKER);
    if (leave(L, 0x0011A470u, L->workers.w_voice_get(L->workers.ctx, voice, &state, &kind)))
        return -1;
    if (kind != 3)
        return 0;
    return leave(L, 0x0011A470u, L->workers.w_voice_set(L->workers.ctx, voice, 0, 0));
}

/* The two loops both functions share: every voice 00119890(0, i) reports
 * as 4 is freed (0011A470), then for each lane the low word of its voice
 * mask (+0x08, read as a signed word and shifted right arithmetically
 * once per voice) sends 0011A5C8(j) = 001157F0(0x3F, j, 0, 0) for each set
 * bit j of 0..0x2F. */
static int free_stream_voices(EmStreamLanes *L)
{
    int32_t i, j, k, status, m;
    for (i = 0; i < 0x30; i++) {
        if (voice_status0(L, i, &status))
            return -1;
        if (status == 4 && voice_free(L, i))
            return -1;
    }
    for (k = 0; k < EM_STREAM_LANES; k++) {
        m = (int32_t)(uint32_t)L->state.lane[k].voice_mask;
        for (j = 0; j < 0x30; j++) {
            if ((m & 1) && iop(L, EM_STREAM_CMD_0011A5C8, j, 0, 0))
                return -1;
            m >>= 1;
        }
    }
    return 0;
}

/* 001F9B20: 001FABB0, the frees, 0011A4D0. */
int em_stream_lanes_001F9B20(EmStreamLanes *L)
{
    if (latched(L) || stop_all(L) || free_stream_voices(L))
        return -1;
    return iop(L, EM_STREAM_CMD_0011A4D0, 0, 0, 0);
}

/* 001F9BF0: the frees, 00119978(0 / 1, 0x3FFF, 0x3FFF) (command 0x28, the
 * cores' master volume words on the IOP), 00119810(0 / 1, 4) (command 0x15,
 * the cores' effect mode), then 001F9820. */
int em_stream_lanes_001F9BF0(EmStreamLanes *L)
{
    if (latched(L) || free_stream_voices(L))
        return -1;
    if (iop(L, EM_STREAM_CMD_00119978, 0, 0x3FFF, 0x3FFF) || iop(L, EM_STREAM_CMD_00119978, 1, 0x3FFF, 0x3FFF) ||
        iop(L, EM_STREAM_CMD_00119810, 0, 4, 0) || iop(L, EM_STREAM_CMD_00119810, 1, 4, 0))
        return -1;
    return em_stream_lanes_001F9820(L);
}

/* ------------------------------------------------ the movie player's sound */

/* The SDK's PCM input packers over 001157F0 (byte-matched C). */
int em_stream_lanes_0011A758(EmStreamLanes *L) { return iop(L, EM_STREAM_CMD_0011A758, 0, 0, 0); }
int em_stream_lanes_0011A770(EmStreamLanes *L) { return iop(L, EM_STREAM_CMD_0011A770, 0, 0, 0); }

/* 0011A788(p): words 2 and 3 unsigned <= 0x1FFFFF and word 0 (signed) < 0x10
 * send (0x48, p0 << 24 | p1, p2, p3) and return 0; else -1. */
int em_stream_lanes_0011A788(EmStreamLanes *L, const int32_t p[4], int32_t *result)
{
    *result = -1;
    if ((uint32_t)p[2] <= 0x1FFFFFu && (uint32_t)p[3] <= 0x1FFFFFu && p[0] < 0x10) {
        if (iop(L, EM_STREAM_CMD_0011A788, (int32_t)(((uint32_t)p[0] << 24) | (uint32_t)p[1]), p[2], p[3]))
            return -1;
        *result = 0;
    }
    return 0;
}

int em_stream_lanes_0011A7F0(EmStreamLanes *L, int32_t a0, int32_t *result)
{
    *result = -1;
    if (a0 < 0x10) {
        if (iop(L, EM_STREAM_CMD_0011A7F0, a0, 0, 0)) return -1;
        *result = 0;
    }
    return 0;
}

int em_stream_lanes_0011A830(EmStreamLanes *L, int32_t a0) { return iop(L, EM_STREAM_CMD_0011A830, a0, 0, 0); }

/* 0011A848 / 0011A888(a0): a0 (unsigned, the whole 64-bit register: the
 * oracle passes whole registers) <= 0xFFFF sends (0x4B / 0x4C, a0, 0, 0);
 * both return 0. */
int em_stream_lanes_0011A848(EmStreamLanes *L, uint64_t a0)
{
    return a0 <= 0xFFFFu ? iop(L, EM_STREAM_CMD_0011A848, (int32_t)a0, 0, 0) : 0;
}

int em_stream_lanes_0011A888(EmStreamLanes *L, uint64_t a0)
{
    return a0 <= 0xFFFFu ? iop(L, EM_STREAM_CMD_0011A888, (int32_t)a0, 0, 0) : 0;
}

/* 0011A8C8(a0, a1): a0 (signed) < 0x10 and a1 (unsigned) <= 0x1FFFFF send
 * (0x4D, a0, a1, 0) and return 0; else -1. */
int em_stream_lanes_0011A8C8(EmStreamLanes *L, int32_t a0, uint32_t a1, int32_t *result)
{
    *result = -1;
    if (a0 < 0x10 && a1 <= 0x1FFFFFu) {
        if (iop(L, EM_STREAM_CMD_0011A8C8, a0, (int32_t)a1, 0)) return -1;
        *result = 0;
    }
    return 0;
}

/* 0011A918(a0, a1, a2): (0x4A, (int)a0, a1, a2). */
int em_stream_lanes_0011A918(EmStreamLanes *L, int64_t a0, int32_t a1, int32_t a2)
{
    return iop(L, EM_STREAM_CMD_0011A918, (int32_t)a0, a1, a2);
}

/* 00206210(obj, a1, a2, a3): the sound object's set-up, then the IOP side's
 * two channel buffers. */
int em_stream_lanes_00206210(EmStreamLanes *L, EmMovieSoundObject *o, int32_t a1, int32_t a2, int32_t a3,
                             int32_t d275B4C, int32_t *result)
{
    int32_t buf[4], r;
    if (latched(L)) return -1;
    o->w[0x00 / 4] = 0;
    o->w[0x2C / 4] = 0;
    o->w[0x30 / 4] = a1;
    o->w[0x34 / 4] = 0;
    o->w[0x38 / 4] = 0;
    o->w[0x3C / 4] = a2;
    o->w[0x40 / 4] = 0;
    o->w[0x54 / 4] = 0;
    o->w[0x48 / 4] = a3;
    o->w[0x4C / 4] = 0;
    o->w[0x50 / 4] = 0;
    o->w[0x44 / 4] = d275B4C;
    if (o->w[0x44 / 4] < 0) {
        *result = 0;
        if (!L->workers.w_00204080) return fault(L, 0x00204080u, EM_STREAM_FAULT_NULL_WORKER);
        return leave(L, 0x00204080u, L->workers.w_00204080(L->workers.ctx, 0x002734A0u));
    }
    if (em_stream_lanes_0011A758(L)) return -1;
    buf[0] = 0;
    buf[1] = 0x10400;
    buf[2] = o->w[0x44 / 4];
    buf[3] = a3;
    if (em_stream_lanes_0011A788(L, buf, &r)) return -1;
    buf[0] = 1;
    buf[1] = 0x10400;
    buf[2] = (int32_t)((uint32_t)o->w[0x44 / 4] + 0x200u);
    buf[3] = a3;
    if (em_stream_lanes_0011A788(L, buf, &r) || em_stream_lanes_0011A830(L, 8)) return -1;
    *result = 1;
    return 0;
}

int em_stream_lanes_00206520(EmStreamLanes *L, EmMovieSoundObject *o, uint8_t d81011C)
{
    int32_t r;
    if (latched(L)) return -1;
    if (em_stream_lanes_0011A8C8(L, 0, 0, &r) || em_stream_lanes_0011A8C8(L, 1, 0, &r)) return -1;
    if (d81011C == 0) {
        if (em_stream_lanes_0011A918(L, 1, 0x7FFF, 0) || em_stream_lanes_0011A918(L, 2, 0, 0x7FFF)) return -1;
    } else {
        if (em_stream_lanes_0011A918(L, 1, 0x3000, 0x3000) || em_stream_lanes_0011A918(L, 2, 0x3000, 0x3000))
            return -1;
    }
    if (em_stream_lanes_0011A848(L, 3)) return -1;
    o->w[0x00 / 4] = 2;
    return 0;
}

int em_stream_lanes_00206320(EmStreamLanes *L, EmMovieSoundObject *o)
{
    int32_t r;
    if (latched(L)) return -1;
    if (em_stream_lanes_0011A918(L, 1, 0, 0) || em_stream_lanes_0011A918(L, 2, 0, 0) ||
        em_stream_lanes_0011A888(L, 3) || em_stream_lanes_0011A7F0(L, 0, &r) || em_stream_lanes_0011A7F0(L, 1, &r) ||
        em_stream_lanes_0011A770(L))
        return -1;
    o->w[0x00 / 4] = 0;
    o->w[0x2C / 4] = 0;
    o->w[0x34 / 4] = 0;
    o->w[0x38 / 4] = 0;
    o->w[0x40 / 4] = 0;
    o->w[0x54 / 4] = 0;
    o->w[0x4C / 4] = 0;
    o->w[0x50 / 4] = 0;
    return 0;
}

/* ---------------------------------------------------- the movie sound's feed */

/* The C's int arithmetic on the EE: 32-bit, wrapping. */
static int32_t add32(int32_t a, int32_t b) { return (int32_t)((uint32_t)a + (uint32_t)b); }
static int32_t sub32(int32_t a, int32_t b) { return (int32_t)((uint32_t)a - (uint32_t)b); }

/* a % b as the EE's division leaves it (truncating, the sign of a). A
 * division by zero (the compiled code has no trap test, and the EE's result
 * for it is not modelled) and INT32_MIN % -1 (the division overflows) fault
 * at the caller's address. */
static int mod32(EmStreamLanes *L, uint32_t fn, int32_t a, int32_t b, int32_t *out)
{
    if (b == 0 || (a == INT32_MIN && b == -1)) return fault(L, fn, EM_STREAM_FAULT_BAD_INDEX);
    *out = a % b;
    return 0;
}

/* Words of the sound object (D_002DF800 + off). */
#define OW(off) (o->w[(off) / 4])

void em_stream_lanes_002063B0(const EmMovieSoundObject *o, uint32_t obj, int32_t out[4])
{
    if (OW(0x00) == 0) {
        out[0] = add32((int32_t)(obj + 4u), OW(0x2C));
        out[1] = sub32(0x28, OW(0x2C));
        out[2] = OW(0x30);
        out[3] = OW(0x3C);
        return;
    }
    const int32_t room = sub32(OW(0x3C), OW(0x38)), to_end = sub32(OW(0x3C), OW(0x34));
    out[0] = add32(OW(0x30), OW(0x34));
    if (!(to_end < room)) {
        out[1] = room;
        out[2] = 0;
        out[3] = 0;
    } else {
        out[1] = to_end;
        out[2] = OW(0x30);
        out[3] = sub32(room, to_end);
    }
}

int em_stream_lanes_00206470(EmStreamLanes *L, EmMovieSoundObject *o, uint32_t n)
{
    int32_t wpos;
    if (latched(L)) return -1;
    if (OW(0x00) == 0) {
        uint32_t avail = 0x28u - (uint32_t)OW(0x2C);
        avail = avail < n ? avail : n;
        OW(0x2C) = (int32_t)((uint32_t)OW(0x2C) + avail);
        if ((uint32_t)OW(0x2C) >= 0x28u) OW(0x00) = 1;
        n -= avail;
    }
    if (mod32(L, 0x00206470u, add32(OW(0x34), (int32_t)n), OW(0x3C), &wpos)) return -1;
    OW(0x34) = wpos;
    OW(0x38) = (int32_t)((uint32_t)OW(0x38) + n);
    OW(0x40) = (int32_t)((uint32_t)OW(0x40) + n);
    return 0;
}

int em_stream_lanes_00206500(const EmMovieSoundObject *o)
{
    return !(OW(0x54) < OW(0x48));
}

int em_stream_lanes_0011A938(EmStreamLanes *L, int32_t a0, int32_t *result)
{
    EmStreamLanesGlobals *g = globals(L, 0x0011A938u);
    if (!g) return -1;
    *result = 0;
    if (a0 < 0x10) {
        if (a0 < 0) return fault(L, 0x0011A938u, EM_STREAM_FAULT_BAD_INDEX);
        if (!g->d281880) return fault(L, 0x0011A938u, EM_STREAM_FAULT_NULL_WORKER);
        *result = g->d281880[0x30 + a0];
    }
    return 0;
}

int em_stream_lanes_00206770(EmStreamLanes *L, const EmMovieSoundObject *o, int32_t write, int32_t out[4])
{
    const int32_t size = OW(0x48), pos = OW(0x4C);
    int32_t avail;
    if (latched(L)) return -1;
    if (mod32(L, 0x00206770u, sub32(sub32(add32(write, size), pos), 0x400), size, &avail)) return -1;
    avail = (int32_t)((uint32_t)avail & ~0x3FFu);     /* >> 10 << 10 */
    out[0] = add32(OW(0x44), pos);
    if (sub32(size, pos) >= avail) {
        out[1] = avail;
        out[2] = 0;
        out[3] = 0;
    } else {
        out[1] = sub32(OW(0x48), OW(0x4C));
        out[2] = OW(0x44);
        out[3] = sub32(avail, sub32(OW(0x48), OW(0x4C)));
    }
    return 0;
}

int em_stream_lanes_00206970(EmStreamLanes *L, int32_t dst, int32_t src, int32_t n, int32_t *result)
{
    const EmStreamLanesWorkers *w = &L->workers;
    int32_t id, stat;
    uint32_t desc[4];
    if (latched(L)) return -1;
    *result = 0;
    if (n <= 0) return 0;
    desc[0] = (uint32_t)src;
    desc[1] = (uint32_t)dst;
    desc[2] = (uint32_t)n;
    desc[3] = 0;
    if (!w->w_0010BAA0) return fault(L, 0x0010BAA0u, EM_STREAM_FAULT_NULL_WORKER);
    if (!w->w_0010BBE0) return fault(L, 0x0010BBE0u, EM_STREAM_FAULT_NULL_WORKER);
    if (!w->w_0010BBC0) return fault(L, 0x0010BBC0u, EM_STREAM_FAULT_NULL_WORKER);
    if (leave(L, 0x0010BAA0u, w->w_0010BAA0(w->ctx, 0))) return -1;
    if (leave(L, 0x0010BBE0u, w->w_0010BBE0(w->ctx, desc, 1, &id))) return -1;
    /* The original polls until the transfer is done; a port answer that
     * never says so (it would spin forever) faults instead. */
    for (int polls = 0;; ++polls) {
        if (polls == 1024) return fault(L, 0x0010BBC0u, EM_STREAM_FAULT_WORKER_FAILED);
        if (leave(L, 0x0010BBC0u, w->w_0010BBC0(w->ctx, id, &stat))) return -1;
        if (stat < 0) break;
    }
    if (leave(L, 0x0010BAA0u, w->w_0010BAA0(w->ctx, 0))) return -1;
    *result = n;
    return 0;
}

int em_stream_lanes_00206810(EmStreamLanes *L, const int32_t a[8], int32_t *result)
{
    const int32_t a0 = a[0], a1 = a[1], a2 = a[2], a3 = a[3], t0 = a[4], t2 = a[6];
    int32_t t1 = a[5], t3 = a[7], r;
    if (latched(L)) return -1;
    const int32_t total_lo = add32(a1, a3), total_hi = add32(t1, t3);
    if (total_lo < total_hi) {
        const int32_t rem = sub32(total_hi, total_lo);
        if (rem >= t3) {
            t1 = sub32(t1, sub32(rem, t3));
            t3 = 0;
        } else {
            t3 = sub32(t3, rem);
        }
    }
    if (t1 >= a1) {
        if (em_stream_lanes_00206970(L, a0, t0, a1, &r) ||
            em_stream_lanes_00206970(L, a2, add32(t0, a1), sub32(t1, a1), &r) ||
            em_stream_lanes_00206970(L, sub32(add32(a2, t1), a1), t2, t3, &r))
            return -1;
    } else if (t3 >= sub32(a1, t1)) {
        if (em_stream_lanes_00206970(L, a0, t0, t1, &r) ||
            em_stream_lanes_00206970(L, add32(a0, t1), t2, sub32(a1, t1), &r) ||
            em_stream_lanes_00206970(L, a2, sub32(add32(t2, a1), t1), sub32(t3, sub32(a1, t1)), &r))
            return -1;
    } else {
        if (em_stream_lanes_00206970(L, a0, t0, t1, &r) || em_stream_lanes_00206970(L, add32(a0, t1), t2, t3, &r))
            return -1;
    }
    *result = add32(t1, t3);
    return 0;
}

int em_stream_lanes_002065D0(EmStreamLanes *L, EmMovieSoundObject *o, int32_t *result)
{
    int32_t src[4], spans[8], wpos, avail, rpos, done = 0;
    if (latched(L)) return -1;
    *result = 0;
    switch (OW(0x00)) {
    case 0:
    case 3:
        return 0;
    case 1:     /* the first fill: the IOP buffer from +0x54 to its end */
        if (mod32(L, 0x002065D0u, OW(0x54), OW(0x48), &avail)) return -1;
        src[0] = add32(OW(0x44), avail);
        src[1] = sub32(OW(0x48), OW(0x54));
        src[2] = 0;
        src[3] = 0;
        break;
    case 2: {   /* playing: behind the driver's read offset */
        int32_t write;
        if (em_stream_lanes_0011A938(L, 0, &write) || em_stream_lanes_00206770(L, o, write, src)) return -1;
        break;
    }
    default:    /* the C reads spans no case set */
        return fault(L, 0x002065D0u, EM_STREAM_FAULT_BAD_INDEX);
    }
    if (mod32(L, 0x002065D0u, add32(OW(0x3C), sub32(OW(0x34), OW(0x38))), OW(0x3C), &wpos)) return -1;
    avail = (int32_t)((uint32_t)OW(0x38) & ~0x3FFu);  /* >> 10 << 10 */
    const int32_t d1 = add32(OW(0x30), wpos);
    int32_t dn1 = sub32(add32(OW(0x30), OW(0x3C)), d1);
    if (avail < dn1) dn1 = avail;
    const int32_t dn2 = sub32(avail, dn1);
    if (add32(src[1], src[3]) >= 0x400 && add32(dn1, dn2) >= 0x400) {
        spans[0] = src[0]; spans[1] = src[1]; spans[2] = src[2]; spans[3] = src[3];
        spans[4] = d1; spans[5] = dn1; spans[6] = OW(0x30); spans[7] = dn2;
        if (em_stream_lanes_00206810(L, spans, &done)) return -1;
    }
    OW(0x38) = sub32(OW(0x38), done);
    OW(0x54) = add32(OW(0x54), done);
    if (mod32(L, 0x002065D0u, add32(OW(0x4C), done), OW(0x48), &rpos)) return -1;
    OW(0x4C) = rpos;
    *result = done;
    return 0;
}

#undef OW

int em_stream_lanes_002036E0_tail_mute(EmStreamLanes *L)
{
    if (latched(L)) return -1;
    return iop(L, EM_STREAM_CMD_00119978, 0, 0, 0) || iop(L, EM_STREAM_CMD_00119978, 1, 0, 0) ? -1 : 0;
}
