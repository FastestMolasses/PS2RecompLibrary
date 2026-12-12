/*
 * Origin: extermination-port/src/game/em_iop_stream.c @ 61ae64aa
 * Status: reference
 * Adapt:  Keep: the half-line clock, the driver-tick grid, RPC-per-field exchange, first-fit IOP heap,
 *         the drive with its two timings and the replay table, the lock-free PCM ring. Replace:
 *         the driver command set (section 2), the EE functions (section 1), the measured
 *         constants (IOP_HEAP_FIRST, the 0x900 start-up block, k_drive_measured's seek classes,
 *         EM_IOP_SEEK_AFTER_LOADER_READ, EM_IOP_SIF_DMA_MEASURED_SIZE): those are measurements of
 *         this game in PCSX2, kept as the worked example. The EMST container is our own format.
 * (PS2RecompLibrary copy: not compiled or tested here; it includes game-side headers
 *  (game/em_*.h) that are not all in the library. See knowledge/ps2/iop_and_disc_streams.md.)
 */
/* IOP stream backend (see em_iop_stream.h and docs/IOP_STREAM.md).
 *
 * Section 1 translates original EE functions; section 2 translates the
 * stream part of the IOP sound driver SNDN2DRV.IRX (addresses are the
 * module's .text / .bss offsets); sections 3..5 are the stated hardware,
 * drive and timing models. Comments describe what the original does in
 * words; no instruction stream is reproduced. */
#include "game/em_iop_stream.h"
#include "game/em_spu2_gauss.h"
#include "em_file_map.h"

#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ---- timing model (docs/IOP_STREAM.md "Timing") --------------------------
 * Time is counted in NTSC half-lines. A field is 262.5 H-lines = 525
 * half-lines. The driver's hard timer (command 0x1E: compare 0x3C00 / 0xF0 =
 * 64 on an H-line source, repeat) wakes its thread every 64 H-lines = 128
 * half-lines; the grid's phase against the fields is not captured: it is 0
 * at the backend's boot unless the comparison-only developer switch
 * EM_IOP_TICK_PHASE moves it (em_iop_stream_set_tick_phase). The SPU2
 * renders 48000 samples per second against
 * 4500000 / 286 H-lines per second: 1144/375 samples per H-line, i.e.
 * 572/375 per half-line (800.8 per field). */
#define HALF_LINES_PER_FIELD 525u
#define HALF_LINES_PER_TICK 128u
#define SAMPLES_NUM 572u
#define SAMPLES_DEN 375u

/* Captured: all 27 images hold D_00275B50 = 0x85B00 with D_00275B28 /
 * 24 / 20 = 0xADC00 / 0xBDD00 / 0xCDE00, i.e. four consecutive IOP heap
 * blocks of the 0x100-rounded request sizes. The first free block is an IOP
 * kernel fact (what the six modules left free), not derivable here. */
#define IOP_HEAP_FIRST 0x85B00u
#define IOP_HEAP_UNIT 0x100u
#define IOP_HEAP_BLOCKS 32u
/* A measured occupancy of the IOP heap right after the four boot buffers
 * (0xDDF00..0xDE800); its owner is NOT established. Only its end is pinned:
 * the title capture (slot 01) and every route capture hold D_00282194 =
 * 0xDE800, the block the first fit 0010F8F8 gave the bank uploads, so
 * something holds the 0x900 bytes before it. The size is the one that puts
 * that first fit at 0xDE800. A hypothesis, not evidence: the block's top in
 * the title capture's IOP RAM holds IOP return addresses, which looks like a
 * thread stack (perhaps the driver thread 001190B8's command 0x1E creates).
 * The port allocates it once at start-up, before the first bank upload;
 * docs/IOP_STREAM.md "Stated models" (the owner is an open follow-up). */
#define IOP_HEAP_DRIVER_BLOCK 0x900u

struct EmIopStream {
    uint8_t iop_ram[EM_IOP_RAM_SIZE];
    uint8_t spu_ram[EM_SPU_RAM_SIZE];
    EmIopDriver drv;
    EmIopLibsd sd;
    EmIopStreamForward forward;
    void *forward_ctx;
    EmIopStreamTap tap;
    void *tap_ctx;
    EmIopSpuVoice spu[EM_IOP_VOICES];
    uint16_t evol[2][2];
    uint16_t mvol[2][2];      /* MVOLL / MVOLR (command 0x28) */
    uint16_t bvol[2][2];      /* BVOLL / BVOLR (commands 0x46 / 0x47; 0 from the initialization) */
    uint16_t mmix[2];         /* MMIX (command 0x4E) */
    int32_t effect_mode[2];   /* command 0x15's mode, -1 before one */
    uint16_t core_attr[2];    /* the last libsd 11 entry and value (command 0x15's effect enable) */
    uint8_t trans_busy;
    uint64_t trans_tick;
    /* SPU2 DMA channel 0 (command 0x20's sceSdVoiceTrans): lands in SPU RAM
     * at issue; its completion interrupt runs the callback 0x544 that
     * command 0x1E registered, at the next driver tick. */
    uint8_t ch0_busy;
    uint64_t ch0_tick;
    /* SPU2 DMA channel 1's Auto DMA (libsd 18 with mode 0x10, command 0x46):
     * core 1's sound data input. The input area is a double buffer of 256
     * samples per channel (SPU2 Overview 2.2.1); at each half boundary the
     * SPU2 starts playing the half the previous request filled and requests
     * the next 0x400-byte half of the staging buffer (256 left samples, then
     * 256 right), whose completion runs the channel's callback (0x580). The
     * boundaries' phase and the play latency are the fork's (EM_IOP_ADMA_*). */
    struct {
        uint8_t on, half;
        uint32_t callback;            /* the registered callback's .text offset (0x580), 0 none */
        uint64_t next;                /* the sample of the next half boundary */
        uint64_t requests, callbacks;
        uint16_t pos;                 /* the playing half's next sample (256: none) */
        int16_t play[2][EM_IOP_ADMA_HALF], filled[2][EM_IOP_ADMA_HALF];
        uint8_t have_filled;
    } adma;
    /* SIF DMA ids handed out (sceSifSetDma at host speed completes at once)
     * and, with the PS2 disc-drive timing switch, the id whose first
     * sceSifDmaStat has not run yet (0: none; em_iop_stream_sif_set_dma)
     * and whether that query answers pending (the measured size) */
    int32_t sif_ids, sif_first_query;
    uint8_t sif_first_pending;
    /* time */
    uint64_t half_lines, ticks, samples;
    /* The driver tick grid's phase at the backend's boot (half-lines the
     * hard timer had already counted; 0 by default, EM_IOP_TICK_PHASE):
     * ticks fall where (half_lines + tick_phase) is a multiple of 128. */
    uint32_t tick_phase;
    /* EE side */
    uint32_t ee_queue[EM_EE_QUEUE][4];
    uint32_t ee_count;
    int32_t ee_status[EM_IOP_STATUS_WORDS];
    uint32_t heap_next;                    /* the floor 0010F8F8 starts its first fit at */
    struct { uint32_t addr, size; } heap[IOP_HEAP_BLOCKS];  /* held blocks, by address */
    uint32_t heap_count;
    EmIopVoiceTable voice_table;
    /* disc */
    const EmIopStreamDisc *disc;
    /* The drive (section 4): the read in flight and the field it completes
     * in, and the head position (the sector after the last read). */
    struct { uint8_t busy; uint64_t done_field; uint32_t sector, count, addr; } read;
    uint8_t ps2_drive_timing;   /* the switch (0: host speed, the default) */
    uint8_t head_known;
    uint32_t head;
    /* A module-loader read since the last stream read (switch on only),
     * and whether its case was measured. */
    uint8_t after_loader, after_loader_measured;
    EmIopDriveStats drive;
    /* The drive replay (comparison only; em_iop_stream_set_drive_replay). */
    struct { EmIopDriveReplayRead *reads; uint32_t n, counter; uint8_t keyed; EmIopDriveReplayStats stats; } replay;
    /* mixer ring */
    float pcm[EM_IOP_PCM_FRAMES * 2];
    int32_t bus[EM_IOP_PCM_FRAMES][2][2];   /* the same frames per core (dry; em_iop_stream_mix_bus) */
    int16_t input[EM_IOP_PCM_FRAMES][2];    /* core 1's sound data input per frame (the Auto DMA) */
    EmIopEvolChange evol_ring[EM_IOP_EVOL_RING]; /* EVOL writes at their ring frame */
    _Atomic uint64_t evol_write, evol_read;
    _Atomic uint64_t pcm_write, pcm_read;
    _Atomic uint64_t overruns, underruns, bad_rate;
    uint64_t digest;
    EmIopStreamFault fault;
};

/* ------------------------------------------------------------------------ */

static int fault(EmIopStream *s, uint32_t address, int32_t code)
{
    if (s->fault.code == EM_IOP_FAULT_NONE) {
        s->fault.address = address;
        s->fault.code = code;
    }
    return -1;
}

static int latched(const EmIopStream *s) { return s->fault.code != EM_IOP_FAULT_NONE; }

static uint16_t rd16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }
static void wr16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static uint32_t rd32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

/* libsd voice register: ((voice % 24) << 1) | (voice / 24), the core in bit 0. */
static uint16_t voice_reg(int32_t v) { return (uint16_t)(((v % 24) << 1) | (v / 24)); }

/* ======================================================================== *
 * 3. SPU2 voice model (hardware; stated semantics, docs/IOP_STREAM.md)      *
 * ======================================================================== */

static const int32_t ADPCM_COEF[5][2] = {{0, 0}, {60, 0}, {115, -52}, {98, -55}, {122, -60}};

/* Decode the 16-byte block at p->nax: the prediction rounds,
 * (s1 * f0 + s2 * f1 + 32) >> 6, measured against the fork's audio tap over
 * an isolated original voice (docs/SPU2_OUTPUT.md "Voice path"; until
 * 2026-12-07 it truncated, as the exporters did). Filter > 4 decodes as 0 and
 * shift > 12 as 12 (unmeasured), clamp to s16. A loop-start flag (bit 2) sets
 * LSA. */
static void adpcm_decode(const uint8_t *b, int32_t *s1, int32_t *s2, int16_t *out, int n)
{
    int shift = b[0] & 0xF, filter = b[0] >> 4, i;
    if (filter > 4)
        filter = 0;
    if (shift > 12)
        shift = 12;
    for (i = 0; i < n; i++) {
        int nib = (b[2 + (i >> 1)] >> ((i & 1) * 4)) & 0xF;
        int32_t x;
        if (nib > 7)
            nib -= 16;
#ifndef EM_IOP_MUTATE_TRUNCATE
        x = nib * (1 << (12 - shift)) +
            ((*s1 * ADPCM_COEF[filter][0] + *s2 * ADPCM_COEF[filter][1] + 32) >> 6);
#else
        x = nib * (1 << (12 - shift)) +
            ((*s1 * ADPCM_COEF[filter][0] + *s2 * ADPCM_COEF[filter][1]) >> 6);
#endif
        if (x < -32768)
            x = -32768;
        if (x > 32767)
            x = 32767;
        *s2 = *s1;
        *s1 = x;
        out[i] = (int16_t)x;
    }
}

static void spu_load_block(EmIopStream *s, EmIopSpuVoice *p)
{
    const uint8_t *b = s->spu_ram + (p->nax & (EM_SPU_RAM_SIZE - 16));
    p->flags = b[1];
    if (p->flags & 4)
        p->lsa = p->nax;
    p->ahead_state = 0;
    adpcm_decode(b, &p->s1, &p->s2, p->block, 28);
}

/* The interpolation reads three samples past the current one: near a block's
 * end, the first three of the block the voice goes to next (spu_block_end's
 * rule), decoded from the current history without changing the voice. The
 * block is decoded again when the voice enters it. A non-repeating end has
 * no next block: the voice is silent from there (the measured end,
 * docs/SPU2_OUTPUT.md "The non-loop end"). */
static void spu_look_ahead(EmIopStream *s, EmIopSpuVoice *p)
{
    uint32_t next;
    int32_t s1 = p->s1, s2 = p->s2;
    if (p->flags & 1) {
        if (!(p->flags & 2)) {
            p->ahead_state = 2;
            return;
        }
        next = p->lsa;
    } else {
        next = (p->nax + 16) & (EM_SPU_RAM_SIZE - 1);
    }
    adpcm_decode(s->spu_ram + (next & (EM_SPU_RAM_SIZE - 16)), &s1, &s2, p->ahead, 3);
    p->ahead_state = 1;
}

static void spu_key_on(EmIopStream *s, EmIopSpuVoice *p)
{
    p->nax = p->lsa = p->ssa & ~15u;
    p->pos = 0;
    p->counter = 0;
    p->s1 = p->s2 = 0;
    em_sfx_envelope_key_on(&p->env, p->adsr1, p->adsr2);
    p->on = 1;
    spu_load_block(s, p);
}

/* End of a block: loop-end (bit 0) jumps to LSA, and without repeat (bit 1)
 * the voice stops with ENVX 0; otherwise the next 16 bytes. */
