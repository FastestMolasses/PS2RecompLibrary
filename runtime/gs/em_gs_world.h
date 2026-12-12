/*
 * Origin: extermination-port/src/gs/em_gs_world.h @ 61ae64aa
 * Status: reference
 * Adapt:  The frame driver around the model: record a frame's GS writes, kick, parse once into
 *         spans, draw in row bands on worker threads, texture residency checks, uploads,
 *         local->host readback, headless raster skip. The machinery is game-free; the record
 *         API mirrors how this engine kicks a frame (a head = draw environment + clear, a
 *         recorded body, a declared field, a depth-of-field page pass), the field is fixed at
 *         512 x 224 PSMCT32, and comments name Extermination functions. Keep the
 *         workers/list/band/residency code, reshape the head/body entry points to your engine's
 *         kick.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gs_world - the Original profile's world frame drawn by the CPU GS model
 * (docs/GS_EXACT.md section 9, "Binding").
 *
 * The world frame's GS packets are already the original's: the step V kick's
 * draw environment and clear (001D2300's REFs of the GS blocks), the
 * background's channel-3 list (the grid program 0x0023C990), the static
 * world's run (the level kernel and its clip kernel), the object units (the
 * object kernel, its clip pass and the face program), the drop shadow's
 * passes (001DA6A0) and the chain page D_007635C0. The renderer hands them
 * here in the order it receives them; this module records them as GS
 * register writes and, at the kick, runs the head and then the body through
 * em_gs_raster (strict mode) into GS local memory. The field FRAME_1 names
 * (512x224 PSMCT32) is then read back for the platform layer, which only
 * presents it (how a field is shown was decided by the user on 2026-10-09,
 * docs/LAUNCHER_OPTIONS.md "Field presentation"; docs/GS_EXACT.md section 11).
 *
 * GS local memory persists across frames, as the GS's does: the two field
 * buffers, the Z buffer, the shadow's 128x128 target and the uploaded
 * textures (the area load's uploads as the loader sends them,
 * em_gs_world_upload_chain; the boot library from the disc export
 * tools/export_gs_memory.py, em_gs_world_memory_load).
 *
 * The body is recorded, not drawn at once: the draw environment the kick
 * REFs carries the field's half-line XYOFFSET, which 001D2300 writes at step
 * V after the frame's draws were built; the GS executes the whole list after
 * the kick. Recording keeps that order. The kick hands the frame to worker
 * threads, which draw it while the game builds the next frame; the next
 * kick waits for it. With more than one worker the frame is parsed once
 * into a list of spans (EmGsList, em_gs_raster.h) and drawn in bands of
 * rows the workers take from a queue, each band of a segment (the work
 * between two barriers) by one worker in the list's order, a band still
 * being drawn split for a worker that has none (docs/PERFORMANCE.md M4);
 * the next frame's parse may begin on the caller's thread while this one is
 * drawn (em_gs_world_preparse).
 *
 * Fail-stop: a refused primitive, a span fault (GS_EXACT.md section 6), a
 * texture that reads GS memory no upload wrote, a register write outside a
 * recording or a malformed head latch the fault (em_gs_world_fault); the
 * caller turns it into the scene fault.
 *
 * Platform-independent C (no GPU API): every backend calls the same code. */
#ifndef EM_GS_WORLD_H
#define EM_GS_WORLD_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "em_gfx.h"
#include "gs/em_gs_raster.h"

