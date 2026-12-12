/*
 * Origin: extermination-port/src/platform/mac/em_mac_shell.h @ 61ae64aa
 * Status: needs-config
 * Adapt:  Set EM_APP_NAME (a string literal; define it before including, or edit the default below)
 *         to your game's name: it is the menu, alert and window title text. The API is game-free:
 *         install the menu bar once, route Quit through a handler, hand Finder-opened files to the
 *         app. Untested on a second game.
 * (PS2RecompLibrary copy: not compiled or tested here. See runtime/README_GRAPHICS.md.)
 */
/* em_mac_shell.h — the macOS application shell shared by the game window
 * (em_platform_mac.m) and the first-launch setup (em_app_mac.m): the menu bar
 * and the quit path. The quit path is the point: Dock Quit, logout and Cmd-Q all end in
 * em_mac_shell_request_quit so the frame loop can finish a memory-card write first.
 */
#ifndef EM_MAC_SHELL_H
#define EM_MAC_SHELL_H

/* The application name shown in menus, alerts and the window title. */
#ifndef EM_APP_NAME
#define EM_APP_NAME "Game"
#endif

#ifdef __cplusplus
extern "C" {
#endif

/* NSApp, its activation policy and the menu bar (application menu with
 * About / Hide / Quit, the Window menu with Full Screen). Idempotent. */
void em_mac_shell_install(int visible);

/* Quit (the menu's Quit, Cmd-Q). The handler decides (the setup window
 * stops its modal loop; the game asks for confirmation outside a checkout).
 * NULL restores the default: em_mac_shell_request_quit. */
void em_mac_shell_set_quit_handler(void (*handler)(void));

/* The game loop's quit request, read (and cleared) by em_window_poll. */
void em_mac_shell_request_quit(void);
int  em_mac_shell_take_quit(void);

/* A disc image handed to the app by Finder (dropped on its icon, or Open
 * With): the handler gets its path. NULL ignores them (the game running). */
void em_mac_shell_set_open_handler(void (*handler)(const char *path));

/* "Rebuild Game Data…" in the application menu (present outside a checkout):
 * enabled while a handler is set (the game running), which decides. */
void em_mac_shell_set_rebuild_handler(void (*handler)(void));

/* "Quit <EM_APP_NAME>? ..." — 1 when the player chose Quit. */
int em_mac_shell_confirm_quit(const char *detail);

#ifdef __cplusplus
}
#endif

#endif /* EM_MAC_SHELL_H */
