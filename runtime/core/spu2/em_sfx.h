/*
 * Origin: extermination-port/src/game/em_sfx.h @ 61ae64aa
 * Status: reference
 * Adapt:  Extermination's sound service: ids, positional solver and loop services are the game's. Reusable: the field clock, the EE queue -> IOP ring exchange, the status reply, the lock-free ring to the audio thread.
 */
/* em_sfx.h — one-shot sound effects mixed over the BGM stream: the native
 * mirror of the engine's SShd bank trigger path (FINDINGS.md "Audio — VAG
 * ADPCM" / "SShd bank format", 2026-06-10).
 *
 * Engine model being mirrored:
 *   - The PS2 triggers an SFX by SOUND ID through the bank's trigger-script
 *     table (A0 event scripts; func_001152D8 status 0xA0 ->
 *     func_00115850 voice setup). Gameplay code asks for ids — 0x162 weapon
 *     draw, 0x163 holster/reload-start, 0x164/0x165 fire, 0x168 reload mag
 *     action, 0x169 dry click, the footstep surface + gear layers,
 *     0x7D8 the canonical hurt-helper death (func_00153B50) — and the
 *     sequencer mixes the voices over the streamed BGM on the SPU2.
 *   - Natively the id -> script resolution is the EMSR registry
 *     assets/sfx/sfx_registry.emsr (tools/export_sfx_registry.py, from the
 *     user's own disc data): each trigger script decoded into timed
 *     operations (A0 key-on / key-off, B0 41 portamento, FF 2F end). The
 *     translated sound driver (em_sfx_bank.h, docs/SFX_SEQUENCER.md) runs
 *     them per sequencer tick exactly as 001152D8 does: 00119EA0 tracks,
 *     00117428 voice allocation, 001176E0 key-off, 00118078/00116598
 *     portamento and re-sends, 00118EC0 reaping, with the ORIGINAL SPU
 *     pitch, Q14 volume and ADSR words (docs/SFX_PITCH.md; WP-14,
 *     H19/AM-01/AM-02/AM-03/AM-18/AM-26/AM-27).
 *   - Entries are scoped: (-1,-1) for group-1 global records, else the
 *     (area, sub) the id was resolved for. em_sfx_set_area selects the
 *     scope; an area-dependent id with no scope bound is silent and
 *     counted (em_sfx_unscoped_cues), never guessed from another area.
 *     Ids whose scripts need unreproduced driver features (other
 *     controllers, noise, modulation, volume sweeps) are UNSUPPORTED:
 *     silent, counted, reported once. The current export has none.
 *   - The AREA11 panel cue 0x3EF is the registry's (11,0) entry like any
 *     other id: the original plays it on a driver track and voice (the
 *     decomp's audio capture panel_power, chain step AUDIO), so the old
 *     separate EMSF panel bank and its slot pool are retired.
 *   - Native boundaries: linear interpolation (not SPU2 Gaussian), no
 *     reverb, the SPU2 ADSR is a documented-semantics model (checked only
 *     against PCSX2 ENVX feedback), sequencer ticks at the NTSC field
 *     rate.
 *
 * POSITIONAL AUDIO — the engine's play_sound and its 3-D volume/pan
 * solver. Re-verified 2026-07-31 against the BYTE-MATCHED decomp
 * src/func_001FBD50.c and src/func_001FBF50.c (both compile to the
 * original machine code; every constant below is quoted from them):
 *
 *   play_sound(obj, id, flat2d, float radius) = func_001FBD50, which
 *   calls func_001FBF50(obj, &gainA, &gainB, flat2d, radius, 4096.0f)
 *   — the 4096.0f is the volume scale, hence 1.0 = 0x1000 below. The
 *   pair is computed ONCE at trigger time (no per-frame re-pan) and
 *   submitted as func_001FB9F0(id, 0x1000, gainA, gainB). Downstream
 *   chain, all re-read this audit: func_001FB9F0 -> func_0011A218(voice,
 *   gainA, gainB) (BYTE-MATCHED) stores them at track +0x48/+0x4C only
 *   when BOTH lie in [-0x1000, 0x1000] (otherwise the 00119EA0 defaults
 *   0x1000/0x1000 stay); func_001179E0 then forms the two
 *   output volumes as (t * (panLUT >> 8) * ch[+0x48]) >> 19 and
 *   (t * (panLUT & 0xFF) * ch[+0x4C]) >> 19, where panLUT = voice +0x32
 *   = D_00242630[tone_pan >> 2] (00115850 via 00117BA0(4,0); the
 *   (short) result is then halved into the SPU word, see
 *   em_sfx_volume_words). So +0x48 pairs with the
 *   pan-LUT HIGH byte and +0x4C with the LOW byte; with the LUT's
 *   pan-0 entry (0x80,0x00) that pins gainA = LEFT. Decoded math,
 *   normalized to 1.0 = 0x1000:
 *
 *     DISTANCE (listener = D_00810360, the player record's +0xB0: the
 *     bone-1 hip between two player stages; em_sfx_bind_distance_listener):
 *       d = |src - player|            (full 3-D Euclidean; the flat2d
 *                                      flag zeroes Y of both:
 *                                      em_sfx_play_at_mode_track)
 *       d >= radius -> INAUDIBLE: the engine does not submit at all
 *                      (play_sound returns -1)
 *       vol = sin(pi/2 * (radius - d)/radius)     quarter-sine ease:
 *             full at d=0, ~linear fade near the rim, 0 at d=radius.
 *             (func_001FBF50 writes 4096.0f * func_0011E2A8(1.5707964f
 *             * ((radius - d)/radius)); func_0011E2A8 disassembles as
 *             the fdlibm sinf — rem_pio2 quadrant 0/1/2/3 dispatching
 *             to +kernel_sin/+kernel_cos/-kernel_sin/-kernel_cos with
 *             the |x| < pi/4 kernel_sin fast path.)
 *       radius is a per-call-site constant: 300.0 at 281 of ~320
 *       constant sites incl. every id translated below (others:
 *       450/500/800/1000 — none translated yet). The earlier
 *       "vol 150/300" reading was the radius misread: the draw-sound
 *       site func_0016F530 also passes 300.0.
 *
 *     PAN (listener = the CAMERA: eye D_008105D0 + yaw D_0081027C =
 *     cam+0x9C; XZ plane only):
 *       delta = wrap_pi(atan2(src.x - eye.x, src.z - eye.z) - cam_yaw)
 *       c     = cos(delta)            (engine: dot of the yaw-rotated
 *                                      (0,0,1) with the normalized XZ
 *                                      eye->src vector — identical)
 *       k     = min(d / 18, 1)        d = the PLAYER distance above —
 *                                      pan ramps in over the first 18 u
 *                                      (player-attached sounds: k = 0)
 *       t     = c^5 * k + sign * (1 - k),   sign = +-1 from c^5 * k
 *       near channel (delta >= 0 -> LEFT) = vol
 *       far  channel                      = vol * t
 *     t = +1 ahead (center), 0 at 90 deg far side (full pan), -1
 *     behind: the far channel is PHASE-INVERTED at full amplitude (SPU2
 *     negative volume) — the engine's pseudo-surround rear cue. The
 *     port mixer carries signed float gains, so the inversion survives
 *     verbatim. The engine quantizes to ints 0..4096 (float_to_int);
 *     the port keeps floats (sub-1/4096 difference only). The engine's
 *     mono output (D_0028215B == 1, the options' sound row committed by
 *     001FB100) gives both channels vol (001FBF50's mono arm; the reader
 *     em_sfx_bind_output_mode binds).
 *
 *   em_sfx_play(id) (no position) submits requests 0x1000/0x1000 —
 *   exactly the engine's non-positional submit func_001FB9F0(id, 0x1000,
 *   0x1000, 0x1000) — the water/footing one-shots use this form
 *   verbatim: FINDINGS "FOOTSTEP SURFACE TABLE" pins func_00187DE0 as
 *   func_001FB9F0(0xCA shallow / 0xDB deep, 0x1000 x3) and func_00187EA0
 *   as func_001FB9F0(0xA8, 0x1000 x3) — AND it is the exact limit of
 *   play_sound at the player (d=0 -> vol=1, k=0 -> t=+1, since
 *   func_001FBF50 takes the `k >= 0` branch at k == 0.0f and adds
 *   (1 - w) = 1):
 *   player-attached sounds (footsteps, weapon handling, shots, casing,
 *   hurt/death voice) are center/full BY THE ENGINE MATH, so their
 *   call sites stay on em_sfx_play.
 *   em_sfx_play_at (positional) instead submits float_to_int(4096 *
 *   gain) per channel (001FBF50 -> 001281C0, truncation toward zero).
 *
 * VOICE ALLOCATION (WP-14, AM-18): the port-policy "oldest voice steal"
 * is retired. Key-ons allocate through the translated 00117428 exactly as
 * shipped: same-tone retrigger pass (tone byte 0 != 0), round-robin free
 * pass from the shared cursor D_0027F740+0x30, and a pass-3 steal whose
 * minimum trackers start at -1 with signed compares, so only a released
 * kind-1 (note) voice is ever taken: SFX voices are never stolen and a
 * key-on with all 44 non-stream voices busy is dropped (counted in
 * em_sfx_voice_refusals). A 49th concurrent track is refused by 00119EA0
 * (em_sfx_drops). Both refusals are verified against original execution
 * (tools/test_area11_sfx_reference.py "exhaustion"). em_sfx_steals() is
 * therefore always 0.
 *
 * DEVICE OWNERSHIP: em_bgm owns the single em_audio device (em_audio.h pull
 * model). em_sfx NEVER opens a device — em_bgm's render callback calls
 * em_sfx_mix() to sum the SFX output into the same buffer, and
 * em_sfx_play() asks em_bgm to bring the shared device up (at 48 kHz) if
 * music has not already done so.
 *
 * THREADING (chain step AUDIO, 2026-10-08): the game thread owns the whole
 * driver, as the EE does. The game's calls act on it at once; em_sfx_field
 * runs the sequencer tick once per field (the vblank's wake of the sound
 * thread 001FB0C0) and then renders the field's 48 kHz samples into a
 * lock-free ring; the audio thread only drains that ring (em_sfx_mix), as
 * it drains the IOP stream backend's. The device must run at 48 kHz (any
 * other rate is counted and mixes nothing, like the streams). So every
 * track, voice record and the reaper's feedback follow the game's field
 * count, never host time.
 *
 * Call ordering (game thread): em_sfx_init() at boot (after the manifest,
 * before plays), em_sfx_play() during gameplay, em_sfx_field() once per
 * field, em_sfx_shutdown() AFTER em_bgm_shutdown() (which tears down the
 * device and guarantees the callback can no longer fire).
 */
