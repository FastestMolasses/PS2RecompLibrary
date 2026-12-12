/*
 * Origin: extermination-port/src/game/em_iop_stream.h @ 61ae64aa
 * Status: reference
 * Adapt:  The API shape is reusable (field clock, EE command queue, RPC status reply, IOP heap model,
 *         sector reader with host-speed / measured-drive modes, drive replay, mixer ring). The
 *         record layouts, command numbers and module offsets are this game's sound driver
 *         (SNDN2DRV.IRX); re-read your game's driver and rename/re-shape them.
 * (PS2RecompLibrary copy: not compiled or tested here; it includes game-side headers
 *  (game/em_*.h) that are not all in the library. See knowledge/ps2/iop_and_disc_streams.md.)
 */
/* IOP stream backend: the IOP side the stream lanes (em_stream_lanes_original,
 * docs/STREAM_LANES.md) talk to through 001157F0 and 0011A730.
 * Docs: docs/IOP_STREAM.md.
 *
 * What it holds, and where each part comes from:
 *
 *  1. EE side (translations of original EE code):
 *     001FA6A0 IOP heap block (align 16 over 0010F8F8(size + 0x10)) and the
 *              five boot allocations of sub_cdrom0_IRX_SNDN2DRV_IRX_1
 *              (D_00275B50, D_00275B28 = D_00275B4C, D_00275B24, D_00275B20);
 *     0011A2B0 the SDK voice allocator over D_0027CCC0 (from its .s; the
 *              NEARMISS C passes 0 where the .s passes the scan end index,
 *              see the doc);
 *     sub_O_STREAM_MUSIC_DAT_1 (D_00282188 / D_0028218C);
 *     001157F0 the EE sound command queue (255 entries per exchange);
 *     the IOP heap RPCs 0010F8F8 / 0010F968 on the heap model below.
 *  2. The stream part of the IOP sound driver SNDN2DRV.IRX, translated from
 *     the module the user's disc carries (its code is read locally, never
 *     reproduced): the RPC 0x64 command copy, the per-tick command drain and
 *     status snapshot, commands 0x16, 0x3C, 0x3D, 0x3E, 0x3F, 0x40, 0x41,
 *     0x42, 0x43, the SPU play-address scan, the transfer queue push and its
 *     consumer (deinterleaving copy, ADPCM loop flags, SPU transfer, cursor
 *     advance), and the sound-bank upload: command 0x20 (a registered bank's
 *     sceSdVoiceTrans on channel 0) with channel 0's transfer callback 0x544
 *     (the status block's word 112, the EE's acknowledgement); the PCM input
 *     path the movie player drives (commands 0x46..0x4F on the sixteen .bss
 *     0x8680 records, channel 1's transfer callback 0x580 and the record
 *     mixer it calls, 0x3030). Driver .bss offsets are named on each field.
 *  3. Hardware models (stated, not translated): the libsd calls the driver
 *     makes are applied to an SPU2 voice model (ADPCM decode, loop flags,
 *     pitch counter, the port's SPU2 ADSR model em_sfx_envelope_*, volume
 *     words), core 1's sound data input (sceSdBlockTrans on channel 1, the
 *     Auto DMA: EM_IOP_ADMA_* below), the IOP hard timer (a driver tick every 64 H-lines), the NTSC
 *     field (262.5 H-lines), the SPU2 clock (48000 Hz), transfer
 *     completion (at the next driver tick), the IOP heap (first fit in 0x100
 *     units above the measured first free block; the driver's start-up
 *     block after the boot buffers, measured) and the EE kernel's SIF DMA
 *     (done when queued: host speed; with the PS2 disc-drive timing switch
 *     the measured 0x492D0-byte transfer's first status query answers
 *     pending, as measured; any other size is done when queued).
 *  4. A sector reader standing in for the libcdvd calls 00113280 / 00112610 /
 *     00112D18 / 00113478 / 00111C28 over the locally exported EMST file
 *     (tools/export_streams.py); it never reads the disc at run time. By
 *     default it answers at host speed: a read is done at the first query
 *     after its issue (the Original profile; PS2 hardware timing is not
 *     reproduced). With the PS2 disc-drive timing switch on
 *     (em_iop_stream_set_ps2_drive_timing; docs/LAUNCHER_OPTIONS.md) its
 *     timing is the drive model measured in the original (one read at a
 *     time; a seek of 0, 2 or 6 fields by the distance from the drive's
 *     position, 17 for the first read after a module-loader read,
 *     then the read within a field).
 *  5. The mixer interface: the SPU output is rendered on the game thread,
 *     field by field, into a lock-free ring the audio thread drains
 *     (em_iop_stream_mix, summed like em_sfx_mix).
 *
 * Fail-stop: an original index outside the modelled storage, a sector the
 * export does not hold, a missing worker or a command outside the stream set
 * with no forward sink latches a fault; every entry point then returns -1.
 *
 * Threading: everything except em_iop_stream_mix runs on the game thread.
 * em_iop_stream_mix may run on the audio thread (no locks, no allocation).
 */
