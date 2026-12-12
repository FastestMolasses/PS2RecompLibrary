/*
 * Origin: extermination-port/src/platform/mac/em_app_mac.m @ 61ae64aa
 * Status: reference
 * Adapt:  The macOS app shell around a disc-derived-data game: a first-launch setup window (choose
 *         or drop a disc image, progress bar, retry, show log/data folder), a headless setup
 *         (EM_SETUP_DISC), "Rebuild Game Data..." (confirm, quit, execv relaunch with
 *         EM_SETUP_REBUILD=1), a "game stopped" alert with the log tail, and an "already open"
 *         alert that activates the copy holding the data-root lock. Depends on files that are NOT
 *         in the library: em_app.h (the six em_app_* entry points defined here), em_data_install.h
 *         (em_data_install(disc, progress, ud, err, cap): the asset build) and em_disc_check.h
 *         (em_disc_check(path, expected_boot_elf, &EmDiscInfo): recognises the right disc image).
 *         Write those for your game; set EM_APP_NAME; reword the player-facing strings. The
 *         em_app_* sequence main uses: em_data_root_enter, em_app_ensure_data (0 play, 1 quit, <0
 *         fail), game, then em_app_rebuild_requested / em_app_relaunch_for_rebuild on exit.
 * (PS2RecompLibrary copy: not compiled or tested here. See runtime/README_GRAPHICS.md.)
 */
/* em_app_mac.m — the macOS application shell (em_app.h): the first-launch
 * setup window, the headless setup, and the "game stopped" alert.
 * Cocoa only, manual reference counting (no ARC), like
 * em_platform_mac.m.
 *
 * The setup window runs as a modal session before the game window exists;
 * the build runs on a background thread (em_data_install) and reports to the
 * window through the main queue.
 */
#import <Cocoa/Cocoa.h>
#include "em_app.h"
#include "em_data_install.h"
#include "em_data_root.h"
#include "em_disc_check.h"
#include "em_platform.h"
#include "platform/mac/em_mac_shell.h"

#include <errno.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static NSString *ns(const char *s) { return [NSString stringWithUTF8String:s ? s : ""]; }

/* The last lines of the log (redirected in the player's build). */
static NSString *log_tail(int lines)
{
    const char *path = em_data_root_log_path();
    if (!path) return nil;
    NSString *text = [NSString stringWithContentsOfFile:ns(path) encoding:NSUTF8StringEncoding error:nil];
    if (!text) return nil;
    NSArray *all = [text componentsSeparatedByString:@"\n"];
    NSMutableArray *keep = [NSMutableArray array];
    for (NSInteger i = (NSInteger)all.count - 1; i >= 0 && (int)keep.count < lines; --i) {
        NSString *l = all[(NSUInteger)i];
        if (l.length) [keep insertObject:l atIndex:0];
    }
    return [keep componentsJoinedByString:@"\n"];
}

static void reveal(const char *path)
{
    if (!path || !path[0]) return;
    NSURL *url = [NSURL fileURLWithPath:ns(path)];
    [[NSWorkspace sharedWorkspace] activateFileViewerSelectingURLs:@[ url ]];
}

/* ---- the setup window ------------------------------------------------- */
/* SETUP_CANCEL: a rebuild's Cancel (or its close button): play with the data
 * already there. */
enum { SETUP_QUIT = 0, SETUP_DONE = 1, SETUP_CANCEL = 2 };

/* The content view takes a disc image dropped on the window. */
@interface EmDropView : NSView
@property(nonatomic, assign) id owner;   /* EmSetup, which outlives the view's use */
@end

@interface EmSetup : NSObject <NSWindowDelegate>
@property(nonatomic, retain) NSWindow *window;
@property(nonatomic, retain) NSTextField *intro, *discField, *status, *stepLabel;
@property(nonatomic, retain) NSProgressIndicator *bar;
@property(nonatomic, retain) NSButton *chooseButton, *buildButton, *quitButton, *logButton, *folderButton;
@property(nonatomic, copy) NSString *disc;
@property(nonatomic) BOOL building, discOK, rebuild;
@end

static EmSetup *s_setup;

