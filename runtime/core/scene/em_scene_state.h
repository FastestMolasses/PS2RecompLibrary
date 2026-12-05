/*
 * Origin: extermination-port/src/game/em_scene_state.h @ aaa50ba1
 * Status: reference
 * Adapt:  The 'single storage for original bytes' pattern: every original byte the frame machine owns
 *         exists exactly once, named by its original address, at native widths, with accessors and a fault
 *         latch; other modules hold pointers, never copies. Every field here is this game's memory map:
 *         build your own from your game's frame machine and progress block. Keep the static assertions
 *         that pin named members to their original offsets inside a block that the save code reads or
 *         writes whole.
 * (PS2RecompLibrary copy: not compiled or tested here. #include paths are the port's
 *  ("game/...", "em_*.h"); map them to runtime/core/<service>/ and runtime/include/.
 *  See knowledge/recomp/architecture.md.)
 */
/* Canonical storage for the scene coordinator (WP-3, SCENE_COORDINATOR_DESIGN.md
 * section 3.2). Every original byte the coordinator cores read or write that
 * the coordinator OWNS exists exactly once, in EmSceneState. The static
 * instance lives in em_scene_bindings.c; every other module reaches it through
 * em_scene_state() and keeps no copy.
 *
 * Not in this struct, on purpose:
 * - The task bytes +8..+0x1F stay in EmTask.user (em_task.h), where original
 *   record offset +k is user[k - 8]. The cores receive that `user` pointer;
 *   em_scene_task_byte()/em_scene_task_u16() below name the offsets.
 * - D_0028A9A0 (transition substate, em_frame_transition()->substate) and
 *   D_00282157 (audio busy) are owned elsewhere and read through the
 *   r_0028A9A0/r_00282157 readers in em_scene_workers.h.
 *
 * Widths follow the original loads/stores (decomp C and splat .s): the request
 * block, area bytes, flags and scratchpad bytes are u8; D_00810E70/E74 are the
 * u16 button words (001AE7E0 reads E74 with lhu); D_00810E50 is u8 (lbu in
 * 001AE7E0); D_00810750 and spad 3B68 are s32 (001AE5E0/001AE6B0 add 1);
 * spad 3B84 is a u16 (001AE6B0, 001AFCF0 sh); spad 3B8A is the 16-bit walk
 * count (001AFD70 sh); spad 3258 and 31F4 are words (001AFCF0, 001AFCA0 sw).
 * Multi-byte values are native integers holding the original value; nothing
 * here is a binary overlay of PS2 memory.
 *
 * POD, stdint only, no dependency on any port subsystem.
 */
#ifndef EM_SCENE_STATE_H
#define EM_SCENE_STATE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ------------------------------------------------------------ request block */

/* D_008106B0..D_008106F7: the 0x48 bytes 001AFCF0 memsets (func_00121A28(
 * D_008106B0, 0, 0x48)). Index = original address - 0x008106B0. Only the
 * bytes the coordinator or its named writers use get a name; the rest are
 * still stored (and cleared) so the memset stays exact. */
#define EM_SCENE_REQ_BASE 0x008106B0u
#define EM_SCENE_REQ_SIZE 0x48u

typedef enum {
    /* Comments state only what the cited original code does with the byte;
     * writer sets are in the design, section 3.2. */
    EM_SCENE_REQ_B0 = 0x00, /* D_008106B0: nonzero -> 001AE7E0 returns 2 */
    EM_SCENE_REQ_B1 = 0x01, /* D_008106B1 */
    EM_SCENE_REQ_B3 = 0x03, /* D_008106B3: nonzero -> 001AE7E0 returns 0 before the 0x800/0x10 test */
    EM_SCENE_REQ_B5 = 0x05, /* D_008106B5: 001AD010 copies it to D_00810700 */
    EM_SCENE_REQ_B6 = 0x06, /* D_008106B6: 001AD010: 0xFF -> D_00810701 = D_00810730[B5] & 0x7F */
    EM_SCENE_REQ_B7 = 0x07, /* D_008106B7: 001AD010 copies it to D_00810702 */
    EM_SCENE_REQ_B8 = 0x08, /* D_008106B8: 001AE7E0 -> 0; 001AD010 arm B8 == 2 */
    EM_SCENE_REQ_B9 = 0x09, /* D_008106B9: 001AE7E0 -> 0; 0x1AE040 state 1 -> 001AD140 */
    EM_SCENE_REQ_C4 = 0x14, /* D_008106C4: 0x1AE040 writes 2 (r==1), 1 (r==2), 0 (states 2, 5) */
    EM_SCENE_REQ_C5 = 0x15, /* D_008106C5: nonzero -> 001AE7E0 returns 2 */
    EM_SCENE_REQ_C6 = 0x16, /* D_008106C6 */
    EM_SCENE_REQ_C7 = 0x17, /* D_008106C7 */
    EM_SCENE_REQ_C8 = 0x18, /* D_008106C8..CB: the area flag word (lw/sw), written by
                             * 001B0250 from the spawn record +0x1C (S12a), returned
                             * by 001B0070; 001C1EA0 selects the weather effect by it */
    EM_SCENE_REQ_CE = 0x1E, /* D_008106CE: nonzero -> 001AE7E0 returns 3; state 6 tests == 2 */
    EM_SCENE_REQ_CF = 0x1F, /* D_008106CF: argument of 001FF030/001FEFE0 in 0x1AE040 state 6 */
    EM_SCENE_REQ_D5 = 0x25, /* D_008106D5 */
    EM_SCENE_REQ_EF = 0x3F, /* D_008106EF: 0x1AE040 state 3 writes 0x46 */
    EM_SCENE_REQ_F3 = 0x43, /* D_008106F3 */
    EM_SCENE_REQ_F5 = 0x45  /* D_008106F5 */
} EmSceneReqByte;

