/*
 * Origin: extermination-port/src/game/em_memcard.c @ 61ae64aa
 * Status: reference
 * Adapt:  Replace the libmc entry addresses in em_memcard_is_sdk / em_memcard_call and the views in
 *         em_memcard_globals with your game's; re-measure FREE_KIB and the fresh-card constants
 *         (FORMAT_BUSY_SYNCS, FORMAT_RESULT) on your own capture, or drop the fresh-card mode. POSIX
 *         file calls: port to Win32 for Windows.
 * (PS2RecompLibrary copy: not compiled or tested here. #include paths are the port's
 *  ("game/...", "em_*.h"); map them to runtime/core/<service>/ and runtime/include/.
 *  See knowledge/ps2/memory_card_and_saves.md.)
 */
/* em_memcard.c - see em_memcard.h (docs/OPTIONS.md section 5,
 * docs/SAVE_GAME.md section 5). */
#define _POSIX_C_SOURCE 200809L
#include "game/em_memcard.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <time.h>
#include <unistd.h>

#define FDS 3                   /* the card server's handle table: descriptors 0..2 */
#define NAME_MAX_SDK 0x3FFu     /* 00114360 / 00114AC0 copy at most 0x3FF bytes of a name */
#define ENTRY_NAME 32u          /* a card name: at most 31 bytes and its NUL */
#define IO_MAX 0x800000         /* a Write / Read size above a card's 8 MiB is refused */
/* GetInfo's free count on the host card: the answer an empty formatted card
 * gave (docs/SAVE_GAME.md section 5), or the host volume's free KiB when that
 * is less (free_kib); its one reader is 00228320's test free >= 18 + the
 * icon's KiB, on a card without the game's directory, whose "not enough
 * space" screen 00226B90 a nearly full host disk then shows. */
#define FREE_KIB 8000
/* A host failure (the folder not writable, the disk full, an I/O error) on a
 * file command: the command completes with this result instead of a
 * fail-stop, so the game's own failure path runs (the save's failure message
 * 0x13 and the battery given back; a failed read rejects the card). The card
 * helpers test only its sign (Open, Write, Read and GetDir accept >= 0, Mkdir
 * and Close 0; docs/SAVE_GAME.md section 3), so no card server error code is
 * claimed by it. */
#define HOST_FAILED (-1)
/* The fresh card's Format (docs/SAVE_GAME.md section 6.2): every recorded
 * one stayed busy for 133 Syncs, one per frame, ended with -2 and left its
 * port answering type 3. */
/* A card taken out (the slot's folder missing: docs/SAVE_GAME.md section 5,
 * "A card taken out"), as the original's card server answered on the fork
 * with the slot empty (the decomp's build/fork_refs/card_missing, captured by
 * tools/card_missing_capture.py): GetInfo completes with -11, its reply's type,
 * free and format words all 0; GetDir with -12. The other file commands with
 * no card were not reached there (the save and the load begin with GetInfo and
 * GetDir); an Open or Mkdir issued with the folder missing, and a Write or
 * Read on a file opened before the folder went, complete with HOST_FAILED, a
 * negative result like the server's (the helpers test only the sign; the
 * value itself is not measured). */
#define NO_CARD_GETINFO (-11)
#define NO_CARD_GETDIR (-12)
#define FORMAT_BUSY_SYNCS 133
#define FORMAT_RESULT (-2)

typedef struct {
    int open;
    int host;                   /* the host file's descriptor */
    int32_t mode;               /* the Open mode (1 read, 2 write, 3 both; | 0x200) */
    int64_t offset;
    int abandoned;              /* a host failure ended its command: the game drops it (D_00275840 = -1) */
    int32_t port;               /* the card it is on */
} Fd;

/* The boot values of the card helpers' globals: D_00275C58..6C are .bss
 * (0), D_00264E30..38 .data words 0 and D_00275840 / 44 .sdata words -1 in
 * the boot ELF; every capture (the status hub, opt_00..08, dmg_05) holds
 * these bytes. */