@implementation EmDropView
- (NSDragOperation)draggingEntered:(id<NSDraggingInfo>)info
{
    NSArray *urls = [info.draggingPasteboard readObjectsForClasses:@[ [NSURL class] ]
                                                           options:@{NSPasteboardURLReadingFileURLsOnlyKey : @YES}];
    return urls.count == 1 && !s_setup.building ? NSDragOperationCopy : NSDragOperationNone;
}
- (BOOL)performDragOperation:(id<NSDraggingInfo>)info
{
    NSArray *urls = [info.draggingPasteboard readObjectsForClasses:@[ [NSURL class] ]
                                                           options:@{NSPasteboardURLReadingFileURLsOnlyKey : @YES}];
    if (urls.count != 1 || s_setup.building) return NO;
    [self.owner performSelector:@selector(useDisc:) withObject:((NSURL *)urls[0]).path];
    return YES;
}
@end

static void setup_open_handler(const char *path)
{
    if (s_setup && !s_setup.building && path) [s_setup performSelector:@selector(useDisc:) withObject:ns(path)];
}

static void setup_quit_handler(void)
{
    EmSetup *s = s_setup;
    if (!s) return;
    if (s.building && !em_mac_shell_confirm_quit("The game data is being made; quitting stops it. "
                                                 "The next launch starts it again."))
        return;
    if (s.building) exit(0);   /* the builder's helper process is stopped at exit */
    [NSApp stopModalWithCode:SETUP_QUIT];
}

/* The Quit / Cancel button and the close button: a rebuild goes back to the
 * game (the data there is fine); a first setup quits. */
static void setup_cancel(void)
{
    EmSetup *s = s_setup;
    if (!s) return;
    if (s.rebuild && !s.building) [NSApp stopModalWithCode:SETUP_CANCEL];
    else setup_quit_handler();
}

static NSTextField *label(NSRect r, NSString *text, CGFloat size, BOOL bold)
{
    NSTextField *t = [NSTextField wrappingLabelWithString:text];
    t.frame = r;
    t.font = bold ? [NSFont boldSystemFontOfSize:size] : [NSFont systemFontOfSize:size];
    t.selectable = YES;
    return t;
}

static NSButton *button(NSRect r, NSString *title, id target, SEL action)
{
    NSButton *b = [NSButton buttonWithTitle:title target:target action:action];
    b.frame = r;
    return b;
}

