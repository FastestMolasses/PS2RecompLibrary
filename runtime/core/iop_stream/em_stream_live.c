/*
 * Origin: extermination-port/src/game/em_stream_live.c @ 61ae64aa
 * Status: reference
 * Adapt:  Reuse the structure (boot order, field hook, env-driven comparison switches, drive-replay
 *         table parser with anchors / L / B lines, drive report). The bindings to scene state,
 *         SFX, message service and sound bank are this game's and must be rewritten.
 * (PS2RecompLibrary copy: not compiled or tested here; it includes game-side headers
 *  (game/em_*.h) that are not all in the library. See knowledge/ps2/iop_and_disc_streams.md.)
 */
/* The live music and voice streams (WP-8b). See em_stream_live.h,
 * docs/STREAM_LANES.md and docs/IOP_STREAM.md ("Binding"). */
#include "game/em_stream_live.h"

#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "em_settings.h"
#include "game/em_bgm.h"
#include "game/em_frame.h"
#include "game/em_game_internal.h"
#include "game/em_iop_stream.h"
#include "game/em_message_service.h"
#include "game/em_random.h"
#include "game/em_scene_bindings.h"
#include "game/em_sfx.h"
#include "game/em_sfx_bank.h"
#include "game/em_sound_bank.h"
#include "game/em_startup_load_gaps.h"
#include "game/em_stream_lanes_original.h"

enum { VOICE_RECORD = 0x6A };

static struct {
    /* The lanes pass one ctx to every worker; em_iop_stream's adapters read
     * the EmIopStream pointer from its first member (IOP_STREAM.md
     * "Binding" 3). */
    struct {
        EmIopStream *iop;
    } ctx;
    int booted;
    EmIopStreamDisc disc;
    EmStreamLanesData data;
    EmStreamLanesGlobals globals;
    EmStreamLanes lanes;
    /* D_0027CCC0 (48 records) and D_0027F740 + 0x28: the raw view 0011A2B0
     * scans once, in 001F9820 at the boot. The SFX driver owns the table
     * afterwards (em_sfx_bank's parsed records); the boot asserts that the
     * voices 001F9820 took are the ones the SFX driver reserves. */
    uint8_t voice_table[48 * VOICE_RECORD];
    uint64_t voice_scan;
    uint32_t irx_buffers[5]; /* D_00275B50, D_00275B28, D_00275B4C, D_00275B24, D_00275B20 */
    /* The sound-bank upload 001FB370 over this IOP (em_sound_bank; bound by
     * em_stream_live_bind_sound_bank once the loader's pack gives
     * D_00264890). */
    EmSoundBank bank;
    int bank_bound;
    /* 001FB100's own storage (step H): D_00281F30,
     * 001FC6E0's ten delayed cues {delay, cue, a2, a3} (001FBC50 leaves
     * {0, -1, 0, 0}; their writer 001FC580 stores through
     * em_stream_live_d281F30, the boxes' break cue). */
    int32_t d281F30[EM_SLG_CUES][4];
    int depth;               /* nested entries (a worker re-entering) skip the sync */
    int device;              /* em_bgm's device ensured for the first stream */
    const char *fault;
    int reported;
    /* The comparison-only drive replay (EM_PS2_DRIVE_REPLAY): its table. */
    EmIopDriveReplayRead *replay;
    uint32_t replay_n;
    /* set when the file was taken: with stream reads, or with only the
     * module loader's 'L' lines (a capture whose loader reads alone were
     * recorded; its stream reads then take the measured drive) */
    int replay_set;
    /* its 'B' lines: the sound-bank transfers' recorded answers (handed to
     * em_sound_bank_set_replay when the bank is bound; the answers' strings
     * are owned here) */
    EmSoundBankReplayLoad *bank_replay;
    uint32_t bank_replay_n;
    /* its anchors: a compared phase and the recording's counter at its row 0;
     * the recording's counter minus the run's, from the last anchor reached */
    struct { char phase[24]; uint32_t counter; } anchor[96];
    uint32_t anchor_n;
    int anchored;
    uint32_t offset;
} S;

static _Atomic(EmIopStream *) s_mixer;

static int fail(const char *why)
{
    if (!S.fault) S.fault = why;
    if (!S.reported) {
        S.reported = 1;
        const EmStreamLanesFault *lf = &S.lanes.fault;
        const EmIopStreamFault *io = S.ctx.iop ? em_iop_stream_fault(S.ctx.iop) : NULL;
        fprintf(stderr, "stream lanes: fault: %s (lanes %08X code %d; iop %08X code %d)\n", S.fault,
                (unsigned)lf->address, (int)lf->code, io ? (unsigned)io->address : 0u,
                io ? (int)io->code : 0);
    }
    return -1;
}

/* ------------------------------------------------------------ workers */

/* 00122BB8: the game LCG (the same stream as every other caller). */
static int w_00122BB8(void *ctx, int32_t *value)
{
    (void)ctx;
    *value = (int32_t)em_random_next();
    return 0;
}

/* 001FC280: the room ambience owner (em_scene_bindings, which sends its two
 * 00119828 calls back to em_stream_live_00119828). */
static int w_001FC280(void *ctx)
{
    (void)ctx;
    return em_scene_bindings_001FC280();
}

/* 001FBC50: the SFX stop-all (001FD470 bit 0). */
static int w_001FBC50(void *ctx)
{
    (void)ctx;
    return em_scene_bindings_001FBC50();
}

/* D_0027CCC0's records for the movie player's 001F9B20 / 001F9BF0
 * (00119890(0, v), 0011A470 and 001F9820's 0011A2B0). One storage: before
 * the New Game's registry load the raw view the boot's 0011A2B0 claimed in
 * (S.voice_table), after it the SFX driver's records (em_sfx), which hold the
 * same four stream voices (the boot's check). */
static uint16_t raw16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }

static void raw16_set(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
}

/* The boot's 001F9820 always claims in the raw view (the SFX driver's
 * reserved records are checked against it afterwards). */
static int sfx_records(void) { return S.booted && em_sfx_driver_state(NULL) != NULL; }

static int w_voice_get(void *ctx, int32_t voice, uint16_t *state, uint16_t *kind)
{
    (void)ctx;
    uint16_t serial;
    if (voice < 0 || voice >= 48) return -1;
    if (sfx_records()) return em_sfx_voice_alloc_view(voice, state, &serial, kind);
    *state = raw16(S.voice_table + voice * VOICE_RECORD);
    *kind = raw16(S.voice_table + voice * VOICE_RECORD + 0x1A);
    return 0;
}

static int w_voice_set(void *ctx, int32_t voice, uint16_t state, uint16_t kind)
{
    (void)ctx;
    if (voice < 0 || voice >= 48) return -1;
    if (sfx_records()) return em_sfx_voice_set_alloc(voice, state, kind);
    raw16_set(S.voice_table + voice * VOICE_RECORD, state);
    raw16_set(S.voice_table + voice * VOICE_RECORD + 0x1A, kind);
    return 0;
}