static void spu_block_end(EmIopStream *s, EmIopSpuVoice *p)
{
    if (p->flags & 1) {
        p->nax = p->lsa;
        if (!(p->flags & 2)) {
            p->env.level = 0;
            p->env.phase = EM_SFX_ENV_OFF;
            p->on = 0;
            return;
        }
    } else {
        p->nax = (p->nax + 16) & (EM_SPU_RAM_SIZE - 1);
    }
    p->pos = 0;
    spu_load_block(s, p);
}

/* The voice volume word as a Q15 gain: the signed 15-bit value doubled
 * (em_sfx_volume_gain's value, as an integer). */
static int16_t volume_q15(uint16_t word)
{
    int32_t value = word & 0x7FFF;
    if (value & 0x4000)
        value -= 0x8000;
    return em_spu2_sat16(value * 2);
}

/* One 48 kHz output sample of every keyed voice: the SPU2 Gaussian over the
 * current decoded sample and the three after it, at the pitch counter's
 * fraction, then ENVX (stepped first: output frame n since the key-on uses
 * ENVX after n + 1 steps, the SFX voices' measured rule, docs/SPU2_OUTPUT.md
 * "The envelope steps first"; until 2026-12-07 after the sample, which the
 * stream capture cannot see: its attack lies inside the stream's silent
 * start) and the voice volume as floored Q15 products
 * (em_spu2_gauss.h; measured over an isolated original voice,
 * docs/SPU2_OUTPUT.md "Voice path"; the window one sample earlier is refused
 * there). The streams run at pitch 0x1000, so the fraction is 0: the
 * Gaussian's weights over samples pos..pos+2. Until 2026-12-07 the decoded
 * sample was played as it is. */
static void spu_sample_bus(EmIopStream *s, int32_t sum[2][2])
{
    int v;
    sum[0][0] = sum[0][1] = sum[1][0] = sum[1][1] = 0;
    for (v = 0; v < EM_IOP_VOICES; v++) {
        EmIopSpuVoice *p = &s->spu[v];
        uint32_t step;
        int16_t window[4], x;
        int k;
        if (!p->on)
            continue;
        if (p->env.phase == EM_SFX_ENV_OFF) {
            p->on = 0;
            continue;
        }
        if (s->tap)
            s->tap(s->tap_ctx, v, p->block[p->pos]);
        if (p->pos + 3 >= 28 && !p->ahead_state)
            spu_look_ahead(s, p);
        if (p->pos + 3 < 28 || p->ahead_state == 1) {
            for (k = 0; k < 4; k++) {
                int at = (int)p->pos + k;
                window[k] = at < 28 ? p->block[at] : p->ahead[at - 28];
            }
#ifndef EM_IOP_MUTATE_ENV_LATE
            em_sfx_envelope_step(&p->env);
#endif
#ifndef EM_IOP_MUTATE_NO_GAUSS
            x = em_spu2_q15(em_spu2_interp4(window, p->counter), (int16_t)p->env.level);
#else
            x = em_spu2_q15(window[0], (int16_t)p->env.level);
#endif
            sum[v / 24][0] += em_spu2_q15(x, volume_q15(p->vol[0]));
            sum[v / 24][1] += em_spu2_q15(x, volume_q15(p->vol[1]));
        }
#ifndef EM_IOP_MUTATE_ENV_LATE
        else
            em_sfx_envelope_step(&p->env);
#else
        em_sfx_envelope_step(&p->env);
#endif
        step = p->pitch > 0x3FFF ? 0x3FFFu : p->pitch;
        p->counter += step;
        while (p->counter >= 0x1000u && p->on) {
            p->counter -= 0x1000u;
            if (++p->pos == 28)
                spu_block_end(s, p);
        }
    }
}

/* The ring the audio thread drains; every frame also feeds the digest. The
 * frame's per-core sums go beside it (em_iop_stream_mix_bus). */
static void pcm_push(EmIopStream *s, float l, float r, const int32_t sum[2][2], const int16_t in[2])
{
    uint64_t w = atomic_load_explicit(&s->pcm_write, memory_order_relaxed);
    uint64_t rd = atomic_load_explicit(&s->pcm_read, memory_order_acquire);
    uint32_t bits[2];
    int i, k;
    memcpy(&bits[0], &l, 4);
    memcpy(&bits[1], &r, 4);
    for (k = 0; k < 2; k++)
        for (i = 0; i < 4; i++) {
            s->digest ^= (bits[k] >> (8 * i)) & 0xFFu;
            s->digest *= 0x100000001B3ull;
        }
    if (w - rd >= EM_IOP_PCM_FRAMES) {
        atomic_fetch_add_explicit(&s->overruns, 1, memory_order_relaxed);
        return;
    }
    s->pcm[(w % EM_IOP_PCM_FRAMES) * 2] = l;
    s->pcm[(w % EM_IOP_PCM_FRAMES) * 2 + 1] = r;
    memcpy(s->bus[w % EM_IOP_PCM_FRAMES], sum, sizeof s->bus[0]);
    s->input[w % EM_IOP_PCM_FRAMES][0] = in[0];
    s->input[w % EM_IOP_PCM_FRAMES][1] = in[1];
    atomic_store_explicit(&s->pcm_write, w + 1, memory_order_release);
}

/* An EVOL write for the SPU2 core stage, at the ring frame the next sample
 * takes (the 0x16 command lands between two rendered samples). A full ring
 * drops the oldest pending change's place: counted as an overrun. */
static void change_push(EmIopStream *s, int core, uint16_t kind)
{
    const uint64_t w = atomic_load_explicit(&s->evol_write, memory_order_relaxed);
    const uint64_t r = atomic_load_explicit(&s->evol_read, memory_order_acquire);
    if (w - r >= EM_IOP_EVOL_RING) {
        atomic_fetch_add_explicit(&s->overruns, 1, memory_order_relaxed);
        return;
    }
    EmIopEvolChange *e = &s->evol_ring[w % EM_IOP_EVOL_RING];
    e->frame = atomic_load_explicit(&s->pcm_write, memory_order_relaxed);
    e->core = (uint16_t)core;
    e->kind = kind;
    switch (kind) {
    case EM_IOP_CHANGE_MASTER: e->left = s->mvol[core][0]; e->right = s->mvol[core][1]; break;
    case EM_IOP_CHANGE_BVOL: e->left = s->bvol[core][0]; e->right = s->bvol[core][1]; break;
    case EM_IOP_CHANGE_MMIX: e->left = s->mmix[core]; e->right = 0; break;
    default: e->left = s->evol[core][0]; e->right = s->evol[core][1]; break;
    }
    atomic_store_explicit(&s->evol_write, w + 1, memory_order_release);
}

static void evol_push(EmIopStream *s, int core) { change_push(s, core, EM_IOP_CHANGE_EVOL); }

/* Core 1's sound data input for the next sample (the Auto DMA, EM_IOP_ADMA_*): at a half
 * boundary the half the last request filled starts to play, the next staging half is moved
 * into the input area and channel 1's callback runs (the driver's 0x580 refills the half just
 * moved); the data it mixes plays from the third boundary on. */
static void adma_sample(EmIopStream *s, int16_t in[2])
{
    in[0] = in[1] = 0;
    if (!s->adma.on)
        return;
    if (s->samples == s->adma.next) {
        const uint8_t *half = s->drv.staging + 0x400u * s->adma.half;
        int k;
        s->adma.pos = 0;
#ifndef EM_IOP_MUTATE_ADMA_EARLY
        if (s->adma.have_filled)
            memcpy(s->adma.play, s->adma.filled, sizeof s->adma.play);
        else
            memset(s->adma.play, 0, sizeof s->adma.play);
#endif
        for (k = 0; k < EM_IOP_ADMA_HALF; k++) {
            s->adma.filled[0][k] = (int16_t)rd16(half + 2 * k);
            s->adma.filled[1][k] = (int16_t)rd16(half + 0x200 + 2 * k);
        }
        s->adma.have_filled = 1;
#ifdef EM_IOP_MUTATE_ADMA_EARLY  /* test-only: the half moved now plays at once (512 samples) */
        memcpy(s->adma.play, s->adma.filled, sizeof s->adma.play);
#endif
        s->adma.half ^= 1;
        s->adma.requests++;
        s->adma.next += EM_IOP_ADMA_HALF;
        if (s->adma.callback) {
            s->adma.callbacks++;
            if (s->adma.callback != 0x580 || em_iop_stream_drv_pcm_callback(s) < 0) {
                fault(s, EM_IOP_DRV(0x580), EM_IOP_FAULT_UNSUPPORTED);
                return;
            }
        }
    }
    if (s->adma.pos < EM_IOP_ADMA_HALF) {
        in[0] = s->adma.play[0][s->adma.pos];
        in[1] = s->adma.play[1][s->adma.pos];
        s->adma.pos++;
    }
}

static void spu_render_to(EmIopStream *s, uint64_t half_line)
{
    const uint64_t target = half_line * SAMPLES_NUM / SAMPLES_DEN;
    while (s->samples < target && !latched(s)) {
        float l, r;
        int32_t sum[2][2];
        int16_t in[2];
        adma_sample(s, in);
        spu_sample_bus(s, sum);
        l = (float)(sum[0][0] + sum[1][0]) / 32768.0f;
        r = (float)(sum[0][1] + sum[1][1]) / 32768.0f;
        pcm_push(s, l, r, (const int32_t (*)[2])sum, in);
        s->samples++;
    }
}

/* ---- the libsd calls on the model ---------------------------------------- */

static EmIopSpuVoice *reg_voice(EmIopStream *s, uint16_t reg)
{
    int core = reg & 1, v = (reg >> 1) & 0x1F;
    if (v >= 24) {
        fault(s, EM_IOP_DRV(0x314C), EM_IOP_FAULT_BAD_INDEX);
        return NULL;
    }
    return &s->spu[core * 24 + v];
}

static void sd_set_param(void *ctx, uint16_t reg, uint16_t value)
{
    EmIopStream *s = ctx;
    EmIopSpuVoice *p;
    if ((reg & 0xFFFE) == 0x0800) {       /* MMIX (command 0x4E) */
        s->mmix[reg & 1] = value;
        change_push(s, reg & 1, EM_IOP_CHANGE_MMIX);
        return;
    }
    if (reg & 0x80) {                     /* core parameters */
        if ((reg & 0xFF7E) == 0x0900 || (reg & 0xFF7E) == 0x0A00) {
            s->mvol[reg & 1][(reg & 0xFF7E) == 0x0A00] = value;  /* MVOLL / MVOLR */
            change_push(s, reg & 1, EM_IOP_CHANGE_MASTER);
            return;
        }
        if ((reg & 0xFF7E) == 0x0F00 || (reg & 0xFF7E) == 0x1000) {
            s->bvol[reg & 1][(reg & 0xFF7E) == 0x1000] = value;  /* BVOLL / BVOLR */
            change_push(s, reg & 1, EM_IOP_CHANGE_BVOL);
            return;
        }
        if ((reg & 0xFF7E) == 0x0B00)
            s->evol[reg & 1][0] = value;  /* EVOLL */
        else if ((reg & 0xFF7E) == 0x0C00)
            s->evol[reg & 1][1] = value;  /* EVOLR */
        else {
            fault(s, EM_IOP_DRV(0x314C), EM_IOP_FAULT_UNSUPPORTED);
            return;
        }
        evol_push(s, reg & 1);
        return;
    }
    if (!(p = reg_voice(s, reg)))
        return;
    switch (reg & 0xFF00) {
    case 0x0000: p->vol[0] = value; break;
    case 0x0100: p->vol[1] = value; break;
    case 0x0200: p->pitch = value; break;
    case 0x0300: p->adsr1 = value; break;
    case 0x0400: p->adsr2 = value; break;
    default: fault(s, EM_IOP_DRV(0x314C), EM_IOP_FAULT_UNSUPPORTED); break;
    }
}

static uint16_t sd_get_param(void *ctx, uint16_t reg)
{
    EmIopStream *s = ctx;
    EmIopSpuVoice *p;
    if ((reg & 0xFF80) != 0x0500 || !(p = reg_voice(s, reg))) {
        fault(s, EM_IOP_DRV(0x3154), EM_IOP_FAULT_UNSUPPORTED);
        return 0;
    }
    return (uint16_t)(p->env.level & 0xFFFF);  /* ENVX */
}

static void sd_set_switch(void *ctx, uint16_t reg, uint32_t value)
{
    EmIopStream *s = ctx;
    int core = reg & 1, v;
    if ((reg & 0xFFFE) != 0x1500 && (reg & 0xFFFE) != 0x1600) {
        fault(s, EM_IOP_DRV(0x315C), EM_IOP_FAULT_UNSUPPORTED);
        return;
    }
    for (v = 0; v < 24; v++) {
        EmIopSpuVoice *p = &s->spu[core * 24 + v];
        if (!(value & (1u << v)))
            continue;
        if ((reg & 0xFFFE) == 0x1500)
            spu_key_on(s, p);
        else if (p->on)
            em_sfx_envelope_key_off(&p->env);
    }
}