static struct {
    uint8_t c58[0x18];      /* D_00275C58..D_00275C6F */
    uint8_t e30[0x0C];      /* D_00264E30..D_00264E3B */
    uint8_t s840[0x08];     /* D_00275840..D_00275847 */
    int32_t pending;        /* D_00241D68: the command Sync waits for (0 none, 1 GetInfo) */
    int32_t result;         /* D_0027C680: the server's result of the pending command */
    int known[2];           /* the card server's per-port "asked since the boot" */
    int format_left;        /* a fresh card's Format: the Syncs it stays busy */
    int format_port;
    int format_failed[2];   /* a fresh card's port whose Format has failed */
    Fd fd[FDS];
    int initialised;
    const char *fault;
} M;

static int fail(const char *why)
{
    if (!M.fault) {
        M.fault = why;
        fprintf(stderr, "memory card: %s\n", why);
    }
    return -1;
}

/* A host failure answered as HOST_FAILED: one line for the player's log. */
static void host_failed(const char *what, int error)
{
    fprintf(stderr, "memory card: %s (%s); the game shows its own failure message\n", what, strerror(error));
}

static char root[512] = EM_MEMCARD_DIR;
static int read_only;
static uint32_t fresh_until;
static uint32_t (*fresh_counter)(void);
static int test_out;            /* em_memcard_set_test_out */
static int32_t test_free = -1;  /* em_memcard_set_test_free_kib */

void em_memcard_set_test_out(int on) { test_out = on != 0; }
void em_memcard_set_test_free_kib(int32_t kib) { test_free = kib; }

void em_memcard_set_root(const char *dir)
{
    snprintf(root, sizeof root, "%s", dir ? dir : EM_MEMCARD_DIR);
}

void em_memcard_set_read_only(int on) { read_only = on != 0; }

void em_memcard_set_fresh(uint32_t until, uint32_t (*counter)(void))
{
    fresh_until = until;
    fresh_counter = counter;
}

static int fresh(void)
{
    return fresh_until == 1 || (fresh_until > 1 && fresh_counter && fresh_counter() < fresh_until);
}

const char *em_memcard_root(void) { return root; }

void em_memcard_reset(void)
{
    for (unsigned i = 0; i < FDS; ++i)
        if (M.initialised && M.fd[i].open) close(M.fd[i].host);
    memset(&M, 0, sizeof M);
    memset(M.s840, 0xFF, sizeof M.s840);
    M.initialised = 1;
}

static void ensure(void)
{
    if (!M.initialised) em_memcard_reset();
}

const char *em_memcard_fault(void) { return M.fault; }

/* The host clock of the last card change (em_memcard_changing); host only. */
static struct timespec last_change;

static void mark_change(void) { clock_gettime(CLOCK_MONOTONIC, &last_change); }

int em_memcard_changing(unsigned quiet_ms)
{
    if (!M.initialised || M.fault) return 0;
    for (unsigned i = 0; i < FDS; ++i)
        if (M.fd[i].open) return 1;
    if (!last_change.tv_sec && !last_change.tv_nsec) return 0;
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    const long long ms = (long long)(now.tv_sec - last_change.tv_sec) * 1000 +
                         (now.tv_nsec - last_change.tv_nsec) / 1000000;
    return ms < (long long)quiet_ms;
}

static int slot_dir(int port, char *path, size_t size)
{
    const int n = snprintf(path, size, "%s/slot%d", root, port + 1);
    return n > 0 && n < (int)size;
}

static int present(int port)
{
    char path[600];
    struct stat st;
    return slot_dir(port, path, sizeof path) && stat(path, &st) == 0 && S_ISDIR(st.st_mode);
}

/* Say once per removal that a slot has no card (its folder is missing). */
static void no_card(int port)
{
    static int said[2];
    if (port < 0 || port > 1) return;
    if (said[port] && M.known[port] == 0) return;
    said[port] = 1;
    char path[600];
    if (slot_dir(port, path, sizeof path))
        printf("memory card: %s is missing, so slot %d has no card (the game shows its own message; make the "
               "folder again to put the card back)\n", path, port + 1);
}

