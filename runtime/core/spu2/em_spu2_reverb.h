/*
 * Origin: extermination-port/src/game/em_spu2_reverb.h @ 61ae64aa
 * Status: generic
 * Adapt:  nothing; the caller supplies every effect parameter and the effect RAM. Filters and phase measured against the original SPU2 for effect mode 4; other modes unmeasured.
 */
#ifndef EM_SPU2_REVERB_H
#define EM_SPU2_REVERB_H

#include <stdint.h>

/*
 * Public-algorithm reverb model, matched to the original on the fork for the
 * game's mode 4 (docs/SPU2_OUTPUT.md "Step 3"): from one read of core 0's
 * effect memory with an isolated voice's wet send, the memory equals the
 * original's word for word at 207 later reads and the return (EVOL 0x5998)
 * plus the dry voices equals the audio tap on every sample over 165,768 frames
 * (make test-spu2-effect-output; levels up to ~5,000, no saturation reached);
 * over AREA18 gameplay core 1's memory and output equal the fork's as well
 * (make test-spu2-core-gameplay, "Step 4"), which settled the all-pass
 * pass-through and the upsampler's 16-bit doubled centre tap.
 * Both resampling filters round each tap's product half up.
 * Source: https://psx-spx.consoledev.net/soundprocessingunitspu/
 * ("SPU Reverb Formula", "Reverb Buffer Resampling").
 *
 * The caller supplies the game's settings. No game preset is hardcoded.
 * Addresses below are NORMALIZED signed-16 sample offsets, not MMIO words:
 * PS1 eight-byte address units must be multiplied by four before use.
 * SPU2 register decoding belongs at the configuration boundary.
 * Both cores may share one RAM array but have independent effect regions.
 */
typedef struct {
    int32_t apf_delay[2];
    int32_t same_write[2], same_read[2];
    int32_t diff_write[2], diff_read[2];
    int32_t comb_read[2][4];
    int32_t apf_write[2][2]; /* [channel][stage] */
    int16_t input_volume[2];
    int16_t iir_volume, wall_volume;
    int16_t comb_volume[4], apf_volume[2];
} EmSpu2ReverbParams;

enum { EM_SPU2_REVERB_FIR_TAPS = 39 };

typedef struct {
    int16_t *ram;
    uint32_t ram_samples;
    uint32_t start, end, cursor; /* inclusive bounds, absolute sample indices */
    EmSpu2ReverbParams params;
    int16_t return_volume[2];   /* EVOLL/EVOLR: signed Q15, not voice Q14 */
    int write_enabled;
    unsigned channel;          /* next half-rate channel: left, then right */
    unsigned history_pos;
    int16_t input_history[2][EM_SPU2_REVERB_FIR_TAPS];
    int16_t output_history[2][EM_SPU2_REVERB_FIR_TAPS];
} EmSpu2Reverb;

/* Initializes state without clearing caller-owned RAM. Returns 0 on success,
 * -1 for NULL RAM or an invalid inclusive region. */
int em_spu2_reverb_init(EmSpu2Reverb *r, int16_t *ram, uint32_t ram_samples,
                        uint32_t start, uint32_t end);

/* Set effect-area bounds and reset its cursor without clearing its memory,
 * parameters, or FIR histories. Returns -1 and changes nothing if invalid. */
int em_spu2_reverb_area(EmSpu2Reverb *r, uint32_t start, uint32_t end);

/* Resolve a relative signed-sample offset inside the inclusive effect area. */
uint32_t em_spu2_reverb_address(const EmSpu2Reverb *r, int64_t offset);

/* One algebraic 24 kHz stereo tick, without resampling or return volumes.
 * Useful for hand-computed algorithm tests. Do not interleave with process().
 * Writes are gated; existing effect RAM can still be heard when disabled.
 * The documented PS1 vIIR=-32768 sign quirk is retained. Its SPU2 applicability,
 * intermediate saturation/rounding, and bus-cycle phase need measurement. */
void em_spu2_reverb_step(EmSpu2Reverb *r, const int16_t input[2],
                         int16_t output[2]);

/* One 48 kHz stereo frame: 39-tap downsample/upsample, alternating channel
 * calculation, signed effect-return volumes. Input is the saturated wet bus;
 * output is the wet return only (caller adds dry and applies core volumes).
 * In the original the return of the call fed wet sample n is mixed with dry
 * sample n + 1 (one sample later; make test-spu2-effect-output). */
void em_spu2_reverb_process(EmSpu2Reverb *r, const int16_t input[2],
                            int16_t output[2]);
/* The same frame split at EVOL: the upsampled return before the return volume, and the
 * return volume applied (a floored Q15 product, saturated). The core stage applies EVOL when it
 * mixes the return, one sample after the frame that made it, so an EVOL write takes effect from
 * the sample it lands in (docs/SPU2_OUTPUT.md "Register writes at their sample"). */
void em_spu2_reverb_process_unscaled(EmSpu2Reverb *r, const int16_t input[2],
                                     int16_t upsampled[2]);
int16_t em_spu2_reverb_return(const EmSpu2Reverb *r, unsigned side, int16_t upsampled);

#endif