@implementation EmSetup
- (instancetype)initWithCheck:(const EmAssetsCheck *)check rebuild:(BOOL)rebuild
{
    if (!(self = [super init])) return nil;
    self.rebuild = rebuild;
    const CGFloat W = 620, H = 380;
    NSWindow *w = [[[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, W, H)
                                               styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                                                 backing:NSBackingStoreBuffered
                                                   defer:NO] autorelease];
    w.title = @EM_APP_NAME " Setup";
    w.delegate = self;
    w.releasedWhenClosed = NO;
    self.window = w;
    EmDropView *drop = [[[EmDropView alloc] initWithFrame:NSMakeRect(0, 0, W, H)] autorelease];
    drop.owner = self;
    [drop registerForDraggedTypes:@[ NSPasteboardTypeFileURL ]];
    w.contentView = drop;
    NSView *v = w.contentView;

    [v addSubview:label(NSMakeRect(24, H - 52, W - 48, 26),
                        rebuild ? @"Rebuild the game data from your disc" : @"Make the game data from your disc", 17,
                        YES)];

    char what[512];
    em_data_root_status_text(check, what, sizeof what);
    NSString *why = check->status == EM_ASSETS_MISSING || check->status == EM_ASSETS_OK
                        ? @""
                        : [ns(what) stringByAppendingString:@"\n\n"];
    NSString *intro = rebuild && check->status == EM_ASSETS_OK
        ? [NSString stringWithFormat:
              @"The game data is made again from your disc image, replacing the data in %@. The data there "
              @"stays in use until the new data is complete, and your saves are kept. Choose the disc image "
              @"(.iso) of your disc, or drop it on this window. Cancel goes back to the "
              @"game with the data you have.",
              ns(em_data_root_path())]
        : [NSString stringWithFormat:
        @"%@This app contains no game data. It makes it once from your own copy of the game "
        @"(PlayStation 2): choose a disc image (.iso) of your disc, or drop it on "
        @"this window. The image is only read, never changed, and is not needed after setup. The game data "
        @"and your saves are kept in %@.",
        why, ns(em_data_root_path())];
    self.intro = label(NSMakeRect(24, H - 170, W - 48, 110), intro, 13, NO);
    [v addSubview:self.intro];

    self.discField = label(NSMakeRect(24, H - 214, W - 230, 34), @"No disc image chosen.", 12, NO);
    self.discField.lineBreakMode = NSLineBreakByTruncatingMiddle;
    self.discField.maximumNumberOfLines = 2;
    [v addSubview:self.discField];
    self.chooseButton = button(NSMakeRect(W - 200, H - 210, 176, 32), @"Choose Disc Image…", self,
                               @selector(choose:));
    [v addSubview:self.chooseButton];

    self.status = label(NSMakeRect(24, H - 282, W - 48, 60), @"", 12, NO);
    [v addSubview:self.status];

    NSProgressIndicator *bar = [[[NSProgressIndicator alloc] initWithFrame:NSMakeRect(24, 92, W - 48, 20)]
        autorelease];
    bar.style = NSProgressIndicatorStyleBar;
    bar.indeterminate = NO;
    bar.minValue = 0;
    bar.maxValue = 1;
    bar.hidden = YES;
    self.bar = bar;
    [v addSubview:bar];
    self.stepLabel = label(NSMakeRect(24, 64, W - 48, 22), @"", 11, NO);
    self.stepLabel.textColor = NSColor.secondaryLabelColor;
    self.stepLabel.lineBreakMode = NSLineBreakByTruncatingTail;
    self.stepLabel.maximumNumberOfLines = 1;
    [v addSubview:self.stepLabel];

    self.folderButton = button(NSMakeRect(20, 16, 170, 32), @"Show Data Folder", self, @selector(showFolder:));
    [v addSubview:self.folderButton];
    self.logButton = button(NSMakeRect(194, 16, 110, 32), @"Show Log", self, @selector(showLog:));
    self.logButton.hidden = YES;
    [v addSubview:self.logButton];
    self.quitButton = button(NSMakeRect(W - 290, 16, 100, 32), rebuild ? @"Cancel" : @"Quit", self,
                             @selector(quit:));
    self.quitButton.keyEquivalent = @"\033";
    [v addSubview:self.quitButton];
    self.buildButton = button(NSMakeRect(W - 186, 16, 166, 32), rebuild ? @"Rebuild Game Data" : @"Make Game Data",
                              self, @selector(build:));
    self.buildButton.keyEquivalent = @"\r";
    self.buildButton.enabled = NO;
    [v addSubview:self.buildButton];

    /* The image the last build used, when it is still there. */
    if (check->disc[0] && [[NSFileManager defaultManager] fileExistsAtPath:ns(check->disc)])
        [self useDisc:ns(check->disc)];
    [w center];
    return self;
}

- (void)dealloc
{
    [_window release];
    [_intro release];
    [_discField release];
    [_status release];
    [_stepLabel release];
    [_bar release];
    [_chooseButton release];
    [_buildButton release];
    [_quitButton release];
    [_logButton release];
    [_folderButton release];
    [_disc release];
    [super dealloc];
}

- (void)setStatusText:(NSString *)text error:(BOOL)error
{
    self.status.stringValue = text ? text : @"";
    self.status.textColor = error ? NSColor.systemRedColor : NSColor.labelColor;
}

- (void)useDisc:(NSString *)path
{
    self.disc = path;
    self.discField.stringValue = path;
    EmDiscInfo info;
    const char *elf = getenv("EM_DISC_ELF");
    self.discOK = em_disc_check(path.fileSystemRepresentation, elf, &info) == EM_DISC_OK;
    [self setStatusText:ns(info.message) error:!self.discOK];
    self.buildButton.enabled = self.discOK;
    self.logButton.hidden = YES;
}

