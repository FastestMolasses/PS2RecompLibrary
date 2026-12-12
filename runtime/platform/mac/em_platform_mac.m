/*
 * Origin: extermination-port/src/platform/mac/em_platform_mac.m @ 61ae64aa
 * Status: needs-config
 * Adapt:  Cocoa window + event pump, complete. Set EM_APP_NAME (em_mac_shell.h) for the title,
 *         menus and alerts; adapt the EM_FAST_UNTIL hidden-start switch; the modifier-key synthesis
 *         (Option/Command as key events) serves this game's keyboard gait tiers. Needs
 *         em_data_root.h (the player's-build test, em_data_root_kind) and em_mac_shell.h, and a
 *         frame loop that calls em_mac_shell_take_quit through em_window_poll.
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_platform_mac.m — macOS windowing on Cocoa (AppKit).
 *
 * Clean-room, no third-party libraries; only Apple system frameworks
 * (Cocoa, QuartzCore). Manual reference counting (no ARC) — the few
 * long-lived objects (NSApplication, NSWindow, the content view, the
 * delegate) are retained on create and released on destroy.
 *
 * The content view is layer-backed with a CAMetalLayer so the Metal gfx
 * backend can render into it without the platform layer touching Metal.
 */
#import <Cocoa/Cocoa.h>
#import <QuartzCore/CAMetalLayer.h>
#include "em_platform.h"
#include "em_data_root.h"
#include "platform/mac/em_mac_shell.h"   /* EM_APP_NAME, the shell API */
#include <stdlib.h>

/* ---- the application shell (em_mac_shell.h) --------------------------- */
static volatile int s_quit_requested;
static void (*s_quit_handler)(void);

void em_mac_shell_request_quit(void) { s_quit_requested = 1; }
int em_mac_shell_take_quit(void)
{
    const int q = s_quit_requested;
    s_quit_requested = 0;
    return q;
}
void em_mac_shell_set_quit_handler(void (*handler)(void)) { s_quit_handler = handler; }

static void (*s_open_handler)(const char *);
void em_mac_shell_set_open_handler(void (*handler)(const char *path)) { s_open_handler = handler; }
static void (*s_rebuild_handler)(void);
void em_mac_shell_set_rebuild_handler(void (*handler)(void)) { s_rebuild_handler = handler; }

int em_mac_shell_confirm_quit(const char *detail)
{
    @autoreleasepool {
        NSAlert *a = [[[NSAlert alloc] init] autorelease];
        a.messageText = @"Quit " EM_APP_NAME "?";
        a.informativeText = detail ? [NSString stringWithUTF8String:detail]
                                   : @"Progress since your last save will be lost.";
        [a addButtonWithTitle:@"Quit"];
        [a addButtonWithTitle:@"Cancel"];
        return [a runModal] == NSAlertFirstButtonReturn;
    }
}

/* The menu items' target. */
@interface EmShellTarget : NSObject
@end
@implementation EmShellTarget
- (void)quit:(id)sender
{
    (void)sender;
    if (s_quit_handler) s_quit_handler();
    else em_mac_shell_request_quit();
}
- (void)rebuild:(id)sender
{
    (void)sender;
    if (s_rebuild_handler) s_rebuild_handler();
}
- (BOOL)validateMenuItem:(NSMenuItem *)item
{
    if (item.action == @selector(rebuild:)) return s_rebuild_handler != NULL;
    return YES;
}
@end

/* Dock "Quit", logout and shutdown arrive as -applicationShouldTerminate:.
 * With the game running the answer is "later": the frame loop quits through
 * its gate (a save in progress finishes first, em_frame_set_quit_gate) and
 * the process ends when main returns, which lets the logout go on. Without
 * it (the setup window) the process ends at once; the setup's builder
 * helper is stopped at exit. */
static int s_game_window;

@interface EmAppDelegate : NSObject <NSApplicationDelegate>
@end
@implementation EmAppDelegate
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender
{
    (void)sender;
    if (!s_game_window) return NSTerminateNow;
    em_mac_shell_request_quit();
    return NSTerminateLater;
}
- (void)application:(NSApplication *)app openURLs:(NSArray<NSURL *> *)urls
{
    (void)app;
    if (s_open_handler && urls.count && urls[0].isFileURL) s_open_handler(urls[0].fileSystemRepresentation);
}
@end

