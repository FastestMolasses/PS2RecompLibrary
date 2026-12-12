/*
 * Origin: extermination-port/src/game/em_spu2_dsp.c @ 61ae64aa
 * Status: generic
 * Adapt:  fix the include paths ("game/em_spu2_dsp.h", "game/em_spu2_gauss.h"). The Gaussian table lives in em_spu2_gauss.h (the public PSX-SPX table, not game data).
 */
#include "game/em_spu2_dsp.h"
#include "game/em_spu2_gauss.h"



int16_t em_spu2_clamp(int32_t value)
{
    return (int16_t)(value < -32768 ? -32768 : value > 32767 ? 32767 : value);
}

int16_t em_spu2_gauss_coefficient(unsigned index)
{
    return index < 512 ? em_spu2_gauss_table[index] : 0;
}

int16_t em_spu2_gaussian(const int16_t history[4], uint16_t fraction)
{
    unsigned index = (fraction >> 4) & 255;
#ifdef EM_SPU2_MUTATE_GAUSSIAN
    index = 255 - index; /* Test-only deliberate fractional-phase error. */
#endif
    return em_spu2_interp4_index(history, index);
}

int16_t em_spu2_apply_gain(int16_t sample, int16_t gain)
{
    return em_spu2_q15(sample, gain);
}

int16_t em_spu2_fixed_volume(uint16_t word)
{
    int32_t value = word & 0x7FFF;
#ifndef EM_SPU2_MUTATE_VOLUME
    if (value & 0x4000) value -= 0x8000;
#endif
    return em_spu2_clamp(value * 2);
}

/* Current public documentation specifies a counter accumulator, including
 * the all-ones rate freeze and the minimum increment above shift 26.
 * Earlier documentation's unbounded sample-wait formula is insufficient.
 * The phase-negative cases implement the published equations; they still
 * require an SPU2 capture before being called SPU2-verified behavior. */
static int envelope_clock(int32_t *level, uint32_t *counter, unsigned shift,
                          unsigned step_index, int decreasing,
                          int exponential, int negative, int frozen)
{
    if (frozen) return 0;
    int32_t step = 7 - (int32_t)step_index;
    if (decreasing != negative) step = -step - 1;
    if (shift < 11) step *= (int32_t)(1u << (11 - shift));
    uint32_t increment = shift > 11 ? 0x8000u >> (shift - 11) : 0x8000u;
#ifndef EM_SPU2_MUTATE_ADSR
    if (exponential && !decreasing && *level > 0x6000) {
        if (shift < 10) step /= 4;
        else if (shift == 10) { step /= 2; increment /= 2; }
        else increment /= 4;
    } else if (exponential && decreasing) {
        step = em_spu2_floor_q15((int64_t)step * *level);
    }
#else
    (void)exponential; /* Test-only removal of exponential rate scaling. */
#endif
    if (!increment) increment = 1;
    *counter += increment;
    if (*counter < 0x8000) return 0;
    *counter &= 0x7FFF;
    int32_t next = *level + step;
    if (!decreasing) next = em_spu2_clamp(next);
    else if (negative) next = next > 0 ? 0 : next < -32768 ? -32768 : next;
    else if (next < 0) next = 0;
    *level = next;
    return 1;
}

void em_spu2_adsr_key_on(EmSpu2Adsr *adsr, uint16_t adsr1, uint16_t adsr2)
{
    *adsr = (EmSpu2Adsr){ .adsr1 = adsr1, .adsr2 = adsr2,
                        .phase = EM_SPU2_ADSR_ATTACK };
}

void em_spu2_adsr_key_off(EmSpu2Adsr *adsr)
{
    if (adsr->phase != EM_SPU2_ADSR_OFF) {
        adsr->phase = EM_SPU2_ADSR_RELEASE;
        adsr->counter = 0;
    }
}

void em_spu2_adsr_step(EmSpu2Adsr *adsr)
{
    unsigned rate, shift, step = 0;
    int decrease = 0, exponential = 0, frozen = 0;
    switch (adsr->phase) {
    case EM_SPU2_ADSR_ATTACK:
        rate = (adsr->adsr1 >> 8) & 127;
        shift = rate >> 2;
        step = rate & 3;
        exponential = (adsr->adsr1 >> 15) & 1;
        frozen = rate == 127;
        break;
    case EM_SPU2_ADSR_DECAY:
        if (adsr->level <= ((adsr->adsr1 & 15) + 1) * 0x800) {
            adsr->phase = EM_SPU2_ADSR_SUSTAIN;
            adsr->counter = 0;
            return;
        }
        shift = (adsr->adsr1 >> 4) & 15;
        decrease = exponential = 1;
        break;
    case EM_SPU2_ADSR_SUSTAIN:
        rate = (adsr->adsr2 >> 6) & 127;
        shift = rate >> 2;
        step = rate & 3;
        decrease = (adsr->adsr2 >> 14) & 1;
        exponential = (adsr->adsr2 >> 15) & 1;
        frozen = rate == 127;
        break;
    case EM_SPU2_ADSR_RELEASE:
        shift = adsr->adsr2 & 31;
        decrease = 1;
        exponential = (adsr->adsr2 >> 5) & 1;
        frozen = shift == 31;
        break;
    default:
        return;
    }
    if (!envelope_clock(&adsr->level, &adsr->counter, shift, step,
                        decrease, exponential, 0, frozen)) return;
    int phase = adsr->phase;
    if (phase == EM_SPU2_ADSR_ATTACK && adsr->level >= 32767)
        adsr->phase = EM_SPU2_ADSR_DECAY;
    else if (phase == EM_SPU2_ADSR_DECAY &&
             adsr->level <= ((adsr->adsr1 & 15) + 1) * 0x800)
        adsr->phase = EM_SPU2_ADSR_SUSTAIN;
    else if (phase == EM_SPU2_ADSR_RELEASE && adsr->level <= 0)
        adsr->phase = EM_SPU2_ADSR_OFF;
    if (phase != adsr->phase) adsr->counter = 0;
}

void em_spu2_volume_write(EmSpu2Volume *volume, uint16_t control)
{
    volume->control = control;
}

int16_t em_spu2_volume_step(EmSpu2Volume *volume)
{
    uint16_t control = volume->control;
    if (!(control & 0x8000)) {
        volume->level = em_spu2_fixed_volume(control);
        volume->counter = 0;
    } else {
        unsigned rate = control & 127;
        envelope_clock(&volume->level, &volume->counter, rate >> 2, rate & 3,
                       (control >> 13) & 1, (control >> 14) & 1,
                       (control >> 12) & 1, rate == 127);
    }
    return em_spu2_clamp(volume->level);
}
