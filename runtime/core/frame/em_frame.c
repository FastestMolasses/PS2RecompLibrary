/*
 * Origin: extermination-port/src/game/em_frame.c @ 61ae64aa
 * Status: reference
 * Adapt:  See em_frame.h. Depends on this game's fade, pad-read and startup translations (game/em_fade.h,
 *         game/em_startup_load_gaps.h) and on the contracts in runtime/include. The host quit gate (em_frame_set_quit_gate: a card write finishes before the quit) and the pulled-out
 *         controller answers (pad_presence) are reusable; so are
 *         em_frame_step's structure, frame_pace_ntsc (absolute deadlines, no catch-up burst, headless runs
 *         unpaced) and em_frame_run's EM_FRAME_TIMING columns.
 * (PS2RecompLibrary copy: not compiled or tested here. #include paths are the port's
 *  ("game/...", "em_*.h"); map them to runtime/core/<service>/ and runtime/include/.
 *  See knowledge/ps2/frame_timing_and_boot.md.)
 */
/* Native presentation loop for original main 001AAE40.
 *
 * The readable gs_readback_queue_run.c establishes the relevant order:
 * frame begin -> input unpack -> 001AEBE0 letterbox fade -> task dispatch
 * -> audio service -> 001AEE70 full-screen transition -> optional blocking
 * movie 00203350 -> movie-only frame close and second transition tick
 * -> vsync/present -> parity and main-frame count.
 *
 * Hardware packet/DMA/GS bookkeeping belongs to the native gfx backend.
 * Step C runs the original pad read 001B57E0 (em_slg_001B57E0, with
 * 001B5F40) over the pad block D_00810E40..7B; its read calls the original
 * unpacker 001B5940 (em_pad_unpack) on a libpad buffer built from the
 * native pad; 001B5B70 is an actuator countdown, not edge post-processing.
 * Native consumers see canonical EM_PAD bits, while original button words
 * swap their high/low bytes. See em_frame.h for the explicit boundary.
 *
 * A native movie pump presents incrementally while the ordinary engine
 * iteration is suspended. This preserves the blocking movie call's task,
 * fade, audio-service and main-counter behavior without blocking the OS
 * event loop. Its return completes the one pending main iteration. Each
 * step is one vblank (the field toggles at its top), so the movie takes
 * exactly the vblanks its code waits for (em_movie_field.h).
 */
#include "game/em_frame.h"

#include "em_gamepad.h"

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "em_input.h"
#include "em_platform.h"
#include "game/em_startup_load_gaps.h"
#include "game/em_task.h"

/* em_frame_set_frame_tail: a comparison hook (EM_START_AT's end-of-frame
 * script step) run once the whole frame has run, before the counter moves;
 * it changes nothing the game computes. */
static void (*s_frame_tail)(void);
void em_frame_set_frame_tail(void (*fn)(void)) { s_frame_tail = fn; }

static struct {
    EmWindow    *win;
    EmGfx       *gfx;
    bool         quit;
    uint32_t     counter;     /* 0x70003B64 lifetime frame counter */
    uint32_t     serial;      /* frame steps run; never stored or reset (host only) */
    uint32_t     parity;      /* 0x00810E80 frame index (0/1) */
    uint16_t     field;       /* 0x00810E88 field bit (em_frame_d810E88) */
    uint16_t     top_field;   /* D_00810E88 at the loop top, before this step's vblank */
    uint64_t     vblanks;     /* vblanks delivered (one per step, em_frame_vblanks) */
    EmFrameInput input;       /* canonical view of pad_block */
    EmPadUnpack  pad_block;   /* 0x00810E70 block + 0x00810E40 analog bytes */
    uint8_t     *pad_head;    /* D_00810E40..69 (em_pad_actuator's block) */
    uint8_t      pad_2A[6];   /* D_00810E6A..6F: +0x2A, 001B5F40's read-time mode id */
    int          pad_out;     /* the controller pulled out (libpad answers 0) */
    int          pad_analog;  /* the controller's mode is analog (id 7); a pad put back starts digital (4) */
    int          gp_attached; /* the real controller attached on the previous step C */
    uint8_t      raw[8];      /* this step's native libpad read buffer */
    EmScreenFade screen_fade;         /* 001AEBE0: letterbox bars */
    EmTransitionFade transition;     /* 001AEE70: full-screen effect */
    uint8_t      screen_request;      /* 0x70003B90 drawing gate */
    uint8_t      screen_suppress;     /* 0x008106C4 drawing gate */
    bool         movie_active;        /* 0x00821058 == 1 */
    bool         movie_suspended;     /* main iteration stopped at phase M */
    bool         movie_frame;         /* this iteration's movie returned (em_frame_movie_frame) */
    bool         suspended_draw_transition;
    /* The sound service's field ran ahead of the field toggle (the arming
     * step's first 001009C8 exchange): the step after the movie skips it. */
    bool         sound_field_ahead;
    /* the frame's 2D layer, drawn by the GPU overlay pass at the frame's
     * end unless slot 1 put it into the GS field (EmFrameSlot1) */
    EmFrameSlot1 slot1;
    bool         bars_draw, message_draw, transition_draw;
    EmFrameMoviePump movie_pump;
    void        *movie_user;
    EmFrameMovieVblank movie_vblank;
    void        *movie_vblank_user;
    EmFrameMessageService message;    /* step F 001FCA10 presenter */
    int (*step_i)(void *);            /* step I 001B5B70 (em_pad_actuator) */
    void        *step_i_context;
    int (*step_k)(void *);            /* step K 001D7410 (em_render_context_live) */
    void        *step_k_context;
    int (*task_check)(void *);        /* after step E: a latched task fault */
    void        *task_check_context;
    int (*step_b)(void *, int32_t);   /* step B 001D1AE0 (em_render_context_live) */
    void        *step_b_context;
    int (*step_v)(void *);            /* step V 001D2300 (em_render_context_live) */
    int (*step_w)(void *, int32_t);   /* step W 001D2580 */
    void        *step_vw_context;
    int (*step_r)(void *);            /* step R 001AB4E0 (em_display_env_live) */
    int (*step_u)(void *, int32_t);   /* step U 00100550 (em_display_env_live) */
    void        *step_ru_context;
    EmFrameSoundService sound;        /* the field and step H 001FB100 */
    bool         pace_initialized;
    bool         uncapped;
    bool         unpaced;   /* em_frame_set_unpaced (EM_START_AT's boot) */
    struct timespec next_deadline;
    /* EM_INPUT_TEST bookkeeping */
    bool         input_test;
    EmPadState   prev_pad;
    /* EM_MOVE_TEST: pad is script-driven; ignore real key events */
    bool         input_scripted;
} s_frame;