#ifndef EM_SFX_H
#define EM_SFX_H

#include <stddef.h>
#include <stdint.h>

#include "game/em_sfx_bank.h"

#ifdef __cplusplus
extern "C" {
#endif

/* --- Engine sound ids (FINDINGS.md "WEAPON SYSTEM" section 8 sound list;
 *     "ENEMY AI" damage-pipeline consumption; reload + footsteps live-pinned
 *     2026-06-10 s29, "GAMEPLAY SOUND IDS PINNED LIVE") ------------------- */
#define EM_SFX_WPN_DRAW     0x162u  /* major-0 ENTER (func_0016F530;
                                     * play_sound radius 300 like the rest
                                     * — the old "vol 150" was a misread) */
#define EM_SFX_WPN_HANDLE   0x163u  /* SHARED weapon-handling foley (s29):
                                     * state 0x65 HOLSTER entry AND the
                                     * RELOAD START — not holster-specific    */
#define EM_SFX_WPN_FIRE     0x164u  /* per-shot block (anims 0x31/0x34)       */
#define EM_SFX_WPN_FIRE_ALT 0x165u  /* per-shot block (anims 0x32/0x35) —
                                     * stance-keyed; not selected natively
                                     * until the stance pairs are translated  */
#define EM_SFX_WPN_MAG      0x168u  /* RELOAD MAG ACTION, ~0.5 s into the
                                     * 0x33 reload anim (s29 live capture;
                                     * snd_0351, 39006 Hz, global bank)       */