static NSMenuItem *add_item(NSMenu *menu, NSString *title, SEL action, NSString *key,
                            NSEventModifierFlags mods, id target)
{
    NSMenuItem *it = [menu addItemWithTitle:title action:action keyEquivalent:key];
    it.keyEquivalentModifierMask = mods;
    if (target) it.target = target;
    return it;
}

void em_mac_shell_install(int visible)
{
    static int installed;
    @autoreleasepool {
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:visible ? NSApplicationActivationPolicyRegular
                                           : NSApplicationActivationPolicyProhibited];
        if (installed) return;
        installed = 1;
        static EmShellTarget *target;
        static EmAppDelegate *delegate;
        target = [[EmShellTarget alloc] init];
        delegate = [[EmAppDelegate alloc] init];
        NSApp.delegate = delegate;
        NSString *name = @EM_APP_NAME;
        NSMenu *bar = [[[NSMenu alloc] initWithTitle:@""] autorelease];

        /* The application menu. Hide and Minimize have no Command shortcut:
         * Command is a game key (the keyboard map's walk hold, em_input.h),
         * so Command with a game key (H is the right stick, M is free but
         * next to it) must not hide the game. Quit keeps Cmd-Q, behind a
         * confirmation outside a checkout. */
        NSMenuItem *appItem = [[[NSMenuItem alloc] initWithTitle:@"" action:NULL keyEquivalent:@""] autorelease];
        NSMenu *app = [[[NSMenu alloc] initWithTitle:name] autorelease];
        add_item(app, [@"About " stringByAppendingString:name], @selector(orderFrontStandardAboutPanel:), @"", 0, nil);
        [app addItem:[NSMenuItem separatorItem]];
        /* The player's app only (a checkout makes its data with setup_assets.py). */
        if (em_data_root_kind() != EM_DATA_ROOT_CHECKOUT) {
            add_item(app, @"Rebuild Game Data…", @selector(rebuild:), @"", 0, target);
            [app addItem:[NSMenuItem separatorItem]];
        }
        add_item(app, [@"Hide " stringByAppendingString:name], @selector(hide:), @"", 0, nil);
        add_item(app, @"Hide Others", @selector(hideOtherApplications:), @"", 0, nil);
        add_item(app, @"Show All", @selector(unhideAllApplications:), @"", 0, nil);
        [app addItem:[NSMenuItem separatorItem]];
        add_item(app, [@"Quit " stringByAppendingString:name], @selector(quit:), @"q",
                 NSEventModifierFlagCommand, target);
        appItem.submenu = app;
        [bar addItem:appItem];

        NSMenuItem *winItem = [[[NSMenuItem alloc] initWithTitle:@"" action:NULL keyEquivalent:@""] autorelease];
        NSMenu *win = [[[NSMenu alloc] initWithTitle:@"Window"] autorelease];
        add_item(win, @"Minimize", @selector(performMiniaturize:), @"", 0, nil);
        add_item(win, @"Zoom", @selector(performZoom:), @"", 0, nil);
        [win addItem:[NSMenuItem separatorItem]];
        add_item(win, @"Enter Full Screen", @selector(toggleFullScreen:), @"f",
                 NSEventModifierFlagCommand | NSEventModifierFlagControl, nil);
        winItem.submenu = win;
        [bar addItem:winItem];

        NSApp.mainMenu = bar;
        NSApp.windowsMenu = win;
        [NSApp finishLaunching];
    }
}

/* ---- content view: backed by a CAMetalLayer -------------------------- */
@interface EmContentView : NSView
@end
@implementation EmContentView
- (CALayer *)makeBackingLayer { return [CAMetalLayer layer]; }
- (BOOL)wantsUpdateLayer      { return YES; }
- (BOOL)acceptsFirstResponder { return YES; }
- (BOOL)isFlipped             { return YES; }
/* Consume ALL key events at the view. em_window_poll reads key events off
 * the queue itself; the [NSApp sendEvent:] forward exists only so Cocoa
 * housekeeping (menu key equivalents, window focus, IME bookkeeping) keeps
 * working. NSView's default -keyDown: forwards unhandled keys up the
 * responder chain, where NSWindow's "no responder" path calls NSBeep() —
 * i.e. the system alert sound on EVERY game key press/hold (repeats
 * included). Overriding both as no-ops terminates the chain here, for
 * mapped and unmapped keys alike, without touching the key-equivalent
 * path (Cmd-Q etc. are routed by -sendEvent: before -keyDown:). */