static void sd_set_addr(void *ctx, uint16_t reg, uint32_t value)
{
    EmIopStream *s = ctx;
    EmIopSpuVoice *p;
    if ((reg & 0xFFC0) != 0x2040 || !(p = reg_voice(s, reg))) {
        fault(s, EM_IOP_DRV(0x3164), EM_IOP_FAULT_UNSUPPORTED);
        return;
    }
    p->ssa = value;
}

/* NAX: the block being played, plus the data halfword of the current sample
 * (captured NAX values are block + 2..0xE). */
static uint32_t sd_get_addr(void *ctx, uint16_t reg)
{
    EmIopStream *s = ctx;
    EmIopSpuVoice *p;
    if ((reg & 0xFFC0) != 0x2240 || !(p = reg_voice(s, reg))) {
        fault(s, EM_IOP_DRV(0x316C), EM_IOP_FAULT_UNSUPPORTED);
        return 0;
    }
    return p->nax + 2u + 2u * (uint32_t)(p->pos >> 2);
}

/* The transfer lands in SPU RAM when issued and counts as complete from the
 * next driver tick on (a 0x2000-byte SPU2 DMA is far shorter than a tick).
 * Channel 0 is command 0x20's upload of a registered sound bank: the same
 * rule, its completion running the channel's callback (0x544) at the next
 * tick (driver_tick). A second channel-0 transfer while one is in flight is
 * not modelled (faults); the driver only issues one per bank entry, after
 * the EE saw the previous one acknowledged. */
static void sd_voice_trans(void *ctx, int16_t channel, uint16_t mode, const uint8_t *data,
                           uint32_t spu_addr, uint32_t size)
{
    EmIopStream *s = ctx;
    if ((channel != 0 && channel != 1) || mode != 0 || !data || spu_addr > EM_SPU_RAM_SIZE ||
        size > EM_SPU_RAM_SIZE - spu_addr || (channel == 0 && s->ch0_busy)) {
        fault(s, EM_IOP_DRV(0x317C), EM_IOP_FAULT_BAD_INDEX);
        return;
    }
    memcpy(s->spu_ram + spu_addr, data, size);
    if (channel == 0) {
        s->ch0_busy = 1;
        s->ch0_tick = s->ticks;
        return;
    }
    s->trans_busy = 1;
    s->trans_tick = s->ticks;
}

static int32_t sd_voice_trans_status(void *ctx, int16_t channel, int16_t flag)
{
    EmIopStream *s = ctx;
    (void)channel;
    (void)flag;
    if (s->trans_busy && s->ticks > s->trans_tick)
        s->trans_busy = 0;
    return s->trans_busy ? 0 : 1;
}

/* libsd 23 as the fork's register log shows it after command 0x15 (decomp
 * build/sndpics/orig/g75_area20_area21/spu_ev_r1878_1884, the AREA21 movie's
 * end): the core's effect off, EVOLL / EVOLR = the depths, the mode's reverb
 * registers and ESA, the effect on again, all within two samples. The live
 * stage keeps the boot's mode 4 (the only mode sent; its register words
 * equal the logged ones), so the depths are the change: an EVOL write. */
static void sd_set_effect_attr(void *ctx, int32_t core, int32_t mode, int16_t depth_left, int16_t depth_right)
{
    EmIopStream *s = ctx;
    if (core < 0 || core > 1) {
        fault(s, EM_IOP_DRV(0x31A4), EM_IOP_FAULT_BAD_INDEX);
        return;
    }
    s->effect_mode[core] = mode;
    s->evol[core][0] = (uint16_t)depth_left;
    s->evol[core][1] = (uint16_t)depth_right;
    evol_push(s, core);
}

/* libsd 11: command 0x15's effect enable after libsd 23 (already on again in
 * the log); kept, no output change. */
static void sd_set_core_attr(void *ctx, uint16_t entry, uint16_t value)
{
    EmIopStream *s = ctx;
    s->core_attr[0] = entry;
    s->core_attr[1] = value;
}

/* libsd 18 on channel 1 (core 1's sound data input; the only channel the driver starts):
 * mode 0x10 (SD_TRANS_MODE_WRITE | SD_BLOCK_LOOP) over the 0x800-byte staging buffer starts the
 * Auto DMA, the first half boundary EM_IOP_ADMA_FIRST samples on (the fork's); mode 2
 * (SD_TRANS_MODE_STOP) stops it, and the input is silent from the next sample (the fork's
 * input stops at the stop's own sample). */
static void sd_block_trans(void *ctx, int16_t channel, uint16_t mode, const uint8_t *data, uint32_t size)
{
    EmIopStream *s = ctx;
    if (channel != 1) {
        fault(s, EM_IOP_DRV(0x3184), EM_IOP_FAULT_UNSUPPORTED);
        return;
    }
    if (mode == 0x10 && data == s->drv.staging && size == 0x800) {
        s->adma.on = 1;
        s->adma.half = 0;
        s->adma.next = s->samples + EM_IOP_ADMA_FIRST;
        s->adma.pos = EM_IOP_ADMA_HALF;
        s->adma.have_filled = 0;
        s->adma.requests = 0;
        return;
    }
    if (mode == 2) {
        s->adma.on = 0;
        return;
    }
    fault(s, EM_IOP_DRV(0x3184), EM_IOP_FAULT_UNSUPPORTED);
}

/* libsd 20: bit 24 = the staging half the next request moves (after a request, the other
 * one), so 0x580 refills the half just moved. */
static uint32_t sd_block_trans_status(void *ctx, int16_t channel, int16_t flag)
{
    EmIopStream *s = ctx;
    (void)flag;
    if (channel != 1) {
        fault(s, EM_IOP_DRV(0x3194), EM_IOP_FAULT_UNSUPPORTED);
        return 0;
    }
    return (uint32_t)s->adma.half << 24;
}

static void sd_set_trans_callback(void *ctx, int16_t channel, uint32_t callback)
{
    EmIopStream *s = ctx;
    if (channel != 1 || (callback != 0 && callback != 0x580)) {
        fault(s, EM_IOP_DRV(0x319C), EM_IOP_FAULT_UNSUPPORTED);
        return;
    }
    s->adma.callback = callback;
}

static void default_libsd(EmIopStream *s)
{
    s->sd.ctx = s;
    s->sd.set_param = sd_set_param;
    s->sd.get_param = sd_get_param;
    s->sd.set_switch = sd_set_switch;
    s->sd.set_addr = sd_set_addr;
    s->sd.get_addr = sd_get_addr;
    s->sd.voice_trans = sd_voice_trans;
    s->sd.voice_trans_status = sd_voice_trans_status;
    s->sd.set_core_attr = sd_set_core_attr;
    s->sd.set_effect_attr = sd_set_effect_attr;
    s->sd.block_trans = sd_block_trans;
    s->sd.block_trans_status = sd_block_trans_status;
    s->sd.set_trans_callback = sd_set_trans_callback;
}

/* ======================================================================== *
 * lifetime                                                                  *
 * ======================================================================== */

EmIopStream *em_iop_stream_create(void)
{
    EmIopStream *s = calloc(1, sizeof *s);
    if (!s)
        return NULL;
    default_libsd(s);
    for (int c = 0; c < 2; ++c) {
        s->mvol[c][0] = s->mvol[c][1] = 0x3FFF;
        s->effect_mode[c] = -1;
    }
    s->heap_next = IOP_HEAP_FIRST;
    s->digest = 0xCBF29CE484222325ull;
    atomic_init(&s->pcm_write, 0);
    atomic_init(&s->pcm_read, 0);
    atomic_init(&s->evol_write, 0);
    atomic_init(&s->evol_read, 0);
    atomic_init(&s->overruns, 0);
    atomic_init(&s->underruns, 0);
    atomic_init(&s->bad_rate, 0);
    return s;
}

void em_iop_stream_destroy(EmIopStream *s) { free(s); }

const EmIopStreamFault *em_iop_stream_fault(const EmIopStream *s) { return &s->fault; }

const void *em_iop_stream_image(const EmIopStream *s, size_t *size)
{
    if (size)
        *size = s ? sizeof *s : 0;
    return s;
}

void em_iop_stream_mixer_range(size_t *offset, size_t *size)
{
    *offset = offsetof(EmIopStream, pcm);
    *size = offsetof(EmIopStream, digest) + sizeof(((EmIopStream *)0)->digest) - *offset;
}

size_t em_iop_stream_pcm_leftovers(uint32_t buffer, uint32_t size, size_t out[][2], size_t max)
{
    const size_t r[6][2] = {
        {offsetof(EmIopStream, iop_ram) + buffer, size},
        {offsetof(EmIopStream, drv) + offsetof(EmIopDriver, staging), sizeof(((EmIopDriver *)0)->staging)},
        {offsetof(EmIopStream, adma.half), 1},
        {offsetof(EmIopStream, adma.requests),
         offsetof(EmIopStream, adma) + sizeof(((EmIopStream *)0)->adma) - offsetof(EmIopStream, adma.requests)},
        {offsetof(EmIopStream, drv) + offsetof(EmIopDriver, pcm_input_commands), sizeof(uint32_t)},
        {offsetof(EmIopStream, sif_ids), sizeof(int32_t)},
    };
    size_t n = 0;
    if (buffer > EM_IOP_RAM_SIZE || size > EM_IOP_RAM_SIZE - buffer)
        return 0;
    for (; n < 6 && n < max; n++) {
        out[n][0] = r[n][0];
        out[n][1] = r[n][1];
    }
    return n;
}

void em_iop_stream_set_libsd(EmIopStream *s, const EmIopLibsd *sd)
{
    if (sd)
        s->sd = *sd;
    else
        default_libsd(s);
}

void em_iop_stream_set_forward(EmIopStream *s, EmIopStreamForward fn, void *ctx)
{
    s->forward = fn;
    s->forward_ctx = ctx;
}

EmIopDriver *em_iop_stream_driver(EmIopStream *s) { return &s->drv; }
uint8_t *em_iop_stream_iop_ram(EmIopStream *s) { return s->iop_ram; }
uint8_t *em_iop_stream_spu_ram(EmIopStream *s) { return s->spu_ram; }

EmIopSpuVoice *em_iop_stream_spu_voice(EmIopStream *s, int voice)
{
    return voice >= 0 && voice < EM_IOP_VOICES ? &s->spu[voice] : NULL;
}

uint16_t em_iop_stream_effect_volume(const EmIopStream *s, int core, int side)
{
    return s->evol[core & 1][side & 1];
}

uint16_t em_iop_stream_master_volume(const EmIopStream *s, int core, int side)
{
    return s->mvol[core & 1][side & 1];
}

int32_t em_iop_stream_effect_mode(const EmIopStream *s, int core)
{
    return s->effect_mode[core & 1];
}

int em_iop_stream_set_tick_phase(EmIopStream *s, uint32_t half_lines)
{
    if (!s || half_lines >= HALF_LINES_PER_TICK || s->half_lines != 0)
        return -1;
    s->tick_phase = half_lines;
    return 0;
}

uint32_t em_iop_stream_tick_phase(const EmIopStream *s) { return s ? s->tick_phase : 0; }

int em_iop_stream_align_next_tick(EmIopStream *s, uint32_t half_lines)
{
    if (!s || half_lines < 1 || half_lines > HALF_LINES_PER_TICK)
        return -1;
    s->tick_phase = (HALF_LINES_PER_TICK - (uint32_t)((s->half_lines + half_lines) % HALF_LINES_PER_TICK)) %
                    HALF_LINES_PER_TICK;
    return 0;
}

void em_iop_stream_clock(const EmIopStream *s, uint64_t *half_lines, uint64_t *ticks, uint64_t *samples)
{
    if (half_lines)
        *half_lines = s->half_lines;
    if (ticks)
        *ticks = s->ticks;
    if (samples)
        *samples = s->samples;
}

void em_iop_stream_seed_transfer_count(EmIopStream *s, uint32_t count)
{
    s->drv.trans_count = count;
    s->drv.status[112] = count;
    s->ee_status[112] = (int32_t)count;
}

uint64_t em_iop_stream_pcm_digest(const EmIopStream *s) { return s->digest; }

void em_iop_stream_set_tap(EmIopStream *s, EmIopStreamTap fn, void *ctx)
{
    s->tap = fn;
    s->tap_ctx = ctx;
}

/* ======================================================================== *
 * the exported disc (EMST, tools/export_streams.py)                         *
 * ======================================================================== */

#define EMST_HEADER 0xA8u

