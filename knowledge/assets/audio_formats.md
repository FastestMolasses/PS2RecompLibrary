# PS2 audio as assets: ADPCM, banks, streams, export and lossless re-encode

Use this when you need to find and decode a PS2 game's sound effects, music and voice,
export them to WAV with the right pitch, map engine sound ids to samples, or put edited
audio back on the disc. Runtime mixing (SPU2 voices, envelopes, reverb, the IOP driver)
is in `knowledge/ps2/` (SPU2 doc); this doc stops at the data.

Tools: `tools/assets/audio_export.py`, `decode_sound.py`, `gen_sfx_registry.py`;
`tools/repack/audio.py`, `streams.py`, `stream_proof.py`.

## 1. The codec

*PS2 hardware fact (the SPU2's ADPCM, the same family as PS1 "VAG"; exercised by the
decoder/encoder round trips).*

- A frame is **16 bytes → 28 samples** of 16-bit mono PCM.
  Byte 0: high nibble = predictor (filter 0–4), low nibble = shift. Byte 1: flags.
  Bytes 2–15: 28 signed 4-bit residuals, low nibble first.
- Predictor coefficients (÷64): (0, 0), (60, 0), (115, −52), (98, −55), (122, −60).
  Sample = residual scaled by `1 << (12 − shift)` plus the prediction from the two
  previous **decoded** samples, clamped to 16 bits.
- Flag bits: 1 = last frame of the block (end), 2 = loop region / repeat, 4 = loop
  start. A looping sample marks its loop-start frame with 4 and its final frame with
  end + repeat; a one-shot ends with end only.
- A `VAGp` file adds a 48-byte header with **big-endian** fields (payload length,
  sample rate, name). Many games ship no header at all: bank bodies and streams are bare
  frames.
- The sample **rate is not in the frames**. For a bank sample it is the pitch the sound
  driver programs when a note is triggered; for a stream it is fixed by the stream
  player. The SPU2 pitch register is a fixed-point ratio to the 48,000 Hz output clock
  (0x1000 = 48,000 Hz).

## 2. What to look for on disc

| Kind | Typical storage | How to split it |
|---|---|---|
| Sound-effect banks | a header (programs, tone records, trigger scripts) plus a body of concatenated ADPCM blocks, uploaded to SPU RAM at load (Sony's HD/BD pairing is the standard shape; the first project's game used a custom single-file container with magic `SShd`) | by the tone records' start addresses; as a fallback, by end flags (a frame with flag bit 1 ends a block; one-frame blocks are terminators) |
| Music / voice streams | one large file of raw frames, sector-aligned cues, read by a streaming driver | by the engine's **cue table** (start sector, byte offset, byte length, loop flag), often in the executable |
| Movie audio | inside the MPEG program stream (`.PSS`) as a private stream | leave movies whole unless you build a remuxer |

**Unverified here:** standard Sony `.HD/.BD/.SQ` files, since the first game did not use
them; the bank concepts below (program → tone → sample address, ADSR, centre note) are
the same.

## 3. Streams

1. **Find the interleave by measurement.** A stereo stream alternates fixed-size blocks
   of left and right frames. For each candidate block size, de-interleave, decode, and
   compare the mean sample step across block boundaries with the step inside blocks.
   The right size gives a ratio near 1 (continuous audio); wrong sizes splice unrelated
   audio (*measured: 0.99 for the true 64-frame/1,024-byte block, 1.24–1.47 for the
   others; `audio_export.py detect-interleave`*). Mono streams are contiguous.
2. **Split on the engine's cue table, not on silence.** Silence splitting is a useful
   first listen but gives wrong boundaries and counts. *Extermination example:* silence
   gaps gave 55 music tracks and 116 voice clips; the cue tables in the boot ELF define
   67 music cues and 178 voice cues. Read the table from the user's ELF at run time and
   check its invariants (byte offset = sector × 2,048, rows contiguous, last row ends at
   the file length).
