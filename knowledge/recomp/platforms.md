# Platforms: per-OS layers, zero dependencies, build system

Use this when you bring a PS2 native port up on a new operating system, decide what
the platform layer may and may not do, or set up the port's Makefile and test builds.
It records what each OS layer of the Extermination port needed, what actually exists
(only macOS and iOS are complete), and the build patterns that kept many agents fast.

Related: [render_architecture.md](render_architecture.md) (graphics contract, exact GS
frame, renderer performance), [gs_on_gpu.md](gs_on_gpu.md) (the GPU experiment), [../ps2/display_and_fields.md](../ps2/display_and_fields.md)
(how a field is shown), [../ps2/gs_exact.md](../ps2/gs_exact.md) (GS rules),
[../../runtime/README_GRAPHICS.md](../../runtime/README_GRAPHICS.md) (the copied code).
Audio backends and the overall architecture are documented by the system-runtime part
of this library; this doc only says where they plug in.

Claim labels used below: **convention** (a project rule), **OS/tool behaviour** (how it
was observed), **measured** (with the number and where), **unverified**.

## 1. What exists (be honest about this before planning)

| Platform | Window + input | Renderer | Pad | Movies | State at the source commit |
|---|---|---|---|---|---|
| macOS (arm64) | Cocoa, complete | Metal, complete (GPU paths + exact GS field presenter) | GameController.framework, input complete; rumble recorded only | AVAssetReader | The reference platform; everything is measured here |
| iOS (iPhone, arm64) | UIKit, complete, controller only | The same Metal file | The macOS pad file | The macOS movie file, movies re-encoded to HEVC at build | Runs on a device; some checks not done by a person |
| Linux (arm64, x86-64) | Display-free stub only | CPU-only offscreen backend (no presenter) | Placeholder | Decoded movie cache reader | Headless proofs only; X11 + Vulkan never written |
| Windows | Skeleton (returns NULL) | D3D12 skeleton (every call fails) | Placeholder | Explicit-failure stub | Nothing runs |

- The Vulkan and D3D12 files are entry-point lists with a plan in the header comment,
  not backends. The Original profile (exact GS frame) is presented only by Metal; the
  CPU model itself is plain C and runs anywhere. Evidence: the source files and
  `docs/PORT_PROFILES.md` ("Only the Metal backend presents the field today").
- Do not read "macOS, Windows, Linux" in a project's goals as a description of its
  state. Symptom: a doc says "three platforms" and two `em_gfx_create` return NULL.

## 2. Layering rules (convention)

1. **Game code talks only to `em_*` contracts** (`em_platform.h`, `em_gfx.h`,
   `em_audio.h`, `em_gamepad.h`, `em_movie.h`, `em_input.h`). No OS or GPU header
   appears in game code or in `main.c`.
2. **The platform layer never touches a GPU API.** It creates the window and exposes
   one opaque native handle; the graphics backend for that OS knows how to interpret
   it. Why: the same backend then serves two platform layers (Metal serves Cocoa and
   UIKit), and a headless platform needs no GPU at all.
3. **Zero third-party dependencies.** Window, renderer, audio, pad and movie decode are
   written directly on each OS's own APIs. No SDL, GLFW, bgfx, sokol; no code from
   emulators. Why: licence cleanliness (the port's code stays the owner's alone, free to
   license and share) and full control of timing. Cost: each OS is real work; plan it.
   System frameworks (Cocoa, Metal, GameController, AVFoundation, AudioToolbox, UIKit)
   and libc/pthreads/libdl count as the platform, not as dependencies.
4. **Missing pieces fail loudly.** A platform without a decoder links
   `em_movie_unavailable.c`, whose every call returns an error with the reason; a
   backend that cannot draw a call exactly returns -1 and the caller faults. Never a
   silent stand-in. Symptom this prevents: a "passing" run that drew nothing.