#define EM_SFX_WPN_DRY      0x169u  /* empty mag + empty reserve click        */
/* FIRE-CHAIN TAIL (live-pinned s29, FINDINGS "GAMEPLAY SOUND IDS PINNED
 * LIVE"): each shot is followed by the wall impact/ricochet ~2 frames
 * after the fire sound (office wall hit) and the shell casing hitting
 * the floor ~0.7 s after the shot. (The originals play both since
 * 2026-10-02: the marker 0018ABA0's ricochet, the casing's 001F02C0;
 * AIM_FIRE.md.)
 * SURFACE-VARIANT FLAG: the soundmap's 0x188/0x18A/0x18B neighbors
 * (snd_0423/0422/0420 — consecutive tones 26..29 of the same program)
 * look like the per-surface impact family the engine's surface-keyed
 * impact resolver would pick from (the hit record's +0x1A attr — the
 * same byte FINDINGS "FOOTSTEP SURFACE TABLE" shows func_00175900
 * copying into actor +0x23A, where attrs 0x5A/0x5B/0x5C DO key decoded
 * one-shots: 0x86 splash, 0xCA/0xDB water entry, 0xA8). Re-checked
 * 2026-07-31: still true that NO surface -> IMPACT sound-id mapping is
 * pinned — 0x188/0x18A/0x18B appear nowhere in FINDINGS beyond this
 * conjecture, and 0x189 itself is only a live observation
 * (FINDINGS "0x189 impact/ricochet ~2 frames later (office wall hit)"),
 * not a decoded selection. The port plays 0x189 for every wall,
 * flagged. */