/* 0011A2B0 over the records' owner. With the SFX driver's records, the raw
 * view takes their +0x00 / +0x0A / +0x1A first (the fields the scan reads)
 * and the claimed record's +0x00 / +0x1A go back. Its other path, taking
 * over a busy voice when none is free (a voice record cleared, command 3,
 * D_0027F740 + 0x28), is not bound to the SFX driver's records and
 * fail-stops: after 001F9BF0's frees the four stream voices are free. */
static int (*s_0011A2B0_raw)(void *ctx, int32_t a0, int32_t *voice);

static int w_0011A2B0(void *ctx, int32_t a0, int32_t *voice)
{
    if (!sfx_records()) return s_0011A2B0_raw(ctx, a0, voice);
    for (int v = 0; v < 48; ++v) {
        uint16_t state, serial, kind;
        uint8_t *e = S.voice_table + v * VOICE_RECORD;
        if (em_sfx_voice_alloc_view(v, &state, &serial, &kind) != 0) return -1;
        raw16_set(e, state);
        raw16_set(e + 0x0A, serial);
        raw16_set(e + 0x1A, kind);
    }
    const uint64_t scan = S.voice_scan;
    if (s_0011A2B0_raw(ctx, a0, voice) < 0) return -1;
    if (*voice < 0) return 0;
    if (S.voice_scan != scan) {
        fail("0011A2B0 took over a busy voice for 001F9820 (not bound to the SFX driver's records)");
        return -1;
    }
    const uint8_t *e = S.voice_table + *voice * VOICE_RECORD;
    return em_sfx_voice_set_alloc(*voice, raw16(e), raw16(e + 0x1A));
}

/* ------------------------------------------------------------ the view */

static uint8_t *d810D38(void)
{
    return em_scene_progress_at(em_scene_state(), 0x00810D38u, 4);
}

static int sync_in(void)
{
    EmSceneState *s = em_scene_state();
    const uint8_t *d38 = d810D38();
    uint8_t *f4 = em_scene_req_at(s, 0x008106F4u);
    if (!d38 || !f4) return fail("D_00810D38 / D_008106F4 not canonical");
    EmStreamLanesGlobals *v = &S.globals;
    v->d8106C8 = (int32_t)em_scene_req_u32(s, EM_SCENE_REQ_C8);
    v->d810D38 = (int32_t)((uint32_t)d38[0] | (uint32_t)d38[1] << 8 | (uint32_t)d38[2] << 16 |
                           (uint32_t)d38[3] << 24);
    v->d810700 = s->d810700;
    /* D_008104E4 is the player record's +0x234 (g.pd_infected, the latch
     * 0021C270 sets; em_player.c keeps the live record's byte in it). */
    v->d8104E4 = (uint8_t)g.pd_infected;
    v->d8106F4 = *f4;
    v->d8106F5 = s->req[EM_SCENE_REQ_F5];
    return 0;
}

static void sync_out(void)
{
    EmSceneState *s = em_scene_state();
    uint8_t *d38 = d810D38();
    uint8_t *f4 = em_scene_req_at(s, 0x008106F4u);
    const EmStreamLanesGlobals *v = &S.globals;
    for (unsigned i = 0; i < 4; ++i) d38[i] = (uint8_t)((uint32_t)v->d810D38 >> (8 * i));
    *f4 = v->d8106F4;
    s->req[EM_SCENE_REQ_F5] = v->d8106F5;
}

static int enter(void)
{
    if (S.fault) return -1;
    if (!S.booted) return fail("a stream entry before the boot (001F9820)");
    /* The drive replay keys each read by the main-loop counter it is
     * issued under (comparison only; nothing changes without a table). */
    if (S.depth == 0 && S.anchored) em_iop_stream_set_drive_counter(S.ctx.iop, em_frame_counter() + S.offset);
    if (S.depth++ == 0 && sync_in() < 0) {
        S.depth--;
        return -1;
    }
    return 0;
}

static int leave(int rc, const char *what)
{
    if (--S.depth == 0 && !S.fault) sync_out();
    if (rc < 0 || S.lanes.fault.code || em_iop_stream_fault(S.ctx.iop)->code) return fail(what);
    return 0;
}

#define ENTRY(what, call) \
    do { if (enter() < 0) return -1; return leave((call), what); } while (0)

/* ------------------------------------------------------------ boot */

/* EM_IOP_TICK_PHASE=<half-lines> (0..127, decimal): the IOP stream
 * backend's driver tick grid starts that many half-lines into its period
 * (em_iop_stream_set_tick_phase), so a comparison against one recording of
 * the original can line the sound driver up with it. Unset: nothing
 * changes. 0 with a line on stderr when set, -1 for a malformed value. */
static int tick_phase_from_env(EmIopStream *iop)
{
    const char *v = getenv("EM_IOP_TICK_PHASE");
    char *end = NULL;
    unsigned long n;
    if (!v)
        return 0;
    n = strtoul(v, &end, 10);
    if (v[0] < '0' || v[0] > '9' || *end || n > 127 ||
        em_iop_stream_set_tick_phase(iop, (uint32_t)n) != 0) {
        fprintf(stderr, "stream lanes: EM_IOP_TICK_PHASE must be a half-line count 0..127 (got \"%s\")\n", v);
        return -1;
    }
    fprintf(stderr, "stream lanes: IOP tick phase %lu half-lines (EM_IOP_TICK_PHASE, comparison only)\n", n);
    return 0;
}

/* EM_PS2_DRIVE_REPLAY=<path>: the comparison-only drive replay (STARTUP.md
 * "Developer switches", IOP_STREAM.md "Drive replay"; user decision
 * 2026-10-19, never a launcher option). The file holds lines "counter
 * sector count fields" in counter order ('#' starts a comment), recorded on
 * the fork by tools/record_drive_replay.py into ignored build/; it needs the
 * PS2 disc-drive timing switch (EM_PS2_DISC_DRIVE_TIMING=1). Unset: nothing
 * changes. 0 with a line on stderr when set, -1 for a missing or malformed
 * file or with the timing switch off. Lines "@ <phase> <counter>" anchor
 * the recording's counters: when the level smoke aligns <phase> at its
 * recorded row 0 (em_stream_live_drive_replay_anchor), the run's counter
 * there is mapped onto <counter>, the recording's. A file of the module
 * loader's 'L' lines alone (a capture that recorded only its screen-module
 * reads: tools/find_compare.py --loader-replay) is taken too: the streams
 * then keep the measured drive, the counters map as above. */