5. **Keep game logic separable from platform code** so the game code can later be
   compiled for another target (the project's stated future goal was a PS2 build of
   the port's game code to test in an emulator; not done, **unverified** that it works).

Handle per OS (contract comment in `em_platform.h`): macOS = the layer-backed `NSView`
(its layer is a `CAMetalLayer`); iOS = the `CAMetalLayer` itself (UIKit views are
main-thread objects, the engine runs on another thread); Windows = `HWND` (planned);
Linux = a display + window struct or a `wl_surface` (planned, the stub returns NULL).

## 3. The contracts in one screen

| Header | Calls | Notes |
|---|---|---|
| `em_platform.h` | `em_window_create/destroy/show/poll/drawable_size/native_handle`; inline `em_headless()`, `em_audio_muted()` | Events: QUIT, RESIZE, KEY_DOWN, KEY_UP. Printable keys carry ASCII (letters folded to lowercase), others codes >= 256. Modifiers are delivered as ordinary key events; each OS layer must synthesize them (macOS reports them as flag changes) |
| `em_gfx.h` | create/destroy, begin/end frame, capture request, the GS-frame calls, the GPU-path calls | See render_architecture.md |
| `em_gamepad.h` | `em_gamepad_poll`, `_present`, `_rumble(big, small, frames)`, `_rumble_state` | Section 9 |
| `em_movie.h` | `em_movie_open/info/next_picture/read_audio/error/close` | Section 10 |
| `em_settings.h` | one struct of switches, `em_settings_original`, `em_settings_from_env` | Section 11 |

Poll pattern: `while (em_window_poll(win, &ev)) { ... }` once per frame at the top of
the frame loop. Drawable size is in pixels (points times backing scale).

## 4. `main.c`: bring-up order (Extermination example)

`main()` holds no game logic and no OS call beyond POSIX file helpers; it mirrors the
original's crt0-then-main shape: bring the machine up, install the boot task, run the
frame loop until quit, tear down in reverse.

1. Line-buffer stdout (test drivers read stdout and stderr through one pipe; a
   block-buffered flush mid-line splits report lines).
2. Check developer start switches before anything opens a file; apply the optional
   asset-tree redirect (a staged directory of symlinks plus `chdir`), then read the
   settings from the environment. A malformed switch value exits with a message.
3. `em_window_create` then `em_gfx_create(win)`; decide the headless raster skip.
4. Optional audio self-tests (sine, WAV playback) selected by a variable.
5. `em_frame_init(win, gfx)`, then install services in dependency order. Every
   service that needs an exported asset **fails the start** when the asset is missing
   (streams, module loader, render-context export, GS memory image, fonts). The error
   path unwinds exactly what was installed.
6. Bind each main-loop step of the original to its native worker through setter
   functions (step B, K, R/U, V/W, I, sound service, task check). `main.c` is the one
   place that shows the original loop's step letters next to the port's functions.
7. Install the first task (frontend, or a debug fixture) and call `em_frame_run()`.
8. On return: shut services down, then destroy gfx and window; the exit status is 1
   when any subsystem latched a fault or a test failed (headless runs also fail on a
   latched scene fault).

Rules worth copying: no RNG seeding in `main` when the original never seeds (its state
starts at the ELF's initial value); every diagnostic is an environment variable read
once; nothing in `main` depends on the OS. On iOS the same file is compiled with
`-Dmain=em_port_main` and run on a game thread (section 7).

## 5. Headless mode (convention, with the mechanism)

- **Rule:** automated runs never put a window in front of the user and never steal
  focus. `em_headless()` is true when `EM_HEADLESS=1`, or when it is unset and any
  test/capture/trace variable is present (names ending in `TEST`, starting with
  `EM_CAPTURE`, `EM_FRAME_TRACE`, `EM_RAND_TRACE`, `EM_STARTUP_CAPTURE_DIR`).
  `EM_HEADLESS=0` forces a visible window to watch a test.
- **One code path.** The window object still exists when headless so events, the view
  and the backend are unchanged; the backend renders to an offscreen target of the
  same size. macOS: activation policy "prohibited" (no Dock icon, no activation), the
  window is never ordered front. Why: a headless-only code path would hide bugs of
  the real one.
- **The backend always renders offscreen, windowed or not**, and copies the finished
  frame into a drawable only at commit. So a capture (`em_gfx_request_capture`, a
  24-bit BMP written inside that frame's `end_frame`) is the same bytes either way.
- **Headless ignores the physical pad.** A controller left connected would replace
  the fixtures' scripted input. Symptom: a fixture that passes headless fails when
  watched with `EM_HEADLESS=0` and a pad attached (seen on iOS and macOS).
- **Headless is silent and unpaced.** Audio stays open and the mixer runs at the
  device's pull cadence, but output is zeroed (`em_audio_muted()`: headless,
  `EM_MUTE=1`, or the fast-forward phase). The frame loop does not sleep when headless
  unless `EM_UNCAPPED=0` (nothing the game computes depends on host time).
- **Headless raster skip.** A headless run that asks for no picture records and parses
  every GS frame but draws none (faults still latch). A variable whose name suggests a
  picture or GS diagnostic turns the raster back on; `EM_HEADLESS_RASTER=0|1` forces
  it. A picture read under the skip fail-stops instead of returning a blank image.
- **Presented-image tests need a real presenter.** The CPU-only backend refuses
  capture requests of the presented frame rather than fabricating one; those tests
  stay macOS-only until another presenter exists.

## 6. Frame pacing and the display (measured on macOS/iOS)

- **The game's tick is its own clock.** The frame loop paces itself to the NTSC field
  rate, period 16,683,350 ns (60/1.001 Hz), with monotonic absolute deadlines; when it
  falls behind it resets the deadline instead of bursting to catch up. The display's
  refresh rate never drives logic. Why: the original's logic counts fields; tying it
  to a 60/120 Hz panel changes behaviour.
- **Take the drawable at commit, not at frame start.** Cost before the fix: the game
  thread blocked 2.0-5.5 ms per tick on a 120 Hz Mac display waiting for a drawable;
  after: 0.04 ms (measured, port PERFORMANCE.md P2). Mechanism: draw the frame into an
  offscreen texture, and only when it is complete call `nextDrawable`, blit, present.
  The layer therefore has `framebufferOnly = NO`.
- **Skip the drawable when nothing of the window is visible** (occluded or minimized):
  the layer may otherwise hold its drawables for up to a second (OS behaviour, from
  the backend's comment; **unverified** by a separate measurement here).
- **Layer is opaque.** The frame's alpha channel is GS destination alpha, which the
  PS2 display never shows; a non-opaque layer would composite it.
- **iOS, 60 Hz panel:** all three drawables were usually in use and the renderer
  waited up to a whole refresh (about 15 ms of every title-screen step; 29 of 1663
  steps overran the tick). An idle `CADisplayLink` requesting 80-120 Hz on a ProMotion
  panel (plus `CADisableMinimumFrameDurationOnPhone` in Info.plist) removed the wait
  (0.4 ms steps; 3 of 1545 overran: the first step, the movie start and one park while
  the app was inactive). A 59.94 Hz frame then shows
  for two 120 Hz refreshes with one extra refresh about every 17 s. Low Power Mode
  caps the panel at 60 Hz.

## 7. macOS: Cocoa + Metal (what it needed)

Window layer (`platform/mac/em_platform_mac.m`, about 225 lines):
- A content view whose backing layer is a `CAMetalLayer` (`makeBackingLayer`), so the
  platform file imports QuartzCore but never Metal.
- A hand-pumped event loop: `nextEventMatchingMask` with a past date, drained in
  `em_window_poll`, each event forwarded to `sendEvent:` so menus and focus still work.
- **Override `keyDown:`/`keyUp:` as no-ops in the view.** Otherwise unhandled keys
  travel up the responder chain and the system alert sound plays on every game key
  press. Symptom: a beep per key.
- Drop key repeats; map non-printables by virtual key code, printables by the
  layout-resolved character ignoring modifiers.
- Modifier keys arrive only as flags-changed events: edge-detect against the last
  state and synthesize one KEY_DOWN/KEY_UP per event.
- Close button sets a flag the poll turns into a QUIT event (the window does not
  close itself).
- Manual reference counting, explicit autorelease pools around each call.

Metal backend (`gfx/metal/em_gfx_metal.m`):
- Shaders are compiled at run time from source strings (`newLibraryWithSource`), so
  the build needs no offline shader tool. Exception: the GPU-GS experiment's compute
  kernel is built offline (`xcrun metal -fno-fast-math -ffp-contract=off`), because
  its exactness depends on those flags.
- The per-frame autorelease pool spans begin/end frame.
- The GPU draw paths that reproduce GS blending read the destination pixel
  (framebuffer fetch) and refuse a GPU without it. The exact GS field path does not
  need it (the CPU draws; the GPU only blits and draws the overlay).
- Depth is 32-bit float; BGRA8 colour; one offscreen target sized to the drawable.
- Windowed runs report the layer's drawable count, display sync and refresh range
  once when frame timing is on.

Frameworks linked: Cocoa, GameController, Metal, QuartzCore, AudioToolbox,
AVFoundation, CoreMedia, CoreVideo.

### 7b. The macOS app as a product (2026-12; port `docs/MACOS_APP.md`)

Generic pieces are in `runtime/platform/em_data_root.c`, `runtime/platform/mac/em_platform_mac.m`,
`em_mac_shell.h`, `em_app_mac.m` (reference) and `tools/macos/`. Status: built and exercised on
macOS (Apple silicon) only; an x86_64 slice runs under Rosetta, which is a free fidelity check.

- **Per-user data root** (bundle -> Application Support, env override, else the checkout), a
  required-file list and a format stamp; build into a temp folder and swap by rename. Disc check:
  ISO9660 -> `SYSTEM.CNF` -> pinned boot ELF hash, with a distinct message per wrong case.
- **Rebuild its own data** by finishing the game's normal quit and re-exec'ing itself with a
  one-shot env flag cleared on read (works headless). A flock lock opened with `O_CLOEXEC` is
  released across the `execv` and retaken cleanly (one copy per data folder survives a restart).
- **Input:** map letters/digits by physical key code, not characters (AZERTY/QWERTZ/Dvorak break
  WASD otherwise); on focus loss release every held key and read the pad as neutral (GCController
  stops in the background, key-ups go to other windows).
- **Command key:** keep only Cmd-Q (confirmed); no Command key for Hide/Minimize when the game
  uses Command as a key. **Every quit path** (Dock, logout, Cmd-Q) waits (capped, ~10 s) on
  memory-card writes or a half save results.
- **Testing:** APFS `clonefile` makes multi-GB test installs nearly free; an offscreen NSView
  snapshot needs a forced NSAppearance or text renders invisible. Display kept awake while
  playing, remembered full-screen choice. Signing/notarization (`tools/macos/sign_and_notarize.py`,
  credentials from the environment only) is untested without a developer account.

## 8. iOS (iPhone, controller only)

The game code, input model, Metal renderer, pad backend and movie decoder are the
macOS files unchanged; only the platform layer and the audio unit differ.

- **Threads.** `UIApplicationMain` owns the main thread, so the engine runs on its own
  game thread: `main.c` compiled with `-Dmain=em_port_main`, started from the scene
  delegate once the view has its layout. Give that thread a large stack (the port
  uses 32 MiB; a secondary thread's default is far smaller than the main thread's
  8 MiB) and user-interactive QoS. Symptom of forgetting the stack: crashes in deep
  frames only on iOS.
- **Layer ownership.** The view's `CAMetalLayer` is the native handle. Its drawable
  size is set on the main thread at layout and published through atomics; the Metal
  backend sets the layer's device/format with a `dispatch_sync` to the main thread,
  then takes drawables and presents from the game thread.
- **Background.** An app that is not active may not submit GPU work. `em_window_poll`
  parks the game thread on a condition variable while inactive; the scene's
  did-enter-background waits (bounded, 1 s) until the thread is parked. Audio is
  suspended with it. The game therefore pauses whenever the app is not active.
- **Files.** The bundle is read-only and the game uses relative paths, so the working
  directory is Documents: `assets` there is a symlink to the bundle's assets, re-made
  at every launch (an install moves the bundle); `data/` is a real folder seeded from
  the bundle. With no console attached, stdout/stderr go to a log file in Documents.
- **Automated runs** (any `*TEST` variable) end the process with the game's exit
  status so a console attached by the device tool sees it; a normal launch that stops
  shows the status on screen.
- **UI.** Landscape only, status bar and home indicator hidden, system edge gestures
  deferred, idle timer disabled while active, a "Connect a controller" note while no
  extended gamepad is connected.
- **Movies.** iOS has no MPEG-2 decoder (OS behaviour: sound plays, no picture). The
  build re-encodes each movie on the Mac to HEVC at 1.5x the source bitrate, keeping
  every sample's timestamp, the time scale and colour tags, PCM copied sample for
  sample; the game refuses a movie whose picture count differs from the original's.
  Measured against the macOS decode: identical timestamps on all pictures, PSNR
  46.8 dB (Extermination example, one movie).
- **Build.** `make ios-lib IOS_SDK=iphoneos|iphonesimulator` compiles everything into
  one static library with the macOS flags; a minimal Xcode project links it (one stub
  source), copies assets and signs. A shell script wraps device build/install/launch,
  passes `VAR=value` launch arguments as environment variables and can fetch a file
  from Documents.
- **Signing pitfalls (tool behaviour).** `codesign` refuses a bundle inside a
  file-provider folder (an iCloud-synced Documents tags every `.app` with attributes
  that cannot be removed): build app bundles under Xcode's DerivedData, outside the
  repository. A free personal team's profile expires after 7 days, needs a trust step
  on the phone, and is limited in app count.
- **Simulator limit.** The simulator's Metal lacks framebuffer fetch, so the GPU GS
  pipelines fail to build and the first world frame stops the game; menus and movies
  work. Use a device past the title.
- **The app contains the user's disc data.** Never share the `.app`/`.ipa` or the
  build folders; provide a clean command that deletes every copy.
- **Same numbers as the Mac (measured).** A scripted New Game fixture gave the same
  displacement digits and final position on the phone as on macOS. World steps on the
  phone (A19 Pro): p50 6.99 ms, p99 9.04 ms of a 16.68 ms tick, VU kernels on the CPU.
- Not available at the source commit: touch controls, rumble output,
  pressure-sensitive buttons, saves on iOS, iPad layout.

## 9. Linux (headless proof only)

What exists: `make HEADLESS=1` links the CPU-only gfx backend, a display-free platform
stub, a null audio sink that pulls the mixer on a thread at the requested rate, and
the decoded-movie-cache reader. No display server or GPU is needed. `HEADLESS=1`
chooses the backend at build time; `EM_HEADLESS=1` chooses display-free operation at
run time. Without `HEADLESS=1` the Makefile still links X11 and Vulkan libraries, but
the window layer refuses to start (nothing behind it).

- **Result (measured at an earlier commit, receipts since deleted; treat as a record,
  re-run before relying on it):** arm64 and x86-64 (under Rosetta) Debian 13, GCC 14
  and Clang 19, reproduced the macOS baseline: the same per-tick trace bytes over the
  main route (hundreds of MB, compared by SHA-256), the same random-call
  counter/state stream, the same GS raster conformance counts. Physical x86-64 was
  never run (Rosetta cannot prove a real machine's MXCSR behaviour): **unverified**.
- **Proof runner pattern.** One script builds, runs the default checks, and writes a
  `results.json` with platform/compiler metadata, source and executable digests, test
  exit statuses and trace hashes; raw logs, traces and assets stay local. It freezes a
  source digest at start and checks it again at the end, so a concurrent edit fails
  the proof. A `--baseline` option demands byte-identical traces to another host's
  report.
- **Containers.** A small Containerfile (Debian slim plus compiler, make, python);
  the build context is the tools folder, never the checkout with private assets; the
  repository and the reference captures are mounted read-only, only a per-architecture
  build folder is writable. Never run two proof runners on one writable build mount.
- **GCC found real portability bugs (tool behaviour, GCC 14):** indeterminate struct
  padding copied into a zeroed traced record made 15 trace rows differ (fix: copy
  members, not the struct); `noinline` header functions needed out-of-line
  definitions; `__int128` needs the extension marker under pedantic warnings. GCC
  also reported 154 warnings in shared game code that Clang did not (unused values,
  misleading indentation, ignored `FP_CONTRACT` pragmas); they were left listed, not
  suppressed.
- **Movies without a system decoder.** A local cache format: a small header, then per
  picture a binary64 timestamp and packed RGBA8, then stereo PCM16. The reader has
  independent video and audio cursors and never schedules, drops or resamples. Made
  either with the Mac's decoder (bit-identical to the macOS path) or with FFmpeg run
  as a separate tool at export time (timestamps and PCM identical; **FFmpeg's pixels
  were not proven identical** to Apple's decoder). The caches are gigabytes and
  disc-derived: local ignored storage only.
- Still to write for a visible Linux runtime: X11/Wayland window and input, a Vulkan
  presenter, device audio, evdev pad, and presented-image comparison.

## 10. Windows (plan only)

Nothing is implemented. Recorded plan, from the skeleton comments: Win32
`RegisterClassEx`/`CreateWindowEx` with a WndProc that queues close/size/key events and
a `PeekMessage` drain in poll; D3D12 device, command queue and DXGI swapchain on the
`HWND`, shaders compiled at run time with `D3DCompile`; WASAPI shared-mode
event-driven audio; XInput pad. Built by its own MSVC/clang-cl project, not the
Makefile. It must pin floating-point contraction off: MSVC `/fp:precise` without
`/fp:contract`; clang-cl `/clang:-ffp-contract=off`. A lead recorded for the GPU draw
paths, from a public emulator blog post and **unverified** by this project: D3D12 has
no framebuffer fetch, so blend order inside one draw needs another mechanism there.
The exact CPU GS frame avoids the question (the GPU only presents).

## 11. Floating point across hosts and compilers (measured)

- **Pin `-ffp-contract=off` in every build of game and GS code; never `-ffast-math`.**
  The PS2's FPU and vector units have no fused multiply-add; each `a * b + c` must
  round twice. Apple clang contracts within an expression by default and fused 915
  operations in 29 files on arm64 (the GS model's Z, STQ and barycentric terms among
  them); GCC contracts across statements; baseline x86-64 cannot fuse at all. Without
  the pin every host computes different arithmetic. Symptom: a trace that matches on
  one compiler and drifts by an ulp on another.
- x86-64: add `-msse2 -mfpmath=sse` (no x87 extended precision).
- `-O2`, no `-mcpu`, no LTO, by measurement: `-O3` and LTO drew the same bytes and
  were not faster (slightly slower per tick). Build the reference-test libraries with
  the same flags as the game.
- The offline shader build for the GPU-GS kernel uses the same two flags.
- The EE float model itself (denormals, rounding of the original's operations) is in
  [../ps2/ee_float_model.md](../ps2/ee_float_model.md).

## 12. Build system: Makefile patterns

No build-system dependency beyond `make` and the platform compiler.

- **One source list.** A `COMMON` variable lists every OS-free source; each platform
  block adds its platform/gfx/audio files and link flags, selected by `uname`.
- **`INC=1`: per-object builds that are byte-identical to the one-command build.**
  The default rule compiles all sources in one compiler command (simple, but about
  73 s on one core for every edit). `make -j8 INC=1` gives each source its own object
  with `-MMD -MP` dependency files: about 14 s clean, under a second for one edited
  file. Objects link in source-list order with the same flags, so the executable is
  the same bytes. Rule patterns: `$(OBJ_DIR)/%.c.o: %.c Makefile` and the same for
  `.m`; the Makefile is a prerequisite so a flag change rebuilds everything.
- **Private lane builds.** Parallel workers must not share objects or binaries:
  `make -j8 INC=1 BIN=build/<lane>/game OBJ_DIR=build/<lane>/obj all` (the port's
  variable is `MAC_OBJ_DIR`). Better still,
  one git worktree per lane plus a helper that symlinks the ignored, locally generated
  inputs (assets per file, so an exporter refuses to write through a link; data and
  recordings per directory).
- **Per-compiler object directories on Linux** (`build/linux-<cc>-<headless|vulkan>`),
  so GCC and Clang objects never mix; use `make -B` after changing flags.
- **Zero warnings** with `-Wall -Wextra` on the reference compiler is a merge
  condition. Test fixtures add `-Werror`.
- **Build the staged index in isolation before committing**
  (`git checkout-index -a --prefix=<scratch>/ && make all` there): catches files that
  exist in the working tree but were not staged.
- **Test targets (`make test-*`):**
  - C fixtures compile only the module under test plus the test file, with
    `-std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined`
    (`-fno-sanitize-recover=all` where a UB report must fail the run); the threaded GS
    driver's fixture uses `-fsanitize=thread`. OS-free modules link with no platform
    objects, so they run on any host.
  - Reference tests are Python scripts invoked by a one-line target.
  - Targets that need exported assets or a Mac say so and print "skipped" rather than
    failing on other hosts.
  - A default run should finish in about 10 s; exhaustive sweeps sit behind a
    variable.
- **Quiet output.** Every `test-%` target runs its recipe through a wrapper shell
  (`test-%: SHELL = .../quiet_shell`) that prints one PASS/FAIL line per check,
  compiler warnings, a footer with the full log's path, and on failure the first
  failing detail plus the last lines. Exit codes are untouched; a variable restores
  full output. Why: agents read test output; hundreds of lines per run cost context.
- **iOS** reuses the same source list with a different compiler prefix
  (`xcrun --sdk ... clang -target ...`), a per-SDK object folder, a target-specific
  define for `main.c`, and `libtool -static` at the end.
- **Experiments get their own targets** (the GPU-GS kernel library and replay tool)
  and are linked into the game only on the platform that has them.

## 13. Settings and switches (convention)

- One struct holds every switch; a constant instance is the Original profile (every
  switch at its original value). Switches are chosen once at launch, before the
  engine boots, and never change while a game runs. Until a launcher exists, a
  function reads them from the environment and rejects malformed values.
- Extermination's two built switches: disc-drive timing (off = the disc answers at
  host speed) and the renderer (0 = the exact GS frame, 1 = the GPU renderer).
- Developer and diagnostic variables are separate from settings: each is read once,
  documented where it is read, and must not change what the game computes
  (counters, timing files, dumps, start-at switches).
- A registry doc lists every option with its original value and every pending user
  decision; add to it whenever an option is found or built.

## 14. Gamepad

- The keyboard map in the OS-free input model is always available; the pad is an
  overlay: when a pad is attached its state replaces the keyboard's for that frame.
  `em_gamepad_poll` runs once per frame before the frame reads the pad.
- macOS/iOS backend: `GCController.current.extendedGamepad`; face buttons mapped by
  position (south = Cross, east = Circle, west = Square, north = Triangle); menu =
  START, options = SELECT; stick Y negated (the port's Y is +down).
- **Map the round stick gate onto the DualShock's square range** with a radial dead
  zone rescaled so full deflection still reaches 1. Why: a full diagonal on a round
  gate otherwise never reaches the raw values the game's movement bands expect.
  Extermination example: dead zone 0.12, chosen below the slowest gait ring (raw 48
  of 127).
- Rumble: the contract takes two motor levels (0..1) and a duration in frames
  (negative = hold until the next call), counted down in the poll, because the
  original's durations are in frames. The backend records the request and exposes it
  for tests; **no haptics are sent** (the mapping to the OS haptic engine was left as
  a design decision).
- Pressure-sensitive buttons are not produced (triggers and face buttons are
  digital). Whether a given game needs them is per game; the contract header claims
  this one reads them for aim stances (**unverified** in the sources read here).
- Linux/Windows: placeholders that report no pad (evdev and XInput were planned).

## 15. Movies

- The decoder owns no clock. The game asks for the next picture when its own field
  clock shows it and for the next PCM frames when its fields sound; so a movie takes
  the same steps paced, uncapped or headless. Why: the original's movie loop is
  blocking game code with its own field logic; a system player would desynchronize
  tests and audio.
- macOS/iOS: `AVAssetReader` with a BGRA output converted to RGBA rows, and a PCM
  output; the asset is refused unless its sound is linear PCM16 stereo at 48 kHz
  (anything else would be converted and no longer the original's samples) and its
  pictures arrive in strictly increasing display order.
- Assets are lossless remuxes of the user's own streams, made by an exporter; the
  game checks the picture count against the original's.

## 16. Checklist for a new port

1. Write the four contracts first (copy `runtime/include`), then one complete
   platform + backend pair on the machine you develop on. Do not start three.
2. Add `em_headless()` and offscreen rendering before the first test.
3. Pin float flags in the Makefile on day one; add the per-object build as soon as a
   full rebuild takes more than a few seconds.
4. Make the exact software GS the Original profile's renderer; the GPU only presents.
   A second OS then needs a presenter (a textured quad with nearest sampling) and a
   window, not a second renderer.
5. For each further OS: headless proof first (platform stub + CPU-only backend + null
   audio), compare traces byte for byte against the reference host with two
   compilers, then write the visible runtime.
6. Keep stubs honest: a skeleton says "not implemented" in its first comment and
   fails at create.

## Sources

- `extermination-port/src/platform/**`, `src/gfx/**` (headers and skeletons),
  `src/em_platform.h`, `src/em_gamepad.h`, `src/em_movie.h`, `src/em_settings.{h,c}`,
  `src/main.c`, `src/game/em_frame.c` (pacing), `src/audio/*` (file headers only)
- `extermination-port/Makefile`, `CLAUDE.md`
- `extermination-port/docs/IOS.md`, `docs/LINUX.md`, `docs/PORT_PROFILES.md`,
  `docs/LAUNCHER_OPTIONS.md` (headings), `docs/PERFORMANCE.md` (P2, P18 summaries),
  `docs/GS_GPU_DESIGN.md` (section 18 status)
- `extermination-port/tools/ios/build.sh`, `tools/platforms/Containerfile`,
  `tools/worktree_link.py` (header comments)
- decomp `CLAUDE.md` (environment, test and window rules)
- Decomp inbox 2026-12-07 `macos-app`, `macos-complete-2/3`; port `docs/MACOS_APP.md`.
