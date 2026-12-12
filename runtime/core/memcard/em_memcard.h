/*
 * Origin: extermination-port/src/game/em_memcard.h @ 61ae64aa
 * Status: reference
 * Adapt:  The host-card design (a card = a host folder, one pending command, the answer at the next
 *         Sync, fail-stop on every case no recording shows) carries over. Game-specific: the nine
 *         libmc entry addresses, the card helpers' global addresses, and the measured answers (free
 *         count, fresh-card Format).
 * (PS2RecompLibrary copy: not compiled or tested here. #include paths are the port's
 *  ("game/...", "em_*.h"); map them to runtime/core/<service>/ and runtime/include/.
 *  See knowledge/ps2/memory_card_and_saves.md.)
 */
/* em_memcard.h - the memory card: the platform boundary under the
 * memory-card screen 00225AC0 (docs/OPTIONS.md section 5).
 *
 * The original reaches the card through the SDK's libmc over SIF RPC to
 * the IOP's card server: 00114988 issues GetInfo(port, slot, &type,
 * &free, &format) (its RPC end callback 00114930 stores the three words),
 * 00114848 is Sync(mode, &cmd, &result). The port answers them from the
 * host, at host speed (the IOP and the card answer within the frame, as
 * the recordings show them: opt_07 and dmg_05 see the type word stored on
 * the frame GetInfo is issued and the result on the next Sync):
 *
 *   port 0 (slot 1 on the screen) is the host directory data/memcard/slot1,
 *   port 1 (slot 2) data/memcard/slot2 (relative to the working directory:
 *   the macOS app's directory, the iOS app's Documents). A directory holds
 *   the card's files as the game writes them, in the original's data
 *   layout (the card's root: the game's save directory and its files, byte
 *   for byte); the first level writes and reads none (docs/OPTIONS.md
 *   section 1: it has no save path, and its load row stops at the slot
 *   choice).
 *
 * GetInfo: type 2 (a formatted PS2 card) for a slot whose directory
 * exists; the result is 0 (the same card as the port's last GetInfo) once
 * the port has been asked since the boot, else -1 (a formatted card new to
 * the port). The boot's card check (the startup's 001AB9D0 state 3, the
 * native stand-in em_frontend's) creates both directories and asks both
 * ports, as the original's boot check 0022A460 does: the recordings' GetInfo
 * results in the options' load row are 0 on both ports. The format word,
 * when asked (the card check 002280F0), is 1: the host card is a formatted
 * card, the only value on which the card check moves on (a fresh,
 * unformatted card in the fork answers 0, docs/SAVE_GAME.md section 6.2). The
 * free count (only the save mode's card check asks it, on a card without the
 * game's directory) is 8000, an empty formatted card's answer, or the host
 * volume's free KiB when that is lower (docs/SAVE_GAME.md section 5). A slot
 * other than 0, a port
 * other than 0 / 1 faults: no recording shows what the card server returns
 * then. A missing slot directory is a card taken out, answered as the fork
 * measured it (-11 and zero words; docs/SAVE_GAME.md section 5, "A card taken
 * out"); the card put back answers -1 once, a card new to the port. The store of a result goes to the caller (the
 * binder writes the words at the addresses the original passes).
 *
 * One storage for the card helpers' globals 001FE9A0 / 001FECB0 / 001FE920
 * / 001FE8D0 read and write: D_00275C58..D_00275C6F, D_00264E30..D_00264E3B
 * and D_00275840..D_00275847 (em_memcard_globals). */
#ifndef EM_MEMCARD_H
#define EM_MEMCARD_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define EM_MEMCARD_DIR "data/memcard"