int em_iop_stream_disc_load(EmIopStreamDisc *disc, const char *path)
{
    EmFileMap map;
    long size;
    const uint8_t *b;
    uint32_t rows, i, table;
    memset(disc, 0, sizeof *disc);
    /* The whole file as read-only bytes; only the sectors a stream reads
     * become resident (em_file_map.h). */
    if (em_file_map_open(&map, path) != 0) {
        fprintf(stderr, "iop_stream: cannot read %s (run tools/export_streams.py)\n", path);
        return -1;
    }
    if (map.size < EMST_HEADER) {
        em_file_map_close(&map);
        fprintf(stderr, "iop_stream: %s is not an EMST file\n", path);
        return -1;
    }
    b = map.data;
    size = (long)map.size;
    if (memcmp(b, "EMST", 4) || rd32(b + 4) != 1 || rd32(b + 0x18) != 68 || rd32(b + 0x1C) != 179 ||
        rd32(b + 0x24) != 0)
        goto bad;
    disc->blob = b;
    disc->size = (size_t)size;
    disc->mapped = map.mapped;
    for (i = 0; i < 2; i++) {
        disc->lsn[i] = rd32(b + 0x08 + 4 * i);
        disc->sectors[i] = rd32(b + 0x10 + 4 * i);
        memcpy(disc->search[i], b + 0x28 + 32 * i, 32);
        memcpy(disc->path[i], b + 0x68 + 32 * i, 32);
        disc->search[i][31] = disc->path[i][31] = 0;
    }
    disc->music_rows = 68;
    disc->voice_rows = 179;
    rows = 68 + 179;
    disc->extents = rd32(b + 0x20);
    table = EMST_HEADER + rows * 16u;
    if ((size_t)table + (size_t)disc->extents * 16u > (size_t)size)
        goto bad;
    for (i = 0; i < rows; i++) {
        disc->rows[i].sector = (int32_t)rd32(b + EMST_HEADER + 16 * i);
        disc->rows[i].unread = (int32_t)rd32(b + EMST_HEADER + 16 * i + 4);
        disc->rows[i].size = (int32_t)rd32(b + EMST_HEADER + 16 * i + 8);
        disc->rows[i].loop = (int32_t)rd32(b + EMST_HEADER + 16 * i + 12);
    }
    disc->extent = (const EmIopStreamExtent *)(const void *)(b + table);
    for (i = 0; i < disc->extents; i++) {
        const EmIopStreamExtent *e = &disc->extent[i];
        if (e->file > 1 || e->lsn < disc->lsn[e->file] ||
            e->lsn - disc->lsn[e->file] + (uint64_t)e->sectors > disc->sectors[e->file] ||
            e->offset > (size_t)size || (uint64_t)e->sectors * 2048u > (size_t)size - e->offset)
            goto bad;
    }
    return 0;
bad:
    fprintf(stderr, "iop_stream: %s is not a valid EMST 1 file\n", path);
    em_file_map_close(&map);
    memset(disc, 0, sizeof *disc);
    return -1;
}

void em_iop_stream_disc_free(EmIopStreamDisc *disc)
{
    EmFileMap map = {disc->blob, disc->size, disc->mapped};
    em_file_map_close(&map);
    memset(disc, 0, sizeof *disc);
}

void em_iop_stream_lanes_data(const EmIopStreamDisc *disc, EmStreamLanesData *out)
{
    out->music = disc->rows;
    out->music_count = disc->music_rows;
    out->voice = disc->rows + disc->music_rows;
    out->voice_count = disc->voice_rows;
}

void em_iop_stream_attach_disc(EmIopStream *s, const EmIopStreamDisc *disc) { s->disc = disc; }

/* The exported bytes of one sector, or NULL. */
static const uint8_t *disc_sector(const EmIopStreamDisc *d, uint32_t lsn)
{
    uint32_t i;
    for (i = 0; i < d->extents; i++) {
        const EmIopStreamExtent *e = &d->extent[i];
        if (lsn >= e->lsn && lsn - e->lsn < e->sectors)
            return d->blob + e->offset + (size_t)(lsn - e->lsn) * 2048u;
    }
    return NULL;
}

/* ======================================================================== *
 * 1. EE side                                                                *
 * ======================================================================== */

/* 0010F8F8 through the IOP heap model (the IOP kernel's allocator, reached
 * by an RPC): the first free gap at or above the floor that holds the
 * request rounded up to the 0x100 unit the captured blocks show; the held
 * blocks are kept by address. First fit is what the captures show: the
 * boot's bank uploads and the area's (each allocates, uploads and frees)
 * all got 0xDE800 (D_00282194 in the title capture and every route
 * capture). */
static uint32_t iop_heap_alloc(EmIopStream *s, int32_t size)
{
    uint32_t bytes = ((uint32_t)size + IOP_HEAP_UNIT - 1) & ~(IOP_HEAP_UNIT - 1);
    uint32_t block = s->heap_next, i, at;
    if (size <= 0 || s->heap_count >= IOP_HEAP_BLOCKS) {
        fault(s, 0x0010F8F8u, EM_IOP_FAULT_BAD_INDEX);
        return 0;
    }
    for (i = 0; i < s->heap_count; i++) {
        if (s->heap[i].addr + s->heap[i].size <= block)
            continue;
        if (s->heap[i].addr >= block && s->heap[i].addr - block >= bytes)
            break;
        block = s->heap[i].addr + s->heap[i].size;
    }
    if (bytes > EM_IOP_RAM_SIZE || block > EM_IOP_RAM_SIZE - bytes) {
        fault(s, 0x0010F8F8u, EM_IOP_FAULT_BAD_INDEX);
        return 0;
    }
    for (at = s->heap_count; at > 0 && s->heap[at - 1].addr > block; at--)
        s->heap[at] = s->heap[at - 1];
    s->heap[at].addr = block;
    s->heap[at].size = bytes;
    s->heap_count++;
    return block;
}

/* 0010F968 through the heap model: the held block that starts at `block`
 * returns to the free gaps. A block the model does not hold faults. */
static int iop_heap_free(EmIopStream *s, uint32_t block)
{
    uint32_t i;
    for (i = 0; i < s->heap_count; i++)
        if (s->heap[i].addr == block) {
            for (; i + 1 < s->heap_count; i++)
                s->heap[i] = s->heap[i + 1];
            s->heap_count--;
            return 0;
        }
    return fault(s, 0x0010F968u, EM_IOP_FAULT_BAD_INDEX);
}

int em_iop_stream_0010F8F8(EmIopStream *s, int32_t size, uint32_t *block)
{
    if (latched(s) || !block)
        return -1;
    *block = iop_heap_alloc(s, size);
    return latched(s) ? -1 : 0;
}

int em_iop_stream_0010F968(EmIopStream *s, uint32_t block)
{
    if (latched(s))
        return -1;
    return iop_heap_free(s, block);
}

/* The port's backend starts with 001190B8's command 0x1E (sent at the boot
 * through RPC 0x65) done: the timer is armed from time 0 and 0x544 is
 * channel 0's transfer callback. It also places the measured start-up
 * occupancy IOP_HEAP_DRIVER_BLOCK right after the boot buffers. Which IOP
 * allocation that block is (command 0x1E's thread is only a hypothesis) is
 * not established; only its end, 0xDE800, is pinned by the captures. */
int em_iop_stream_boot_driver(EmIopStream *s)
{
    if (latched(s))
        return -1;
    (void)iop_heap_alloc(s, (int32_t)IOP_HEAP_DRIVER_BLOCK);
    return latched(s) ? -1 : 0;
}

/* The EE kernel's SIF DMA (sceSifSetDma, syscall 0x77 at 0010BBE0, one
 * descriptor {src, dst, size, attr 0}): EE bytes into IOP RAM. At host
 * speed the copy is done when it is queued, so sceSifDmaStat (0x76 at
 * 0010BBC0) answers "done" (negative) at its first query; the PS2's
 * transfer time is hardware timing (port CLAUDE.md, 2026-09-27). With the
 * PS2 disc-drive timing switch on (user decision 2026-10-15, "Only with
 * the switch"; docs/IOP_STREAM.md "The sound-bank transfer") the first
 * query of the measured transfer answers "pending" (0, the value the
 * fork's kernel returned) and every later one "done": the fork probe of the New Game
 * load (2026-10-16) saw 001FB910's query in the call that starts the
 * AREA11 bank's 0x492D0-byte transfer answer 0 and the next call's -1,
 * which is the PS2's ninth 001FB370 call (v2.6.3's nine frames of
 * 001FF590's sub-state 5). Only that measured transfer, of
 * EM_IOP_SIF_DMA_MEASURED_SIZE bytes, takes the rule: a transfer of
 * another size (the level exit's AREA01 bank load has three) has no
 * measurement, so it keeps the host-speed answer, done at its first query,
 * and the drive stats count it as unmeasured. Both counts are taken at
 * that first query, when the answer is given (a transfer never queried, or
 * replaced by the next sceSifSetDma before its query, is not counted). The
 * bytes are copied at the
 * queueing in both modes (no reader looks at them before the transfer is
 * done). The id is the port's own nonzero count (the kernel's ids are not
 * modelled; the caller only tests it against 0). A size that is not whole
 * quadwords, or a destination outside IOP RAM, faults. */
int em_iop_stream_sif_set_dma(EmIopStream *s, const uint8_t *src, uint32_t dst, uint32_t size,
                              int32_t *id)
{
    if (latched(s) || !id)
        return -1;
    if (!src || (size & 0xFu) || (dst & 0xFu) || dst > EM_IOP_RAM_SIZE || size > EM_IOP_RAM_SIZE - dst)
        return fault(s, 0x0010BBE0u, EM_IOP_FAULT_BAD_INDEX);
    memcpy(s->iop_ram + dst, src, size);
    if (++s->sif_ids <= 0)
        s->sif_ids = 1;
    *id = s->sif_ids;
    /* Switch on: the transfer's first query is the one that answers by the
     * rule (and is counted, em_iop_stream_sif_dma_stat). */
    s->sif_first_query = s->ps2_drive_timing ? s->sif_ids : 0;
    s->sif_first_pending = s->ps2_drive_timing && size == EM_IOP_SIF_DMA_MEASURED_SIZE;
    return 0;
}

int em_iop_stream_sif_dma_stat(EmIopStream *s, int32_t id, int32_t *stat)
{
    if (latched(s) || !stat)
        return -1;
    if (id <= 0 || id > s->sif_ids)
        return fault(s, 0x0010BBC0u, EM_IOP_FAULT_BAD_INDEX);
    if (id == s->sif_first_query) {
        s->sif_first_query = 0;
        if (s->sif_first_pending) {
            s->sif_first_pending = 0;
            s->drive.sif_dma += 1;
            *stat = 0;   /* pending (the switch on only) */
            return 0;
        }
        s->drive.sif_dma_unmeasured += 1;   /* another size: host speed, done */
    }
    *stat = -1;
    return 0;
}

/* 001FA6A0(size): 0010F8F8(size + 0x10), rounded up to 16 when it is not a
 * multiple of 16. */
uint32_t em_iop_stream_001FA6A0(EmIopStream *s, int32_t size)
{
    uint32_t v;
    if (latched(s))
        return 0;
    v = iop_heap_alloc(s, size + 0x10);
    if (v & 0xFu)
        v = (v & ~0xFu) + 0x10u;
    return v;
}

/* sub_cdrom0_IRX_SNDN2DRV_IRX_1 ends with five 001FA6A0 calls: 0x28000 into
 * D_00275B50, then 0x10000 into D_00275B28 (also stored to D_00275B4C),
 * D_00275B24 and D_00275B20. */
int em_iop_stream_boot_buffers(EmIopStream *s, uint32_t out[5])
{
    if (latched(s))
        return -1;
    out[0] = em_iop_stream_001FA6A0(s, 0x28000);
    out[1] = em_iop_stream_001FA6A0(s, 0x10000);
    out[2] = out[1];
    out[3] = em_iop_stream_001FA6A0(s, 0x10000);
    out[4] = em_iop_stream_001FA6A0(s, 0x10000);
    return latched(s) ? -1 : 0;
}

/* 00111C28(fp, name) over the exported directory: the start sector of the
 * entry whose disc path equals name. */
static int search_file(const EmIopStream *s, const char *name, uint32_t *lsn)
{
    int i;
    for (i = 0; i < 2; i++)
        if (!strcmp(s->disc->path[i], name)) {
            *lsn = s->disc->lsn[i];
            return 1;
        }
    return 0;
}

/* sub_O_STREAM_MUSIC_DAT_1: 00113280(0), then 00111C28 on D_0026EBB0 (with
 * 00113280(0) before every retry) -> D_00282188 = the file's start sector;
 * the same for D_0026EBD0 -> D_0028218C. The original retries forever; a
 * name the export does not hold faults here instead. */
int em_iop_stream_sub_O_STREAM_MUSIC_DAT_1(EmIopStream *s, uint32_t *d282188, uint32_t *d28218C)
{
    uint32_t lsn;
    if (latched(s))
        return -1;
    if (!s->disc)
        return fault(s, 0x001FA6E0u, EM_IOP_FAULT_NULL_WORKER);
    if (!search_file(s, s->disc->search[0], &lsn))
        return fault(s, 0x00111C28u, EM_IOP_FAULT_NOT_EXPORTED);
    *d282188 = lsn;
    if (!search_file(s, s->disc->search[1], &lsn))
        return fault(s, 0x00111C28u, EM_IOP_FAULT_NOT_EXPORTED);
    *d28218C = lsn;
    return 0;
}

void em_iop_stream_set_voice_table(EmIopStream *s, const EmIopVoiceTable *table)
{
    if (table)
        s->voice_table = *table;
    else
        memset(&s->voice_table, 0, sizeof s->voice_table);
}

