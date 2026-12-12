/*
 * Origin: extermination-port/src/game/em_module_loader.c @ 61ae64aa
 * Status: reference
 * Adapt:  Keep: the pack reader (EMML, our own format), the host drive, regions keyed by original
 *         address with split-on-overlap, the fault latch, the replay table. Replace: the loader
 *         leaves' translations and the state machine they call (em_status_scene_original, not in
 *         the library). STRIPPED in this copy: the MEASURED[] rows and the CHUNK_BUSY / HEADER_BUSY_* values of the screen-module drive rule (per-read busy fields keyed by
 *         file-relative disc sectors); regenerate them from your own captures (see the comment).
 * (PS2RecompLibrary copy: not compiled or tested here; it includes game-side headers
 *  (game/em_*.h) that are not all in the library. See knowledge/ps2/overlays_and_module_loading.md.)
 */
/* em_module_loader.c — the screen-module loader's disc/DMA layer and its
 * live slot-2 binding. See em_module_loader.h and docs/MODULE_LOADER.md.
 *
 * Checked by tools/test_module_loader_reference.py against the original
 * instructions of 00200780, 00200730, 00200830, 00200890 and 00200970, and
 * (whole loads) the original 001FF080 / 001FF0D0 / 001FF830 / 001FF3F0 /
 * 00200780 / 00200730 / 00200830 / 00101BB8 over the captured route RAM.
 */
#include "game/em_module_loader.h"
#include "game/em_sfx.h"
#include "em_file_map.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ------------------------------------------------------------------------
 * Fail-stop plumbing (codes are the EM_STATUS_SCENE_FAULT_* codes). */
static int fail(EmStatusSceneFault *fault, uint32_t address, int32_t code)
{
    if (fault && fault->code == EM_STATUS_SCENE_FAULT_NONE) {
        fault->address = address;
        fault->code = code;
    }
    return -1;
}

#define LEAF(fn, addr)                                                                          \
    do {                                                                                        \
        if (!sdk || !sdk->fn)                                                                   \
            return fail(fault, (addr), EM_STATUS_SCENE_FAULT_NULL_WORKER);                      \
    } while (0)
#define CALL(addr, expr)                                                                        \
    do {                                                                                        \
        if ((expr) < 0)                                                                         \
            return fail(fault, (addr), EM_STATUS_SCENE_FAULT_WORKER_FAILED);                    \
    } while (0)

/* ------------------------------------------------------------------------
 * The translations. */

int em_module_loader_read_00200780(const EmModuleLoaderSdk *sdk, const uint32_t file[2],
                                   uint32_t buf, int32_t offset, int32_t size, int32_t *bytes,
                                   EmStatusSceneFault *fault)
{
    if (!file || !bytes)
        return fail(fault, 0x00200780u, EM_STATUS_SCENE_FAULT_NULL_WORKER);
    LEAF(ready_00113280, 0x00113280u);
    LEAF(read_00112440, 0x00112440u);
    /* The read mode on the stack: trycount 0, spindlctrl 1, datapattern 0. */
    const uint8_t mode[3] = {0, 1, 0};
    uint32_t sectors;
    if (size >= 0)
        sectors = (uint32_t)((int32_t)((uint32_t)size + 0x7FFu) >> 11); /* arithmetic */
    else
        sectors = (file[1] + 0x7FFu) >> 11; /* the whole file, logical */
    uint32_t first = (uint32_t)(offset >> 11); /* arithmetic */
    int32_t reply, accepted;
    CALL(0x00113280u, sdk->ready_00113280(sdk->ctx, 0, &reply));
    for (;;) {
        /* The descriptor's lsn is re-read for every attempt. */
        CALL(0x00112440u,
             sdk->read_00112440(sdk->ctx, file[0] + first, sectors, buf, mode, &accepted));
        if (accepted != 0)
            break;
        CALL(0x00113280u, sdk->ready_00113280(sdk->ctx, 0, &reply));
    }
    *bytes = (int32_t)(sectors << 11);
    return 0;
}

int em_module_loader_poll_00200730(const EmModuleLoaderSdk *sdk, int32_t *status,
                                   EmStatusSceneFault *fault)
{
    if (!status)
        return fail(fault, 0x00200730u, EM_STATUS_SCENE_FAULT_NULL_WORKER);
    LEAF(sync_00112D18, 0x00112D18u);
    int32_t busy, error;
    CALL(0x00112D18u, sdk->sync_00112D18(sdk->ctx, 1, &busy));
    if (busy != 0) {
        *status = 0;
        return 0;
    }
    LEAF(error_00113680, 0x00113680u);
    CALL(0x00113680u, sdk->error_00113680(sdk->ctx, &error));
    *status = error == 0 ? 1 : 2;
    return 0;
}

int em_module_loader_dma_00200830(const EmModuleLoaderSdk *sdk, uint32_t chain,
                                  EmStatusSceneFault *fault)
{
    LEAF(channel_00101BB8, 0x00101BB8u);
    LEAF(wait_00102468, 0x00102468u);
    LEAF(send_00101F08, 0x00101F08u);
    uint32_t base;
    CALL(0x00101BB8u, sdk->channel_00101BB8(sdk->ctx, 1, &base));
    CALL(0x00102468u, sdk->wait_00102468(sdk->ctx, base, 0, 0));
    CALL(0x00101F08u, sdk->send_00101F08(sdk->ctx, base, chain));
    CALL(0x00102468u, sdk->wait_00102468(sdk->ctx, base, 0, 0));
    return 0;
}

int em_module_loader_packet_00200890(const EmModuleLoaderSdk *sdk, uint8_t d810707,
                                     uint8_t d810C60, const uint32_t d28A4B0[5],
                                     uint32_t *chain, EmStatusSceneFault *fault)
{
    if (!d28A4B0)
        return fail(fault, 0x0028A4B0u, EM_STATUS_SCENE_FAULT_NULL_WORKER);
    /* d28A4B0[k] = D_0028A4B0 + 4k: [0] 4B0, [1] 4B4, [2] 4B8, [3] 4BC, [4] 4C0. */
    uint32_t word;
    if (d810707 == 0)
        word = d810C60 == 2 ? d28A4B0[2] : d810C60 == 1 ? d28A4B0[3] : d28A4B0[0];
    else if (d810707 == 1)
        word = d810C60 == 2 ? d28A4B0[2] : d810C60 == 1 ? d28A4B0[3] : d28A4B0[4];
    else
        word = d28A4B0[1];
    if (chain)
        *chain = word;
    return em_module_loader_dma_00200830(sdk, word, fault);
}