- (void)choose:(id)sender
{
    (void)sender;
    NSOpenPanel *p = [NSOpenPanel openPanel];
    p.title = @"Choose your disc image";
    p.message = @"Choose the .iso disc image of your disc (or drop it on the setup window).";
    p.canChooseDirectories = NO;
    p.allowsMultipleSelection = NO;
    if ([p runModal] == NSModalResponseOK && p.URL) [self useDisc:p.URL.path];
}

- (void)showFolder:(id)sender
{
    (void)sender;
    [[NSWorkspace sharedWorkspace] openURL:[NSURL fileURLWithPath:ns(em_data_root_path())]];
}

- (void)showLog:(id)sender
{
    (void)sender;
    reveal(em_data_root_log_path());
}

- (void)quit:(id)sender
{
    (void)sender;
    setup_cancel();
}

- (BOOL)windowShouldClose:(NSWindow *)sender
{
    (void)sender;
    setup_cancel();
    return NO;
}

static void on_progress(int done, int total, const char *step, void *ud)
{
    (void)ud;
    NSString *s = ns(step);
    dispatch_async(dispatch_get_main_queue(), ^{
        EmSetup *me = s_setup;
        if (!me) return;
        me.bar.maxValue = total > 0 ? total : 1;
        me.bar.doubleValue = total > 0 ? done : 0;
        me.stepLabel.stringValue = total > 0 && done < total
            ? [NSString stringWithFormat:@"Step %d of %d: %@", done + 1, total, s]
            : s;
    });
}

- (void)build:(id)sender
{
    (void)sender;
    if (!self.discOK || self.building) return;
    self.building = YES;
    self.buildButton.enabled = NO;
    self.chooseButton.enabled = NO;
    self.logButton.hidden = YES;
    self.bar.hidden = NO;
    self.bar.doubleValue = 0;
    [self setStatusText:@"Making the game data. This takes a while; you can leave it running." error:NO];
    NSString *disc = [[self.disc copy] autorelease];
    [NSThread detachNewThreadWithBlock:^{
        char err[1024] = {0};
        const int rc = em_data_install(disc.fileSystemRepresentation, on_progress, NULL, err, sizeof err);
        NSString *e = ns(err);
        dispatch_async(dispatch_get_main_queue(), ^{
            EmSetup *me = s_setup;
            if (!me) return;
            me.building = NO;
            if (rc == 0) {
                me.bar.doubleValue = me.bar.maxValue;
                me.stepLabel.stringValue = @"";
                [me setStatusText:@"Done. Starting the game…" error:NO];
                [NSApp stopModalWithCode:SETUP_DONE];
            } else {
                me.bar.hidden = YES;
                me.stepLabel.stringValue = @"";
                [me setStatusText:e error:YES];
                me.logButton.hidden = em_data_root_log_path() == NULL;
                me.chooseButton.enabled = YES;
                me.buildButton.enabled = me.discOK;
                me.buildButton.title = @"Try Again";
            }
        });
    }];
}
@end

/* EM_SETUP_SNAPSHOT=<file.png>: draw the setup window into a PNG without
 * showing it (the window is never ordered in), then quit. For checking the
 * layout headlessly; EM_SETUP_SNAPSHOT_DISC=<image> chooses that image first. */
static int snapshot(EmSetup *s, const char *png)
{
    const char *disc = getenv("EM_SETUP_SNAPSHOT_DISC");
    if (disc && disc[0]) [s useDisc:ns(disc)];
    /* EM_SETUP_SNAPSHOT_STATE=progress: the window as a build shows it. */
    const char *state = getenv("EM_SETUP_SNAPSHOT_STATE");
    if (state && !strcmp(state, "progress")) {
        s.bar.hidden = NO;
        s.bar.maxValue = 100;
        s.bar.doubleValue = 40;
        s.stepLabel.stringValue = @"Step 41 of 100: a build step";
        [s setStatusText:@"Making the game data. This takes a while; you can leave it running." error:NO];
        s.buildButton.enabled = NO;
        s.chooseButton.enabled = NO;
    }
    const char *dark = getenv("EM_SETUP_SNAPSHOT_DARK");
    s.window.appearance = [NSAppearance appearanceNamed:dark && dark[0] == '1' ? NSAppearanceNameDarkAqua
                                                                               : NSAppearanceNameAqua];
    NSView *v = s.window.contentView.superview ? s.window.contentView.superview : s.window.contentView;
    [v layoutSubtreeIfNeeded];
    [v displayIfNeeded];
    NSBitmapImageRep *rep = [v bitmapImageRepForCachingDisplayInRect:v.bounds];
    [v cacheDisplayInRect:v.bounds toBitmapImageRep:rep];
    NSData *data = [rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}];
    const int ok = [data writeToFile:ns(png) atomically:YES];
    printf("setup: snapshot %s %s\n", png, ok ? "written" : "FAILED");
    return ok ? 0 : 1;
}