- (void)keyDown:(NSEvent *)event { (void)event; }
- (void)keyUp:(NSEvent *)event   { (void)event; }
@end

/* ---- window delegate: close requests, focus, full screen --------------- */
@interface EmWindowDelegate : NSObject <NSWindowDelegate>
@property(nonatomic) BOOL shouldClose;
@property(nonatomic) BOOL focusLost;
@property(nonatomic) BOOL remember;   /* keep the full-screen choice (shown windows) */
@end
@implementation EmWindowDelegate
- (BOOL)windowShouldClose:(NSWindow *)sender { (void)sender; self.shouldClose = YES; return NO; }
- (void)windowDidResignKey:(NSNotification *)n { (void)n; self.focusLost = YES; }
- (void)windowDidEnterFullScreen:(NSNotification *)n
{
    (void)n;
    [NSCursor setHiddenUntilMouseMoves:YES];
    if (self.remember) [[NSUserDefaults standardUserDefaults] setBool:YES forKey:@"EmFullScreen"];
}
- (void)windowDidExitFullScreen:(NSNotification *)n
{
    (void)n;
    if (self.remember) [[NSUserDefaults standardUserDefaults] setBool:NO forKey:@"EmFullScreen"];
}
@end

/* Outside a checkout (the player's app, or EM_DATA_DIR) quitting asks first. */
static int player_build(void) { return em_data_root_kind() != EM_DATA_ROOT_CHECKOUT; }

static void game_quit(void)
{
    if (!player_build() || em_mac_shell_confirm_quit(NULL)) em_mac_shell_request_quit();
}

struct EmWindow {
    NSWindow         *window;
    EmContentView    *view;
    EmWindowDelegate *delegate;
    bool              altDown;   /* last seen Option/Alt state (flagsChanged) */
    bool              cmdDown;   /* last seen Command state (flagsChanged) */
    bool              hidden;    /* created hidden (headless or a fast start) */
    id                awake;     /* NSProcessInfo activity: no display sleep while
                                  * the game is in front (a controller's input is not
                                  * user activity to macOS) */
};

static void keep_awake(EmWindow *w, bool on)
{
    if (on && !w->awake) {
        w->awake = [[[NSProcessInfo processInfo]
            beginActivityWithOptions:NSActivityIdleDisplaySleepDisabled | NSActivityUserInitiated
                              reason:@"Playing " EM_APP_NAME] retain];
    } else if (!on && w->awake) {
        [[NSProcessInfo processInfo] endActivity:w->awake];
        [w->awake release];
        w->awake = nil;
    }
}

static int map_key(NSEvent *ev)
{
    /* macOS virtual key codes -> EmKey for the non-printable keys. */
    switch (ev.keyCode) {
        case 53:  return EM_KEY_ESCAPE;
        case 49:  return EM_KEY_SPACE;
        case 36:  return EM_KEY_RETURN;
        case 76:  return EM_KEY_RETURN;   /* keypad enter */
        case 48:  return EM_KEY_TAB;
        case 51:  return EM_KEY_BACKSPACE; /* "delete" — chars gives 0x7F,
                                            * outside the printable window */
        case 123: return EM_KEY_LEFT;
        case 124: return EM_KEY_RIGHT;
        case 126: return EM_KEY_UP;
        case 125: return EM_KEY_DOWN;
        default:  break;
    }
    /* Letters and digits by POSITION (the US layout's key at that place),
     * not by the character the layout gives: the keyboard map is a pad
     * layout (WASD the left stick, IJKL the face buttons, em_input.c), so on
     * AZERTY, QWERTZ or Dvorak the same physical keys play the same buttons.
     * The ANSI virtual key codes (Apple's kVK_ANSI_*; fixed since the first
     * Macs) index this table. */
    static const char ansi[0x33] = {
        [0x00] = 'a', [0x01] = 's', [0x02] = 'd', [0x03] = 'f', [0x04] = 'h', [0x05] = 'g',
        [0x06] = 'z', [0x07] = 'x', [0x08] = 'c', [0x09] = 'v', [0x0B] = 'b', [0x0C] = 'q',
        [0x0D] = 'w', [0x0E] = 'e', [0x0F] = 'r', [0x10] = 'y', [0x11] = 't', [0x12] = '1',
        [0x13] = '2', [0x14] = '3', [0x15] = '4', [0x16] = '6', [0x17] = '5', [0x19] = '9',
        [0x1A] = '7', [0x1C] = '8', [0x1D] = '0', [0x1F] = 'o', [0x20] = 'u', [0x22] = 'i',
        [0x23] = 'p', [0x25] = 'l', [0x26] = 'j', [0x28] = 'k', [0x2D] = 'n', [0x2E] = 'm',
    };
    if (ev.keyCode < sizeof ansi && ansi[ev.keyCode]) return ansi[ev.keyCode];
    /* Other printable keys: per the EmKey contract they carry their ASCII
     * value. Use the layout-resolved character (ignoring modifiers) and fold
     * letters to lowercase so 'A' and 'a' are the same key to the game. */
    NSString *chars = ev.charactersIgnoringModifiers;
    if (chars.length > 0) {
        unichar c = [chars characterAtIndex:0];
        if (c >= 'A' && c <= 'Z') c = (unichar)(c - 'A' + 'a');
        if (c >= 32 && c < 127) return (int)c;
    }
    return EM_KEY_UNKNOWN;
}