static int drive_replay_from_env(EmIopStream *iop)
{
    const char *path = getenv("EM_PS2_DRIVE_REPLAY");
    char line[4096];
    uint32_t cap = 0, n = 0, lineno = 0, loader_lines = 0;
    EmIopDriveReplayRead *reads = NULL;
    FILE *f;
    if (!path)
        return 0;
    if (!em_iop_stream_ps2_drive_timing(iop)) {
        fprintf(stderr, "stream lanes: EM_PS2_DRIVE_REPLAY needs the PS2 disc-drive timing switch "
                        "(EM_PS2_DISC_DRIVE_TIMING=1)\n");
        return -1;
    }
    f = fopen(path, "r");
    if (!f) {
        fprintf(stderr, "stream lanes: EM_PS2_DRIVE_REPLAY=%s cannot be opened\n", path);
        return -1;
    }
    while (fgets(line, sizeof line, f)) {
        unsigned long v[4];
        char extra;
        lineno++;
        /* 'L' lines are the module loader's reads (em_scene_bindings reads
         * them: em_module_loader_set_drive_replay). */
        if (line[0] == 'L')
            loader_lines++;
        if (line[0] == '#' || line[0] == '\n' || line[0] == 'L')
            continue;
        /* 'B' lines: the sound-bank transfers' recorded answers
         * (em_sound_bank_set_replay; IOP_STREAM.md "The sound-bank transfer's
         * recorded answers"). */
        if (line[0] == 'B') {
            unsigned long b[3];
            char answers[sizeof line];
            if (sscanf(line, "B %lu %lu %lu %4095s %c", &b[0], &b[1], &b[2], answers, &extra) != 4 ||
                b[0] > UINT32_MAX || b[1] > UINT32_MAX || b[2] > UINT32_MAX ||
                strspn(answers, "pd01n") != strlen(answers)) {
                fprintf(stderr, "stream lanes: EM_PS2_DRIVE_REPLAY %s:%u is not \"B counter end calls "
                                "answers\"\n", path, lineno);
                fclose(f);
                free(reads);
                return -1;
            }
            if (S.bank_replay_n % 32 == 0) {
                EmSoundBankReplayLoad *more =
                    realloc(S.bank_replay, (S.bank_replay_n + 32) * sizeof *S.bank_replay);
                if (!more) {
                    fclose(f);
                    free(reads);
                    return -1;
                }
                S.bank_replay = more;
            }
            char *own = strdup(answers);
            if (!own) {
                fclose(f);
                free(reads);
                return -1;
            }
            S.bank_replay[S.bank_replay_n++] =
                (EmSoundBankReplayLoad){(uint32_t)b[0], (uint32_t)b[1], (uint32_t)b[2], own, 0};
            continue;
        }
        if (line[0] == '@') {
            char name[sizeof S.anchor[0].phase];
            unsigned long c;
            if (S.anchor_n == sizeof S.anchor / sizeof S.anchor[0] ||
                sscanf(line, "@ %23s %lu %c", name, &c, &extra) != 2 || c > UINT32_MAX) {
                fprintf(stderr, "stream lanes: EM_PS2_DRIVE_REPLAY %s:%u is not \"@ phase counter\" "
                                "(or more than %u anchors)\n", path, lineno,
                        (unsigned)(sizeof S.anchor / sizeof S.anchor[0]));
                fclose(f);
                free(reads);
                return -1;
            }
            memcpy(S.anchor[S.anchor_n].phase, name, sizeof name);
            S.anchor[S.anchor_n++].counter = (uint32_t)c;
            continue;
        }
        if (sscanf(line, "%lu %lu %lu %lu %c", &v[0], &v[1], &v[2], &v[3], &extra) != 4 ||
            v[0] > UINT32_MAX || v[1] > UINT32_MAX || v[2] > UINT32_MAX || v[3] > UINT32_MAX) {
            fprintf(stderr, "stream lanes: EM_PS2_DRIVE_REPLAY %s:%u is not \"counter sector count fields\"\n",
                    path, lineno);
            fclose(f);
            free(reads);
            return -1;
        }
        if (n == cap) {
            EmIopDriveReplayRead *more = realloc(reads, (cap = cap ? cap * 2 : 256) * sizeof *reads);
            if (!more) {
                fclose(f);
                free(reads);
                return -1;
            }
            reads = more;
        }
        reads[n++] = (EmIopDriveReplayRead){(uint32_t)v[0], (uint32_t)v[1], (uint32_t)v[2], (uint32_t)v[3], 0};
    }
    fclose(f);
    if ((!n && !loader_lines) || (n && em_iop_stream_set_drive_replay(iop, reads, n) != 0)) {
        fprintf(stderr, "stream lanes: EM_PS2_DRIVE_REPLAY=%s is empty, out of counter order or has a "
                        "seek over %d fields\n", path, (int)EM_IOP_REPLAY_FIELDS_MAX);
        free(reads);
        return -1;
    }
    S.replay = reads;
    S.replay_n = n;
    S.replay_set = 1;
    fprintf(stderr, "stream lanes: drive replay of %u recorded reads, %u anchors, %u sound-bank loads from %s "
                    "(EM_PS2_DRIVE_REPLAY, comparison only)\n", (unsigned)n, (unsigned)S.anchor_n,
            (unsigned)S.bank_replay_n, path);
    return 0;
}

void em_stream_live_drive_replay_anchor(const char *phase, uint32_t counter)
{
    if (!S.replay_set || !phase)
        return;
    for (uint32_t i = 0; i < S.anchor_n; ++i) {
        if (strcmp(S.anchor[i].phase, phase))
            continue;
        S.offset = S.anchor[i].counter - counter;
        S.anchored = 1;
        fprintf(stderr, "stream drive: replay anchor %s: the recording's counter %u at the run's %u\n", phase,
                (unsigned)S.anchor[i].counter, (unsigned)counter);
        return;
    }
}

void em_stream_live_drive_replay_map(uint32_t recording_counter, uint32_t run_counter)
{
    if (!S.replay_set)
        return;
    S.offset = recording_counter - run_counter;
    S.anchored = 1;
}

void em_stream_live_drive_replay_align(uint32_t recording_counter)
{
    em_stream_live_drive_replay_map(recording_counter, em_frame_counter());
}

int em_stream_live_drive_replay_counter(uint32_t *counter)
{
    if (!S.replay_set || !S.anchored || !counter)
        return 0;
    *counter = em_frame_counter() + S.offset;
    return 1;
}

/* 00206970's SDK calls over the movie ring (below, with the movie's sound). */
static int w_0010BAA0(void *ctx, int32_t a0);
static int w_0010BBE0(void *ctx, const uint32_t desc[4], int32_t count, int32_t *id);
static int w_0010BBC0(void *ctx, int32_t id, int32_t *stat);

