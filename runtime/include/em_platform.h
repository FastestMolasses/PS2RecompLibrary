/*
 * Origin: extermination-port/src/em_platform.h @ 61ae64aa
 * Status: needs-config
 * Adapt:  Rename the EM_ prefix if you like and edit em_headless()'s list of variables that
 *         imply a headless run (EM_*TEST, EM_CAPTURE*, EM_FRAME_TRACE, EM_RAND_TRACE,
 *         EM_STARTUP_CAPTURE_DIR); em_fast_flag is defined by the game's fast-forward module
 *         (define it as 0 if you have none); EM_KEY_ALT/CMD exist for this game's keyboard gait
 *         tiers.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_platform.h — cross-platform windowing + input for the Extermination
 * native port.
 *
 * Clean-room: implemented directly on each OS's native API (Cocoa on macOS,
 * Win32 on Windows, X11/Wayland on Linux). NO third-party libraries. The
 * implementation files live under src/platform/<os>/.
 *
 * The window owns a native surface that the graphics backend (em_gfx.h)
 * attaches to. The platform layer never talks to a GPU API directly.
 */
#ifndef EM_PLATFORM_H
#define EM_PLATFORM_H

#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct EmWindow EmWindow;

typedef enum {
    EM_EVENT_NONE = 0,
    EM_EVENT_QUIT,        /* window closed / app asked to quit */
    EM_EVENT_RESIZE,      /* width/height carry the new client size (points) */
    EM_EVENT_KEY_DOWN,    /* key carries an EmKey code */
    EM_EVENT_KEY_UP,
    EM_EVENT_FOCUS_LOST   /* the window stopped receiving keys (another app or
                           * window came to the front): keys held then never
                           * report their release, so the input model lets
                           * go of every key (em_input_handle_event) */
} EmEventType;

/* Platform-neutral key codes. Printable ASCII keys use their ASCII value;
 * non-printable keys use values >= 256 so they never collide. Extend as the
 * input map grows.
 *
 * EM_KEY_ALT and EM_KEY_CMD are MODIFIERS (Option/Alt and Command — on
 * Windows/Linux backends: Alt and the Super/Win key), delivered as
 * ordinary KEY_DOWN/KEY_UP events: modifier keys do not produce key events
 * on every OS (macOS reports them via flags-changed notifications), so each
 * platform layer must track each modifier's previous state and synthesize a
 * KEY_DOWN on press and a KEY_UP on release. Either left/right key
 * qualifies; the input model (em_input.c) uses them as the GAIT HOLD tiers
 * (em_input.h: Cmd = the WALK band, Option = the TURN/creep band). */
typedef enum {
    EM_KEY_UNKNOWN   = 0,
    EM_KEY_SPACE     = 32,
    EM_KEY_ESCAPE    = 256,
    EM_KEY_RETURN,
    EM_KEY_TAB,
    EM_KEY_BACKSPACE,
    EM_KEY_LEFT,
    EM_KEY_RIGHT,
    EM_KEY_UP,
    EM_KEY_DOWN,
    EM_KEY_ALT,
    EM_KEY_CMD
} EmKey;

typedef struct {
    EmEventType type;
    int         key;            /* for KEY_DOWN / KEY_UP */
    int         width, height;  /* for RESIZE (client size, points) */
} EmEvent;

/* Headless runs: automated tests and captures must never put a window on
 * screen or steal focus. True when EM_HEADLESS=1, or when EM_HEADLESS is
 * unset and any test/capture/trace switch is present (EM_*TEST, EM_CAPTURE*,
 * EM_FRAME_TRACE, EM_RAND_TRACE, EM_STARTUP_CAPTURE_DIR). EM_HEADLESS=0 forces a visible
 * window (for watching a test). The window object still exists so events,
 * the view and the gfx backend keep one code path; the backend renders to
 * an offscreen target of the same size instead of the window's drawable. */
extern char **environ;
static inline bool em_headless(void)
{
    const char *forced = getenv("EM_HEADLESS");
    if (forced && forced[0]) return forced[0] != '0';
    for (char **e = environ; e && *e; ++e) {
        const char *v = *e;
        if (v[0] != 'E' || v[1] != 'M' || v[2] != '_') continue;
        const char *eq = strchr(v, '=');
        size_t n = eq ? (size_t)(eq - v) : strlen(v);
        if ((n >= 7 && !strncmp(v + n - 4, "TEST", 4)) ||
            !strncmp(v, "EM_CAPTURE", 10) || !strncmp(v, "EM_FRAME_TRACE", 14) ||
            !strncmp(v, "EM_RAND_TRACE", 13) ||
            !strncmp(v, "EM_STARTUP_CAPTURE_DIR", 22))
            return true;
    }
    return false;
}

/* Silent audio output: true in headless runs, and when EM_MUTE=1 (a
 * developer variable for windowed runs, e.g. timing measurements, with other
 * audio playing). The audio device stays open and the game's mixer runs at
 * the device's pull cadence exactly as when audible, so nothing the game
 * computes or its timing changes; the backend only zeroes what the mixer
 * wrote before it reaches the speakers. */
extern int em_fast_flag;   /* the fast-forward phase of a playback (game/em_fast.h) */
static inline bool em_audio_muted(void)
{
    const char *m = getenv("EM_MUTE");
    return em_headless() || (m && m[0] == '1') || em_fast_flag;
}

/* Create a window. Returns NULL on failure. */
EmWindow *em_window_create(const char *title, int width, int height);
void      em_window_destroy(EmWindow *win);
/* Bring a window created hidden for a fast-forward start (EM_FAST_UNTIL,
 * game/em_fast.h) to the front. A no-op for a window already shown. */
void      em_window_show(EmWindow *win);

/* Drain one pending event into *out. Returns true if an event was produced,
 * false when the queue is empty for this iteration. Call in a loop each
 * frame:  while (em_window_poll(win, &ev)) { ... } */
bool em_window_poll(EmWindow *win, EmEvent *out);

/* Current drawable size in PIXELS (i.e. points * backing scale). The gfx
 * backend uses this to size its swapchain. */
void em_window_drawable_size(EmWindow *win, int *w, int *h);

/* Opaque native handle the gfx backend attaches to:
 *   macOS   -> NSView pointer (layer-backed; its layer is a CAMetalLayer); iOS -> the CAMetalLayer
 *   Windows -> planned: HWND. Skeleton today: src/platform/win returns NULL
 *   Linux   -> planned: Xlib Display+Window or wl_surface. Today the display-free layer returns NULL
 * The gfx backend for a platform knows how to interpret it. */
void *em_window_native_handle(EmWindow *win);

#ifdef __cplusplus
}
#endif

#endif /* EM_PLATFORM_H */