int em_memcard_boot_check(void)
{
    ensure();
    if (read_only) {
        /* A read-only card is used as it is: nothing is made. The line is
         * the card server's own state (tools/test_start_at.py checks it). */
        printf("memory card: %s served read-only (the boot check makes nothing; an Open but in read mode, "
               "and Mkdir, fail-stop)\n", root);
        for (int port = 0; port < 2; ++port) {
            if (!present(port)) return 0;
            M.known[port] = 1;
        }
        return 1;
    }
    if (test_out) {
        /* Both cards taken out before the boot: nothing is made. */
        printf("memory card: %s: both slots empty (test input), nothing made\n", root);
        return 1;
    }
    if (strcmp(root, EM_MEMCARD_DIR) == 0 && mkdir("data", 0700) && errno != EEXIST) return 0;
    if (mkdir(root, 0700) && errno != EEXIST) return 0;
    for (int port = 0; port < 2; ++port) {
        char path[600];
        if (!slot_dir(port, path, sizeof path) || (mkdir(path, 0700) && errno != EEXIST) ||
            !present(port))
            return 0;
        M.known[port] = 1;
    }
    return 1;
}

uint8_t *em_memcard_globals(uint32_t address, uint32_t size)
{
    ensure();
    const struct { uint32_t base, size; uint8_t *bytes; } views[] = {
        {0x00275C58u, sizeof M.c58, M.c58}, {0x00264E30u, sizeof M.e30, M.e30},
        {0x00275840u, sizeof M.s840, M.s840}};
    for (unsigned i = 0; i < 3; ++i)
        if (address >= views[i].base && (uint64_t)address + size <= (uint64_t)views[i].base + views[i].size)
            return views[i].bytes + (address - views[i].base);
    return NULL;
}

/* 00114988: D_00241D68 nonzero returns it; the RPC is bound since the
 * boot's sceMcInit (D_0027B0C0 + 0x24 nonzero), so -100 is not returned;
 * the call is issued and D_00241D68 = 1. The end callback 00114930 stores
 * the type, free and format words through the pointers given: the type 2
 * and, when asked, the format word 1 (the host card is a formatted card:
 * the card check 002280F0 moves on only on 1, and the fork's fresh,
 * unformatted cards answer 0, docs/SAVE_GAME.md section 6.2). The free count:
 * see FREE_KIB. */
/* FREE_KIB, or the host volume's free KiB under the port's folder when less. */
static int32_t free_kib(int port)
{
    char path[600];
    struct statvfs v;
    if (test_free >= 0) return test_free < FREE_KIB ? test_free : FREE_KIB;
    if (!slot_dir(port, path, sizeof path) || statvfs(path, &v) != 0) return FREE_KIB;
    const unsigned long long kib = (unsigned long long)v.f_bavail * v.f_frsize / 1024u;
    return kib < FREE_KIB ? (int32_t)kib : FREE_KIB;
}

int em_memcard_00114988(int32_t port, int32_t slot, uint32_t type, uint32_t free_words, uint32_t format,
                        int32_t *v0, EmMemcardStore stores[3], unsigned *n)
{
    ensure();
    if (M.fault) return -1;
    if (!v0 || !stores || !n) return fail("00114988 without its outputs");
    *n = 0;
    if (M.pending != 0) {
        *v0 = M.pending;
        return 0;
    }
    if (port < 0 || port > 1 || slot != 0)
        return fail("00114988 on a port other than 0 / 1 or a slot other than 0 (no recording)");
    if (!present(port)) {
        /* no card: -11 and zeros; the card put back is a card new to the port (-1) */
        no_card(port);
        M.result = NO_CARD_GETINFO;
        M.known[port] = 0;
        M.pending = 1;
        if (type) stores[(*n)++] = (EmMemcardStore){type, 0};
        if (free_words) stores[(*n)++] = (EmMemcardStore){free_words, 0};
        if (format) stores[(*n)++] = (EmMemcardStore){format, 0};
        *v0 = 0;
        return 0;
    }
    M.result = M.known[port] ? 0 : -1;
    M.known[port] = 1;
    M.pending = 1;
    const int card = fresh();
    if (type) stores[(*n)++] = (EmMemcardStore){type, card && M.format_failed[port] ? 3 : 2};
    if (free_words) stores[(*n)++] = (EmMemcardStore){free_words, card ? 0 : free_kib(port)};
    if (format) stores[(*n)++] = (EmMemcardStore){format, card ? 0 : 1};
    *v0 = 0;
    return 0;
}