EmWindow *em_window_create(const char *title, int width, int height)
{
    @autoreleasepool {
        /* EM_FAST_UNTIL (game/em_fast.h): the window waits, hidden, for the
         * switch (em_window_show) like a headless one. */
        const char *fast = getenv("EM_FAST_UNTIL");
        const bool headless = em_headless();
        const bool hidden = headless || (fast && fast[0]);
        /* Headless test/capture runs: no Dock icon, no activation, no window
         * on screen (the gfx backend renders offscreen). The menu bar is
         * installed either way (it is not drawn while prohibited). */
        em_mac_shell_install(!hidden);
        em_mac_shell_set_quit_handler(game_quit);

        NSRect frame = NSMakeRect(0, 0, width, height);
        NSUInteger style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable |
                           NSWindowStyleMaskResizable | NSWindowStyleMaskMiniaturizable;
        NSWindow *window = [[NSWindow alloc] initWithContentRect:frame
                                                       styleMask:style
                                                         backing:NSBackingStoreBuffered
                                                           defer:NO];
        if (!window) return NULL;
        [window setTitle:[NSString stringWithUTF8String:(player_build() ? EM_APP_NAME
                                                          : title ? title : EM_APP_NAME)]];
        window.collectionBehavior |= NSWindowCollectionBehaviorFullScreenPrimary;

        EmContentView *view = [[EmContentView alloc] initWithFrame:frame];
        [view setWantsLayer:YES];   /* triggers makeBackingLayer -> CAMetalLayer */

        EmWindowDelegate *del = [[EmWindowDelegate alloc] init];

        [window setContentView:view];
        [window makeFirstResponder:view];
        [window setDelegate:del];
        [window center];
        [window setAcceptsMouseMovedEvents:YES];
        /* A shown window keeps its place, size and full-screen choice from
         * the last run (the app's defaults); hidden test windows never do. */
        if (!hidden) {
            [window setFrameAutosaveName:@"EmGameWindow"];
            del.remember = YES;
            [window makeKeyAndOrderFront:nil];
            [NSApp activateIgnoringOtherApps:YES];
            if ([[NSUserDefaults standardUserDefaults] boolForKey:@"EmFullScreen"])
                [window toggleFullScreen:nil];
        }

        EmWindow *w = (EmWindow *)calloc(1, sizeof(EmWindow));
        w->window   = [window retain];
        w->view     = [view retain];
        w->delegate = [del retain];
        w->hidden   = hidden;
        s_game_window = 1;
        return w;
    }
}

