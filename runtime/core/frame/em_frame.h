/*
 * Origin: extermination-port/src/game/em_frame.h @ 61ae64aa
 * Status: reference
 * Adapt:  The frame loop's contract for one game: its lettered main-loop steps as installable hooks (each
 *         named by the original call site and callee), the field/buffer-index bytes, the blocking-movie
 *         continuation, pacing switches. Your game's main loop has other steps: measure its call order
 *         first (knowledge/ps2/frame_timing_and_boot.md), then give each step a hook. Keep: one vblank per
 *         step, a fault from any hook stops the loop, host pacing outside the step.
 * (PS2RecompLibrary copy: not compiled or tested here. #include paths are the port's
 *  ("game/...", "em_*.h"); map them to runtime/core/<service>/ and runtime/include/.
 *  See knowledge/ps2/frame_timing_and_boot.md.)
 */
/* Frame loop and native input/presentation contract.
 *
 * Original 001AAE40 drives separate letterbox and full-screen transition
 * machines around task dispatch; em_fade.h provides their exact state
 * transitions. em_frame_step exposes one presentation step for tests and
 * for the interactive loop, without sleeping.
 *
 * INPUT BOUNDARY: native EM_PAD masks use canonical DualShock 2 bit
 * positions. Original 001B5940 swaps the button word's bytes, so original
 * Start 0x0800 is native EM_PAD_START 0x0008, for example. Always use
 * EM_PAD names in native consumers; swap bytes when comparing original
 * traces. The original six halfwords at 0x00810E70 are held, previous
 * held, pressed, previous pressed, directional repeat, repeat countdown.
 * em_frame_pad_block() exposes them (original layout) with the analog
 * bytes and the gait byte. The native released field below is useful host
 * state, not a claimed binary overlay of one of those original fields.
 *
 * 001B5940 (port 0, analog read) rewrites the pad before any consumer:
 * with the left stick inside the gait-0 ring a held D-pad becomes stick
 * bytes with gait 3; with the stick outside it the D-pad bits are
 * replaced by stick-derived bits (bytes < 0x10 / >= 0xE1) and lx/ly are
 * quantized. So held/pressed below can carry stick-made D-pad bits.
 */
#ifndef EM_FRAME_H
#define EM_FRAME_H

#include <stddef.h>
#include <stdint.h>

#include "em_gfx.h"
#include "em_input.h"
#include "em_platform.h"
#include "game/em_fade.h"
#include "game/em_scene_state.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    /* Analog sticks as 0x80-centered bytes (0x00 = left/up, 0xFF =
     * right/down) after 001B5940: 0x00810E64..67. */
    uint8_t  lx, ly, rx, ry;
    /* Canonical (byte-swapped) views of the original block. */
    uint16_t held;      /* 0x810E70 processed held mask */
    uint16_t pressed;   /* 0x810E74 held & ~previous held */
    uint16_t released;  /* previous held & ~held (native convenience) */
} EmFrameInput;

/* Bind the loop to the platform window + gfx device and reset the task
 * table, the input model, and the frame counters. Call once, after
 * em_window_create/em_gfx_create and before registering any task. */
void em_frame_init(EmWindow *win, EmGfx *gfx);

/* Run frames (steps A..W) until quit is requested — by the window (close /
 * ESC) or by em_frame_request_quit(). The PS2 loop never returns; natively
 * this returns so main can tear down cleanly. */
void em_frame_run(void);

/* Execute one presentation step without pacing. Returns zero on quit.
 * A blocked movie may need many presentation steps per engine frame. */
int em_frame_step(void);

/* Ask the loop to stop after the current frame completes. */
void em_frame_request_quit(void);
/* A quit the host asked for (the window's close, the app's Quit, Escape in
 * a checkout) takes effect at the next step unless `gate` answers nonzero
 * ("not now": main.c's memory card check, so that a save in progress
 * finishes first); a gate that keeps answering nonzero is overruled after
 * about 10 s. Faults quit at once regardless. NULL: no gate (the default). */
void em_frame_set_quit_gate(int (*gate)(void *context), void *context);

