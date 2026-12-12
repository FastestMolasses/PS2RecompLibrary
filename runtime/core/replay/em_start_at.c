/*
 * Origin: extermination-port/src/game/em_start_at.c @ 61ae64aa
 * Status: reference
 * Adapt:  See em_start_at.h. Set SAVE_DIR and the slot file name to your game's, replace k_points with
 *         your own start points, and keep the refusal list (fixture_set) in step with your test
 *         switches. Depends on port modules that are not in the library; it will not compile alone.
 * Changed in this copy: SAVE_DIR and the slot file name are placeholders (<SAVE_DIR>,
 * <SLOT_FILE>): the game's save names are not reproduced.
 * (PS2RecompLibrary copy: not compiled or tested here. #include paths are the port's
 *  ("game/...", "em_*.h"); map them to runtime/core/<service>/ and runtime/include/.
 *  See knowledge/ps2/memory_card_and_saves.md.)
 */
/* EM_START_AT=<name> (em_start_at.h; docs/STARTUP.md "Developer switches"). */
#define _POSIX_C_SOURCE 200809L
#include "game/em_effects_live.h"
#include "game/em_memcard.h"
#include "game/em_start_at.h"
#include "game/em_status_background.h"
#include "game/em_area11_interaction_host.h"
#include "game/em_status_models.h"
#include "game/em_frame.h"
#include "game/em_random.h"
#include "em_input.h"
#include "game/em_scene_bindings.h"
#include "game/em_stream_live.h"
#include "game/em_task.h"


#include <dirent.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

#define START_SAVES "build/start_saves"
#define SAVE_DIR "<SAVE_DIR>"
#define BLOCK 0x640u
#define MAX_FILES 16

/* The start points tools/build_start_saves.py builds, with the area byte
 * D_00810700 +0 of each one's slot (docs/SAVE_GAME.md section 7). */
static const struct {
    const char *name;
    uint8_t area;
} k_points[] = {
    {"area01", 0x01},
    {"area00", 0x00},
    {"area01-revisit", 0x01},
    {"area02", 0x02},
    {"a02_01", 0x02},
    {"a02_02", 0x02},
    {"a02_03", 0x02},
    {"a02_04", 0x02},
    {"a02_05", 0x02},
    {"a01_03", 0x01},
    {"a01_05", 0x01},
    {"a01_s7", 0x01},
    {"a01_07", 0x01},
    {"a00_01", 0x00},
    {"a00_04", 0x00},
    {"a01r_01", 0x01},
    /* the middle of the route to the first boss (lane C1) */
    {"area22", 0x16},
    {"a22_01", 0x16},
    {"a22_02", 0x16},
    {"a01u", 0x01},
    {"a01u_01", 0x01},
    {"a01u_02", 0x01},
    {"a01u_s0", 0x01},
    {"area06", 0x06},
    {"a06_01", 0x06},
    {"a06_02", 0x06},
    {"a06_03", 0x06},
    {"a06_04", 0x06},
    {"a06_05", 0x06},
    {"a06b", 0x06},
    {"a06b_01", 0x06},
    {"a01v", 0x01},
    {"a01v_01", 0x01},
    {"a01v_02", 0x01},
    {"a22b", 0x16},
    {"a22b_01", 0x16},
    {"a04_00", 0x04},
    {"a04_01", 0x04},
    {"a04_02", 0x04},
    {"a04_03", 0x04},
    {"a04_04", 0x04},
    {"a04_05", 0x04},
    {"a04b_00", 0x04},
    {"a04b_01", 0x04},
    {"a04b_02", 0x04},
    {"a04b_03", 0x04},
    {"a04b_04", 0x04},
    {"boss", 0x04},
    {"area13", 0x0D},
    {"a13_01", 0x0D},
    {"a13_02", 0x0D},
    {"a13_03", 0x0D},
    {"a13_04", 0x0D},
    {"a13_05", 0x0D},
    /* AREA13's second load (lane M1) */
    {"a13b_01", 0x0D},
    {"a13b_02", 0x0D},
    {"a13b_03", 0x0D},
    {"a13b_04", 0x0D},
    {"a13b_05", 0x0D},
    {"a13c_00", 0x0D},
    {"a13c_01", 0x0D},
    {"a13c_02", 0x0D},
    {"a13c_03", 0x0D},
    {"a13c_04", 0x0D},
    {"a13c_05", 0x0D},
    {"a13c_06", 0x0D},
    {"a13d_00", 0x0D},
    {"a13d_01", 0x0D},
    {"a13d_02", 0x0D},
    {"a13d_03", 0x0D},
    {"a13d_04", 0x0D},
    {"a13d_05", 0x0D},
    {"a13d_06", 0x0D},
    {"a13d_07", 0x0D},
    /* AREA15 and AREA03 (lane K1) */
    {"area15", 0x0F},
    {"a15_00", 0x0F},
    {"a15b_00", 0x0F},
    {"a15b_01", 0x0F},
    {"a15b_02", 0x0F},
    {"a15b_03", 0x0F},
    {"a15b_04", 0x0F},
    {"a03_00", 0x03},
    /* AREA03 subs 1 and 2, AREA04 sub 1 (lane N1) */
    {"a03b_00", 0x03},
    {"a03b_01", 0x03},
    {"a03b_02", 0x03},
    {"a03b_03", 0x03},
    {"a03b_04", 0x03},
    {"a03b_05", 0x03},
    {"a03b_06", 0x03},
    {"a03c_00", 0x03},
    {"a03c_01", 0x03},
    {"a03c_02", 0x03},
    {"a03c_03", 0x03},
    {"a04c_00", 0x04},
    {"a04c_01", 0x04},
    {"a04c_02", 0x04},
    {"a03d_00", 0x03},
    {"a03d_01", 0x03},
    {"a04d_00", 0x04},
    {"a04d_01", 0x04},
    {"a04d_02", 0x04},
    {"a04e_00", 0x04},   /* lane FIN-CAPS round 7: the built cards of route_a04e */
    {"a04e_01", 0x04},
    {"a02c_00", 0x02},   /* lane FIN-CAPS round 18: route_a02c's built cards, missing here until now */
    {"a02c_01", 0x02},
    /* AREA19 (lane J1; area byte 0x13) */
    {"area19", 0x13},
    {"a19_01", 0x13},
    {"a19_02", 0x13},
    {"a19b_01", 0x13},
    {"a19b_02", 0x13},
    {"a19c_00", 0x13},
    {"a19c_01", 0x13},
    {"a19c_02", 0x13},
    {"a19c_03", 0x13},
    {"a19c_04", 0x13},
    {"a19c_05", 0x13},
    {"a19c_06", 0x13},
    {"a19c_07", 0x13},
    {"a19d_00", 0x13},
    {"a19d_01", 0x13},
    {"a19d_02", 0x13},
    {"a19d_03", 0x13},
    {"a19d_04", 0x13},
    {"a19d_05", 0x13},
    {"a19d_06", 0x13},
    {"a19d_07", 0x13},
    {"a19d_08", 0x13},
    {"a19d_09", 0x13},
    {"a19d_10", 0x13},
    {"a19d_11", 0x13},
    {"a19d_12", 0x13},
    {"a19d_13", 0x13},
    {"a19d_14", 0x13},
    {"a19d_15", 0x13},
    {"a19d_16", 0x13},
    {"a19d_17", 0x13},
    {"a19d_18", 0x13},
    {"a19d_19", 0x13},
    {"a19d_20", 0x13},
    /* AREA08 and AREA07 sub 0 (lane P1) */
    {"a08_00", 0x08},
    {"a08_01", 0x08},
    {"a08_02", 0x08},
    {"a08_03", 0x08},
    {"a08_04", 0x08},
    {"a08_05", 0x08},
    {"a08_06", 0x08},
    {"a07_00", 0x07},
    {"a07b_00", 0x07},
    {"a07b_01", 0x07},
    {"a07b_02", 0x07},
    {"a07b_03", 0x07},
    {"a07b_04", 0x07},
    {"a07b_05", 0x07},
    {"a07b_06", 0x07},
    {"a07b_07", 0x07},
    /* constructed start k01: AREA00 sub 2 to AREA14 (lane P14) */
    {"k01_01", 0x00},
    {"k01_02", 0x00},
    {"area14k", 0x0E},
    /* the weapon sights (lane PORT-SIGHTS): g67's start with a sight fitted */
    {"sight_zoom", 0x10},
    {"sight_night", 0x10},
    {"sight_delta", 0x10},
    {"sight_interceptor", 0x10},
    {"sight_missile", 0x10},
    {"sight_missile_a22", 0x16},
    {"sight_upper", 0x06},
    {"k01_03", 0x0E},
    {"k01_04", 0x0E},
    {"k01_05", 0x0E},
    /* AREA17 from the guided run's takes (lane PORT-LIVE2, tools/capture_from_take.py): the
     * source state of g46 (g45's end: entry 0), g47 and g48; g45 (g44's end, AREA14 entry 1:
     * lane PORT-CHAIN's chained start, the area change into AREA17 then a real one) */
    {"g45", 0x0E},
    /* AREA14 / AREA18 from the guided run's takes (lane PORT-A18A14, route_g18): the source state
     * of g40 (g39's end) and g41 (g40's end), AREA14 in play: tools/guided_chain.py g18's start;
     * g42 (g41's end: AREA18 entry 0 at its arrival), g43 (g42's end: AREA14 entry 1), g44 (g43's
     * end: AREA18 entry 0) */
    {"g40", 0x0E},
    {"g41", 0x0E},
    /* g39 (g38's end, AREA14 sub 0 in play, the 0x33 face ahead; route_g39): tools/guided_chain.py
     * g39's start (lane FIN-CAPS round 17: the face climb's branch, K7) */
    {"g39", 0x0E},
    {"g42", 0x12},
    {"g43", 0x0E},
    {"g44", 0x12},
    {"g46", 0x11},
    {"g47", 0x11},
    {"g48", 0x11},
    /* AREA16 from the guided run's takes (lane PORT-LIVE-A16): the source state of g61 (g60's end:
     * sub 0 entry 0), g62 (sub 0) and g63 .. g67 (sub 1); g60 (g59's end, AREA06 sub 1: lane
     * PORT-CHAIN's chained start into AREA16); g59 (g58's end, AREA01 sub 1 entry 6: lane
     * PORT-A01S1's chained start, one area earlier; route_g59) */
    {"g59", 0x01},
    {"g60", 0x06},
    {"g61", 0x10},
    {"g62", 0x10},
    {"g63", 0x10},
    {"g64", 0x10},
    {"g65", 0x10},
    {"g66", 0x10},
    {"g67", 0x10},
    /* After the cable (lane PORT-CHAIN2, route_g49): the source state of g49 (g48's end, AREA11
     * entry 3 in play after the cable ride's scene) .. g58 (g57's end, AREA04 sub 1): the chained
     * start g11 (tools/guided_chain.py) and the later takes' cards */
    {"g49", 0x0B},
    {"g50", 0x01},
    {"g51", 0x02},
    {"g52", 0x04},
    {"g53", 0x03},
    {"g54", 0x03},
    {"g55", 0x03},
    {"g56", 0x13},
    {"g57", 0x13},
    {"g58", 0x04},
    /* The endgame (lane PORT-LIVE-A2021, route_g20): the source state of g72 (g71's end, AREA13
     * entry 7: the chained start g20), g73 (g72's end, AREA04 sub 1 entry 7), g74 and g75 (AREA20),
     * g76 .. g80 (AREA21) */
    {"g72", 0x0D},
    {"g73", 0x04},
    {"g74", 0x14},
    {"g75", 0x14},
    {"g76", 0x15},
    {"g77", 0x15},
    {"g78", 0x15},
    {"g79", 0x15},
    {"g80", 0x15},
};