/* 00114848: no command pending returns -1; else *cmd = D_00241D68 and, the
 * server having answered, D_00241D68 = 0, *result = D_0027C680 and 1. The
 * server answers at host speed but for a fresh card's Format: 0 until then. */
int em_memcard_00114848(int32_t mode, uint32_t cmd, uint32_t result, int32_t *v0, EmMemcardStore stores[2],
                        unsigned *n)
{
    (void)mode;
    ensure();
    if (M.fault) return -1;
    if (!v0 || !stores || !n) return fail("00114848 without its outputs");
    *n = 0;
    if (M.pending == 0) {
        *v0 = -1;
        return 0;
    }
    if (cmd) stores[(*n)++] = (EmMemcardStore){cmd, M.pending};
    if (M.format_left > 0) {
        --M.format_left;
        *v0 = 0;
        return 0;
    }
    if (M.pending == 0x10) M.format_failed[M.format_port] = 1;
    M.pending = 0;
    if (result) stores[(*n)++] = (EmMemcardStore){result, M.result};
    *v0 = 1;
    return 0;
}

/* ---- the file commands ------------------------------------------------ */

/* Issue: D_00241D68 nonzero returns it (no call is made); else the command
 * is served now and pending until the next Sync. */
static int busy(int32_t *v0)
{
    if (M.pending == 0) return 0;
    *v0 = M.pending;
    return 1;
}

static void issue(int32_t number, int32_t result, int32_t *v0)
{
    M.pending = number;
    M.result = result;
    *v0 = 0;
}

/* 00114D18 (byte-matched C): as the other commands, number 0x10. Only a
 * fresh card answers it: the host card is formatted, so its format word is
 * always 1 and the card check never reaches the format prompt. */
int em_memcard_00114D18(int32_t port, int32_t slot, int32_t *v0)
{
    ensure();
    if (M.fault) return -1;
    if (!v0) return fail("00114D18 without its output");
    if (busy(v0)) return 0;
    if (port < 0 || port > 1 || slot != 0)
        return fail("00114D18 on a port other than 0 / 1 or a slot other than 0 (no recording)");
    if (!fresh())
        return fail("00114D18 (Format) on the host card, which is a formatted card: the card check never "
                    "offers it (no recording shows it on a formatted card)");
    M.format_left = FORMAT_BUSY_SYNCS;
    M.format_port = port;
    issue(0x10, FORMAT_RESULT, v0);
    return 0;
}

/* The name at `at` as the SDK copies it (at most 0x3FF bytes). */
static int read_name(const EmMemcardMemory *m, uint32_t at, char *out)
{
    for (uint32_t i = 0; i < NAME_MAX_SDK; ++i) {
        uint8_t c;
        if (m->read(m->ctx, at + i, &c, 1) < 0) return fail("a card name outside the caller's memory");
        out[i] = (char)c;
        if (!c) return 0;
    }
    out[NAME_MAX_SDK] = 0;
    return 0;
}

static int name_char(char c, int wild)
{
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '.' || c == '_' ||
           c == '-' || (wild && (c == '*' || c == '?'));
}

/* A relative card path of valid components; `wild`: the last component
 * may hold '*' / '?'. */
static int valid_name(const char *name, int wild)
{
    const char *c = name;
    if (!*c) return 0;
    for (;;) {
        const char *end = strchr(c, '/');
        const size_t n = end ? (size_t)(end - c) : strlen(c);
        if (n == 0 || n >= ENTRY_NAME || (n == 1 && c[0] == '.') || (n == 2 && c[0] == '.' && c[1] == '.'))
            return 0;
        for (size_t i = 0; i < n; ++i)
            if (!name_char(c[i], wild && !end)) return 0;
        if (!end) return 1;
        c = end + 1;
    }
}