void em_frame_init(EmWindow *win, EmGfx *gfx)
{
    memset(&s_frame, 0, sizeof s_frame);
    s_frame.win     = win;
    s_frame.gfx     = gfx;
    s_frame.quit    = false;
    s_frame.counter = 0;
    s_frame.parity  = 0;
    /* 0x1AAEFC: the start-up waits until the handler has latched an odd
     * field, so the first loop top holds (D_00810E80, D_00810E88) = (0, 1). */
    s_frame.field   = 1;
    s_frame.input   = (EmFrameInput){ 0x80, 0x80, 0x80, 0x80, 0, 0, 0 };
    /* pad_block stays zero, like the original .bss block. */
    em_screen_fade_init(&s_frame.screen_fade);
    em_transition_fade_init(&s_frame.transition);

    em_input_init();
    em_task_init();

    const char *env    = getenv("EM_INPUT_TEST");
    s_frame.input_test = env && env[0] == '1';
    env                    = getenv("EM_MOVE_TEST");
    s_frame.input_scripted = env && env[0] == '1';
    em_input_pad(&s_frame.prev_pad);
}

void em_frame_request_quit(void)        { s_frame.quit = true; }

/* The host's quit and its gate (em_frame_set_quit_gate); host only. */
static int (*s_quit_gate)(void *);
static void *s_quit_gate_context;
static bool s_host_quit;
static uint32_t s_host_quit_wait;

void em_frame_set_quit_gate(int (*gate)(void *context), void *context)
{
    s_quit_gate = gate;
    s_quit_gate_context = context;
}

static void host_quit_request(void) { s_host_quit = true; }

/* After step C's events: a host quit becomes the quit unless the gate holds
 * it (then it is asked again at each step C). */
static void host_quit_gate(void)
{
    if (!s_host_quit || s_frame.quit) return;
    if (s_quit_gate && s_host_quit_wait < 600u && s_quit_gate(s_quit_gate_context)) {
        if (s_host_quit_wait++ == 0) printf("quit: waiting for the memory card to finish\n");
        return;
    }
    s_frame.quit = true;
}

void em_frame_fade_start(int dir, int speed)
{
    em_frame_fade_start_colour(dir, speed, EM_FADE_BLACK);
}

void em_frame_fade_start_colour(int dir, int speed, uint8_t colour)
{
    if (dir > 0)
        em_transition_fade_out(&s_frame.transition, (int16_t)speed, colour);
    else
        em_transition_fade_in(&s_frame.transition, (int16_t)speed, colour);
}

void em_frame_fade_clear(uint8_t colour)
{
    em_transition_fade_clear(&s_frame.transition, colour);
}

void em_frame_fade_full(uint8_t colour)
{
    em_transition_fade_full(&s_frame.transition, colour);
}

void em_frame_fade_flash(int speed)
{
    em_transition_fade_flash(&s_frame.transition, (int16_t)speed);
}

const EmTransitionFade *em_frame_transition(void) { return &s_frame.transition; }
float em_frame_fade_level(void) { return s_frame.transition.level / 255.0f; }
int em_frame_fade_active(void)
{
    return s_frame.transition.substate == 1 || s_frame.transition.substate == 3;
}

void em_frame_set_movie_active(int active) { s_frame.movie_active = active != 0; }
int em_frame_movie_active(void) { return s_frame.movie_active; }
int em_frame_movie_frame(void) { return s_frame.movie_frame; }

void em_frame_set_movie_pump(EmFrameMoviePump pump, void *user)
{
    s_frame.movie_pump = pump;
    s_frame.movie_user = user;
}

void em_frame_set_movie_vblank(EmFrameMovieVblank vblank, void *user)
{
    s_frame.movie_vblank = vblank;
    s_frame.movie_vblank_user = user;
}

uint64_t em_frame_vblanks(void) { return s_frame.vblanks; }

void em_frame_set_task_check(int (*check)(void *context), void *context)
{
    s_frame.task_check = check;
    s_frame.task_check_context = context;
}

void em_frame_set_pad_block(uint8_t *head)
{
    s_frame.pad_head = head;
}

void em_frame_set_step_i(int (*service)(void *context), void *context)
{
    s_frame.step_i = service;
    s_frame.step_i_context = context;
}

void em_frame_set_step_k(int (*service)(void *context), void *context)
{
    s_frame.step_k = service;
    s_frame.step_k_context = context;
}

void em_frame_set_sound_service(const EmFrameSoundService *service)
{
    if (service)
        s_frame.sound = *service;
    else
        memset(&s_frame.sound, 0, sizeof s_frame.sound);
}