void em_window_show(EmWindow *w)
{
    if (!w || em_headless()) return;
    @autoreleasepool {
        [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
        [w->window setFrameAutosaveName:@"EmGameWindow"];
        w->delegate.remember = YES;
        [w->window makeKeyAndOrderFront:nil];
        [NSApp activateIgnoringOtherApps:YES];
        w->hidden = false;
    }
}

void em_window_destroy(EmWindow *w)
{
    if (!w) return;
    em_mac_shell_set_quit_handler(NULL);
    keep_awake(w, false);
    s_game_window = 0;
    @autoreleasepool {
        [w->window setDelegate:nil];
        [w->window close];
        [w->delegate release];
        [w->view release];
        [w->window release];
    }
    free(w);
}

bool em_window_poll(EmWindow *w, EmEvent *out)
{
    if (!w || !out) return false;

    if (w->delegate.shouldClose) {
        w->delegate.shouldClose = NO;
        if (!player_build() || em_mac_shell_confirm_quit(NULL)) {
            out->type = EM_EVENT_QUIT;
            return true;
        }
    }
    if (em_mac_shell_take_quit()) {
        out->type = EM_EVENT_QUIT;
        return true;
    }
    if (w->delegate.focusLost) {
        w->delegate.focusLost = NO;
        w->altDown = w->cmdDown = false;
        out->type = EM_EVENT_FOCUS_LOST;
        return true;
    }
    if (!w->hidden) keep_awake(w, NSApp.isActive && w->window.isVisible && !w->window.isMiniaturized);

    for (;;) {
        @autoreleasepool {
            NSEvent *ev = [NSApp nextEventMatchingMask:NSEventMaskAny
                                             untilDate:[NSDate distantPast]
                                                inMode:NSDefaultRunLoopMode
                                               dequeue:YES];
            if (!ev) return false;

            EmEventType type = EM_EVENT_NONE;
            int key = 0;
            if (ev.type == NSEventTypeKeyDown && !ev.isARepeat) {
                type = EM_EVENT_KEY_DOWN;
                key  = map_key(ev);
                [NSCursor setHiddenUntilMouseMoves:YES];
                /* The player's build: Escape leaves full screen, or asks
                 * whether to quit (the PS2 has no Escape; in a checkout it
                 * quits at once, em_frame.c). Command shortcuts go to the
                 * menu, not the game, there too. */
                if (key == EM_KEY_ESCAPE && player_build() &&
                    !(ev.modifierFlags & NSEventModifierFlagCommand)) {
                    if (w->window.styleMask & NSWindowStyleMaskFullScreen)
                        [w->window toggleFullScreen:nil];
                    else
                        game_quit();
                    continue;
                }
            } else if (ev.type == NSEventTypeKeyUp && map_key(ev) == EM_KEY_ESCAPE && player_build()) {
                continue;
            } else if (ev.type == NSEventTypeKeyUp) {
                type = EM_EVENT_KEY_UP;
                key  = map_key(ev);
            } else if (ev.type == NSEventTypeFlagsChanged) {
                /* Modifiers never arrive as keyDown/keyUp — synthesize the
                 * EM_KEY_ALT / EM_KEY_CMD transitions the contract promises
                 * (the input model's gait-hold tiers, em_platform.h).
                 * Edge-detect against the last seen state so the L/R keys
                 * and unrelated modifier churn don't emit duplicates; at
                 * most one transition per flagsChanged event (Option wins
                 * the tie; the other edge surfaces on the next event). */
                bool alt = (ev.modifierFlags & NSEventModifierFlagOption) != 0;
                bool cmd = (ev.modifierFlags & NSEventModifierFlagCommand) != 0;
                if (alt != w->altDown) {
                    w->altDown = alt;
                    type = alt ? EM_EVENT_KEY_DOWN : EM_EVENT_KEY_UP;
                    key  = EM_KEY_ALT;
                } else if (cmd != w->cmdDown) {
                    w->cmdDown = cmd;
                    type = cmd ? EM_EVENT_KEY_DOWN : EM_EVENT_KEY_UP;
                    key  = EM_KEY_CMD;
                }
            }

            [NSApp sendEvent:ev];

            if (type != EM_EVENT_NONE) {
                out->type = type;
                out->key  = key;
                return true;
            }
            /* not a key event — keep draining */
        }
    }
}

void em_window_drawable_size(EmWindow *w, int *outW, int *outH)
{
    if (!w) { if (outW) *outW = 0; if (outH) *outH = 0; return; }
    NSSize sz = w->view.bounds.size;
    CGFloat scale = w->window.backingScaleFactor;
    if (scale <= 0) scale = 1.0;
    if (outW) *outW = (int)(sz.width  * scale);
    if (outH) *outH = (int)(sz.height * scale);
}

void *em_window_native_handle(EmWindow *w)
{
    return w ? (void *)w->view : NULL;
}