static int host_path(int32_t port, const char *name, char *path, size_t size)
{
    char dir[600];
    if (!slot_dir(port, dir, sizeof dir)) return 0;
    const int n = snprintf(path, size, "%s/%s", dir, name);
    return n > 0 && n < (int)size;
}

#define CARD_MISSING 1   /* card_name: the slot has no card (its folder is missing) */

/* The checks every command that names a card makes: 0, CARD_MISSING, or -1
 * (a fault). */
static int card_name(const EmMemcardMemory *m, int32_t port, int32_t slot, uint32_t at, int wild, char *name)
{
    if (!m || !m->read || !m->write) return fail("a card file command without the caller's memory");
    if (port < 0 || port > 1 || slot != 0)
        return fail("a card file command on a port other than 0 / 1 or a slot other than 0 (no recording)");
    if (!present(port)) {
        no_card(port);
        M.known[port] = 0;
        return CARD_MISSING;
    }
    if (fresh()) return fail("a card file command on a fresh, unformatted card (the card check stops before any)");
    if (read_name(m, at, name) < 0) return -1;
    if (!valid_name(name, wild))
        return fail("a card name that is not a relative path of card names (no recording shows the server's "
                    "answer)");
    return 0;
}

#define OPEN_HOST_FAILED (-2)    /* open_file: answered HOST_FAILED */

/* The lowest free descriptor, else the lowest one a host failure left
 * (the game dropped it), closed; -1 when all three are in use. */
static int free_descriptor(void)
{
    for (int i = 0; i < FDS; ++i)
        if (!M.fd[i].open) return i;
    for (int i = 0; i < FDS; ++i)
        if (M.fd[i].abandoned) {
            close(M.fd[i].host);
            M.fd[i] = (Fd){0};
            return i;
        }
    return -1;
}

static int open_file(int32_t port, const char *name, int32_t mode)
{
    const int access = mode & ~0x200;
    if (access < 1 || access > 3 || (mode & ~0x203)) return fail("an Open mode other than 1 / 2 / 3 (| 0x200)");
    char path[1200];
    if (!host_path(port, name, path, sizeof path)) return fail("a card path too long for the host");
    struct stat st;
    if (stat(path, &st) == 0) {
        if (!S_ISREG(st.st_mode)) return fail("an Open of a card directory (no recording)");
    } else if (!(mode & 0x200)) {
        return fail("an Open of a missing card file without create (no recording)");
    }
    const int slot = free_descriptor();
    if (slot < 0) return fail("a fourth open card descriptor (no recording)");
    const int flags = (access == 1 ? O_RDONLY : access == 2 ? O_WRONLY : O_RDWR) | ((mode & 0x200) ? O_CREAT : 0);
    const int host = open(path, flags, 0600);
    if (host < 0) {
        if (errno == ENOENT) return fail("an Open in a missing card directory (no recording)");
        host_failed("a host card file could not be opened", errno);
        return OPEN_HOST_FAILED;
    }
    M.fd[slot] = (Fd){1, host, mode, 0, 0, port};
    if (access != 1) mark_change();
    return slot;
}

int em_memcard_00114360(const EmMemcardMemory *m, int32_t port, int32_t slot, uint32_t name, int32_t mode,
                        int32_t *v0)
{
    ensure();
    if (M.fault) return -1;
    if (!v0) return fail("00114360 without its output");
    if (busy(v0)) return 0;
    char text[NAME_MAX_SDK + 1];
    const int named = card_name(m, port, slot, name, 0, text);
    if (named < 0) return -1;
    if (named == CARD_MISSING) {
        issue(2, HOST_FAILED, v0);
        return 0;
    }
    if (read_only && mode != 1)
        return fail("a Mkdir, a create or a write Open on the read-only card (EM_START_AT's start-point card)");
    if (mode == 0x40) {
        /* 00114448's Open: the server makes the directory */
        char path[1200];
        struct stat st;
        if (!host_path(port, text, path, sizeof path)) return fail("a card path too long for the host");
        if (stat(path, &st) == 0) return fail("a Mkdir of a card name that exists (no recording)");
        if (mkdir(path, 0700) != 0) {
            if (errno == ENOENT) return fail("a Mkdir in a missing card directory (no recording)");
            host_failed("a host card directory could not be made", errno);
            issue(2, HOST_FAILED, v0);
            return 0;
        }
        mark_change();
        issue(2, 0, v0);
        return 0;
    }
    const int fd = open_file(port, text, mode);
    if (fd == OPEN_HOST_FAILED) {
        issue(2, HOST_FAILED, v0);
        return 0;
    }
    if (fd < 0) return -1;
    issue(2, fd, v0);
    return 0;
}