void em_frame_set_message_service(const EmFrameMessageService *service)
{
    if (service)
        s_frame.message = *service;
    else
        memset(&s_frame.message, 0, sizeof s_frame.message);
}

void em_frame_screen_fade_start(int dir, int speed)
{
    if (dir > 0)
        em_screen_fade_out(&s_frame.screen_fade, (int16_t)speed);
    else
        em_screen_fade_in(&s_frame.screen_fade, (int16_t)speed);
}

void em_frame_screen_fade_gate(uint8_t request, uint8_t suppress)
{
    s_frame.screen_request = request;
    s_frame.screen_suppress = suppress;
}

const EmScreenFade *em_frame_screen_fade(void) { return &s_frame.screen_fade; }

void em_frame_set_slot1(const EmFrameSlot1 *slot1)
{
    if (slot1)
        s_frame.slot1 = *slot1;
    else
        memset(&s_frame.slot1, 0, sizeof s_frame.slot1);
}

/* 001AEE70's packet half after its state step (steps G and O). */
static void frame_transition_packets(bool draw)
{
    if (s_frame.slot1.fade)
        s_frame.slot1.fade((int)(int16_t)s_frame.parity, s_frame.transition.level, s_frame.transition.colour,
                           draw);
}

static void frame_transition_draw(void)
{
    float level = em_frame_fade_level();
    float rgb[3] = {level, level, level};
    em_gfx_overlay_canvas(s_frame.gfx, EM_GFX_OVERLAY_W, EM_GFX_OVERLAY_H);
    if (s_frame.transition.colour == EM_FADE_BLACK)
        em_gfx_overlay_rect_sub(s_frame.gfx, 0, 0, EM_GFX_OVERLAY_W,
                                EM_GFX_OVERLAY_H, rgb);
    else
        em_gfx_overlay_rect_add(s_frame.gfx, 0, 0, EM_GFX_OVERLAY_W,
                                EM_GFX_OVERLAY_H, rgb);
}

static void frame_screen_fade_draw(void)
{
    /* 001AE900's two rectangles cover the first/last 32 of 224 field
     * lines, hence 64 of the native 448-line canvas. */
    const float bar_height = EM_GFX_OVERLAY_H / 7.0f;
    float level = s_frame.screen_fade.level / 255.0f;
    float rgb[3] = {level, level, level};
    em_gfx_overlay_canvas(s_frame.gfx, EM_GFX_OVERLAY_W, EM_GFX_OVERLAY_H);
    em_gfx_overlay_rect_sub_before_text(s_frame.gfx, 0, 0, EM_GFX_OVERLAY_W, bar_height, rgb);
    em_gfx_overlay_rect_sub_before_text(s_frame.gfx, 0, EM_GFX_OVERLAY_H - bar_height,
                            EM_GFX_OVERLAY_W, bar_height, rgb);
}

/* The frame's 2D layer on the GPU overlay pass: the letterbox bars, the
 * message glyph strips and the transition fade (the pass orders them: bars
 * under the text, the fade over everything), unless step V drew the
 * frame's slot 1, which holds all three, into the GS field. */
static void frame_2d_overlays(void)
{
    const bool field = s_frame.slot1.in_field && s_frame.slot1.in_field();
    if (s_frame.bars_draw && !field) frame_screen_fade_draw();
    if (s_frame.message_draw && s_frame.message.render)
        s_frame.message.render(s_frame.message.context, s_frame.gfx);
    if (s_frame.transition_draw && !field) frame_transition_draw();
    s_frame.bars_draw = s_frame.message_draw = s_frame.transition_draw = false;
}
const EmFrameInput *em_frame_input(void){ return &s_frame.input; }
const EmPadUnpack *em_frame_pad_block(void) { return &s_frame.pad_block; }

static void frame_input_from_block(void)
{
    const EmPadUnpack *block = &s_frame.pad_block;
    EmFrameInput *in = &s_frame.input;
    in->lx       = block->lx;
    in->ly       = block->ly;
    in->rx       = block->rx;
    in->ry       = block->ry;
    in->held     = em_pad_swap(block->held);
    in->pressed  = em_pad_swap(block->pressed);
    in->released = em_pad_swap((uint16_t)(block->prev_held & ~block->held));
}

void em_frame_pad_record_001B5BC0(const uint8_t rec[5], const uint8_t *prev)
{
    em_pad_record_001B5BC0(&s_frame.pad_block, rec, prev);
    frame_input_from_block();
}

void em_frame_store_counter_70003B64(uint32_t value) { s_frame.counter = value; }

/* D_00810E6A, the pad block's +0x2A halfword: 001B5F40's read-time mode id
 * (7: the DualShock's analog mode). Read only (the options screen). */
uint16_t em_frame_d810E6A(void) { return (uint16_t)(s_frame.pad_2A[0] | s_frame.pad_2A[1] << 8); }

/* See em_frame.h: the original-layout words need no remapping; the native
 * EM_PAD view (s_frame.input) is the swapped one. */
void em_frame_scene_input(EmSceneState *scene)
{
    if (!scene)
        return;
    scene->d810E74 = s_frame.pad_block.pressed;
    scene->d810E70 = s_frame.pad_block.held;
    scene->d810E50 = s_frame.pad_head ? s_frame.pad_head[0x10] : 0;   /* 001B5F40's phase byte */
}
void em_frame_scene_input_hold(EmSceneState *scene, uint32_t bits)
{
    if (scene)
        scene->d810E70 |= bits;
}

