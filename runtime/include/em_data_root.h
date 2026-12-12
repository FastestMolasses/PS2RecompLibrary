/*
 * Origin: extermination-port/src/em_data_root.h @ 61ae64aa
 * Status: needs-config
 * Adapt:  Plain C + POSIX, no game logic. Set EM_APP_DIRNAME (the per-user folder name) and give the
 *         build an `em_asset_required.inc` (the quoted paths, one per line with trailing commas,
 *         of the files the game opens; see em_data_root.c). Bump EM_ASSETS_FORMAT whenever the asset
 *         builder changes a file the game opens. Untested on a second game.
 * (PS2RecompLibrary copy: not compiled or tested here. See runtime/README_GRAPHICS.md.)
 */
/* em_data_root.h — where the game's data lives, and whether it is there.
 *
 * The game opens its files by relative path ("assets/...", "data/memcard/...",
 * main.c and the game code), so the data root is the process's working
 * directory. This module picks it once, before anything opens a file
 * (the one-copy-per-folder rule and the required-file check below):
 *
 *   EM_DATA_DIR=<dir> set        -> that directory (EM_DATA_ROOT_EXPLICIT)
 *   the executable is in a .app  -> the per-user data folder (EM_DATA_ROOT_USER):
 *                                   macOS  ~/Library/Application Support/<EM_APP_DIRNAME>
 *                                   Linux  $XDG_DATA_HOME/<em_app_dirname lowercase>
 *                                          (~/.local/share/<name>)
 *   otherwise                    -> the working directory, untouched
 *                                   (EM_DATA_ROOT_CHECKOUT: `make run` and every
 *                                   test from a checkout, exactly as before)
 *
 * The first two create the folder and chdir into it. iOS keeps its own
 * launch set-up (em_platform_ios.m) and is always CHECKOUT here.
 *
 * Installed game data: <root>/assets, made from the player's disc by the
 * asset builder (the project's asset builder). After a build succeeds
 * the caller writes the release stamp <root>/assets/.em_assets_stamp
 * (em_data_root_write_stamp): "format <EM_ASSETS_FORMAT>". The check reads
 * it back and stats every file of the required-file list (compiled in).
 * Plain C, POSIX; no game logic.
 */
#ifndef EM_DATA_ROOT_H
#define EM_DATA_ROOT_H

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

/* The installed data's format (a stamp, so older data is rebuilt, not misread). Bump it whenever a change to the asset
 * builder (or the exporters it stands for) changes a file the game opens,
 * so that a player's older data is rebuilt instead of misread; a release
 * checklist should say when. */
#define EM_ASSETS_FORMAT 1

#define EM_ASSETS_STAMP_NAME ".em_assets_stamp"

typedef enum {
    EM_DATA_ROOT_CHECKOUT = 0,
    EM_DATA_ROOT_USER,
    EM_DATA_ROOT_EXPLICIT,
} EmDataRootKind;

typedef enum {
    EM_ASSETS_OK = 0,
    EM_ASSETS_MISSING,       /* no assets/ folder at all */
    EM_ASSETS_INCOMPLETE,    /* assets/ lacks files the game opens */
    EM_ASSETS_OUTDATED,      /* stamp absent (user/explicit roots) or another format */
} EmAssetsStatus;

typedef struct {
    EmAssetsStatus status;
    int  missing;            /* required files absent */
    int  required;           /* required files checked */
    int  stamp_format;       /* the stamp's format, 0 when there is none */
    char first_missing[256]; /* the first absent file, "" when none */
    char disc[1024];         /* the stamp's "disc" line (the last image used), "" when none */
} EmAssetsCheck;

/* Pick the data root and enter it (see above). 0, or -1 with a message on
 * stderr when the folder cannot be made or entered, or EM_DATA_ROOT_BUSY when
 * another running copy holds this data root (USER / EXPLICIT only: an
 * exclusive lock on <root>/.em_lock, held for the process's life and closed
 * on exec; the file records the holder's pid). Call first in main. */
#define EM_DATA_ROOT_BUSY (-2)
int em_data_root_enter(void);
/* The pid recorded by the copy holding the lock (after EM_DATA_ROOT_BUSY),
 * 0 when unknown. */
long em_data_root_lock_holder(void);

EmDataRootKind em_data_root_kind(void);

/* The root's absolute path ("" before em_data_root_enter). */
const char *em_data_root_path(void);

/* Running from an application bundle (macOS .app): the player's build. */
int em_data_root_in_bundle(void);

/* USER root launched without a terminal: stdout and stderr go to
 * <root>/<name>.log (the previous run's kept as <name>.prev.log).
 * A no-op otherwise. The path, or NULL when not redirected. */
const char *em_data_root_redirect_log(void);
const char *em_data_root_log_path(void);

/* Check the installed data in `assets_dir` (NULL = "assets", the data
 * root's). A CHECKOUT root needs no stamp: its assets are the developer's
 * own (freshness is the developer's concern). */
EmAssetsStatus em_data_root_check(const char *assets_dir, int need_stamp, EmAssetsCheck *out);

/* A one-line, player-facing description of a check ("" for OK). */
const char *em_data_root_status_text(const EmAssetsCheck *c, char *buf, size_t cap);

/* Write <assets_dir>/.em_assets_stamp for data just built from `disc`.
 * 0, or -1 when it cannot be written. */
int em_data_root_write_stamp(const char *assets_dir, const char *disc, const char *builder);

/* The compiled-in required-file list. */
int em_data_root_required_count(void);
const char *em_data_root_required(int i);

/* Remove a directory tree this program made (the setup's staging and
 * replaced folders). Refuses a relative path, "/" and the home folder.
 * 0, or -1 (the first failure's errno kept). */
int em_data_root_remove_tree(const char *abs_path);

#ifdef __cplusplus
}
#endif

#endif /* EM_DATA_ROOT_H */