/* 00114448 (byte-matched C): 00114360(port, slot, name, 0x40); on 0 the
 * pending number is 0xB. */
int em_memcard_00114448(const EmMemcardMemory *m, int32_t port, int32_t slot, uint32_t name, int32_t *v0)
{
    if (em_memcard_00114360(m, port, slot, name, 0x40, v0) < 0) return -1;
    if (*v0 == 0) M.pending = 0xB;
    return 0;
}

static Fd *descriptor(int32_t fd)
{
    if (fd < 0 || fd >= FDS || !M.fd[fd].open) {
        fail("a card command on a descriptor that is not open (no recording)");
        return NULL;
    }
    return &M.fd[fd];
}

int em_memcard_00114480(int32_t fd, int32_t *v0)
{
    ensure();
    if (M.fault) return -1;
    if (!v0) return fail("00114480 without its output");
    if (busy(v0)) return 0;
    Fd *f = descriptor(fd);
    if (!f) return -1;
    const int bad = close(f->host) != 0 ? errno : 0;
    *f = (Fd){0};
    if (bad) host_failed("a host card file could not be closed", bad);
    issue(3, bad ? HOST_FAILED : 0, v0);
    return 0;
}

static int io_checks(const EmMemcardMemory *m, int32_t size)
{
    if (!m || !m->read || !m->write) return fail("a card Write / Read without the caller's memory");
    if (size < 0 || size > IO_MAX) return fail("a card Write / Read size outside 0..8 MiB (no recording)");
    return 0;
}

int em_memcard_00114708(const EmMemcardMemory *m, int32_t fd, uint32_t buf, int32_t size, int32_t *v0)
{
    ensure();
    if (M.fault) return -1;
    if (!v0) return fail("00114708 without its output");
    if (busy(v0)) return 0;
    if (io_checks(m, size) < 0) return -1;
    Fd *f = descriptor(fd);
    if (!f) return -1;
    if ((f->mode & 3) == 1) return fail("a card Write on a read-only descriptor (no recording)");
    if (!present(f->port)) {          /* the card taken out after the Open */
        no_card(f->port);
        M.known[f->port] = 0;
        f->abandoned = 1;
        issue(6, HOST_FAILED, v0);
        return 0;
    }
    uint8_t *data = malloc(size ? (size_t)size : 1u);
    if (!data) return fail("no memory for a card Write");
    if (size && m->read(m->ctx, buf, data, (uint32_t)size) < 0) {
        free(data);
        return fail("a card Write of bytes outside the caller's memory");
    }
    /* the whole count, or HOST_FAILED: a host write that stops short (the
     * disk full) is a failure, never a short count, on which the original's
     * file writer 001FE6B0 returns -1 with the error flag clear and the save
     * writer 00228A90 keeps returning 0 with no further command: 200 frames
     * tried, test_memcard_host's host failures) */
    ssize_t n = 0;
    int error = 0;
    while (n < size) {
        const ssize_t k = pwrite(f->host, data + n, (size_t)(size - n), (off_t)(f->offset + n));
        if (k <= 0) {
            error = k < 0 ? errno : ENOSPC;
            break;
        }
        n += k;
    }
    free(data);
    mark_change();
    if (n != size) {
        host_failed("a host card file could not be written", error);
        f->abandoned = 1;              /* the game drops the descriptor (001FE6B0) */
        issue(6, HOST_FAILED, v0);
        return 0;
    }
    f->offset += size;
    issue(6, size, v0);
    return 0;
}