EmWindow *em_frame_window(void)         { return s_frame.win; }
EmGfx    *em_frame_gfx(void)            { return s_frame.gfx; }
uint32_t  em_frame_counter(void)        { return s_frame.counter; }
uint32_t  em_frame_serial(void)         { return s_frame.serial; }
const uint32_t *em_frame_counter_storage(void) { return &s_frame.counter; }
uint32_t  em_frame_parity(void)         { return s_frame.parity; }

/* The host's frame pacing (frame_pace_ntsc): the pacing flags and the
 * CLOCK_MONOTONIC deadline. Host state only (no original counterpart);
 * tools/test_new_game_switch.py leaves these bytes out of its comparison. */
const void *em_frame_host_pacing(size_t *size)
{
    *size = (size_t)((const char *)(&s_frame.next_deadline + 1) - (const char *)&s_frame.pace_initialized);
    return &s_frame.pace_initialized;
}
void em_frame_set_unpaced(int on)
{
    if (s_frame.unpaced && !on && s_frame.pace_initialized)
        clock_gettime(CLOCK_MONOTONIC, &s_frame.next_deadline);   /* no catch-up burst */
    s_frame.unpaced = on != 0;
}

/* The low two bytes of the (little-endian) parity word are the halfword
 * D_00810E80 (0 or 1). */
uint8_t  *em_frame_d810E80(void)        { return (uint8_t *)&s_frame.parity; }
uint8_t  *em_frame_d810E88(void)        { return (uint8_t *)&s_frame.field; }

void em_frame_flip_field(void) { s_frame.field ^= 1u; }

void em_frame_loop_top(uint16_t *d810E80, uint16_t *d810E88, uint64_t *vblanks)
{
    if (d810E80) *d810E80 = (uint16_t)s_frame.parity;
    if (d810E88) *d810E88 = s_frame.top_field;
    if (vblanks) *vblanks = s_frame.vblanks - 1u;   /* this step's vblank came after the loop top */
}

void em_frame_set_step_vw(int (*step_v)(void *context), int (*step_w)(void *context, int32_t field),
                          void *context)
{
    s_frame.step_v = step_v;
    s_frame.step_w = step_w;
    s_frame.step_vw_context = context;
}

void em_frame_set_step_ru(int (*step_r)(void *context), int (*step_u)(void *context, int32_t buffer),
                          void *context)
{
    s_frame.step_r = step_r;
    s_frame.step_u = step_u;
    s_frame.step_ru_context = context;
}

void em_frame_set_step_b(int (*service)(void *context, int32_t index), void *context)
{
    s_frame.step_b = service;
    s_frame.step_b_context = context;
}

/* EM_INPUT_TEST=1: one compact line per pad-state change. */
static void input_test_print(const EmPadState *pad)
{
    printf("pad 0x%04x [", pad->buttons);
    const char *sep = "";
    for (int b = 0; b < 16; b++) {
        if (pad->buttons & (1u << b)) {
            printf("%s%s", sep, em_pad_button_name(b));
            sep = " ";
        }
    }
    printf("] L(%+.1f,%+.1f) R(%+.1f,%+.1f)\n",
           pad->lx, pad->ly, pad->rx, pad->ry);
    fflush(stdout);
}

static bool pad_changed(const EmPadState *a, const EmPadState *b)
{
    return a->buttons != b->buttons ||
           a->lx != b->lx || a->ly != b->ly ||
           a->rx != b->rx || a->ry != b->ry;
}

/* The pad block D_00810E40..D_00810E7B as one byte image for 001B57E0:
 * +0x00..+0x29 is em_pad_actuator's block (installed with
 * em_frame_set_pad_block), except the gait byte +0x17 and the analog bytes
 * +0x24..+0x27, and +0x30..+0x3B are the EmPadUnpack fields (em_input.h);
 * +0x2A..+0x2F are this module's. */
static void pad_image_load(uint8_t image[EM_SLG_PAD_SIZE])
{
    const EmPadUnpack *u = &s_frame.pad_block;
    memcpy(image, s_frame.pad_head, 0x2A);
    image[0x17] = u->gait;
    image[0x24] = u->lx;
    image[0x25] = u->ly;
    image[0x26] = u->rx;
    image[0x27] = u->ry;
    memcpy(image + 0x2A, s_frame.pad_2A, sizeof s_frame.pad_2A);
    const uint16_t out[6] = {u->held, u->prev_held, u->pressed, u->prev_pressed, u->repeat,
                             (uint16_t)u->repeat_timer};
    for (unsigned i = 0; i < 6; ++i) {
        image[0x30 + 2 * i] = (uint8_t)out[i];
        image[0x31 + 2 * i] = (uint8_t)(out[i] >> 8);
    }
}

static uint16_t half(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }

static void pad_image_store(const uint8_t image[EM_SLG_PAD_SIZE])
{
    EmPadUnpack *u = &s_frame.pad_block;
    for (unsigned at = 0; at < 0x2A; ++at)
        if (at != 0x17 && (at < 0x24 || at > 0x27)) s_frame.pad_head[at] = image[at];
    u->gait = image[0x17];
    u->lx = image[0x24];
    u->ly = image[0x25];
    u->rx = image[0x26];
    u->ry = image[0x27];
    memcpy(s_frame.pad_2A, image + 0x2A, sizeof s_frame.pad_2A);
    u->held = half(image + 0x30);
    u->prev_held = half(image + 0x32);
    u->pressed = half(image + 0x34);
    u->prev_pressed = half(image + 0x36);
    u->repeat = half(image + 0x38);
    u->repeat_timer = (int16_t)half(image + 0x3A);
}