/* Host pacing only: 1 runs the frames without the NTSC wait (as
 * EM_UNCAPPED=1 does), 0 paces them again from now. EM_START_AT's boot
 * (em_start_at.h) up to the loaded area's control. */
void em_frame_set_unpaced(int on);

/* The current frame's input block (updated at step C each frame). */
const EmFrameInput *em_frame_input(void);

/* The same step-C result in the original layout: halfwords 0x00810E70..7A
 * (including the repeat word 0x00810E78), analog 0x00810E64..67 and the
 * 001B5CC0 gait byte 0x00810E57. */
const EmPadUnpack *em_frame_pad_block(void);
/* 001B5BC0 over the step-C pad block (the attract demo, lane PORT-DEMO):
 * em_pad_record_001B5BC0 on the one storage of D_00810E70..76 / E64 / E65 /
 * E57, then the native view (em_frame_input) refreshed as step C does. The
 * next step C reads the block the demo left (as the original's 001B5940
 * reads D_00810E70 for its previous word). */
void em_frame_pad_record_001B5BC0(const uint8_t rec[5], const uint8_t *prev);
/* The main-loop counter 0x70003B64 (sw): 001ACA20 state 4 sub 0 clears it. */
void em_frame_store_counter_70003B64(uint32_t value);
/* D_00810E6A (the pad block's +0x2A halfword, the read-time mode id). */
uint16_t em_frame_d810E6A(void);

/* The one translation of step C's result into the scene coordinator's
 * canonical input bytes (design 3.2, S11a), in the ORIGINAL layout:
 *   D_00810E74 (pressed edge) and D_00810E70 (held) are the halfwords
 *   001B5940 stores, i.e. em_frame_pad_block()->pressed / ->held, unswapped;
 *   D_00810E50 is byte +0x10 of the pad record D_00810E40 (001B57E0 passes
 *   it to 001B5F40), which 001B5F40 sets to 4 once the pad is initialised;
 *   it is 4 in every original capture (design 10.2 Q8). It is read from the
 *   pad block step C ran 001B57E0 over (em_frame_set_pad_block). The native
 *   pad is always that connected, initialised analog DualShock, so it stays
 *   4, and 001B57E0's read-failure clear is not reached.
 * The slot-0 task calls it at the start of every tick (the scene task, and
 * the title flow em_frontend, whose load screen 00225AC0 reads them), after
 * this frame's step C and before any original code reads the words; no
 * other module writes them. */
void em_frame_scene_input(EmSceneState *scene);

/* Test-only input injection (the attract run's EM_ATTRACT_EXIT_AT): ORs `bits`
 * into the scene's held word for the current tick. It lives here with the other
 * writers of the pad words; it is not an original write. */
void em_frame_scene_input_hold(EmSceneState *scene, uint32_t bits);

/* Loop environment accessors for game code (the engine reaches its
 * equivalents through globals). */
EmWindow *em_frame_window(void);
EmGfx    *em_frame_gfx(void);

/* Lifetime frame counter — the scratchpad 0x70003B64 main-loop counter. */
uint32_t em_frame_counter(void);
/* The frame steps run so far (host only): unlike 0x70003B64, which the
 * attract demo stores (001ACA20 sub 0), it never goes back, so a stamp of
 * it names one frame (the render guards' "drawn this frame" tests). */
uint32_t em_frame_serial(void);
/* A hook run at the very end of a frame step, before the counter moves
 * (EM_START_AT's deferred end-of-frame step; comparison only). */
void em_frame_set_frame_tail(void (*fn)(void));
/* Read-only byte views borrow the same word; only the frame loop writes it
 * (and 001ACA20's clear, em_frame_store_counter_70003B64). */
const uint32_t *em_frame_counter_storage(void);

/* Frame parity (step W's `frame_idx ^= 1`, halfword 0x00810E80) — selects
 * the engine's double-buffered per-frame resources. */
uint32_t em_frame_parity(void);

/* The host frame pacing's bytes (its flags and wall-clock deadline) as an
 * address and size, for state comparisons that must skip host clocks. */
const void *em_frame_host_pacing(size_t *size);