int em_stream_live_boot(const char *path)
{
    em_stream_live_shutdown();
    if (em_iop_stream_disc_load(&S.disc, path) != 0) {
        fprintf(stderr, "stream lanes: %s missing or malformed (run tools/export_streams.py); the "
                        "streams cannot start\n", path ? path : "(null)");
        return fail("assets/streams/streams.emst");
    }
    S.ctx.iop = em_iop_stream_create();
    if (!S.ctx.iop) return fail("em_iop_stream_create");
    em_iop_stream_attach_disc(S.ctx.iop, &S.disc);
    /* The PS2 disc-drive timing switch (em_settings, LAUNCHER_OPTIONS.md):
     * off by default, the disc answers at host speed. */
    em_iop_stream_set_ps2_drive_timing(S.ctx.iop, em_settings()->ps2_disc_drive_timing);
    /* The comparison-only developer switch EM_IOP_TICK_PHASE (STARTUP.md
     * "Developer switches"; not a launcher option): unset leaves the driver
     * tick grid's phase at 0. */
    if (tick_phase_from_env(S.ctx.iop) < 0) return fail("EM_IOP_TICK_PHASE");
    /* The comparison-only developer switch EM_PS2_DRIVE_REPLAY (STARTUP.md
     * "Developer switches"; not a launcher option): unset, no table. */
    if (drive_replay_from_env(S.ctx.iop) < 0) return fail("EM_PS2_DRIVE_REPLAY");
    EmIopVoiceTable table = {S.voice_table, &S.voice_scan};
    em_iop_stream_set_voice_table(S.ctx.iop, &table);
    /* sub_cdrom0_IRX_SNDN2DRV_IRX_1's tail: the five IOP heap blocks. */
    if (em_iop_stream_boot_buffers(S.ctx.iop, S.irx_buffers) != 0)
        return fail("sub_cdrom0_IRX_SNDN2DRV_IRX_1 (001FA6A0)");
    /* The measured IOP heap occupancy after the buffers (its owner is not
     * established; only its end 0xDE800 is pinned: IOP_STREAM.md). */
    if (em_iop_stream_boot_driver(S.ctx.iop) != 0)
        return fail("the IOP heap's measured start-up block (owner not established)");
    S.globals.d275B28 = S.irx_buffers[1];
    S.globals.d275B24 = S.irx_buffers[3];
    S.globals.d275B20 = S.irx_buffers[4];
    S.globals.d281880 = em_iop_stream_ee_status(S.ctx.iop) + 48;
    if (em_iop_stream_sub_O_STREAM_MUSIC_DAT_1(S.ctx.iop, &S.lanes.state.music_sector,
                                                &S.lanes.state.voice_sector) != 0)
        return fail("sub_O_STREAM_MUSIC_DAT_1");
    em_iop_stream_lanes_data(&S.disc, &S.data);
    EmStreamLanesWorkers w;
    memset(&w, 0, sizeof w);
    w.ctx = &S.ctx;
    w.w_00122BB8 = w_00122BB8;
    w.w_001FC280 = w_001FC280;
    w.w_001FBC50 = w_001FBC50;
    em_iop_stream_lane_workers(S.ctx.iop, &w);
    s_0011A2B0_raw = w.w_0011A2B0;
    w.w_0011A2B0 = w_0011A2B0;
    w.w_voice_get = w_voice_get;
    w.w_voice_set = w_voice_set;
    w.w_0010BAA0 = w_0010BAA0;
    w.w_0010BBE0 = w_0010BBE0;
    w.w_0010BBC0 = w_0010BBC0;
    em_stream_lanes_bind(&S.lanes, &S.data, &S.globals, &w); /* keeps the two sectors above */
    if (em_stream_lanes_001F9820(&S.lanes) != 0) return fail("001F9820");
    /* One storage for D_0027CCC0: the voices 001F9820 took (0011A2B0 on the
     * fresh table) must be the SFX driver's reserved stream voices. */
    const EmStreamLanesState *st = &S.lanes.state;
    int32_t voices[4] = {st->lane[0].voice, st->voice_right, st->lane[1].voice, st->lane[2].voice};
    uint64_t mask = 0;
    for (int i = 0; i < 4; ++i) {
        if (voices[i] < 0 || voices[i] >= 48) return fail("001F9820: 0011A2B0 found no free voice");
        mask |= UINT64_C(1) << voices[i];
    }
    if (mask != em_sfx_stream_voices())
        return fail("001F9820's stream voices differ from the SFX driver's reserved voices");
    em_stream_live_001FBC50_cues();
    S.booted = 1;
    em_sfx_bind_output_mode(em_stream_live_output_mode); /* 001FBF50's D_0028215B */
    atomic_store_explicit(&s_mixer, S.ctx.iop, memory_order_release);
    return 0;
}

int32_t (*em_stream_live_d281F30(void))[4]
{
    return S.booted ? S.d281F30 : NULL;
}

/* 001FBC50's tail over D_00281F30: each record's delay 0 and cue -1. */
void em_stream_live_001FBC50_cues(void)
{
    for (int i = 0; i < EM_SLG_CUES; ++i) {
        S.d281F30[i][0] = 0;
        S.d281F30[i][1] = -1;
    }
}

void em_stream_live_shutdown(void)
{
    atomic_store_explicit(&s_mixer, NULL, memory_order_release);
    if (S.ctx.iop) em_iop_stream_destroy(S.ctx.iop);
    if (S.disc.blob) em_iop_stream_disc_free(&S.disc);
    free(S.replay);
    for (uint32_t i = 0; i < S.bank_replay_n; ++i)
        free((char *)S.bank_replay[i].answers);
    free(S.bank_replay);
    memset(&S, 0, sizeof S);
}

int em_stream_live_failed(void)
{
    return S.fault != NULL;
}

/* ------------------------------------------------------------ time */

static EmSoundSample s_sound_sample;

/* The main-loop-top sample (em_stream_live.h EmSoundSample). */
static void sound_sample(void)
{
    uint64_t ticks = 0;
    const EmSfxDriver *d = em_sfx_driver_state(&ticks);
    EmSoundSample *o = &s_sound_sample;
    memset(o, 0, sizeof *o);
    if (!d) return;
    const EmStreamLanesState *st = &S.lanes.state;
    o->valid = 1;
    o->ticks = ticks;
    o->d810E90 = S.globals.d810E90;
    for (int i = 0; i < 3; ++i) {
        o->active[i] = st->active[i];
        o->cue[i] = st->cue[i];
    }
    o->read_phase = st->read_phase;
    o->read_lane = st->read_lane;
    o->mono = st->mono;
    o->music_clip = st->music_clip;
    memcpy(o->ring, st->ring, sizeof o->ring);
    o->ring_head = st->ring_head;
    o->ring_tail = st->ring_tail;
    em_sfx_tables(o->b70, o->c30);
    memcpy(o->f30, S.d281F30, sizeof o->f30);
    o->cursor = d->cursor;
    o->serial = d->serial;
    for (int v = 0; v < 48; ++v) {
        const EmSfxVoice *x = &d->voices[v];
        const uint16_t f[EM_SOUND_VOICE_FIELDS] = {
            x->state, x->note, x->owner, x->release, x->serial, x->sustain, x->kind, x->age,
            x->priority, x->alloc, x->porta, x->base, x->depth, x->remaining, x->length, x->prog,
            x->bank};
        memcpy(o->voice[v], f, sizeof f);
        /* D_002817C0[v] as the tick's reaper read it (em_sfx's reply of
         * the previous exchange; the stream voices' words are the stream
         * backend's, not compared). */
        o->envx[v] = d->feedback ? d->feedback[v] : 0;
    }
    for (int k = 0; k < 48; ++k) {
        o->track_id[k] = d->tracks[k].allocated && d->tracks[k].entry
                             ? (int32_t)d->tracks[k].entry->id : -1;
        if (d->tracks[k].allocated) {
            o->track_lr[k][0] = d->tracks[k].left;
            o->track_lr[k][1] = d->tracks[k].right;
        }
    }
}