#define EM_SFX_WPN_IMPACT   0x189u  /* bullet WALL impact/ricochet, fire
                                     * +2 frames (s29 live; snd_0421)         */
#define EM_SFX_WPN_CASING   0x16Au  /* shell casing floor bounce, ~0.7 s
                                     * (42 ticks) after each shot (s29
                                     * live; 2-event, snd_0347 — em_sfx
                                     * plays the first event until the
                                     * multi-event trigger scripts land)      */
/* KNIFE / MELEE (s36 decode; 001735C0 / 00173E60, AIM_FIRE.md): the swing/
 * impact sounds fire at each attack's impact gate, vol 300, hit or
 * whiff (func_001735C0 / func_00173E60; the heavy stab reuses 0x17F).
 * 0x179 is the armed-stance SQUARE sub-weapon toggle-ON sound
 * (func_0017A970 attachment-0 arm — the s29 "unidentified action"). */
#define EM_SFX_MELEE_HIT1   0x17Du  /* light combo hit 1 (damage 3)           */
#define EM_SFX_MELEE_HIT2   0x17Eu  /* light combo hit 2 (damage 3)           */
#define EM_SFX_MELEE_HIT3   0x17Fu  /* light hit 3 (damage 5) AND the
                                     * heavy stab (damage 15) — shared id     */
#define EM_SFX_SUB_TOGGLE   0x179u  /* D_00810D3C toggle-ON (SQUARE while
                                     * armed, attachment 0; snd_0436)         */
#define EM_SFX_ENEMY_DEATH  0x7D8u  /* canonical hurt-helper death
                                     * (func_00153B50 HP<=0; the crawler's
                                     * own gore set — burst 0x434 etc. — is
                                     * not pinned per-state yet)              */

/* FOOTSTEPS (s37 static decode — decomp FINDINGS.md "FOOTSTEP SURFACE
 * TABLE"; replaces the s29 fixed-pair reading): each step submits TWO
 * ids back-to-back, both with an independent random variant —
 *
 *   surface_id = BLOCK(attr) + GAIT_SUB(gait) + rand5()
 *   gear_id    = EM_SFX_STEP_GEAR_BASE       + rand5()
 *
 * There is NO id table in the engine: the mapping is compiled-in
 * immediates in the func_00182430 mapper (the per-material 17-id BLOCK
 * bases are em_player_floor.c em_player_step_sound_base; attr 0/unmapped -> 0x10, the
 * office floor), GAIT_SUB is gait 3 -> +0xA, gait 2 -> +5, else +0,
 * and rand5 = (rand() & 7) with 5..7 folded to 0..2. The s29 "floor A
 * 0x15/0x16 vs floor B 0x1A/0x1B pairs, alternating L/R" were the SAME
 * material at walk vs run gait with the rand bias toward 0..2; neither
 * layer alternates. The office registry ships the full variant sets
 * 0x15..0x19 (walk), 0x1A..0x1E (run), 0x138..0x13C (gear). */
#define EM_SFX_STEP_GEAR_BASE 0x138u  /* gear/cloth foley (snd_0311/0308/
                                       * 0309/0310/0306 = base + 0..4)  */

/* LOCKED DOOR — re-verified 2026-07-31 against FINDINGS "DOOR SCRIPTS
 * DECODED": the locked-try script is D_0024DEC0 (queued by
 * func_001BBE40 mode 1) and its itemization lists literally
 * "@24DD80 op17 sub0  positional sound id 0x3F2 (locked rattle)", with
 * the preceding wait putting it at the 60-frame mark where the
 * lock-fixture jiggle peaks (FINDINGS: "rot-from-rest peaks 24.0 deg
 * around f60-110 ... times the script's 60-frame wait -> 0x3F2 rattle
 * SFX"). snd_0533 in every exported area's bank (gen_sfx_registry).
 * NOTE this is an op-0x17 POSITIONAL record — em_door should be feeding
 * em_sfx_play_at at the door, not em_sfx_play (em_door is not this
 * file's to change; flagged for the em_door pass).
 * The locked "VO" that follows is a TEXT-ONLY radio message: FINDINGS
 * "Every locked-door line record's voice_cue is -1 ... the locked 'VO'
 * plays NO audio — it is a ... RADIO SUBTITLE" — no id to define;
 * em_door plays the optional scene.txt `lockedvo` registry id if one
 * ever resolves (none do). */
#define EM_SFX_DOOR_RATTLE  0x3F2u  /* locked-door handle rattle */

