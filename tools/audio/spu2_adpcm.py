# Origin: extermination-port/tools/spu2_adpcm.py @ 61ae64aa
# Status: generic
# Adapt: nothing. Drop-in decode_adpcm for exporters; the prediction ROUNDS (see docstring), unlike the truncating decoders in tools/assets/decode_sound.py and audio_export.py (not yet updated, see tools/audio/README.md).
"""SPU2 ADPCM decoder for Python exporters (the port's native builder
mirrors it in C).

Same interface as tools/assets/audio_export.py decode_adpcm, with the
prediction ROUNDED: (s1 * f0 + s2 * f1 + 32) >> 6, as measured against the
emulator fork's audio tap over an isolated original voice (the source port's SPU2_OUTPUT.md "Voice
path", make test-spu2-voice). Until 2026-12-07 the port used the decomp's
truncating decoder, and every decoded sample could differ from the original's
by a few LSB. Filters above 4 decode as 0 and shifts above 12 as 12 (not
measured; the decomp decoder's rule).
"""
import struct

FRAME = 16
SAMPLES_PER_FRAME = 28
COEFS = ((0, 0), (60, 0), (115, -52), (98, -55), (122, -60))   # PSX-SPX, public


def decode_adpcm(data, start_frame=0, n_frames=None):
    """Decode SPU2 ADPCM frames to little-endian mono PCM16 bytes."""
    if n_frames is None:
        n_frames = len(data) // FRAME - start_frame
    hist1 = hist2 = 0
    out = bytearray(n_frames * SAMPLES_PER_FRAME * 2)
    w = 0
    for f in range(start_frame, start_frame + n_frames):
        p = f * FRAME
        shift, pred = data[p] & 0xF, data[p] >> 4
        if pred > 4:
            pred = 0
        if shift > 12:
            shift = 12
        c1, c2 = COEFS[pred]
        for i in range(SAMPLES_PER_FRAME):
            byte = data[p + 2 + (i >> 1)]
            nib = byte & 0xF if (i & 1) == 0 else byte >> 4
            if nib > 7:
                nib -= 16
            s = (nib << (12 - shift)) + ((hist1 * c1 + hist2 * c2 + 32) >> 6)
            s = -32768 if s < -32768 else (32767 if s > 32767 else s)
            hist2, hist1 = hist1, s
            struct.pack_into("<h", out, w, s)
            w += 2
    return bytes(out)