int em_module_loader_restore_00200970(const EmModuleLoaderSdk *sdk, int32_t a0,
                                      uint32_t d28A564, const uint8_t *spad3B90, uint8_t d810707,
                                      uint8_t d810C60, const uint32_t d28A4B0[5],
                                      EmStatusSceneFault *fault)
{
    if (em_module_loader_dma_00200830(sdk, d28A564, fault) < 0)
        return -1;
    if (a0 == 0) {
        LEAF(upload_001CCB10, 0x001CCB10u);
        if (!spad3B90)
            return fail(fault, 0x70003B90u, EM_STATUS_SCENE_FAULT_NULL_WORKER);
        CALL(0x001CCB10u, sdk->upload_001CCB10(sdk->ctx));
        /* The byte is read after 001CCB10 returns, as the original does. */
        if (*spad3B90 != 2)
            return 0;
    }
    return em_module_loader_packet_00200890(sdk, d810707, d810C60, d28A4B0, NULL, fault);
}

/* ------------------------------------------------------------------------
 * The pack (tools/export_module_loader.py, EMML version 2, little endian):
 *   0x00 'EMML', u32 version 2, u32 range count, u32 0
 *   0x10 u32 D_0028A480 {lsn, size}, D_0028A488 {lsn, size}
 *   0x20 u32 D_00275C70, D_00275C74, D_0028A5A0, D_0028A738, D_0028A73C,
 *        D_0028A744, D_0028A748 (the captured values before a load), u32 0
 *   0x40 u32 D_00275304[0], u32 0, u32 D_00264890[0..4], u32 0
 *   0x60 D_0028A3C0: 0x17 x {u32 lsn, u32 size}, 8 zero bytes
 *   0x120 ranges {u32 lsn, u32 sectors, u32 file offset, u32 0}, then data. */
#define PACK_HEADER 0x120u
#define PACK_VERSION 2u
#define PACK_RANGE 0x10u
#define SECTOR 0x800u

typedef struct {
    uint32_t lsn, sectors;
    const uint8_t *bytes;
} Range;

typedef struct {
    uint32_t address, size;
    uint8_t *bytes;
    uint8_t *base; /* the allocation that holds `bytes` (shared by the parts of a split read) */
} Region;

#define MAX_REGIONS 128
#define MAX_READ_SECTORS 0x4000u /* 32 MiB: no EE buffer is larger */

/* The measured drive (docs/STATUS_LOAD_WAIT_PROBE.md, decomp CAPTURES_C7.md
 * section 6): busy fields between a read's kick and the poll that
 * completes it, per read, in PCSX2 on the rebuilt disc image. A read is
 * named by its file (0 = the D_0028A480 file INDEX.IDX, 1 = the D_0028A488
 * file DATA.DAT), its first sector inside that file and its sector count,
 * so the table does not depend on where an image places the two files.
 * Only these reads were measured; any other read is answered at host speed
 * and counted in `unmeasured`. */
typedef struct {
    uint32_t file, sector, sectors, busy;
} Measured;
/* File 0x10 + a is the area file D_0028A3C0[a] (001FFCD0 state 0). The
 * New Game rows are the PCSX2 New Game capture's (the decomp's
 * build/startup-reference/newgame_samples.jsonl: the slot-2 record sampled
 * about twice a frame while the VM ran, so each row's frame is known to
 * within the frame; docs/MODULE_LOADER.md 1.7). */
static const Measured MEASURED[] = {
    /* PS2RecompLibrary: the eleven measured rows of the original file were removed
     * (they name reads by file-relative disc sector and sector count, which is the
     * user's disc layout). A project fills this table locally: capture the loader's
     * task record once per frame while the original loads (or log the read call and
     * its poll with inline probes), count the busy polls between a read's issue and
     * its "done" poll, and write one row {file id, first sector inside the file,
     * sector count, busy fields} per read. Keep the table out of version control if
     * your policy treats disc layout as disc-derived. The row below never matches
     * (no file has this id). */
    {0xFFFFFFFFu, 0u, 0u, 0u},
};

/* The screen-module rule's chunk table (em_module_loader.h; docs/MODULE_LOADER.md
 * 1.7): busy fields per DATA.DAT chunk size, from fork recordings of the screen-module
 * loads' chunk reads (one value per size, every one issued right after its header, a near
 * seek). The extermination values are stripped (captured data). */
static const struct {
    uint32_t sectors, busy;
} CHUNK_BUSY[] = {
    /* The measured (chunk size in sectors, busy fields) pairs are not kept in the library: they
     * are captured values. Measure yours (one value per chunk size) with the drive model; the
     * zero entry never matches (a read is at least one sector). */
    {0u, 0u},
};
/* The header's two values (the same recordings: 247 of 248 header reads, the
 * other a far seek of 7). */
#define HEADER_BUSY_NEAR 0u   /* placeholder: measure it */
#define HEADER_BUSY_FAR 0u    /* placeholder: measure it */