/* ------------------------------------------------------- game progress (D2)
 *
 * Lead decision D2 (SCENE_COORDINATOR_DESIGN.md 10.3): the 0x640-byte block
 * D_00810700..D_00810D3F that 001AF2C0 resets (func_00121A28(D_00810700, 0,
 * 0x640), src/func_001AF2C0.c) has ONE canonical owner, the EmProgress region
 * below, addressed by original address. A port mirror of one of these bytes
 * becomes an accessor over this region in the step that first touches it; no
 * step adds a second copy.
 *
 * Since save2 round 2 the WHOLE block is canonical: every byte of it has
 * this one storage, so LOAD GAME's read 00228B60 can store all 0x640 bytes
 * and a save's Write can read them. The owners that had their own storage
 * were moved onto it: the area bytes D_00810700..702, D_00810730[] and the
 * counter D_00810750 (named members of EmSceneState over the block),
 * D_00810811 (was g.opening_complete), D_00810858 / D_0081085C (were
 * g.status.health / infection), D_00810C61 / C62 / CB4 / D3C (em_weapon's
 * bytes, which em_weapon now keeps here). The census that found them:
 * every original address of the block named in src/ that was outside the
 * migrated ranges below; the remaining ones are per-call copies (a
 * binding's view of one call) or later areas' translations over their own
 * test images, which keep no storage. A new owner of one of these bytes
 * reaches it here (em_scene_progress_at or a named member); no step adds a
 * second copy.
 *
 * The ranges migrated before the whole block was (step that migrated them;
 * original readers and writers), kept as the record of their owners:
 *   D_00810703..D_00810704
 *                        H7    the area streamer 001FFCD0's latches: state 3
 *                              stores the area whose header is in
 *                              (D_00810700), state 7 the nested room
 *                              (D_00810701) or 0; only 001FFCD0 reads them
 *                              (through the module loader's views); no port
 *                              mirror existed.
 *   D_00810706           GLUE  0015CF90's copy of the player's +0x235 (the
 *                              low-health byte; every player stage,
 *                              em_glue_0015CF90); 001B07C0 reads it, masks
 *                              it with 1, stores it back and copies it to
 *                              +0x235; 001AF2C0 clears it. Before GLUE the
 *                              port kept no copy (001B07C0 read g.pd_low).
 *   D_00810707           HK    0015CF90's copy of the player's infected
 *                              latch +0x234 (every player stage;
 *                              em_player_0015BCF0), 0021C270 (=1) and
 *                              0021E830 (=2) through the stage globals'
 *                              and EmPlayerMajor2Scene's pointer; read
 *                              by 001B07C0 into +0x234. Before HK the
 *                              port kept no copy (001B07C0 read the live
 *                              +0x234, g.pd_infected).
 *   D_0081070A           DAMAGE  the byte 001A8660 reads to pick its
 *                              knock-back table (0: D_0024A740, else
 *                              D_0024A780; 0x1A877C). 001AF2C0's memset
 *                              clears it; no first-level code writes it
 *                              (0 in every DAMAGE capture's globals); no
 *                              port mirror existed (em_enemy names it
 *                              unbound).
 *   D_00810710..D_0081072F
 *                        A01   terminal owner 00159B90 copies the player's
 *                              position/rotation quadwords here through
 *                              00102948 before its message sound. Existing
 *                              001AF2C0 clears them; no new mirror or reset.
 *                              Save serialization/load-game remain unbound.
 *   D_00810758           L22   event 0 (D_00810758[0]): Roger 008237E0's
 *                              001BA1C0(Roger, 0) in its lifecycle 0 (0xFF
 *                              keeps him out), set to 1 by the encounter
 *                              script 0x8283D0's op06 sub 0; no port mirror.
 *   D_00810759..D_0081075A
 *                        A01   event 1: 825590 stores 0xFF when the first-visit
 *                              NPC script ends; event 2: 825350 / 825740 read
 *                              it during setup. Original 001AF2C0 clears both;
 *                              no live persistent port mirror existed.
 *   D_0081075B           A00   event 3: door 00825170 stores 1 after its
 *                              first locked script and 0xFF at entry 5.
 *                              The same owner reads it before its script
 *                              and door-open branches. Cleared by 001AF2C0;
 *                              borrowed by the overlay, never seeded on load.
 *   D_0081075C           A00   event 4: terminal script 0x8299E0 writes
 *                              0xFF through 001BA080 op06 sub 1, slot 4.
 *                              The generic script owner writes the canonical
 *                              event array; 001AF2C0 clears it.
 *   D_0081075D           A01   event 5: placement 40 has type 7, so 001C4FA0
 *                              reads this byte during 001C50B0 setup. The
 *                              effects room-light reader uses a per-call view.
 *                              Cleared by 001AF2C0; not seeded on area load.
 *   D_0081075E..D_0081075F
 *                        EXIT  events 6 and 7 (D_00810758[6], [7]): the
 *                              conditions 2 / 3 of AREA01 sub 0's deferred
 *                              groups 0x828A00 / 0x829220 (001B6660 at the
 *                              level exit's arrival, route beat 15) and
 *                              001F68B0's room-light latch for keys 0x0001 /
 *                              0x0100 read them; only 001AF2C0 writes them in
 *                              the first level (0 in every route capture); no
 *                              port mirror existed.
 *   D_00810760           A01   event 8: both placed bridge halves read it
 *                              during setup; 826200 reads it each idle tick,
 *                              and 826440 queries it through 001BA1C0(8).
 *                              Cleared by 001AF2C0; no port mirror existed.
 *   D_00810766           A01   event 0x0E: 001C02E0 stores 0xFF when
 *                              D_00810845 bit 5 bypasses its mechanism.
 *                              No port mirror; cleared by 001AF2C0.
 *   D_00810767           A01   event 0x0F: placed owner 45 (8267C0) reads
 *                              it through 001BA1C0(self, 15) in state 1.
 *                              No port mirror; cleared by 001AF2C0. The
 *                              existing script event owner retains writes.
 *   D_00810771           L29   event 0x19 (D_00810758[0x19]): 0015C160 draws
 *                              no shadow while it is 1 (src/func_0015C160.c;
 *                              the post-step w_0015C160 reads it); no port
 *                              writer (0 in every route capture).
 *   D_00810788           S10b  001B65C0 prime-pass mode (tested == 0xFF),
 *                              001B6660 case 6 via D_00810700[0x88]; no port
 *                              mirror existed.
 *   D_0081078B           L13   event 0x33 (D_00810758[0x33]): the walking
 *                              camera's 00191210 (area 0x10 room 0) keeps
 *                              its eye clamp while it is not 0xFF; no port
 *                              mirror, no AREA11 writer.
 *   D_0081078F           L22   event 0x37: 001B81D0 (the scripted player
 *                              face attach) takes resource row 0x18 when it
 *                              is 1; no port writer (0 on the route).
 *   D_00810791           L22   event 0x39: the opening script 0x828FC0's
 *                              op06 sub 0 (1) and its op07 sub 5 (0xFF)
 *                              (em_opening_runtime.c), read by Roger
 *                              008237E0 (1 suppresses him); migrated from
 *                              g.opening_event_39.
 *   D_00810792           HK    event 0x3A (D_00810758[0x3A]): the truck
 *                              trigger 008251E0 stores 1 when its camera
 *                              script ends, the truck 00823FF0 stores 0xFF
 *                              after the fall; both read it (00823FF0 and
 *                              008251E0 are em_truck_original, not bound:
 *                              WP-12 hands it this byte). No port mirror.
 *   D_00810793           HK    event 0x3B (D_00810758[0x3B]): read by the
 *                              director 008253F0 (001BA1C0 in its state 0)
 *                              and Roger 008237E0; written by the area
 *                              script's op 6 (001BA080 sub 0/1 = 1 /
 *                              0xFF). Not bound (WP-9/WP-10); no port
 *                              mirror (EmRogerStory.alternate is the
 *                              unbound Roger translation's value view).
 *   D_00810794           S12a  event 0x3C (D_00810758[0x3C]), read by the
 *                              record-13 manager 008257A0 through 001BA1C0;
 *                              no port mirror, no port writer.
 *   D_008107D8           L22   counter 0 (D_008107D8[0]): Roger's story
 *                              progress (bit 0 after the encounter,
 *                              0x823AB0; bit 0x80 starts his departure),
 *                              also written by 001B82D0 sub 6; no port
 *                              mirror.
 *   D_008107D9           A01   counter 1: the placed exit door / NPC story
 *                              gate. 823580 stores 0x80 on the first locked
 *                              interaction; 825590 stores 0x81 when its script
 *                              ends. Cleared by 001AF2C0; no port mirror.
 *   D_008107DA           A00   counter 2: arrival script 0x828D60 writes 1
 *                              at record 0x828EE0. Shaft-door script 0x8284E0
 *                              waits for 1, then writes 2 at 0x8286A0.
 *                              Existing 001BA080 op06 sub 4 reads it and
 *                              sub 3 writes it through the canonical counter
 *                              array. Cleared only by 001AF2C0's reset.
 *   D_008107DB           A00   counter 3: door 00825170 stores 0xFF when
 *                              entry 5's 001BBE40 accepts the opening.
 *                              Cleared by 001AF2C0; no separate door flag.
 *   D_008107DC           A00   counter 4: terminal 00825480 sets bit 0;
 *                              ferry 00825600 reads bits 0/1. Ferry scripts
 *                              0x829BE0 / 0x82A0E0 write 2 / 0 through
 *                              001BA080 op06 sub 3, slot 4. Cleared by
 *                              001AF2C0; survives area reloads.
 *   D_008107E0           A01   counter 8: 826200 reads it while idle with
 *                              event 8 != 0xFF; 826440 writes 1 / 0xFF and
 *                              reads 2 / 0xE0 in its conditional sequence.
 *                              Cleared by 001AF2C0; no port mirror existed.
 *   D_00810808           A11FIX counter 0x30 (D_008107D8[0x30]): the flag-0x30
 *                              manager 00823CE0 stores 0xFF at its script's
 *                              end (a return visit; em_flag30_manager_tick);
 *                              no port mirror, no first-level writer.
 *   D_0081080F           A01   counter 0x37: 00128B80's reaction gate, read
 *                              by all six placed class-2 state-1 actors.
 *                              Original 001AF2C0 clears it; no persistent
 *                              native flag owner existed. The original
 *                              later-area writers are not arrival inputs.
 *   D_00810814           A11FIX counter 0x3C (D_008107D8[0x3C]): the record-13
 *                              manager 008257A0 stores 1 at its script's
 *                              end (a return visit); no port mirror.
 *   D_00810813           HK    counter 0x3B (D_008107D8[0x3B]), the
 *                              director's beat step: 008253F0's beat
 *                              completions store 0x10/0x20/0xFF (live
 *                              today through the legacy director stand-in
 *                              em_director.c until WP-10 binds
 *                              em_director_original), Roger 008237E0
 *                              stores 0x11 (0x823A04) and the area
 *                              script writes it (op 6, 001BA080 sub
 *                              3/5/6; 001B82D0 sub 6); migrated from g.cine_step
 *                              (whose per-area-build reset had no
 *                              original writer: only 001AF2C0's memset
 *                              clears it).
 *   D_00810803           L13   counter 0x2B (D_008107D8[0x2B]): the walking
 *                              camera's 00195130 area-0 arm gate; no port
 *                              mirror, no AREA11 writer.
 *   D_0081083A           WP-4  the AREA11 elevator's floor byte: 00827B10
 *                              state 0 reads it (190/230 heights), its
 *                              completion toggles it when powered; no
 *                              port mirror existed (EmElevator.lower is
 *                              the owner's view, loaded and stored around
 *                              each owner callback).
 *   D_0081083C           L01   the player's grab-slot bits: 0012E0B0 claims a
 *                              free bit (0..3 behind the player, 4..7 in
 *                              front), 0012E070 releases one; read by
 *                              0021C440 on every player stage (nonzero
 *                              enters the +4 = 2 +5 = 0xB reaction), by
 *                              0021F330 and by 00182BF0. No port mirror and
 *                              no port writer (the latching enemies'
 *                              0012E0B0 / 0012E070 are not ported, and no
 *                              AREA11 owner calls them: 0 in every route
 *                              capture); the player stage's worker view
 *                              loads it before every stage
 *                              (em_player_stage_live.c).
 *   D_00810841           A00   area-0 lock flags. Original 001581A0 and
 *                              00158810 read/write the actor's +2E bit;
 *                              001BB860 / 001BC350 read the same byte.
 *                              Borrowed by their existing byte views;
 *                              cleared by 001AF2C0, never on area reload.
 *   D_00810842, D_00810845
 *                        A01   D_00810841[1] door-lock flags and [4] bit 5
 *                              read by 001C02E0. No port mirrors; both
 *                              cleared by 001AF2C0's progress memset.
 *                              001BC350 reads the current area's byte;
 *                              001582E0 writes [1] bit 1. Later-area
 *                              writers of [4] remain unbound.
 *   D_0081084C           WP-4  D_00810841[0x0B], AREA11's power byte:
 *                              001580C0 sets bit (1 << panel +0x2E) = 0x80,
 *                              00159210 state 0 and 00827B10 test it;
 *                              migrated from g.terminal_powered. Other
 *                              unmigrated D_00810841 bytes stay reserved.
 *   D_00810860..D_00810B3F
 *                        S10b  per-area taken bits, u32[8] per area
 *                              (001B11E0 test, 001B1190 set, 001B64F0 clear);
 *                              migrated from em_pickup's taken[] mirror.
 *   D_00810B40..D_00810B5F
 *                        S10b  first-visit bits (001B65C0); no port mirror.
 *   D_00810CA4..D_00810CA7
 *                        S10b  equipment bytes read by 0015C310 (player
 *                              attachment spawn): CA4/CA6 migrated from
 *                              em_pickup's primary/secondary mirror; CA5/CA7
 *                              had no port storage.
 *   D_00810C60, D_00810C63..D_00810CA3, D_00810CA8..D_00810CB3,
 *   D_00810CB6..D_00810D1F
 *                        WP-6  the item block 001C40B0 and 001C4720/4760 write
 *                              (the equipment status C60, the pack count C63,
 *                              the item counts D_00810C64[t], the meters
 *                              CA8..CB0, the battery charge CB2 (s16) and
 *                              capacity CB7, the map bytes D_00810CB8[t] and
 *                              key bytes D_00810CC3[t], which overlap the
 *                              counts exactly as in the original); migrated
 *                              from em_pickup's separate count/map/key/meter
 *                              mirrors. HK moved the last key-byte mirror
 *                              (g.opening_key_item_zero, the opening's
 *                              001C4760(0, 1)) here: 001C4760 has one
 *                              translation, em_director_original_001C4760,
 *                              bound over this region by
 *                              em_director_original_001C4760_scene. D_00810CB6 is
 *                              read by 0015BA50's busy test through the
 *                              stage scene's pointer. D_00810C61 (the fire mode), D_00810C62
 *                              (the loaded magazine) and D_00810CB4 (the
 *                              reserve) stay em_weapon's (w.fire_mode, w.mag,
 *                              w.reserve) and are reserved here.
 *   D_00810D38..D_00810D3B
 *                        WP-5  the current-BGM word (sw/lw): 001ADF00 and
 *                              001AD740 store 0, 001FB0B0 stores its cue
 *                              (no AREA11 or boot caller: only other areas'
 *                              overlays jal it), 001FAE70 and 001FAFD0 read
 *                              it. No port mirror existed.
 */