/* Full-screen transition: 001AED80/001AEDB0 force clear/full;
 * 001AEDE0/001AEE10 arm from the existing level. Colour 0 subtracts to
 * black; nonzero adds to white. The frame loop owns ticking AND drawing.
 * Level is an integer 0..255 and normalization is level/255, not /256.
 * Fade-in settles only after crossing below zero, exactly as the original.
 */
#define EM_FADE_SPEED_DOOR 4
void em_frame_fade_start(int dir, int speed); /* black convenience */
void em_frame_fade_start_colour(int dir, int speed, uint8_t colour);
void em_frame_fade_clear(uint8_t colour);
void em_frame_fade_full(uint8_t colour);
/* Original001AEE40 state4 flash, followed by its own fade lifecycle. */
void em_frame_fade_flash(int speed);
const EmTransitionFade *em_frame_transition(void);
float em_frame_fade_level(void);
int em_frame_fade_active(void); /* substate 1 or 3 */

/* Separate 001AEBE0 letterbox-bar effect, before task dispatch. The
 * original two rectangles cover 32/224 field lines at top and bottom.
 * Positive dir calls 001AEB60, nonpositive calls 001AEBA0. Gate mirrors
 * 0x70003B90 and 0x008106C4; it suppresses drawing, never state updates. */
void em_frame_screen_fade_start(int dir, int speed);
void em_frame_screen_fade_gate(uint8_t request, uint8_t suppress);
const EmScreenFade *em_frame_screen_fade(void);

/* The two effects' GS packets and the frame's 2D layer (GS_EXACT.md
 * section 9 "Slot 1"). At step D after 001AEBE0's state step, and at G
 * (and O) after 001AEE70's, em_frame hands the packet half its inputs:
 * D_00810E80, the post-step level, the colour byte and whether the
 * original appends its REF (em_fade_packets.h). Before the frame ends it
 * asks `in_field` whether the frame's slot 1 (the bars, the message glyph
 * runs, the fade) was drawn into the GS field; if not, the GPU overlay
 * pass draws the bars, the strips and the fade as before. NULL removes. */
typedef struct {
    void (*letterbox)(int parity, int32_t level, int draw);
    void (*fade)(int parity, int16_t level, uint8_t colour, int draw);
    int (*in_field)(void);
} EmFrameSlot1;
void em_frame_set_slot1(const EmFrameSlot1 *slot1);

/* Native continuation of original blocking 00203350. Arm movie_active
 * during task dispatch, and install a pump that presents one movie frame
 * and returns 1 while playing or 0 once complete. While suspended only
 * input, the pump and presentation run: no normal tasks, fades, BGM
 * service, frame counter or parity advancement. Completion performs the
 * original one extra transition tick and completes the main iteration.
 * The callback can read em_frame_input() to honor movie skip requests.
 * Every step is one vblank, movie steps included: the movie the pump plays
 * is paced by the game's fields (em_movie_field.h), never by a host clock,
 * so the pump returns 0 on the step of the vblank in which 00203350
 * returns (its second closing 001009C8 wait) and the iteration's P reads
 * that vblank's field.
 */
typedef int (*EmFrameMoviePump)(void *user);
void em_frame_set_movie_pump(EmFrameMoviePump pump, void *user);
/* The movie's vblank work: on every step after the one that armed the
 * movie, while 00203350 holds the iteration, right after the step's vblank
 * (the field toggle, em_frame_d810E88) and before the sound service's
 * field. `field` is the field the vblank latched, `vblank` the step's
 * index from the first step (the field clock the sound producers render
 * on: field n's samples end at floor((n + 1) * 800.8), em_replay_audio.h).
 * NULL uninstalls it. */
typedef void (*EmFrameMovieVblank)(void *user, int field, uint64_t vblank);
void em_frame_set_movie_vblank(EmFrameMovieVblank vblank, void *user);
/* The vblanks delivered so far (one per em_frame_step, from the first). */
uint64_t em_frame_vblanks(void);

/* Main-loop step F, 001FCA10 (the shared message service), right after the
 * task dispatch (step E): since WP-8 the live message service
 * (em_message_live.h) is installed here at bring-up. tick returns -1 on a
 * fault (the frame quits); render draws the frame's message glyphs under
 * the transition. NULL clears. */