struct EmModuleLoader {
    EmStatusSceneLoader ld; /* the loader globals (single storage while bound) */
    uint32_t d28A480[2], d28A488[2];
    EmTask *record;
    EmModuleLoaderViews views;
    uint8_t local_bd8, local_gate, local_ca4, local_ca6, local_3B90;
    /* pack: read-only bytes (a mapped file, em_file_map.h) */
    EmFileMap pack_map;
    const uint8_t *pack;
    size_t pack_size;
    Range *ranges;
    uint32_t range_count;
    /* drive */
    int drive;
    uint32_t field, busy_until;
    Region regions[MAX_REGIONS];
    /* (docs/PERFORMANCE.md P19) The live regions are always regions[0 ..
     * region_count): region_for, their one writer, packs them to the front
     * and zeroes the rest, so the lookups stop at the count with the same
     * first match as a scan of the whole table. */
    unsigned region_count;
    /* hooks */
    EmModuleLoaderChainHook chain_hook;
    void *chain_ctx;
    EmModuleLoaderChainHook area_chain_hook;
    void *area_chain_ctx;
    EmModuleLoaderBankHook bank_hook;
    void *bank_ctx;
    EmModuleLoaderAreaDone area_done;
    void *area_done_ctx;
    EmModuleLoaderReadHook read_hook;
    void *read_ctx;
    /* the boot's tables (the pack's 0x40 block) */
    uint32_t d275304;
    int32_t d264890[5];
    uint32_t d28A3C0[EM_STATUS_SCENE_AREA_FILES][2];
    EmModuleLoaderTrace trace;
    void *trace_ctx;
    /* workers */
    EmModuleLoaderSdk sdk;
    EmStatusSceneWorkers workers;
    EmStatusSceneFault fault, io_fault;
    uint32_t dispatches, reads, unmeasured;
    int in_dispatch; /* the views are copied into `ld` while a dispatch runs */
    int player_packet; /* em_module_loader_00200890's send is in progress */
    /* the comparison-only drive replay (em_module_loader_set_drive_replay) */
    EmModuleLoaderReplayRead *replay;
    uint32_t replay_n, replay_served, replay_near, replay_missed;
    EmModuleLoaderReplayCounter replay_counter;
    void *replay_ctx;
    /* the drive's head for the screen-module rule (em_module_loader_set_head_hook) */
    EmModuleLoaderHeadHook head_hook;
    void *head_ctx;
};

static EmModuleLoader *s_live;
/* The slot-2 task ran with no live loader (unbound or closed mid-load). */
static EmStatusSceneFault s_orphan;

static uint32_t u32_at(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static void u32_put(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

static void trace(EmModuleLoader *ml, uint32_t callee, uint32_t a0, uint32_t a1, uint32_t a2,
                  uint32_t a3)
{
    if (ml->trace)
        ml->trace(ml->trace_ctx, callee, a0, a1, a2, a3);
}

/* ---- the host drive (EmModuleLoaderSdk over the pack) ---- */

static const uint8_t *pack_sectors(const EmModuleLoader *ml, uint32_t lsn, uint32_t sectors)
{
    for (uint32_t i = 0; i < ml->range_count; ++i) {
        const Range *r = &ml->ranges[i];
        if (lsn >= r->lsn && lsn - r->lsn <= r->sectors && sectors <= r->sectors - (lsn - r->lsn))
            return r->bytes + (size_t)(lsn - r->lsn) * SECTOR;
    }
    return NULL;
}

static int overlaps(uint32_t a, uint32_t n, uint32_t b, uint32_t m)
{
    return (uint64_t)a < (uint64_t)b + m && (uint64_t)b < (uint64_t)a + n;
}

/* The host storage a read of `size` bytes at original `buf` lands in. */
static uint8_t *region_for(EmModuleLoader *ml, uint32_t buf, uint32_t size)
{
    if (buf == EM_STATUS_SCENE_D_00289BC0)
        return size <= sizeof ml->ld.header ? ml->ld.header : NULL;
    if (overlaps(buf, size, EM_STATUS_SCENE_D_00289BC0, sizeof ml->ld.header))
        return NULL;
    /* A disc read replaces only its destination interval. In particular,
     * a shorter area bank at the previous area's base must not retain the
     * old region's extent: a later nested-bank read would then discard its
     * still-resident prefix. Keep untouched prefixes/suffixes as separate
     * regions and give this read its exact extent (also the DMA boundary).
     * Prepare everything before replacing the old mapping. */
    Region next[MAX_REGIONS] = {{0}};
    unsigned count = 0;
    uint64_t end = (uint64_t)buf + size;
    if (end > (uint64_t)UINT32_MAX + 1u)
        return NULL;
    for (int i = 0; i < MAX_REGIONS; ++i) {
        const Region *r = &ml->regions[i];
        if (!r->bytes) continue;
        if (!overlaps(buf, size, r->address, r->size)) {
            if (count == MAX_REGIONS) goto failed;
            next[count++] = *r;
            continue;
        }
        uint64_t old_end = (uint64_t)r->address + r->size;
        uint32_t starts[2] = {r->address, (uint32_t)end};
        uint32_t lengths[2] = {buf > r->address ? buf - r->address : 0,
                              old_end > end ? (uint32_t)(old_end - end) : 0};
        /* The untouched prefix and suffix keep their storage: a resident
         * reader's pointer into them (the collision file below a sub-area
         * bank; the player's script bank D_0028A490[0x96] above an item's
         * read, g67's launcher C) stays the same bytes, as the original's
         * memory does. */
        for (unsigned part = 0; part < 2; ++part) {
            if (!lengths[part]) continue;
            if (count == MAX_REGIONS) goto failed;
            next[count++] = (Region){starts[part], lengths[part], r->bytes + (starts[part] - r->address), r->base};
        }
    }
    if (count == MAX_REGIONS) goto failed;
    uint8_t *dst = malloc(size ? size : 1);
    if (!dst) goto failed;
    next[count++] = (Region){buf, size, dst, dst};
    for (int i = 0; i < MAX_REGIONS; ++i) {
        Region *r = &ml->regions[i];
        if (!r->bytes || !overlaps(buf, size, r->address, r->size)) continue;
        int kept = 0;
        for (unsigned j = 0; j < count; ++j)
            if (next[j].base == r->base) kept = 1;
        /* Free an allocation once: another replaced region may share it. */
        for (int k = 0; k < i && !kept; ++k)
            if (ml->regions[k].bytes && ml->regions[k].base == r->base &&
                overlaps(buf, size, ml->regions[k].address, ml->regions[k].size))
                kept = 1;
        if (!kept) free(r->base);
    }
    memcpy(ml->regions, next, sizeof next);
    ml->region_count = count;
    return dst;
failed:
    /* Every region in `next` borrows an existing allocation (dst is the
     * only new one, made after the last jump here). */
    return NULL;
}

/* The first sector of a measured-table / replay file id (0 for an id that
 * names no file: no read starts there, the pack holds no sector 0). */
static uint32_t file_base(const EmModuleLoader *ml, uint32_t f)
{
    return f == 0 ? ml->d28A480[0]
           : f == 1 ? ml->d28A488[0]
           : f - 0x10u < EM_STATUS_SCENE_AREA_FILES ? ml->d28A3C0[f - 0x10u][0]
                                                    : 0u;
}

/* The comparison-only drive replay: 1 with *busy from the nearest unserved
 * entry of this read within 2 counters of the recording's, else 0. */
static int replay_take(EmModuleLoader *ml, uint32_t lsn, uint32_t sectors, uint32_t *busy)
{
    uint32_t now;
    if (!ml->replay_n || !ml->replay_counter || ml->replay_counter(ml->replay_ctx, &now) != 1)
        return 0;
    EmModuleLoaderReplayRead *best = NULL;
    uint32_t best_d = 3;
    for (uint32_t i = 0; i < ml->replay_n; ++i) {
        EmModuleLoaderReplayRead *e = &ml->replay[i];
        if (e->served || e->sectors != sectors || file_base(ml, e->file) + e->sector != lsn)
            continue;
        const uint32_t d = e->counter > now ? e->counter - now : now - e->counter;
        if (d < best_d) {
            best = e;
            best_d = d;
        }
    }
    if (!best) {
        ++ml->replay_missed;
        return 0;
    }
    best->served = 1;
    ++ml->replay_served;
    if (best_d)
        ++ml->replay_near;
    *busy = best->busy;
    return 1;
}

/* The measured drive's screen-module rule (em_module_loader.h): 1 with *busy
 * for a read of a screen-module load (the record's +8 == 0) the rule covers,
 * else 0. */
static int screen_module_busy(EmModuleLoader *ml, uint32_t lsn, uint32_t sectors, uint32_t *busy)
{
    const EmTask *rec = ml->record;
    /* Screen modules only: the status pages and the other screens (0x1E ..
     * 0x31). The game module and the attachment modules 0x32 .. 0x35 load
     * inside an area load, whose other reads stay host speed. */
    if (!rec || rec->user[0] != 0 || rec->user[6] < EM_MODULE_LOADER_SCREEN_FIRST ||
        rec->user[6] > EM_MODULE_LOADER_SCREEN_LAST)
        return 0;
    if (sectors == 1u && lsn == file_base(ml, 0) + rec->user[6]) {
        uint32_t head;
        int near_ = 0;
        if (ml->head_hook && ml->head_hook(ml->head_ctx, &head) == 1)
            near_ = (lsn > head ? lsn - head : head - lsn) <= EM_MODULE_LOADER_HEADER_NEAR;
        *busy = near_ ? HEADER_BUSY_NEAR : HEADER_BUSY_FAR;
        return 1;
    }
    if (lsn < file_base(ml, 1))
        return 0;
    for (size_t i = 0; i < sizeof CHUNK_BUSY / sizeof CHUNK_BUSY[0]; ++i)
        if (CHUNK_BUSY[i].sectors == sectors) {
            *busy = CHUNK_BUSY[i].busy;
            return 1;
        }
    return 0;
}

static int drive_ready(void *ctx, int32_t mode, int32_t *reply)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x00113280u, (uint32_t)mode, 0, 0, 0);
    /* 00200780 ignores the reply; the host drive is always ready. */
    *reply = 2;
    return 0;
}