/* Comparison only (EM_SOUND_DUMP; em_stream_live.h EmSoundExchange): the
 * fields' exchanges since the last take: the first XLOG_MAX, then the last
 * XTAIL_MAX that carried commands (a movie's hundreds of fields hold one
 * replay tick; its end's commands are in the tail). */
enum { XLOG_MAX = 32, XTAIL_MAX = 8 };
static struct {
    int on;
    unsigned n, dropped, tail_n, tail_next;
    EmSoundExchange x[XLOG_MAX];
    EmSoundExchange tail[XTAIL_MAX], tail_out[XTAIL_MAX];
} s_xlog;

int em_stream_live_iop_align(uint32_t half_lines)
{
    return S.ctx.iop ? em_iop_stream_align_next_tick(S.ctx.iop, half_lines) : -1;
}

void em_stream_live_exchange_log(int on)
{
    s_xlog.on = on != 0;
    s_xlog.n = s_xlog.dropped = s_xlog.tail_n = s_xlog.tail_next = 0;
    em_sfx_keep_exchange(on);
}

const EmSoundExchange *em_stream_live_exchanges(unsigned *count, unsigned *dropped)
{
    if (count) *count = s_xlog.n;
    if (dropped) *dropped = s_xlog.dropped;
    return s_xlog.x;
}

const EmSoundExchange *em_stream_live_exchange_tail(unsigned *count)
{
    const unsigned n = s_xlog.tail_n;
    for (unsigned i = 0; i < n; ++i)
        s_xlog.tail_out[i] = s_xlog.tail[(s_xlog.tail_next + XTAIL_MAX - n + i) % XTAIL_MAX];
    if (count) *count = n;
    return s_xlog.tail_out;
}

void em_stream_live_exchanges_clear(void)
{
    s_xlog.n = s_xlog.dropped = s_xlog.tail_n = s_xlog.tail_next = 0;
}

static void xlog_add(void)
{
    EmSoundExchange *e;
    if (s_xlog.n < XLOG_MAX) {
        e = &s_xlog.x[s_xlog.n++];
    } else {
        s_xlog.dropped++;
        e = &s_xlog.tail[s_xlog.tail_next];
    }
    e->vblank = S.globals.d810E90;
    uint64_t h = 0;
    const uint32_t ph = S.ctx.iop ? em_iop_stream_tick_phase(S.ctx.iop) : 0;
    if (S.ctx.iop) em_iop_stream_clock(S.ctx.iop, &h, NULL, NULL);
    e->next_tick = (uint32_t)(((h + ph) / 128u + 1u) * 128u - ph - h);
    unsigned n = 0;
    const uint32_t (*q)[4] = em_sfx_last_exchange(&n);
    e->nsfx = n > EM_SOUND_EXCHANGE_MAX ? EM_SOUND_EXCHANGE_MAX : n;
    memcpy(e->sfx, q, sizeof e->sfx[0] * e->nsfx);
    n = 0;
    q = S.ctx.iop ? em_iop_stream_ee_queue(S.ctx.iop, &n) : NULL;
    e->nstr = n > EM_SOUND_EXCHANGE_MAX ? EM_SOUND_EXCHANGE_MAX : n;
    if (q) memcpy(e->str, q, sizeof e->str[0] * e->nstr);
    if (e == &s_xlog.tail[s_xlog.tail_next] && (e->nsfx || e->nstr)) {
        s_xlog.tail_next = (s_xlog.tail_next + 1) % XTAIL_MAX;
        if (s_xlog.tail_n < XTAIL_MAX) s_xlog.tail_n++;
    }
}

int em_stream_live_field(void)
{
    if (S.fault) return -1;
    if (!S.booted) return 0; /* before 001AAE40's start-up nothing counts */
    /* The vblank handler's D_00810E90 += 1; its wake of the sound thread
     * 001FB0C0, whose 001152B0 runs the SFX sequencer's tick (em_sfx);
     * then the field's IOP work (the tick's RPC 0x64 exchange). */
    S.globals.d810E90 += 1u;
    /* One IOP driver timer for the SFX and the stream commands: the SFX
     * side ticks on the stream backend's clock (its half-lines at this
     * field's start and its tick phase). */
    uint64_t half_lines = 0;
    int sfx;
    if (S.ctx.iop) {
        em_iop_stream_clock(S.ctx.iop, &half_lines, NULL, NULL);
        sfx = em_sfx_field_at(half_lines, em_iop_stream_tick_phase(S.ctx.iop));
    } else {
        sfx = em_sfx_field();   /* no stream backend: the SFX side's own clock */
    }
    if (sfx != 0) return fail("the SFX sequencer's tick (001152D8)");
    if (s_xlog.on) xlog_add();   /* EM_SOUND_DUMP (comparison only) */
    if (em_iop_stream_field(S.ctx.iop) != 0) return fail("the IOP field (RPC 0x64, driver ticks)");
    sound_sample();
    return 0;
}

int em_stream_live_top_sample(void)
{
    if (S.fault) return -1;
    if (S.booted) sound_sample();
    return 0;
}

const EmSoundSample *em_stream_live_sound_sample(void)
{
    return &s_sound_sample;
}

/* 001FB100's workers. */
static int h_001F9CF0(void *ctx, int32_t mode)
{
    (void)ctx;
    (void)mode; /* 001F9CF0 does not read it (em_stream_lanes_original) */
    return em_stream_lanes_001F9CF0(&S.lanes);
}

static int h_00119870(void *ctx, int32_t a0)
{
    (void)ctx;
    em_sfx_output_mode_00119870((int16_t)a0); /* 00119870: D_0027F778 = a0 (sh); em_sfx_bank's */
    return 0;
}

static int h_0011A608(void *ctx, uint64_t mask, int32_t a1, int32_t a2)
{
    (void)ctx;
    return em_stream_lanes_0011A608(&S.lanes, mask, a1, a2);
}

static int h_001FB9F0(void *ctx, int32_t cue, int32_t a1, int32_t a2, int32_t a3)
{
    (void)ctx;
    if (a1 != 0x1000) return -1; /* 001FC6E0 always passes 0x1000 */
    em_sfx_submit_001FB9F0((unsigned)cue, a2, a3);
    return 0;
}

/* Step H, 001FB100 (byte-matched; em_slg_001FB100) over its views: the
 * lanes' D_0028215B (mono), D_00281FD4 (lane 0's voice) and D_002820F4,
 * em_sfx's D_00281B70 / D_00281C30, the settings' D_0081011C and this
 * module's D_00281F30. em_frame calls it only while D_00821058 != 1 (the port's
 * movie flag is 1 or 0), so the translation's own gate sees 0. */
