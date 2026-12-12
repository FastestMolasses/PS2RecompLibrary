/*
 * Origin: extermination-port/tests/spu2_stage_bridge.c @ 61ae64aa
 * Status: reference
 * Adapt:  the C side of spu2_stage_compare.py (originally tests/spu2_stage_bridge.c); row layout must match the observer's.
 *         Carries the single-core stage (spu2_stage_core), the VMIX router (spu2_stage_route_voice) and the two-core
 *         MMIX chain (spu2_stage_mix), written from Sony's SPU2 Overview manual (sections 2.4-2.6, MMIX register);
 *         the summation order, inter-core latency and FIR phase are model choices, not silicon-certified.
 *         Needs em_spu2_dsp.h/.c, em_spu2_reverb.h/.c and em_spu2_effects.h/.c from runtime/core/spu2.
 */
/* Offline experiment bridge. All inputs come from a private capture manifest;
 * no game preset, routing mask, master volume or timing is inferred here. */
#include "game/em_spu2_dsp.h"
#include "game/em_spu2_effects.h"

#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

/* Serialized little-endian by the Python caller on macOS arm64.
 * flags bit 0: source history is available for this frame.
 * key_events: chronological 4-bit events, least significant first; 1=KON,
 * 2=KOFF. Capture normalization must preserve events at the same sample.
 * baseline is the native source interpolator's value, before ENVX/gain.
 * Every frame is present, including silence, so volume sweeps keep running. */
typedef struct {
    int16_t history[4];
    uint16_t fraction, legacy_envx, adsr1, adsr2, volume[2];
    uint32_t flags, key_events;
    float baseline;
    float legacy_gain[2];
} StageVoiceFrame;

_Static_assert(sizeof(StageVoiceFrame) == 40, "private frame schema");

/* Outputs four stereo stages, in order: reconstructed native voice,
 * Gaussian with native envelope/gain, new ADSR with native gain, integer
 * voice volume. This does not reproduce any hardware key-on startup delay.
 * Envelope is sampled before its step, matching em_spu2_output_step. */
int spu2_stage_voice(const StageVoiceFrame *in, size_t frames, float *out)
{
    if (!in || !out || !frames) return -1;
    EmSpu2Adsr adsr = {0};
    EmSpu2Volume volume[2] = {{0}};
    for (size_t f = 0; f < frames; ++f) {
        const StageVoiceFrame *r = in + f;
        uint32_t keys = r->key_events;
        if (r->fraction >= 4096 || r->legacy_envx > 32767 ||
            (r->flags & ~1u)) return -1;
        while (keys) {
            unsigned action = keys & 15u;
            if (action == 1) em_spu2_adsr_key_on(&adsr, r->adsr1, r->adsr2);
            else if (action == 2) em_spu2_adsr_key_off(&adsr);
            else return -1;
            keys >>= 4;
        }
        adsr.adsr1 = r->adsr1;
        adsr.adsr2 = r->adsr2;
        int16_t gain[2];
        for (unsigned side = 0; side < 2; ++side) {
            em_spu2_volume_write(&volume[side], r->volume[side]);
            gain[side] = em_spu2_volume_step(&volume[side]);
        }
        float *result = out + f * 8;
        memset(result, 0, 8 * sizeof *result);
        if (r->flags & 1u) {
            const int16_t gaussian = em_spu2_gaussian(r->history, r->fraction);
            const int16_t envelope = em_spu2_apply_gain(gaussian, (int16_t)adsr.level);
            for (unsigned side = 0; side < 2; ++side) {
                float old_gain = r->legacy_gain[side];
                result[side] = r->baseline / 32768.0f *
                              ((float)r->legacy_envx / 32768.0f) * old_gain;
                result[2 + side] = (float)gaussian / 32768.0f *
                                  ((float)r->legacy_envx / 32768.0f) * old_gain;
                result[4 + side] = (float)envelope / 32768.0f * old_gain;
                result[6 + side] = (float)em_spu2_apply_gain(envelope, gain[side]) / 32768.0f;
            }
        }
        em_spu2_adsr_step(&adsr);
    }
    return 0;
}

typedef struct {
    uint64_t frame;
    uint32_t domain, voice;
    int16_t history[4];
    uint16_t fraction, envx, volume[2], adsr1, adsr2;
    float gain[2], baseline;
    uint64_t source_index;
    uint32_t source_id, flags;
} StageCaptureRow;
typedef struct {
    uint64_t frame;
    uint32_t mask, keys;
    uint16_t adsr1, adsr2, volume[2];
} StageEvent;
_Static_assert(sizeof(StageCaptureRow) == 64, "capture row schema");
_Static_assert(offsetof(StageCaptureRow, source_index) == 48, "capture row offsets");
_Static_assert(sizeof(StageEvent) == 24, "event schema");