static int drive_read(void *ctx, uint32_t lsn, uint32_t sectors, uint32_t buf,
                      const uint8_t mode[3], int32_t *accepted)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x00112440u, lsn, sectors, buf,
          (uint32_t)mode[0] | (uint32_t)mode[1] << 8 | (uint32_t)mode[2] << 16);
    if (ml->drive == EM_MODULE_LOADER_DRIVE_MEASURED && ml->field < ml->busy_until)
        return fail(&ml->io_fault, 0x00112440u, EM_STATUS_SCENE_FAULT_BAD_RESULT);
    if (sectors > MAX_READ_SECTORS)
        return fail(&ml->io_fault, 0x00112440u, EM_STATUS_SCENE_FAULT_BAD_INDEX);
    if (sectors) {
        const uint8_t *src = pack_sectors(ml, lsn, sectors);
        if (!src) { /* sectors the pack does not hold: fail-stop */
            fprintf(stderr, "em_module_loader: the pack does not hold lsn %u (%u sectors)\n", lsn, sectors);
            return fail(&ml->io_fault, 0x00112440u, EM_STATUS_SCENE_FAULT_BAD_INDEX);
        }
        uint8_t *dst = region_for(ml, buf, sectors * SECTOR);
        if (!dst)
            return fail(&ml->io_fault, buf, EM_STATUS_SCENE_FAULT_BAD_INDEX);
        memcpy(dst, src, (size_t)sectors * SECTOR);
    }
    uint32_t busy = 0;
    if (ml->drive == EM_MODULE_LOADER_DRIVE_MEASURED) {
        int found = sectors == 0; /* a zero-sector read completes at its first poll */
        if (!found && replay_take(ml, lsn, sectors, &busy))
            found = 1;
        for (size_t i = 0; !found && i < sizeof MEASURED / sizeof MEASURED[0]; ++i) {
            const uint32_t base = file_base(ml, MEASURED[i].file);
            if (base + MEASURED[i].sector == lsn && MEASURED[i].sectors == sectors) {
                busy = MEASURED[i].busy;
                found = 1;
            }
        }
        if (!found)
            found = screen_module_busy(ml, lsn, sectors, &busy);
        if (!found)
            ++ml->unmeasured;
    }
    ml->busy_until = ml->field + busy + (busy ? 1u : 0u);
    ++ml->reads;
    *accepted = 1;
    if (ml->read_hook)
        ml->read_hook(ml->read_ctx, lsn, sectors, ml->record);
    return 0;
}

static int drive_sync(void *ctx, int32_t mode, int32_t *busy)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x00112D18u, (uint32_t)mode, 0, 0, 0);
    if (mode != 1) /* the blocking form is not on the translated path */
        return fail(&ml->io_fault, 0x00112D18u, EM_STATUS_SCENE_FAULT_BAD_RESULT);
    *busy = ml->field < ml->busy_until ? 1 : 0;
    return 0;
}

static int drive_error(void *ctx, int32_t *error)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x00113680u, 0, 0, 0, 0);
    *error = 0;
    return 0;
}