static int step_h_001FB100(void)
{
    EmSlgSoundFrame f;
    memset(&f, 0, sizeof f);
    f.d821058 = 0;
    f.d28215B = S.lanes.state.mono;
    /* D_0081011C, the requested output mode: the settings' sound byte
     * (EmSceneState.d810118[4]; 001AB430 stores 0, the options screen's
     * sound row toggles it). 001FB100 only reads it. */
    f.d81011C = em_scene_state()->d810118[4];
    f.d281FD4 = S.lanes.state.lane[0].voice;
    f.d2820F4 = S.lanes.state.voice_right;
    int32_t requested[48], snapshot[48];
    em_sfx_tables(requested, snapshot);
    memcpy(f.d281B70, requested, 0xC0);
    memcpy(f.d281B70 + 0xC0, snapshot, 0xC0);
    memcpy(f.d281F30, S.d281F30, sizeof f.d281F30);
    const EmSlgSoundWorkers w = {NULL, h_001F9CF0, h_00119870, h_0011A608, h_001FB9F0};
    int rc = em_slg_001FB100(&w, &f);
    S.lanes.state.mono = f.d28215B;
    memcpy(snapshot, f.d281B70 + 0xC0, 0xC0);
    em_sfx_set_snapshot(snapshot);
    memcpy(S.d281F30, f.d281F30, sizeof S.d281F30);
    return rc;
}

int em_stream_live_step_h(void)
{
    if (S.fault) return -1;
    if (!S.booted) return fail("step H before the boot (001F9820)");
    if (enter() < 0) return -1;
    int rc = leave(step_h_001FB100(), "001FB100");
    /* The shared device (em_bgm) is opened for the first playing lane when
     * the startup audio has not opened it (fixtures without the frontend). */
    if (rc == 0 && !S.device &&
        (S.lanes.state.active[0] || S.lanes.state.active[1] || S.lanes.state.active[2])) {
        S.device = 1;
        if (em_bgm_device_rate() == 0 && em_bgm_device_ensure(48000) != 0)
            fprintf(stderr, "stream lanes: no audio device; the streams run silent\n");
    }
    return rc;
}

/* ------------------------------------------------------------ entries */

int em_stream_live_001FA790(int32_t lane, int32_t cue)
{ ENTRY("001FA790", em_stream_lanes_001FA790(&S.lanes, lane, cue)); }
int em_stream_live_001FAAC0(int32_t lane)
{ ENTRY("001FAAC0", em_stream_lanes_001FAAC0(&S.lanes, lane)); }
int em_stream_live_001FAB50(void)
{ ENTRY("001FAB50", em_stream_lanes_001FAB50(&S.lanes)); }
int em_stream_live_001FABB0(void)
{ ENTRY("001FABB0", em_stream_lanes_001FABB0(&S.lanes)); }
int em_stream_live_001FAD70(int32_t lane, int32_t fade, int32_t release)
{ ENTRY("001FAD70", em_stream_lanes_001FAD70(&S.lanes, lane, fade, release)); }
int em_stream_live_001FAE70(int32_t a0)
{ ENTRY("001FAE70", em_stream_lanes_001FAE70(&S.lanes, a0)); }
int em_stream_live_001FAFD0(uint8_t spad3B90, uint8_t spad3B8D)
{ ENTRY("001FAFD0", em_stream_lanes_001FAFD0(&S.lanes, spad3B90, spad3B8D)); }
int em_stream_live_001FD470(int32_t mask)
{ ENTRY("001FD470", em_stream_lanes_001FD470(&S.lanes, mask)); }
int em_stream_live_00119828(int32_t a0, int32_t a1, int32_t a2)
{ ENTRY("00119828", em_stream_lanes_00119828(&S.lanes, a0, a1, a2)); }

/* The four voices 001F9820 holds must stay the SFX driver's reserved
 * stream voices (the boot's check, again after 001F9BF0's 001F9820). */
static int stream_voices_reserved(void)
{
    const EmStreamLanesState *st = &S.lanes.state;
    const int32_t voices[4] = {st->lane[0].voice, st->voice_right, st->lane[1].voice, st->lane[2].voice};
    uint64_t mask = 0;
    for (int i = 0; i < 4; ++i) {
        if (voices[i] < 0 || voices[i] >= 48) return -1;
        mask |= UINT64_C(1) << voices[i];
    }
    return mask == em_sfx_stream_voices() ? 0 : -1;
}

int em_stream_live_001F9B20(void)
{ ENTRY("001F9B20", em_stream_lanes_001F9B20(&S.lanes)); }

/* The movie player's sound object D_002DF800 (00206210's words) and its EE
 * ring D_006FE540 (00206210's a1 / a2: 0x20000 bytes), which the
 * demultiplexer's audio callback fills and 002065D0 sends to the IOP
 * buffer D_00275B4C (docs/IOP_STREAM.md "The PCM input path"). */
enum { MOVIE_OBJECT = 0x002DF800, MOVIE_RING = 0x006FE540, MOVIE_RING_SIZE = 0x20000 };
static EmMovieSoundObject s_movie_object;
static uint8_t s_movie_ring[MOVIE_RING_SIZE];

/* 00206970's SDK calls: FlushCache has nothing to do in the port (no data
 * cache between the ring and the transfer); sceSifSetDma takes one
 * descriptor whose source lies in the ring; sceSifDmaStat is the backend's
 * (em_iop_stream_sif_dma_stat). */
static int w_0010BAA0(void *ctx, int32_t a0)
{
    (void)ctx;
    (void)a0;
    return 0;
}

static int w_0010BBE0(void *ctx, const uint32_t desc[4], int32_t count, int32_t *id)
{
    (void)ctx;
    if (count != 1 || desc[3] != 0 || desc[0] < MOVIE_RING || desc[2] > MOVIE_RING_SIZE ||
        desc[0] - MOVIE_RING > MOVIE_RING_SIZE - desc[2])
        return -1;
    return em_iop_stream_sif_set_dma(S.ctx.iop, s_movie_ring + (desc[0] - MOVIE_RING), desc[1], desc[2], id);
}

static int w_0010BBC0(void *ctx, int32_t id, int32_t *stat)
{
    (void)ctx;
    return em_iop_stream_sif_dma_stat(S.ctx.iop, id, stat);
}

int em_stream_live_movie_leftovers(uint64_t ee[2][2], size_t iop[6][2], size_t *iop_n)
{
    if (!S.booted || !S.ctx.iop)
        return -1;
    ee[0][0] = (uint64_t)(uintptr_t)s_movie_ring;
    ee[0][1] = sizeof s_movie_ring;
    ee[1][0] = (uint64_t)(uintptr_t)&S.bank.load.d2821A0;
    ee[1][1] = sizeof S.bank.load.d2821A0;
    *iop_n = em_iop_stream_pcm_leftovers(S.irx_buffers[2], 0x6000, iop, 6);
    return *iop_n == 6 ? 0 : -1;
}

int em_stream_live_00206210(void)
{
    if (enter() < 0) return -1;
    int32_t result = 0;
    /* 002034C0: 00206210(D_002DF800, D_006FE540, 0x20000, 0x6000), the IOP
     * buffer D_00275B4C (the IRX bring-up's, em_iop_stream_boot_buffers). */
    if (leave(em_stream_lanes_00206210(&S.lanes, &s_movie_object, 0x006FE540, 0x20000, 0x6000,
                                       (int32_t)S.irx_buffers[2], &result), "00206210") < 0)
        return -1;
    return result == 1 ? 0 : fail("00206210: no IOP buffer D_00275B4C");
}