#define EM_SCENE_PROGRESS_BASE 0x00810700u
#define EM_SCENE_PROGRESS_SIZE 0x640u

typedef struct {
    uint8_t bytes[EM_SCENE_PROGRESS_SIZE]; /* index = original address - 0x00810700 */
} EmProgress;

/* 1 when every byte of [address, address + size) is in the block (since
 * save2 round 2 every byte of it is canonical: see above). */
static inline int em_scene_progress_canonical(uint32_t address, uint32_t size)
{
    return size != 0 && address >= EM_SCENE_PROGRESS_BASE &&
           (uint64_t)address + size <= (uint64_t)EM_SCENE_PROGRESS_BASE + EM_SCENE_PROGRESS_SIZE;
}

/* ------------------------------------------------------------------ faults */

typedef enum {
    EM_SCENE_FAULT_NONE = 0,
    EM_SCENE_FAULT_NULL_WORKER = 1,   /* a reached worker/reader is NULL */
    EM_SCENE_FAULT_WORKER_FAILED = 2, /* a worker returned a negative value */
    EM_SCENE_FAULT_BAD_RESULT = 3,    /* a worker result outside the original range */
    EM_SCENE_FAULT_BAD_INDEX = 4,     /* an original index outside the owned storage */
    EM_SCENE_FAULT_FREED_NEXT = 5     /* 001AFD70 walk reached a freed next node (S4) */
} EmSceneFaultCode;