/* libpad (the platform pad boundary). The native pad is a DualShock 2 on
 * port 0, slot 0. Connected, scePadGetState answers 6 (stable); the pad
 * block starts in the state libpad's negotiation leaves (em_pad_actuator.h:
 * phase 4, mode id 7).
 *
 * A pulled-out pad (docs/FIDELITY_FEATURES.md "A controller pulled out"): the
 * Mac's controller detached on this step answers 0 (disconnected) from this
 * frame on, as the original's settled answer with port 1 empty (the fork,
 * decomp build/fork_refs/pad_pull/absent: 6 once, 7 for 10 frames, then 0;
 * the game's 001B5F40 resets the phases on 7 and on 0 alike); 001B5F40 then
 * resets its phases and the reads stop. It is put back when a controller
 * attaches or a mapped key is pressed (the keyboard takes over), and answers
 * as the fork's DualShock 2 put back (pad_pull/back) without libpad's
 * busy frames (state 5) and its 52-frame detection, at the host's
 * speed: state 6; 00110E58 mode 1 (the current id) 4, a fresh pad being
 * digital, until the main-mode set 00110F60(1, 3) answers 1 and makes it 7;
 * mode 2 (the extended id) 0 (the game keeps the id from mode 1 when it is 0
 * or the same; not measured); mode 4 (the table's count, a3 -1) 2 (only its
 * nonzero is tested; not measured); the actuator alignment 001110B0 1. The
 * phases then run 0, 1, 0, 2, 4 on four frames as on the fork (0, 1, 0, 2,
 * 4 with busy frames between). */
static int pad_00110B80(void *ctx, int32_t port, int32_t slot, int32_t *ret)
{
    (void)ctx;
    if (port != 0 || slot != 0) {
        fprintf(stderr, "em_frame: 00110B80 on port %d slot %d, which the native pad does not have\n",
                (int)port, (int)slot);
        return -1;
    }
    *ret = s_frame.pad_out ? 0 : 6;
    return 0;
}

static int pad_refused(const char *what, int32_t port, int32_t slot)
{
    fprintf(stderr, "em_frame: %s on port %d slot %d, which the native pad does not answer\n", what, (int)port,
            (int)slot);
    return -1;
}

static int pad_00110E58(void *ctx, int32_t port, int32_t slot, int32_t a2, int32_t a3, int32_t *ret)
{
    (void)ctx;
    if (port != 0 || slot != 0 || s_frame.pad_out) return pad_refused("00110E58", port, slot);
    if (a2 == 1 && a3 == 0) *ret = s_frame.pad_analog ? 7 : 4;
    else if (a2 == 2 && a3 == 0) *ret = 0;
    else if (a2 == 4 && a3 == -1) *ret = 2;
    else return pad_refused("00110E58 with a mode other than (1, 0), (2, 0), (4, -1)", port, slot);
    return 0;
}

static int pad_00110F60(void *ctx, int32_t port, int32_t slot, int32_t a2, int32_t a3, int32_t *ret)
{
    (void)ctx;
    if (port != 0 || slot != 0 || s_frame.pad_out || a2 != 1 || a3 != 3)
        return pad_refused("00110F60 (other than the analog lock (1, 3))", port, slot);
    s_frame.pad_analog = 1;
    *ret = 1;
    return 0;
}

static int pad_001110B0(void *ctx, int32_t port, int32_t slot, uint8_t *data, int32_t *ret)
{
    (void)ctx; (void)data;
    if (port != 0 || slot != 0 || s_frame.pad_out) return pad_refused("001110B0", port, slot);
    *ret = 1;
    return 0;
}

/* The controller pulled out or put back, from the real pad's attachment:
 * see the libpad comment above. */
static void pad_presence(void)
{
    const int attached = em_input_gamepad_attached();
    if (s_frame.gp_attached && !attached && !s_frame.pad_out) {
        s_frame.pad_out = 1;
        s_frame.pad_analog = 0;
    } else if (s_frame.pad_out && (attached || em_input_keyboard_active())) {
        s_frame.pad_out = 0;
    }
    s_frame.gp_attached = attached;
}

/* 001B5940(out, pad, analog): em_pad_unpack over the image's fields with
 * this step's native read buffer (its libpad read 00110B38). */
static int pad_001B5940(void *ctx, uint8_t *out, uint8_t *pad, int32_t analog, int32_t *ret)
{
    (void)ctx;
    uint8_t *image = pad;
    if (out != image + EM_SLG_PAD_OUT) return -1;
    pad_image_store(image);
    uint32_t port = (uint32_t)image[4] | (uint32_t)image[5] << 8 | (uint32_t)image[6] << 16 |
                    (uint32_t)image[7] << 24;
    *ret = em_pad_unpack(&s_frame.pad_block, s_frame.raw, port, analog);
    pad_image_load(image);
    return 0;
}

/* Step C: pump platform events, sample the native pad (the keyboard and the
 * controller, em_input_pad; headless runs ignore a connected controller),
 * then 001B57E0 -> 001B5F40 -> 001B5940 over the pad block. 0, or -1 on a
 * fault (no pad block installed, or a libpad step the native pad does not
 * model). */
