# runtime/ — graphics and platform layer (gs/, gfx/, platform/, include/)

Use this when you start the native port ("recomp") of another PS2 game and need the
exact software Graphics Synthesizer, a way to present its framebuffer, and the per-OS
window/input/movie layers. Everything here is copied from the Extermination port
(`extermination-port @ aaa50ba1`); each file's first comment gives its origin, its
status and what to adapt.

- **Nothing here was compiled or run in this library.** The files were copied with a
  header added; one disc-derived table was removed (see "Removed"). Treat every
  `needs-config` file as untested on a second game.
- Status words: **generic** = no game knowledge in the code; **needs-config** = a few
  marked constants or names to change; **reference** = tied to Extermination's draw
  paths, kept as a worked example (do not expect it to build without the game code it
  includes).
- Include paths assume `-I<runtime>/include -I<runtime>` (the port used one `-Isrc`
  with the contracts at `src/` and the trees at `src/gs`, `src/gfx`, `src/platform`).
- The rules the rasterizer implements are in
  [../knowledge/ps2/gs_exact.md](../knowledge/ps2/gs_exact.md); the architecture and
  the GPU experiment in
  [../knowledge/recomp/render_architecture.md](../knowledge/recomp/render_architecture.md)
  and [../knowledge/recomp/gs_on_gpu.md](../knowledge/recomp/gs_on_gpu.md);
  the per-OS notes in [../knowledge/recomp/platforms.md](../knowledge/recomp/platforms.md).

## Files

### include/ — the contracts game code talks to