int em_iop_stream_001157F0(EmIopStream *s, int32_t cmd, int32_t a1, int32_t a2, int32_t a3)
{
    uint32_t *e;
    if (latched(s))
        return -1;
    if (s->ee_count >= EM_EE_QUEUE)
        return -1;
    e = s->ee_queue[s->ee_count++];
    e[0] = (uint32_t)cmd;
    e[1] = (uint32_t)a1;
    e[2] = (uint32_t)a2;
    e[3] = (uint32_t)a3;
    return (int)s->ee_count;
}

/* 0011A2B0(a0), from its .s. a0 1 scans voices 0..23, 0 scans 0..47, 2 scans
 * 24..47; anything else returns -1. The first record with +0x00 == 0 and
 * +0x1A != 3 is claimed (+0x00 = 1, +0x1A = 3). Otherwise the lowest +0x0A
 * (unsigned, first wins) among records with +0x1A != 3 is taken over: the
 * original then sends 001157F0(3, i, 0, 0) with i = the scan's end index (the
 * loop counter left in a1; the NEARMISS C passes 0), ORs into D_0027F740+0x28
 * the scan mask shifted once per visited record (1 << (end - start), not the
 * chosen voice's bit; the C agrees), clears the record and sets +0x06,
 * +0x22, +0x24, +0x26 = 0xFFFF, +0x4E = 0x78, +0x00 = 1, +0x1A = 3. */
int em_iop_stream_0011A2B0(EmIopStream *s, int32_t a0, int32_t *voice)
{
    uint8_t *t = s->voice_table.d27CCC0, *e;
    int32_t start, limit, i, best = -1;
    uint32_t best_value = 0xFFFFFFFFu;
    uint64_t mask = 1;
    if (latched(s))
        return -1;
    if (!t || !s->voice_table.d27F768)
        return fault(s, 0x0011A2B0u, EM_IOP_FAULT_NULL_WORKER);
    if (a0 == 1) {
        start = 0;
        limit = 0x18;
    } else if (a0 == 0) {
        start = 0;
        limit = 0x30;
    } else if (a0 == 2) {
        start = 0x18;
        limit = 0x30;
    } else {
        *voice = -1;
        return 0;
    }
    for (i = start; i < limit; i++, mask <<= 1) {
        e = t + i * 0x6A;
        if (rd16(e) == 0 && rd16(e + 0x1A) != 3) {
            wr16(e, 1);
            wr16(e + 0x1A, 3);
            *voice = i;
            return 0;
        }
        if (rd16(e + 0x0A) < best_value && rd16(e + 0x1A) != 3) {
            best_value = rd16(e + 0x0A);
            best = i;
        }
    }
    if (best == -1) {
        *voice = -1;
        return 0;
    }
    em_iop_stream_001157F0(s, 3, i, 0, 0);          /* queue-full result ignored */
    *s->voice_table.d27F768 |= mask;
    e = t + best * 0x6A;
    memset(e, 0, 0x6A);                            /* 00121A28 */
    wr16(e + 0x06, 0xFFFF);
    wr16(e + 0x26, 0xFFFF);
    wr16(e + 0x24, 0xFFFF);
    wr16(e + 0x22, 0xFFFF);
    wr16(e + 0x4E, 0x78);
    wr16(e + 0x00, 1);
    wr16(e + 0x1A, 3);
    *voice = best;
    return 0;
}

const int32_t *em_iop_stream_ee_status(const EmIopStream *s) { return s->ee_status; }

const uint32_t (*em_iop_stream_ee_queue(const EmIopStream *s, uint32_t *count))[4]
{
    *count = s->ee_count;
    return (const uint32_t (*)[4])s->ee_queue;
}

/* The lowest free address at or above the floor (the block a 0x100-byte
 * request would get). */
uint32_t em_iop_stream_heap_next(const EmIopStream *s)
{
    uint32_t block = s->heap_next, i;
    for (i = 0; i < s->heap_count; i++)
        if (s->heap[i].addr <= block && s->heap[i].addr + s->heap[i].size > block)
            block = s->heap[i].addr + s->heap[i].size;
    return block;
}
/* Places the floor and forgets every held block (tests). */
void em_iop_stream_set_heap_next(EmIopStream *s, uint32_t next)
{
    s->heap_next = next;
    s->heap_count = 0;
}

/* ---- 4. the drive (libcdvd contract as the lanes use it) ---------------- *
 *
 * Two timings, chosen by the PS2 disc-drive timing switch
 * (docs/LAUNCHER_OPTIONS.md; em_settings):
 *  - off (the default, the Original profile's value): host speed. The
 *    exported sectors are in memory, so a read is done as soon as it is
 *    issued: the first 00112D18 / 00113280 query after the 00112610 call
 *    finds it done and lands its sectors, whatever the distance. What the
 *    game's code does around the drive (001FA0D0's one step per field, its
 *    ready query before each issue, the hold before a key-on) is unchanged;
 *    only the drive's wait is gone.
 *  - on: the drive model below.
 * Both modes keep the position and classify each read's distance in the
 * counters (what the PS2 drive would have taken).
 *
 * The drive model: a stated model measured in the original (decomp docs/CAPTURES_C7.md
 * section 1: the 209 00112610 reads of four stretches, 205 of them after
 * another read of the same stretch, with the drive's status and position
 * registers in every field of four windows; docs/IOP_STREAM.md
 * "Drive model"). What the capture shows:
 *  - one read at a time: 00113280(1) reports ready (2) only when the drive
 *    has finished the read in flight, also one the EE abandoned (the
 *    opening: 001FABB0 at n2 leaves the area music's read running, and the
 *    new read waits until it is done at n18);
 *  - the position register holds the sector after the last read, and a read
 *    starts with a seek (status 0x12, position held) whose length depends
 *    on the signed distance d = sector - position;
 *  - after the seek, a read of up to 16 sectors (the lanes' largest) is done
 *    within one field (status 0x06 for one ISR sample at most).
 * Measured seek fields per distance class (the first poll after the issue
 * frame is poll 1; a read with s seek fields completes at poll s + 1):
 *    d == 0 (119 reads) and d == +14 (1 read):            0 fields
 *    d from -1604 to -23 and from +29 to +194 (12 reads):  2 fields (11; 1 took 1)
 *    d from -89445 to -88337 and +72124 to +89372 (73):    6 fields (55; 18 took 7)
 * The fast and the full seek were measured in both directions; the model
 * takes each over the |d| range measured in either direction (23..1604 and
 * 72124..89445). The one-field spreads follow the sub-field phase of the
 * EE's poll, which no capture records; the model takes the majority. Every
 * voiced line's first read and the opening's cue 0x3F prefill took exactly
 * 6. A distance outside every measured range takes the class of the nearest
 * measured distance and is counted (stats.unmeasured): the bounds between
 * the measured ranges are not captured.
 * The first stream read after a module-loader read (the switch on only;
 * em_iop_stream_loader_read) takes 17 seek fields in this model's terms
 * (it completes at the 18th poll after its issue frame), far beyond its
 * distance class (6): the opening's first read of the area music (+131414
 * from the end of the New Game's last loader read, the AREA11 area load's
 * resident region: the C7 capture's CDVD position; its CDVD status shows
 * 16 fields of seek and 2 of read, where the model's read takes 1) and
 * each music resume after a status page's module-0x21 load (+78894; the
 * audio captures battery_ui and panel_power: 18 rows in flight). A load
 * no capture measured is counted (IOP_STREAM.md "Drive model"). A read
 * with no position (the drive's first in the port, whose boot and movie
 * reads are not modelled, or the first after a break) is served as a full
 * seek (6 fields): in the first level at host speed that read is the area
 * music's, which 0x1AE040's area-entry 001FAE70(1) issues
 * (docs/RAND_ORDER.md section 2); with the switch on it follows the New
 * Game's loader reads, so the rule above serves it. */

enum { DRIVE_MAX_SECTORS = 16 };

static const struct { int64_t lo, hi; uint32_t fields; } k_drive_measured[] = {
    { -89445, -72124, 6 }, { -1604, -23, 2 }, { 0, 0, 0 }, { 14, 14, 0 },
    { 23, 1604, 2 }, { 72124, 89445, 6 },
};
enum { DRIVE_FULL_SEEK = 5 };   /* k_drive_measured's full-seek row */

uint32_t em_iop_stream_drive_seek_fields(int64_t d, int *measured)
{
    uint32_t i, best = 0;
    int64_t gap, best_gap = INT64_MAX;
    for (i = 0; i < sizeof k_drive_measured / sizeof k_drive_measured[0]; i++) {
        gap = d < k_drive_measured[i].lo ? k_drive_measured[i].lo - d
            : d > k_drive_measured[i].hi ? d - k_drive_measured[i].hi : 0;
        if (gap < best_gap) {
            best_gap = gap;
            best = i;
        }
    }
    if (measured)
        *measured = best_gap == 0;
    return k_drive_measured[best].fields;
}

static uint64_t drive_field(const EmIopStream *s) { return s->half_lines / HALF_LINES_PER_FIELD; }

/* The read's sectors land in IOP RAM and the drive is idle. */
static void read_land(EmIopStream *s)
{
    uint32_t i;
    for (i = 0; i < s->read.count; i++)
        memcpy(s->iop_ram + s->read.addr + 2048u * i, disc_sector(s->disc, s->read.sector + i), 2048);
    s->read.busy = 0;
}

/* 00113280(mode): 2 = the drive is ready (the value 001FA0D0 waits for);
 * while a read is in flight (also one the EE abandoned) it answers 6, the
 * value the decomp's 00113280 returns when the drive is not ready (the
 * lanes test only for 2). */
int em_iop_stream_00113280(EmIopStream *s, int32_t mode, int32_t *result)
{
    (void)mode;
    if (latched(s))
        return -1;
    if (s->read.busy) {
        if (drive_field(s) < s->read.done_field) {
            *result = 6;
            return 0;
        }
        s->drive.abandoned += 1;
        read_land(s);
    }
    *result = 2;
    return 0;
}

/* The drive replay (comparison only; the header's comment and IOP_STREAM.md
 * "Drive replay"): the fields the fork recording measured for this read
 * (its sector and count, its counter within EM_IOP_REPLAY_WINDOW, the
 * nearest unserved entry), else the model's `model` fields. */
static uint32_t replay_seek(EmIopStream *s, uint32_t sector, uint32_t count, uint32_t model)
{
    const uint32_t c = s->replay.counter;
    const uint32_t from = c > EM_IOP_REPLAY_WINDOW ? c - EM_IOP_REPLAY_WINDOW : 0;
    uint32_t lo = 0, hi = s->replay.n, i, best_gap = UINT32_MAX;
    EmIopDriveReplayRead *best = NULL;
    if (!s->replay.keyed) {                 /* no counter yet: the model */
        s->replay.stats.missed += 1;
        return model;
    }
    while (lo < hi) {                       /* the first entry at the window's start */
        uint32_t mid = lo + (hi - lo) / 2;
        if (s->replay.reads[mid].counter < from)
            lo = mid + 1;
        else
            hi = mid;
    }
    for (i = lo; i < s->replay.n && s->replay.reads[i].counter <= c + EM_IOP_REPLAY_WINDOW; i++) {
        EmIopDriveReplayRead *r = &s->replay.reads[i];
        uint32_t gap = r->counter > c ? r->counter - c : c - r->counter;
        if (r->served || r->sector != sector || r->count != count || gap >= best_gap)
            continue;
        best = r;
        best_gap = gap;
    }
    if (best) {
        best->served = 1;
        s->replay.stats.served += 1;
        if (best_gap)
            s->replay.stats.near += 1;
        if (best->fields != model)
            s->replay.stats.differed += 1;
        return best->fields;
    }
    s->replay.stats.missed += 1;
    if (s->replay.counter >= s->replay.reads[0].counter &&
        s->replay.counter <= s->replay.reads[s->replay.n - 1].counter) {
        if (s->replay.stats.missed_in_span < EM_IOP_REPLAY_MISSES_KEPT) {
            uint32_t *m = s->replay.stats.first_missed[s->replay.stats.missed_in_span];
            m[0] = s->replay.counter;
            m[1] = sector;
            m[2] = count;
        }
        s->replay.stats.missed_in_span += 1;
        s->replay.stats.last_missed_counter = s->replay.counter;
        s->replay.stats.last_missed_sector = sector;
    }
    return model;
}

int em_iop_stream_set_drive_replay(EmIopStream *s, EmIopDriveReplayRead *reads, uint32_t n)
{
    uint32_t i;
    if (!reads || !n) {
        memset(&s->replay, 0, sizeof s->replay);
        return 0;
    }
    if (!s->ps2_drive_timing)
        return -1;
    for (i = 0; i < n; i++)
        if (reads[i].fields > EM_IOP_REPLAY_FIELDS_MAX || (i && reads[i].counter < reads[i - 1].counter))
            return -1;
    memset(&s->replay, 0, sizeof s->replay);
    s->replay.reads = reads;
    s->replay.n = n;
    s->replay.stats.entries = n;
    return 0;
}

void em_iop_stream_set_drive_counter(EmIopStream *s, uint32_t counter)
{
    s->replay.counter = counter;
    s->replay.keyed = 1;
}

void em_iop_stream_drive_replay_stats(const EmIopStream *s, EmIopDriveReplayStats *out) { *out = s->replay.stats; }