static int frame_input_read(void)
{
    EmEvent ev;
    while (em_window_poll(s_frame.win, &ev)) {
        if (!s_frame.input_scripted) em_input_handle_event(&ev);
        switch (ev.type) {
            case EM_EVENT_QUIT:
                host_quit_request();
                break;
            case EM_EVENT_KEY_DOWN:
                if (ev.key == EM_KEY_ESCAPE) host_quit_request();
                break;
            default:
                break;
        }
    }
    /* Ungated, a host quit stops the loop after this step, as it always did. */
    host_quit_gate();

    EmPadState pad;
    em_input_pad(&pad);

    if (s_frame.input_test && pad_changed(&pad, &s_frame.prev_pad)) {
        input_test_print(&pad);
        s_frame.prev_pad = pad;
    }

    if (!s_frame.pad_head) {
        fprintf(stderr, "em_frame: step C: no pad block D_00810E40 installed (em_frame_set_pad_block)\n");
        return -1;
    }
    em_pad_raw(&pad, s_frame.raw);
    pad_presence();
    static const EmSlgPadWorkers workers = {NULL, pad_00110B80, pad_00110E58, pad_00110F60,
                                            pad_001110B0, pad_001B5940};
    uint8_t image[EM_SLG_PAD_SIZE];
    pad_image_load(image);
    if (em_slg_001B57E0(&workers, image) < 0)
        return -1;
    pad_image_store(image);

    frame_input_from_block();
    return 0;
}

/* NTSC frame pacing (~59.94 Hz = 60/1.001). See the call site in
 * em_frame_run. Monotonic absolute deadlines via clock_gettime. */
static void frame_pace_ntsc(void)
{
    const long period_ns = 16683350L;
    struct timespec *next = &s_frame.next_deadline;
    if (!s_frame.pace_initialized) {
        /* EM_UNCAPPED=1: no pacing, EM_UNCAPPED=0: paced. Unset, a headless
         * run is not paced (docs/PERFORMANCE.md P18: nothing it computes
         * depends on host time; the tests and harnesses always ran so) and a
         * windowed run is. */
        const char *e = getenv("EM_UNCAPPED");
        s_frame.uncapped = (e && e[0]) ? e[0] == '1' : em_headless();
        s_frame.pace_initialized = true;
        clock_gettime(CLOCK_MONOTONIC, next);
    }
    if (s_frame.uncapped || s_frame.unpaced) return;
    next->tv_nsec += period_ns;
    while (next->tv_nsec >= 1000000000L) { next->tv_nsec -= 1000000000L; next->tv_sec++; }
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    if (now.tv_sec > next->tv_sec ||
        (now.tv_sec == next->tv_sec && now.tv_nsec >= next->tv_nsec)) {
        *next = now; /* behind schedule: reset deadline without a catch-up burst */
        return;
    }
    struct timespec rem = { next->tv_sec - now.tv_sec, next->tv_nsec - now.tv_nsec };
    if (rem.tv_nsec < 0) { rem.tv_nsec += 1000000000L; rem.tv_sec--; }
    nanosleep(&rem, NULL);
}