/* --- PLACEHOLDER ids (flagged — NOT engine-documented; chosen far above
 *     the observed bank id range so they can never collide).
 *     DOOR ids: the REAL door sounds are decoded — re-verified
 *     2026-07-31 against FINDINGS "Door sounds — D_0024DB80": a
 *     [front, back] halfword PAIR table indexed by the door LINK
 *     halfword's HIGH byte (link +0x56 >> 8), family ids 0x3FB..0x40E,
 *     patched into the op-0x0B sub-6 record by func_001BBD60 (the
 *     direct variant func_001BBD20 tail-jumps play_sound at radius
 *     300). The dumped table's selector 2 is [0x3FD, 0x3FE] and both
 *     OFFICE door placements carry link 0x0200/0x0280 -> selector 2 ->
 *     0x3FD front / 0x3FE back, exactly as stated. em_door consumes the pair through the
 *     optional scene.txt "doorsfx <front> <back>" line (em_door.h,
 *     generated by the decomp repo's tools/gen_sfx_registry.py); the
 *     two defines below remain only as the LEGACY fallback when that
 *     line is absent (silent no-ops unless mapped in the registry).
 *     (The old 0xF002 reload placeholder is GONE: s29 pinned the real
 *     reload pair — start 0x163 + mag action 0x168 — which the original
 *     reload plays.) ------------------------------------------- */
#define EM_SFX_DOOR_OPEN    0xF000u /* LEGACY fallback — real id = the
                                     * doorsfx pair, played per side      */
#define EM_SFX_DOOR_CLOSE   0xF001u /* LEGACY fallback — the engine's open
                                     * script has NO close sound record   */

/* Load the EMSR registry (missing or invalid: unavailable as a whole,
 * reported). Returns the audible registry entries. Game thread; a later
 * call (every area load makes one) keeps the loaded registry and the
 * driver's state, as the original's driver lives across area loads. */
int em_sfx_init(void);

/* Select the original (area, sub) scope after loading its scene (the
 * D_00810700/701 pair 001FB9F0 reads); (-1,-1) clears. Returns one.
 * Already-playing voices retain immutable data through completion. */
int em_sfx_set_area(int area, int sub);
/* The bank 001FEF70's load put in group 3 (module 0x32 + index, 0..3): the
 * attached weapon's cues 0x5DC..0x5E1 resolve in its registry scope, area 32 +
 * index (absent in every area's own scope, whose slot holds no bank). */
void em_sfx_set_attachment(int index);

/* D_00281D50, the bank handles 001FB9F0 reads ([group * 20 + bank], 120
 * words): em_stream_live binds the sound bank's table. A start with no
 * table bound (or a record outside it) latches a fault: em_sfx_field then
 * returns -1 and the frame loop stops. */
void em_sfx_bind_bank_handles(const int32_t *(*reader)(void));
/* D_002819C0 (the bank handles' pending volumes, 001199F0's), which the
 * tick's 00116DB8 consumes (em_sfx_bank.c bank_volume); em_stream_live binds
 * the sound bank library's storage. Unbound: nothing is pending. */
void em_sfx_bind_bank_volumes(uint8_t *(*reader)(void));

/* One NTSC field at the vblank: 001152B0's 001152D8 tick (the reaper over
 * D_002817C0, the previous exchange's reply; the tracks' operations, the
 * voice re-sends, the flush), the exchange (the tick's commands and those
 * the calls since the last one queued go to the IOP driver's ring; the
 * reply is the status its last tick wrote), then the field's 800 or 801
 * samples at 48 kHz into the mixer ring, the commands reaching the SPU2
 * model at the IOP driver's ticks, each of which snapshots every voice's
 * ENVX. The ticks are the IOP driver's one timer (SNDN2DRV.IRX's driver
 * thread, which runs the SFX and the stream commands and writes every
 * voice's status at each wake): em_sfx_field_at takes its clock, the IOP
 * stream backend's half-lines at this field's start and its tick phase
 * (em_iop_stream_clock, em_iop_stream_tick_phase): a tick at every h with
 * (h + phase) a multiple of 128. em_stream_live_field calls it once per
 * field from the boot on. em_sfx_field (unit fixtures without the stream
 * backend) counts its own clock from the registry's load, phase 0. Game
 * thread; 0, or -1 once a fault latched. */
int em_sfx_field_at(uint64_t half_line, uint32_t tick_phase);
int em_sfx_field(void);