int em_memcard_00114630(const EmMemcardMemory *m, int32_t fd, uint32_t buf, int32_t size, int32_t *v0)
{
    ensure();
    if (M.fault) return -1;
    if (!v0) return fail("00114630 without its output");
    if (busy(v0)) return 0;
    if (io_checks(m, size) < 0) return -1;
    Fd *f = descriptor(fd);
    if (!f) return -1;
    if ((f->mode & 3) == 2) return fail("a card Read on a write-only descriptor (no recording)");
    if (!present(f->port)) {          /* the card taken out after the Open */
        no_card(f->port);
        M.known[f->port] = 0;
        f->abandoned = 1;
        issue(5, HOST_FAILED, v0);
        return 0;
    }
    uint8_t *data = malloc(size ? (size_t)size : 1u);
    if (!data) return fail("no memory for a card Read");
    const ssize_t n = size ? pread(f->host, data, (size_t)size, (off_t)f->offset) : 0;
    if (n < 0) {
        const int error = errno;
        free(data);
        host_failed("a host card file could not be read", error);
        f->abandoned = 1;
        issue(5, HOST_FAILED, v0);
        return 0;
    }
    if (n && m->write(m->ctx, buf, data, (uint32_t)n) < 0) {
        free(data);
        return fail("a card Read into bytes outside the caller's memory");
    }
    free(data);
    f->offset += n;
    issue(5, (int32_t)n, v0);
    return 0;
}

static int match(const char *pattern, const char *name)
{
    if (!*pattern) return !*name;
    if (*pattern == '*') return match(pattern + 1, name) || (*name && match(pattern, name + 1));
    return *name && (*pattern == '?' || *pattern == *name) && match(pattern + 1, name + 1);
}

static int by_name(const void *a, const void *b)
{
    return strcmp((const char *)a, (const char *)b);
}

int em_memcard_00114AC0(const EmMemcardMemory *m, int32_t port, int32_t slot, uint32_t name, int32_t mode,
                        int32_t max, uint32_t table, int32_t *v0)
{
    ensure();
    if (M.fault) return -1;
    if (!v0) return fail("00114AC0 without its output");
    if (busy(v0)) return 0;
    char text[NAME_MAX_SDK + 1];
    const int named = card_name(m, port, slot, name, 1, text);
    if (named < 0) return -1;
    if (named == CARD_MISSING) {
        issue(0xD, NO_CARD_GETDIR, v0);
        return 0;
    }
    if (mode != 0) return fail("a GetDir that continues a listing (mode != 0; no caller, no recording)");
    if (max < 0 || max > 0x1000) return fail("a GetDir table size outside 0..0x1000 entries (no recording)");
    char *cut = strrchr(text, '/');
    const char *pattern = cut ? cut + 1 : text;
    const int wild = strpbrk(pattern, "*?") != NULL;
    if (wild && !cut) return fail("a GetDir wildcard at the card's root (no recording)");
    char dir[1200];
    if (cut) *cut = 0;
    if (!host_path(port, cut ? text : "", dir, sizeof dir)) return fail("a card path too long for the host");
    if (!cut) dir[strlen(dir) - 1] = 0;          /* the slot directory itself (no trailing '/') */
    /* the entries: "." and ".." below a directory, then the host's */
    char (*names)[ENTRY_NAME] = NULL;
    size_t count = 0, cap = 0;
    struct stat st;
    if (wild) {
        if (stat(dir, &st) != 0 || !S_ISDIR(st.st_mode))
            return fail("a GetDir of a missing card directory (no recording)");
    }
    DIR *d = opendir(dir);
    if (!d) return fail(cut ? "a GetDir of a missing card directory (no recording)"
                            : "the host card directory could not be read");
    for (struct dirent *e; (e = readdir(d)) != NULL;) {
        if (e->d_name[0] == '.' || strlen(e->d_name) >= ENTRY_NAME) continue;
        if (!(wild ? match(pattern, e->d_name) : strcmp(pattern, e->d_name) == 0)) continue;
        if (count == cap) {
            cap = cap ? 2 * cap : 16;
            void *grown = realloc(names, cap * sizeof *names);
            if (!grown) {
                closedir(d);
                free(names);
                return fail("no memory for a GetDir");
            }
            names = grown;
        }
        snprintf(names[count++], ENTRY_NAME, "%s", e->d_name);
    }
    closedir(d);
    qsort(names, count, sizeof *names, by_name);
    static const char *const dots[2] = {".", ".."};
    int32_t stored = 0;
    for (size_t i = 0; i < (wild ? 2u : 0u) + count && stored < max; ++i) {
        const char *n = wild && i < 2 ? dots[i] : names[i - (wild ? 2u : 0u)];
        if (wild && i < 2 && !match(pattern, n)) continue;
        uint8_t entry[0x40] = {0};
        memcpy(entry + 0x20, n, strlen(n));
        if (m->write(m->ctx, table + 0x40u * (uint32_t)stored, entry, sizeof entry) < 0) {
            free(names);
            return fail("a GetDir table outside the caller's memory");
        }
        ++stored;
    }
    free(names);
    issue(0xD, stored, v0);
    return 0;
}

