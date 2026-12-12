/*
 * Origin: extermination-port/src/game/em_stream_live.h @ 61ae64aa
 * Status: reference
 * Adapt:  The single-owner binding pattern: one module owns the lanes + the IOP backend + the export,
 *         exposes the original entry points by address, loads/stores the views of bytes owned
 *         elsewhere around every entry. The entry list is this game's.
 * (PS2RecompLibrary copy: not compiled or tested here; it includes game-side headers
 *  (game/em_*.h) that are not all in the library. See knowledge/ps2/iop_and_disc_streams.md.)
 */
/* The live music and voice streams (WP-8b): the one owner of the original
 * stream lanes (em_stream_lanes_original, docs/STREAM_LANES.md) and of the
 * IOP side they talk to (em_iop_stream, docs/IOP_STREAM.md).
 *
 * What runs where (the original's positions):
 *   001AAE40 start-up   em_stream_live_boot: the SNDN2DRV.IRX bring-up's
 *                       buffers (sub_cdrom0_IRX_SNDN2DRV_IRX_1's tail), the
 *                       driver's start-up block (command 0x1E),
 *                       sub_O_STREAM_MUSIC_DAT_1, then 001F9820
 *   area loads          em_stream_live_001FB370: the sound-bank upload
 *                       (em_sound_bank) for the module loader's 001FF590
 *   every field         em_stream_live_field: D_00810E90 += 1 (the vblank
 *                       handler), then the IOP's field (001152D8's RPC 0x64
 *                       exchange and the driver ticks inside the field)
 *   step H (001FB100)   em_stream_live_step_h: the whole 001FB100 (001F9CF0,
 *                       the D_0028215B / D_0081011C output-mode commit, the
 *                       D_00281B70 copy, 001FC6E0's delayed cues) unless
 *                       D_00821058 == 1
 *   everywhere else     the original entry points below, called by the
 *                       scene bindings, the message service, the scripts
 *   audio thread        em_stream_live_mix (summed by em_bgm's callback)
 *
 * Storage: the lanes' state (D_00281FD0.., D_00282154..8C, the ring
 * D_00281CF0 with D_00275B30/34, D_00275B2C) and D_00810E90 live here once.
 * The lanes' view of bytes owned elsewhere (D_008106C8, D_00810D38,
 * D_00810700, D_008104E4, D_008106F4, D_008106F5) is loaded from the
 * canonical scene state before every entry and the bytes the lanes write
 * (D_008106F4, D_008106F5, D_00810D38) are stored back after it.
 *
 * Fail-stop: a missing export, a latched lane or IOP fault, or a call
 * before the boot latches a fault here; every entry then returns -1 and the
 * first fault is reported once on stderr. */
#ifndef EM_STREAM_LIVE_H
#define EM_STREAM_LIVE_H

#include <stdint.h>
#include <stdio.h>

#include "game/em_iop_stream.h"
#include "game/em_sound_bank.h"