int em_frame_step(void)
{
    if (s_frame.quit) return 0;
    /* One NTSC field per step, movie steps included. The vblank handler
     * 0x1AB140 latches the GS CSR's FIELD bit into D_00810E88; the field
     * alternates at every vblank. */
    s_frame.top_field = s_frame.field;
    s_frame.field ^= 1u;
    const uint64_t vblank = s_frame.vblanks++;
    /* 00203350 holding the iteration: the movie's own vblank work (its
     * display handler 00206030, the field's movie sound). */
    if (s_frame.movie_suspended && s_frame.movie_vblank)
        s_frame.movie_vblank(s_frame.movie_vblank_user, (int)s_frame.field, vblank);
    /* The handler's D_00810E90 and the IOP's field (em_stream_live_field).
     * An ordinary step's field toggle stands for its own P vblank, which
     * in the original comes after the iteration's steps B..K; the field's
     * exchange carries what those steps queued, so it runs here, at the
     * next step's top, and is the previous toggle's. While 00203350 holds
     * the iteration, every vblank's exchange runs before the work that
     * follows the wait it ends, so a movie step's exchange is its own
     * toggle's: the arming step runs the first 001009C8 wait's exchange
     * after the movie's prologue (below), and the step after the movie
     * has none here: the original's P found 00203350's last vblank
     * pending, its exchange already made, and the next iteration's top
     * runs in that field; the next exchange (001F9BF0's commands) follows
     * that top (SOUND_SECOND_HALF.md 5 item 11; decomp
     * build/sndpics/orig, every movie end). */
    if (s_frame.sound_field_ahead && !s_frame.movie_suspended) {
        s_frame.sound_field_ahead = false;
        if (s_frame.sound.top && s_frame.sound.top(s_frame.sound.context) < 0) {
            s_frame.quit = true;
            return 0;
        }
    } else if (s_frame.sound.field && s_frame.sound.field(s_frame.sound.context) < 0) {
        s_frame.quit = true;
        return 0;
    }

    /* B/C: native frame begin and the original input-unpack phase. */
    /* 001AB370 sets both sceGsDBuffDc clear colours (0x00811020/0x00811190)
     * to RGBA 0,0,0,0x80: the original draw buffer clears to black. */
    em_gfx_begin_frame(s_frame.gfx, 0.0f, 0.0f, 0.0f, 1.0f);
    em_gfx_present_tag(s_frame.gfx, s_frame.counter);   /* EM_PRESENT_LOG's tag */
    /* B: 001D1AE0(D_00810E80), the render context's buffer set-up; the
     * blocking movie holds the original iteration, so not while it plays. */
    if (!s_frame.movie_suspended && s_frame.step_b &&
        s_frame.step_b(s_frame.step_b_context, (int32_t)(int16_t)s_frame.parity) < 0)
        s_frame.quit = true;
    em_gamepad_poll();
    if (frame_input_read() < 0) {
        s_frame.quit = true;
        return 0;
    }

    if (s_frame.movie_suspended) goto movie_phase;

    /* D: 001AEBE0 updates the separate letterbox effect before tasks, then
     * fills its block and appends its slot-1 REF (em_fade_packets). */
    s_frame.bars_draw = em_screen_fade_tick(&s_frame.screen_fade, s_frame.screen_request,
                                            s_frame.screen_suppress) != 0;
    if (s_frame.slot1.letterbox)
        s_frame.slot1.letterbox((int)(int16_t)s_frame.parity, s_frame.screen_fade.level, s_frame.bars_draw);

    /* E/F/G: task requests affect the transition's SAME-frame tick. */
    em_task_dispatch();
    /* A task whose worker latched a fault (the screen-module loader's
     * slot-2 task) stops the game here: fail-stop, never a hung wait. */
    if (s_frame.task_check && s_frame.task_check(s_frame.task_check_context) < 0) {
        s_frame.quit = true;
        return 0;
    }
    /* F: 001FCA10, the message service, after every script worker. */
    if (s_frame.message.tick && s_frame.message.tick(s_frame.message.context) < 0)
        s_frame.quit = true;
    /* The glyph strips the message service built this frame: slot 1
     * holds them; the overlay pass draws them at the frame's end unless
     * slot 1 was drawn into the GS field (frame_2d_overlays). */
    s_frame.message_draw = true;
    s_frame.suspended_draw_transition =
        em_transition_fade_tick(&s_frame.transition) != 0;
    frame_transition_packets(s_frame.suspended_draw_transition);
    /* H: 001FB100 unless D_00821058 == 1 (a movie armed this frame): the
     * stream lanes' service 001F9CF0, the D_0028215B output-mode commit,
     * the D_00281B70 copy and 001FC6E0's delayed cues (em_stream_live_step_h;
     * docs/STREAM_LANES.md "Binding"). */
    if (!s_frame.movie_active && s_frame.sound.step_h &&
        s_frame.sound.step_h(s_frame.sound.context) < 0)
        s_frame.quit = true;
    /* I: 001B5B70, the rumble countdown. */
    if (s_frame.step_i && s_frame.step_i(s_frame.step_i_context) < 0)
        s_frame.quit = true;
    /* K: 001D7410, the GS read-back queue's drain (its count D_00275C08 = 0
     * at its end); called every frame, its gate is inside it. */
    if (s_frame.step_k && s_frame.step_k(s_frame.step_k_context) < 0)
        s_frame.quit = true;

    /* 00203350 blocks the original main iteration at M while playing.
     * Native presentation is incremental, so preserve that suspension
     * across calls: input/media/presentation run but tasks, fades and
     * the main iteration counter do not advance during playback. */
    if (s_frame.movie_active) {
        s_frame.movie_suspended = true;
        /* The movie driver owns the display while it plays (a boundary;
         * 00205050 stores its own environment at offset 0, the default
         * position): the picture is not placed by step U's registers
         * until step U runs again after it (em_gfx_gs_display_release). */
        em_gfx_gs_display_release(s_frame.gfx);
        /* The world list built before the movie is never kicked: after
         * 00203350 returns, 001D1C10 (step N) restarts the list with
         * 001D1AE0 before 001D2300 kicks it as the movie frame (render
         * flag 4). The GS frame drops the recorded world draws. */
        em_gfx_gs_world_drop(s_frame.gfx);
        /* 00203350's first 001009C8 wait returns on this step's vblank
         * (em_movie_field_begin); that vblank's exchange carries what the
         * iteration queued before it: the steps' commands and the movie's
         * sound prologue 001FBC50 / 001F9B20 (the original's first
         * exchange after the movie iteration's loop top). */
        if (s_frame.sound.field) {
            if (s_frame.sound.field(s_frame.sound.context) < 0) {
                s_frame.quit = true;
                return 0;
            }
            s_frame.sound_field_ahead = true;
        }
    }
movie_phase:
    if (s_frame.movie_suspended) {
        if (s_frame.movie_active && s_frame.movie_pump)
            s_frame.movie_active = s_frame.movie_pump(s_frame.movie_user) != 0;
        if (s_frame.movie_active && !s_frame.quit) {
            frame_2d_overlays();
            em_gfx_end_frame(s_frame.gfx);
            return 1;
        }
        /* N/O occur once after the blocking movie function returns. */
        s_frame.movie_suspended = false;
        s_frame.movie_frame = true;
        const bool o_draw = em_transition_fade_tick(&s_frame.transition) != 0;
        frame_transition_packets(o_draw);
        s_frame.suspended_draw_transition |= o_draw;
    }
    s_frame.transition_draw = s_frame.suspended_draw_transition;

    /* P: the vblank the original loop waits for is this step's, delivered
     * at its top (D_00810E88 as the handler latched it there). After a
     * movie it is the vblank of 00203350's last 001009C8 wait, already
     * pending when P polls D_00810E98. */
    /* R: 001AB4E0(0x70003B94, 0x70003B96), the two display environments
     * with the options' screen offset. S (001015A8 / 00101810) is step V's
     * draw environment (em_frame_kick) and T a kernel stub. U: 00100550 on
     * the environment D_00810E80 selects, the display registers the
     * presenter places the picture by. */
    if (s_frame.step_r && s_frame.step_r(s_frame.step_ru_context) < 0)
        s_frame.quit = true;
    if (s_frame.step_u && s_frame.step_u(s_frame.step_ru_context, (int32_t)(int16_t)s_frame.parity) < 0)
        s_frame.quit = true;
    /* V: 001D2300 builds the frame's list; its kick is the presentation. */
    if (s_frame.step_v && s_frame.step_v(s_frame.step_vw_context) < 0)
        s_frame.quit = true;
    frame_2d_overlays();
    em_gfx_end_frame(s_frame.gfx);
    /* W: the field is read first, then D_00810E80 flips, then 001D2580. */
    const int32_t field = (int16_t)s_frame.field;
    s_frame.parity ^= 1u;
    if (s_frame.step_w && s_frame.step_w(s_frame.step_vw_context, field) < 0)
        s_frame.quit = true;
    s_frame.movie_frame = false;
    if (s_frame_tail) s_frame_tail();
    s_frame.counter++;
    s_frame.serial++;
    return !s_frame.quit;
}