/* Comparison only (EM_SOUND_DUMP: em_scene_bindings_sound_dump,
 * docs/SOUND_SECOND_HALF.md): with em_sfx_keep_exchange(1), each
 * em_sfx_field keeps a copy of the commands its RPC 0x64 exchange sent
 * (the game's stops since the last tick, then the tick's own, in queue
 * order: D_0027F7C0's {command, voice, a, b}); em_sfx_last_exchange gives
 * them (count 0 while off). Nothing the driver does changes. */
void em_sfx_keep_exchange(int on);
const uint32_t (*em_sfx_last_exchange(unsigned *count))[4];

/* The driver as the last field / call left it (tracks D_0027E0C0, voices
 * D_0027CCC0, cursor and serial), with the ticks run: the level smoke's
 * per-tick sound trace reads it. NULL before a registry is loaded. */
const EmSfxDriver *em_sfx_driver_state(uint64_t *ticks);

/* The mixer ring's counters and the digest of every frame rendered. */
void em_sfx_mix_counters(uint64_t *overruns, uint64_t *underruns, uint64_t *bad_rate,
                         uint64_t *digest);

/* Current scope: 0 unavailable, 1 audible asset loaded, 2 intentional
 * original FF remap (accepted as silence, does not allocate a voice). */
int em_sfx_cue_state(unsigned id);
/* The words D_00281B6C..D_00281CEF (em_sfx.c), or NULL outside them. */
uint8_t *em_sfx_track_words(uint32_t address, uint32_t size);
int em_sfx_voice_status(int track);
void em_sfx_voice_request(int track, int32_t left, int32_t right);
void em_sfx_voice_stop(int track);
int em_sfx_absent_cues(void);
int em_sfx_unsupported_cues(void); /* UNSUPPORTED registry plays refused */
int em_sfx_unscoped_cues(void);    /* area-dependent plays whose scope
                                    * (or lack of one) was not exported  */

/* Start the engine sound id's trigger script at CENTER/FULL — the
 * engine's non-positional submit form AND the exact play_sound result for
 * a player-attached source (see "POSITIONAL AUDIO" above). Unknown/
 * unloaded id or disabled module = silent no-op. Brings the shared audio
 * device up through em_bgm if no music has started yet. Game thread
 * only. */
void em_sfx_play(unsigned id);
/* func_001FB9F0(id, 0x1000, left, right): the submit with explicit request
 * words (001FC6E0's delayed cues). Game thread only. */
void em_sfx_submit_001FB9F0(unsigned id, int32_t left, int32_t right);
/* The same, returning 001FB9F0's value: the allocated track (the handle a
 * caller keeps to stop a loop with 0011A070 / em_sfx_stop_track), or -1
 * when nothing was allocated (silent id, a cue-bank sound, no free track). */
int em_sfx_submit_001FB9F0_track(unsigned id, int32_t left, int32_t right);
/* D_00281B70 (the id each looped service started on a track) and
 * D_00281C30 (001FB100's per-frame copy of it), 48 words each: the view
 * the step-H 001FB100 translation copies with (em_stream_live). Game
 * thread only. */
void em_sfx_tables(int32_t requested[48], int32_t snapshot[48]);
void em_sfx_set_snapshot(const int32_t snapshot[48]);

/* Per-frame listener mirror: player position (the engine's DISTANCE
 * listener D_00810360), camera eye + yaw (the PAN listener D_008105D0 /
 * D_0081027C). Call once per gameplay frame after the camera commit.
 * Until first called, em_sfx_play_at degrades to center/full with no
 * distance cull (exactly em_sfx_play) — keeps headless/early-boot
 * behavior identical. Game thread only. */
void em_sfx_listener(const float player_pos[3], const float cam_eye[3],
                     float cam_yaw);

/* POSITIONAL one-shot — the native play_sound(obj, id, 0, radius). The
 * stereo gain pair from the BYTE-MATCHED src/func_001FBF50.c is computed
 * ONCE here and lands in track +0x48/+0x4C via func_0011A218; only
 * 0011A218 rewrites those words later, which play_sound never does (the
 * looped service em_sfx_loop_service does, through 001FBDB0). A source at d >= radius is
 * culled exactly like the engine — func_001FBF50 does
 * `if (!(dist < radius)) return 0;` BEFORE submitting anything, and
 * func_001FBD50 turns that into its -1 return. Counted in
 * em_sfx_culls. Game thread only. */
void em_sfx_play_at(unsigned id, const float pos[3], float radius);
/* The same, returning 001FBD50's value: the allocated track (the handle a
 * caller keeps to stop a loop with 0011A070 / em_sfx_stop_track), or -1
 * when nothing was allocated (out of range, silent id, cue sequence). */