| File | Purpose | Status | Game-tied | Adapt |
|---|---|---|---|---|
| `include/em_gfx.h` | Graphics contract: frame begin/end, capture, the GS-frame path (`EmGfxGsVertex/Prim/Env`, `em_gfx_gs_world_*`, `em_gfx_gs_display_store`, field read, local-to-host readback), plus the older GPU path (skinned meshes, 2D overlay canvases, light rig, fog, shadow passes, object units, background) | reference | The GPU-path calls and most comments name Extermination functions, data addresses and effects | Keep the GS-frame subset; write your own entry points for your engine's draw owners |
| `include/em_platform.h` | Window + event contract (create/destroy/show/poll/drawable size/native handle), `em_headless()`, `em_audio_muted()` | needs-config | The `EM_` variable names that imply headless; `em_fast_flag` (the game's fast-forward module); Alt/Cmd key codes for keyboard gait tiers | Edit the headless variable list; define `em_fast_flag` |
| `include/em_gamepad.h` | Pad contract: poll, present, rumble request (levels 0..1, duration in frames) and readback | generic | Comments only | Nothing |
| `include/em_movie.h` | Movie contract: open, info, next picture (RGBA8), read PCM16 48 kHz; no clock of its own | generic | None | Nothing if your movies carry stereo PCM16 48 kHz |

### gs/ — the exact CPU GS model

| File | Purpose | Status | Game-tied | Adapt |
|---|---|---|---|---|
| `gs/em_gs_raster.h`, `.c` | The GS drawing path: A+D register writes and GIF packets (PACKED/REGLIST/IMAGE) in, 4 MiB swizzled local memory out. Spans, strict mode (refuses unmeasured states), decoded-texture cache, separable address tables, specialized span loops (four pixels at a time on generic vectors, byte-identical to the scalar loops), binary32 triangle setup shared by S/T/Q/Z and colour (affine rule for Q-equal STQ, short-edge restart), parse-once span lists and row bands for threading | generic | Which states are implemented and which loops are specialized follows what Extermination draws | Extend rule by rule with `tools/gs`; build with `-ffp-contract=off` |
| `gs/em_gs_frame.h`, `.c` | Replay recorded primitives (`EmGfxGsPrim/Env`) into the model with register-change caching; read a CT32 buffer as RGBA rows | generic | None (uses three records from `em_gfx.h`) | Nothing |
| `gs/em_gs_display.h`, `.c` | The read circuit's placement of a field on the 4:3 picture: privileged-register store, DISPLAY decode, field line from XYOFFSET's half line, source texel of a picture point, overlay viewport | needs-config | The accepted display configuration and the default DX/DY are one game's measured values | Re-measure PMODE/SMODE2/DISPLAY; change `EM_GS_DISPLAY_*` and the checks |
| `gs/em_gs_simd.h` | The CPU model's vector layer: compiler generic vector types (GCC >= 12 / clang; NEON and SSE/AVX from one source), arithmetic vectorized, memory kept scalar; `EM_GS_NO_SIMD` leaves only the scalar loops | generic | None | Build with `-ffp-contract=off`; keep every lane operation the scalar loop's C operation |
| `gs/em_gs_world.h`, `.c` | Frame driver: record a frame's GS writes, kick, parse once, draw on worker threads in row bands, residency checks (a texture may read only uploaded or already-drawn memory), uploads from VIF1 chains, GIF-only list frames, local-to-host store image, head probe for frames that draw nothing, headless raster skip, counters, the GPU hook | reference | Entry points mirror this engine's kick (head = draw environment + clear, body, declared field, depth-of-field page pass); field fixed at 512x224 CT32; `EM_GS_*` switches | Keep the worker/list/band/residency machinery; reshape the head/body API |

### gs/gpu/ — exact GS on the GPU (experiment, macOS Metal, off by default)

| File | Purpose | Status | Game-tied | Adapt |
|---|---|---|---|---|
| `gs/gpu/em_gs_gpu_fx.h` | Exact arithmetic layer: integer-only forms of the model's binary64/binary32 steps, one source for C and MSL | generic | None | Port the three macros (typedefs, `MULHI64`, `CLZ64`) to another shader language |
| `gs/gpu/em_gs_gpu_types.h` | Records shared by packer and kernel (state, primitive, triangle row, dispatch) | generic | None | Nothing |
| `gs/gpu/em_gs_gpu_kern.metal` | Tile kernel: one thread a pixel, integer fragment pipeline | generic | None | Compile offline with `-fno-fast-math -ffp-contract=off` |
| `gs/gpu/em_gs_gpu_model.h` | Renames the model's public functions so the packer can compile `em_gs_raster.c` into itself | generic | None | Add a rename per new public function |
| `gs/gpu/em_gs_gpu_pack.h`, `.c` | Packer: parsed frame to kernel records; routes unsupported states to the CPU model with a reason count | generic | None | Keep in step with `em_gs_raster.c` internals |
| `gs/gpu/em_gs_gpu.h`, `.m` | Metal runner: local memory as one shared buffer, CPU steps interleaved in list order | generic | None | Replace for Vulkan/D3D12 |
| `gs/gpu/em_gs_gpu_live.m` | Registers the GPU model as `em_gs_world`'s drawer under `EM_GS_GPU=1` | needs-config | The metallib path | Change the path |

### gfx/ — backends of `em_gfx.h`

| File | Purpose | Status | Game-tied | Adapt |
|---|---|---|---|---|
| `gfx/metal/em_gfx_metal.m` | The one complete backend (macOS and iOS): Metal device/layer, offscreen frame target, drawable taken only at commit, headless capture to BMP, field presenter, runtime-compiled shaders, present logs; plus the game's GPU draw paths and the adapters that turn its draws into GS writes | reference | GPU draw paths; `GSW_*` state-block addresses; calls into the game's VU1 kernel translations | Lift the device/present/capture/field-presenter parts; rewrite the draw adapters |
| `gfx/metal/em_fog_gs.h` | GS fog blend as measured (C and shader copy) and the fog coefficients | reference | Coefficients go through this game's translated fog-constant function | Keep the blend; replace the coefficient source |
| `gfx/metal/em_background_gs.h` | Asset format and GS state of one game's background grid | reference | Whole file | Example only |
| `gfx/metal/em_shadow_gs.h` | GS side of one game's drop-shadow chain: per-pass GS state, VU kernel arithmetic with VU truncation, clip helpers | reference | Whole file; the GIF-tag template table was removed | Example only |
| `gfx/offscreen/em_gfx_offscreen.c` | CPU-only display-free backend: the GS frame through `em_gs_world`, no presenter, refuses presented-image captures | reference | Repeats the Metal backend's draw adapters | Keep the null-presenter pattern |
| `gfx/d3d12/em_gfx_d3d12.c` | Skeleton: every entry returns -1 or does nothing | reference | n/a | Not implemented; entry-point list only |
| `gfx/vulkan/em_gfx_vk.c` | Skeleton, same as D3D12 | reference | n/a | Not implemented |

### platform/ — native window, input, movies

| File | Purpose | Status | Game-tied | Adapt |
|---|---|---|---|---|
| `platform/mac/em_platform_mac.m` | Cocoa window, CAMetalLayer-backed view, event pump, hidden window for headless and fast-forward starts; letters and digits mapped by physical key code (not layout character), focus loss reported as `EM_EVENT_FOCUS_LOST`, full-screen choice remembered, display kept awake while playing, the app shell (menu bar, Cmd-Q/Dock/logout quit through the frame loop's gate) | needs-config | `EM_APP_NAME`; `EM_FAST_UNTIL`; modifier keys as key events; needs `em_data_root.h`, `em_mac_shell.h` | Name, switches |
| `platform/mac/em_mac_shell.h` | The shell's API: install menu bar, quit handler / request / take, open-file and rebuild handlers, quit confirmation | needs-config | `EM_APP_NAME` | Name |
| `platform/mac/em_app_mac.m` | First-launch setup window (choose or drop a disc image, progress, retry), headless setup, "Rebuild Game Data" with `execv` relaunch, stop and already-open alerts | reference | needs `em_app.h`, `em_data_install.h`, `em_disc_check.h` (not in the library); strings | Write the three headers; reword |
| `em_data_root.c` (+ `include/em_data_root.h`) | Per-user data root (explicit env, per-user folder inside a bundle, else the checkout), one-copy-per-folder `flock` lock (`O_CLOEXEC`, survives an `execv` relaunch), log redirect, required-file list + format stamp check, safe tree removal | needs-config | `EM_APP_DIRNAME`, generated `em_asset_required.inc`; POSIX | Names, list, format number |
| `platform/mac/em_gamepad_mac.m` | GameController.framework to a DualShock pad state (macOS and iOS); rumble recorded only | needs-config | Dead zone chosen for this game's gait rings; needs `em_input.h`; reads neutral while the app is not frontmost | Dead zone; supply the input model |
| `platform/mac/em_movie_mac.m` | `em_movie.h` on AVAssetReader (macOS and iOS) | generic | None | Nothing |
| `platform/ios/em_platform_ios.m` | UIKit app: game thread, park while inactive, Documents working directory, log redirect, idle CADisplayLink asking for 120 Hz, controller note | needs-config | Log name, asset layout, `em_port_main`, audio session calls | Names and layout |
| `platform/linux/em_platform_linux.c` | Display-free window stub for headless runs; fails when not headless | generic | None | Write X11/Wayland for a visible runtime |
| `platform/linux/em_gamepad_linux.c` | Placeholder (no pad) | generic | None | Write evdev |
| `platform/linux/em_movie_cache.c` | `em_movie.h` over a locally exported decoded cache (EMMV v1) | generic | None | Nothing; the cache is disc-derived, keep it local |
| `platform/win/em_platform_win.c` | Skeleton: window creation returns NULL | generic | None | Not implemented |
| `platform/win/em_gamepad_win.c` | Placeholder (no pad) | generic | None | Write XInput |
| `platform/em_movie_unavailable.c` | `em_movie.h` that fails with a reason, for platforms without a decoder | generic | None | Nothing |

## How these fit together

```
game code (translated original functions)
   |  builds the original's GS packets / draw calls
   v
include/em_gfx.h  -- the only graphics API game code sees
   |
   +-- gfx/<api>/em_gfx_*.{m,c}        one backend per GPU API (or none: offscreen)
   |      |  Original profile: records the frame's GS register writes
   |      v
   |   gs/em_gs_world   record -> kick -> parse once -> workers draw row bands
   |      |                 (gs/gpu/* may draw the parsed list instead, EM_GS_GPU=1)
   |      v
   |   gs/em_gs_raster  the exact GS model: registers + GIF in, local memory out
   |      |
   |      v  512x224 CT32 field read back as RGBA rows
   |   gs/em_gs_display  where the field's texels go on the 4:3 picture
   |      v
   +-- backend presenter: nearest-neighbour blit of the field + 2D overlay pass
          |
          v
include/em_platform.h -> platform/<os>/   window, events, native surface handle
```

- **Layering rule (project convention).** Game code calls only `em_*` contracts. The
  platform layer never touches a GPU API: it creates the window and hands the backend
  an opaque native handle (macOS: the layer-backed `NSView`; iOS: the `CAMetalLayer`;
  Windows: the `HWND` and Linux: a display/window struct, both only planned). The backend owns the device
  and the swapchain.
- **Exact frame path.** In the Original profile no GPU draws the world. The backend
  turns each draw call into the GS register writes the original would have sent
  (`em_gs_world_write/prims/gif`), the kick hands the frame to `em_gs_world`, the
  model draws into GS local memory in strict mode, and the backend only shows the
  resulting field. A refused primitive, a span fault or a read of memory nothing
  uploaded latches a fault that stops the game (fail-stop, no stand-in).
- **Presentation.** `em_gs_display` decodes the privileged display registers the game
  stored and gives, for a point of the 512x448-line picture, the field texel to show
  (line doubling, the half-line field placed one line lower, DX/DY shifts, BGCOLOR
  outside). The Metal shader computes the same expression. Details:
  [../knowledge/ps2/display_and_fields.md](../knowledge/ps2/display_and_fields.md).
- **Headless.** `em_headless()` (in `em_platform.h`) makes the window hidden and the
  Metal backend render to an offscreen target of the same size; `em_gfx_request_capture`
  writes a BMP. The Linux build links `gfx/offscreen` and `platform/linux` instead and
  needs no display server or GPU. A headless run that asks for no picture skips the
  raster entirely (`em_gs_world_create_raster(0)`): frames are still recorded and
  parsed, so faults still latch.
- **GPU GS experiment.** `gs/gpu` draws the same parsed list with a Metal compute
  kernel into the same 4 MiB memory. The packer compiles the CPU model into itself so
  every setup value is the model's own; the kernel repeats integer arithmetic only.
  Status at the source commit: byte-identical on every dumped frame tried, off by
  default, a few spans per frame still drawn by the CPU model.

## Dependencies that were NOT copied

These headers are included by files here and belong to other parts of the port. A
`reference` file will not build without them or a replacement.

| Included header | Used by | What it is | Where to get the idea |
|---|---|---|---|
| `em_input.h` | `platform/mac/em_gamepad_mac.m` | The OS-free DualShock pad model (`EmPadState`, button bits, `em_input_set_gamepad`, round-gate stick mapping) | Port `src/em_input.{h,c}`; owned by the system-runtime part of this library if present |
| `em_math.h` | `gfx/metal/em_gfx_metal.m` | The port's small matrix helpers | Port `src/em_math.h` |
| `audio/ios/em_audio_ios.h` | `platform/ios/em_platform_ios.m` | iOS audio session begin / suspend | In this library at `runtime/audio/ios/` (copied by the audio part; resolves with `-I<runtime>`) |
| `game/em_fast.h` (`em_fast_flag`) | `include/em_platform.h` | Fast-forward phase flag of input playback | Define `int em_fast_flag = 0;` |
| `game/em_object_unit.h` | Metal and offscreen backends | Translation of one game's VU1 object kernel (per-unit triangles) | Game code: write your game's kernels (see [../knowledge/ps2/vu1_and_packets.md](../knowledge/ps2/vu1_and_packets.md)) |
| `game/em_lighting.h` | Metal backend | One game's light-matrix composition | Game code |
| `game/em_vu1_level_kernel.h`, `game/em_vu1_shadow_clip.h` | `gfx/metal/em_shadow_gs.h` | Translations of two VU1 programs of this game | Game code |
| `game/em_packet_chain_original.h` | `gfx/metal/em_fog_gs.h` | Translation of the function that computes this game's fog constants | Game code |

Also not copied (port paths, for reference): `src/main.c` (bring-up order, described in
platforms.md), `src/em_settings.{h,c}` (the switch struct), `Makefile`, `tests/gs_world_test.c`,
`tests/gs_swizzle_test.c`, `tests/gs_display_test.c`, `tests/gs_gpu_replay.m`,
`tools/ios/*` (build script, Xcode project, movie transcoder), `tools/platforms/*` (Linux
proof runner, container file, movie cache exporters).

## Removed from the copies

- `gfx/metal/em_shadow_gs.h`, `em_shadow_gs_clip_template`: the 16 literal words of four
  GIF-tag qwords that mirror a template block in the game's ELF. The function now zeroes
  its output and a comment says what the tags decode to and how to read them from the
  user's own ELF. Nothing else was changed in any file besides the added header.

Kept on purpose: GS hardware tables (block/column swizzle tables, register numbers), and
GS register *values* that describe one game's draw state in `reference` files (for
example a TEST or ALPHA value with its decoded meaning in the comment). They describe
behaviour, the way an address does; they are not asset or code bytes.

## Build flags the code assumes

- `-O2 -ffp-contract=off -Wall -Wextra`, never `-ffast-math`. The model's Z, STQ and
  barycentric terms change if a compiler fuses multiply-adds (see platforms.md,
  "Floating point").
- x86-64 Linux adds `-msse2 -mfpmath=sse`; Linux adds `-D_GNU_SOURCE`, links `-pthread -ldl -lm`.
- Objective-C files use manual reference counting (no ARC), except that
  `gs/gpu/em_gs_gpu.m` builds either way.
- macOS frameworks: Cocoa, GameController, Metal, QuartzCore, AudioToolbox,
  AVFoundation, CoreMedia, CoreVideo.

## Sources

- `extermination-port/src/gs/**`, `src/gfx/**`, `src/platform/**`, `src/em_gfx.h`,
  `src/em_platform.h`, `src/em_gamepad.h`, `src/em_movie.h` (the copied files)
- `extermination-port/Makefile`, `CLAUDE.md`, `docs/GS_GPU_DESIGN.md` (section 18),
  `docs/PORT_PROFILES.md`, `docs/LINUX.md`, `docs/IOS.md`