static int (*s_timing_probe)(void *ctx, EmFrameGsCost *out);
static void *s_timing_probe_ctx;

static void (*s_after_step)(void);

void em_frame_set_after_step(void (*fn)(void)) { s_after_step = fn; }
void (*em_frame_after_step(void))(void) { return s_after_step; }

void em_frame_set_timing_probe(int (*probe)(void *ctx, EmFrameGsCost *out), void *ctx)
{
    s_timing_probe = probe;
    s_timing_probe_ctx = ctx;
}

/* EM_FRAME_TIMING=<file>: a diagnostic that writes one line per step of
 * em_frame_run ("step wall_ns cpu_ns": the step's wall time and the main
 * thread's CPU time, the pacing sleep excluded; a step that ran the GS
 * frame adds "gs wall_ns busiest_worker_cpu_ns workers"; with the
 * presentation's totals every step ends in "p display_wait_ns field_wait_ns",
 * the step's time blocked on a window drawable and waiting for the GS field)
 * and prints a summary against the 16.683 ms NTSC period at exit. It changes
 * nothing the game computes. */
static int64_t timing_ns(clockid_t clock)
{
    struct timespec t;
    clock_gettime(clock, &t);
    return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

static int timing_cmp(const void *a, const void *b)
{
    const int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;
    return (x > y) - (x < y);
}

static void timing_summary(const char *what, int64_t *v, size_t n)
{
    if (!n) return;
    int64_t sum = 0;
    size_t over = 0;
    for (size_t i = 0; i < n; ++i) {
        sum += v[i];
        over += v[i] > 16683350;
    }
    qsort(v, n, sizeof *v, timing_cmp);
    fprintf(stderr, "frame timing: %s mean %.2f ms, p50 %.2f, p95 %.2f, p99 %.2f, max %.2f; %zu of %zu steps over the 16.68 ms period\n",
            what, (double)sum / (double)n / 1e6, (double)v[n / 2] / 1e6, (double)v[n * 95 / 100] / 1e6,
            (double)v[n * 99 / 100] / 1e6, (double)v[n - 1] / 1e6, over, n);
}

void em_frame_run(void)
{
    const char *timing = getenv("EM_FRAME_TIMING");
    FILE *tf = (timing && timing[0]) ? fopen(timing, "w") : NULL;
    int64_t *wall = NULL, *cpu = NULL, *disp = NULL;
    size_t n = 0, cap = 0;
    double disp_last = 0.0, field_last = 0.0;
    int has_present = 0;
    while (!s_frame.quit) {
        const int64_t w0 = tf ? timing_ns(CLOCK_MONOTONIC) : 0, c0 = tf ? timing_ns(CLOCK_THREAD_CPUTIME_ID) : 0;
        em_frame_step();
        if (s_after_step) s_after_step();
        if (tf) {
            const int64_t dw = timing_ns(CLOCK_MONOTONIC) - w0, dc = timing_ns(CLOCK_THREAD_CPUTIME_ID) - c0;
            /* The Original profile's GS frame, when this step ran one: its
             * wall time, its busiest worker's CPU time (the frame's critical
             * path with free cores) and the workers (em_gfx_gs_world_cost). */
            EmFrameGsCost gc;
            static uint64_t gs_runs;
            const int probed = s_timing_probe && s_timing_probe(s_timing_probe_ctx, &gc) == 0;
            fprintf(tf, "%zu %lld %lld", n, (long long)dw, (long long)dc);
            if (probed && gc.runs != gs_runs) {
                gs_runs = gc.runs;
                fprintf(tf, " gs %lld %lld %u", (long long)gc.wall_ns, (long long)gc.cpu_max_ns, gc.workers);
            }
            int64_t dd = 0;
            if (probed && gc.has_present) {
                has_present = 1;
                dd = (int64_t)(gc.display_wait_ns - disp_last);
                fprintf(tf, " p %lld %lld", (long long)dd, (long long)(gc.field_wait_ns - field_last));
                disp_last = gc.display_wait_ns;
                field_last = gc.field_wait_ns;
            }
            fputc('\n', tf);
            if (n == cap) {
                const size_t grown = cap ? 2 * cap : 4096;
                int64_t *nw = realloc(wall, grown * sizeof *wall);
                if (nw) wall = nw;
                int64_t *nc = nw ? realloc(cpu, grown * sizeof *cpu) : NULL;
                if (nc) cpu = nc;
                int64_t *nd = nc ? realloc(disp, grown * sizeof *disp) : NULL;
                if (nd) disp = nd;
                if (nw && nc && nd) cap = grown;
            }
            if (n < cap) {
                wall[n] = dw;
                cpu[n] = dc;
                disp[n] = dd;
                n++;
            }
        }
        /* One logic tick per NTSC vblank, independent of display rate.
         * Sleeping belongs only to the interactive loop, not the
         * deterministic single-frame interface used by headless tests. */
        frame_pace_ntsc();
    }
    if (tf) {
        fclose(tf);
        timing_summary("wall", wall, n);
        timing_summary("main-thread cpu", cpu, n);
        if (has_present) timing_summary("blocked on the display", disp, n);
    }
    free(wall);
    free(cpu);
    free(disp);
}