static int run_setup_window(const EmAssetsCheck *check, int rebuild)
{
    @autoreleasepool {
        const char *png = getenv("EM_SETUP_SNAPSHOT");
        const int snap = png && png[0];
        em_mac_shell_install(!snap);
        s_setup = [[EmSetup alloc] initWithCheck:check rebuild:rebuild ? YES : NO];
        int code;
        if (snap) {
            code = snapshot(s_setup, png) == 0 ? SETUP_QUIT : -1;
        } else {
            em_mac_shell_set_quit_handler(setup_quit_handler);
            em_mac_shell_set_open_handler(setup_open_handler);
            [NSApp activateIgnoringOtherApps:YES];
            [s_setup.window makeKeyAndOrderFront:nil];
            code = (int)[NSApp runModalForWindow:s_setup.window];
            em_mac_shell_set_quit_handler(NULL);
            em_mac_shell_set_open_handler(NULL);
            [s_setup.window orderOut:nil];
        }
        EmSetup *s = s_setup;
        s_setup = nil;
        [s release];
        return code;
    }
}

/* ---- em_app.h ----------------------------------------------------------- */
static void print_progress(int done, int total, const char *step, void *ud)
{
    (void)ud;
    printf("setup: [%d/%d] %s\n", done < total ? done + 1 : done, total, step ? step : "");
}

int em_app_setup_headless(const char *disc)
{
    char err[1024] = {0};
    if (em_data_install(disc, print_progress, NULL, err, sizeof err) != 0) {
        fprintf(stderr, "setup: FAILED: %s\n", err);
        return 1;
    }
    printf("setup: done: %s/assets\n", em_data_root_path());
    return 0;
}

/* "Rebuild Game Data…": confirm, then quit the game; main relaunches. */
static int s_rebuild;

static void rebuild_menu(void)
{
    @autoreleasepool {
        NSAlert *a = [[[NSAlert alloc] init] autorelease];
        a.messageText = @"Rebuild the game data?";
        a.informativeText = @"The game quits (progress since your last save is lost) and the setup makes the game "
                            @"data again from your disc image. Your saves are kept. Use this if the game data was "
                            @"damaged or a file is missing.";
        [a addButtonWithTitle:@"Quit and Rebuild"];
        [a addButtonWithTitle:@"Cancel"];
        if ([a runModal] != NSAlertFirstButtonReturn) return;
        s_rebuild = 1;
        em_mac_shell_request_quit();
    }
}

int em_app_rebuild_requested(void)
{
    const char *e = getenv("EM_APP_REBUILD_ON_EXIT");
    return s_rebuild || (e && !strcmp(e, "1"));
}

int em_app_relaunch_for_rebuild(void)
{
    char raw[PATH_MAX], path[PATH_MAX];
    uint32_t n = sizeof raw;
    if (_NSGetExecutablePath(raw, &n) != 0 || !realpath(raw, path)) {
        fprintf(stderr, "setup: cannot find this app to start it again; open it again to rebuild\n");
        return 1;
    }
    unsetenv("EM_APP_REBUILD_ON_EXIT");
    setenv("EM_SETUP_REBUILD", "1", 1);
    printf("setup: starting again to rebuild the game data\n");
    fflush(stdout);
    fflush(stderr);
    char *const argv[] = {path, NULL};
    execv(path, argv);
    fprintf(stderr, "setup: cannot start %s again: %s\n", path, strerror(errno));
    return 1;
}

