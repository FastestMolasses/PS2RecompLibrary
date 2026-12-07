/*
 * openlog.c - log every file a process opens (open, openat, fopen), for the list of
 * asset files a whole playthrough of a native port really reads.
 *
 * Origin: new for the library (the technique: decomp docs/LIBRARY_INBOX.md 2026-12-07 "lead"
 *         line on the open() interposer; the first project's logger was never committed)
 * Status: generic (macOS: DYLD interposition; Linux: LD_PRELOAD with dlsym(RTLD_NEXT);
 *         Windows: not supported). Built and run by openlog.py; tests/test_openlog.py.
 * Adapt:  nothing. Set OPENLOG_FILE (where to append) and optionally OPENLOG_PREFIX
 *         (log only paths containing it).
 *
 * One line per call: "ok\t<path>" or "miss\t<path>" (the call failed: a probe the
 * program tolerates). The variable names deliberately carry no project prefix: a test
 * harness that filters its own prefix out of a child's environment would drop them.
 * macOS: System Integrity Protection strips DYLD_* from any program under /usr/bin,
 * /bin, /sbin or /System (timeout, env, the system python3), and from everything
 * those programs start: launch through a non-system interpreter or the program itself.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#if !defined(__APPLE__)
#include <dlfcn.h>
#endif

static __thread int busy;
static int log_fd = -2;

#if defined(__APPLE__)
#define REAL(name) name
#else
static int (*real_open)(const char *, int, ...);
static int (*real_openat)(int, const char *, int, ...);
static FILE *(*real_fopen)(const char *, const char *);
#define REAL(name) real_##name
static void resolve(void)
{
    if (!real_open) {
        real_open = (int (*)(const char *, int, ...))dlsym(RTLD_NEXT, "open");
        real_openat = (int (*)(int, const char *, int, ...))dlsym(RTLD_NEXT, "openat");
        real_fopen = (FILE * (*)(const char *, const char *))dlsym(RTLD_NEXT, "fopen");
    }
}
#endif

static void note(const char *path, int ok)
{
    if (busy || !path)
        return;
    busy = 1;
    int saved = errno;
    if (log_fd == -2) {
        const char *out = getenv("OPENLOG_FILE");
        log_fd = out ? REAL(open)(out, O_WRONLY | O_CREAT | O_APPEND, 0644) : -1;
    }
    const char *prefix = getenv("OPENLOG_PREFIX");
    if (log_fd >= 0 && (!prefix || strstr(path, prefix))) {
        char line[4200];
        int n = snprintf(line, sizeof line, "%s\t%s\n", ok ? "ok" : "miss", path);
        if (n > 0 && n < (int)sizeof line)
            (void)!write(log_fd, line, (size_t)n);     /* one write per line: O_APPEND keeps lines whole */
    }
    errno = saved;
    busy = 0;
}

static int my_open(const char *path, int flags, ...)
{
    int mode = 0;
    if (flags & O_CREAT) {
        va_list ap;
        va_start(ap, flags);
        mode = va_arg(ap, int);
        va_end(ap);
    }
#if !defined(__APPLE__)
    resolve();
#endif
    int fd = REAL(open)(path, flags, mode);
    note(path, fd >= 0);
    return fd;
}

static int my_openat(int dir, const char *path, int flags, ...)
{
    int mode = 0;
    if (flags & O_CREAT) {
        va_list ap;
        va_start(ap, flags);
        mode = va_arg(ap, int);
        va_end(ap);
    }
#if !defined(__APPLE__)
    resolve();
#endif
    int fd = REAL(openat)(dir, path, flags, mode);
    note(path, fd >= 0);
    return fd;
}

static FILE *my_fopen(const char *path, const char *how)
{
#if !defined(__APPLE__)
    resolve();
#endif
    FILE *f = REAL(fopen)(path, how);
    note(path, f != NULL);
    return f;
}

#if defined(__APPLE__)
#define INTERPOSE(mine, theirs) \
    __attribute__((used)) static struct { const void *a; const void *b; } interpose_##theirs \
    __attribute__((section("__DATA,__interpose"))) = { (const void *)&mine, (const void *)&theirs };
INTERPOSE(my_open, open)
INTERPOSE(my_openat, openat)
INTERPOSE(my_fopen, fopen)
#else
int open(const char *path, int flags, ...)
{
    int mode = 0;
    if (flags & O_CREAT) { va_list ap; va_start(ap, flags); mode = va_arg(ap, int); va_end(ap); }
    return my_open(path, flags, mode);
}
int open64(const char *path, int flags, ...)
{
    int mode = 0;
    if (flags & O_CREAT) { va_list ap; va_start(ap, flags); mode = va_arg(ap, int); va_end(ap); }
    return my_open(path, flags, mode);
}
int openat(int dir, const char *path, int flags, ...)
{
    int mode = 0;
    if (flags & O_CREAT) { va_list ap; va_start(ap, flags); mode = va_arg(ap, int); va_end(ap); }
    return my_openat(dir, path, flags, mode);
}
FILE *fopen(const char *path, const char *how) { return my_fopen(path, how); }
FILE *fopen64(const char *path, const char *how) { return my_fopen(path, how); }
#endif