/* The file commands (docs/SAVE_GAME.md section 5). The save and load code
 * reaches the card's files through six more libmc calls, each issued the
 * same way as GetInfo (one pending command, D_00241D68 its number; its v0 is
 * that number while one is pending, else 0 issued) and completed by the
 * next Sync (the result word D_0027C680):
 *
 *   00114360 Open(port, slot, name, mode)    command 2; result a descriptor
 *   00114448 Mkdir(port, slot, name)         Open with mode 0x40, number 0xB
 *   00114480 Close(fd)                       command 3; result 0
 *   00114708 Write(fd, buf, size)            command 6; result the count
 *   00114630 Read(fd, buf, size)             command 5; result the count
 *   00114AC0 GetDir(port, slot, name, mode, max, table)  command 0xD;
 *                                            result the entries stored
 *
 * The card is the host directory data/memcard/slotN (port + 1): a card file
 * `D/F` is the host file data/memcard/slotN/D/F, byte for byte. The server
 * answers at host speed: the bytes Write is handed are read and written to
 * the host file when it is issued, and the bytes Read and GetDir store reach
 * EE memory then too (the original's IOP finishes within the frame on the
 * recordings; nothing reads them before the Sync that completes them).
 *
 * What the commands answer, and what they refuse (fault, as GetInfo does,
 * where no recording shows the server's answer): a name is the original's
 * relative card path (at most 0x3FF bytes, the SDK's copy; components of
 * letters, digits, '.', '_', '-', at most 31 bytes, never "." or "..";
 * GetDir's last component may hold '*' and '?', only below a directory).
 * Open modes 1 (read), 2 (write), 3 (both), each with 0x200 (create), and
 * Mkdir's 0x40; any other mode faults, as do an Open of a missing file
 * without 0x200, of a file in a missing directory or of a directory, a
 * Mkdir of a name that exists, a fourth open descriptor, a descriptor not
 * open, a Write on a read-only one or a Read on a write-only one, and a
 * GetDir with mode != 0 or of a directory that is missing. A descriptor is
 * the lowest free of 0..2 (the server's handle table; the recording that
 * checks it is docs/SAVE_GAME.md section 8's next step: section 6.2's
 * wrote no save); when all three are in use, one a host failure left (the
 * game drops it) is reused. Open does not
 * truncate; Write and Read move the descriptor's offset.
 *
 * Host failures are not refusals: an Open, Mkdir, Write, Read or Close the
 * host cannot do (the folder not writable, the disk full, an I/O error)
 * completes with the result -1, so the game's own failure path runs; a host
 * write that stops part way is retried and then answered -1, never with a
 * short count (on which the original's save writer waits for ever;
 * docs/SAVE_GAME.md section 5, "Host failures").
 *
 * A card taken out (the slot's folder removed while the game runs) is not a
 * refusal either: GetDir completes with -12, as the fork measured; an Open or
 * Mkdir, and a Write or Read on a file opened before, with -1. The folder made
 * again is the card put back.
 *
 * GetDir: a name without a wildcard stores its one entry when it exists
 * (the result 1) and nothing when it does not (0); `D/pattern` lists "."
 * and ".." and then D's host entries in byte order of their names (host
 * names that begin with '.', such as Finder's .DS_Store, are not the
 * card's), each that matches, up to `max`. An entry is 0x40 bytes with its
 * name, NUL-padded, at +0x20; the port stores zero in the other 0x20 bytes
 * (the card server's dates, size and attributes, which no original that
 * reads the table reads: 00228C90 compares only the names). */

/* EE memory as the card server reaches it (the strings and buffers the
 * calls pass). Each returns 0, or -1 when the range is not the caller's. */
typedef struct {
    void *ctx;
    int (*read)(void *ctx, uint32_t address, void *dst, uint32_t size);
    int (*write)(void *ctx, uint32_t address, const void *src, uint32_t size);
} EmMemcardMemory;

/* The host directory that holds slot1 and slot2 (NULL: EM_MEMCARD_DIR,
 * relative to the working directory). Kept across em_memcard_reset. */
void em_memcard_set_root(const char *dir);
const char *em_memcard_root(void);
/* A read-only card (EM_START_AT's start-point card, em_start_at.h): the
 * boot check makes nothing (both slot directories must exist), and an Open
 * with any mode but 1 (read) faults, Mkdir included, so nothing on the card
 * is ever changed. Off by default; kept across em_memcard_reset. */
void em_memcard_set_read_only(int on);
/* A card that answers as the fork's fresh, unformatted cards did (test input
 * only: em_frontend reads EM_TEST_CARD_FRESH=N where it reads
 * EM_TEST_MEMCARD_ROOT; docs/SAVE_GAME.md section 6.2): `until` 0 off, 1 the
 * whole run, else until `counter()` (0x70003B64) reaches it, then the normal
 * card. GetInfo: type 2 (3 on a port whose Format has failed), free 0, format
 * 0; Format: busy for 133 Syncs, then -2; a file command faults. Off by
 * default; kept across em_memcard_reset. */