int em_stream_live_00206520(void)
{
    /* D_0081011C, the output-mode byte (the settings' sound byte, as step H reads it). */
    ENTRY("00206520", em_stream_lanes_00206520(&S.lanes, &s_movie_object, em_scene_state()->d810118[4]));
}

int em_stream_live_00206320(void)
{ ENTRY("00206320", em_stream_lanes_00206320(&S.lanes, &s_movie_object)); }

int em_stream_live_002036E0_tail_mute(void)
{ ENTRY("002036E0", em_stream_lanes_002036E0_tail_mute(&S.lanes)); }

int em_stream_live_00207290(int32_t *sent)
{
    int32_t done = 0;
    if (enter() < 0) return -1;
    const int rc = leave(em_stream_lanes_002065D0(&S.lanes, &s_movie_object, &done), "00207290 (002065D0)");
    if (sent) *sent = done;
    return rc;
}

int em_stream_live_00203990(int *ready)
{
    if (!S.booted) return fail("a stream entry before the boot (001F9820)");
    *ready = em_stream_lanes_00206500(&s_movie_object);
    return 0;
}

int em_stream_live_movie_room(uint32_t *bytes)
{
    int32_t sp[4];
    if (!S.booted || S.fault) return -1;
    em_stream_lanes_002063B0(&s_movie_object, MOVIE_OBJECT, sp);
    *bytes = (uint32_t)sp[1] + (uint32_t)sp[3];
    return 0;
}

/* One destination span of 002063B0: the header's rest inside the object
 * (its bytes are not kept: no translated function reads them) or the ring. */
static int movie_span(uint32_t at, const uint8_t *data, uint32_t n)
{
    if (n == 0) return 0;
    if (n <= 0x28u && at >= MOVIE_OBJECT + 4u && at - (MOVIE_OBJECT + 4u) <= 0x28u - n) return 0;
    if (at < MOVIE_RING || n > MOVIE_RING_SIZE || at - MOVIE_RING > MOVIE_RING_SIZE - n || !data)
        return fail("00203E60's copy outside the sound object's header and the movie ring");
    memcpy(s_movie_ring + (at - MOVIE_RING), data, n);
    return 0;
}

int em_stream_live_movie_packet(const uint8_t *data, uint32_t n, uint32_t *taken)
{
    int32_t sp[4];
    uint32_t r = 0;
    *taken = 0;
    if (enter() < 0) return -1;
    em_stream_lanes_002063B0(&s_movie_object, MOVIE_OBJECT, sp);
    /* 00203F40: the whole packet or nothing (its room test is unsigned). */
    if ((uint32_t)sp[1] + (uint32_t)sp[3] >= n) {
        const uint32_t first = n < (uint32_t)sp[1] ? n : (uint32_t)sp[1];
        if (movie_span((uint32_t)sp[0], data, first) < 0 ||
            movie_span((uint32_t)sp[2], data ? data + first : NULL, n - first) < 0) {
            leave(-1, "00203E60");
            return -1;
        }
        r = n;
    }
    if (leave(em_stream_lanes_00206470(&S.lanes, &s_movie_object, r), "00203E60 (00206470)") < 0) return -1;
    *taken = r;
    return 0;
}

int em_stream_live_001F9BF0(void)
{
    if (enter() < 0) return -1;
    if (leave(em_stream_lanes_001F9BF0(&S.lanes), "001F9BF0") < 0) return -1;
    if (stream_voices_reserved() != 0)
        return fail("001F9BF0's 001F9820 took other voices than the SFX driver's reserved stream voices");
    return 0;
}

/* 001FA5A0 writes only the ring slot and the push index (STREAM_LANES.md
 * "Binding notes"): the message service's translation over a view copied
 * from and back to the lanes' storage. */
static int ring_push(int32_t cue)
{
    EmMessageVoiceRing ring;
    memcpy(ring.slots, S.lanes.state.ring, sizeof ring.slots);
    ring.head = S.lanes.state.ring_head;
    if (em_message_voice_ring_push(&ring, cue) != 1) return -1;
    memcpy(S.lanes.state.ring, ring.slots, sizeof ring.slots);
    S.lanes.state.ring_head = ring.head;
    return 0;
}

int em_stream_live_001FA5A0(int32_t cue)
{ ENTRY("001FA5A0", ring_push(cue)); }

/* D_0027CCC0[voice] for 001195A8: the SFX driver owns the records
 * (em_sfx's published +0x00 / +0x22). */
static int bank_voice(void *ctx, int32_t voice, uint16_t *state, uint16_t *handle)
{
    (void)ctx;
    return em_sfx_voice_record(voice, state, handle);
}

/* D_00281D50, the bank handles 001FB9F0 reads (one storage: the sound
 * bank's load state). */
static const int32_t *bank_handles(void)
{
    return S.bank_bound ? S.bank.load.d281D50 : NULL;
}

/* D_002819C0 (one storage: the sound bank library's), for 00116DB8. */
static uint8_t *bank_volumes(void)
{
    return S.bank_bound ? S.bank.lib.d2819C0 : NULL;
}

static int bank_replay_counter(void *ctx, uint32_t *counter)
{
    (void)ctx;
    return em_stream_live_drive_replay_counter(counter);
}

int em_stream_live_bind_sound_bank(const int32_t base[5])
{
    if (S.fault) return -1;
    if (!S.booted) return fail("the sound bank bound before the boot");
    if (em_sound_bank_init(&S.bank, S.ctx.iop, base) != 0) return fail("em_sound_bank_init");
    em_sound_bank_set_voice(&S.bank, bank_voice, NULL);
    /* The comparison-only replay's sound-bank answers ('B' lines), set only. */
    if (S.bank_replay_n &&
        em_sound_bank_set_replay(&S.bank, S.bank_replay, S.bank_replay_n, bank_replay_counter, NULL) != 0)
        return fail("EM_PS2_DRIVE_REPLAY's B lines (out of counter order)");
    S.bank_bound = 1;
    em_sfx_bind_bank_handles(bank_handles); /* 001FB9F0's D_00281D50 */
    em_sfx_bind_bank_volumes(bank_volumes); /* 00116DB8's D_002819C0 */
    return 0;
}

int em_stream_live_001FB370(uint32_t address, const uint8_t *bytes, uint32_t size, uint32_t *result)
{
    if (S.fault) return -1;
    if (!S.bank_bound) return fail("001FB370 before the sound bank was bound");
    if (em_sound_bank_001FB370(&S.bank, address, bytes, size, result) != 0) {
        uint32_t at = 0;
        int32_t code = 0;
        em_sound_bank_failed(&S.bank, &at, &code);
        fprintf(stderr, "stream lanes: 001FB370 faulted at %08X (code %d)\n", (unsigned)at, (int)code);
        return fail("001FB370 (the sound-bank upload)");
    }
    if (em_iop_stream_fault(S.ctx.iop)->code) return fail("001FB370's IOP work");
    return 0;
}

const EmSoundBank *em_stream_live_sound_bank(void)
{
    return S.bank_bound ? &S.bank : NULL;
}

const EmIopStream *em_stream_live_iop(void)
{
    return S.ctx.iop;
}