int em_sfx_play_at_track(unsigned id, const float pos[3], float radius);
/* 001FBD50(obj, id, flat, radius) whole: `flat` is its a2, which 001FBF50
 * takes as a byte; a nonzero byte measures the distance in x/z only (the y
 * of the listener and source copies zeroed), the pan is unchanged. */
int em_sfx_play_at_mode_track(unsigned id, const float pos[3], int32_t flat, float radius);

/* The pure gain solver behind em_sfx_play_at, exposed for tests/tools:
 * writes the LEFT/RIGHT gains (1.0 = engine 0x1000; the far channel may
 * be NEGATIVE = the engine's behind-the-camera phase inversion) and
 * returns 1, or returns 0 when the source is out of range (engine
 * play_sound -1). Uses the em_sfx_listener state. */
/* The reader of D_0028215B (the committed output mode) 001FBF50's mono arm
 * tests; em_stream_live binds em_stream_live_output_mode at its boot. */
void em_sfx_bind_output_mode(const uint8_t *(*reader)(void));
/* D_00810360, the distance listener 001FBF50 reads at each call: the
 * player record's +0xB0, which between two player stages holds the bone-1
 * hip 0015BCF0's tail leaves (the audio capture fence_door: the flame's
 * 0x413 starts at 99 units from the hip, 108 from the feet). The reader
 * returns 0, or -1 for a fault (nothing is submitted). Unbound (fixtures),
 * em_sfx_listener's player position stands. */
void em_sfx_bind_distance_listener(int (*reader)(float out[3]));

/* 001FBF50 itself (the game binds it: em_render_frame.c sfx_gains_001FBF50,
 * em_player_misc_001FBF50 over the EE float model and the SDK's own
 * 0011E2A8 / 0011E748 / 001B1380 and VU0 leaves): the request words of a
 * source at `pos` with D_00810360 = `listener`, the eye `eye`, the yaw
 * `yaw` and D_0028215B = `mode`. Returns 1 (in range), 0 (out of range: not
 * submitted) or -1 (unavailable: em_sfx_request_words then uses its own
 * float approximation and counts it). */
typedef int (*EmSfxGainsOriginal)(const float pos[3], int32_t flat, float radius, const float listener[3],
                                  const float eye[3], float yaw, uint8_t mode, int32_t *left, int32_t *right);
void em_sfx_bind_gains_original(EmSfxGainsOriginal fn);
/* 001FBF50's request words (0011A218's pair) for a source at `pos`: 1 in
 * range, 0 out of range. The original's arithmetic when bound (the host
 * float sfx_gains otherwise; docs/SOUND_SECOND_HALF.md: the host path is a
 * word or two off where the original's sine, square root and VU0 normalise
 * round differently). */
int em_sfx_request_words(const float pos[3], int32_t flat, float radius, int32_t *left, int32_t *right);
int em_sfx_compute_gains(const float pos[3], float radius,
                         float *gain_l, float *gain_r);
/* The same with 001FBD50's flat argument (its low byte nonzero: the
 * distance in x/z only). */
int em_sfx_compute_gains_mode(const float pos[3], int32_t flat, float radius,
                              float *gain_l, float *gain_r);

/* AUDIO-THREAD mixer half: sums the rendered fields from the ring into the
 * interleaved stereo buffer (which already holds the other producers'
 * frames). device_rate must be 48000; any other rate is counted and adds
 * nothing. Real-time safe (no locks/allocation/IO). */
void em_sfx_mix(float *out_interleaved_stereo, int frames, int device_rate);
/* The device thread, once: drop the mixer ring's queued samples (the fast-forward
 * start's switch, em_bgm_fast_end). */
void em_sfx_flush_output(void);
/* The same frames as em_sfx_mix, as per-core integer buses for the SPU2 core stage
 * (em_spu2_live.h): bus[f][core][0 dry, 1 wet][side] += the voices' sums. */
void em_sfx_mix_bus(int32_t (*bus)[2][2][2], int frames, int device_rate);

/* LOOPED POSITIONAL SERVICE — func_001FC3C0, called every frame by an
 * owner that keeps a sound alive (the AREA11 flame/steam effect owner
 * 001E3D90 passes 0x411/0x412/0x413 with radius 100, AM-12). `handle` is
 * the owner's service word (-1 initially). On (frame + ordinal) % 10 == 0
 * (the scratchpad frame counter 0x70003B68 plus the owner's active-list
 * ordinal 0x70003B8A) it starts the id positionally (001FBD50: 001FBF50
 * gains, 001FB9F0) or, while the track is still allocated, re-pans it
 * (001FBDB0: 0011A218, or 0011A070 when out of range). A changed id or a
 * cleared D_00281C30 entry drops the handle. Verified against original
 * execution. Game thread only; returns the new handle. */