void em_memcard_set_fresh(uint32_t until, uint32_t (*counter)(void));
/* Test input only (em_frontend's EM_TEST_CARD_OUT / EM_TEST_CARD_FREE_KIB,
 * read where it reads EM_TEST_MEMCARD_ROOT; tools/test_card_check_screens.py):
 * both cards out from the boot (the boot check makes no slot folder, so both
 * ports answer a card taken out), and the host free space taken as `kib` KiB
 * (-1: the volume's own). Off by default; kept across em_memcard_reset. */
void em_memcard_set_test_out(int on);
void em_memcard_set_test_free_kib(int32_t kib);

/* A word the SDK stores through a pointer its caller passed. */
typedef struct {
    uint32_t address;
    int32_t value;
} EmMemcardStore;

/* The boot's card check (em_frontend's stand-in for 001AB9D0 state 3):
 * creates data/memcard/slot1 and slot2 and asks both ports (GetInfo's
 * known state). 1 ok, 0 a directory could not be made. */
int em_memcard_boot_check(void);

/* The bytes of the card helpers' globals at an original address (see the
 * header), or NULL outside them. */
uint8_t *em_memcard_globals(uint32_t address, uint32_t size);

/* 00114988(port, slot, type, free, format): *v0 the original's return
 * (0 issued; the pending command when one is pending); stores[*n] the
 * words the RPC end callback stores (at most 3). 0, or -1 on a fault
 * (reported). */
int em_memcard_00114988(int32_t port, int32_t slot, uint32_t type, uint32_t free_words, uint32_t format,
                        int32_t *v0, EmMemcardStore stores[3], unsigned *n);
/* 00114848(mode, cmd, result): *v0 -1 (no command), 0 (busy: a fresh card's
 * Format only; the command stored) or 1 (done: the command and result
 * stored). 0, or -1 on a fault. */
int em_memcard_00114848(int32_t mode, uint32_t cmd, uint32_t result, int32_t *v0, EmMemcardStore stores[2],
                        unsigned *n);

/* The file commands (see above): *v0 the original's return (0 issued, or
 * the pending command's number). 0, or -1 on a fault (reported). */
int em_memcard_00114360(const EmMemcardMemory *m, int32_t port, int32_t slot, uint32_t name, int32_t mode,
                        int32_t *v0);
int em_memcard_00114448(const EmMemcardMemory *m, int32_t port, int32_t slot, uint32_t name, int32_t *v0);
int em_memcard_00114480(int32_t fd, int32_t *v0);
int em_memcard_00114708(const EmMemcardMemory *m, int32_t fd, uint32_t buf, int32_t size, int32_t *v0);
int em_memcard_00114630(const EmMemcardMemory *m, int32_t fd, uint32_t buf, int32_t size, int32_t *v0);
int em_memcard_00114AC0(const EmMemcardMemory *m, int32_t port, int32_t slot, uint32_t name, int32_t mode,
                        int32_t max, uint32_t table, int32_t *v0);

/* 00114D18 Format(port, slot), command 0x10: only a fresh card answers it
 * (em_memcard_set_fresh); on the host card, always formatted, it faults. */
int em_memcard_00114D18(int32_t port, int32_t slot, int32_t *v0);

/* 1 when `target` is one of the nine libmc entries this module answers
 * (00114988, 00114848, the six above and 00114D18), else 0. */
int em_memcard_is_sdk(uint32_t target);
/* One libmc call by its original address with the argument registers'
 * 64-bit images a[0..na) (a 32-bit argument as the EE holds it); the words
 * GetInfo and Sync store go through m->write. *v0 the original's v0
 * (sign-extended). 0, or -1 on a fault or a target that is not one of
 * them. */
int em_memcard_call(uint32_t target, const uint64_t *a, unsigned na, const EmMemcardMemory *m, uint64_t *v0);

/* Back to the boot state (no command pending, no port asked, no descriptor
 * open: the host files are closed, the globals as the boot leaves them). */
void em_memcard_reset(void);
/* Host quitting (main.c's quit gate, docs/MACOS_APP.md): 1 while the card is
 * being changed, that is a descriptor is open or a Mkdir / write Open /
 * Write was issued less than `quiet_ms` ago (a save is several commands
 * over several frames), so that quitting waits for the save to finish
 * instead of leaving a partial save; 0 otherwise and after a card fault.
 * Reads the state only; nothing the game computes depends on it. */
int em_memcard_changing(unsigned quiet_ms);
/* The last fault text, or NULL. */
const char *em_memcard_fault(void);

#ifdef __cplusplus
}
#endif

#endif /* EM_MEMCARD_H */