/* ---- by address --------------------------------------------------------- */

int em_memcard_is_sdk(uint32_t target)
{
    switch (target) {
    case 0x00114988u: case 0x00114848u: case 0x00114360u: case 0x00114448u:
    case 0x00114480u: case 0x00114708u: case 0x00114630u: case 0x00114AC0u:
    case 0x00114D18u:
        return 1;
    default:
        return 0;
    }
}

static int put_stores(const EmMemcardMemory *m, const EmMemcardStore *stores, unsigned n)
{
    for (unsigned i = 0; i < n; ++i) {
        const uint32_t v = (uint32_t)stores[i].value;
        const uint8_t b[4] = {(uint8_t)v, (uint8_t)(v >> 8), (uint8_t)(v >> 16), (uint8_t)(v >> 24)};
        if (stores[i].address & 3u) return fail("a card store to an unaligned word");
        if (!m || !m->write || m->write(m->ctx, stores[i].address, b, 4) < 0)
            return fail("a card store outside the caller's memory");
    }
    return 0;
}

int em_memcard_call(uint32_t target, const uint64_t *a, unsigned na, const EmMemcardMemory *m, uint64_t *v0)
{
    ensure();
    if (M.fault) return -1;
    static const unsigned need[9] = {5, 3, 4, 3, 1, 3, 3, 6, 2};
    static const uint32_t order[9] = {0x00114988u, 0x00114848u, 0x00114360u, 0x00114448u, 0x00114480u,
                                      0x00114708u, 0x00114630u, 0x00114AC0u, 0x00114D18u};
    unsigned k = 0;
    while (k < 9 && order[k] != target) ++k;
    if (k == 9) return fail("em_memcard_call on an address that is not a libmc entry");
    if (!a || !v0 || na < need[k]) return fail("em_memcard_call without its argument registers");
#define I(i) ((int32_t)(uint32_t)a[i])
#define U(i) ((uint32_t)a[i])
    int32_t r = 0;
    int rc;
    EmMemcardStore stores[3];
    unsigned n = 0;
    switch (k) {
    case 0: rc = em_memcard_00114988(I(0), I(1), U(2), U(3), U(4), &r, stores, &n); break;
    case 1: rc = em_memcard_00114848(I(0), U(1), U(2), &r, stores, &n); break;
    case 2: rc = em_memcard_00114360(m, I(0), I(1), U(2), I(3), &r); break;
    case 3: rc = em_memcard_00114448(m, I(0), I(1), U(2), &r); break;
    case 4: rc = em_memcard_00114480(I(0), &r); break;
    case 5: rc = em_memcard_00114708(m, I(0), U(1), I(2), &r); break;
    case 6: rc = em_memcard_00114630(m, I(0), U(1), I(2), &r); break;
    case 7: rc = em_memcard_00114AC0(m, I(0), I(1), U(2), I(3), I(4), U(5), &r); break;
    default: rc = em_memcard_00114D18(I(0), I(1), &r); break;
    }
#undef I
#undef U
    if (rc < 0 || put_stores(m, stores, n) < 0) return -1;
    *v0 = (uint64_t)(int64_t)r;
    return 0;
}