static int dma_channel(void *ctx, int32_t channel, uint32_t *base)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x00101BB8u, (uint32_t)channel, 0, 0, 0);
    if (channel != 1) /* only VIF1 is on the translated path */
        return fail(&ml->io_fault, 0x00101BB8u, EM_STATUS_SCENE_FAULT_BAD_INDEX);
    *base = EM_MODULE_LOADER_DMA_VIF1;
    return 0;
}

static int dma_wait(void *ctx, uint32_t base, int32_t mode, int32_t timeout)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x00102468u, base, (uint32_t)mode, (uint32_t)timeout, 0);
    /* The host consumer takes a chain synchronously: nothing is in flight. */
    return 0;
}

static int dma_send(void *ctx, uint32_t base, uint32_t chain)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x00101F08u, base, chain, 0, 0);
    if (base != EM_MODULE_LOADER_DMA_VIF1)
        return fail(&ml->io_fault, 0x00101F08u, EM_STATUS_SCENE_FAULT_BAD_INDEX);
    /* The area streamer's sends (record +8 == 1) go to the area's consumer,
     * the bank streamer's to the page consumer. */
    const int area = ml->player_packet || (ml->record && ml->record->user[0] == 1);
    EmModuleLoaderChainHook hook = area ? ml->area_chain_hook : ml->chain_hook;
    void *hook_ctx = area ? ml->area_chain_ctx : ml->chain_ctx;
    if (!hook)
        return fail(&ml->io_fault, 0x00101F08u, EM_STATUS_SCENE_FAULT_NULL_WORKER);
    for (int i = 0; i < (int)ml->region_count; ++i) {
        const Region *r = &ml->regions[i];
        if (r->bytes && chain >= r->address && chain - r->address < r->size) {
            uint32_t at = chain - r->address;
            if (hook(hook_ctx, chain, r->bytes + at, r->size - at) < 0)
                return fail(&ml->io_fault, 0x00101F08u, EM_STATUS_SCENE_FAULT_WORKER_FAILED);
            return 0;
        }
    }
    /* A chain the drive did not deliver (resident original data): fail-stop. */
    return fail(&ml->io_fault, chain, EM_STATUS_SCENE_FAULT_BAD_INDEX);
}

/* ---- the loader's workers over the translations ---- */

static int w_read(void *ctx, uint32_t file, uint32_t buf, int32_t offset, int32_t size,
                  uint8_t *header)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x00200780u, file, buf, (uint32_t)offset, (uint32_t)size);
    /* The descriptor words: D_0028A480 (INDEX.IDX), D_0028A488 (DATA.DAT)
     * or an area file of D_0028A3C0 (001FFCD0 state 0). */
    const uint32_t *desc = file == EM_MODULE_LOADER_D_0028A480   ? ml->d28A480
                           : file == EM_MODULE_LOADER_D_0028A488 ? ml->d28A488
                                                                 : NULL;
    if (!desc && file >= 0x0028A3C0u && file < 0x0028A3C0u + 8u * EM_STATUS_SCENE_AREA_FILES &&
        (file & 7u) == 0)
        desc = ml->d28A3C0[(file - 0x0028A3C0u) >> 3];
    if (!desc)
        return fail(&ml->io_fault, file, EM_STATUS_SCENE_FAULT_BAD_INDEX);
    if ((header != NULL) != (buf == EM_STATUS_SCENE_D_00289BC0))
        return fail(&ml->io_fault, buf, EM_STATUS_SCENE_FAULT_BAD_INDEX);
    int32_t bytes;
    return em_module_loader_read_00200780(&ml->sdk, desc, buf, offset, size, &bytes,
                                          &ml->io_fault);
}

static int w_poll(void *ctx, int32_t *status)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x00200730u, 0, 0, 0, 0);
    return em_module_loader_poll_00200730(&ml->sdk, status, &ml->io_fault);
}

static int w_section(void *ctx, uint32_t address)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x00200830u, address, 0, 0, 0);
    return em_module_loader_dma_00200830(&ml->sdk, address, &ml->io_fault);
}

/* The host bytes of the one region that holds [address, address + 4), or NULL. */
static const Region *region_at(const EmModuleLoader *ml, uint32_t address)
{
    for (int i = 0; i < (int)ml->region_count; ++i) {
        const Region *r = &ml->regions[i];
        if (r->bytes && address >= r->address && address - r->address < r->size)
            return r;
    }
    return NULL;
}

/* 001FB370(bank): the file as the drive delivered it, from `address` to
 * the end of its region, through the binder's bank hook. */
static int w_bank(void *ctx, uint32_t address, uint32_t *result)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x001FB370u, address, 0, 0, 0);
    const Region *r = region_at(ml, address);
    if (!ml->bank_hook)
        return fail(&ml->io_fault, 0x001FB370u, EM_STATUS_SCENE_FAULT_NULL_WORKER);
    if (!r) /* a bank the drive did not deliver: fail-stop */
        return fail(&ml->io_fault, address, EM_STATUS_SCENE_FAULT_BAD_INDEX);
    const uint32_t at = address - r->address;
    if (ml->bank_hook(ml->bank_ctx, address, r->bytes + at, r->size - at, result) < 0)
        return fail(&ml->io_fault, 0x001FB370u, EM_STATUS_SCENE_FAULT_WORKER_FAILED);
    /* 001FEF70's modules: the fitted attachment's bank (group 3) */
    if (ml->record && ml->record->user[6] >= 0x32 && ml->record->user[6] <= 0x35)
        em_sfx_set_attachment(ml->record->user[6] - 0x32);
    return 0;
}

/* 00200890: the player's texture packet by D_00810707 / D_00810C60 over
 * the slot words D_0028A4B0..D_0028A4C0 (the table's slots 8..12). */
static int w_packet(void *ctx)
{
    EmModuleLoader *ml = ctx;
    if (!ml->views.d810707 || !ml->views.d810C60)
        return fail(&ml->io_fault, 0x00200890u, EM_STATUS_SCENE_FAULT_NULL_WORKER);
    return em_module_loader_packet_00200890(&ml->sdk, *ml->views.d810707, *ml->views.d810C60,
                                            &ml->ld.d28A490[EM_STATUS_SCENE_SLOT_D_0028A4B0], NULL,
                                            &ml->io_fault);
}