void em_stream_live_loader_read(uint32_t lsn, uint32_t sectors, int measured)
{
    if (S.booted && S.ctx.iop)
        em_iop_stream_loader_read(S.ctx.iop, lsn, sectors, measured);
}

int em_stream_live_drive_head(uint32_t *sector)
{
    return S.booted && S.ctx.iop ? em_iop_stream_drive_head(S.ctx.iop, sector) : 0;
}

int8_t em_stream_live_active(int lane)
{
    return S.booted && lane >= 0 && lane < EM_STREAM_LANES ? S.lanes.state.active[lane] : 0;
}

const int8_t *em_stream_live_active_bytes(void)
{
    return S.booted && !S.fault ? S.lanes.state.active : NULL;
}

uint8_t em_stream_live_read_phase(void)
{
    return S.booted ? (uint8_t)S.lanes.state.read_phase : 0;
}

const uint8_t *em_stream_live_output_mode(void)
{ return S.booted && !S.fault ? &S.lanes.state.mono : NULL; }

int em_stream_live_log(uint32_t out[9])
{
    if (!S.booted) return 0;
    out[0] = S.globals.d810E90;
    out[1] = (uint8_t)S.lanes.state.read_phase;
    out[2] = (uint8_t)S.lanes.state.read_lane;
    for (int i = 0; i < EM_STREAM_LANES; ++i) {
        out[3 + i] = (uint8_t)S.lanes.state.active[i];
        out[6 + i] = (uint8_t)S.lanes.state.lane[i].load;
    }
    return 1;
}

int em_stream_live_drive_stats(EmIopDriveStats *out, int *ps2_timing)
{
    if (!S.booted || !S.ctx.iop) return 0;
    em_iop_stream_drive_stats(S.ctx.iop, out);
    *ps2_timing = em_iop_stream_ps2_drive_timing(S.ctx.iop);
    return 1;
}

void em_stream_live_drive_report(FILE *out)
{
    EmIopDriveStats d;
    int ps2 = 0;
    if (!em_stream_live_drive_stats(&d, &ps2))
        return;
    fprintf(out, "stream drive: %s: %u reads (%u at host speed); the model's classes: %u contiguous, %u fast "
                 "seeks, %u full seeks; %u with no position; %u outside the measured distances (last %lld); "
                 "%u breaks; %u abandoned\n",
            ps2 ? "PS2 disc-drive timing on" : "host speed", d.reads, d.host_speed, d.by_fields[0],
            d.by_fields[2], d.by_fields[6], d.no_position, d.unmeasured, (long long)d.last_unmeasured, d.breaks,
            d.abandoned);
    /* The rule for the first read after a module-loader read runs with the
     * switch only; the host-speed line stays as it was. */
    if (ps2)
        fprintf(out, "stream drive: %u first reads after a module-loader read (%u seek fields), %u of them after a "
                     "load no capture measured\n",
                d.after_loader, (unsigned)EM_IOP_SEEK_AFTER_LOADER_READ, d.after_loader_unmeasured);
    /* The SIF DMA's first status query (switch on only: the sound-bank
     * upload, IOP_STREAM.md "The sound-bank transfer"). */
    if (ps2)
        fprintf(out, "stream drive: %u SIF DMA transfers of the measured 0x%X bytes pending at their first status "
                     "query, %u of another size done at their first query (unmeasured)\n",
                d.sif_dma, (unsigned)EM_IOP_SIF_DMA_MEASURED_SIZE, d.sif_dma_unmeasured);
    /* The comparison-only drive replay (EM_PS2_DRIVE_REPLAY), set only. */
    if (S.replay_n) {
        EmIopDriveReplayStats r;
        uint32_t unused = 0;
        em_iop_stream_drive_replay_stats(S.ctx.iop, &r);
        for (uint32_t i = 0; i < S.replay_n; ++i)
            unused += !S.replay[i].served;
        fprintf(out, "stream drive: replay: %u of %u recorded reads served (%u of them other than the model, "
                     "%u at a counter other than the recording's), "
                     "%u reads with no recorded entry (the model), %u of them inside the recorded span (last counter %u "
                     "sector %u), %u entries not reached\n",
                r.served, r.entries, r.differed, r.near, r.missed, r.missed_in_span, r.last_missed_counter,
                r.last_missed_sector, unused);
        for (uint32_t i = 0; i < r.missed_in_span && i < EM_IOP_REPLAY_MISSES_KEPT; ++i)
            fprintf(out, "stream drive: replay: no recorded entry for the read at the recording's counter %u, "
                         "sector %u, count %u\n",
                    r.first_missed[i][0], r.first_missed[i][1], r.first_missed[i][2]);
        for (uint32_t i = 0, k = 0; i < S.replay_n && k < EM_IOP_REPLAY_MISSES_KEPT; ++i)
            if (!S.replay[i].served && S.replay[i].counter <= r.last_missed_counter) {
                fprintf(out, "stream drive: replay: recorded entry not taken: counter %u, sector %u, count %u, "
                             "%u fields\n",
                        S.replay[i].counter, S.replay[i].sector, S.replay[i].count, S.replay[i].fields);
                ++k;
            }
    }
    /* The sound-bank transfers' recorded answers ('B' lines), set only. */
    if (S.bank_replay_n) {
        EmSoundBankReplayStats b;
        uint32_t unused = 0;
        em_sound_bank_replay_stats(S.bank_bound ? &S.bank : NULL, &b);
        for (uint32_t i = 0; i < S.bank_replay_n; ++i)
            unused += !S.bank_replay[i].served;
        fprintf(out, "stream drive: bank replay: %u of %u recorded sound-bank loads served (%u at a counter "
                     "other than the recording's, %u with the recording's 001FB370 calls), %u answers (%u "
                     "other than the model's), %u entries broken, %u loads with no recorded entry, %u entries "
                     "not reached\n",
                b.loads, S.bank_replay_n, b.near, b.calls_equal, b.answers, b.differed, b.broken, b.missed,
                unused);
        for (uint32_t i = 0; i < b.missed && i < 4; ++i)
            fprintf(out, "stream drive: bank replay: no recorded entry for the load at the recording's counter %u, "
                         "%u records\n", b.first_missed[i][0], b.first_missed[i][1]);
    }
}

int32_t em_stream_live_cue(int lane)
{
    return S.booted && lane >= 0 && lane < EM_STREAM_LANES ? S.lanes.state.cue[lane] : 0;
}

void em_stream_live_mix(float *out, int frames, int device_rate)
{
    EmIopStream *iop = atomic_load_explicit(&s_mixer, memory_order_acquire);
    if (iop) em_iop_stream_mix(iop, out, frames, device_rate);
}

int em_stream_live_mix_bus(int32_t (*bus)[2][2][2], int16_t (*input)[2], int frames, int device_rate,
                           EmIopEvolChange *changes, int max_changes)
{
    EmIopStream *iop = atomic_load_explicit(&s_mixer, memory_order_acquire);
    return iop ? em_iop_stream_mix_bus_input(iop, bus, input, frames, device_rate, changes, max_changes) : 0;
}