/* Latched fail-stop record: `address` is the original function (or data)
 * address the fault is attributed to. The first fault wins; afterwards the
 * task does nothing (design section 3.1 "Return convention"). */
typedef struct {
    uint32_t address;
    int32_t code; /* EmSceneFaultCode */
} EmSceneFault;

/* -------------------------------------------------------------- the state */

typedef struct {
    /* Request block D_008106B0..F7 (see EmSceneReqByte). */
    uint8_t req[EM_SCENE_REQ_SIZE];

    /* The area bytes D_00810700..702, D_00810730[] and the frame counter
     * D_00810750 are named views of the progress block below (one storage). */

    /* Frame counter incremented by 001AE6B0 (D_00810750 is the other). */
    int32_t spad3B68;

    /* Scratchpad 0x70003Bxx / 0x700032xx / 0x700031xx. */
    uint16_t spad3B84; /* incremented by 001AE6B0 while 3B92 != 0 */
    uint16_t spad3B8A; /* 001AFD70 visited-node count */
    uint8_t spad3B8C;
    uint8_t spad3B8D;  /* world-frame selector: 0 = 001AE5E0, else 001AE6B0 */
    uint8_t spad3B8E;
    uint8_t spad3B8F;
    uint8_t spad3B90;  /* 001ACEC0 writes 2 every tick */
    uint8_t spad3B91;  /* 001AE6B0: 1 -> 2 when D_0028A9A0 == 0 and E74 & 0x900 */
    uint8_t spad3B92;  /* gates the 3B84 increment in 001AE6B0 */
    uint8_t spad3B93;  /* 001AD010 routes to +9=3 when nonzero */
    uint32_t spad3258; /* cleared by 001AFCF0 */
    uint32_t spad31F4; /* cleared by 001AFCA0 */
    /* 0x700031E4, raw bits: the heading 00177510 stores (the ledge frame,
     * wrap(3pi/2 + atan2(-n.z, n.x))) and 00175CF0's slope branch stores
     * (wrap(pi/2 + atan2(-n.z, n.x))); no other routine writes it. Its one
     * storage: 0016AE40 +6 0x14 phase 0 reads whatever the last writer left. */
    uint32_t spad31E4;

    /* Flags. */
    uint8_t d275BD8; /* 001ADF50/001AD4E0 set 1 and wait for 0; 0x1AE040 states 1, 6 test it */
    uint8_t d275BDC; /* set to 1 by 001ADF00 */
    uint8_t d275BE0; /* 001ACEC0 +8=0 branch; set to 1 by 0x1AE040 state 2 r==2 */
    uint8_t d8101E4; /* 0x1AE040 state 4's store (0x1AE0BC): the frame core's view of
                      * the camera block's +0x04, stored to its one storage
                      * (g.cam.top_mode) at the next worker boundary, 0018D7B0
                      * (em_scene_bindings.c); every reader reads g.cam.top_mode */

    /* Input in the ORIGINAL layout (step C, 001B57E0): the original halfword
     * values, not a remapped native mask. Design 3.2 pad map: START 0x800,
     * TRIANGLE 0x10, SELECT 0x100, CROSS 0x40. */
    uint16_t d810E74; /* pressed edge word */
    uint16_t d810E70; /* held word */
    uint8_t d810E50;  /* 001AE7E0: != 4 returns 1 (same arm as E74 & 0x100) */

    EmSceneFault fault;

    /* D_00810700..D_00810D3F (D2), the one storage of the whole block
     * (save2 round 2). `progress.bytes` addresses it by original address
     * (the accessors below); the named members are the same bytes, for
     * the owners that use a field: each sits at its original offset
     * (checked below) and holds the original's little-endian value. */
    union {
        EmProgress progress;
        struct {
            /* D_00810700/701/702 (written by 001AD010 and 001AD360) */
            uint8_t d810700, d810701, d810702;
            uint8_t progress_703[0x730 - 0x703];
            /* D_00810730[0x20] (0x00810730..0x0081074F) */
            uint8_t d810730[0x20];
            /* the frame counter incremented by 001AE5E0 / 001AE6B0 (sw) */
            int32_t d810750;
            uint8_t progress_754[0x811 - 0x754];
            /* the opening-complete byte (event flag 0xB9): the AREA11
             * opening controller's completion slice stores 0xFF */
            uint8_t d810811;
            uint8_t progress_812[0x858 - 0x812];
            /* health and infection (floats): 0015CF90 copies the player's
             * +0x220 / +0x228 here, 001B07C0 copies them back (the port
             * holds +0x220 / +0x228 in these same words: em_player.c) */
            float d810858, d81085C;
            uint8_t progress_860[0xC61 - 0x860];
            /* em_weapon's bytes: the fire mode, the magazine */
            uint8_t d810C61, d810C62;
            uint8_t progress_C63[0xCB4 - 0xC63];
            /* em_weapon's reserve (the halfword total) */
            int16_t d810CB4;
            uint8_t progress_CB6[0xD3C - 0xCB6];
            /* em_weapon's gun light switch (0017A970's) */
            uint8_t d810D3C;
            uint8_t progress_D3D[0xD40 - 0xD3D];
        };
    };

    /* Scratchpad 0x70003B40..0x70003B5C: 001B07C0 copies the placed player's
     * +0xB0..+0xCC here (S12a). Read later by the door cut 0018CBD0 (3B50). */
    float spad3B40[8];

    /* D_00810040..00810113: the memory-card screen's record (00225AC0; its
     * card I/O is em_memcard's). The 00225A00 owner resets all 0xD4 bytes
     * before request 6 opens BATTERY, the options screen's load row through
     * 001AF6F0. Lifetime is the scene coordinator's, across room loads; the
     * separate status-page task starts at 00810130. */
    uint8_t d810040[0xD4];

    /* D_00810118..D_00810127: the settings (docs/OPTIONS.md): +0 the button
     * type, +1 vibration, +3 the default prompt's choice, +4 the sound
     * mode, +8 / +0xA the screen offset kept at the last confirm. 001AB430
     * sets them at the boot (em_scene_settings_001AB430); the options
     * screen writes them; 001AF1C0 / 001AF2C0 copy them into the progress
     * block (0x810708, 709, 70C, 754, 756) and 001AF150 back. Readers: the
     * rumble 001B61C0 (+1), the sound commit 001FB100 (+4). */
    uint8_t d810118[0x10];

    /* 0x70003B74..0x70003B83: the eight button masks (001AF470 by the
     * type); every reader of the pad assignment reads them here. */
    uint16_t spad3B74[8];

    /* 0x70003B94 / 0x70003B96: the screen offset (001AB370 zeroes them;
     * the options' screen position moves them; the main loop's 001AB4E0
     * passes them to the display environments). */
    int16_t spad3B94, spad3B96;
} EmSceneState;