/* 00112610(sector, count, IOP address, mode): accept a read of whole sectors
 * into IOP RAM (the lane buffers are IOP heap blocks). Every sector must be
 * exported; the data land when the drive completes (00112D18 / 00113280). */
int em_iop_stream_00112610(EmIopStream *s, uint32_t sector, uint32_t count, uint32_t addr,
                           const uint8_t mode[3], int32_t *result)
{
    uint32_t i, seek;
    int measured = 1;
    (void)mode;
    if (latched(s))
        return -1;
    if (!s->disc)
        return fault(s, 0x00112610u, EM_IOP_FAULT_NULL_WORKER);
    if (s->read.busy || count > DRIVE_MAX_SECTORS)
        return fault(s, 0x00112610u, EM_IOP_FAULT_UNSUPPORTED);
    if (addr > EM_IOP_RAM_SIZE || (uint64_t)count * 2048u > EM_IOP_RAM_SIZE - addr)
        return fault(s, 0x00112610u, EM_IOP_FAULT_BAD_INDEX);
    for (i = 0; i < count; i++)
        if (!disc_sector(s->disc, sector + i))
            return fault(s, 0x00112610u, EM_IOP_FAULT_NOT_EXPORTED);
    if (s->after_loader) {
        /* the switch on only (em_iop_stream_loader_read) */
        seek = EM_IOP_SEEK_AFTER_LOADER_READ;
        s->drive.after_loader += 1;
        if (!s->after_loader_measured)
            s->drive.after_loader_unmeasured += 1;
        s->after_loader = 0;
    } else if (s->head_known) {
        int64_t d = (int64_t)sector - (int64_t)s->head;
        seek = em_iop_stream_drive_seek_fields(d, &measured);
        if (!measured) {
            s->drive.unmeasured += 1;
            s->drive.last_unmeasured = d;
        }
    } else {
        seek = k_drive_measured[DRIVE_FULL_SEEK].fields;
        s->drive.no_position += 1;
    }
    s->drive.reads += 1;
    if (seek < 7u)
        s->drive.by_fields[seek] += 1;
    if (s->replay.n)
        seek = replay_seek(s, sector, count, seek);
    s->read.busy = 1;
    if (s->ps2_drive_timing) {
        s->read.done_field = drive_field(s) + 1u + seek;
    } else {
        s->drive.host_speed += 1;
        s->read.done_field = drive_field(s);   /* done at the next query */
    }
    s->read.sector = sector;
    s->read.count = count;
    s->read.addr = addr;
    s->head_known = 1;
    s->head = sector + count;
    *result = 1;
    return 0;
}

/* 00112D18(1): 1 while the read is in flight, 0 once done (or idle). */
int em_iop_stream_00112D18(EmIopStream *s, int32_t mode, int32_t *result)
{
    (void)mode;
    if (latched(s))
        return -1;
    if (s->read.busy && drive_field(s) < s->read.done_field) {
        *result = 1;
        return 0;
    }
    if (s->read.busy)
        read_land(s);
    *result = 0;
    return 0;
}

/* 00113478(1): the read is abandoned (its data never land). The drive's
 * position after a break is not captured: the next read is served as one
 * with no position. */
int em_iop_stream_00113478(EmIopStream *s, int32_t mode)
{
    (void)mode;
    if (latched(s))
        return -1;
    if (s->read.busy) {
        s->drive.breaks += 1;
        s->head_known = 0;
        s->after_loader = 0;
    }
    s->read.busy = 0;
    return 0;
}

void em_iop_stream_drive_stats(const EmIopStream *s, EmIopDriveStats *out) { *out = s->drive; }

/* A module-loader read on the same drive (the header's comment). Only with
 * the switch on: at host speed the stream drive answers at once and its
 * counters keep the distance classes, as before the rule. */
void em_iop_stream_loader_read(EmIopStream *s, uint32_t lsn, uint32_t sectors, int measured)
{
    if (!s || !s->ps2_drive_timing)
        return;
    s->head_known = 1;
    s->head = lsn + sectors;
    s->after_loader = 1;
    s->after_loader_measured = measured != 0;
}
void em_iop_stream_set_ps2_drive_timing(EmIopStream *s, int on) { s->ps2_drive_timing = on != 0; }
int em_iop_stream_ps2_drive_timing(const EmIopStream *s) { return s->ps2_drive_timing; }
int em_iop_stream_drive_head(const EmIopStream *s, uint32_t *sector)
{
    if (!s || !s->head_known)
        return 0;
    if (sector)
        *sector = s->head;
    return 1;
}

/* ---- the lanes' worker adapters (ctx: first member is the stream) -------- */

static EmIopStream *lane_ctx(void *ctx) { return *(EmIopStream **)ctx; }

static int lw_001157F0(void *ctx, int32_t cmd, int32_t a1, int32_t a2, int32_t a3)
{
    EmIopStream *s = lane_ctx(ctx);
    int r = em_iop_stream_001157F0(s, cmd, a1, a2, a3);
    return latched(s) ? -1 : (r < 0 ? 0 : r);
}
static int lw_00113280(void *ctx, int32_t a0, int32_t *r) { return em_iop_stream_00113280(lane_ctx(ctx), a0, r); }
static int lw_00112610(void *ctx, uint32_t sector, uint32_t count, uint32_t addr, const uint8_t mode[3],
                       int32_t *r)
{
    return em_iop_stream_00112610(lane_ctx(ctx), sector, count, addr, mode, r);
}
static int lw_00112D18(void *ctx, int32_t a0, int32_t *r) { return em_iop_stream_00112D18(lane_ctx(ctx), a0, r); }
static int lw_00113478(void *ctx, int32_t a0) { return em_iop_stream_00113478(lane_ctx(ctx), a0); }
static int lw_0011A2B0(void *ctx, int32_t a0, int32_t *v) { return em_iop_stream_0011A2B0(lane_ctx(ctx), a0, v); }

void em_iop_stream_lane_workers(EmIopStream *s, EmStreamLanesWorkers *w)
{
    (void)s;
    w->w_001157F0 = lw_001157F0;
    w->w_00113280 = lw_00113280;
    w->w_00112610 = lw_00112610;
    w->w_00112D18 = lw_00112D18;
    w->w_00113478 = lw_00113478;
    w->w_0011A2B0 = lw_0011A2B0;
}

/* ======================================================================== *
 * 2. SNDN2DRV.IRX stream subset                                             *
 * ======================================================================== */

/* 0x2CF4: push {a0..a3} unless 0x60 entries are waiting. A full queue drops
 * the entry (the module returns -1 there, which no caller reads); this
 * function's -1 is reserved for faults. */
int em_iop_stream_drv_push(EmIopStream *s, uint32_t a0, uint32_t a1, uint32_t a2, uint32_t a3)
{
    EmIopDriver *d = &s->drv;
    uint32_t *e;
    if (latched(s))
        return -1;
    if (d->queue_write - d->queue_read >= EM_IOP_QUEUE)
        return 0;
    if (d->queue_write < 0)
        return fault(s, EM_IOP_DRV(0x2CF4), EM_IOP_FAULT_BAD_INDEX);
    e = d->queue[d->queue_write % EM_IOP_QUEUE];
    d->queue_write++;
    e[0] = a0;
    e[1] = a1;
    e[2] = a2;
    e[3] = a3;
    return 0;
}

static EmIopStreamVoice *drv_voice(EmIopStream *s, uint32_t fn, int64_t v)
{
    if (v < 0 || v >= EM_IOP_VOICES) {
        fault(s, EM_IOP_DRV(fn), EM_IOP_FAULT_BAD_INDEX);
        return NULL;
    }
    return &s->drv.voice[v];
}

/* The sixteen PCM input records, .bss 0x8680 + 0x20 * i (EmIopDriver.records). */
static uint32_t *pcm_record(EmIopStream *s, uint32_t fn, uint32_t i)
{
    if (i >= EM_IOP_PCM_RECORDS) {
        fault(s, EM_IOP_DRV(fn), EM_IOP_FAULT_BAD_INDEX);
        return NULL;
    }
    return &s->drv.records[8 * i];
}

/* 0x634's PCM input handlers, 0x46..0x4F (dispatcher targets 0x1060..0x15F4). The masked
 * commands (0x4A, 0x4B, 0x4C, 0x4F) take records 0..15 by the bits of word 1. */
static int pcm_command(EmIopStream *s, const uint32_t c[4])
{
    EmIopDriver *d = &s->drv;
    uint32_t *r, i;
    switch (c[0]) {
    case 0x46:  /* 0x1060: the input's start */
        if (!s->sd.block_trans || !s->sd.set_trans_callback)
            return fault(s, EM_IOP_DRV(0x1060), EM_IOP_FAULT_UNSUPPORTED);
        memset(d->staging, 0, sizeof d->staging);
        memset(d->records, 0, sizeof d->records);
        s->sd.block_trans(s->sd.ctx, 1, 0x10, d->staging, 0x800);
        s->sd.set_trans_callback(s->sd.ctx, 1, 0x580);
        s->sd.set_param(s->sd.ctx, 0xF81, 0x7FFF);    /* core 1's BVOLL / BVOLR */
        s->sd.set_param(s->sd.ctx, 0x1081, 0x7FFF);
        break;
    case 0x47:  /* 0x10D0: the input's stop */
        if (!s->sd.block_trans || !s->sd.set_trans_callback)
            return fault(s, EM_IOP_DRV(0x10D0), EM_IOP_FAULT_UNSUPPORTED);
        s->sd.block_trans(s->sd.ctx, 1, 2, NULL, 0);
        s->sd.set_trans_callback(s->sd.ctx, 1, 0);
        s->sd.set_param(s->sd.ctx, 0xF81, 0);
        s->sd.set_param(s->sd.ctx, 0x1081, 0);
        break;
    case 0x48:  /* 0x1110: record (int32) word1 >> 24 */
        if (!(r = pcm_record(s, 0x1110, (uint32_t)((int32_t)c[1] >> 24))))
            return -1;
        r[0] = 0x200000;
        r[4] = c[1] & 0xFFFF;         /* the step */
        r[7] = c[1] & 0xFF0000;       /* the shift 0x4B switches on */
        r[1] = c[2];                  /* the IOP buffer */
        r[2] = c[3];                  /* its size */
        break;
    case 0x49:  /* 0x1200: record word1 cleared */
        if (!(r = pcm_record(s, 0x1200, c[1])))
            return -1;
        memset(r, 0, 0x20);
        break;
    case 0x4A:  /* 0x152C: the volumes */
        for (i = 0; i < EM_IOP_PCM_RECORDS; i++)
            if (c[1] & (1u << i)) {
                d->records[8 * i + 5] = c[2];
                d->records[8 * i + 6] = c[3];
            }
        break;
    case 0x4B:  /* 0x1330: on */
        for (i = 0; i < EM_IOP_PCM_RECORDS; i++)
            if (c[1] & (1u << i))
                d->records[8 * i + 4] |= d->records[8 * i + 7];
        break;
    case 0x4C:  /* 0x1404: off */
        for (i = 0; i < EM_IOP_PCM_RECORDS; i++)
            if (c[1] & (1u << i))
                d->records[8 * i + 4] &= ~d->records[8 * i + 7];
        break;
    case 0x4D:  /* 0x14F4: the offset */
        if (!(r = pcm_record(s, 0x14F4, c[1])))
            return -1;
        r[3] = c[2];
        break;
    case 0x4E:  /* 0x123C: MMIX of both cores, 4: 0xFFFC, 8: 0xFFCC, else none */
        if (c[1] == 4 || c[1] == 8)
            for (i = 0; i < 2; i++)
                s->sd.set_param(s->sd.ctx, (uint16_t)(0x800 | i), c[1] == 4 ? 0xFFFC : 0xFFCC);
        break;
    case 0x4F:  /* 0x15F4: the end offset, word 2 when word 3 is 1, else 0x200000 */
        for (i = 0; i < EM_IOP_PCM_RECORDS; i++)
            if (c[1] & (1u << i))
                d->records[8 * i] = c[3] == 1 ? c[2] : 0x200000;
        break;
    }
    return latched(s) ? -1 : 0;
}

/* 0x3030's step (em_iop_stream.h): the signed product's low word, shifted
 * right 15 as an unsigned word, added to the staging sample; the low 16 bits
 * are stored (no saturation). */
int16_t em_iop_stream_pcm_mix(int16_t out, uint32_t volume, int16_t source)
{
#ifdef EM_IOP_MUTATE_PCM_UNITY   /* test-only: the source as it is wherever the volume is not 0 */
    if (volume)
        return (int16_t)(uint16_t)((uint32_t)(int32_t)out + (uint32_t)(int32_t)source);
#endif
    const uint32_t lo = (uint32_t)((int64_t)(int32_t)volume * source);
    return (int16_t)(uint16_t)((uint32_t)(int32_t)out + (lo >> 15));
}

/* 0x3030 (records, staging + off, 0x200, records + 0x200): for each record
 * whose shift (+0x10's high half) is set: an offset at the end offset takes
 * the path the port does not model (fault); an offset at the size wraps to
 * 0; then 256 samples, sample i from the IOP buffer at the offset +
 * 2 * ((2i) >> shift), go into the left (x +0x14) and right (x +0x18)
 * halves; the offset advances by the step. The adds that would trap on an
 * overflow fault here. */