/* The area of start point <name>. A constructed test card x_<tag>_<base> (lane FIN-C's arsenal
 * cards, tools/finc_arsenal.py: a start point's own state with the listed equipment bytes
 * patched, a test aid, never evidence) has its base's area. 0xFF: no such point. */
static unsigned point_area(const char *name, const char **canonical)
{
    const char *base = name;
    if (strncmp(name, "x_", 2) == 0) {
        const char *u = strchr(name + 2, '_');
        if (!u || u == name + 2 || strlen(name) >= 64) return 0xFFu;
        base = u + 1;
    }
    for (unsigned i = 0; i < sizeof k_points / sizeof k_points[0]; ++i)
        if (strcmp(k_points[i].name, base) == 0) {
            if (canonical) *canonical = base == name ? k_points[i].name : name;
            return k_points[i].area;
        }
    return 0xFFu;
}

static struct {
    int checked, on, report;
    const char *name;
    char root[512];
} s;

/* EM_START_AT_PAD=<file>: a recorded pad script (the level smoke's EMA1
 * format: "EMA1 1 <frames> <gap>", then "<frame> <buttons hex> <lx> <ly>"
 * rows in frame order) played from control as the whole pad. */
enum { PAD_MAX = 65536 };   /* a guided chain's takes together (g16: over 4096 rows) */
typedef struct { int f; uint16_t buttons; uint8_t lx, ly; } PadRow;
enum { PATH_MAX_ROWS = 240000 };
static struct {
    int loaded, active, done;
    unsigned count, last, start;
    PadRow row[PAD_MAX];
    EmPadState now;
    /* EM_START_AT_PATH=<file>: the recording's player x, z per frame; the
     * stick then steers toward the recorded position a few frames ahead
     * (camera-relative, at the recorded stick's magnitude), so the route
     * survives a loaded camera that differs from the recording's. */
    unsigned path_count, hold;
    float last_pos[2];         /* the player's x, z at the previous step */
    int t;                     /* the script's clock (frames since control) */
    /* EM_START_AT_RAND=<hex>: the recording's rand() state word at the
     * beat's source state (*D_0024295C + 0x58), put in place at control
     * (comparison only, as EM_RAND_REPLAY: the creatures then draw the
     * recording's stream from the beat's start). */
    int rand_set;
    uint32_t rand_state;
    /* EM_START_AT_COUNTER0=<counter> (comparison only, with the drive replay
     * EM_PS2_DRIVE_REPLAY: IOP_STREAM.md "Guided takes"): the recording's
     * main-loop counter at script frame 0; each frame maps the run's counter
     * onto counter + the script's frame, so a read keys on the recording's. */
    int counter0_set;
    uint32_t counter0;
    /* EM_START_AT_FADE=<level 0..255>: the transition level at the
     * recording's row 0 (D_0028A9A0 +4; 0 when no fade runs there). A
     * loaded game fades in with the player's input refused; the script's
     * row 0 waits for the same level, and the recording's rand() word is
     * put in place then, so the world's draws start with the script. */
    int fade_given, fade_wait;
    unsigned fade_level;
    /* EM_START_AT_SCENE_WAIT=1 (comparison only): after the fade, the script's row 0 also waits
     * while 0x70003B8D is not 0: a scene the card's LOAD GAME runs that the recording's source
     * state had already played (the guided g72's end: AREA04 sub 1 entry 7, the lift [10]'s
     * arrival scene, recorded in g72 rows 9404 .. 9662, runs again from a card there). */
    int scene_given, scene_wait;
    /* EM_START_AT_RANDS=<file> ("f state" lines, f increasing): the
     * recording's state word at those script frames (comparison only). */
    unsigned rands, rand_next;
    struct { int f; uint32_t state; } rand_at[PATH_MAX_ROWS];
    /* EM_START_AT_RESTORE=<ram image>:<f>:<clock>[,...]: at that script frame the
     * hall bugs, the items' glow timers and the NPC's face take the image's
     * bytes and 0x70003B68 the recording's value (the actors' staggered
     * periods read it; comparison only; em_scene_restore_bugs). */
    const char *restore;
    int restore_f;
    unsigned restore_clock;
    /* EM_START_AT_CLOCK=<f>:<hex>: at that script frame 0x70003B68 takes the
     * recording's value (the actors' staggered periods read its parity; a
     * card's load counts other frames than the recording's; comparison only). */
    int clock_f, clock_set;
    unsigned clock_value;
    /* EM_START_AT_CLOCKS=<file> ("f hex" lines, f increasing): the
     * recording's world clock 0x70003B68 at those script frames; the clock
     * and its twin D_00810750 move by the same difference, as em_replay.c's
     * per-tick clock column (comparison only: tools/guided_chain.py). The
     * first one (the card's row 0) differs: the card's LOAD GAME restores
     * D_00810750 from the save (the recording's source state, the frame
     * before row 0), while the scratchpad clock, which no save holds, counts
     * from the port's boot (0; a LOAD GAME from the title runs no gameplay
     * frame before the card's load). The clock then holds exactly the
     * gameplay frames the port ran after the load (g20's card replays the
     * lift's arrival scene: 261), which the recording never ran, so
     * D_00810750 gives those back and the clock takes the recording's value.
     * Later ones move both, as the original's gameplay frame (001AE5E0 /
     * 001AE6B0) counts both. */
    unsigned clocks, clock_next, clock_started;
    struct { int f; uint32_t value; } clock_at[PATH_MAX_ROWS];
    /* EM_START_AT_SYNC=<byte address>:<value>:<f>: when that progress byte
     * first holds the value the script's clock is set to f (a scripted
     * stretch started off the recording's frame keeps the recording's rows
     * after it; comparison only). */
    unsigned sync_address, sync_value;
    int sync_f, sync_done;
    unsigned sync_counter;
    /* EM_START_AT_LOADS=<file> ("area sub room f" lines): a load the host
     * drive ends earlier than the recording's: when the fade-in after that
     * load starts, the script's clock is the recording's row f (comparison
     * only: the rows after a load keep the world's frames). */
    unsigned loads, load_next;
    struct { unsigned key; int f; } load_at[64];
    /* EM_START_AT_PHASES=<file> (one f per line, increasing): the recording's
     * first row after each of its load segments (phase L: D_00275BD8 != 0 or
     * the slot-0 task's +9 == 5, em_replay.c's rule and take.rec's): when the
     * port's own load segment ends the script's clock is the next f within 400
     * frames (a recorded f more than 400 behind is skipped, one more than 400
     * ahead waits: a load one side has and the other not; both reported).
     * As em_replay.c's segment sync, for a chain of takes that crosses loads
     * (comparison only: tools/guided_chain.py). */
    unsigned phases, phase_next, phase_counter_prev;
    int phase_was_load;
    int phase_at[512];
    /* EM_START_AT_RAW=<a>-<b>[,...]: script frames with no steering, the
     * recorded stick as it is (a hang's hand-over-hand turns on the stick). */
    unsigned raw_count;
    int raw[16][2];
    /* EM_START_AT_MARKS: the script frames to report the block at. */
    unsigned mark_count, mark_next;
    int mark[64];
    float path[PATH_MAX_ROWS][2];
    float path_yaw[PATH_MAX_ROWS];
    int path_has_yaw;
    unsigned turn;             /* frames spent turning for the coming press */
    /* EM_START_AT_FINE=1: the finer press and stop steering (a released walk
     * slides two units; AREA13's ladders and door edges want 0.3 and 0.03):
     * tools/mid_route_beats.py sets it for AREA13's later beats. */
    int fine;
    /* EM_START_AT_FRAMES=1: the script's clock follows the engine's frames
     * where the frontend steps no hook, and a hook at a frame's end
     * delivers the pad the next frame reads (comparison only:
     * tools/guided_chain.py; docs/STARTUP.md). The hook runs at the world
     * frame's head (001AE5E0 / 001AE6B0) in play, and at the frame's end
     * where no world frame runs (frame-machine states 3 and 5, a status
     * page): the head hook labels its own frame t, the end hook the next
     * frame. A status page's open (the r == 2 frame and state 3's step 0)
     * and its close (state 5) step neither, so without this the clock
     * falls two frames behind the recording at the open and is set again
     * only at a page load's anchor; and an end hook's pad (rows f <= t - 2)
     * reached the page a frame sooner than a head hook's does, so the
     * page closed a frame early (g46 row 2278). EM_START_AT_FRAMES=2 also
     * counts a load's frames (every frame between two steps while the
     * engine counter runs on): a pad indexed by engine frame from control,
     * the effective pad tools/beat_card_proof.py replays. */
    int frames, frames_seen;
    unsigned frames_prev;
    /* What the frames since the last step held (em_start_at_frame_tail,
     * every engine frame's tail): a load (phase L) and the ending's task
     * (slot 0 +9 == 3, 001AD740). A gap of more than 8 frames in the ending
     * with no load is the ending's own frames that draw nothing (state 0
     * and state 1's 0x30 wait: 49 frames, rows 8244 .. 8292 of take g80),
     * which the recording has as rows: the clock counts them (lane ENDING,
     * docs/FINISH_LINE.md L13). Before, EM_START_AT_PHASES read them as a
     * load it could not anchor, the labels ran 49 behind through the
     * credits, and the drive replay's counter missed module 0x37's reads. */
    int gap_load, gap_ending;
    /* The frame whose start first saw the load over (the tail after the
     * last load frame, + 1): the recording's first row after its load
     * stands for that frame. In the ending the first step after module
     * 0x37's load comes later (picture 1's first draw, two frames on), so
     * EM_START_AT_PHASES anchors the frame the load ended, not the step. */
    int tail_load_prev;
    unsigned load_end_frame;
} pad;

static int refuse(const char *why, const char *detail)
{
    fprintf(stderr, "EM_START_AT=%s refused: %s%s%s\n", getenv("EM_START_AT"), why, detail ? ": " : "",
            detail ? detail : "");
    return -1;
}