/* The named members of the progress block sit at their original offsets. */
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "the progress block's named members hold the EE's little-endian values"
#endif
#define EM_SCENE_PROGRESS_AT(member, address) \
    _Static_assert(offsetof(EmSceneState, member) - offsetof(EmSceneState, progress) == \
                       (address) - EM_SCENE_PROGRESS_BASE, #member " is not at " #address)
EM_SCENE_PROGRESS_AT(d810700, 0x00810700u);
EM_SCENE_PROGRESS_AT(d810701, 0x00810701u);
EM_SCENE_PROGRESS_AT(d810702, 0x00810702u);
EM_SCENE_PROGRESS_AT(d810730, 0x00810730u);
EM_SCENE_PROGRESS_AT(d810750, 0x00810750u);
EM_SCENE_PROGRESS_AT(d810811, 0x00810811u);
EM_SCENE_PROGRESS_AT(d810858, 0x00810858u);
EM_SCENE_PROGRESS_AT(d81085C, 0x0081085Cu);
EM_SCENE_PROGRESS_AT(d810C61, 0x00810C61u);
EM_SCENE_PROGRESS_AT(d810C62, 0x00810C62u);
EM_SCENE_PROGRESS_AT(d810CB4, 0x00810CB4u);
EM_SCENE_PROGRESS_AT(d810D3C, 0x00810D3Cu);
_Static_assert(sizeof(EmProgress) == EM_SCENE_PROGRESS_SIZE, "EmProgress is not the 0x640-byte block");
#undef EM_SCENE_PROGRESS_AT

/* ---------------------------------------------------------------- accessors */

static inline uint8_t em_scene_req_get(const EmSceneState *s, EmSceneReqByte b)
{
    return s->req[b];
}

static inline void em_scene_req_set(EmSceneState *s, EmSceneReqByte b, uint8_t value)
{
    s->req[b] = value;
}

/* The request block's little-endian word at index `b` (b..b+3; lw/sw in the
 * original), e.g. EM_SCENE_REQ_C8. */
static inline uint32_t em_scene_req_u32(const EmSceneState *s, EmSceneReqByte b)
{
    return (uint32_t)s->req[b] | (uint32_t)s->req[b + 1] << 8 | (uint32_t)s->req[b + 2] << 16 |
           (uint32_t)s->req[b + 3] << 24;
}

static inline void em_scene_req_set_u32(EmSceneState *s, EmSceneReqByte b, uint32_t value)
{
    for (int i = 0; i < 4; ++i)
        s->req[b + i] = (uint8_t)(value >> (8 * i));
}

/* Byte of the request block by ORIGINAL address; NULL outside
 * D_008106B0..D_008106F7 (the caller faults with EM_SCENE_FAULT_BAD_INDEX). */
static inline uint8_t *em_scene_req_at(EmSceneState *s, uint32_t original_address)
{
    if (original_address < EM_SCENE_REQ_BASE ||
        original_address >= EM_SCENE_REQ_BASE + EM_SCENE_REQ_SIZE)
        return NULL;
    return &s->req[original_address - EM_SCENE_REQ_BASE];
}

/* D_00810730[index]. 001AD010 indexes it with B5 and 001AD360 with
 * D_00810700; an index >= 0x20 would address D_00810750.. in the original,
 * which this storage does not alias: NULL, and the caller faults. */
static inline uint8_t *em_scene_d810730_at(EmSceneState *s, unsigned index)
{
    return index < sizeof s->d810730 ? &s->d810730[index] : NULL;
}

/* Latch a fault (first one wins). Always returns -1 so a core can
 * `return em_scene_fault(...)`. */
static inline int em_scene_fault(EmSceneState *s, uint32_t address, EmSceneFaultCode code)
{
    if (s->fault.code == EM_SCENE_FAULT_NONE) {
        s->fault.address = address;
        s->fault.code = (int32_t)code;
    }
    return -1;
}

static inline int em_scene_faulted(const EmSceneState *s)
{
    return s->fault.code != EM_SCENE_FAULT_NONE;
}

/* -------------------------------------------------- progress accessors (D2) */

/* The `size` canonical bytes at ORIGINAL address `address`, or NULL when any
 * of them is reserved (see EmProgress). Multi-byte values keep the EE
 * little-endian byte order. */
static inline uint8_t *em_scene_progress_at(EmSceneState *s, uint32_t address, uint32_t size)
{
    if (!s || !em_scene_progress_canonical(address, size))
        return NULL;
    return &s->progress.bytes[address - EM_SCENE_PROGRESS_BASE];
}

/* The byte view D_00810758..D_00810B5F the state-0 spawners read and write
 * (em_actor_roster.h EmActorRosterProgress has exactly this layout). Of it,
 * only D_00810788 and D_00810860..D_00810B5F are canonical: a caller must
 * refuse any roster record whose 001B6660 condition reads another byte (ids
 * 2..6 read D_00810758[i], D_008107D8[i] or D_00810778). */
#define EM_SCENE_PROGRESS_SPAWN_VIEW 0x00810758u
#define EM_SCENE_PROGRESS_SPAWN_VIEW_END 0x00810B60u
static inline uint8_t *em_scene_progress_spawn_view(EmSceneState *s)
{
    return &s->progress.bytes[EM_SCENE_PROGRESS_SPAWN_VIEW - EM_SCENE_PROGRESS_BASE];
}

/* 001AF2C0's stores into the progress block (src/func_001AF2C0.c; the
 * whole block is checked against the executed original by
 * tools/test_continue_reset_reference.py): the 0x640-byte memset, the five
 * settings copies (D_00810708 = +0, 709 = +1, 70C = +4, 754 = +8, 756 =
 * +0xA of D_00810118), D_00810703..705 = 0xFF, health D_00810858 = 100.0,
 * D_0081085C = 0, D_00810D20..D23 = 1, CA4 = 0xFF, CA5 = 5, CA6 = 0, CA7 = 7,
 * the fire mode C61 = 0, the magazine C62 = 30, the reserve CB4 = 60, the
 * light D3C = 0 (the 001C40B0(0x10, 2) call's C62 / CB4 stores are
 * overwritten by these; its count stores, and the item stores C60, C64,
 * C69, C6B, C7B, CB2, CB7, are em_pickup_reset's). The memset clears the
 * area bytes, D_00810730[] and the counter D_00810750 too, as the
 * original's does (001AD360 writes the area bytes after it). Its
 * 001AF470(D_00810708) call follows (em_scene_settings_001AF470), then the
 * rest of 001AF2C0. */
static inline void em_scene_progress_reset_001AF2C0(EmSceneState *s)
{
    for (size_t i = 0; i < EM_SCENE_PROGRESS_SIZE; ++i)
        s->progress.bytes[i] = 0;
    s->progress.bytes[0x00810708u - EM_SCENE_PROGRESS_BASE] = s->d810118[0];
    s->progress.bytes[0x00810709u - EM_SCENE_PROGRESS_BASE] = s->d810118[1];
    s->progress.bytes[0x0081070Cu - EM_SCENE_PROGRESS_BASE] = s->d810118[4];
    for (unsigned i = 0; i < 4; ++i)
        s->progress.bytes[0x00810754u - EM_SCENE_PROGRESS_BASE + i] = s->d810118[8 + i];
    for (unsigned i = 0; i < 3; ++i)
        s->progress.bytes[0x00810703u - EM_SCENE_PROGRESS_BASE + i] = 0xFF;
    s->d810858 = 100.0f;
    s->d81085C = 0.0f;
    for (unsigned i = 0; i < 4; ++i)
        s->progress.bytes[0x00810D20u - EM_SCENE_PROGRESS_BASE + i] = 1;
    s->progress.bytes[0x00810CA4u - EM_SCENE_PROGRESS_BASE] = 0xFF;
    s->progress.bytes[0x00810CA5u - EM_SCENE_PROGRESS_BASE] = 5;
    s->progress.bytes[0x00810CA6u - EM_SCENE_PROGRESS_BASE] = 0;
    s->progress.bytes[0x00810CA7u - EM_SCENE_PROGRESS_BASE] = 7;
    s->d810C61 = 0;
    s->d810C62 = 30;
    s->d810CB4 = 60;
    s->d810D3C = 0;
}

/* 001AB430's settings stores at the boot: the 0xC-byte memset of
 * D_00810118, then +0 = 0, +1 = 1 (vibration on), +4 = 0 (stereo). */
static inline void em_scene_settings_001AB430(EmSceneState *s)
{
    for (unsigned i = 0; i < 0xC; ++i)
        s->d810118[i] = 0;
    s->d810118[0] = 0;
    s->d810118[1] = 1;
    s->d810118[4] = 0;
}

/* ----------------------------------------------------------- task bytes */

/* Original task-record offsets used by the coordinator (record at
 * *(void **)0x70003B6C). They live in EmTask.user; offset +k is user[k-8]. */
enum {
    EM_SCENE_TASK_08 = 0x08, /* 001ACEC0 state */
    EM_SCENE_TASK_09 = 0x09, /* 001AD250 state */
    EM_SCENE_TASK_0A = 0x0A, /* 001ADF50/001AD360/001AD4E0 step */
    EM_SCENE_TASK_0B = 0x0B, /* 0x1AE040 state 0..6 */
    EM_SCENE_TASK_0C = 0x0C, /* 0x1AE040 sub-step */
    EM_SCENE_TASK_0D = 0x0D, /* cleared by state 1 r==1 and state 2 r==2 */
    EM_SCENE_TASK_10 = 0x10, /* cleared by 001AD360 step 3 */
    EM_SCENE_TASK_11 = 0x11, /* cleared on status/pause entry */
    EM_SCENE_TASK_18 = 0x18, /* u16: 001AD4E0 countdown, cleared by 001AD360 */
    EM_SCENE_TASK_1A = 0x1A, /* u16: 001AD740 timer */
    EM_SCENE_TASK_FIRST = 0x08,
    EM_SCENE_TASK_END = 0x20 /* EM_TASK_USER_BYTES == 24 */
};

/* Pointer to the task byte at ORIGINAL record offset `original_offset`, or
 * NULL when the offset is outside +8..+0x1F. */
static inline uint8_t *em_scene_task_byte(uint8_t *user, unsigned original_offset)
{
    if (!user || original_offset < EM_SCENE_TASK_FIRST || original_offset >= EM_SCENE_TASK_END)
        return NULL;
    return &user[original_offset - EM_SCENE_TASK_FIRST];
}

/* The halfword at an even ORIGINAL record offset, little-endian as on the
 * EE (e.g. +0x18). Returns 0 and leaves *ok = 0 when out of range. */
static inline uint16_t em_scene_task_u16(const uint8_t *user, unsigned original_offset, int *ok)
{
    int valid = user && !(original_offset & 1u) && original_offset >= EM_SCENE_TASK_FIRST &&
                original_offset + 2 <= EM_SCENE_TASK_END;
    if (ok)
        *ok = valid;
    if (!valid)
        return 0;
    const uint8_t *p = &user[original_offset - EM_SCENE_TASK_FIRST];
    return (uint16_t)(p[0] | (uint16_t)p[1] << 8);
}

static inline int em_scene_task_set_u16(uint8_t *user, unsigned original_offset, uint16_t value)
{
    if (!user || (original_offset & 1u) || original_offset < EM_SCENE_TASK_FIRST ||
        original_offset + 2 > EM_SCENE_TASK_END)
        return -1;
    uint8_t *p = &user[original_offset - EM_SCENE_TASK_FIRST];
    p[0] = (uint8_t)value;
    p[1] = (uint8_t)(value >> 8);
    return 0;
}

#ifdef __cplusplus
}
#endif

#endif /* EM_SCENE_STATE_H */