3. **Rate:** confirm against something external or against the driver. There: 48,000 Hz,
   from a soundtrack rip whose duration matched the frame count (frames ÷ duration ≈
   48,090 Hz); the value itself is not stored in the stream.
4. A cue id is the row index; row 0 was a null entry. Ids, row counts and loop flags are
   referenced by scripts, so an editor keeps them fixed.

## 4. Banks: get the structure from the driver

Do this: find the function that registers a bank (it compares the magic) and the
note-on path, and read which header fields they use. Do not scan the header for
"a sample rate"; there is none.

What the first project's bank turned out to be (*one game; the driver was Sony-library
style code in the SDK half of the ELF*):

- The "bank file" was a **container** of up to four banks with one shared sample image;
  per-bank header offsets were indirect; a field first read as "body offset" was the
  body **size**. That one misread mis-segmented every bank: the first export found 241
  unique sounds, the corrected one 533 samples behind 1,206 tones.
- Per sound id the engine resolves: sound record → bank handle → trigger script (tiny
  MIDI-like event list: note-on with note, velocity, program; standard end-of-track
  marker) → program → **tone record** (note range, centre note, fine tune, sample start
  in 8-byte units from the bank's SPU base, ADSR words, volume/pan, flags).
- Pitch is computed, in integer arithmetic, from (note − centre note), fine tune and
  pitch bend through a semitone ladder table, then rescaled 44,100/48,000 (a PS1-era
  note convention feeding the PS2's 48 kHz pitch register).

**Overturned claim — record it.** The first exporter derived each tone's playback rate
from a formula built by *reading* the ladder table and assuming a bend value. Its rates
were 1.531× too high (about 7.4 semitones) for every sound effect, and WAVs with that
rate in their header shipped to the port. The error was found only when the original
pitch routine was **executed** on the same inputs. Rules:

- Compute pitch by running (or exactly transcribing and testing against) the original
  integer routine, with the values the trigger path really stores.
- Export samples as decoded source PCM and carry the **integer pitch word** per event
  as the authoritative value; a WAV header rate is a preview convenience.
- Evidence of the fix: decomp `tools/audio_export.py` module docstring ("RETIRED").

## 5. Sound ids → samples

Gameplay code plays a sound by id. Build the whole chain as data, once:

`id → record table (global, or per-area through a remap) → registered bank → script →
events → tone → sample (+ pitch word, volume inputs, sequencer tick)`.

- Read every table from the user's ELF; resolve per-area variants (the same id maps to
  different banks per area); output one JSON sound map.
- The port's registry is generated from that map (`gen_sfx_registry.py` pattern), not
  written by hand.
- Tag each id group with **how it is known**: ROUTE (the original requested it on a
  recorded playthrough), CONST (a constant argument at a sound call in a function that
  runs), DATA (computed from data the level can present). A reachability scan over the
  code should fail when a reachable constant id is missing from the registry.
- Per-area registries go stale when the exporter changes; see
  [modding_pipeline.md](modding_pipeline.md) "freshness".

## 6. WAV export

- 16-bit PCM, mono per sample; stereo streams as two channels after de-interleave.
- Deduplicate samples by content hash across banks (many banks repeat a common set).
- Name files by bank/tone or by cue id, never by a guessed meaning.
- Keep loop points in a sidecar (`loops.json`: loop-start frame index, `null` for
  one-shot, `"end"` for a terminal-frame loop), since WAV has no portable loop field.

## 7. Re-encoding is lossy: keep the original frames

*Codec property + project convention (`tools/repack/audio.py`; proven on 41 containers /
116 banks / 2,318 samples: identical native bytes on an unchanged round trip).*

- Decoding then re-encoding ADPCM does **not** reproduce the original bytes: the
  original encoder's predictor/shift choices cannot be recovered from the PCM.
- So the packer compares each WAV's PCM with the decode of the original frames. Equal
  PCM → copy the original frames verbatim (flags and predictor choices included). A WAV
  header-only change does not trigger re-encoding.
- Only edited samples are encoded: per frame, try every predictor and shift, decode with
  feedback, keep the least squared error. Deterministic, so a mod pack is reproducible.
- Frame rounding: duration rounds up to 28 samples, zero-padded.
- Loops: the loop-start frame must not depend on history from before the loop (use
  predictor 0 there) so it stays valid after the loop wraps; the first frame of a
  re-encoded stream cue is reset the same way.
- Refuse what cannot be done safely: a sample that another tone enters in the middle
  (an interior alias with its own key) cannot be re-encoded independently; a one-frame
  looping sample is indistinguishable from a terminator.

## 8. Growing and shrinking

Bank samples (*one game's limits, the kind every game has*):

- Relocate everything that addresses the body: each tone's start (in both program
  tables there), both copies of the bank size, following bank bodies, container and
  image lengths. Unknown header bytes and terminal padding stay exact.
- Respect the **SPU RAM budget**: banks of a group are allocated consecutively with an
  alignment; a group may not run into the next group or into reverb work memory. The
  reverb reservation depends on the reverb mode a script can select, so measure the
  worst case by executing the original driver for every mode, and guard against that.
- Respect field widths (tone addresses in 8-byte units with 16 bits = 512 KB per bank).

Stream cues:

- Pad each cue to whole sectors; relocate every later cue; patch the cue rows in the
  freshly built ELF through the bundle mechanism
  ([archives_and_tables.md](archives_and_tables.md) section 6); update ISO and UDF
  extents ([disc_iso_udf.md](disc_iso_udf.md) section 5).
- **Check the player's timers.** *Extermination example:* for non-looping cues the
  original's duration estimate ends playback half a second early, so the encoder appends
  a silent guard (31 video ticks after rounding up, one of them for float truncation).
  Looping music bypasses that timer and gets only sector padding. Without the guard the
  end of an edited line is cut.
- An edit does not retime scripts or subtitles, and does not add cue ids.

## 9. Proving playback, not just bytes

"The WAV round-trips" is not "the game plays it". The proof used
(`stream_proof.py`, read-only over captured state, two captures a few frames apart):

- the engine-side cue is active;
- the driver's voice is active with non-zero pitch and volume;
- its current play address **advances** between the captures;
- a complete half of the driver's stream buffer equals the edited stream's bytes
  (allowing only the flag bytes the driver itself rewrites at buffer boundaries);
- stereo needs both voices.

That proves the original driver is playing the new sectors. It does not compare an
output waveform; say so.

## 10. Movies

Not implemented in the first project (movies were preserved whole). A re-encoder would
need: an MPEG-2 elementary stream the console's decoder library accepts (profile/level,
size, frame rate, GOP and buffer bounds), the PSS private audio stream framing, a muxer
that rebuilds pack/system/PES headers and SCR/PTS/DTS timing and sector packing, and
agreement with the movie reader's buffering and skip logic. **Unverified.** A
packet-preserving remuxer for a port (same packets, new container) is a much smaller
job and is not evidence that re-encoded video would play on a PS2.

## Sources

- decomp `docs/FINDINGS.md`: "Audio — VAG ADPCM" (inventory, interleave table, sample
  rate, "SFX pitch system", "SShd bank format — SOLVED via the loader/trigger decomp"),
  "Music cue table — SOLVED", "GAMEPLAY SOUND IDS PINNED LIVE"
- decomp `tools/audio_export.py` (module docstring incl. the RETIRED rate note),
  `decode_sound.py`, `gen_sfx_registry.py`
- decomp `docs/REPACK.md`: "Audio", "Music, dialogue and movies", "Movie re-encoding
  requirements (design only)", "Cold gameplay, model and stream proof"
- decomp `tools/repack/audio.py`, `streams.py`, `stream_proof.py`, `test_audio.py`,
  `test_streams.py`