int em_module_loader_00200890(EmModuleLoader *ml)
{
    if (!ml)
        return -1;
    ml->player_packet = 1;
    const int rc = w_packet(ml);
    ml->player_packet = 0;
    return rc < 0 ? -1 : 0;
}

int em_module_loader_player_packet(const EmModuleLoader *ml)
{
    return ml && ml->player_packet;
}

/* 002009E0(p, off) (byte-matched C): FlushCache(2) (the EE caches are not
 * host state), then n = the overlay's word +0x14 and, when n != 0, the n
 * bytes at p + off (the overlay's bss after its file) are cleared: here in
 * the drive's memory, where the loaded overlay is (the port's AREA11
 * overlay code is native and keeps its own storage). */
static int w_overlay(void *ctx, uint32_t p, uint32_t off)
{
    EmModuleLoader *ml = ctx;
    trace(ml, 0x002009E0u, p, off, 0, 0);
    const Region *r = region_at(ml, p + 0x14u);
    if (!r || r->size - (p + 0x14u - r->address) < 4)
        return fail(&ml->io_fault, p + 0x14u, EM_STATUS_SCENE_FAULT_BAD_INDEX);
    const uint32_t n = u32_at(r->bytes + (p + 0x14u - r->address));
    if (n == 0)
        return 0;
    /* This is a store into the current memory, not another disc delivery.
     * Preserve a containing allocation (and its untouched guard bytes). */
    uint8_t *bss = (uint8_t *)em_module_loader_memory(ml, p + off, n);
    if (!bss) bss = region_for(ml, p + off, n);
    if (!bss)
        return fail(&ml->io_fault, p + off, EM_STATUS_SCENE_FAULT_BAD_INDEX);
    memset(bss, 0, n);
    return 0;
}

/* 001FFCD0 over the area views, the pack's D_0028A3C0 and D_00275304[0]. */
static int w_area(void *ctx, uint8_t user[24])
{
    EmModuleLoader *ml = ctx;
    const EmModuleLoaderViews *v = &ml->views;
    if (!v->d810700 || !v->d810701 || !v->d810703 || !v->d810704)
        return fail(&ml->io_fault, 0x001FFCD0u, EM_STATUS_SCENE_FAULT_NULL_WORKER);
    EmStatusSceneArea area;
    area.d810700 = *v->d810700;
    area.d810701 = *v->d810701;
    area.d810703 = *v->d810703;
    area.d810704 = *v->d810704;
    area.d275304 = ml->d275304;
    memcpy(area.d28A3C0, ml->d28A3C0, sizeof area.d28A3C0);
    int r = em_status_scene_area_001FFCD0(user, &ml->ld, &area, &ml->workers, &ml->fault);
    *v->d810701 = area.d810701;
    *v->d810703 = area.d810703;
    *v->d810704 = area.d810704;
    if (r == 0 && user[0] == 0x63 && ml->area_done &&
        ml->area_done(ml->area_done_ctx, area.d810700, area.d810704) < 0)
        return fail(&ml->io_fault, 0x001FFCD0u, EM_STATUS_SCENE_FAULT_WORKER_FAILED);
    return r;
}

/* ---- lifetime ---- */

EmModuleLoader *em_module_loader_open(const char *pack_path)
{
    if (!pack_path)
        return NULL;
    /* The pack as read-only bytes: only the sectors a load reads become
     * resident (em_file_map.h). */
    EmFileMap map;
    if (em_file_map_open(&map, pack_path) != 0)
        return NULL;
    EmModuleLoader *ml = calloc(1, sizeof *ml);
    const uint8_t *data = map.data;
    if (!ml || map.size < PACK_HEADER || memcmp(data, "EMML", 4) != 0 ||
        u32_at(data + 4) != PACK_VERSION) {
        em_file_map_close(&map);
        free(ml);
        return NULL;
    }
    size_t size = map.size;
    uint32_t count = u32_at(data + 8);
    if (count == 0 || count > (size - PACK_HEADER) / PACK_RANGE) {
        em_file_map_close(&map);
        free(ml);
        return NULL;
    }
    Range *ranges = calloc(count, sizeof *ranges);
    if (!ranges) {
        em_file_map_close(&map);
        free(ml);
        return NULL;
    }
    for (uint32_t i = 0; i < count; ++i) {
        const uint8_t *e = data + PACK_HEADER + i * PACK_RANGE;
        uint32_t lsn = u32_at(e), sectors = u32_at(e + 4), off = u32_at(e + 8);
        if (sectors == 0 || sectors > MAX_READ_SECTORS || off > size ||
            (size_t)sectors * SECTOR > size - off) {
            free(ranges);
            em_file_map_close(&map);
            free(ml);
            return NULL;
        }
        ranges[i] = (Range){lsn, sectors, data + off};
    }
    ml->pack_map = map;
    ml->pack = data;
    ml->pack_size = size;
    ml->ranges = ranges;
    ml->range_count = count;
    ml->d28A480[0] = u32_at(data + 0x10);
    ml->d28A480[1] = u32_at(data + 0x14);
    ml->d28A488[0] = u32_at(data + 0x18);
    ml->d28A488[1] = u32_at(data + 0x1C);
    ml->ld.d275C70 = u32_at(data + 0x20);
    ml->ld.d275C74 = u32_at(data + 0x24);
    ml->ld.d28A490[EM_STATUS_SCENE_SLOT_D_0028A5A0] = u32_at(data + 0x28);
    ml->ld.d28A490[EM_STATUS_SCENE_SLOT_D_0028A738] = u32_at(data + 0x2C);
    ml->ld.d28A490[EM_STATUS_SCENE_SLOT_D_0028A73C] = u32_at(data + 0x30);
    ml->ld.d28A490[EM_STATUS_SCENE_SLOT_D_0028A744] = u32_at(data + 0x34);
    ml->ld.d28A490[EM_STATUS_SCENE_SLOT_D_0028A748] = u32_at(data + 0x38);
    ml->d275304 = u32_at(data + 0x40);
    for (int i = 0; i < 5; ++i)
        ml->d264890[i] = (int32_t)u32_at(data + 0x48 + 4 * i);
    for (int i = 0; i < EM_STATUS_SCENE_AREA_FILES; ++i) {
        ml->d28A3C0[i][0] = u32_at(data + 0x60 + 8 * i);
        ml->d28A3C0[i][1] = u32_at(data + 0x64 + 8 * i);
    }
    ml->sdk = (EmModuleLoaderSdk){ml,         drive_ready, drive_read, drive_sync, drive_error,
                                  dma_channel, dma_wait,   dma_send,   NULL};
    ml->workers.ctx = ml;
    ml->workers.w_00200780 = w_read;
    ml->workers.w_00200730 = w_poll;
    ml->workers.w_00200830 = w_section;
    ml->workers.w_001FFCD0 = w_area;
    ml->workers.w_001FB370 = w_bank;
    ml->workers.w_00200890 = w_packet;
    ml->workers.w_002009E0 = w_overlay;
    /* 00200360 (the bank-set streamer, +8 == 2) is not translated: reaching
     * it faults. */
    return ml;
}