/* Normalize one voice without reconstructing history from a mixed/tapped
 * sample stream. Ordered events supply inactive-frame sweep controls. */
int spu2_stage_capture(const StageCaptureRow *rows, size_t count,
                       const StageEvent *events, size_t event_count,
                       size_t frames, float *out)
{
    if (!rows || !count || !events || !event_count || !frames || !out ||
        frames > SIZE_MAX / sizeof(StageVoiceFrame)) return -1;
    StageVoiceFrame *dense = calloc(frames, sizeof *dense);
    if (!dense) return -1;
    StageVoiceFrame state = {0};
    size_t next_row = 0, next_event = 0;
    unsigned known = 0, keyed = 0;
    int result = -1;
    for (size_t f = 0; f < frames; ++f) {
        state.key_events = 0;
        unsigned shift = 0;
        while (next_event < event_count && events[next_event].frame == f) {
            const StageEvent *event = events + next_event++;
            if (event->mask & ~15u) goto done;
            if (event->mask & 1u) state.adsr1 = event->adsr1;
            if (event->mask & 2u) state.adsr2 = event->adsr2;
            if (event->mask & 4u) state.volume[0] = event->volume[0];
            if (event->mask & 8u) state.volume[1] = event->volume[1];
            known |= event->mask;
            uint32_t keys = event->keys;
            while (keys) {
                unsigned key = keys & 15u;
                if (shift >= 32 || (key != 1 && key != 2)) goto done;
                if (key == 1) {
                    if ((known & 3u) != 3u) goto done;
                    keyed = 1;
                }
                state.key_events |= key << shift;
                shift += 4;
                keys >>= 4;
            }
        }
        dense[f] = state;
        if (next_row < count && rows[next_row].frame == f) {
            const StageCaptureRow *row = rows + next_row++;
            if (!keyed || row->flags || row->fraction >= 4096 ||
                row->envx > 32767 || !isfinite(row->baseline) ||
                !isfinite(row->gain[0]) || !isfinite(row->gain[1])) goto done;
            /* Inactive unknown controls may start at observed model zero;
             * active controls must be established by applied events. */
            if (known != 15u || row->adsr1 != state.adsr1 ||
                row->adsr2 != state.adsr2 || row->volume[0] != state.volume[0] ||
                row->volume[1] != state.volume[1]) goto done;
            memcpy(dense[f].history, row->history, sizeof row->history);
            dense[f].fraction = row->fraction;
            dense[f].legacy_envx = row->envx;
            dense[f].baseline = row->baseline;
            memcpy(dense[f].legacy_gain, row->gain, sizeof row->gain);
            dense[f].flags = 1;
        }
        if ((next_row < count && rows[next_row].frame <= f) ||
            (next_event < event_count && events[next_event].frame <= f)) goto done;
    }
    if (next_row != count || next_event != event_count) goto done;
    result = spu2_stage_voice(dense, frames, out);
done:
    free(dense);
    return result;
}

void spu2_stage_add(float *sum, const float *voice, size_t frames)
{
    for (size_t i = 0; i < frames * 8; ++i) sum[i] += voice[i];
}

/* Native replay's nearest-even conversion, saturating before conversion. */
void spu2_stage_pcm(const float *in, size_t frames, unsigned stage, int16_t *out)
{
    for (size_t f = 0; f < frames; ++f)
        for (unsigned side = 0; side < 2; ++side) {
            float value = in[f * 8 + stage * 2 + side] * 32768.0f;
            out[f * 2 + side] = value >= 32767 ? 32767 : value <= -32768 ? -32768 :
                                (int16_t)lrintf(value);
        }
}

typedef struct {
    uint16_t mode, flags; /* 1=write enable, 2=clear area, 4=apply preset */
    int16_t effect_return[2];
    uint16_t master[2];
} StageCoreFrame;

_Static_assert(sizeof(StageCoreFrame) == 12, "private core schema");

/* The caller must establish initially cleared effect RAM and reset FIR
 * histories, and supply every core control from that origin. Unknown state
 * is rejected by the manifest layer instead of becoming a default gain.
 * Input buses and both outputs are stereo PCM16. No core-to-core routing. */