static int pcm_mix(EmIopStream *s, uint32_t off)
{
    EmIopDriver *d = &s->drv;
    uint32_t r;
    for (r = 0; r < EM_IOP_PCM_RECORDS; r++) {
        uint32_t *rec = &d->records[8 * r];
        const uint32_t shift = rec[4] >> 16, step = rec[4] & 0xFFFF;
        uint32_t pos = rec[3], i;
        int32_t next;
        if (shift == 0)
            continue;
        if (pos == rec[0])
            return fault(s, EM_IOP_DRV(0x3088), EM_IOP_FAULT_UNSUPPORTED);
        if (pos == rec[2])
            pos = 0;
        for (i = 0; i < 0x200; i += 2) {
            const uint32_t at = rec[1] + pos, idx = (i >> (shift & 31)) * 2;
            int32_t addr;
            uint8_t *left = d->staging + off + i, *right = left + 0x200;
            int16_t x;
            if (__builtin_add_overflow((int32_t)at, (int32_t)idx, &addr))
                return fault(s, EM_IOP_DRV(0x30A8), EM_IOP_FAULT_BAD_INDEX);
            if (addr < 0 || (uint32_t)addr > EM_IOP_RAM_SIZE - 2 || (addr & 1))
                return fault(s, EM_IOP_DRV(0x30AC), EM_IOP_FAULT_BAD_INDEX);
            x = (int16_t)rd16(s->iop_ram + addr);
            wr16(left, (uint16_t)em_iop_stream_pcm_mix((int16_t)rd16(left), rec[5], x));
            wr16(right, (uint16_t)em_iop_stream_pcm_mix((int16_t)rd16(right), rec[6], x));
        }
        if (__builtin_add_overflow((int32_t)pos, (int32_t)step, &next))
            return fault(s, EM_IOP_DRV(0x30F0), EM_IOP_FAULT_BAD_INDEX);
        rec[3] = (uint32_t)next;
    }
    return 0;
}

int em_iop_stream_drv_pcm_callback(EmIopStream *s)
{
    uint32_t off;
    if (latched(s))
        return -1;
    if (!s->sd.block_trans_status)
        return fault(s, EM_IOP_DRV(0x580), EM_IOP_FAULT_UNSUPPORTED);
    off = s->sd.block_trans_status(s->sd.ctx, 1, 0) & 0x1000000 ? 0 : 0x400;
    memset(s->drv.staging + off, 0, 0x400);
    if (pcm_mix(s, off) < 0)
        return -1;
    return latched(s) ? -1 : 1;
}

/* 0x634 for the stream commands. Commands outside the subset go to the
 * forward sink (the SFX driver's commands) at this same point. */
int em_iop_stream_drv_command(EmIopStream *s, const uint32_t c[4])
{
    EmIopDriver *d = &s->drv;
    EmIopStreamVoice *p;
    int32_t core, v, vv;
    uint32_t mask, bit;
    if (latched(s))
        return -1;
    switch (c[0]) {
    case 0x16:  /* effect return volume: EVOLL / EVOLR of core c[1] */
        s->sd.set_param(s->sd.ctx, (uint16_t)((c[1] & 0xFFFF) | 0xB80), (uint16_t)c[2]);
        s->sd.set_param(s->sd.ctx, (uint16_t)((c[1] & 0xFFFF) | 0xC80), (uint16_t)c[3]);
        break;
    case 0x15:  /* effect mode: libsd 23 (core word 1, mode word 2, depths 0), then libsd 11's
                 * effect enable (core | 2) = 1 */
        if (!s->sd.set_effect_attr || !s->sd.set_core_attr)
            return fault(s, EM_IOP_DRV(0xC38), EM_IOP_FAULT_UNSUPPORTED);
        s->sd.set_effect_attr(s->sd.ctx, (int32_t)c[1], (int32_t)c[2], 0, 0);
        s->sd.set_core_attr(s->sd.ctx, (uint16_t)((c[1] & 0xFFFF) | 2), 1);
        break;
    case 0x28:  /* master volume: MVOLL / MVOLR of core c[1] */
        s->sd.set_param(s->sd.ctx, (uint16_t)((c[1] & 0xFFFF) | 0x980), (uint16_t)c[2]);
        s->sd.set_param(s->sd.ctx, (uint16_t)((c[1] & 0xFFFF) | 0xA80), (uint16_t)c[3]);
        break;
    case 0x46: case 0x47: case 0x48: case 0x49: case 0x4A:
    case 0x4B: case 0x4C: case 0x4D: case 0x4E: case 0x4F:
        /* The PCM input path (the movie player's: 00206210's set-up 0x46 / 0x48 / 0x4E,
         * 00206520's key-on 0x4D / 0x4A / 0x4B, 00206320's stop 0x4A / 0x4C / 0x49 / 0x47). */
        d->pcm_input_commands++;
        return pcm_command(s, c);
    case 0x3C:  /* clear .bss 0x8680 (0x200), the voice table (0x9C0), the queue (0x600) */
        memset(d->records, 0, sizeof d->records);
        memset(d->voice, 0, sizeof d->voice);
        memset(d->queue, 0, sizeof d->queue);
        break;
    case 0x3D:
        break;
    case 0x3E: {  /* one voice's stream configuration (0011A4E8's packing) */
        uint32_t spu, size, iop;
        v = (int32_t)(c[1] >> 24);
        if (!(p = drv_voice(s, 0x1720, v)))
            return -1;
        spu = (c[1] & 0xFF) << 16 | c[2] >> 16;
        size = (c[2] & 0xFFFF) << 8 | c[3] >> 24;
        iop = c[3] & 0xFFFFFF;
        p->stride = c[1] & 0xFF0000;
        p->iop_addr = iop;
        p->iop_size = size;
        p->spu_addr = spu;
        p->spu_size = c[1] & 0xFF00;
        s->sd.set_addr(s->sd.ctx, (uint16_t)(voice_reg(v) | 0x2040), spu);   /* SSA */
        s->sd.set_param(s->sd.ctx, (uint16_t)(voice_reg(v) | 0x300), 0x8080); /* ADSR1 */
        s->sd.set_param(s->sd.ctx, (uint16_t)(voice_reg(v) | 0x400), 0x808A); /* ADSR2 */
        break;
    }
    case 0x3F:
        if (!(p = drv_voice(s, 0x1A08, (int32_t)c[1])))
            return -1;
        memset(p, 0, sizeof *p);
        break;
    case 0x40:  /* volume words: VOLL = c[3] >> 16, VOLR = c[3] & 0xFFFF */
    case 0x41:  /* rate (Hz): PITCH = (rate << 12) / 48000 */
    case 0x42:  /* queue a first-half transfer per voice, then the key-on entry */
        for (core = 0; core < 2; core++) {
            mask = core ? c[2] : c[1];
            for (vv = 0, bit = 1; vv < 24; vv++, bit <<= 1) {
                if (!(mask & bit))
                    continue;
                v = core * 24 + vv;
                p = &d->voice[v];
                if (c[0] == 0x40) {
                    p->vol_left = (c[3] >> 16) & 0xFFFF;
                    p->vol_right = c[3] & 0xFFFF;
                    s->sd.set_param(s->sd.ctx, (uint16_t)(vv << 1 | core), (uint16_t)p->vol_left);
                    s->sd.set_param(s->sd.ctx, (uint16_t)((vv << 1 | core) | 0x100), (uint16_t)p->vol_right);
                } else if (c[0] == 0x41) {
                    /* signed division by 48000 as the module computes it */
                    int32_t x = (int32_t)(c[3] << 12);
                    int32_t hi = (int32_t)(((int64_t)x * 0x057619F1) >> 32);
                    int32_t q = (hi >> 10) - (x >> 31);
                    p->rate = c[3];
                    s->sd.set_param(s->sd.ctx, (uint16_t)((vv << 1 | core) | 0x200), (uint16_t)q);
                } else {
                    em_iop_stream_drv_push(s, (uint32_t)v << 26 | (p->stride & 0xFF0000) | 0x2000000u | 0x1000u,
                                           p->iop_addr, p->spu_addr, (uint32_t)((int32_t)p->spu_size / 2));
                }
                if (latched(s))
                    return -1;
            }
        }
        if (c[0] == 0x42)
            em_iop_stream_drv_push(s, 0x1010, c[1], c[2], 0);
        break;
    case 0x43:  /* the key-off entry */
        em_iop_stream_drv_push(s, 0x1011, c[1], c[2], 0);
        break;
    case 0x20: {  /* 0xE98: upload a registered bank to SPU RAM (00119400's packing) */
        /* IOP source = (word1 & 0xFF) << 16 | word2 >> 16; SPU destination =
         * (word2 & 0xFFFF) << 8 | word3 >> 24; size = word3 & 0xFFFFFF.
         * sceSdVoiceTrans(0, write, source, destination, size), then
         * +0x349C = the EE's command count (word1 >> 8), which the channel's
         * transfer callback 0x544 publishes when the transfer completes. */
        uint32_t iop = (c[1] & 0xFF) << 16 | c[2] >> 16;
        uint32_t spu = (c[2] & 0xFFFF) << 8 | c[3] >> 24;
        uint32_t size = c[3] & 0xFFFFFF;
        if (iop > EM_IOP_RAM_SIZE || size > EM_IOP_RAM_SIZE - iop)
            return fault(s, EM_IOP_DRV(0xF40), EM_IOP_FAULT_BAD_INDEX);
        s->sd.voice_trans(s->sd.ctx, 0, 0, s->iop_ram + iop, spu, size);
        d->trans_count = (c[1] & 0xFFFFFF00u) >> 8;
        break;
    }
    default:
        if (!s->forward)
            return fault(s, EM_IOP_DRV(0x634), EM_IOP_FAULT_UNSUPPORTED);
        s->forward(s->forward_ctx, c);
        break;
    }
    return latched(s) ? -1 : 0;
}

/* 0x544: channel 0's transfer callback (command 0x1E registers it): the
 * status block's word 112 (+0x1C0, the EE's D_002817C0 + 0x1C0 after the
 * next exchange) = +0x349C, the count of the transfer command that
 * completed. Returns 1, as the module does. */
int em_iop_stream_drv_trans_callback(EmIopStream *s)
{
    if (latched(s))
        return -1;
    s->drv.status[112] = s->drv.trans_count;
    return 1;
}

/* 0x12C with function 0x64: append the received bytes to the 0x1000-byte
 * command ring at the write count (split at the ring end); the reply is the
 * status block. */
int em_iop_stream_drv_rpc(EmIopStream *s, const uint32_t *words, uint32_t bytes)
{
    EmIopDriver *d = &s->drv;
    uint8_t *ring = (uint8_t *)d->ring;
    int32_t size = (int32_t)bytes, off, room;
    if (latched(s))
        return -1;
    if (size > 0) {
        if (size > 0x1000)
            return fault(s, EM_IOP_DRV(0x12C), EM_IOP_FAULT_BAD_INDEX);
        off = (int32_t)(d->ring_write & 0xFFF);
        room = 0x1000 - off;
        if (room < size) {
            memcpy(ring + off, words, (size_t)room);
            memcpy(ring, (const uint8_t *)words + (room / 4) * 4, (size_t)(size - room));
        } else {
            memcpy(ring + off, words, (size_t)size);
        }
        d->ring_write += (uint32_t)size;
    }
    return 0;
}

/* 0x328: run every ring command from the read count to the write count,
 * then snapshot the status block: per voice the cursor word and ENVX & 0x7FFF,
 * then the +0xC words of the sixteen .bss 0x8680 records. */
int em_iop_stream_drv_tick_commands(EmIopStream *s)
{
    EmIopDriver *d = &s->drv;
    uint32_t p;
    int v;
    if (latched(s))
        return -1;
    for (p = d->ring_read; p < d->ring_write; p += 16)
        if (em_iop_stream_drv_command(s, d->ring[(p & 0xFFF) / 16]))
            return -1;
    d->ring_read = d->ring_write;
    for (v = 0; v < EM_IOP_VOICES; v++) {
        d->status[48 + v] = d->voice[v].cursor;
        d->status[v] = (uint32_t)(s->sd.get_param(s->sd.ctx, (uint16_t)(voice_reg(v) | 0x500)) & 0x7FFF);
    }
    for (v = 0; v < 16; v++)
        d->status[96 + v] = d->records[(0xC + 32 * v) / 4];
    return latched(s) ? -1 : 0;
}

/* 0x20C8: voices 47 down to 0 with active bit 0: read NAX; NAX inside
 * (start, start + half] marks the first SPU half (target the second), past
 * start + half marks the second (target the first). A changed half queues a
 * transfer of the next half-size chunk at the cursor into the target. */