#ifndef EM_IOP_STREAM_H
#define EM_IOP_STREAM_H

#include <stddef.h>
#include <stdint.h>

#include "game/em_sfx_bank.h"
#include "game/em_stream_lanes_original.h"

#ifdef __cplusplus
extern "C" {
#endif

enum {
    EM_IOP_RAM_SIZE = 0x200000,   /* IOP main RAM (2 MB)                     */
    EM_SPU_RAM_SIZE = 0x200000,   /* SPU2 RAM (2 MB)                         */
    EM_IOP_VOICES = 48,           /* 2 cores x 24 voices                     */
    EM_IOP_QUEUE = 0x60,          /* transfer queue entries (.bss 0x8080)    */
    EM_IOP_RING = 0x100,          /* command ring entries (.bss 0x66C0)      */
    EM_IOP_STAGING = 0x2000,      /* transfer staging bytes (.bss 0x46B0)    */
    EM_IOP_STATUS_WORDS = 0x80,   /* status block (.bss 0x44B0, 0x200 bytes) */
    EM_EE_QUEUE = 255,            /* 001157F0 limit per exchange             */
    EM_IOP_PCM_FRAMES = 16384,    /* mixer ring (stereo frames)              */
    EM_IOP_EVOL_RING = 64,        /* EVOL writes waiting for the mixer       */
    EM_IOP_PCM_RECORDS = 16,      /* .bss 0x8680: sixteen 0x20-byte records  */
    /* Core 1's sound data input (docs/IOP_STREAM.md "The PCM input path"):
     * the input area is a double buffer of 256 samples per channel (Sony's
     * SPU2 Overview 2.2.1, p. 28); the Auto DMA moves one 0x400-byte half of
     * the driver's 0x800-byte staging buffer per input half. Measured on the
     * fork (decomp build/fork_refs/spu2_voice/boot_movie, the E900 boot):
     * every half boundary after the start lies on one 256-sample grid (30,101
     * callbacks against the driver's ticks), the first one 238 samples after
     * the channel's start (the event log's ADMA write), which came 6 samples
     * into the driver tick that ran command 0x46; the port runs a tick's
     * commands at the tick's first sample, so its first boundary is 244
     * samples after that tick. The data the callback mixes at a boundary
     * plays from the third boundary after it (768 samples). One capture
     * (E900) measures the phase. */
    EM_IOP_ADMA_HALF = 256,
    EM_IOP_ADMA_FIRST = 244
};

/* Fault codes: 1, 2 and 4 are numerically the EM_STREAM_FAULT_* codes. */
enum {
    EM_IOP_FAULT_NONE = 0,
    EM_IOP_FAULT_NULL_WORKER = 1,  /* reached worker / view is NULL           */
    EM_IOP_FAULT_WORKER_FAILED = 2,
    EM_IOP_FAULT_BAD_INDEX = 4,    /* voice / address outside the storage     */
    EM_IOP_FAULT_NOT_EXPORTED = 8, /* sector outside the exported extents     */
    EM_IOP_FAULT_UNSUPPORTED = 16, /* command outside the stream set, no sink */
    EM_IOP_FAULT_DIVIDE = 32       /* the driver would trap (divide by zero)  */
};

typedef struct {
    uint32_t address; /* original function address (EE, or driver .text offset | 0x1D000000) */
    int32_t code;
} EmIopStreamFault;

/* Driver .text offsets, tagged so a fault address cannot be read as EE. */
#define EM_IOP_DRV(offset) (0x1D000000u | (uint32_t)(offset))

/* One stream voice record, driver .bss 0x76C0 + voice * 0x34. */
typedef struct {
    uint32_t active;    /* +0x00 bit 0: set by the key-on entry, cleared by key-off  */
    uint32_t stride;    /* +0x04 0x3E flags & 0xFF0000: 0x10000 mono, 0x20000 L/R    */
    uint32_t spu_addr;  /* +0x08 SPU2 buffer (two halves)                            */
    uint32_t spu_size;  /* +0x0C 0x3E word & 0xFF00: both halves (0x4000)            */
    uint32_t iop_addr;  /* +0x10 IOP buffer (this voice's first byte)                */
    uint32_t iop_size;  /* +0x14 IOP buffer size (the cursor wraps here)             */
    uint32_t vol_left;  /* +0x18 command 0x40                                        */
    uint32_t vol_right; /* +0x1C                                                     */
    uint32_t rate;      /* +0x20 command 0x41 (Hz)                                   */
    uint32_t nax;       /* +0x24 last play address the scan read                     */
    uint32_t cursor;    /* +0x28 IOP-buffer offset of the next transfer: the status
                         *       word 0011A730 returns                               */
    uint32_t half;      /* +0x2C 0x1000000 play in the first SPU half, 0x2000000 second */
    uint32_t sent;      /* +0x30 the half a transfer was last queued for             */
} EmIopStreamVoice;

/* The driver's stream state (every byte the translated functions touch);
 * offsets are from the module's load address (.bss starts at +0x34B0). */
typedef struct {
    EmIopStreamVoice voice[EM_IOP_VOICES]; /* .bss 0x76C0                         */
    uint32_t queue[EM_IOP_QUEUE][4];       /* .bss 0x8080 transfer queue          */
    int32_t queue_write;                   /* module +0x3494 (.data)              */
    int32_t queue_read;                    /* module +0x3498 (.data)              */
    uint32_t pending;                      /* module +0x34A8 (.data): voice | 0x10000000 */
    uint32_t ring[EM_IOP_RING][4];         /* .bss 0x66C0 command ring (0x1000 B) */
    uint32_t trans_count;                  /* module +0x349C (.data): commands 0x20/0x21
                                            * store word1 >> 8 (the EE's count) */
    uint32_t pcm_input_commands;           /* host only: PCM input commands (0x46..0x4F) run */
    uint32_t ring_write;                   /* module +0x34A0 (.data) bytes written */
    uint32_t ring_read;                    /* module +0x34A4 (.data) bytes drained */
    /* .bss 0x44B0, the RPC 0x64 reply: [0..47] ENVX & 0x7FFF, [48..95] cursor
     * words (the EE's D_00281880), [96..111] the +0xC words of .bss 0x8680's
     * sixteen 0x20-byte records; [112] the last completed transfer command's
     * count (the callback 0x544; the EE's D_002817C0 + 0x1C0, 00119450's
     * acknowledgement); [113..127] are not written by the translated code. */
    uint32_t status[EM_IOP_STATUS_WORDS];
    uint8_t staging[EM_IOP_STAGING];       /* .bss 0x46B0                         */
    /* .bss 0x8680 (0x200 bytes, 0x3C clears): sixteen PCM input records of
     * eight words (em_iop_stream_drv_pcm_callback): +0x00 the end offset
     * (0x48: 0x200000; 0x4F), +0x04 the IOP buffer, +0x08 its size, +0x0C
     * the offset of the next block (the status words 96..111), +0x10 the
     * step (low half) and the rate shift (high half; 0 = off), +0x14 / +0x18
     * the left / right volume, +0x1C the shift 0x4B / 0x4C switch. */
    uint32_t records[0x80];
} EmIopDriver;

/* The libsd calls the driver makes (import ordinals of the module).
 * Default: the SPU2 model of this module. Tests may substitute recorders. */
typedef struct {
    void *ctx;
    void (*set_param)(void *ctx, uint16_t reg, uint16_t value);      /* libsd 5  */
    uint16_t (*get_param)(void *ctx, uint16_t reg);                   /* libsd 6  */
    void (*set_switch)(void *ctx, uint16_t reg, uint32_t value);      /* libsd 7  */
    void (*set_addr)(void *ctx, uint16_t reg, uint32_t value);        /* libsd 9  */
    uint32_t (*get_addr)(void *ctx, uint16_t reg);                    /* libsd 10 */
    /* libsd 17 (channel, mode, IOP source, SPU address, size): data is the
     * staging bytes the driver passes (channel 1), or the IOP RAM at the
     * source address (channel 0, command 0x20). */
    void (*voice_trans)(void *ctx, int16_t channel, uint16_t mode, const uint8_t *data,
                        uint32_t spu_addr, uint32_t size);
    int32_t (*voice_trans_status)(void *ctx, int16_t channel, int16_t flag); /* libsd 19 */
    /* libsd 11 (core | attribute, value): command 0x15 calls it with the
     * effect enable (2) after libsd 23. */
    void (*set_core_attr)(void *ctx, uint16_t entry, uint16_t value);
    /* libsd 23 (core, the attribute block's mode and depths): command 0x15
     * passes mode = its word 2 and both depths 0; the block's delay and
     * feedback words are not written by the driver (its stack) and are not
     * passed (mode 4, the only one sent, does not use them). */
    void (*set_effect_attr)(void *ctx, int32_t core, int32_t mode, int16_t depth_left, int16_t depth_right);
    /* libsd 18 (channel, mode, buffer, size): command 0x46 starts channel 1's
     * Auto DMA over the staging bytes (mode 0x10, the loop; size 0x800),
     * command 0x47 stops it (mode 2, NULL, 0). */
    void (*block_trans)(void *ctx, int16_t channel, uint16_t mode, const uint8_t *data, uint32_t size);
    /* libsd 20 (channel, flag): bit 24 of the answer selects the staging
     * half the callback 0x580 refills (set: the first). */
    uint32_t (*block_trans_status)(void *ctx, int16_t channel, int16_t flag);
    /* libsd 21 (channel, callback): the driver's channel-1 callback, given
     * as its .text offset (0x580), or 0 to clear (command 0x47). */
    void (*set_trans_callback)(void *ctx, int16_t channel, uint32_t callback);
} EmIopLibsd;

/* Commands the stream subset does not handle (the SFX driver's 1/3/5/6/0xA..
 * 0xD, ...) go to this sink at the same point of the driver tick. */
typedef void (*EmIopStreamForward)(void *ctx, const uint32_t command[4]);

/* An EVOL write (the 0x16 command, and command 0x15's effect depths) or, with kind
 * EM_IOP_CHANGE_MASTER, an MVOL write (command 0x28) for the SPU2 core stage: the ring
 * frame (or, from em_iop_stream_mix_bus, the offset in its call) it lands before, the
 * core, its two words. */
/* EM_IOP_CHANGE_BVOL: a BVOLL / BVOLR write (commands 0x46 / 0x47, core 1's sound data input
 * volume); EM_IOP_CHANGE_MMIX: an MMIX write (command 0x4E; `left` holds the word). */
enum { EM_IOP_CHANGE_EVOL = 0, EM_IOP_CHANGE_MASTER = 1, EM_IOP_CHANGE_BVOL = 2, EM_IOP_CHANGE_MMIX = 3 };
typedef struct {
    uint64_t frame;
    uint16_t core, left, right, kind;
} EmIopEvolChange;

/* SPU2 voice model (hardware; stated semantics in docs/IOP_STREAM.md). */
typedef struct {
    uint16_t vol[2], pitch, adsr1, adsr2;
    uint16_t evol_unused;
    uint32_t ssa, nax, lsa;  /* byte addresses; nax = the block being played */
    uint8_t on, flags;       /* keyed; flag byte of the current block        */
    uint16_t pos;            /* sample 0..27 inside the current block        */
    uint32_t counter;        /* 12-bit pitch fraction                        */
    int32_t s1, s2;          /* ADPCM history                                */
    int16_t block[28];
    int16_t ahead[3];        /* the next block's first three samples, decoded ahead */
    uint8_t ahead_state;     /* 0 not decoded, 1 decoded, 2 none (the voice ends) */
    EmSfxEnvelope env;
} EmIopSpuVoice;

/* The exported EMST file (tools/export_streams.py). */
typedef struct {
    uint32_t lsn, sectors, offset, file;
} EmIopStreamExtent;

typedef struct {
    const uint8_t *blob;             /* read-only (a mapped file when `mapped`) */
    size_t size;
    int mapped;                      /* em_file_map's flag for blob            */
    uint32_t lsn[2], sectors[2];     /* MUSIC.DAT, VOICE.DAT                   */
    char search[2][32];              /* D_0026EBB0, D_0026EBD0 (ELF strings)   */
    char path[2][32];                /* the disc's directory paths             */
    EmStreamClip rows[68 + 179];     /* D_0025DD30 x 68, then D_0025E170 x 179 */
    uint32_t music_rows, voice_rows;
    const EmIopStreamExtent *extent;
    uint32_t extents;
} EmIopStreamDisc;

/* D_0027CCC0 (48 x 0x6A-byte voice records) and D_0027F740 + 0x28, the two
 * SDK stores 0011A2B0 reaches. Owned by the sequencer's binder. */
typedef struct {
    uint8_t *d27CCC0;
    uint64_t *d27F768;
} EmIopVoiceTable;

typedef struct EmIopStream EmIopStream;

/* ---- lifetime ---------------------------------------------------------- */
/* A fresh IOP after the driver's start-up: zeroed driver .bss, zeroed IOP and
 * SPU RAM, heap at the captured first free block, time 0. NULL on failure. */
EmIopStream *em_iop_stream_create(void);
void em_iop_stream_destroy(EmIopStream *s);
const EmIopStreamFault *em_iop_stream_fault(const EmIopStream *s);
/* The whole IOP object and its size, for the state comparison of the New
 * Game switch (tools/test_new_game_switch.py); read-only. */
const void *em_iop_stream_image(const EmIopStream *s, size_t *size);
/* The bytes of that object the audio thread's mixer ring is made of (the
 * rendered output, its positions, the overrun / underrun / bad-rate
 * counters and the digest of every frame mixed): host output, not the
 * IOP's state. */
void em_iop_stream_mixer_range(size_t *offset, size_t *size);
/* The bytes of that object that hold the movies' PCM and their counts (for
 * the New Game switch's state test): the IOP buffer [buffer, buffer + size)
 * of IOP RAM, the driver's staging (.bss 0x46B0, cleared by the next command
 * 0x46), the Auto DMA's halves, phase and counters (reset or rewritten by
 * the next start before they are read), the PCM input commands run and the
 * SIF DMA ids handed out (counts since the boot). Writes up to max
 * {offset, size} pairs (6) and returns the count. */
size_t em_iop_stream_pcm_leftovers(uint32_t buffer, uint32_t size, size_t out[][2], size_t max);

/* ---- the exported disc -------------------------------------------------- */
/* 0 on success, -1 (with a message on stderr) on a missing or bad file. */
int em_iop_stream_disc_load(EmIopStreamDisc *disc, const char *path);
void em_iop_stream_disc_free(EmIopStreamDisc *disc);
/* The lanes' clip views over the disc's rows (music_count 68 as the lanes
 * require for the lane-0 cue >= 68 reach). */
void em_iop_stream_lanes_data(const EmIopStreamDisc *disc, EmStreamLanesData *out);
void em_iop_stream_attach_disc(EmIopStream *s, const EmIopStreamDisc *disc);
/* The PS2 disc-drive timing switch (docs/LAUNCHER_OPTIONS.md "PS2
 * disc-drive timing"; the setting lives in em_settings, which the binder
 * applies). 0 (the default and the Original value): host speed, every read
 * is done at the first 00112D18 / 00113280 query after the call that
 * issued it, whatever its distance. 1: the drive model below. Set it before
 * the first read. */
void em_iop_stream_set_ps2_drive_timing(EmIopStream *s, int on);
int em_iop_stream_ps2_drive_timing(const EmIopStream *s);
/* The drive model (docs/IOP_STREAM.md "Drive model", measured in the
 * decomp's docs/CAPTURES_C7.md section 1): the seek fields for a signed
 * distance d = sector - position (*measured = 1 when d lies inside a
 * measured range; outside, the nearest measured distance's class). */
uint32_t em_iop_stream_drive_seek_fields(int64_t d, int *measured);
/* The counters classify every read by the model's distance class in both
 * modes (what the PS2 drive would have taken); only with the switch on do
 * the reads take those fields. */
typedef struct {
    uint32_t reads;           /* reads 00112610 accepted                       */
    uint32_t host_speed;      /* reads served at host speed (the switch off)   */
    uint32_t by_fields[8];    /* reads per model seek fields (0, 2, 6)         */
    uint32_t unmeasured;      /* distances outside every measured range        */
    int64_t last_unmeasured;  /* the last such distance                        */
    uint32_t no_position;     /* reads with no position (full-seek class)      */
    uint32_t breaks;          /* 00113478 with a read in flight                */
    uint32_t abandoned;       /* reads left in flight, landed at a ready query */
    /* The first read after a module-loader read (switch on only; below):
     * served by that rule instead of the distance classes, and how many of
     * them followed a load no capture measured. */
    uint32_t after_loader, after_loader_unmeasured;
    /* Switch on only (em_iop_stream_sif_set_dma): the SIF DMA transfers of
     * the measured size EM_IOP_SIF_DMA_MEASURED_SIZE, whose first status
     * query answered "pending", and the transfers of another size, which
     * no capture measured and which answered "done" at their first query
     * (host speed); both counted at that query, when the answer is given. */
    uint32_t sif_dma, sif_dma_unmeasured;
} EmIopDriveStats;
void em_iop_stream_drive_stats(const EmIopStream *s, EmIopDriveStats *out);
/* The screen-module loader's reads (00112440 through 00200780; the loader
 * has its own drive model, em_module_loader) go to the same PS2 drive. In
 * the PCSX2 captures the first stream read after a loader read sought 17
 * fields in this model's terms, far beyond its distance class
 * (docs/IOP_STREAM.md "Drive model"): the opening's area music after the
 * New Game's AREA11 area load (the C7 captures) and the music's resume
 * after each status page's module-0x21 load (the audio captures battery_ui
 * and panel_power). With the switch on, a loader read moves the head to
 * the sector after it and the next 00112610 takes that seek; `measured` 0
 * (a load no capture measured: any module but 0x21, any area but AREA11)
 * only counts it. With the switch off (the default, host speed) this does
 * nothing: the drive answers at once and the counters keep the distance
 * classes. */
enum { EM_IOP_SEEK_AFTER_LOADER_READ = 17 };
void em_iop_stream_loader_read(EmIopStream *s, uint32_t lsn, uint32_t sectors, int measured);
/* The drive's head: 1 with *sector = the sector after the last read (a
 * stream read's or, with the switch on, a loader read's), 0 while it is
 * not known (no read yet, or after a break). The module loader's measured
 * drive reads it for a screen-module header's seek (em_module_loader.h). */
int em_iop_stream_drive_head(const EmIopStream *s, uint32_t *sector);

/* The drive replay (a comparison-only developer switch, EM_PS2_DRIVE_REPLAY:
 * docs/STARTUP.md "Developer switches", IOP_STREAM.md "Drive replay"; never
 * a launcher option; user decision 2026-10-19). The PS2 drive's seek time
 * varies read by read in the fork recordings (a far seek takes 6 or 7
 * fields with no pattern any capture records); the model above serves each
 * class one value. With a replay table, a read issued while the main-loop
 * counter (0x70003B64, em_iop_stream_set_drive_counter) is within
 * EM_IOP_REPLAY_WINDOW of an entry's counter, at that entry's sector and
 * count, takes the entry's seek fields (the nearest unserved entry; each
 * entry serves one read):
 * the fields the fork recording measured for that read (tools/
 * record_drive_replay.py, kept in ignored build/). Every other read takes
 * the model. The model's counters above classify every read as before.
 * Only with the PS2 disc-drive timing switch on: -1 when it is off, when
 * the table is not in counter order or an entry's fields exceed
 * EM_IOP_REPLAY_FIELDS_MAX. The caller owns the table (`served` is set per
 * entry); NULL / 0 clears it. */
enum { EM_IOP_REPLAY_FIELDS_MAX = 64, EM_IOP_REPLAY_MISSES_KEPT = 8, EM_IOP_REPLAY_WINDOW = 2 };
typedef struct {
    uint32_t counter, sector, count, fields;
    uint32_t served;                 /* set when a read took this entry */
} EmIopDriveReplayRead;
typedef struct {
    uint32_t entries;                /* the table's entries                    */
    uint32_t served;                 /* reads that took an entry's fields      */
    uint32_t near;                   /* of them, at another counter in the window */
    uint32_t differed;               /* of them, fields other than the model's */
    uint32_t missed;                 /* reads with no entry (the model served) */
    /* of them, reads issued inside the table's counter span (a recorded
     * stretch the run did not follow read for read), and the last one */
    uint32_t missed_in_span;
    uint32_t last_missed_counter, last_missed_sector;
    /* the first such reads (counter, sector, count), for the report */
    uint32_t first_missed[EM_IOP_REPLAY_MISSES_KEPT][3];
} EmIopDriveReplayStats;
int em_iop_stream_set_drive_replay(EmIopStream *s, EmIopDriveReplayRead *reads, uint32_t n);
/* The recording's main-loop counter the next reads are issued under (the
 * binder sets it at each stream entry once the replay is anchored; before
 * the first call every read takes the model). */
void em_iop_stream_set_drive_counter(EmIopStream *s, uint32_t counter);
void em_iop_stream_drive_replay_stats(const EmIopStream *s, EmIopDriveReplayStats *out);

/* ---- EE side ------------------------------------------------------------ */
uint32_t em_iop_stream_001FA6A0(EmIopStream *s, int32_t size);
/* sub_cdrom0_IRX_SNDN2DRV_IRX_1's tail: out = {D_00275B50, D_00275B28,
 * D_00275B4C, D_00275B24, D_00275B20}. */
int em_iop_stream_boot_buffers(EmIopStream *s, uint32_t out[5]);
/* sub_O_STREAM_MUSIC_DAT_1: D_00282188 / D_0028218C from the disc directory. */
int em_iop_stream_sub_O_STREAM_MUSIC_DAT_1(EmIopStream *s, uint32_t *d282188, uint32_t *d28218C);
/* 0011A2B0(a0) over the bound voice table; *voice = its return. */
int em_iop_stream_0011A2B0(EmIopStream *s, int32_t a0, int32_t *voice);
void em_iop_stream_set_voice_table(EmIopStream *s, const EmIopVoiceTable *table);
/* 001157F0: queue one command for the next exchange. Returns the queued
 * count, or -1 when 255 are already queued (the original drops it). */
int em_iop_stream_001157F0(EmIopStream *s, int32_t cmd, int32_t a1, int32_t a2, int32_t a3);
/* The commands queued for the next exchange (count in *count). */
const uint32_t (*em_iop_stream_ee_queue(const EmIopStream *s, uint32_t *count))[4];
/* Heap model: the lowest free address at or above the floor (the block a
 * 0x100-byte request would get); set_heap_next places the floor and forgets
 * the held blocks (tests). */
uint32_t em_iop_stream_heap_next(const EmIopStream *s);
void em_iop_stream_set_heap_next(EmIopStream *s, uint32_t next);
/* 0010F8F8(size) / 0010F968(block): the IOP heap RPCs on the heap model
 * (first fit in 0x100-byte units; freeing a block the model does not hold
 * faults). 0, or -1. */
int em_iop_stream_0010F8F8(EmIopStream *s, int32_t size, uint32_t *block);
int em_iop_stream_0010F968(EmIopStream *s, uint32_t block);
/* The measured IOP heap occupancy right after the boot buffers (0x900 bytes
 * ending at the captured 0xDE800; its owner is not established), placed at
 * the backend's start-up, which begins with command 0x1E's effects done:
 * call after em_iop_stream_boot_buffers. */
int em_iop_stream_boot_driver(EmIopStream *s);
/* The EE kernel's SIF DMA: sceSifSetDma of one descriptor {src, dst, size,
 * 0} copies `size` EE bytes (`src`, the caller's storage of that EE memory)
 * into IOP RAM at `dst` and returns a nonzero id; sceSifDmaStat(id) answers
 * done (negative). With the PS2 disc-drive timing switch on, the first
 * query of a transfer of EM_IOP_SIF_DMA_MEASURED_SIZE bytes answers
 * pending (0) instead (the one measured transfer: the fork's New Game
 * load, the AREA11 bank; docs/IOP_STREAM.md "The sound-bank transfer");
 * a transfer of any other size is done at its first query in both modes
 * and counted as unmeasured. 0, or -1 (a size or
 * destination that is not whole quadwords, or outside IOP RAM, faults). */
enum { EM_IOP_SIF_DMA_MEASURED_SIZE = 0x492D0 };
int em_iop_stream_sif_set_dma(EmIopStream *s, const uint8_t *src, uint32_t dst, uint32_t size,
                              int32_t *id);
int em_iop_stream_sif_dma_stat(EmIopStream *s, int32_t id, int32_t *stat);
/* The transfer-command count the boot's bank uploads left (+0x349C, status
 * word 112 and its EE copy D_002817C0 + 0x1C0), which the port's boot does
 * not run (docs/IOP_STREAM.md "The sound-bank transfer"). */
void em_iop_stream_seed_transfer_count(EmIopStream *s, uint32_t count);
/* D_002817C0 as the last exchange delivered it (0x80 words); word 48 + v is
 * D_00281880[v], the value 0011A730(v) returns. */
const int32_t *em_iop_stream_ee_status(const EmIopStream *s);
/* The lanes' IOP-side workers: 001157F0 (queue-full -1 mapped to 0),
 * 00113280, 00112610, 00112D18, 00113478, 0011A2B0. Leaves ctx, 00122BB8,
 * 001FC280 and 001FBC50 (other owners) as the caller set them: the lanes
 * pass one ctx to every worker, so the binder's ctx object must hold the
 * EmIopStream pointer as its FIRST member (the adapters read it there). */
void em_iop_stream_lane_workers(EmIopStream *s, EmStreamLanesWorkers *w);
/* The disc workers as the lanes call them (exposed for tests). */
int em_iop_stream_00113280(EmIopStream *s, int32_t mode, int32_t *result);
int em_iop_stream_00112610(EmIopStream *s, uint32_t sector, uint32_t count, uint32_t addr,
                           const uint8_t mode[3], int32_t *result);
int em_iop_stream_00112D18(EmIopStream *s, int32_t mode, int32_t *result);
int em_iop_stream_00113478(EmIopStream *s, int32_t mode);

/* ---- time --------------------------------------------------------------- */
/* One NTSC field (call where D_00810E90 advances): the RPC 0x64 exchange
 * (queued commands in, the driver's last status snapshot out), then the
 * driver ticks and SPU2 samples that fall inside the field. */
int em_iop_stream_field(EmIopStream *s);

/* ---- driver entry points (the original .text offsets; for the oracle) --- */
int em_iop_stream_drv_rpc(EmIopStream *s, const uint32_t *words, uint32_t bytes); /* 0x12C, fno 0x64 */
int em_iop_stream_drv_command(EmIopStream *s, const uint32_t command[4]);        /* 0x634 subset */
int em_iop_stream_drv_tick_commands(EmIopStream *s);                             /* 0x328 */
int em_iop_stream_drv_scan(EmIopStream *s);                                      /* 0x20C8 */
int em_iop_stream_drv_consume(EmIopStream *s);                                   /* 0x23B8 */
int em_iop_stream_drv_push(EmIopStream *s, uint32_t a0, uint32_t a1, uint32_t a2,
                           uint32_t a3);                                         /* 0x2CF4 */
int em_iop_stream_drv_trans_callback(EmIopStream *s);                            /* 0x544 */
/* 0x580, channel 1's transfer callback: libsd 20's bit 24 picks the staging
 * half (set: +0, clear: +0x400), which is cleared and then mixed by 0x3030
 * from the records' IOP buffers. Returns 1, as the module does; -1 on a
 * fault (an IOP read outside IOP RAM or misaligned, the mixer's add
 * overflowing, or its end-offset path, which runs a branch in a jump's
 * delay slot and is not modelled). */
int em_iop_stream_drv_pcm_callback(EmIopStream *s);                              /* 0x580 */
/* 0x3030's step for one sample of one record into one output channel: the
 * staging sample plus (volume x source) >> 15, kept to 16 bits. */
int16_t em_iop_stream_pcm_mix(int16_t out, uint32_t volume, int16_t source);
void em_iop_stream_set_libsd(EmIopStream *s, const EmIopLibsd *sd); /* NULL: the SPU2 model */
void em_iop_stream_set_forward(EmIopStream *s, EmIopStreamForward fn, void *ctx);

/* ---- views (tests, binder) ---------------------------------------------- */
EmIopDriver *em_iop_stream_driver(EmIopStream *s);
uint8_t *em_iop_stream_iop_ram(EmIopStream *s);
uint8_t *em_iop_stream_spu_ram(EmIopStream *s);
EmIopSpuVoice *em_iop_stream_spu_voice(EmIopStream *s, int voice);
/* The EVOL words command 0x16 sets: [core][0 left, 1 right]. */
uint16_t em_iop_stream_effect_volume(const EmIopStream *s, int core, int side);
/* The MVOL words command 0x28 sets ([core][side]; 0x3FFF before the first, the
 * boot's, SPU2_OUTPUT.md) and the effect mode command 0x15 last requested
 * (-1 before the first: the boot's mode 4 is the live stage's own). */
uint16_t em_iop_stream_master_volume(const EmIopStream *s, int core, int side);
int32_t em_iop_stream_effect_mode(const EmIopStream *s, int core);
/* The driver tick grid's phase (a comparison-only developer switch,
 * EM_IOP_TICK_PHASE: docs/STARTUP.md "Developer switches", IOP_STREAM.md
 * "Timing"; not a launcher option). The driver's hard timer wakes its thread
 * every 128 half-lines; no capture records where that grid lies against the
 * field. 0 (the default): the first tick comes 128 half-lines after the
 * backend's boot. N (0..127): the timer had already counted N half-lines at
 * the boot, so every tick comes N half-lines earlier against the fields;
 * the fields, the SPU2 samples and the drive model are unchanged. Set it
 * before the first em_iop_stream_field; -1 (unchanged) for N >= 128 or after
 * the clock has started. */
int em_iop_stream_set_tick_phase(EmIopStream *s, uint32_t half_lines);
uint32_t em_iop_stream_tick_phase(const EmIopStream *s);
/* Comparison only (EM_IOP_TICK_ALIGN, em_scene_bindings.c; docs/
 * SOUND_SECOND_HALF.md): moves the driver tick grid, from now on, so that the
 * next field's first tick comes half_lines (1..128) after its exchange, as a
 * capture of the original measured it. The SFX side follows (one timer).
 * -1 (unchanged) outside 1..128. */
int em_iop_stream_align_next_tick(EmIopStream *s, uint32_t half_lines);
/* Comparison harnesses only (tools/test_iop_pcm_input_reference.py): render
 * the SPU2 up to sample `sample` (exclusive) and run one driver wake-up
 * there, outside the field clock. */
int em_iop_stream_render_to_sample(EmIopStream *s, uint64_t sample);
int em_iop_stream_tick_now(EmIopStream *s);
/* The EE's view of the last exchange as em_iop_stream_field makes it: the
 * queued commands go to the driver's ring and the status block is copied
 * to the EE (outside the field clock; harnesses only). */
int em_iop_stream_exchange_now(EmIopStream *s);
/* Core 1's sound data input as the SPU2 last played it, per rendered frame
 * (0 while the Auto DMA is off), and the input-area state. */
typedef struct {
    uint8_t on;                /* channel 1's Auto DMA runs                   */
    uint8_t half;              /* the staging half the next request moves     */
    uint8_t callback;          /* 0x580 is registered                         */
    uint64_t next;             /* the sample of the next half boundary        */
    uint64_t requests;         /* halves moved since the start                */
    uint64_t callbacks;        /* 0x580 runs since the backend's start        */
} EmIopAdmaState;
void em_iop_stream_adma_state(const EmIopStream *s, EmIopAdmaState *out);
/* Half-lines elapsed, driver ticks run, SPU2 samples rendered. */
void em_iop_stream_clock(const EmIopStream *s, uint64_t *half_lines, uint64_t *ticks,
                         uint64_t *samples);
/* Test tap: called for every sample a keyed voice outputs, with the decoded
 * ADPCM sample before envelope and volume (NULL clears). Game thread. */
typedef void (*EmIopStreamTap)(void *ctx, int voice, int16_t sample);
void em_iop_stream_set_tap(EmIopStream *s, EmIopStreamTap fn, void *ctx);
/* FNV-1a over the rendered stereo frames (float bits), game thread. */
uint64_t em_iop_stream_pcm_digest(const EmIopStream *s);

/* ---- mixer (audio thread) ----------------------------------------------- */
/* Sum up to `frames` rendered frames into out (interleaved stereo). Only
 * 48000 Hz is supported (em_bgm's device rate); another rate adds nothing
 * and is counted. Missing frames are counted as underruns. */
void em_iop_stream_mix(EmIopStream *s, float *out, int frames, int device_rate);
/* The same frames as per-core integer buses for the SPU2 core stage (em_spu2_live.h): the
 * stream voices' sums added to bus[f][core][0 (dry)][side] (dry only: the original's VMIXEL /
 * VMIXER leave voices 0..3 out of the effect, docs/SPU2_OUTPUT.md "Core 0's stream voices"),
 * and the EVOL writes (the 0x16 command) up to the last frame taken, each with its frame offset
 * in this call (0 for one before it); returns how many (at most max_changes). */
int em_iop_stream_mix_bus(EmIopStream *s, int32_t (*bus)[2][2][2], int frames, int device_rate,
                          EmIopEvolChange *changes, int max_changes);
/* The same, with each frame's sound data input of core 1 (the movies' PCM as the driver's
 * records mixed it, before BVOL) written to input[f] (NULL: not taken). */
int em_iop_stream_mix_bus_input(EmIopStream *s, int32_t (*bus)[2][2][2], int16_t (*input)[2], int frames,
                                int device_rate, EmIopEvolChange *changes, int max_changes);
/* Frames dropped because the ring was full / frames the mixer found missing /
 * mix calls at an unsupported rate. */
void em_iop_stream_mix_counters(const EmIopStream *s, uint64_t *overruns, uint64_t *underruns,
                                uint64_t *bad_rate);

#ifdef __cplusplus
}
#endif

#endif /* EM_IOP_STREAM_H */