int spu2_stage_core(const char *effects_path, unsigned core,
                    const StageCoreFrame *controls, const int16_t *dry,
                    const int16_t *wet, size_t frames,
                    int16_t *master_only, int16_t *with_reverb)
{
    if (!effects_path || core > 1 || !controls || !dry || !wet || !frames ||
        !master_only || !with_reverb) return -1;
    EmSpu2Effects effects;
    if (em_spu2_effects_load(&effects, effects_path) < 0) return -1;
    int16_t *ram = calloc(1048576u, sizeof *ram);
    if (!ram) return -1;
    EmSpu2Reverb reverb;
    EmSpu2Volume master[2] = {{0}};
    int status = -1;
    if (em_spu2_reverb_init(&reverb, ram, 1048576u, 0, 1048575u) < 0) goto done;
    for (size_t f = 0; f < frames; ++f) {
        const StageCoreFrame *r = controls + f;
        if (r->mode >= EM_SPU2_EFFECT_MODES || (r->flags & ~7u)) goto done;
        if (!f || (r->flags & 4u)) {
            if (em_spu2_effects_apply(&effects, core, r->mode, &reverb) < 0) goto done;
        } else if (r->mode != controls[f - 1].mode) {
            goto done; /* Mode changes need an explicit applied-preset event. */
        }
        if (r->flags & 2u)
            memset(ram + reverb.start, 0, (reverb.end - reverb.start + 1u) * sizeof *ram);
        reverb.write_enabled = (r->flags & 1u) != 0;
        memcpy(reverb.return_volume, r->effect_return, sizeof reverb.return_volume);
        int16_t returning[2];
        em_spu2_reverb_process(&reverb, wet + f * 2, returning);
        for (unsigned side = 0; side < 2; ++side) {
            em_spu2_volume_write(&master[side], r->master[side]);
            int16_t gain = em_spu2_volume_step(&master[side]);
            master_only[f * 2 + side] = em_spu2_apply_gain(dry[f * 2 + side], gain);
            with_reverb[f * 2 + side] = em_spu2_apply_gain(
                em_spu2_clamp((int32_t)dry[f * 2 + side] + returning[side]), gain);
        }
    }
    status = 0;
done:
    free(ram);
    return status;
}

/* Public SPU2 Overview manual sections 2.4--2.6 and MMIX register p51.
 * State is original-instruction evidence; no register reset defaults here.
 * Memory-input PCM is absent from this observer and explicitly zero in this
 * diagnostic. The caller must retain that limitation in the result. */
typedef struct {
    uint32_t dry[2][2], wet[2][2];
    uint16_t mmix[2], attributes[2], master[2][2];
    int16_t avol[2][2], bvol[2][2], evol[2][2];
    uint32_t mode[2], start[2], end[2];
} StageMixState;
typedef struct {
    uint64_t frame;
    uint32_t core, field;
    int32_t value;
    uint32_t reserved;
} StageMixChange;
_Static_assert(sizeof(StageMixChange) == 24, "mix change schema");

static int mix_change(StageMixState *state, const StageMixChange *change)
{
    if (change->core > 1 || change->reserved) return -1;
    unsigned c = change->core;
    switch (change->field) {
    case 0: case 1:
        if (change->value < 0 || change->value > 0xffffff) return -1;
        state->wet[c][change->field] = (uint32_t)change->value;
        break;
    case 2: case 3:
        if (change->value < -32768 || change->value > 32767) return -1;
        state->evol[c][change->field - 2] = (int16_t)change->value;
        break;
    default: return -1;
    }
    return 0;
}

/* Build VMIX-selected buses with wide accumulation, clamp after summation.
 * This summation precision/order is a model choice, not silicon-certified. */
int spu2_stage_route_voice(int32_t *buses, const int16_t *voice, size_t frames,
                           unsigned core, unsigned index, const StageMixState *initial,
                           const StageMixChange *changes, size_t change_count)
{
    if (!buses || !voice || !frames || core > 1 || index >= 24 || !initial ||
        (!changes && change_count)) return -1;
    StageMixState state = *initial;
    size_t next = 0;
    for (size_t f = 0; f < frames; ++f) {
        while (next < change_count && changes[next].frame == f)
            if (mix_change(&state, changes + next++)) return -1;
        if (next < change_count && changes[next].frame < f) return -1;
        for (unsigned side = 0; side < 2; ++side) {
            int16_t sample = voice[f * 2 + side];
            if ((state.dry[core][side] >> index) & 1u)
                buses[f * 8 + core * 4 + side] += sample;
            if ((state.wet[core][side] >> index) & 1u)
                buses[f * 8 + core * 4 + 2 + side] += sample;
        }
    }
    return next == change_count ? 0 : -1;
}