typedef struct {
    int (*tick)(void *context);
    void (*render)(void *context, EmGfx *gfx);
    void *context;
} EmFrameMessageService;
void em_frame_set_message_service(const EmFrameMessageService *service);
/* Main-loop step I (0x1AAF6C), 001B5B70, the rumble countdown: it runs every
 * frame, after the full-screen transition (step G) and not gated
 * (ORIGINAL_FRAME_ORDER.md section 1). The game installs the pad actuator's
 * service (em_pad_actuator_step_i); -1 is a fault (the frame quits). NULL
 * uninstalls it. */
void em_frame_set_step_i(int (*service)(void *context), void *context);
/* Main-loop step K (0x1AAFB0), 001D7410, the GS read-back queue's drain:
 * every iteration the movie does not hold, after step I (J, 00100A60,
 * returned 0 in every traced frame and calls nothing after it). The game
 * installs the render context's (em_rcl_001D7410); -1 is a fault (the
 * frame quits). NULL uninstalls it. */
void em_frame_set_step_k(int (*service)(void *context), void *context);

/* Step C's pad block D_00810E40..D_00810E69 (0x2A bytes, original layout):
 * the game installs em_pad_actuator's block, the one storage of those bytes
 * apart from the gait +0x17 and the analog bytes +0x24..+0x27 (the
 * EmPadUnpack of em_frame_pad_block). Step C runs 001B57E0 over it; without
 * one installed step C faults and the frame loop stops. */
void em_frame_set_pad_block(uint8_t *head);

/* After step E's task dispatch: -1 means a task latched a fault (the
 * screen-module loader, em_scene_bindings_module_loader_check) and the
 * frame loop stops. NULL uninstalls it. */
void em_frame_set_task_check(int (*check)(void *context), void *context);

/* Main-loop step B (0x1AAF34), 001D1AE0(D_00810E80): the frame buffer
 * set-up of the render context (em_rcl_001D1AE0). It runs at the top of every
 * main iteration, not while the blocking movie holds the iteration; `index`
 * is the signed halfword D_00810E80. -1 is a fault (the frame quits). NULL
 * uninstalls it. */
/* EM_FRAME_TIMING's GS-frame columns: a probe of the last GS frame's cost
 * (em_gs_frame_live_cost): wall and busiest-worker CPU time, the workers,
 * and the frames run so far; and the presentation's totals
 * (em_gfx_present_cost; has_present 0 without them): the time blocked on a
 * window drawable and waiting for the GS field. NULL: none. */
typedef struct EmFrameGsCost {
    double wall_ns, cpu_max_ns;
    uint64_t runs;
    unsigned workers;
    int has_present;
    double display_wait_ns, field_wait_ns;
} EmFrameGsCost;
void em_frame_set_timing_probe(int (*probe)(void *ctx, EmFrameGsCost *out), void *ctx);
/* A callback run after every em_frame_step of em_frame_run (EM_STATE_TRACE,
 * em_scene_bindings_state_trace_install); NULL removes it. */
void em_frame_set_after_step(void (*fn)(void));
/* The callback em_frame_set_after_step installed (a second trace chains after it). */
void (*em_frame_after_step(void))(void);

void em_frame_set_step_b(int (*service)(void *context, int32_t index), void *context);
/* The bytes of D_00810E80 (a halfword, 0 or 1; step W flips it), for the
 * render context's view. */
uint8_t *em_frame_d810E80(void);

/* Main-loop steps V (0x1AB0F4, 001D2300: the frame's DMA list and kick) and
 * W (0x1AB118, 001D2580(field): render context +0x98 = the field bit). V runs
 * after the iteration's drawing and before the port presents the frame (the
 * presentation is V's kick); then D_00810E80 flips and W receives the field
 * read before the flip, as the original loop reads D_00810E88 first. Neither
 * runs while the blocking movie holds the iteration. -1 is a fault (the
 * frame quits). NULL uninstalls them. */
void em_frame_set_step_vw(int (*step_v)(void *context), int (*step_w)(void *context, int32_t field),
                          void *context);