void em_module_loader_close(EmModuleLoader *ml)
{
    if (!ml)
        return;
    if (s_live == ml)
        s_live = NULL;
    for (int i = 0; i < MAX_REGIONS; ++i) {
        int shared = 0;
        for (int k = 0; k < i; ++k)
            if (ml->regions[k].bytes && ml->regions[k].base == ml->regions[i].base) shared = 1;
        if (ml->regions[i].bytes && !shared) free(ml->regions[i].base);
    }
    free(ml->ranges);
    em_file_map_close(&ml->pack_map);
    free(ml);
}

void em_module_loader_set_views(EmModuleLoader *ml, const EmModuleLoaderViews *views)
{
    if (!ml)
        return;
    if (views)
        ml->views = *views;
    else
        memset(&ml->views, 0, sizeof ml->views);
}

void em_module_loader_set_chain_hook(EmModuleLoader *ml, EmModuleLoaderChainHook hook, void *ctx)
{
    if (!ml)
        return;
    ml->chain_hook = hook;
    ml->chain_ctx = ctx;
}

void em_module_loader_set_area_chain_hook(EmModuleLoader *ml, EmModuleLoaderChainHook hook,
                                          void *ctx)
{
    if (!ml)
        return;
    ml->area_chain_hook = hook;
    ml->area_chain_ctx = ctx;
}

void em_module_loader_set_area_done_hook(EmModuleLoader *ml, EmModuleLoaderAreaDone hook, void *ctx)
{
    if (!ml)
        return;
    ml->area_done = hook;
    ml->area_done_ctx = ctx;
}

void em_module_loader_set_read_hook(EmModuleLoader *ml, EmModuleLoaderReadHook hook, void *ctx)
{
    if (!ml)
        return;
    ml->read_hook = hook;
    ml->read_ctx = ctx;
}

void em_module_loader_set_head_hook(EmModuleLoader *ml, EmModuleLoaderHeadHook hook, void *ctx)
{
    if (!ml)
        return;
    ml->head_hook = hook;
    ml->head_ctx = ctx;
}

void em_module_loader_set_bank_hook(EmModuleLoader *ml, EmModuleLoaderBankHook hook, void *ctx)
{
    if (!ml)
        return;
    ml->bank_hook = hook;
    ml->bank_ctx = ctx;
}

void em_module_loader_bank_bases(const EmModuleLoader *ml, int32_t out[5])
{
    for (int i = 0; i < 5; ++i)
        out[i] = ml ? ml->d264890[i] : 0;
}

void em_module_loader_set_trace(EmModuleLoader *ml, EmModuleLoaderTrace fn, void *ctx)
{
    if (!ml)
        return;
    ml->trace = fn;
    ml->trace_ctx = ctx;
}

int em_module_loader_set_drive(EmModuleLoader *ml, int mode)
{
    if (!ml || (mode != EM_MODULE_LOADER_DRIVE_HOST && mode != EM_MODULE_LOADER_DRIVE_MEASURED))
        return -1;
    ml->drive = mode;
    return 0;
}

int em_module_loader_set_drive_replay(EmModuleLoader *ml, EmModuleLoaderReplayRead *reads, uint32_t n,
                                      EmModuleLoaderReplayCounter counter, void *ctx)
{
    if (!ml || ml->drive != EM_MODULE_LOADER_DRIVE_MEASURED || (n && (!reads || !counter)))
        return -1;
    for (uint32_t i = 0; i < n; ++i)
        if (reads[i].busy > EM_MODULE_LOADER_REPLAY_BUSY_MAX ||
            (i && reads[i].counter < reads[i - 1].counter))
            return -1;
    ml->replay = reads;
    ml->replay_n = n;
    ml->replay_counter = counter;
    ml->replay_ctx = ctx;
    ml->replay_served = ml->replay_near = ml->replay_missed = 0;
    return 0;
}

void em_module_loader_drive_replay_stats(const EmModuleLoader *ml, uint32_t *served, uint32_t *near_,
                                         uint32_t *missed)
{
    if (served)
        *served = ml ? ml->replay_served : 0;
    if (near_)
        *near_ = ml ? ml->replay_near : 0;
    if (missed)
        *missed = ml ? ml->replay_missed : 0;
}

void em_module_loader_bind_live(EmModuleLoader *ml)
{
    s_live = ml;
    if (ml)
        s_orphan = (EmStatusSceneFault){0, EM_STATUS_SCENE_FAULT_NONE};
}

EmModuleLoader *em_module_loader_live(void)
{
    return s_live;
}

const void *em_module_loader_image(const EmModuleLoader *ml, size_t *size)
{
    if (size)
        *size = ml ? sizeof *ml : 0;
    return ml;
}

const EmTask *em_module_loader_record(const EmModuleLoader *ml)
{
    return ml ? ml->record : NULL;
}

int em_module_loader_orphaned(EmStatusSceneFault *out)
{
    if (s_orphan.code == EM_STATUS_SCENE_FAULT_NONE)
        return 0;
    if (out)
        *out = s_orphan;
    return 1;
}

const EmModuleLoaderSdk *em_module_loader_sdk(const EmModuleLoader *ml)
{
    return ml ? &ml->sdk : NULL;
}

/* ---- the task ---- */