/* Mix both cores serially. Core0's current output is CORE1 external input;
 * inter-core latency, output clipping points and FIR phase are explicit
 * model choices. RAM/FIR begin at model zero, not a live measured state.
 * Returning both dry/master and reverb variants makes the increment visible. */
int spu2_stage_mix(const int32_t *buses, size_t frames,
                   const StageMixState *initial,
                   const StageMixChange *changes, size_t change_count,
                   const char *effects_path, int16_t *master_only,
                   int16_t *with_reverb)
{
    if (!buses || !frames || !initial || (!changes && change_count) ||
        !effects_path || !master_only || !with_reverb) return -1;
    if (initial->mmix[0] & 15u) return -1;
    EmSpu2Effects effects;
    if (em_spu2_effects_load(&effects, effects_path) < 0) return -1;
    int16_t *ram = calloc(1048576u, sizeof *ram);
    if (!ram) return -1;
    EmSpu2Reverb reverb[2];
    EmSpu2Volume master[2][2] = {{{0}}};
    StageMixState state = *initial;
    int result = -1;
    size_t next = 0;
    for (unsigned c = 0; c < 2; ++c) {
        if (state.mode[c] >= EM_SPU2_EFFECT_MODES ||
            em_spu2_reverb_init(&reverb[c], ram, 1048576u, 0, 1048575u) ||
            em_spu2_effects_apply(&effects, c, state.mode[c], &reverb[c]) ||
            reverb[c].start != state.start[c] || reverb[c].end != state.end[c])
            goto done;
    }
    if (reverb[0].start <= reverb[1].end && reverb[1].start <= reverb[0].end)
        goto done;
    for (size_t f = 0; f < frames; ++f) {
        while (next < change_count && changes[next].frame == f)
            if (mix_change(&state, changes + next++)) goto done;
        if (next < change_count && changes[next].frame < f) goto done;
        int16_t plain[2] = {0}, effect[2] = {0};
        for (unsigned c = 0; c < 2; ++c) {
            int16_t dry[2], dry_plain[2], wet[2], returning[2];
            for (unsigned side = 0; side < 2; ++side) {
                unsigned direct_bit = side ? 10 : 11;
                unsigned wet_bit = side ? 8 : 9;
                unsigned external_dry_bit = side ? 2 : 3;
                unsigned external_wet_bit = side ? 0 : 1;
                int32_t d = (state.mmix[c] >> direct_bit) & 1u
                    ? em_spu2_clamp(buses[f * 8 + c * 4 + side]) : 0;
                int32_t w = (state.mmix[c] >> wet_bit) & 1u
                    ? em_spu2_clamp(buses[f * 8 + c * 4 + 2 + side]) : 0;
                int16_t input = c ? em_spu2_apply_gain(effect[side], state.avol[c][side]) : 0;
                int16_t input_plain = c ? em_spu2_apply_gain(plain[side], state.avol[c][side]) : 0;
#ifdef EM_SPU2_STAGE_MUTANT_EXTERNAL_GAIN
                input = c ? effect[side] : 0;
                input_plain = c ? plain[side] : 0;
#endif
                dry_plain[side] = em_spu2_clamp(d +
                    (((state.mmix[c] >> external_dry_bit) & 1u) ? input_plain : 0));
                dry[side] = em_spu2_clamp(d +
                    (((state.mmix[c] >> external_dry_bit) & 1u) ? input : 0));
                wet[side] = em_spu2_clamp(w +
                    (((state.mmix[c] >> external_wet_bit) & 1u) ? input : 0));
            }
            reverb[c].write_enabled = (state.attributes[c] & 0x80u) != 0;
            memcpy(reverb[c].return_volume, state.evol[c], sizeof state.evol[c]);
            em_spu2_reverb_process(&reverb[c], wet, returning);
            for (unsigned side = 0; side < 2; ++side) {
                em_spu2_volume_write(&master[c][side], state.master[c][side]);
                int16_t gain = em_spu2_volume_step(&master[c][side]);
                plain[side] = em_spu2_apply_gain(dry_plain[side], gain);
                effect[side] = em_spu2_apply_gain(
                    em_spu2_clamp((int32_t)dry[side] + returning[side]), gain);
            }
        }
        memcpy(master_only + f * 2, plain, sizeof plain);
        memcpy(with_reverb + f * 2, effect, sizeof effect);
    }
    if (next == change_count) result = 0;
done:
    free(ram);
    return result;
}