/* The game is about to start from this data root: the menu's rebuild works. */
static int start_game(void)
{
    if (em_data_root_kind() != EM_DATA_ROOT_CHECKOUT) em_mac_shell_set_rebuild_handler(rebuild_menu);
    return 0;
}

int em_app_ensure_data(void)
{
    if (em_data_root_kind() == EM_DATA_ROOT_CHECKOUT) return 0;
    /* Read once: the game and anything it starts never see it. */
    const char *r = getenv("EM_SETUP_REBUILD");
    const int rebuild = r && !strcmp(r, "1");
    unsetenv("EM_SETUP_REBUILD");
    EmAssetsCheck c;
    char what[512];
    const char *disc = getenv("EM_SETUP_DISC");
    const char *png = getenv("EM_SETUP_SNAPSHOT");
    if (em_data_root_check(NULL, 1, &c) == EM_ASSETS_OK && !rebuild && !(png && png[0])) return start_game();
    if (c.status != EM_ASSETS_OK)
        fprintf(stderr, "data: %s: %s\n", em_data_root_path(), em_data_root_status_text(&c, what, sizeof what));
    else if (rebuild)
        printf("data: %s: rebuild requested\n", em_data_root_path());
    if (disc && disc[0]) return em_app_setup_headless(disc) == 0 ? start_game() : -1;
    if (png && png[0]) return run_setup_window(&c, rebuild) == SETUP_QUIT ? 1 : -1;
    if (em_headless()) {
        fprintf(stderr, "data: a headless run cannot show the setup; set EM_SETUP_DISC=<disc image>\n");
        return -1;
    }
    const int code = run_setup_window(&c, rebuild);
    if (code == SETUP_QUIT) return 1;
    if (code == SETUP_CANCEL) printf("setup: rebuild cancelled; playing with the data there\n");
    return em_data_root_check(NULL, 1, &c) == EM_ASSETS_OK ? start_game() : -1;
}

void em_app_report_running(void)
{
    if (em_headless()) return;
    @autoreleasepool {
        const pid_t holder = (pid_t)em_data_root_lock_holder();
        NSRunningApplication *other = holder > 0 ? [NSRunningApplication runningApplicationWithProcessIdentifier:holder]
                                                 : nil;
        if (other && [other activateWithOptions:NSApplicationActivateAllWindows]) return;
        em_mac_shell_install(1);
        NSAlert *a = [[[NSAlert alloc] init] autorelease];
        a.messageText = @EM_APP_NAME " is already open";
        a.informativeText = [NSString stringWithFormat:@"Another copy is using %@. Only one copy can run at "
                                                       @"a time, so the saves stay intact.",
                                                       ns(em_data_root_path())];
        [NSApp activateIgnoringOtherApps:YES];
        [a runModal];
    }
}

void em_app_report_stop(const char *reason)
{
    if (em_data_root_kind() == EM_DATA_ROOT_CHECKOUT || em_headless()) return;
    @autoreleasepool {
        em_mac_shell_install(1);
        NSAlert *a = [[[NSAlert alloc] init] autorelease];
        a.alertStyle = NSAlertStyleWarning;
        a.messageText = @EM_APP_NAME " stopped";
        NSString *why = reason && reason[0]
            ? ns(reason)
            : @"The port reached something it cannot yet run exactly as the original does, so it "
              @"stopped instead of guessing (a fail-stop). Please report it with the log.";
        NSString *tail = log_tail(6);
        const char *log = em_data_root_log_path();
        a.informativeText = [NSString stringWithFormat:@"%@%@%@%@", why,
                             log ? @"\n\nLog: " : @"", log ? ns(log) : @"",
                             tail ? [@"\n\n" stringByAppendingString:tail] : @""];
        [a addButtonWithTitle:@"Quit"];
        if (log) [a addButtonWithTitle:@"Show Log"];
        [NSApp activateIgnoringOtherApps:YES];
        if ([a runModal] == NSAlertSecondButtonReturn) reveal(log);
    }
}