#ifdef __cplusplus
extern "C" {
#endif

#define EM_GS_WORLD_FIELD_W 512u
#define EM_GS_WORLD_FIELD_H 224u
#define EM_GS_WORLD_MEMORY_MAGIC "EMGM"
#define EM_GS_WORLD_MEMORY_VERSION 1u

typedef struct EmGsWorld EmGsWorld;

EmGsWorld *em_gs_world_create(void);
/* raster 0: the headless raster skip (docs/PERFORMANCE.md P18). Every frame
 * is recorded and parsed exactly as with the raster (the recorder's checks,
 * the parser's refusals, span faults and malformed packets latch the same
 * faults, uploads and GIF frames write local memory as ever), but no span of
 * a world or list frame is drawn: one worker thread parses each frame while
 * the game builds the next (no early parse, no bands). Local memory
 * keeps only what uploads and GIF frames wrote, and the field
 * (em_gs_world_field, em_gs_world_read) is not the frame's picture. Nothing
 * the game reads comes from the raster (it reads the fault, the recording
 * and the enable state only), so the game runs the same. For runs that check
 * or capture no picture; em_gs_world_raster_wanted decides. raster 1 is
 * em_gs_world_create. NULL without memory. */
EmGsWorld *em_gs_world_create_raster(int raster);
/* 1 when the world draws its frames (not the raster skip). */
int em_gs_world_raster(const EmGsWorld *w);
/* The headless raster switch (docs/LAUNCHER_OPTIONS.md, a developer switch):
 * EM_HEADLESS_RASTER=1 draws, EM_HEADLESS_RASTER=0 skips (headless or not);
 * unset, a headless run (`headless` 1) skips unless an EM_ variable asks
 * for a picture or a GS diagnostic (its name holds CAPTURE, PRESENT, _PX,
 * DUMP, DIGEST, _FB, GS_ or PIXEL), and a windowed run draws. 1: draw. */
int em_gs_world_raster_wanted(int headless);
void em_gs_world_destroy(EmGsWorld *w);

/* A GS memory image (EMGM, written by tools/export_gs_memory.py from the
 * user's disc: the library module 0x1B the boot uploads, docs/
 * DISC_TEXTURES.md section 2). Copies every block it holds into local
 * memory and marks it resident. 0, or -1 (missing or malformed: reported). */
int em_gs_world_memory_load(EmGsWorld *w, const char *path);
int em_gs_world_memory_loaded(const EmGsWorld *w);

/* An upload the game sends (00200830 / 00200890's buffers: the area's A
 * sections, the player texture packet): a VIF1 source chain at the start
 * of `buf` (CNT tags to a RET or END) whose DIRECT GIF data are A+D writes
 * of the transfer registers and host-to-local PSMCT32 IMAGE data. Waits for
 * the workers, then writes local memory as the GS does and marks the
 * blocks resident. Anything else faults (the rule of
 * tools/export_disc_textures_gs.py). 0, or -1. */
int em_gs_world_upload_chain(EmGsWorld *w, const uint8_t *buf, size_t size);

/* Start recording a world frame (drops a body that was never kicked). */
void em_gs_world_begin(EmGsWorld *w);
int em_gs_world_recording(const EmGsWorld *w);

/* Body: one register write in A+D form, in the order the GS receives it. A
 * state register (not PRIM and not a vertex register) is recorded only when
 * it changes the value recorded last in this frame. */
void em_gs_world_write(EmGsWorld *w, unsigned reg, uint64_t value);
/* Body: `count` primitives with the state each carries (EmGfxGsPrim.set) and,
 * when envs is not NULL, the environment registers each one's list set
 * (EmGfxGsEnv.set): the state and environment first, then PRIM and the
 * vertex registers (RGBAQ with Q, ST, UV for FST 1, XYZF2 when the vertex
 * carries F, XYZ2 otherwise). A textured primitive's TEX0 must be known
 * to the recorder (written in this frame by a write or by recorded GIF data,
 * after the last em_gs_world_env_again) and read only resident memory or a
 * buffer drawn earlier in the frame; otherwise the fault latches. */
void em_gs_world_prims(EmGsWorld *w, const EmGfxGsPrim *prims, const EmGfxGsEnv *envs, uint32_t count);
/* Body: the draw environment the kick REFs again at this point (001DA6A0
 * after the silhouette: the frame's FRAME_1, ZBUF_1, XYOFFSET_1 and
 * SCISSOR_1 again; 001D1F20 in the chain page's depth-of-field pass). When
 * the field is declared (below), it is the buffer drawn from here on. */
void em_gs_world_env_again(EmGsWorld *w);
/* Body: the frame's field, declared before a primitive reads it as a
 * texture (the chain page's depth-of-field pass 001DDE10, CHAIN_PAGE.md
 * section 6.2): the FRAME_1 and the SCISSOR_1 rows of the draw environment
 * the kick will REF, which the recorder cannot read before the kick (bank A
 * of the GS blocks holds them; only that block's XYOFFSET_1 changes, at step
 * V). From here the field is a buffer drawn in this frame, as the head and
 * the body draw it (residency, and the workers' ordering: its reads wait
 * for every band), and the environment again makes it the drawing target
 * again. Declaring another field in the same frame faults, and so does the
 * kick when its head's FRAME_1 (FBP, FBW, PSM) or SCISSOR_1 rows differ. */
void em_gs_world_field_declare(EmGsWorld *w, uint64_t frame, uint32_t height);
/* Body: the chain page's depth-of-field pass (001DDE10's slot-0xFFF CALL,
 * CHAIN_PAGE.md section 6.2) as em_chain_page's pass mode walked it: the
 * field declared (field_frame / field_scissor: the draw environment block's
 * FRAME_1 and SCISSOR_1), then the `count` primitives with the environment
 * each one's list set (em_gs_world_prims), and the kick's environment packet
 * again (em_gs_world_env_again) before primitive again[k] (count: after the
 * last). The backend's em_gfx_gs_page_pass is this call; the test of the
 * pass against the original's captures (tools/test_dof_pass_reference.py)
 * makes it too. 0, or -1 (the fault latched: marks out of order or past the
 * primitives, a missing array, or a recording fault). */
int em_gs_world_page_pass(EmGsWorld *w, const EmGfxGsPrim *prims, const EmGfxGsEnv *envs, uint32_t count,
                          const uint32_t *again, uint32_t again_count, uint64_t field_frame, uint64_t field_scissor);
/* Body: GIF data the list sends at this point (a GS state block the list
 * REFs), run through em_gs_gif at the kick. Its TEX0 / CLAMP / PRIM writes
 * are decoded (the texture state), and its textured vertex kicks are
 * checked as em_gs_world_prims checks a primitive. */
void em_gs_world_gif(EmGsWorld *w, const void *gif, size_t bytes);
/* Note a buffer the body draws into (FRAME_1), so a later texture read of
 * it is not a residency fault (the shadow's target). Call it where the span
 * has ended (after the FRAME_1 and SCISSOR_1 writes; em_gs_world_prims
 * marks after the environment's writes): it orders the workers, with a barrier
 * when the frame read the buffer since the last one, or when it draws over
 * uploaded blocks for the first time after a texture read since the last
 * one (the reads of uploaded blocks are not listed). */
void em_gs_world_drawn_buffer(EmGsWorld *w, uint64_t frame, uint32_t height);

/* The kick (step V): the draw environment's and the clear's GIF packets, as
 * the list REFs them (VIF DIRECT data). Waits for the previous frame, then
 * hands this one (the head, then the body) to the workers, which draw it
 * while the game builds the next frame, as the GS draws a kicked list while
 * the EE builds the next one. 0, or -1 (a fault latched: this frame's
 * recording, or the previous frame's drawing). */
int em_gs_world_kick(EmGsWorld *w, const void *env, size_t env_bytes, const void *clear, size_t clear_bytes);

/* Before the kick, with the head the kick will pass (a backend that waits
 * for the previous frame's field before it kicks calls this first): while
 * the previous frame is still drawn, the calling thread parses this one
 * (docs/PERFORMANCE.md M4), up to where the previous frame is done, and
 * the workers go on from there. Nothing drawn changes. A CLUT load from
 * memory this frame itself draws waits for the previous frame and then has
 * this frame's spans before it drawn on the calling thread, so local memory
 * read before the kick (em_gs_world_read, em_gs_world_memory) may already
 * hold them. The kick must pass the same head (it faults otherwise). 0. */
int em_gs_world_preparse(EmGsWorld *w, const void *env, size_t env_bytes, const void *clear, size_t clear_bytes);

/* A frame whose whole GS list was walked with its environment (the load
 * veil's, em_gfx_gs_frame): the primitives and environments in GS order,
 * handed to the workers as a kick does; its field is (display_frame's FBP,
 * FBW) at the height display_scissor gives. 0, or -1. */
int em_gs_world_list_frame(EmGsWorld *w, const EmGfxGsPrim *prims, const EmGfxGsEnv *envs, uint32_t count,
                           uint64_t display_frame, uint64_t display_scissor);

/* A frame whose whole GS list is GIF data, transfers included (the status
 * pages' frames: a list of VIF DIRECT data only, its glyph texel uploads in
 * the list itself; docs/STATUS_FIELD.md section 3d): `gif` is every GIF
 * packet the kicked list sends, in order, the head (the draw environment
 * and the clear) included. Waits for the frame before, checks the stream as
 * the recorder checks a world frame (every textured vertex kick's TEX0 known
 * and reading only resident or drawn memory; a host-to-local transfer's
 * destination blocks resident from the transfer on; PSMCT32 / PSMT8 / PSMT4
 * transfers only), then runs it whole through the model that holds the GS
 * registers (the parser, or the direct worker), strict mode, on the calling
 * thread: the GS registers go on from it, as the GS's do. Its field is
 * (display_frame's FBP, FBW) at the height display_scissor gives, with the
 * XYOFFSET_1 the stream leaves when its FRAME_1 is that buffer (unknown
 * otherwise); the frame counts as handed and waited for at once. 0, or -1
 * (the fault latched: a refusal, a span fault, a malformed packet, a read of
 * memory no upload wrote). */
int em_gs_world_gif_frame(EmGsWorld *w, const void *gif, size_t bytes, uint64_t display_frame,
                          uint64_t display_scissor);

/* A frame that presents no picture of its own (docs/GS_EXACT.md section 11
 * "Frames that draw nothing": no world frame recorded, no list frame): the
 * GIF data its kicked list sends that the port holds (the head, then slot
 * 1), checked and run as em_gs_world_gif_frame runs a list, on the GS local
 * memory and registers alone: the field, the frame handed and what is
 * presented stay as they were. The original's GS runs every kicked list, so
 * its memory holds what such a frame wrote (the clear's Z, the transition
 * fade's Z): a later local -> host transfer reads it (001D7410's Z read-back,
 * em_gs_world_store_image). With keep_fbw nonzero the PSMCT32 buffer at
 * keep_fbp (keep_fbw pages wide, keep_rows rows) keeps its bytes: the
 * renderer presents such a frame as its buffer's kept picture with the
 * overlay pass over it and checks a later showing of that buffer against
 * the memory (em_gfx_gs_head), so the colour the list drew there is the
 * presentation's, not the memory's. 0, or -1 (the fault latched). */
int em_gs_world_gif_memory(EmGsWorld *w, const void *gif, size_t bytes, uint32_t keep_fbp, uint32_t keep_fbw,
                           uint32_t keep_rows);

/* 1 when `gif` is whole GIF packets of register data only (PACKED tags, no
 * A+D write of a transfer register): what em_gs_world_gif takes. */
int em_gs_gif_registers_only(const void *gif, size_t bytes);

/* The GIF data a kicked world frame's list sends after the recorded body
 * that the recording cannot take (transfers: the slot-1 packets' glyph
 * uploads; REGLIST and IMAGE packets): right after em_gs_world_kick, waits
 * until the workers have drawn the body, checks the stream as
 * em_gs_world_gif_frame does, runs it on the model that holds the GS
 * registers (they go on from the body's end), on the calling thread, and
 * reads the field again. The frame then counts as waited for (no
 * pipelining for it). 0, or -1 (the fault latched; also when no world frame
 * was kicked before it). */
int em_gs_world_tail(EmGsWorld *w, const void *gif, size_t bytes);
/* How many tails the frame's workers ran instead of the caller (a count for
 * tests and measurements; docs/PERFORMANCE.md P21). */
uint64_t em_gs_world_tails_handed(const EmGsWorld *w);

/* Waits until the workers have drawn the frame handed to them (if any) and
 * checks it: 0, or -1 (a refused primitive, a span fault, a malformed
 * packet: the fault latched). */
int em_gs_world_wait(EmGsWorld *w);
/* A frame was handed to the workers and not yet waited for. */
int em_gs_world_busy(const EmGsWorld *w);

/* The field of the last frame waited for: RGBA8 rows (the GS bytes R, G,
 * B, A), width * height * 4 bytes. NULL before the first, or while a frame
 * is being drawn. */
const uint8_t *em_gs_world_field(const EmGsWorld *w, uint32_t *width, uint32_t *height, uint64_t *frame);
/* That field's XYOFFSET_1, its half-line OFY: the kicked draw
 * environment's for a world frame; for a list frame that of the last
 * primitive the list drew into the displayed buffer. */
uint64_t em_gs_world_field_xyoffset(const EmGsWorld *w);
/* 1 when that offset is known (a world frame, or a list frame that drew
 * into its displayed buffer), 0 otherwise. */
int em_gs_world_field_xyoffset_known(const EmGsWorld *w);
/* The XYOFFSET_1 of the frame last handed to the workers (the kick's draw
 * environment, or the list frame's as above), known as soon as it is handed
 * and before it is drawn: the value em_gs_world_field_xyoffset gives for
 * that frame's field once it is waited for (the same job's). 1 with
 * *xyoffset, 0 when that offset is unknown (a list frame that drew nothing
 * into its displayed buffer), -1 when no frame was handed yet. */
int em_gs_world_handed_xyoffset(const EmGsWorld *w, uint64_t *xyoffset);
/* The FRAME_1 of the field of the frame last handed to the workers (the
 * kick's draw environment's, or the list frame's displayed buffer), known
 * as soon as it is handed. 1 with *frame, -1 when no frame was handed yet. */
int em_gs_world_handed_frame(const EmGsWorld *w, uint64_t *frame);

/* The head of a kicked list alone (its draw environment and clear, the
 * register packets em_gs_world_kick takes), run through the model in strict
 * mode over `scratch` (EM_GS_MEM_BYTES the caller owns; its contents are
 * overwritten): the field the environment names (its FRAME_1, SCISSOR_1's
 * rows, XYOFFSET_1, as em_gs_world_kick takes them) and whether the clear
 * writes the field's colour. The field is filled with 0x00000000 and run,
 * then with 0xFFFFFFFF and run: `writes` is 1 when any field word changed in
 * either run; `black` is 1 when after the second run every field pixel's
 * R, G and B are 0 (with `writes`: the clear leaves a black field). For the
 * presenter's frames that draw nothing (docs/GS_EXACT.md section 11 "Frames
 * that draw nothing"): the 001D2300 heads are the Z-only clear GS block
 * +0x3A0 (writes 0) and the black clear +0x420 (writes 1, black 1).
 * `colour` 0 runs the environment alone (frame, height and xyoffset only;
 * writes and black 0). 0, or -1 (not register packets, too long, a
 * refusal or a span fault). */
typedef struct {
    uint64_t frame, xyoffset;
    uint32_t height;
    int writes, black;
} EmGsHeadProbe;
int em_gs_head_probe(uint8_t *scratch, const void *env, size_t env_bytes, const void *clear, size_t clear_bytes,
                     int colour, EmGsHeadProbe *out);

/* Rows of a PSMCT32 buffer in local memory, after waiting for the workers
 * (a test hook: the veil's surfaces, the shadow target). 0, or -1. */
int em_gs_world_read(EmGsWorld *w, uint32_t fbp, uint32_t fbw, uint32_t width, uint32_t height, uint8_t *rgba);

/* A local -> host transfer (BITBLTBUF SBP / SBW / SPSM, TRXPOS SSAX /
 * SSAY with DIR 0, TRXREG RRW x RRH, TRXDIR 1) after waiting for the
 * workers: the bytes the GS sends, rows top to bottom, pixels left to
 * right; PSMCT32 / PSMZ32 four bytes a pixel, PSMCT24 / PSMZ24 three (the
 * low three bytes, packed). For the main loop's Z read-back (step K,
 * 001D7410: docs/AREA21_PORT.md "Far light"). 0; 1 under the headless
 * raster skip (local memory does not hold the drawn frames: nothing is
 * written to out); -1 (another PSM, cap too small, or the fault latched). */
int em_gs_world_store_image(EmGsWorld *w, uint32_t sbp, uint32_t sbw, unsigned spsm, uint32_t ssax, uint32_t ssay,
                            uint32_t rrw, uint32_t rrh, uint8_t *out, size_t cap);

/* The GIF data of a VIF1 transfer: from word `word` of `p` (`bytes`),
 * NOP / FLUSHE / FLUSH / FLUSHA pass and DIRECT / DIRECTHL append their
 * qword-aligned data to out (`*used` bytes so far, `cap` at most). Any other
 * VIF code is a shape this reader does not take. 0, or -1. */
static inline int em_gs_vif_direct(const uint8_t *p, size_t bytes, size_t word, uint8_t *out, size_t cap, size_t *used)
{
    if (!p || !out || !used) return -1;
    for (size_t at = word * 4u; at + 4u <= bytes;) {
        const uint32_t code = (uint32_t)p[at] | (uint32_t)p[at + 1] << 8 | (uint32_t)p[at + 2] << 16 |
                              (uint32_t)p[at + 3] << 24;
        const uint32_t cmd = (code >> 24) & 0x7Fu;
        at += 4u;
        if (cmd == 0x00u || cmd == 0x10u || cmd == 0x11u || cmd == 0x13u) continue;
        if (cmd != 0x50u && cmd != 0x51u) return -1;
        const size_t qw = (code & 0xFFFFu) ? (code & 0xFFFFu) : 0x10000u;
        at = (at + 15u) & ~(size_t)15u;
        if (at + qw * 16u > bytes || *used + qw * 16u > cap) return -1;
        memcpy(out + *used, p + at, qw * 16u);
        *used += qw * 16u;
        at += qw * 16u;
    }
    return 0;
}


/* The number of workers drawing a frame (in bands of rows, EmGs.band_rows): EM_GS_THREADS,
 * else a host default (em_gs_world_worker_rule: 3 on Apple hosts with 4 or
 * more performance cores, else every core less two, at most 4; elsewhere the
 * online processors less two, at most 4), at least one. Every count draws
 * the same bytes (tools/test_gs_raster_reference.py
 * part F, tests/gs_world_test.c), and so does every band setting
 * (EM_GS_BANDS=<n>: n bands a worker in each segment, 1..64; default 2). */
uint32_t em_gs_world_workers(const EmGsWorld *w);

/* The host default as a rule of the host's cores alone (perf, eff: Apple's
 * performance and efficiency cores, 0 where the host names no core types;
 * online: the online processors). *own_thread: the workers are threads; a
 * single worker draws beside the game's thread wherever a second core
 * exists (EM_GS_ONE_THREAD=1 / 0 forces either, also with EM_GS_THREADS=1,
 * which alone keeps the frame on the caller's thread).
 * tests/gs_world_test.c pins the host classes. em_gs_world_threaded: the
 * world's workers are threads. */
uint32_t em_gs_world_worker_rule(long perf, long eff, long online, int *own_thread);
uint32_t em_gs_world_threaded(const EmGsWorld *w);

/* Test hooks (tools/test_gs_memory_reference.py): the local memory after
 * waiting for the workers, and whether a 256-byte block is resident (an
 * upload wrote it). */
const uint8_t *em_gs_world_memory(EmGsWorld *w);
int em_gs_world_resident(const EmGsWorld *w, uint32_t block);
/* Test hook (tools/test_dof_pass_reference.py): local memory restored from a
 * capture of the original's, between frames. All EM_GS_MEM_BYTES of `mem`
 * are copied; a block whose resident[block] is nonzero counts as uploaded
 * (as em_gs_world_memory_load marks it), every other one as drawn by an
 * earlier frame (the frame buffers, the Z buffer, the copy and shadow
 * buffer: their texture reads are ordered against the frame's draws, as a
 * drawn buffer's are). 0, or -1 (a fault latched, or no memory). */
int em_gs_world_memory_restore(EmGsWorld *w, const uint8_t *mem, const uint8_t *resident);

/* The latched fault's reason, or NULL. */
const char *em_gs_world_fault(const EmGsWorld *w);

/* Counters of the last frame waited for (the frame-cost report). */
typedef struct {
    uint64_t writes;          /* body register writes executed */
    uint64_t prims, pixels;   /* the model's drawn primitives and pixels */
    uint32_t span_faults, refused;
    double ns;                /* wall time of the kick's execution */
    double cpu_max_ns;        /* the busiest worker's CPU time (the critical path) */
    double cpu_sum_ns;        /* all workers' CPU time */
    uint64_t runs;            /* frames run so far (kicks and list frames) */
} EmGsWorldStats;
void em_gs_world_stats(const EmGsWorld *w, EmGsWorldStats *out);

/* EM_GS_TEX_COUNTERS=<file> (a diagnostic, read at em_gs_world_create;
 * docs/PERFORMANCE.md Q7): the recorder's texture lookup (em_gs_world.c
 * texture_entry, one per textured primitive) writes one line per frame it
 * hands to the workers: the frame, its searches, hash probes, hits, misses,
 * misses past the table's end (CHECKED_MAX: checked again at every kick),
 * texels walked by the misses, table resets (an upload, a memory restore, an
 * uploaded block drawn over) since the previous line, the entries and pool
 * blocks held, and the nanoseconds of the hits and of the misses (timed only
 * while the file is open). Nothing recorded or drawn changes. */

/* EM_GS_LIST_COUNTERS=<file> (a diagnostic, read at em_gs_world_create;
 * docs/PERFORMANCE.md M4): one line per parsed frame waited for: the frame,
 * the workers, the spans, the segments, the bands planned and the splits,
 * the primitives, the spans the band tasks walked and drew, the primitives
 * they drew (draw_one calls), the parse's CPU nanoseconds, the waits for a
 * task and for the parse, the frame's wall, busiest-worker and all-worker
 * CPU nanoseconds, the wall nanoseconds of those waits and of the readout's
 * (summed over the workers), the parse's CLUT loads from pages its own
 * spans draw (each waits for the spans so far to be drawn), the early
 * parse's waits for the frame before and the ops it parsed. Nothing drawn
 * changes. Developer switches: EM_GS_LIST=1
 * (one worker draws the parsed list too), EM_GS_EARLY_PARSE=0 (no early
 * parse), EM_GS_EARLY_OPS=<n> (a test switch: the early parse at every
 * kick, at most n ops); the same bytes with each. */

/* EM_GS_Z_COUNTERS=<file> (a diagnostic, read at em_gs_world_create;
 * docs/PERFORMANCE.md P12): one line per frame waited for, summed over the
 * workers: the texture samples taken and the bilinear ones among them, the
 * pixels the Z test rejected (ZTST NEVER included), the textured and the
 * textured bilinear ones among them, the textured pixels DATE rejected, and
 * the pixels drawn (EmGs.pix). Nothing recorded or drawn changes. */

/* EM_GS_GPU=1 (an experiment, off by default; docs/GS_GPU_DESIGN.md section
 * 18): the frame's parsed list is drawn by the GPU GS model in place of the
 * CPU workers, into local memory the GPU shares: the same bytes (the model's
 * replay proves frames, tools/test_gs_gpu.py; this switch is how a live run
 * is dumped and compared). The GPU model registers itself here when it is
 * linked into the program (src/gs/gpu/em_gs_gpu_live.m); NULL, or a failed
 * create: the CPU workers draw, as without the switch. */
typedef struct {
    /* the model, and *mem = its local memory (EM_GS_MEM_BYTES, zeroed); NULL: none */
    void *(*create)(uint8_t **mem);
    /* draws spans s0 .. of the parsed list into that memory; 0, or -1 */
    int (*draw)(void *ctx, const EmGsList *l, uint32_t s0);
    void (*destroy)(void *ctx);
    /* optional: the next frame's list, parsed whole, is known while the
     * frame before is still drawn (the game's thread, about to wait for
     * it): the model may prepare its draw of spans s0 .. meanwhile. It
     * reads the list only, never the memory. */
    void (*prepare)(void *ctx, const EmGsList *l, uint32_t s0);
} EmGsWorldGpu;
extern const EmGsWorldGpu *em_gs_world_gpu;

#ifdef __cplusplus
}
#endif

#endif