#ifdef __cplusplus
extern "C" {
#endif

/* 001AAE40's start-up. `path` is assets/streams/streams.emst
 * (tools/export_streams.py). 0, or -1 (fault latched, message printed). */
int em_stream_live_boot(const char *path);
/* After em_bgm_shutdown (the device no longer mixes). */
void em_stream_live_shutdown(void);
int em_stream_live_failed(void);

/* One NTSC field (the top of every em_frame_step, movie frames included,
 * but the step after a movie, em_frame.c). */
int em_stream_live_field(void);
/* The step after a movie: no field runs before its loop top (the movie's
 * last vblank's exchange came before 001F9BF0), so the loop-top sample
 * (em_stream_live_sound_sample) is taken here instead. */
int em_stream_live_top_sample(void);
/* Main-loop step H (001FB100, em_slg_001FB100; the caller skips it while
 * D_00821058 == 1, as 001FB100 does). */
int em_stream_live_step_h(void);
/* 001FBC50's tail: D_00281F30's ten records back to {0, -1} (the boot, and
 * every 001FBC50 the scene bindings run). */
void em_stream_live_001FBC50_cues(void);
/* D_00281F30, 001FC6E0's ten delayed cues {delay, cue, a2, a3} (0xA0
 * bytes, the one storage step H's 001FB100 reads): their writer 001FC580
 * (the boxes' and drums' break cue, em_area11_boxes) stores through this
 * view. NULL before the boot. */
int32_t (*em_stream_live_d281F30(void))[4];

/* The original entry points (arguments are the original's; 0, or -1 on a
 * fault). */
int em_stream_live_001FA790(int32_t lane, int32_t cue);
int em_stream_live_001FAAC0(int32_t lane);
int em_stream_live_001FAB50(void);
int em_stream_live_001FABB0(void);
int em_stream_live_001FAD70(int32_t lane, int32_t fade, int32_t release);
int em_stream_live_001FAE70(int32_t a0);
/* 001FAFD0() (0021C190's stream test): the caller passes the scene's
 * 0x70003B90 / 0x70003B8D bytes. */
int em_stream_live_001FAFD0(uint8_t spad3B90, uint8_t spad3B8D);
int em_stream_live_001FD470(int32_t mask);
int em_stream_live_00119828(int32_t a0, int32_t a1, int32_t a2);
/* The movie player 00203350's sound prologue 001F9B20 (before the movie:
 * the streams stopped, the stream voices freed) and epilogue 001F9BF0 (after
 * its closing vblank waits: the frees, both cores' master volume and effect
 * mode, 001F9820 again); their commands leave with the next field's
 * exchange. */
int em_stream_live_001F9B20(void);
int em_stream_live_001F9BF0(void);
/* The movie player's own sound commands while it plays (em_frontend.c's
 * movie pump, on em_movie_field.h's events; SOUND_SECOND_HALF.md 5 item 11):
 * 00206210 after the two opening vblank waits (002034C0), 00206520 at the
 * gate, 002036E0's two 00119978(core, 0, 0) when the feed loop ends (the
 * tail's mute), 00206320 when the play loop ends. Their commands leave with
 * the next field's exchange. */
int em_stream_live_00206210(void);
int em_stream_live_00206520(void);
int em_stream_live_002036E0_tail_mute(void);
int em_stream_live_00206320(void);
/* The movie sound's feed (docs/IOP_STREAM.md "The PCM input path"), on the game thread while
 * 002036E0's feed loop runs:
 *  - em_stream_live_movie_room: the bytes the next packet may have (002063B0's two spans);
 *  - em_stream_live_movie_packet: the demultiplexer's audio callback 00203E60 for one packet of
 *    the movie's sound stream (the stream's 0x28-byte header first, data NULL: its bytes are not
 *    kept): 00203F40 copies it whole when it fits (*taken = n) or not at all (*taken = 0), then
 *    00206470 counts it;
 *  - em_stream_live_00207290: 002065D0, the ring's whole 1 KB blocks to the IOP buffer by SIF DMA
 *    (*sent = the bytes);
 *  - em_stream_live_00203990: 00206500, the IOP buffer's first fill is done (the gate's test). */
int em_stream_live_movie_room(uint32_t *bytes);
int em_stream_live_movie_packet(const uint8_t *data, uint32_t n, uint32_t *taken);
int em_stream_live_00207290(int32_t *sent);
int em_stream_live_00203990(int *ready);
/* The movies' leftovers, for the New Game switch's state test: the EE ring
 * D_006FE540 and the sound bank's copy of the running SIF DMA id D_002821A0
 * (runtime addresses, ee[] pairs {address, size}), and the IOP object's PCM
 * input buffers and counts (iop[] pairs {offset, size},
 * em_iop_stream_pcm_leftovers over D_00275B4C's 0x6000 bytes). They depend
 * on how many movies ran since the boot and the frame the player skipped
 * the last one. Returns 0, or -1 before the boot. */
int em_stream_live_movie_leftovers(uint64_t ee[2][2], size_t iop[6][2], size_t *iop_n);
/* 001FA5A0(cue): the voice ring push the message service's 001FD580 /
 * 001FD6A0 make (em_message_voice_ring_push over D_00281CF0 / D_00275B30). */
int em_stream_live_001FA5A0(int32_t cue);

/* The sound-bank upload 001FB370 (em_sound_bank) over this IOP backend:
 * bind once after the boot with D_00264890 (the loader's pack), then the
 * module loader's area streamer calls it through its bank hook
 * (docs/IOP_STREAM.md "The sound-bank transfer"). 0, or -1 (fault). */
int em_stream_live_bind_sound_bank(const int32_t base[5]);
int em_stream_live_001FB370(uint32_t address, const uint8_t *bytes, uint32_t size, uint32_t *result);
/* The bound instance (tick log, tests), NULL before the binding. */
const EmSoundBank *em_stream_live_sound_bank(void);
/* The IOP the lanes run on (tests), NULL before the boot. */
const EmIopStream *em_stream_live_iop(void);
/* A screen-module loader read (em_module_loader's 00112440) on the same
 * disc: em_iop_stream_loader_read (the PS2 disc-drive timing switch only;
 * nothing at host speed). No-op before the boot. */
void em_stream_live_loader_read(uint32_t lsn, uint32_t sectors, int measured);
/* em_iop_stream_drive_head over the booted IOP: 1 with the sector after the
 * drive's last read, 0 before the boot or while the head is not known. */
int em_stream_live_drive_head(uint32_t *sector);

/* D_00282154 + lane (lb): a lane's active byte; 0 before the boot. */
int8_t em_stream_live_active(int lane);
/* D_00282157 (lb): 001FA0D0's read phase; 0 before the boot. */
uint8_t em_stream_live_read_phase(void);
/* D_00282154..D_00282156: the three lanes' active bytes (read only), or NULL. */
const int8_t *em_stream_live_active_bytes(void);
/* Canonical committed D_0028215B, read-only. NULL before boot or on a fault;
 * callers must not replace an unavailable mode with an assumed stereo bit. */
const uint8_t *em_stream_live_output_mode(void);
/* D_00282178 + 4 * lane: the lane's cue; 0 before the boot. */
int32_t em_stream_live_cue(int lane);
/* The tick log's "stream" row (tools/test_level_smoke.py
 * check_director_beat): D_00810E90, D_00282157 (read phase), D_00282158
 * (read lane), D_00282154..56 (active) and each lane's +0x03 (load).
 * 0 before the boot. */
int em_stream_live_log(uint32_t out[9]);
/* The EE sound state at the main-loop top (chain step AUDIO): sampled at
 * every field right after the vblank's sound work (em_sfx_field, then the
 * IOP exchange), so it is the state the previous frame and the vblank's
 * 001152D8 tick left, the point at which the decomp's audio captures
 * (build/s87/audio, docs/CAPTURES_AUDIO.md) record their per-frame state.
 * The level smoke's tick log writes it as "snd" (tools/level_smoke_audio.py
 * compares it with the captures). */
enum { EM_SOUND_VOICE_FIELDS = 17 };
typedef struct {
    int valid;                 /* 0 before the boot / the SFX registry      */
    uint64_t ticks;            /* 001152D8 ticks run (em_sfx_field)          */
    uint32_t d810E90;          /* the vblank count                          */
    int8_t active[3];          /* D_00282154..56                            */
    int8_t read_phase, read_lane; /* D_00282157 / 58                        */
    uint8_t mono;              /* D_0028215B                                */
    int32_t cue[3];            /* D_00282178[3]                             */
    int32_t music_clip;        /* D_00275B2C                                */
    int32_t ring[16];          /* D_00281CF0                                */
    int8_t ring_head, ring_tail; /* D_00275B30 / D_00275B34                 */
    int32_t b70[48], c30[48];  /* D_00281B70 / D_00281C30                   */
    int32_t f30[10][4];        /* D_00281F30                                */
    uint32_t cursor, serial;   /* D_0027F740 + 0x30 / + 0x34                */
    /* D_0027CCC0[v] at +0x00, 0x02, 0x06, 0x08, 0x0A, 0x0C, 0x1A, 0x1C,
     * 0x1E, 0x20, 0x44, 0x4E, 0x60, 0x62, 0x64, 0x3E and 0x22 (the fields
     * the driver translation keeps; tools/test_area11_sfx_reference.py
     * VOICE_FIELDS, then the bank handle). */
    uint16_t voice[48][EM_SOUND_VOICE_FIELDS];
    int32_t envx[48];          /* D_002817C0: the reaper's ENVX feedback     */
    /* Diagnostics (the captures do not hold D_0027E0C0): each allocated
     * track's sound id (its registry entry), -1 for a free track. */
    int32_t track_id[48];
    /* Each allocated track's volume request D_0027E0C0 + 0x48 / + 0x4C
     * (0011A218's pair; 0 for a free track). */
    int32_t track_lr[48][2];
} EmSoundSample;
/* The last field's sample, or em_stream_live_top_sample's (valid 0 before the first). */
const EmSoundSample *em_stream_live_sound_sample(void);
/* Comparison only (EM_SOUND_DUMP: em_scene_bindings_sound_dump,
 * docs/SOUND_SECOND_HALF.md): with em_stream_live_exchange_log(1) every
 * field records its RPC 0x64 exchange: the SFX side's commands
 * (em_sfx_last_exchange) and the stream side's EE queue as the field sends
 * it (em_iop_stream_ee_queue before em_iop_stream_field). The original
 * sends both in one queue (D_0027F7C0); the comparison takes the stream
 * side's commands out of it in order. em_stream_live_exchanges gives the
 * fields since the last clear (at most 32; *dropped counts the rest).
 * Nothing the game or the sound does changes. */
enum { EM_SOUND_EXCHANGE_MAX = 255 };
typedef struct {
    uint32_t vblank;                         /* D_00810E90 after the field's += 1 */
    uint32_t next_tick;                      /* half-lines from the exchange to the IOP
                                                driver's next tick (1..128) */
    unsigned nsfx, nstr;
    uint32_t sfx[EM_SOUND_EXCHANGE_MAX][4];
    uint32_t str[EM_SOUND_EXCHANGE_MAX][4];
} EmSoundExchange;
void em_stream_live_exchange_log(int on);
/* Comparison only (EM_IOP_TICK_ALIGN): em_iop_stream_align_next_tick on the
 * live backend; -1 without one. */
int em_stream_live_iop_align(uint32_t half_lines);
const EmSoundExchange *em_stream_live_exchanges(unsigned *count, unsigned *dropped);
/* After a drop: the last exchanges past the first 32 that carried commands
 * (at most 8, oldest first; the dump writes them with dropped = -1). */
const EmSoundExchange *em_stream_live_exchange_tail(unsigned *count);
void em_stream_live_exchanges_clear(void);
/* The comparison-only drive replay (EM_PS2_DRIVE_REPLAY, em_stream_live.c):
 * the level smoke reports a compared phase's row 0 at the run's main-loop
 * counter; a phase the table anchors maps the run's counter onto the
 * recording's from there. Nothing happens without a table. */
void em_stream_live_drive_replay_anchor(const char *phase, uint32_t counter);
/* The recording's counter for the main-loop counter now (1), or 0 without
 * a table or before its first anchor (the module loader's replay reads it). */
int em_stream_live_drive_replay_counter(uint32_t *counter);
/* The input playback's alignment (em_replay.c, EM_INPUT_PLAY; IOP_STREAM.md
 * "Drive replay", "Guided takes"): the tick now plays the recording's tick
 * whose main-loop counter is `recording_counter`, so the run's counter maps
 * onto it from here (the same mapping an anchor sets, without the line).
 * Nothing happens without a table. */
void em_stream_live_drive_replay_align(uint32_t recording_counter);
/* The same with the run's counter given: the run's `run_counter` is the
 * recording's `recording_counter` (EM_START_AT's script frames, whose hook at
 * a frame's end stands for the next frame: em_start_at.c). */
void em_stream_live_drive_replay_map(uint32_t recording_counter, uint32_t run_counter);
/* The drive's counters (em_iop_stream_drive_stats) and whether the PS2
 * disc-drive timing switch was on at the boot (*ps2_timing; em_settings);
 * 0 before the boot. */
int em_stream_live_drive_stats(EmIopDriveStats *out, int *ps2_timing);
/* One "stream drive: <mode>: ..." line with the mode and the counters (the
 * level smoke and newgame-control print it; tools/test_level_smoke.py and
 * tools/test_rand_order.py read the mode from it). Nothing before the boot. */
void em_stream_live_drive_report(FILE *out);

/* Audio thread: sum the rendered stream frames (em_iop_stream_mix). */
void em_stream_live_mix(float *out, int frames, int device_rate);
/* The same frames as per-core integer buses, core 1's sound data input (the movies' PCM as the
 * driver's records mixed it; NULL: not taken) and the register writes among them (EVOL, MVOL,
 * BVOL, MMIX), for the SPU2 core stage (em_iop_stream_mix_bus_input, em_spu2_live.h). */
int em_stream_live_mix_bus(int32_t (*bus)[2][2][2], int16_t (*input)[2], int frames, int device_rate,
                           EmIopEvolChange *changes, int max_changes);

#ifdef __cplusplus
}
#endif

#endif /* EM_STREAM_LIVE_H */