/* ---- SHA-256 (FIPS 180-4), for the card files start.json lists ---- */
static const uint32_t k_sha[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
};

static uint32_t ror(uint32_t x, unsigned n) { return x >> n | x << (32 - n); }

static void sha_block(uint32_t h[8], const uint8_t *p)
{
    uint32_t w[64];
    for (unsigned i = 0; i < 16; ++i)
        w[i] = (uint32_t)p[4 * i] << 24 | (uint32_t)p[4 * i + 1] << 16 | (uint32_t)p[4 * i + 2] << 8 | p[4 * i + 3];
    for (unsigned i = 16; i < 64; ++i) {
        const uint32_t s0 = ror(w[i - 15], 7) ^ ror(w[i - 15], 18) ^ (w[i - 15] >> 3);
        const uint32_t s1 = ror(w[i - 2], 17) ^ ror(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], k = h[7];
    for (unsigned i = 0; i < 64; ++i) {
        const uint32_t t1 = k + (ror(e, 6) ^ ror(e, 11) ^ ror(e, 25)) + ((e & f) ^ (~e & g)) + k_sha[i] + w[i];
        const uint32_t t2 = (ror(a, 2) ^ ror(a, 13) ^ ror(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
        k = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += k;
}

static void sha256_hex(const uint8_t *data, size_t size, char out[65])
{
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    size_t i = 0;
    for (; i + 64 <= size; i += 64) sha_block(h, data + i);
    uint8_t tail[128] = {0};
    const size_t rest = size - i;
    memcpy(tail, data + i, rest);
    tail[rest] = 0x80;
    const size_t n = rest < 56 ? 64 : 128;
    const uint64_t bits = (uint64_t)size * 8u;
    for (unsigned j = 0; j < 8; ++j) tail[n - 1 - j] = (uint8_t)(bits >> (8 * j));
    sha_block(h, tail);
    if (n == 128) sha_block(h, tail + 64);
    for (unsigned j = 0; j < 8; ++j) snprintf(out + 8 * j, 9, "%08x", h[j]);
}

/* ---- files ---- */
static uint8_t *read_file(const char *path, size_t *size)
{
    struct stat st;
    if (lstat(path, &st) != 0 || !S_ISREG(st.st_mode) || st.st_size > 0x800000) return NULL;
    FILE *in = fopen(path, "rb");
    if (!in) return NULL;
    uint8_t *b = malloc((size_t)st.st_size + 1);
    const size_t got = b ? fread(b, 1, (size_t)st.st_size, in) : 0;
    fclose(in);
    if (!b || got != (size_t)st.st_size) {
        free(b);
        return NULL;
    }
    b[got] = 0;
    *size = got;
    return b;
}

/* Every regular file below dir (relative names, at most MAX_FILES), names
 * beginning with '.' skipped as the card's own view skips them
 * (em_memcard's GetDir). -1 on a symlink, another file type or too many. */
static int list_files(const char *dir, const char *rel, char names[][128], int *n)
{
    DIR *d = opendir(dir);
    if (!d) return -1;
    struct dirent *e;
    int rc = 0;
    while (rc == 0 && (e = readdir(d)) != NULL) {
        if (e->d_name[0] == '.') continue;
        char path[1024], name[128];
        struct stat st;
        snprintf(path, sizeof path, "%s/%s", dir, e->d_name);
        if ((size_t)snprintf(name, sizeof name, "%s%s%s", rel, rel[0] ? "/" : "", e->d_name) >= sizeof name ||
            lstat(path, &st) != 0) {
            rc = -1;
        } else if (S_ISDIR(st.st_mode)) {
            rc = list_files(path, name, names, n);
        } else if (S_ISREG(st.st_mode) && *n < MAX_FILES) {
            snprintf(names[(*n)++], 128, "%s", name);
        } else {
            rc = -1;
        }
    }
    closedir(d);
    return rc;
}

/* ---- start.json (the builder's output; only the fields read here) ---- */
static const char *skip_ws(const char *p)
{
    while (*p == ' ' || *p == '\n' || *p == '\r' || *p == '\t') ++p;
    return p;
}

/* After `"key":` at the top level or inside the object starting at from. */
static const char *value_of(const char *from, const char *key)
{
    char pat[64];
    snprintf(pat, sizeof pat, "\"%s\"", key);
    const char *p = strstr(from, pat);
    if (!p) return NULL;
    p = skip_ws(p + strlen(pat));
    return *p == ':' ? skip_ws(p + 1) : NULL;
}

static const char *string_at(const char *p, char *out, size_t size)
{
    if (!p || *p != '"') return NULL;
    size_t n = 0;
    for (++p; *p && *p != '"'; ++p) {
        if (*p == '\\' || n + 1 >= size) return NULL;
        out[n++] = *p;
    }
    if (*p != '"') return NULL;
    out[n] = 0;
    return p + 1;
}

static int floats_at(const char *p, double v[3])
{
    if (!p || *p != '[') return -1;
    ++p;
    for (int i = 0; i < 3; ++i) {
        char *end;
        v[i] = strtod(skip_ws(p), &end);
        if (end == p) return -1;
        p = skip_ws(end);
        if (*p != (i < 2 ? ',' : ']')) return -1;
        ++p;
    }
    return 0;
}

static float f32_at(const uint8_t *b, unsigned offset)
{
    float v;
    memcpy(&v, b + offset, 4);
    return v;
}

static int check_card(const char *card)
{
    char path[1024], text_name[64], folder[16];
    size_t size;
    snprintf(path, sizeof path, "%s/start.json", card);
    char *json = (char *)read_file(path, &size);
    if (!json) return refuse("the start-point card is not built (make start-saves)", path);
    int rc = -1;
    const char *files = value_of(json, "files");
    const char *pose = value_of(json, "load_pose");
    const char *cardv = value_of(json, "card");
    char head_hex[40];
    double position[3], rotation[3];
    if (!string_at(value_of(json, "name"), text_name, sizeof text_name) || strcmp(text_name, s.name) != 0) {
        refuse("start.json is not this start point's", path);
    } else if (!cardv || !string_at(value_of(cardv, "folder"), folder, sizeof folder) ||
               strcmp(folder, "slot1") != 0) {
        refuse("start.json's card is not slot1 (port 0)", path);
    } else if (!pose || floats_at(value_of(pose, "position"), position) ||
               floats_at(value_of(pose, "rotation"), rotation)) {
        refuse("the card is stale: start.json has no load pose (save2 round 4); rebuild with make start-saves",
               path);
    } else if (!string_at(value_of(json, "block_head"), head_hex, sizeof head_hex) || strlen(head_hex) != 32) {
        refuse("start.json has no block head", path);
    } else if (!files || *files != '{') {
        refuse("start.json lists no files", path);
    } else {
        rc = 0;
    }
    /* The files start.json lists, each with its SHA-256, and no others. */
    char listed[MAX_FILES][128], found[MAX_FILES][128];
    int nlisted = 0, nfound = 0;
    uint8_t *slot = NULL;
    if (rc == 0) {
        const char *p = skip_ws(files + 1);
        while (rc == 0 && *p != '}') {
            char name[128], hex[72];
            p = string_at(p, name, sizeof name);
            p = p ? skip_ws(p) : NULL;
            if (!p || *p != ':' || !(p = string_at(skip_ws(p + 1), hex, sizeof hex)) || strlen(hex) != 64 ||
                nlisted >= MAX_FILES) {
                rc = refuse("start.json's file list is not the builder's", path);
                break;
            }
            snprintf(listed[nlisted++], 128, "%s", name);
            char file[1024], got[65];
            snprintf(file, sizeof file, "%s/slot1/%s", card, name);
            uint8_t *bytes = read_file(file, &size);
            if (!bytes) {
                rc = refuse("a card file start.json lists is missing (or not a regular file)", file);
                break;
            }
            sha256_hex(bytes, size, got);
            if (strcmp(got, hex) != 0) {
                free(bytes);
                rc = refuse("the card is stale: a file's SHA-256 is not the one start.json records "
                            "(rebuild with make start-saves)", file);
                break;
            }
            if (strcmp(name, SAVE_DIR "/<SLOT_FILE>.00") == 0 && size == BLOCK) slot = bytes;
            else free(bytes);
            p = skip_ws(p);
            if (*p == ',') p = skip_ws(p + 1);
        }
    }
    if (rc == 0) {
        snprintf(path, sizeof path, "%s/slot1", card);
        if (list_files(path, "", found, &nfound) != 0 || nfound != nlisted) {
            rc = refuse("slot1 holds other files than start.json lists, or a symlink", path);
        } else {
            for (int i = 0; i < nfound && rc == 0; ++i) {
                int hit = 0;
                for (int j = 0; j < nlisted; ++j) hit |= strcmp(found[i], listed[j]) == 0;
                if (!hit) rc = refuse("slot1 holds a file start.json does not list", found[i]);
            }
        }
    }
    if (rc == 0) {
        struct stat st;
        snprintf(path, sizeof path, "%s/slot2", card);
        nfound = 0;
        if (lstat(path, &st) != 0 || !S_ISDIR(st.st_mode) || list_files(path, "", found, &nfound) != 0 ||
            nfound != 0)
            rc = refuse("slot2 is not an empty folder", path);
    }
    if (rc == 0 && !slot) rc = refuse("the slot " SAVE_DIR "/<SLOT_FILE>.00 is not one 0x640-byte block", card);
    if (rc == 0) {
        unsigned sum = 0, area = 0xFFu;
        for (unsigned i = 0; i < BLOCK; ++i) sum += slot[i];
        area = point_area(s.name, NULL);
        int head_ok = 1;
        for (unsigned i = 0; i < 15; ++i) {
            unsigned v;
            head_ok &= sscanf(head_hex + 2 * i, "%2x", &v) == 1 && v == slot[i];
        }
        if ((sum & 0xFFu) != 0) rc = refuse("the slot's check byte +0x63F does not make the block sum to zero", card);
        else if (slot[0] != area) rc = refuse("the slot's area byte D_00810700 is not this start point's area", card);
        else if (!head_ok || slot[0xF] != 1)
            rc = refuse("the slot's head is not start.json's block head with +0xF = 1", card);
        else if (f32_at(slot, 0x10) != (float)position[0] || f32_at(slot, 0x14) != (float)position[1] ||
                 f32_at(slot, 0x18) != (float)position[2] || f32_at(slot, 0x20) != (float)rotation[0] ||
                 f32_at(slot, 0x24) != (float)rotation[1] || f32_at(slot, 0x28) != (float)rotation[2])
            rc = refuse("the card is stale: the slot's load pose D_00810710 / 720 is not start.json's "
                        "(rebuild with make start-saves)", card);
    }
    free(slot);
    free(json);
    return rc;
}

/* The fixtures that drive the pad or choose another route, input or card
 * (set at all, even empty: several read only whether they are set). Every
 * name ending in TEST but EM_START_AT_TEST and EM_INPUT_TEST (which only
 * prints the pad's changes): EM_STARTUP_TEST, the EM_*_TEST scripts of
 * em_game_selftest / em_opening_control_test, EM_NEW_GAME_STATE_TEST,
 * EM_AUDIO_TEST (main.c's audio modes); every EM_CAPTURE* (the capture
 * scripts, which inject input); and the names below (EM_RAND_REPLAY
 * re-seeds rand() at an area entry: the level smoke's comparison anchor). Every other EM_*
 * variable only observes (traces, dumps, counters, captures), changes the
 * host (EM_HEADLESS, EM_UNCAPPED, EM_MUTE, the disc-drive timing) or the
 * presentation (EM_HUD_*), or works only under a refused fixture
 * (EM_LEVEL_SMOKE_*_CAPTURE, EM_REPLAY_*, EM_AUDIO_FILE): docs/STARTUP.md
 * lists them, and tools/test_start_at.py checks every EM_* name the source
 * reads is refused or listed there. */
extern char **environ;
static int fixture_set(char *name, size_t size)
{
    static const char *const named[] = {
        "EM_SKIP_STARTUP", "EM_TEST_MEMCARD_ROOT", "EM_TEST_CARD_FRESH", "EM_TEST_CARD_OUT", "EM_TEST_CARD_FREE_KIB",
        "EM_INPUT_RECORD", "EM_INPUT_PLAY", "EM_FAST_UNTIL", "EM_SCENE",
        "EM_STARTUP_MENU_WAIT", "EM_LEVEL_SMOKE_UNTIL", "EM_AIM_PAD_SCRIPT", "EM_A01_ARRIVAL_TICKS",
        "EM_AREA01_EXPLORE_SCRIPT", "EM_AREA01_EXPLORE_PHASE", "EM_CLIP_DEMO", "EM_CONTROL_LOW_GAIT",
        "EM_MOVE_LEGS", "EM_MOVE_EXPECT", "EM_RAND_REPLAY", "EM_ATTRACT_EXIT_AT", "EM_ATTRACT_DEMOS",
        "EM_ATTRACT_DEMO_ID", "EM_TITLE_PAD"};
    for (char **e = environ; e && *e; ++e) {
        const char *v = *e;
        const char *eq = strchr(v, '=');
        const size_t n = eq ? (size_t)(eq - v) : strlen(v);
        if (n < 4 || strncmp(v, "EM_", 3) != 0) continue;
        int hit = n >= 7 && strncmp(v + n - 4, "TEST", 4) == 0 &&
                  !(n == 16 && strncmp(v, "EM_START_AT_TEST", 16) == 0) &&
                  !(n == 13 && strncmp(v, "EM_INPUT_TEST", 13) == 0);
        if (n >= 10 && strncmp(v, "EM_CAPTURE", 10) == 0) hit = 1;
        for (unsigned i = 0; !hit && i < sizeof named / sizeof named[0]; ++i)
            hit = strlen(named[i]) == n && strncmp(v, named[i], n) == 0;
        if (hit) {
            snprintf(name, size, "%.*s", (int)(n < size ? n : size - 1), v);
            return 1;
        }
    }
    return 0;
}

int em_start_at_check(void)
{
    if (s.checked) return s.on ? 0 : (s.name ? -1 : 0);
    s.checked = 1;
    const char *v = getenv("EM_START_AT");
    if (!v || !v[0]) return 0;
    if (point_area(v, &s.name) == 0xFFu) s.name = NULL;
    if (!s.name) {
        s.name = "";
        return refuse("an unknown start point (area01, area00, area01-revisit, area02, a02_01 .. a02_05, "
                             "a02c_00, a02c_01, a01_03, a01_05, a01_s7, a01_07, a00_01, a00_04, a01r_01, area22, "
                             "a22_01, a22_02, a01u, a01u_01, a01u_02, a01u_s0, area06, a06_01 .. a06_05, a06b, "
                             "a06b_01, a01v, a01v_01, a01v_02, a22b, a22b_01, a04_00 .. a04_05, a04b_00 .. "
                             "a04b_04, boss, area13, a13_01 .. a13_05, a13b_01 .. a13b_05, "
                             "a13c_00 .. a13c_06, a13d_00 .. a13d_07, k01_01 .. k01_05, area14k, g40 .. g48, g49 .. g58, g59 .. g67, g72 .. g80, sight_zoom, sight_night, sight_delta, "
                             "sight_interceptor, sight_missile, sight_missile_a22, sight_upper; x_<tag>_<point>: a constructed "
                             "test card)", NULL);
    }
    const char *ng = getenv("EM_NEW_GAME");
    if (ng && ng[0] && strcmp(ng, "0") != 0)
        return refuse("EM_NEW_GAME starts New Game, not a loaded game", NULL);
    char other[128];
    if (fixture_set(other, sizeof other))
        return refuse("a switch that drives the pad or chooses another route, input or card", other);
    const char *t = getenv("EM_START_AT_TEST");
    s.report = t && strcmp(t, "1") == 0;
    if (t && t[0] && !s.report) return refuse("EM_START_AT_TEST: expected 1", t);
    const char *dir = getenv("EM_START_AT_DIR");
    if (dir && dir[0] && !s.report && strncmp(s.name, "x_", 2) != 0)
        return refuse("EM_START_AT_DIR is test input (EM_START_AT_TEST=1 or a constructed x_ card only)", dir);
    if ((size_t)snprintf(s.root, sizeof s.root, "%s/%s", dir && dir[0] ? dir : START_SAVES, s.name) >=
        sizeof s.root)
        return refuse("the card path is too long", NULL);
    if (check_card(s.root) != 0) return -1;
    const char *script = getenv("EM_START_AT_PAD");
    if (script && script[0]) {
        FILE *f = fopen(script, "r");
        unsigned version, gap;
        int last;
        if (!f) return refuse("EM_START_AT_PAD: no such file", script);
        int ok = fscanf(f, "EMA1 %u %d %u", &version, &last, &gap) == 3 && version == 1 && last >= 1 &&
                 last <= 1000000;
        int frame, fields = 0;
        unsigned buttons, lx, ly;
        while (ok && (fields = fscanf(f, "%d %x %u %u", &frame, &buttons, &lx, &ly)) == 4) {
            /* f -2 / -1: a command set before the script's first frame, which the
             * recording's rows 0 / 1 read (a guided chain's first take). */
            if (pad.count == PAD_MAX || frame < -2 || frame > last || buttons > 0xFFFF || lx > 255 || ly > 255 ||
                (pad.count && frame < pad.row[pad.count - 1].f)) ok = 0;
            else pad.row[pad.count++] = (PadRow){frame, (uint16_t)buttons, (uint8_t)lx, (uint8_t)ly};
        }
        ok = ok && fields == EOF && feof(f) && pad.count;
        fclose(f);
        if (!ok) return refuse("EM_START_AT_PAD: not an EMA1 pad script", script);
        pad.last = (unsigned)last;
        pad.loaded = 1;
        const char *raw = getenv("EM_START_AT_RAW");
        for (const char *m = raw; m && *m && pad.raw_count < 16;) {
            int a = 0, b = 0, used = 0;
            if (sscanf(m, "%d-%d%n", &a, &b, &used) != 2) return refuse("EM_START_AT_RAW: not a-b ranges", raw);
            pad.raw[pad.raw_count][0] = a;
            pad.raw[pad.raw_count][1] = b;
            pad.raw_count++;
            m += used;
            if (*m == ',') ++m;
        }
        const char *marks = getenv("EM_START_AT_MARKS");
        for (const char *m = marks; m && *m;) {
            char *end;
            const long v = strtol(m, &end, 10);
            if (end == m || v < 0 || v > last || pad.mark_count == 64 ||
                (pad.mark_count && v <= pad.mark[pad.mark_count - 1]) || (*end && *end != ','))
                return refuse("EM_START_AT_MARKS: not increasing script frames", marks);
            pad.mark[pad.mark_count++] = (int)v;
            m = *end ? end + 1 : end;
        }
        const char *seed = getenv("EM_START_AT_RAND");
        if (seed && seed[0]) {
            char *end;
            const unsigned long v = strtoul(seed, &end, 16);
            if (*end || v > 0xFFFFFFFFul) return refuse("EM_START_AT_RAND: not a 32-bit hex word", seed);
            pad.rand_set = 1;
            pad.rand_state = (uint32_t)v;
        }
        const char *counter0 = getenv("EM_START_AT_COUNTER0");
        if (counter0 && counter0[0]) {
            char *end;
            const unsigned long v = strtoul(counter0, &end, 10);
            if (*end || v > 0xFFFFFFFFul) return refuse("EM_START_AT_COUNTER0: not a 32-bit counter", counter0);
            pad.counter0_set = 1;
            pad.counter0 = (uint32_t)v;
        }
        const char *rands = getenv("EM_START_AT_RANDS");
        if (rands && rands[0]) {
            FILE *g = fopen(rands, "r");
            if (!g) return refuse("EM_START_AT_RANDS: no such file", rands);
            int fr;
            unsigned st;
            while (pad.rands < sizeof pad.rand_at / sizeof pad.rand_at[0] && fscanf(g, "%d %x", &fr, &st) == 2) {
                pad.rand_at[pad.rands].f = fr;
                pad.rand_at[pad.rands++].state = st;
            }
            fclose(g);
        }
        const char *clock_table = getenv("EM_START_AT_CLOCKS");
        if (clock_table && clock_table[0]) {
            FILE *g = fopen(clock_table, "r");
            if (!g) return refuse("EM_START_AT_CLOCKS: no such file", clock_table);
            int fr;
            unsigned v;
            while (pad.clocks < sizeof pad.clock_at / sizeof pad.clock_at[0] && fscanf(g, "%d %x", &fr, &v) == 2) {
                pad.clock_at[pad.clocks].f = fr;
                pad.clock_at[pad.clocks++].value = v;
            }
            fclose(g);
        }
        const char *phases = getenv("EM_START_AT_PHASES");
        if (phases && phases[0]) {
            FILE *g = fopen(phases, "r");
            if (!g) return refuse("EM_START_AT_PHASES: no such file", phases);
            int fr;
            while (pad.phases < sizeof pad.phase_at / sizeof pad.phase_at[0] && fscanf(g, "%d", &fr) == 1)
                pad.phase_at[pad.phases++] = fr;
            fclose(g);
        }
        const char *loads = getenv("EM_START_AT_LOADS");
        if (loads) {
            FILE *g = fopen(loads, "r");
            unsigned a, b, c;
            int fr;
            while (g && pad.loads < sizeof pad.load_at / sizeof pad.load_at[0] &&
                   fscanf(g, "%x %x %x %d", &a, &b, &c, &fr) == 4) {
                pad.load_at[pad.loads].key = a << 16 | b << 8 | c;
                pad.load_at[pad.loads++].f = fr;
            }
            if (g) fclose(g);
        }
        const char *frames = getenv("EM_START_AT_FRAMES");
        pad.frames = frames && (frames[0] == '1' || frames[0] == '2') ? frames[0] - '0' : 0;
        const char *sync = getenv("EM_START_AT_SYNC");
        if (sync && sync[0]) {
            if (sscanf(sync, "%x:%x:%d", &pad.sync_address, &pad.sync_value, &pad.sync_f) != 3)
                return refuse("EM_START_AT_SYNC: not <address>:<value>:<frame>", sync);
        } else {
            pad.sync_done = 1;
        }
        const char *clock = getenv("EM_START_AT_CLOCK");
        if (clock && clock[0]) {
            if (sscanf(clock, "%d:%x", &pad.clock_f, &pad.clock_value) != 2 || pad.clock_f < 0)
                return refuse("EM_START_AT_CLOCK: not f:hex", clock);
            pad.clock_set = 1;
        }
        const char *restore = getenv("EM_START_AT_RESTORE");
        if (restore && restore[0]) {
            const char *colon = strchr(restore, ':');
            if (!colon || sscanf(colon + 1, "%d:%x", &pad.restore_f, &pad.restore_clock) != 2)
                return refuse("EM_START_AT_RESTORE: not <image>:<frame>:<0x70003B68 hex>", restore);
            pad.restore = restore;
        }
        const char *path = getenv("EM_START_AT_PATH");
        if (path && path[0]) {
            FILE *g = fopen(path, "r");
            if (!g) return refuse("EM_START_AT_PATH: no such file", path);
            float x, z;
            int fr;
            char line[96];
            while (pad.path_count < PATH_MAX_ROWS && fgets(line, sizeof line, g)) {
                float yaw = 0.0f;
                const int n = sscanf(line, "%d %f %f %f", &fr, &x, &z, &yaw);
                if (n < 3 || fr != (int)pad.path_count) break;
                pad.path[pad.path_count][0] = x;
                pad.path[pad.path_count][1] = z;
                pad.path_yaw[pad.path_count] = yaw;
                pad.path_has_yaw |= n == 4;
                pad.path_count++;
            }
            const int good = feof(g) && pad.path_count;
            fclose(g);
            if (!good) return refuse("EM_START_AT_PATH: not a frame-ordered x z path", path);
        }
    }
    {
        const char *seed = getenv("EM_START_AT_RAND");
        if (seed && seed[0] && !pad.loaded) return refuse("EM_START_AT_RAND works with EM_START_AT_PAD only", seed);
        const char *level = getenv("EM_START_AT_FADE");
        if (level && level[0]) {
            char *end = NULL;
            const unsigned long v = strtoul(level, &end, 0);
            if (*end || v > 255ul) return refuse("EM_START_AT_FADE: not a level 0..255", level);
            pad.fade_level = (unsigned)v;
            pad.fade_given = 1;
        }
        const char *scene = getenv("EM_START_AT_SCENE_WAIT");
        if (scene && scene[0] && strcmp(scene, "0") != 0) {
            if (!pad.loaded) return refuse("EM_START_AT_SCENE_WAIT works with EM_START_AT_PAD only", scene);
            pad.scene_given = 1;
        }
        const char *marks = getenv("EM_START_AT_MARKS");
        if (marks && marks[0] && !pad.loaded)
            return refuse("EM_START_AT_MARKS works with EM_START_AT_PAD only", marks);
    }
    s.on = 1;
    printf("startup: EM_START_AT=%s: the boot title's LOAD GAME of slot 1 on the start-point card %s "
           "(read-only)\n", s.name, s.root);
    return 0;
}

const char *em_start_at_name(void) { return s.on ? s.name : NULL; }
const char *em_start_at_card_root(void) { return s.on ? s.root : NULL; }
int em_start_at_report(void) { return s.on && s.report; }

/* The pad script's filter: the whole pad is the script's command, with
 * the test buttons ORed in as em_input_pad does before the filter (the
 * cutscene skip fixture's START, em_opening_control_test.c). */
static void pad_filter(EmPadState *out, void *user)
{
    (void)user;
    *out = pad.now;
    out->buttons |= em_input_test_buttons();
    /* EM_START_AT_PAD_OUT=<file> (comparison only, tools/beat_card_proof.py):
     * the pad the game reads, as the controller's bytes (em_pad_raw), one
     * "<engine frame> <buttons hex> <lx> <ly>" line per change: a steered
     * script's effective pad, for replaying it on the original from the
     * same card. */
    static FILE *out_file;
    static int out_opened, have_last;
    static unsigned last_buttons;
    static uint8_t last_lx, last_ly;
    if (!out_opened) {
        const char *path = getenv("EM_START_AT_PAD_OUT");
        out_opened = 1;
        out_file = path && path[0] ? fopen(path, "w") : NULL;
    }
    if (out_file) {
        uint8_t raw[8];
        em_pad_raw(out, raw);
        const unsigned buttons = (unsigned)(uint8_t)~raw[2] | ((unsigned)(uint8_t)~raw[3] << 8);
        if (!have_last || buttons != last_buttons || raw[6] != last_lx || raw[7] != last_ly) {
            fprintf(out_file, "%u %x %u %u\n", em_frame_counter(), buttons, raw[6], raw[7]);
            fflush(out_file);
        }
        have_last = 1;
        last_buttons = buttons;
        last_lx = raw[6];
        last_ly = raw[7];
    }
}

/* The script frame a world frame's head hook traced (-1: none this frame):
 * EM_GS_DUMP_AT's key (em_start_at_gs_dump). */
static int head_row = -1;

/* The previous frame's end (em_start_at_frame_end): the next frame's start. */
static struct {
    unsigned counter;
    uint32_t word;
    float pos[3], heading;
    int set, has_pos;
    uint8_t s8d;                       /* 0x70003B8D */
} frame_start;

void em_start_at_frame_end(unsigned counter, const float pos[3], float heading)
{
    frame_start.counter = counter;
    frame_start.word = em_random_peek();
    frame_start.has_pos = pos != NULL;
    if (pos) memcpy(frame_start.pos, pos, sizeof frame_start.pos);
    frame_start.heading = heading;
    frame_start.s8d = em_scene_state()->spad3B8D;
    frame_start.set = 1;
}

/* The draws from the frame's start word to the current word (0 when the
 * hook's frame has no recorded start, or the word is not reached within
 * 4096 steps: then the hook's own word stands, as before). */
static unsigned draws_since_frame_start(unsigned counter)
{
    if (!frame_start.set || frame_start.counter + 1u != counter) return 0;
    uint32_t w = frame_start.word;
    const uint32_t now = em_random_peek();
    for (unsigned n = 0; n < 4096u; ++n) {
        if (w == now) return n;
        em_random_step(&w);
    }
    return 0;
}

void em_start_at_pad_control(unsigned counter)
{
    if (!s.on || !pad.loaded || pad.active || pad.done) return;
    pad.active = 1;
    {
        const char *fine = getenv("EM_START_AT_FINE");
        pad.fine = fine ? atoi(fine) : 0;
    }
    pad.start = counter;
    pad.t = 0;
    pad.hold = 0;
    pad.now = (EmPadState){0};
    em_input_set_filter(pad_filter, NULL);
    printf("startup: EM_START_AT_PAD: %u rows over %u frames from control at engine frame %u\n", pad.count,
           pad.last, counter);
    /* EM_START_AT_FIELD=<0|1> (comparison only; tools/guided_chain.py --gs-dump):
     * the recording's relation between the frame index D_00810E80 and the
     * field D_00810E88 at a loop top (their XOR; the card's source state
     * holds it). A run whose relation is the other one draws every field
     * half a line off the recording's (the field's OFY follows D_00810E88),
     * which no pixel comparison survives; the field bit then flips once
     * here, as one more vblank of a movie would. From the next loop top on
     * the relation is the recording's. */
    {
        const char *fld = getenv("EM_START_AT_FIELD");
        if (fld && (fld[0] == '0' || fld[0] == '1')) {
            uint16_t e80 = 0, e88 = 0;
            em_frame_loop_top(&e80, &e88, NULL);
            const int want = fld[0] - '0';
            if (((e80 ^ e88) & 1) != want) em_frame_flip_field();
            printf("startup: EM_START_AT_FIELD: loop-top relation %d, the recording's %d%s (comparison only)\n",
                   (e80 ^ e88) & 1, want, ((e80 ^ e88) & 1) != want ? ": the field bit flips" : "");
        }
    }
    /* Without EM_START_AT_FADE the script starts at control, as a level
     * smoke or a short test script expects. */
    pad.fade_wait = pad.fade_given || pad.scene_given;
    pad.scene_wait = pad.scene_given;
    /* EM_START_AT_STATUS_BG=<ram image> (comparison only): the status
     * pages' shared background state D_002655A0 takes the image's bytes.
     * 0020A7A0 steps it on every status-page frame and its pulse timers
     * draw rand(); it is initialised once from the ELF's .data and never
     * reset (a LOAD GAME keeps it), so a card started from boot holds the
     * .data image where the recording holds what its earlier pages left
     * (tools/guided_chain.py passes the card's source state). */
    {
        const char *bg = getenv("EM_START_AT_STATUS_BG");
        if (bg && bg[0]) {
            unsigned char bytes[96];
            FILE *g = fopen(bg, "rb");
            const int ok = g && fseek(g, 0x2655A0L, SEEK_SET) == 0 && fread(bytes, 1, sizeof bytes, g) == sizeof bytes;
            if (g) fclose(g);
            if (ok && em_status_background_live_restore(bytes))
                printf("startup: EM_START_AT_STATUS_BG: D_002655A0 from %s (comparison only)\n", bg);
            else
                printf("startup: EM_START_AT_STATUS_BG: %s has no D_002655A0: not restored\n", bg);
        }
    }
    if (!pad.fade_wait && pad.rand_set) {
        frame_start.set = 0; /* the script's first word is put in place here, not at a frame's start */
        em_random_seed(pad.rand_state);
        printf("startup: EM_START_AT_RAND: rand() state %08x at control (comparison only)\n", pad.rand_state);
    }
}

static float trace_pos[3], trace_heading;
static int trace_pos_set;


void em_start_at_trace_position(const float pos[3], float heading)
{
    if (!pos) return;
    memcpy(trace_pos, pos, sizeof trace_pos);
    trace_heading = heading;
    trace_pos_set = 1;
}

int em_start_at_pad_frame(unsigned counter, const float pos[3], const float fwd[3], const float *heading,
                          int at_frame_end)
{
    if (!pad.active) return 0;
    /* The level smoke's rule: a recorded command is submitted two frames
     * after its row (the native pad reaches the next task tick). With a
     * path the script's clock waits (up to 300 frames at a time) while the
     * player is more than 2.5 units behind the recorded position, so the
     * presses stay where the recording made them. */
    if (pad.fade_wait) {
        const EmTransitionFade *fade = em_frame_transition();
        if (pad.fade_given && em_frame_fade_active() && fade &&
            (fade->substate != 1 || (unsigned)fade->level > pad.fade_level))
            return 0;
        if (pad.scene_wait && em_scene_state()->spad3B8D != 0) return 0;
        pad.fade_wait = 0;
        printf("startup: EM_START_AT_PAD: the script starts at engine frame %u (level %u)\n", counter,
               fade ? (unsigned)fade->level : 0u);
        if (pad.rand_set) {
            frame_start.set = 0;
            em_random_seed(pad.rand_state);
            printf("startup: EM_START_AT_RAND: rand() state %08x (comparison only)\n", pad.rand_state);
        }
    }
    /* EM_START_AT_CARD_SWAP=<script frame>:<folder> (comparison only): from
     * that frame on the host card is the folder (read-write), as the fork's
     * card re-seat put the take's own card in the slot (chain g21: the
     * guided run's clear save went to an empty formatted card, the take's
     * card_start.ps2, not the start-point card the LOAD GAME read). */
    {
        static int swapped;
        const char *swap = getenv("EM_START_AT_CARD_SWAP");
        char *rest = NULL;
        const long at = swap && !swapped ? strtol(swap, &rest, 10) : -1;
        if (at >= 0 && rest && *rest == ':' && rest[1] && pad.t >= at) {
            swapped = 1;
            em_memcard_set_root(rest + 1);
            em_memcard_set_read_only(0);
            printf("startup: EM_START_AT_CARD_SWAP: the host card is %s from script frame %d (comparison only)\n",
                   rest + 1, pad.t);
        }
    }
    /* With EM_START_AT_SYNC the script's clock is the recording's: the two
     * or three frames the frame machine's state changes step no hook (a
     * status page's open and close) pass on it too. */
    int ending_gap = 0;
    if (pad.frames) {
        /* The frame this hook's step stands for: its own (a head hook) or
         * the next (an end hook). A gap of up to 8 frames is a status
         * page's open or close; a longer one is a load (EM_START_AT_PHASES
         * anchors it). */
        const unsigned frame = counter + (at_frame_end ? 1u : 0u);
        if (pad.frames_seen && frame - pad.frames_prev >= 2u &&
            (frame - pad.frames_prev <= 8u || (pad.frames == 2 && frame > pad.frames_prev)))
            pad.t += (int)(frame - pad.frames_prev - 1u);
        else if (pad.frames_seen && frame - pad.frames_prev > 8u && pad.gap_ending && !pad.gap_load) {
            printf("startup: EM_START_AT_FRAMES: %u frames of the ending with no step and no load before "
                   "script frame %d: counted (comparison only)\n", frame - pad.frames_prev - 1u, pad.t);
            pad.t += (int)(frame - pad.frames_prev - 1u);
            ending_gap = 1;
        }
        pad.frames_prev = frame;
        pad.frames_seen = 1;
    }
    if (!pad.frames && pad.sync_address && pad.sync_done && pad.sync_counter &&
        counter - pad.sync_counter - 1u <= 2u)
        pad.t += (int)(counter - pad.sync_counter - 1u);
    pad.sync_counter = counter;
    if (!pad.sync_done) {
        const uint8_t *b = em_scene_progress_at(em_scene_state(), pad.sync_address, 1);
        if (b && *b == pad.sync_value) {
            printf("startup: EM_START_AT_SYNC: script frame %d is the recording's %d (comparison only)\n", pad.t,
                   pad.sync_f);
            pad.t = pad.sync_f;
            pad.sync_done = 1;
        }
    }
    if (pad.load_next < pad.loads) {
        const uint8_t *b = em_scene_progress_at(em_scene_state(), 0x00810700u, 3);
        const EmTransitionFade *fade = em_frame_transition();
        if (b && fade && fade->substate == 1 &&
            ((unsigned)b[0] << 16 | (unsigned)b[1] << 8 | b[2]) == pad.load_at[pad.load_next].key) {
            printf("startup: EM_START_AT_LOADS: script frame %d is the recording's %d (comparison only)\n", pad.t,
                   pad.load_at[pad.load_next].f);
            pad.t = pad.load_at[pad.load_next++].f;
        }
    }
    if (pad.phases) {
        const EmSceneState *st = em_scene_state();
        const EmTask *t0 = em_task_slot(0);
        /* The frontend steps the script only in the game's own frames: an
         * area load whose frames pass without a step shows as a gap of many
         * engine frames (the load segment then ends at the first step after
         * it). A gap of a few frames is not one (a status page's open and
         * close step no hook either: EM_START_AT_SYNC's note). */
        const int skipped = pad.phase_counter_prev && counter - pad.phase_counter_prev > 8u && !ending_gap;
        if (skipped && !pad.phase_was_load) {
            printf("startup: EM_START_AT_PHASES: %u engine frames passed without a step before script frame %d\n",
                   counter - pad.phase_counter_prev - 1u, pad.t);
            pad.phase_was_load = 1;
        }
        pad.phase_counter_prev = counter;
        const int load = st->d275BD8 || (t0 && t0->user[1] == 5);
        while (pad.phase_was_load && !load && pad.phase_next < pad.phases &&
               pad.phase_at[pad.phase_next] < pad.t - 400) {
            printf("startup: EM_START_AT_PHASES: the recording's load ending at %d has none near it here "
                   "(script frame %d): skipped\n", pad.phase_at[pad.phase_next], pad.t);
            pad.phase_next++;
        }
        if (pad.phase_was_load && !load && pad.phase_next < pad.phases) {
            const int f = pad.phase_at[pad.phase_next];
            if (f <= pad.t + 400) {
                pad.phase_next++;
                printf("startup: EM_START_AT_PHASES: script frame %d is the recording's %d after a load "
                       "(comparison only)\n", pad.t, f);
                pad.t = f;
                /* The ending's load (above): the step stands for a frame
                 * after the load's end; the clock counts the frames between. */
                const unsigned step_frame = counter + (at_frame_end ? 1u : 0u);
                if (pad.gap_ending && pad.load_end_frame && step_frame - pad.load_end_frame < 64u &&
                    step_frame != pad.load_end_frame) {
                    printf("startup: EM_START_AT_PHASES: the ending's first step is %u frames after its load's "
                           "end: script frame %d (comparison only)\n", step_frame - pad.load_end_frame,
                           f + (int)(step_frame - pad.load_end_frame));
                    pad.t = f + (int)(step_frame - pad.load_end_frame);
                }
                pad.rand_next = 0;
                pad.clock_next = 0;
            } else {
                printf("startup: EM_START_AT_PHASES: a load ends at script frame %d, the recording's next at %d: "
                       "not anchored\n", pad.t, f);
            }
        }
        if (load != pad.phase_was_load)
            printf("startup: EM_START_AT_PHASES: a load segment %s at script frame %d\n", load ? "starts" : "ends",
                   pad.t);
        pad.phase_was_load = load;
    }
    pad.gap_load = pad.gap_ending = 0;
    const int t = pad.t;
    head_row = at_frame_end ? -1 : t;
    /* The comparison-only drive replay's counter (EM_START_AT_COUNTER0): the
     * frame this hook stands for is script frame t (a hook at a frame's end
     * stands for the next frame). Nothing happens without a table. */
    if (pad.counter0_set && t >= 0)
        em_stream_live_drive_replay_map(pad.counter0 + (uint32_t)t, counter + (at_frame_end ? 1u : 0u));
    /* EM_SOUND_DUMP (comparison only; tools/guided_chain.py --snd-dump): a
     * world frame's head hook stands at script frame t, the recording's
     * counter counter0 + t (the drive replay's key above). */
    if (pad.counter0_set && t >= 0 && !at_frame_end)
        em_scene_bindings_sound_dump(pad.counter0 + (uint32_t)t, 1, 0, (unsigned)t);
    /* The frame's start (em_start_at_frame_end): what a recording's row
     * samples. A hook at a world frame's head has the frame machine's own
     * work before it (state 4's re-place on a room move draws rand() in
     * 001FAE70): the trace shows the start, and the re-seed below replays
     * those draws on the row's word. */
    const unsigned pre_draws = at_frame_end ? 0u : draws_since_frame_start(counter);
    const int start_known = !at_frame_end && frame_start.set && frame_start.counter + 1u == counter;
    {
        static FILE *trace;
        static int opened;
        if (!opened) {
            const char *path = getenv("EM_START_AT_TRACE");
            opened = 1;
            trace = path ? fopen(path, "w") : NULL;
        }
        if (trace) {
            const float *tp = pos ? pos : trace_pos_set ? trace_pos : NULL;
            const float *th = trace_pos_set ? &trace_heading : heading;
            if (start_known && frame_start.has_pos && tp) {
                tp = frame_start.pos;
                th = &frame_start.heading;
            }
            em_scene_creature_trace(trace, t, tp, th, start_known ? frame_start.word : em_random_peek(),
                                    start_known ? frame_start.s8d : -1);
            fflush(trace);
        }
    }
    while (pad.rand_next + 1u < pad.rands && t >= pad.rand_at[pad.rand_next + 1u].f) pad.rand_next++;
    if (pad.rand_next < pad.rands && t >= pad.rand_at[pad.rand_next].f) {
        uint32_t w = pad.rand_at[pad.rand_next].state;
        for (unsigned i = 0; i < pre_draws; ++i) em_random_step(&w);
        em_random_seed(w);
        printf("startup: EM_START_AT_RANDS: rand() state %08x at script frame %d (comparison only)",
               pad.rand_at[pad.rand_next].state, t);
        if (pre_draws) printf(", %u draw(s) since the frame's start replayed", pre_draws);
        printf("\n");
        pad.rand_next++;
    }
    while (pad.clock_next + 1u < pad.clocks && t >= pad.clock_at[pad.clock_next + 1u].f) pad.clock_next++;
    if (pad.clock_next < pad.clocks && t >= pad.clock_at[pad.clock_next].f) {
        EmSceneState *st = em_scene_state();
        const uint32_t behind = pad.clock_at[pad.clock_next].value - (uint32_t)st->spad3B68;
        if (pad.clock_started) {
            st->d810750 = (int32_t)((uint32_t)st->d810750 + behind);
        } else {
            const uint32_t since_load = (uint32_t)st->spad3B68;
            st->d810750 = (int32_t)((uint32_t)st->d810750 - since_load);
            printf("startup: EM_START_AT_CLOCKS: 0x70003B68 = %u at script frame %d; D_00810750 = %d, the card's "
                   "(%u gameplay frames since the load given back; comparison only)\n",
                   pad.clock_at[pad.clock_next].value, t, (int)st->d810750, since_load);
        }
        st->spad3B68 = (int32_t)((uint32_t)st->spad3B68 + behind);
        pad.clock_started = 1;
        pad.clock_next++;
    }
    if (pad.clock_set && t >= pad.clock_f) {
        em_scene_state()->spad3B68 = (int32_t)pad.clock_value;
        printf("startup: EM_START_AT_CLOCK: 0x70003B68 = %u at script frame %d (comparison only)\n",
               pad.clock_value, t);
        pad.clock_set = 0;
    }
    if (pad.restore && t >= pad.restore_f) {
        char path[512];
        snprintf(path, sizeof path, "%.*s", (int)(strchr(pad.restore, ':') - pad.restore), pad.restore);
        static uint8_t ram[0x2000000];
        FILE *g = fopen(path, "rb");
        const size_t got = g ? fread(ram, 1, sizeof ram, g) : 0;
        if (g) fclose(g);
        const int n = got == sizeof ram ? em_scene_restore_bugs(ram) : -1;
        em_scene_state()->spad3B68 = (int32_t)pad.restore_clock;
        if (got == sizeof ram) {
            /* The vitals the hall's bugs left: their bites before the anchor
             * are not the recording's (EM_START_AT_RESTORE's stretch). */
            memcpy(&em_scene_state()->d810858, ram + 0x810858, 4);
            memcpy(&em_scene_state()->d81085C, ram + 0x81085C, 4);
        }
        printf("startup: EM_START_AT_RESTORE: %d bugs at script frame %d (comparison only)\n", n, t);
        const char *next = strchr(pad.restore, ',');
        pad.restore = next ? next + 1 : NULL;
        if (next && (!(next = strchr(pad.restore, ':')) ||
                     sscanf(next + 1, "%d:%x", &pad.restore_f, &pad.restore_clock) != 2))
            pad.restore = NULL;
    }
    int raw_row = 0;
    for (unsigned i = 0; i < pad.raw_count; ++i)
        if (t >= pad.raw[i][0] && t <= pad.raw[i][1]) raw_row = 1;
    if (pad.path_count && pos && t >= 0 && (unsigned)t < pad.path_count && pad.hold < 300u && !raw_row) {
        /* A recorded position more than 20 units away is another room's
         * (a load the host drive ends earlier than the recording's: the
         * recorded rows still hold the old area's position): no wait. */
        /* A player that stands still with a neutral recorded stick is not
         * lagging (it is ahead: a recorded walk-in the native already
         * ended): no wait either. */
        const float hx = pad.path[t][0] - pos[0], hz = pad.path[t][1] - pos[2];
        const float d2 = hx * hx + hz * hz;
        const float mx = pos[0] - pad.last_pos[0], mz = pos[2] - pad.last_pos[1];
        const int moving = mx * mx + mz * mz > 1e-4f;
        pad.last_pos[0] = pos[0];
        pad.last_pos[1] = pos[2];
        const int stick = pad.now.lx * pad.now.lx + pad.now.ly * pad.now.ly > 0.01f;
        /* A player ahead of the recorded position along the recorded path
         * is not lagging either: only a player behind it is waited for (or
         * short of a recorded stop). */
        const unsigned ahead_at = (unsigned)t + 4u < pad.path_count ? (unsigned)t + 4u : pad.path_count - 1u;
        const float tx = pad.path[ahead_at][0] - pad.path[t][0], tz = pad.path[ahead_at][1] - pad.path[t][1];
        const int behind = tx * tx + tz * tz < 1e-4f || hx * tx + hz * tz > 0.0f;
        /* The rows' fourth column, the recorded heading: a press the next
         * step gives waits (up to 480 frames at a press) while the player
         * stands more than 0.3 from the recorded place (a walk there) or
         * faces more than 0.03 from the recorded heading (a light stick
         * toward it, a turn in place): a Use's cone, a strike's reach. */
        int press = 0;
        for (unsigned i = 0; i < pad.count; ++i)
            if (pad.row[i].f == t - 1 && pad.row[i].buttons && (!i || !pad.row[i - 1].buttons)) press = 1;
        if (!press) pad.turn = 0;
        /* (A press made standing: a running jump keeps its run.) */
        const unsigned before = t >= 4 ? (unsigned)t - 4u : 0u;
        const float bx = pad.path[t][0] - pad.path[before][0], bz = pad.path[t][1] - pad.path[before][1];
        if (press && bx * bx + bz * bz < 0.04f && pad.path_has_yaw && heading && fwd && d2 < 20.0f * 20.0f &&
            pad.turn < (pad.fine ? 480u : 90u)) {
            float off = pad.path_yaw[t] - *heading;
            while (off > 3.14159265f) off -= 6.2831853f;
            while (off < -3.14159265f) off += 6.2831853f;
            const float n = sqrtf(fwd[0] * fwd[0] + fwd[2] * fwd[2]);
            /* (A step is about 0.3: after 320 frames 0.6 will do.) */
            const float near = pad.fine && pad.turn < 320u ? 0.3f : 0.6f;
            if (d2 > near * near && n > 0.0f) {
                const float fx = fwd[0] / n, fz = fwd[2] / n, d = sqrtf(d2);
                /* A released walk still slides about two units (its stop
                 * action): near the place the stick lets go early, and a
                 * standing player takes short steps. */
                const float mag = d >= 2.0f || !pad.fine ? 0.5f : 0.42f + 0.04f * d;
                pad.turn++;
                pad.now = pad.fine && moving && d < 2.2f
                              ? (EmPadState){0}
                              : (EmPadState){0, mag * (-hx * fz + hz * fx) / d, -mag * (hx * fx + hz * fz) / d, 0, 0};
                return 0;
            }
            if (fabsf(off) > (pad.fine ? 0.03f : 0.08f) && n > 0.0f) {
                const float fx = fwd[0] / n, fz = fwd[2] / n;
                const float wx = sinf(pad.path_yaw[t]), wz = cosf(pad.path_yaw[t]);
                pad.turn++;
                /* A walking player stops first: a stick held while walking
                 * is an arc that leaves the place and orbits it. */
                pad.now = pad.fine && moving ? (EmPadState){0}
                                 : (EmPadState){0, 0.5f * (-wx * fz + wz * fx), -0.5f * (wx * fx + wz * fz), 0, 0};
                return 0;
            }
        }
        if (d2 > 2.5f * 2.5f && d2 < 20.0f * 20.0f && (moving || stick) && behind) pad.hold++;
        else {
            /* A wait of 10 frames or more is reported (where the native
             * player fell behind the recording). */
            if (pad.hold >= 10u)
                printf("startup: EM_START_AT_PATH: waited %u frames at script frame %d (engine frame %u)\n",
                       pad.hold, t, counter);
            pad.hold = 0;
            pad.t++;
        }
    } else {
        pad.hold = 0;
        pad.t++;
    }
    if (t > (int)pad.last + 2) {
        pad.active = 0;
        pad.done = 1;
        pad.now = (EmPadState){0};
        printf("startup: EM_START_AT_PAD: the script ended at engine frame %u\n", counter);
        return 1;
    }
    const int read = pad.frames && at_frame_end ? t - 3 : t - 2;
    for (unsigned i = 0; i < pad.count && pad.row[i].f <= read; ++i)
        pad.now = (EmPadState){pad.row[i].buttons, (pad.row[i].lx - 128) / 128.0f,
                               (pad.row[i].ly - 128) / 128.0f, 0, 0};
    const float m = sqrtf(pad.now.lx * pad.now.lx + pad.now.ly * pad.now.ly);
    if (pad.path_count && pos && fwd && m > 0.1f && t >= 0 && (unsigned)t < pad.path_count && !raw_row) {
        unsigned k = (unsigned)t + 8u;
        if (k >= pad.path_count) k = pad.path_count - 1u;
        /* A player ahead of that point with a recorded stop in front (up to
         * 48 rows on) takes the stop: a target behind a running player is a
         * reversal, a wide turn (door [6]: 6 units along the wall, a Use
         * short of its place). A path that turns back (a run-up) keeps
         * the near target. */
        for (unsigned step = 0, q = k; step < 48u && q + 1u < pad.path_count; ++step, ++q) {
            const float ax = pad.path[q + 1u][0] - pad.path[q][0], az = pad.path[q + 1u][1] - pad.path[q][1];
            if (ax * ax + az * az < 1e-6f) { k = q; break; }
            if ((pad.path[q][0] - pos[0]) * ax + (pad.path[q][1] - pos[2]) * az > 0.0f) break;
        }
        float dx = pad.path[k][0] - pos[0], dz = pad.path[k][1] - pos[2];
        float d = sqrtf(dx * dx + dz * dz);
        /* EM_START_AT_FINE=2: a recorded stop with the stick held pushes
         * against something: the player walks up to it and pushes on the
         * recorded heading. */
        float cap = 1.0f;
        if (pad.fine == 2 && pad.path_has_yaw && k + 1u < pad.path_count) {
            const float sx = pad.path[k + 1u][0] - pad.path[k][0], sz = pad.path[k + 1u][1] - pad.path[k][1];
            if (sx * sx + sz * sz < 1e-6f && d < 10.0f) {
                cap = 0.5f;
                if (d < 0.5f) {
                    dx = sinf(pad.path_yaw[k]);
                    dz = cosf(pad.path_yaw[k]);
                    d = 1.0f;
                }
            }
        }
        /* A press made running (a running jump) leaves on the recorded
         * heading: the last rows before it steer by that heading. */
        if (pad.fine && pad.path_has_yaw && heading && t >= 4) {
            const float rx = pad.path[t][0] - pad.path[t - 4][0], rz = pad.path[t][1] - pad.path[t - 4][1];
            for (unsigned i = 0; rx * rx + rz * rz >= 0.04f && i < pad.count; ++i)
                if (pad.row[i].f >= t && pad.row[i].f <= t + 10 && pad.row[i].buttons &&
                    (!i || !pad.row[i - 1].buttons) && d < 20.0f) {
                    dx = sinf(pad.path_yaw[t]);
                    dz = cosf(pad.path_yaw[t]);
                    d = 1.0f;
                    break;
                }
        }
        float fx = fwd[0], fz = fwd[2];
        const float n = sqrtf(fx * fx + fz * fz);
        if (d > 0.25f && d < 20.0f && n > 0.0f) {
            fx /= n;
            fz /= n;
            const float mag = m > cap ? cap : m;
            pad.now.lx = mag * (-dx * fz + dz * fx) / d;
            pad.now.ly = -mag * (dx * fx + dz * fz) / d;
        }
    }
    return 0;
}

void em_start_at_frame_tail(void)
{
    if (!pad.active) return;
    const EmSceneState *st = em_scene_state();
    const EmTask *t0 = em_task_slot(0);
    if (st->d275BD8 || (t0 && t0->user[1] == 5)) {
        pad.gap_load = 1;
        pad.tail_load_prev = 1;
    } else if (pad.tail_load_prev) {
        pad.tail_load_prev = 0;
        pad.load_end_frame = em_frame_counter() + 1u;
    }
    if (t0 && t0->user[1] == 3) pad.gap_ending = 1;
}

int em_start_at_pad_progress(unsigned counter)
{
    (void)counter;
    return pad.active && pad.t > 0 && pad.t % 100 == 0 && !pad.hold;
}

int em_start_at_pad_clock(void) { return pad.t; }

int em_start_at_pad_mark(void)
{
    if (!pad.active || pad.mark_next >= pad.mark_count || pad.t < pad.mark[pad.mark_next]) return 0;
    ++pad.mark_next;
    return 1;
}

/* EM_GS_DUMP_AT (comparison only; tools/guided_chain.py --gs-dump,
 * tools/watch_takes.py --gs-dump, tools/compare_gs_frame.py): the exact GS
 * field of chosen frames, written at the frame's end once its list is
 * kicked. Items, comma separated:
 *   <f>          script frame f of EM_START_AT_PAD (the frame whose head hook
 *                traced the recording's row f, EM_START_AT_TRACE's "t");
 *   <seg>:<off>  the EM_INPUT_PLAY tick that plays segment seg, offset off
 *                (em_replay.c's pair, the one watch_takes.py compares);
 *   c<n>         the frame whose engine counter is n at its end (any frame,
 *                a status page's included: their frames step no head hook).
 * Files in EM_GS_DUMP_DIR (default build/gspics/port): f<f> or s<seg>_<off>
 * .gsfield (512 x 224 x 4 bytes, R, G, B, A as the GS model's memory holds
 * them: em_gfx_gs_field_read, the field the frame drew) and .json (the
 * field's FRAME_1, the loop top's D_00810E80 / D_00810E88, the engine
 * counter, the area bytes, the rand() word).
 * With EM_GS_DUMP_MEM=1 also <name>.gsmem, the GS model's whole local
 * memory then (4 MiB, the GS's own layout). The run quits after the last
 * one. A status frame (no head hook) is dumped only by its counter (c<n>). The variable's name turns the GS model's raster on and
 * EM_NO_RENDER off (em_gs_world_raster_wanted, em_norender.h): every frame
 * is drawn, as the Original profile draws it. Unset: nothing is read,
 * written or changed. */
static struct {
    int parsed, count, done;
    int seg[64], off[64];          /* seg -1: a script frame (off); -2: an engine counter (off) */
    char dir[400];
    int replay_seg, replay_off;    /* this frame's EM_INPUT_PLAY pair (-1: none) */
} gsd = {.replay_seg = -1};

static void gs_dump_parse(void)
{
    gsd.parsed = 1;
    const char *v = getenv("EM_GS_DUMP_AT");
    while (v && *v && gsd.count < 64) {
        char *end = NULL;
        if (*v == 'c') {
            const char *b = v + 1;
            const unsigned long c = strtoul(b, &end, 10);
            if (end == b) break;
            gsd.seg[gsd.count] = -2;
            gsd.off[gsd.count++] = (int)c;
            v = *end == ',' ? end + 1 : end;
            continue;
        }
        const long a = strtol(v, &end, 10);
        if (end == v) break;
        if (*end == ':') {
            const char *b = end + 1;
            const long o = strtol(b, &end, 10);
            if (end == b) break;
            gsd.seg[gsd.count] = (int)a;
            gsd.off[gsd.count++] = (int)o;
        } else {
            gsd.seg[gsd.count] = -1;
            gsd.off[gsd.count++] = (int)a;
        }
        v = *end == ',' ? end + 1 : end;
    }
    const char *d = getenv("EM_GS_DUMP_DIR");
    snprintf(gsd.dir, sizeof gsd.dir, "%s", d && d[0] ? d : "build/gspics/port");
    if (gsd.count) printf("startup: EM_GS_DUMP_AT: %d frame(s) into %s (comparison only)\n", gsd.count, gsd.dir);
}

void em_start_at_gs_dump_replay_tick(unsigned seg, unsigned off)
{
    if (!gsd.parsed) gs_dump_parse();
    if (!gsd.count) return;
    gsd.replay_seg = (int)seg;
    gsd.replay_off = (int)off;
}

void em_start_at_gs_dump(void)
{
    if (!gsd.parsed) gs_dump_parse();
    const int row = head_row, rseg = gsd.replay_seg, roff = gsd.replay_off;
    head_row = -1;
    gsd.replay_seg = -1;
    if (!gsd.count || gsd.done >= gsd.count) return;
    char name[64] = "";
    for (int i = 0; i < gsd.count && !name[0]; ++i) {
        if (gsd.seg[i] == -1 && row >= 0 && gsd.off[i] == row)
            snprintf(name, sizeof name, "f%d", row);
        else if (gsd.seg[i] == -2 && (unsigned)gsd.off[i] == (unsigned)em_frame_counter())
            snprintf(name, sizeof name, "c%u", (unsigned)em_frame_counter());
        else if (gsd.seg[i] >= 0 && rseg >= 0 && gsd.seg[i] == rseg && gsd.off[i] == roff)
            snprintf(name, sizeof name, "s%d_%d", rseg, roff);
    }
    if (!name[0]) return;
    static uint8_t rgba[512u * 224u * 4u];   /* EM_GS_WORLD_FIELD_W x _H */
    uint64_t frame = 0;
    char path[512];
    if (em_gfx_gs_field_read(em_frame_gfx(), rgba, &frame) != 0) {
        printf("startup: EM_GS_DUMP_AT: %s: no field to read (the GS frame model draws none)\n", name);
    } else {
        snprintf(path, sizeof path, "%s/%s.gsfield", gsd.dir, name);
        FILE *f = fopen(path, "wb");
        const int ok = f && fwrite(rgba, 1, sizeof rgba, f) == sizeof rgba;
        if (f) fclose(f);
        snprintf(path, sizeof path, "%s/%s.json", gsd.dir, name);
        FILE *j = ok ? fopen(path, "w") : NULL;
        if (j) {
            const EmSceneState *sc = em_scene_state();
            uint16_t e80 = 0, e88 = 0;
            em_frame_loop_top(&e80, &e88, NULL);
            /* The status pages' shared background D_002655A0 after this
             * frame (a frame that steps it: the next page frame starts from
             * these bytes) and the steps taken so far: a status capture is
             * given them (tools/capture_gs_original.py --write). */
            EmStatusBackground bg;
            em_status_background_live_state(&bg);
            char bg_hex[2 * sizeof bg + 1];
            for (size_t k = 0; k < sizeof bg; ++k)
                snprintf(bg_hex + 2 * k, 3, "%02x", ((const unsigned char *)&bg)[k]);
            /* The status screen's shared clock UI+0x20 (D_00810150) after this
             * frame: 0020E060 clears it at the screen's open and the pages
             * advance it (00208AD0's gauge sweep reads it); a page capture
             * is given it with the background. */
            const EmStatusRuntime *status = em_area11_interaction_host_status();
            /* The shared trail D_00821300 (16 x {x, y, magnitude, angle},
             * the floats' bits little-endian) and its cursor D_00275C90,
             * after this frame: a hub or ITEM capture is given them too. */
            const EmItemTrail *trail = status ? em_status_runtime_trail(status) : NULL;
            char trail_hex[2 * sizeof trail->slots + 1];
            trail_hex[0] = 0;
            for (size_t k = 0; trail && k < sizeof trail->slots; ++k)
                snprintf(trail_hex + 2 * k, 3, "%02x", ((const unsigned char *)trail->slots)[k]);
            fprintf(j, "{\"name\": \"%s\", \"counter\": %u, \"frame_1\": \"0x%016llx\", \"e80\": %u, \"e88\": %u, "
                       "\"area\": [%u, %u, %u], \"rand\": \"%08x\", \"bg\": \"%s\", \"bg_steps\": %lu, "
                       "\"ui_clock\": %u, \"trail\": \"%s\", \"trail_cursor\": %u}\n",
                    name, (unsigned)em_frame_counter(), (unsigned long long)frame, e80, e88, sc->d810700,
                    sc->d810701, sc->d810702, (unsigned)em_random_peek(), bg_hex,
                    em_status_background_live_steps(), status ? (unsigned)em_status_runtime_ui_clock(status) : 0u,
                    trail_hex, trail ? (unsigned)trail->cursor : 0u);
            fclose(j);
        }
        printf("startup: EM_GS_DUMP_AT: %s -> %s/%s.gsfield%s (comparison only)\n", name, gsd.dir, name,
               ok && j ? "" : " (write failed)");
        /* The status models' pool D_0028B020 (24 x 0x2F0, the original's
         * record layout) after this frame: a hub capture is given the menu
         * player's state words from it. */
        EmStatusModels *models = (EmStatusModels *)em_area11_interaction_host_status_models();
        const uint8_t *pool = models ? em_status_models_pool_bytes(models) : NULL;
        if (pool) {
            snprintf(path, sizeof path, "%s/%s.pool", gsd.dir, name);
            FILE *pf = fopen(path, "wb");
            if (pf) {
                fwrite(pool, 1, 24u * 0x2F0u, pf);
                fclose(pf);
            }
        }
        /* The effect manager's particle records D_007709C0 (0x80 x 0x90)
         * and the words D_00275C40 / D_00275C44 after this frame, in the
         * original's layout: the per-tick table of tools/find_capture.py's
         * `fx_records` jobs pairs with it (the held face, FINISH_LINE.md
         * section 56). */
        EmEffectsLiveNodeRegion fx[3];
        const size_t nfx = em_effects_live_particle_regions(fx, 3);
        if (nfx == 3) {
            snprintf(path, sizeof path, "%s/%s.particles", gsd.dir, name);
            FILE *xf = fopen(path, "wb");
            if (xf) {
                for (size_t k = 0; k < nfx; ++k) fwrite(fx[k].bytes, 1, fx[k].size, xf);
                fclose(xf);
            }
        }
        const char *mem = getenv("EM_GS_DUMP_MEM");
        if (mem && mem[0] == '1') {
            static uint8_t local[4u << 20];   /* EM_GS_MEM_BYTES */
            snprintf(path, sizeof path, "%s/%s.gsmem", gsd.dir, name);
            FILE *m = em_gfx_gs_memory_read(em_frame_gfx(), local) == 0 ? fopen(path, "wb") : NULL;
            const int mok = m && fwrite(local, 1, sizeof local, m) == sizeof local;
            if (m) fclose(m);
            printf("startup: EM_GS_DUMP_MEM: %s%s\n", path, mok ? "" : " (not written)");
        }
    }
    fflush(stdout);
    if (++gsd.done == gsd.count) em_frame_request_quit();
}