int32_t em_sfx_loop_service(int32_t *handle, unsigned id, const float pos[3],
                            float radius, int32_t frame, int16_t ordinal);
/* func_001FC520: stop a live service handle (0011A070) and clear it. */
void em_sfx_loop_release(int32_t *handle);
/* Same loop/voice/table owner with canonical gain and handle-store providers.
 * gains receives 0 for start (001FBD50's fixed4096 scale), 1 for update
 * (001FBDB0's caller f13). Providers return negative on fault. Game thread.
 * Return 0 success, -1 provider fault. release selects 001FC520. */
typedef int (*EmSfxLoopGain)(void *,int updating,int32_t *,int32_t *);
typedef int (*EmSfxLoopStore)(void *,int32_t value);
int em_sfx_loop_service_bound(int32_t handle,unsigned id,int32_t frame,int16_t ordinal,
                              int release,EmSfxLoopGain gains,EmSfxLoopStore store,void *ctx);

/* 0011A070(track | (hard ? 0x8000 : 0)) for a caller that holds a track
 * handle (the player stage's +31B loop-sound stop, 0015BCF0): frees the
 * track when allocated and keys off every SFX voice whose +0x06 names it
 * (allocated or not, as the original); hard also zeroes their ADSR words
 * and states. Game thread. Returns 0, or -1 for a track outside 0..47. */
int em_sfx_stop_track(int track, int hard);

/* Stop every live voice (engine func_001FBC50 — the audio reset/stop-all,
 * mislabelled "Subsystem init" in the decomp): every allocated track is
 * hard-stopped (0011A070 | 0x8000) and the service tables return to -1.
 * Call at a game-over, a scripted cut, or the script's op-0x17 sub-3
 * stop. This is a RUNTIME stop; em_sfx_shutdown() below is the
 * process-exit teardown and must not be used for it. */
void em_sfx_stop_all(void);

/* The voices the driver reserves for the streams (kind 3, never taken by a
 * key-on): the mask em_stream_live's boot checks 001F9820's 0011A2B0 voices
 * against (one storage of D_0027CCC0's stream records). */
uint64_t em_sfx_stream_voices(void);

/* D_0027CCC0[voice]'s +0x00 (state) and +0x22 (the bank handle): what
 * 001195A8's scan reads (em_sound_bank). Game thread. 0, or -1. */
int em_sfx_voice_record(int voice, uint16_t *state, uint16_t *bank);
/* D_0027CCC0[voice]'s +0x00 (state), +0x0A (the key-on serial) and +0x1A
 * (kind): what 00119890(0, voice), 0011A470 and 0011A2B0 read when the
 * movie player's 001F9B20 / 001F9BF0 free and retake the stream voices
 * (em_stream_live). Game thread. 0, or -1 before the registry load or for a
 * voice outside 0..47. */
int em_sfx_voice_alloc_view(int voice, uint16_t *state, uint16_t *serial, uint16_t *kind);
/* The same record's +0x00 and +0x1A written (0011A470's free, 0011A2B0's
 * claim). 0, or -1 as above. */
int em_sfx_voice_set_alloc(int voice, uint16_t state, uint16_t kind);

/* Free the preloaded samples. Game thread, AFTER em_bgm_shutdown() (the
 * device-teardown guarantee is what makes the sample memory safe to
 * free). Prints the counters if any sound ever played. */

void em_sfx_shutdown(void);
/* The mixer ring and its counters (host output and the audio thread's read
 * position), which the test of the New Game switch leaves out
 * (tools/test_new_game_switch.py). */
const void *em_sfx_host_clock(size_t *size);

/* Introspection (EM_SFX_TEST / debugging; game thread). */
int  em_sfx_sound_count(void);    /* audible registry entries loaded    */
int  em_sfx_plays(void);          /* plays that were given a track      */
int  em_sfx_drops(void);          /* plays refused: all 48 tracks busy  */
int  em_sfx_steals(void);         /* always 0: 00117428 never steals SFX */
unsigned em_sfx_voice_refusals(void); /* key-ons 00117428 found no voice */
int  em_sfx_track_status(int track);  /* 00119890(1, track): 2 or 0     */
int  em_sfx_culls(void);          /* play_at sources culled at >=radius */
long em_sfx_frames_mixed(void);   /* summed voice frames mixed so far   */
int  em_sfx_max_concurrent(void); /* peak simultaneous live voices      */

#ifdef __cplusplus
}
#endif

#endif /* EM_SFX_H */