int em_iop_stream_drv_scan(EmIopStream *s)
{
    int32_t v;
    if (latched(s))
        return -1;
    for (v = EM_IOP_VOICES - 1; v >= 0; v--) {
        EmIopStreamVoice *p = &s->drv.voice[v];
        int32_t half, target;
        if (!(p->active & 1))
            continue;
        p->nax = s->sd.get_addr(s->sd.ctx, (uint16_t)(voice_reg(v) | 0x2240));
        half = (int32_t)p->spu_size / 2;
        target = (int32_t)p->spu_addr;
        if ((int32_t)p->spu_addr < (int32_t)p->nax &&
            !((int32_t)p->spu_addr + half < (int32_t)p->nax)) {
            p->half = 0x1000000;
            target += half;
        }
        if ((int32_t)p->spu_addr + half < (int32_t)p->nax)
            p->half = 0x2000000;
        if (p->sent != p->half) {
            em_iop_stream_drv_push(s, (uint32_t)v << 26 | p->half | (p->stride & 0xFF0000) | 0x1000u,
                                   p->iop_addr + p->cursor, (uint32_t)target, (uint32_t)half);
            p->sent = p->half;
        }
        if (latched(s))
            return -1;
    }
    return 0;
}

/* 0x23B8: only while channel 1's transfer status is 1. First the finished
 * transfer's voice advances its cursor by half * (stride >> 16) modulo the
 * IOP size; then one queue entry runs: 0x1000 a transfer (copy the voice's
 * chunks into the staging buffer, 0x800 >> stride-bytes from every 0x800,
 * set the loop flags of its first and last block, transfer to SPU RAM, mark
 * pending), 0x1010 key-on (KON switches; active |= 1, sent = half = 0), 0x1011
 * key-off (active = cursor = sent = half = 0; KOFF switches). The entry is
 * then cleared and the read count advances. */
int em_iop_stream_drv_consume(EmIopStream *s)
{
    EmIopDriver *d = &s->drv;
    uint32_t *e;
    int32_t v;
    if (latched(s))
        return -1;
    if (s->sd.voice_trans_status(s->sd.ctx, 1, 0) != 1)
        return 0;
    if (d->pending != 0) {
        EmIopStreamVoice *p;
        int32_t value, size;
        d->pending &= 0xFF;
        if (!(p = drv_voice(s, 0x2400, (int32_t)d->pending)))
            return -1;
        value = (int32_t)(p->cursor + (uint32_t)(((int32_t)p->spu_size / 2) * ((int32_t)p->stride >> 16)));
        size = (int32_t)p->iop_size;
        if (size == 0 || (size == -1 && value == INT32_MIN))
            return fault(s, EM_IOP_DRV(0x24C4), EM_IOP_FAULT_DIVIDE);
        p->cursor = (uint32_t)(value % size);
        d->pending = 0;
    }
    if (!(d->queue_read < d->queue_write))
        return 0;
    if (d->queue_read < 0)
        return fault(s, EM_IOP_DRV(0x2514), EM_IOP_FAULT_BAD_INDEX);
    e = d->queue[d->queue_read % EM_IOP_QUEUE];
    switch (e[0] & 0xFFFF) {
    case 0x1000: {
        int32_t stride = (int32_t)((e[0] & 0xFF0000) >> 16), chunk, count, i, size = (int32_t)e[3];
        uint32_t src = e[1];
        if (stride == 0 || (chunk = 0x800 / stride) == 0)
            return fault(s, EM_IOP_DRV(0x25FC), EM_IOP_FAULT_DIVIDE);
        count = size / chunk;
        if (size < 0x10 || size > EM_IOP_STAGING || (int64_t)count * chunk > EM_IOP_STAGING)
            return fault(s, EM_IOP_DRV(0x2698), EM_IOP_FAULT_BAD_INDEX);
        for (i = 0; i < count; i++, src += 0x800) {
            if (src > EM_IOP_RAM_SIZE || (uint32_t)chunk > EM_IOP_RAM_SIZE - src)
                return fault(s, EM_IOP_DRV(0x26F4), EM_IOP_FAULT_BAD_INDEX);
            memcpy(d->staging + i * chunk, s->iop_ram + src, (size_t)chunk);
        }
        if ((e[0] & 0x3000000) == 0x1000000) {
            d->staging[1] = 2;
            d->staging[1 + size - 0x10] = 3;
        } else if ((e[0] & 0x3000000) == 0x2000000) {
            d->staging[1] = 6;
            d->staging[1 + size - 0x10] = 2;
        } else {
            break;
        }
        s->sd.voice_trans(s->sd.ctx, 1, 0, d->staging, e[2], e[3]);
        d->pending = (uint32_t)((int32_t)e[0] >> 26) | 0x10000000u;
        break;
    }
    case 0x1010:
        s->sd.set_switch(s->sd.ctx, 0x1500, e[1]);
        s->sd.set_switch(s->sd.ctx, 0x1501, e[2]);
        for (v = 0; v < EM_IOP_VOICES; v++)
            if (e[1 + v / 24] & (1u << (v % 24))) {
                d->voice[v].active |= 1;
                d->voice[v].sent = 0;
                d->voice[v].half = 0;
            }
        break;
    case 0x1011:
        for (v = 0; v < EM_IOP_VOICES; v++)
            if (e[1 + v / 24] & (1u << (v % 24))) {
                d->voice[v].active = 0;
                d->voice[v].cursor = 0;
                d->voice[v].sent = 0;
                d->voice[v].half = 0;
            }
        s->sd.set_switch(s->sd.ctx, 0x1600, e[1]);
        s->sd.set_switch(s->sd.ctx, 0x1601, e[2]);
        break;
    default:
        break;
    }
    if (latched(s))
        return -1;
    memset(e, 0, 16);
    d->queue_read++;
    return 0;
}

/* ======================================================================== *
 * 5. time                                                                   *
 * ======================================================================== */

/* One driver thread wake-up: 0x328, 0x20C8, 0x23B8 in that order. */
static int driver_tick(EmIopStream *s)
{
    s->ticks++;
    /* A channel-0 transfer issued at an earlier tick completes now: its
     * interrupt runs the callback before the thread wakes. */
    if (s->ch0_busy && s->ticks > s->ch0_tick) {
        s->ch0_busy = 0;
        if (em_iop_stream_drv_trans_callback(s) < 0)
            return -1;
    }
    if (em_iop_stream_drv_tick_commands(s) || em_iop_stream_drv_scan(s))
        return -1;
    return em_iop_stream_drv_consume(s);
}

/* 001152D8's per-field RPC 0x64: the queued commands go into the driver's
 * ring; the reply (0x200 bytes into D_002817C0) is the driver's status block
 * as its last tick wrote it. */
int em_iop_stream_exchange_now(EmIopStream *s)
{
    if (latched(s))
        return -1;
    if (em_iop_stream_drv_rpc(s, &s->ee_queue[0][0], s->ee_count * 16u))
        return -1;
    s->ee_count = 0;
    memcpy(s->ee_status, s->drv.status, sizeof s->ee_status);
    return 0;
}

int em_iop_stream_render_to_sample(EmIopStream *s, uint64_t sample)
{
    if (latched(s))
        return -1;
    while (s->samples < sample && !latched(s)) {
        int32_t sum[2][2];
        int16_t in[2];
        adma_sample(s, in);
        spu_sample_bus(s, sum);
        pcm_push(s, (float)(sum[0][0] + sum[1][0]) / 32768.0f, (float)(sum[0][1] + sum[1][1]) / 32768.0f,
                 (const int32_t (*)[2])sum, in);
        s->samples++;
    }
    return latched(s) ? -1 : 0;
}

int em_iop_stream_tick_now(EmIopStream *s)
{
    if (latched(s))
        return -1;
    return driver_tick(s);
}

void em_iop_stream_adma_state(const EmIopStream *s, EmIopAdmaState *out)
{
    out->on = s->adma.on;
    out->half = s->adma.half;
    out->callback = s->adma.callback != 0;
    out->next = s->adma.next;
    out->requests = s->adma.requests;
    out->callbacks = s->adma.callbacks;
}

int em_iop_stream_field(EmIopStream *s)
{
    uint64_t end, h;
    if (em_iop_stream_exchange_now(s))
        return -1;
    end = s->half_lines + HALF_LINES_PER_FIELD;
    /* The next tick after half_lines on the grid (half_lines + tick_phase)
     * = 0 mod 128; with tick_phase 0 the multiples of 128. */
    for (h = ((s->half_lines + s->tick_phase) / HALF_LINES_PER_TICK + 1) * HALF_LINES_PER_TICK - s->tick_phase;
         h <= end; h += HALF_LINES_PER_TICK) {
        spu_render_to(s, h);
        if (driver_tick(s))
            return -1;
    }
    spu_render_to(s, end);
    s->half_lines = end;
    return latched(s) ? -1 : 0;
}

/* ======================================================================== *
 * mixer (audio thread)                                                      *
 * ======================================================================== */

void em_iop_stream_mix(EmIopStream *s, float *out, int frames, int device_rate)
{
    uint64_t r, w, n, i;
    if (!s || frames <= 0)
        return;
    if (device_rate != 48000) {
        atomic_fetch_add_explicit(&s->bad_rate, 1, memory_order_relaxed);
        return;
    }
    r = atomic_load_explicit(&s->pcm_read, memory_order_relaxed);
    w = atomic_load_explicit(&s->pcm_write, memory_order_acquire);
    n = w - r < (uint64_t)frames ? w - r : (uint64_t)frames;
    for (i = 0; i < n; i++) {
        /* the voices, and core 1's sound data input as it is (no BVOL: the dry mix has no stage) */
        out[2 * i] += s->pcm[((r + i) % EM_IOP_PCM_FRAMES) * 2] +
                      (float)s->input[(r + i) % EM_IOP_PCM_FRAMES][0] / 32768.0f;
        out[2 * i + 1] += s->pcm[((r + i) % EM_IOP_PCM_FRAMES) * 2 + 1] +
                          (float)s->input[(r + i) % EM_IOP_PCM_FRAMES][1] / 32768.0f;
    }
    atomic_store_explicit(&s->pcm_read, r + n, memory_order_release);
    /* no core stage here: its register changes are dropped */
    atomic_store_explicit(&s->evol_read, atomic_load_explicit(&s->evol_write, memory_order_acquire),
                          memory_order_release);
    if (n < (uint64_t)frames)
        atomic_fetch_add_explicit(&s->underruns, (uint64_t)frames - n, memory_order_relaxed);
}

int em_iop_stream_mix_bus(EmIopStream *s, int32_t (*bus)[2][2][2], int frames, int device_rate,
                          EmIopEvolChange *changes, int max_changes)
{
    return em_iop_stream_mix_bus_input(s, bus, NULL, frames, device_rate, changes, max_changes);
}

int em_iop_stream_mix_bus_input(EmIopStream *s, int32_t (*bus)[2][2][2], int16_t (*input)[2], int frames,
                                int device_rate, EmIopEvolChange *changes, int max_changes)
{
    uint64_t r, w, n, i, er, ew;
    int count = 0;
    if (!s || frames <= 0)
        return 0;
    if (device_rate != 48000) {
        atomic_fetch_add_explicit(&s->bad_rate, 1, memory_order_relaxed);
        return 0;
    }
    r = atomic_load_explicit(&s->pcm_read, memory_order_relaxed);
    w = atomic_load_explicit(&s->pcm_write, memory_order_acquire);
    n = w - r < (uint64_t)frames ? w - r : (uint64_t)frames;
    for (i = 0; i < n; i++) {
        const int32_t (*b)[2] = s->bus[(r + i) % EM_IOP_PCM_FRAMES];
        bus[i][0][0][0] += b[0][0];   /* dry only: VMIXEL / VMIXER leave the stream voices out */
        bus[i][0][0][1] += b[0][1];
        bus[i][1][0][0] += b[1][0];
        bus[i][1][0][1] += b[1][1];
        if (input) {
            input[i][0] = s->input[(r + i) % EM_IOP_PCM_FRAMES][0];
            input[i][1] = s->input[(r + i) % EM_IOP_PCM_FRAMES][1];
        }
    }
    /* the EVOL writes up to the last frame taken, each at its offset in this call (an
     * earlier frame than the first: offset 0); later ones wait for their frame */
    er = atomic_load_explicit(&s->evol_read, memory_order_relaxed);
    ew = atomic_load_explicit(&s->evol_write, memory_order_acquire);
    while (er != ew && count < max_changes) {
        EmIopEvolChange e = s->evol_ring[er % EM_IOP_EVOL_RING];
        if (e.frame >= r + n)
            break;
        e.frame = e.frame > r ? e.frame - r : 0;
        changes[count++] = e;
        er++;
    }
    atomic_store_explicit(&s->evol_read, er, memory_order_release);
    atomic_store_explicit(&s->pcm_read, r + n, memory_order_release);
    if (n < (uint64_t)frames)
        atomic_fetch_add_explicit(&s->underruns, (uint64_t)frames - n, memory_order_relaxed);
    return count;
}

void em_iop_stream_mix_counters(const EmIopStream *s, uint64_t *overruns, uint64_t *underruns,
                                uint64_t *bad_rate)
{
    EmIopStream *m = (EmIopStream *)s;
    if (overruns)
        *overruns = atomic_load_explicit(&m->overruns, memory_order_relaxed);
    if (underruns)
        *underruns = atomic_load_explicit(&m->underruns, memory_order_relaxed);
    if (bad_rate)
        *bad_rate = atomic_load_explicit(&m->bad_rate, memory_order_relaxed);
}