/* Main-loop steps R (0x1AB020: 001AB4E0 with the screen offset 0x70003B94 /
 * 96) and U (0x1AB0EC: 00100550 on the display environment D_00810E80
 * selects; `buffer` is D_00810E80), after the vblank P and before step V,
 * in that order, on every iteration the movie does not hold
 * (em_display_env_live). -1 is a fault (the frame quits). NULL uninstalls
 * them. */
void em_frame_set_step_ru(int (*step_r)(void *context), int (*step_u)(void *context, int32_t buffer),
                          void *context);
/* The bytes of D_00810E88 (a halfword: the field bit the vblank handler
 * 0x1AB140 stores from the GS CSR), for the render context's view. The
 * port's field is the original's: the GS field alternates at every vblank
 * (fld == vsync & 1 on every fork route row), and each em_frame_step
 * delivers one vblank at its top, where the vblank count D_00810E90
 * advances too, and toggles it there. It starts at 1: the start-up waits
 * for an odd field (0x1AAEFC), so the first loop top holds (D_00810E80,
 * D_00810E88) = (0, 1). Outside movies every iteration takes one vblank,
 * so the field read at steps V and W equals D_00810E80 and the loop top
 * holds D_00810E88 = 1 - D_00810E80 (docs/MAIN_LOOP_AND_GAP.md section 2.4,
 * the 15 route snapshots); loads move only the buffer index. A movie takes
 * its own number of vblanks inside one iteration and always ends on a
 * field-1 vblank (em_movie_field.h), so its iteration's P reads field 1
 * and the relation afterwards follows D_00810E80 at the movie's entry: 1
 * keeps D_00810E88 = 1 - D_00810E80 (the fork's New Game movie, newgame
 * d0), 0 makes them equal at the loop top (the fork's departure movie,
 * route 15 rows 442..809). Nothing reads the field between the step's top
 * and step V. */
uint8_t *em_frame_d810E88(void);
/* (D_00810E80, D_00810E88) as the loop top held them, before this step's
 * vblank, and the vblanks delivered up to then (D_00810E90's count from the
 * first step): what the original route rows sample as fi, fld and vs (the
 * level smoke's rows). Any pointer may be NULL. */
void em_frame_loop_top(uint16_t *d810E80, uint16_t *d810E88, uint64_t *vblanks);
/* Comparison only (EM_START_AT_FIELD, em_start_at.c): the field bit
 * D_00810E88 takes the other value from now on, so the relation between
 * the frame index and the field at the loop top flips (in the original
 * only a movie, which takes its own number of vblanks inside one
 * iteration, sets that relation: GS_EXACT.md 10.4 "The field clock"). */
void em_frame_flip_field(void);

/* The sound service: `field` runs at the top of every em_frame_step (one
 * NTSC field: the vblank handler's D_00810E90 and the IOP's field work;
 * around a movie: once more in the arming step, after the movie's start,
 * and not in the step after the movie: SOUND_SECOND_HALF.md 5 item 11),
 * `step_h` at main-loop step H (0x1AAF64, 001FB100's lane service 001F9CF0),
 * after the transition (G) and before step I, skipped while D_00821058 == 1
 * (em_frame_movie_active). The game installs em_stream_live's; -1 is a
 * fault (the frame quits). NULL uninstalls it. */
typedef struct {
    int (*field)(void *context);
    int (*step_h)(void *context);
    void *context;
    /* Optional: the step after a movie runs no field (the arming step ran
     * the first 001009C8 wait's exchange after the movie's prologue; every
     * movie step's field is its own vblank's), so its loop-top sound sample
     * is taken by this instead (em_stream_live_top_sample). */
    int (*top)(void *context);
} EmFrameSoundService;
void em_frame_set_sound_service(const EmFrameSoundService *service);

void em_frame_set_movie_active(int active);
/* The D_00821058 == 1 mirror: the frame in which 00203350 plays (the
 * original then runs 001D1C10, which sets render flag 4). */
int em_frame_movie_active(void);
/* 1 from the return of 00203350 to the end of that iteration (its steps N..W:
 * the movie frame, whose step V the original runs with render flag 4 set by
 * 001D1C10, RENDER_CONTEXT.md 9.4), else 0. */
int em_frame_movie_frame(void);

#ifdef __cplusplus
}
#endif

#endif /* EM_FRAME_H */