int em_module_loader_request_001FF080(EmModuleLoader *ml, uint8_t state, uint8_t module)
{
    if (!ml || ml != s_live)
        return -1;
    EmTask *rec = em_task_register(EM_MODULE_LOADER_TASK_SLOT, em_module_loader_task_001FF0D0);
    if (!rec)
        return -1;
    /* em_task_register is 001AB740: state 1, +8..+0x17 cleared. */
    rec->user[0] = state;  /* D_0028A798 */
    rec->user[6] = module; /* D_0028A79E */
    ml->record = rec;
    return 0;
}

static uint8_t view_in(const uint8_t *view, uint8_t local)
{
    return view ? *view : local;
}

static uint8_t gate(const EmModuleLoader *ml)
{
    return ml->views.r_00282157 ? ml->views.r_00282157(ml->views.r_00282157_ctx) : ml->local_gate;
}

int em_module_loader_dispatch(EmModuleLoader *ml, EmTask *record)
{
    if (!ml)
        return -1;
    if (ml->fault.code != EM_STATUS_SCENE_FAULT_NONE ||
        ml->io_fault.code != EM_STATUS_SCENE_FAULT_NONE)
        return -1;
    if (!record)
        return fail(&ml->fault, 0x0028A790u, EM_STATUS_SCENE_FAULT_NULL_WORKER);
    ml->record = record;
    EmStatusSceneLoader *ld = &ml->ld;
    ld->d275BD8 = view_in(ml->views.d275BD8, ml->local_bd8);
    ld->d282157 = gate(ml);
    ld->d810CA4 = view_in(ml->views.d810CA4, ml->local_ca4);
    ld->d810CA6 = view_in(ml->views.d810CA6, ml->local_ca6);
    ld->spad3B90 = view_in(ml->views.spad3B90, ml->local_3B90);
    ++ml->dispatches;
    ml->in_dispatch = 1;
    int r = em_status_scene_loader_001FF0D0(&record->state, record->user, ld, &ml->workers,
                                            &ml->fault);
    ml->in_dispatch = 0;
    if (ml->views.d275BD8)
        *ml->views.d275BD8 = ld->d275BD8;
    else
        ml->local_bd8 = ld->d275BD8;
    return r;
}

void em_module_loader_task_001FF0D0(void)
{
    EmTask *rec = em_task_current();
    if (!s_live) {
        /* The slot runs but its loader was unbound or closed mid-load:
         * fail-stop (em_module_loader_orphaned), never a silent skip. */
        (void)fail(&s_orphan, 0x001FF0D0u, EM_STATUS_SCENE_FAULT_NULL_WORKER);
        return;
    }
    (void)em_module_loader_dispatch(s_live, rec);
}

void em_module_loader_field(EmModuleLoader *ml)
{
    if (ml)
        ++ml->field;
}

int em_module_loader_failed(const EmModuleLoader *ml, EmStatusSceneFault *out)
{
    if (!ml)
        return 1;
    const EmStatusSceneFault *f =
        ml->io_fault.code != EM_STATUS_SCENE_FAULT_NONE ? &ml->io_fault : &ml->fault;
    if (f->code == EM_STATUS_SCENE_FAULT_NONE)
        return 0;
    if (out)
        *out = *f;
    return 1;
}

void em_module_loader_counts(const EmModuleLoader *ml, uint32_t *dispatches, uint32_t *reads,
                             uint32_t *unmeasured)
{
    if (dispatches)
        *dispatches = ml ? ml->dispatches : 0;
    if (reads)
        *reads = ml ? ml->reads : 0;
    if (unmeasured)
        *unmeasured = ml ? ml->unmeasured : 0;
}

void em_module_loader_snapshot(const EmModuleLoader *ml, const EmTask *record,
                               uint8_t out[EM_MODULE_LOADER_SNAPSHOT_SIZE])
{
    memset(out, 0, EM_MODULE_LOADER_SNAPSHOT_SIZE);
    if (!ml)
        return;
    const EmTask *rec = record ? record : ml->record;
    const EmStatusSceneLoader *ld = &ml->ld;
    uint8_t *p = out;
    if (rec) {
        p[0] = rec->state;
        memcpy(p + 1, rec->user, 24);
    }
    p += 25;
    *p++ = ml->in_dispatch ? ld->d275BD8 : view_in(ml->views.d275BD8, ml->local_bd8);
    *p++ = ml->in_dispatch ? ld->d282157 : gate(ml);
    u32_put(p, ld->d275C70);
    u32_put(p + 4, ld->d275C74);
    p += 8;
    for (int i = 0; i < EM_STATUS_SCENE_RELOC_WORDS; ++i, p += 4)
        u32_put(p, ld->d28A490[i]);
    memcpy(p, ld->header, sizeof ld->header);
}

EmStatusSceneLoader *em_module_loader_state(EmModuleLoader *ml)
{
    return ml ? &ml->ld : NULL;
}

const uint8_t *em_module_loader_memory_rest(const EmModuleLoader *ml, uint32_t address, uint32_t *size)
{
    if (!ml || !size)
        return NULL;
    for (int i = 0; i < (int)ml->region_count; ++i) {
        const Region *r = &ml->regions[i];
        if (r->bytes && address >= r->address && address < (uint64_t)r->address + r->size) {
            *size = (uint32_t)(r->address + r->size - address);
            return r->bytes + (address - r->address);
        }
    }
    return NULL;
}

const uint8_t *em_module_loader_memory(const EmModuleLoader *ml, uint32_t address, uint32_t size)
{
    if (!ml)
        return NULL;
    if (address >= EM_STATUS_SCENE_D_00289BC0 &&
        (uint64_t)address + size <= (uint64_t)EM_STATUS_SCENE_D_00289BC0 + sizeof ml->ld.header)
        return ml->ld.header + (address - EM_STATUS_SCENE_D_00289BC0);
    for (int i = 0; i < (int)ml->region_count; ++i) {
        const Region *r = &ml->regions[i];
        if (r->bytes && address >= r->address &&
            (uint64_t)address + size <= (uint64_t)r->address + r->size)
            return r->bytes + (address - r->address);
    }
    return NULL;
}

uint8_t *em_module_loader_memory_mutable(EmModuleLoader *ml, uint32_t address, uint32_t size)
{
    return (uint8_t *)em_module_loader_memory(ml, address, size);
}
