# Render architecture for a PS2 native port

Use this when you design (or re-design) how a native PS2 port draws its picture:
what the game side hands to the renderer, where the exact Graphics Synthesizer (GS)
model sits, how the frame is presented and tested headless, and how to make an exact
software GS fast enough. It records what the Extermination port ended on, what it
tried first, and what each detour cost.

Related docs (do not duplicate, follow the links):
- GS hardware rules the rasterizer implements: [../ps2/gs_exact.md](../ps2/gs_exact.md)
- How the reference pixels were captured and compared: [../ps2/gs_conformance_method.md](../ps2/gs_conformance_method.md)
- VIF / VU1 / GIF packets and the kernels that produce the primitives: [../ps2/vu1_and_packets.md](../ps2/vu1_and_packets.md)
- Fields, parity, line doubling, picture position: [../ps2/display_and_fields.md](../ps2/display_and_fields.md)
- Exact GS as GPU compute (experiment): [gs_on_gpu.md](gs_on_gpu.md)
- Per-OS window / input / build layers: [platforms.md](platforms.md)
- Non-renderer performance (game thread, float model): [performance.md](performance.md), [../ps2/ee_float_model.md](../ps2/ee_float_model.md)
- The copied code and its generic / reference split: [../../runtime/README_GRAPHICS.md](../../runtime/README_GRAPHICS.md)

Claim labels used below: **[HW]** PS2 hardware / SDK fact, **[TOOL]** tool or host-API
behaviour (compiler, Metal, PCSX2), **[CONV]** project convention, **[MEAS]** measured
on the Extermination port (the clause says how). **unverified** means nobody checked.

---

## 1. What to do from day one (the short version)

1. **Make the renderer's input the GS's input.** The game side hands over GS register
   writes / GIF data / DMA chains exactly as the original builds them. Do not design a
   "modern" mesh-and-material contract first. [CONV; Extermination did, lived with it
   for almost four months and then replaced it piece by piece, section 6]
2. **Draw the faithful picture with a CPU model of the GS** that writes the GS's own
   4 MiB local memory, measured rule by rule against a reference renderer. A host GPU's
   rasterizer cannot be made pixel-identical by shader work alone. [MEAS: section 6's
   numbers]
3. **The backend only presents.** It uploads the finished field as a texture and shows
   it with nearest-neighbour sampling at 4:3. The platform layer never touches a GPU API
   and the GS model never touches a platform or GPU API. [CONV]
4. **Fail-stop instead of stand-ins.** A renderer call returns -1 with a printed reason
   when it cannot draw exactly what the original draws; the caller turns that into the
   scene's fault. The GS model runs in strict mode and refuses features no measurement
   has settled. [CONV]
5. **Pin floating-point contraction off in every build before writing the rasterizer**
   (`-ffp-contract=off`, never `-ffast-math`). [TOOL; section 7.6]
6. **Build the headless path first**: an offscreen target, a null presenter backend,
   and test hooks that read fields and whole GS memory. Every proof below depends on it.
7. **Optimize only behind a proof set and a random differential with negative
   controls** (section 7.5). The rasterizer went from about 36 ns to about 10 ns per
   drawn pixel without changing one output byte. [MEAS]

---

## 2. Layering

```
game code (translated original)            src/game/**
  builds the original's DMA chains, VIF codes, GIF packets, VU1 kernel outputs
        |            em_gfx.h  (the graphics contract; C, no GPU types)
        v
backend (one per GPU API)                  src/gfx/metal, d3d12, vulkan, offscreen
  - Original profile: forwards the calls to the GS world (records them), then
    presents the field the model drew, plus any GPU overlay still needed
  - Enhanced profile / GPU renderer: draws the same calls with GPU pipelines
        |            em_gs_world.h (plain C)          em_gs_display.h (plain C)
        v
GS world: recorder, residency, uploads,    src/gs/em_gs_world.c
  worker threads, field read-out
        |            em_gs_raster.h (plain C)
        v
GS model: registers + GIF in,              src/gs/em_gs_raster.c
  4 MiB swizzled local memory out
platform layer (window, input, audio)      src/platform/<os>, em_platform.h
  never includes a GPU header; the backend asks it for the native surface
```

Rules [CONV; port `CLAUDE.md` "Architecture" and "Hard rules"]:

- **Game code talks only to the `em_*` contracts.** No game file includes a backend
  or a GPU header.
- **The platform layer never touches a GPU API.** It owns the window, the event
  pump, the pad and `em_headless()`. The backend receives an `EmWindow *` and binds
  the native surface itself.
- **Zero third-party dependencies.** Window and renderer are written directly on
  each OS's native API (Cocoa + Metal, Win32 + D3D12, X11/Wayland + Vulkan, UIKit +
  Metal). No SDL / GLFW / bgfx / sokol, and nothing copied from an emulator.
- **`src/gs/**` is platform-independent C with no global state.** One `EmGs` per
  context; every backend calls the same code. This is what let a null presenter on
  Linux reproduce the macOS results on four compiler/architecture combinations
  [MEAS: `docs/LINUX.md`, arm64 and x86-64, GCC 14 and Clang 19: 703/906 conformance
  tests bit-exact on each, the same count as the macOS baseline; that record is of a
  past checkpoint and was not re-run on the final tree].
- **Each native stage names the original address it stands in for** (comments cite
  the original function, never its instructions).
- **Shared rule headers.** Where a GS rule must exist both in C and in a shader, one
  header holds both (the C function and the shader source string), and a test runs
  the C form against the reference. Extermination example: `em_fog_gs.h` holds the
  measured fog blend as C and as its one MSL copy; a conformance test compiles the
  real shader and compares 16,384 of 16,384 blend cases.

### 2.1 Who owns what

| Piece | Owns | Does not own |
|---|---|---|
| Game side | Building the frame's DMA list in the original's order; running the VU1 kernel translations on the CPU; walking its own lists into primitives or GIF data; the kick | Any pixel rule |
| `em_gs_raster` | Every GS drawing rule; the local-memory layout; transfers; CLUT loads; strict-mode refusals | Threads, frames, presentation |
| `em_gs_world` | Recording a frame as register writes; texture residency; draw/read barriers; uploads; worker threads; the field read-out; the fault latch | GS rules |
| `em_gs_frame` | Replay helpers (primitive records to register writes), PSMCT32 field to RGBA rows | Presentation choices |
| `em_gs_display` | The mapping from display registers + the field's draw offset to a placement on the 4:3 rectangle (pure C, unit-tested) | Drawing it |
| Backend | Presenting the field texture; the Enhanced GPU renderer; capture hooks | Deciding what is original |
| Platform | Window, input, audio device, headless switch | GPU API |

---

## 3. The graphics contract (`em_gfx.h`)

The Extermination contract is 1,259 lines and carries three generations of interface.
Read it as an archaeology of what does not work, then design the next one from
generation C alone. [MEAS: the header itself]

### 3.1 Three generations in one header

| Gen | What the game hands over | Calls (Extermination example) | Fate |
|---|---|---|---|
| A. "Modern renderer" | Meshes with an interchange vertex layout, bone palettes, a view-projection matrix, a light rig struct, fog near/far, overlay quads on a virtual 640x448 canvas | `em_gfx_mesh_create`, `em_gfx_draw_skinned[_tinted]`, `em_gfx_char_rig`, `em_gfx_spot_light`, `em_gfx_fog`, `em_gfx_overlay_rect/arc/glyph/sprite/backdrop`, `EM_GFX_MESH_GSMAT` | Survives only as the Enhanced GPU renderer and for a few frames not yet bound. Every piece needed invented rules (alpha cutout at 0.5, a flat N.L stand-in, a black clear) that later audits removed one by one |
| B. GS primitives with state | Kicked vertices as register words (`EmGfxGsVertex`: 12.4 X/Y, Z, F, RGBA, Q/S/T as binary32 words, UV), `PRIM`, the state registers the list set (`EmGfxGsPrim.set`), the environment (`EmGfxGsEnv`: FRAME, ZBUF, XYOFFSET, SCISSOR, PRMODECONT, DTHE, FBA, PABE, TEXA, SCANMSK, both contexts) | `em_gfx_gs_prims`, `em_gfx_gs_opaque`, `em_gfx_object_unit`, `em_gfx_background_prims[_env]`, `em_gfx_shadow_*`, `em_gfx_gs_frame`, `em_gfx_gs_page_pass`, `em_gfx_object_texture` (TEX0-keyed, GS alpha not rescaled) | Correct input; first drawn by GPU pipelines that imitate the GS pixel path, then recorded for the CPU model unchanged |
| C. Raw GS traffic | The GIF data of a kicked list or list segment, the VIF1 source chain of an upload, the head (draw environment + clear) of the kicked list, the privileged display registers, a host read of GS memory | `em_gfx_gs_gif_frame`, `em_gfx_gs_world_gif`, `em_gfx_gs_world_tail`, `em_gfx_gs_upload`, `em_gfx_gs_world_kick`, `em_gfx_gs_head`, `em_gfx_gs_display_store`, `em_gfx_gs_store_image`, `em_gfx_gs_memory_load` | Where the port ended. The renderer needs no game knowledge at all |

What the progression teaches [CONV, from MEAS]:

- **Every abstraction above the GS register level lost information the original
  depends on**: draw order inside a list, the half-line draw offset written after the
  frame's draws were built, a state block's side effects (a `TEX0` write reloads the
  CLUT), destination alpha used as a stencil, a pass that reads the buffer it is
  drawing. Generation B and C calls exist because each of those turned up.
- **A contract call per original mechanism does not scale.** Generation A/B grew a
  call (and backend code) for the shadow chain, the background grid, object units, the
  chain page, list frames, the depth-of-field pass, slot-1 packets. Generation C needs
  none of them: they are all GIF data.
- **Keep the fail-stop return.** Every generation B/C call returns 0 or -1; -1 prints
  the reason once and the caller faults. "There is no stand-in" is written into each
  call's contract.

### 3.2 A minimal contract for the next port

Start with only this (names illustrative; all C types, no GPU types):

| Call | Purpose |
|---|---|
| `gfx_create(window)` / `gfx_destroy` | Bind the device to the native surface (NULL window: headless target) |
| `gfx_begin_frame` / `gfx_end_frame` | One presentation frame; end presents |
| `gfx_gs_upload(chain, bytes)` | A texture upload as the game's loader sends it (VIF1 chain: DIRECT GIF data with transfer registers and IMAGE data); writes GS local memory, marks blocks resident |
| `gfx_gs_memory_load(path)` | A GS memory image produced locally from the user's disc for uploads the port's boot does not execute |
| `gfx_gs_frame_begin()` | Start recording the frame's list |
| `gfx_gs_gif(gif, bytes)` | GIF data in list order (PACKED / REGLIST / IMAGE) |
| `gfx_gs_kick(head, bytes)` | The kicked list's head (draw environment, clear); hands the frame to the model |
| `gfx_gs_display_store(addr, value)` | A privileged register store (PMODE, SMODE2, DISPFB, DISPLAY, BGCOLOR) |
| `gfx_gs_store_image(...)` | Local-to-host read-back (games read Z or colour back) |
| `gfx_gs_fault()` | The latched fault text, or NULL |
| Test hooks: `gfx_gs_field_read`, `gfx_gs_memory_read`, `gfx_request_capture`, `gfx_gs_cost`, `gfx_present_cost` | Proof and profiling |
| `gfx_gs_raster(on)` / `gfx_present_hold(on)` | Headless raster skip; fast-forward without presenting |

Add an Enhanced (GPU) path later, fed by the same primitives the walkers already
produce (generation B records are a good tap point for it). Do not let it define the
contract.

### 3.3 Contract conventions worth copying

- **Register words verbatim.** Vertices carry the 12.4 fixed-point X/Y, the 24/32-bit
  Z and the binary32 *words* of S, T, Q. Never convert to host floats at the
  boundary; the GS model's rounding starts from the words. [CONV]
- **State is "what the list wrote", with a `set` mask.** A register the list never
  wrote is the frame's, and a primitive that needs one it lacks faults rather than
  guessing. [CONV]
- **Original memory by address.** State blocks the game owns (boot-built GS register
  blocks) are read through a `read(ctx, address, size)` callback at their original
  addresses instead of being copied into the renderer. [CONV]
- **Texture alpha is the GS's** (0x80 = 1.0, 0..0xFF kept). Rescaling to 0..255
  loses the headroom the GS blend uses. [HW: GS alpha convention; CONV]
- **Per-frame state resets at `begin_frame`** (canvas, fog, rigs), and "with nothing
  queued the pass does not run, the frame is bit-identical to builds without it".
  That sentence in each call's contract is what lets old captures stay valid. [CONV]
- **Budgets fail loudly.** Fixed per-frame queues document their capacity and what
  drove it (Extermination example: 2,376 decor records in one captured UI frame, so
  the queue is 4,096). [CONV]

---

## 4. The exact software GS as the faithful renderer

### 4.1 Frame life cycle

1. **Uploads** reach the model as the loader sends them (a VIF1 chain whose DIRECT
   data hold transfer-register writes and IMAGE data). They are written after the
   workers finish the previous frame; the written blocks become *resident*. Uploads
   the port's boot never executes come from a memory image generated locally from the
   user's disc (never shipped).
2. **Record.** From the frame's declaration to the kick, every draw becomes the
   register writes it is: state, `PRIM`, then per vertex `RGBAQ`, `ST`/`UV`,
   `XYZF2`/`XYZ2`. A state register is recorded only when its value changes; a state
   block or a re-sent environment resets that cache.
3. **Kick.** The game hands over the head of the kicked list (draw environment and
   clear). The model runs head, then body. Recording first and drawing at the kick
   is required, not an optimization: **[HW/MEAS]** the GS executes the list after the
   kick, and the original writes parts of the head (the field's half-line `XYOFFSET`)
   *after* the frame's draws were built (Extermination example: the frame-flush
   routine at 001D2300 writes it at the kick).
4. **Parse once, draw in bands.** One parser decodes the frame into spans; worker
   threads draw row bands of each segment (section 7.3).
5. **Field read-out.** The buffer the head's `FRAME_1` names is de-swizzled into
   RGBA rows (512x224 in Extermination) for the backend.
6. **Present** one tick later (4.4), then the display placement of
   [display_and_fields.md](../ps2/display_and_fields.md).

### 4.2 The recorder's checks (all fail-stop)

| Check | Rule | Why |
|---|---|---|
| Strict mode | A primitive needing a feature no capture settled is refused (not drawn) and faults the frame | The picture is either measured or not shown. See the refusal list in [gs_exact.md](../ps2/gs_exact.md) |
| Residency | Every textured primitive's reachable texels and CLUT must lie in blocks an upload wrote or a buffer the model drew | Catches a missing upload or a wrong `TEX0` at the first frame instead of as garbage pixels |
| Known `TEX0` | The recorder must have seen the `TEX0` of the primitive's context in this frame (unknown at frame start, after the environment is re-sent, after `TEX2`); unknown `CLAMP` is taken as REPEAT (widest read) | The recorder orders reads against draws from it |
| Draw/read barriers | A barrier goes before a primitive that reads blocks drawn since the last barrier, and before a draw into blocks read since then; also at the first draw over uploaded memory after a read | Workers draw bands concurrently; a barrier makes every band finish first |
| No transfer in a recorded world frame | A transfer register or IMAGE packet in a recorded frame faults (frames that are pure GIF data take a separate whole-stream path on one thread) | Extermination uploads only during loads; a game that streams textures mid-list needs transfers as ordered operations |
| Fault latch | The first fault's text is kept; it surfaces at the wait for the frame and stops the game | Faults are asynchronous (workers) |

### 4.3 GS memory is the whole state

- The model's only output is the 4 MiB local memory in the GS's own layout: colour
  buffers, Z buffers, textures, CLUTs, render targets. It persists across frames, as
  the GS's does. [HW]
- Render-to-texture, feedback passes and "a buffer read through another format" need
  no special code: they are reads of the same memory. Extermination example: the
  depth-of-field pass copies the field into a 256x256 buffer four times and blends it
  back under a Z test; that buffer's blocks are also the drop shadow's 128x128 target
  at another buffer width. The model draws both with no knowledge of either effect,
  bit-exact on all captured frames of the original's pass (every word of local
  memory). [MEAS: `test_dof_pass_reference`]
- **Whole-memory comparison is the strongest test.** Dump the reference renderer's
  GS memory after a frame and compare all 4 MiB, not just the visible field: Z,
  targets and textures are checked for free. [CONV]
- A host read (`store_image`) waits for the frames kicked so far, then reads memory.
  Games use it (Extermination example: the main loop reads Z back for a flare
  effect), so the model cannot be "write-only".

### 4.4 Pipelining equals the PS2's own latency

- **[HW/MEAS]** The GS draws a kicked list while the EE builds the next one, and the
  display shows a buffer one tick after its list was kicked (measured in emulator
  captures: the list built in tick s0-s1 is drawn in s1-s2 and displayed at s2).
- So the kick returns at once; the next kick (or the next frame that shows no field)
  waits for the workers. The backend rotates three field textures, each reused only
  after the GPU finished with it. The game logic sees no difference, and the port's
  frame delay is the original's, not an added one.
- Consequence: a frame's fault surfaces one call later, at the wait.
- Frames that draw nothing present the buffer's previous picture again, as the
  display scans it; a head that only clears Z leaves colour alone. This case needs
  the head run through the model alone as a probe. Details:
  [display_and_fields.md](../ps2/display_and_fields.md).

### 4.5 What is still drawn by the GPU, and why that is debt

- Extermination kept a GPU **2D overlay pass** (message glyphs, letterbox bars,
  screen fade) drawn over the presented field for six weeks. Measured cost of that
  shortcut: at one reference point the bare field matched the original on 0.04 % of
  pixels while the presented frame matched on 87 %, because the original's buffer
  holds the fade and the bars. The comparison harness had to read back the presented
  frame instead of the field. [MEAS: `GS_EXACT.md` 10.1]
- The overlay was retired once the original's own 2D packets (the list's second slot,
  drawn last on the state the page left) were walked into the model in the original's
  order. Do that from the start: 2D is GIF data like everything else.
- Movies: the port presents decoded movie frames with the GPU; the movie's own GS
  writes are not modelled. The next world frame's head clears and redraws the field,
  and a world list built before a blocking movie is dropped, as the original restarts
  it. **unverified** for games that composite movies with GS draws.

---

## 5. Presentation, headless rendering and test hooks

### 5.1 Presenting the field

- Upload the field's RGBA rows into a texture, draw one quad into the largest
  centred 4:3 rectangle of the drawable with **nearest-neighbour** sampling, bars
  black. No smoothing, no CRT simulation in the faithful profile. [CONV; profile
  rules in `PORT_PROFILES.md`]
- Field placement (line doubling at the interlaced height, half-line fields one line
  lower, picture position from DISPLAY DX/DY, BGCOLOR where uncovered) is pure C in
  `em_gs_display` and unit-tested without a GPU. See
  [display_and_fields.md](../ps2/display_and_fields.md).
- **Draw every frame into an offscreen texture; take the window's drawable only at
  commit and blit.** [TOOL: Metal / CAMetalLayer on a 120 Hz display; MEAS] Taking the
  drawable at the top of the frame and holding it until the next kick blocked the
  game thread 2.0-5.5 ms per tick in `nextDrawable` (mean 2.5 ms, 761 of 1,310 ticks
  over 1 ms); after the change the wait is 0.04 ms. An earlier iOS measurement on a
  60 Hz panel saw about 15 ms. The blit is byte for byte (1,800 presented frames read
  back, 0 differ).
  Symptom: the game is "slow" in a window but fine headless.
  Cost: the first profiling pass ranked this last and unmeasured; an adversarial
  review moved it first.
- A fully covered or minimized window presents nothing but still draws and commits.

### 5.2 Headless modes (three levels)

| Level | What runs | Use |
|---|---|---|
| Headless, raster on | Everything; the frame is drawn into the offscreen target; captures and field reads work | Pixel tests, captures, video |
| Headless raster skip | Every frame is recorded and parsed (all residency, order, strict and malformed-packet faults still latch) but no span is drawn; uploads and pure-GIF frames still write memory; a picture read or capture fail-stops | Logic tests, long replays. Cut total CPU about 3x on the first level [MEAS: P18] |
| Null presenter backend (`gfx/offscreen`) | The CPU GS model with no GPU API at all; overlays and legacy meshes produce no output; presented-image tests are refused, not faked | Other operating systems and CI before their GPU backend exists |

Rules [CONV]:
- The raster skip is safe only because **nothing the game reads comes from the
  raster** (it reads the fault, the recording state, the enabled flag). Prove that
  before adding such a skip. A game that reads GS memory back into game logic
  (4.3) must keep the raster for those reads.
- The skip is decided in `main()`, not in the backend constructor: tests that link the
  backend directly must keep drawing. (The first version decided it in `gfx_create`
  and broke a capture test.)
- Automatic selection by environment-variable name (any variable naming CAPTURE,
  PRESENT, DUMP, PIXEL... keeps the raster) worked, with an explicit override both
  ways.
- Headless runs are unpaced by default; windowed runs pace to the field rate.

### 5.3 Test hooks that paid for themselves

| Hook | What it returns | Used by |
|---|---|---|
| Field read | The presented field's bytes + its `FRAME` | Pixel harness against reference frames |
| Whole memory read | All 4 MiB after the frame | Comparison with an emulator's GS memory dump; GPU-vs-CPU model equality |
| Surface / target read | A named buffer as RGBA | Render-target tests (shadow silhouette) |
| Capture-next-frame | The presented frame as an image, written inside `end_frame` | Screenshot regression, presentation checks |
| Frame stream dump | The recorded stream of a frame (disc-derived: ignored build folder only) | Replay benches, the GPU model's proof |
| Cost counters | Wall time, busiest worker CPU, all-worker CPU, pixels; time blocked on the drawable; time waiting for the field | Every measurement in section 7 |
| Present log | One line per presented frame (hash, tag) | "Frames that draw nothing" check, video alignment |

---

## 6. History lesson: GPU-native approximations do not converge

What Extermination tried first, in order, and what each stage measured. Labels are
[MEAS] from `GS_EXACT.md` section 10 unless noted. "Exact pixels" counts pixels whose
three channels equal the reference software renderer's, of 114,688 per field.

| Stage | Renderer | Result at an exact-camera reference point |
|---|---|---|
| 1 | Modern meshes + invented material rules (alpha cutout at 0.5, alpha blend, black clear, a stand-in light) | Not measurable; "looks right" only. Later audits found the original has no per-frame colour clear (a textured background grid fills the frame), a different alpha test, no blending on level geometry, and prebaked lighting |
| 2 | Original primitives (kernel outputs) drawn by GPU pipelines with the decoded GS state; GS rules written into shaders (fog at the measured 8.7 weight, GS bilinear weights, framebuffer fetch for blends, destination-alpha passes) | 24.9-28.6 % exact; after more shader work 28.8-30.9 %, and 47.4 % in the best scene. The rest is a +-1 floor on every surface: each channel alone is exact on about half the pixels |
| 3 | CPU GS model draws the world field; GPU draws 2D over it | 87.2 % and 98.6 % at the two same-phase points |
| 4 | + the depth-of-field pass through the model | 92.4 % at the first point; the remaining pixels are game-state differences (random-number-driven particles, an animation phase), not rasterization |
| 5 | Designed probes and whole captured frames | 703 of 906 conformance tests bit-exact with every residue counted; the depth-of-field pass and five UI page families bit-exact on every captured frame, all of local memory |

Why stage 2 cannot reach exact [MEAS/TOOL]:
- The host GPU interpolates attributes in floating point at its own sample points;
  the GS uses fixed-point DDAs with specific truncation ([gs_exact.md](../ps2/gs_exact.md)).
  Shader arithmetic can copy the pixel pipeline, but not the interpolators feeding it.
- Coverage rules differ on edges and lines.
- GS depth is an integer (24/32 bit); the GPU path used float depth.
- Order-dependent blending inside one draw needs framebuffer fetch or an equivalent
  (the Metal path refuses GPUs without it; the iOS simulator lacks it; the D3D12 and
  Vulkan equivalents were never built, **unverified**); alpha-test fail modes that
  keep only colour or only depth, destination-alpha tests and channel masks all need
  per-feature pipeline tricks.
- Passes that read GS memory (the field as a texture, Z as a texture) have nothing to
  read: the GPU renderer simply walked over the depth-of-field pass.

Costs:
- **Cost: almost four months** with the mesh-and-material renderer (stage 1) as the
  port's only path before the first original GS state reached it, then about two
  weeks of shader-side GS rules (stage 2) that the CPU model made redundant for the
  faithful profile ten days after its first commit. [MEAS: first-commit dates of the
  contract, the GS-state change, the model and the world binding in the port's git
  log]
- **Cost: about 5,500 lines** of Metal backend, most of it stage-2 pipelines that now
  serve only the Enhanced profile, plus skeleton D3D12 and Vulkan backends that had to
  stub every stage-A/B call.
- Textures were first decoded from emulator captures; a release cannot ship that, so
  every texture later needed a disc-only path that replays the game's own uploads into
  GS memory. With the GS model, "textures" are just uploads: no decode step exists.

What the stage-2 work was still good for:
- It forced decoding the real GS state per draw class (a per-texture record of TEST,
  ALPHA, TEX0/TEX1, CLAMP), which became the model's inputs.
- The shared rule headers (2) and the pixel harness came from it.
- It is the Enhanced profile's renderer (higher resolution, filtering), which never
  claims exactness.

**Rule for the next port:** write the conformance probes and the CPU GS model as
soon as the first original primitives exist. Use a GPU renderer only as the
non-faithful profile. Turn "looks like the original" into a number on the first day
a frame is drawn (a pixel harness against reference frames at the same game state).

Related trap, measured the hard way: a whole-frame comparison is only as good as the
game-state alignment. Field phase (which buffer, which half line), random-number
streams and animation phase each cost whole percentage tens of "exact pixels" while
the rasterizer was already right. Compare designed probes and captured GS streams
for rasterizer truth; use live-frame comparisons to find missing passes.
See [gs_conformance_method.md](../ps2/gs_conformance_method.md).

---

## 7. Performance of the exact software rasterizer

All numbers [MEAS] on an Apple M1 Pro (8 performance + 2 efficiency cores),
headless, quiet machine, `-O2 -ffp-contract=off`, from `PERFORMANCE.md`. Scenes are
Extermination's first two areas. Treat ratios as portable, absolute times as one
machine's.

### 7.1 Where the time goes

- **A PS2 game is fill-bound.** A normal in-level frame drew 1.47 million pixels,
  12.8 times the 512x224 field; effects pushed it to 2.1-2.7 million. A full-screen
  feedback pass (depth of field) ran in every in-level frame and was 35 % of GS CPU.
- A readable reference model cost about **36 ns per drawn pixel**: 52-60 ms of one
  core per frame, 77-91 ms in the heaviest scene. Spread over 7 threads it barely fit
  the 16.68 ms tick.
- Profile shape before optimization: texel fetch + bilinear sample 44 % of worker
  time, pixel pipeline + address computation about 33 %, per-worker replay of the
  command stream 6 %, idle 14-22 %.
- The emulator's software renderer drew the same frames at about one sixth of that
  (black-box benchmark, no emulator source read): evidence the hardware can do it.
- The game logic, VU1 kernel translations and exact float model together were
  8.5-14 ms per tick; see [performance.md](performance.md).

### 7.2 The ladder (every step drew the same bytes)

| Step | Change | Measured gain |
|---|---|---|
| Contraction pin | `-ffp-contract=off` everywhere (7.6) | Costs +2 % GS CPU; it is a fidelity fix |
| Present path | Drawable taken at commit (5.1) | 2.0-5.5 ms per windowed tick |
| Worker count + QoS | Performance cores less two (game thread; audio/window threads), at most 8; workers at the game thread's QoS | 6 workers beat 7 and 8 on an 8-P-core machine under ordinary desktop load; ticks over the period fell by half or more |
| Per-column sprite U | A sprite's U depends on x alone: compute once per column, same expression | Feedback pass 7.5 % cheaper; 0.3-1.8 ms of busiest worker |
| Trivial sprite fill | Clears and flat fills bypass the pixel pipeline | 7.4x on those sprites; about 1 ms per frame |
| Separable swizzle tables | address = base + rowtab[width][y] + coltab[x], sampled from the address functions (no layout of their own) | GS frame 15.7 % cheaper |
| Early Z | Scissor, Z test and destination-alpha test before the texture sample; triangle attributes computed only for pixels that passed | 32-49 % of samples avoided; GS frame 17-28 % cheaper |
| Decoded texture cache | Linear 32-bit copies with the palette applied, per worker, keyed by texture + reachable rectangle + palette; rows decoded on first read; invalidated by page stamps | 13.7 % per pixel (estimated 2x: the bilinear arithmetic remained) |
| Specialized span loops | 18 loops from 3 templates (textured sprite, textured triangle, untextured triangle x Z mode x blend) with state hoisted and the pipeline inlined; generic path untouched for the rest | Per-pixel cost -41 %; 85-87 % of pixels take a loop |
| Parse once + band queue | One parser, spans in a list, two bands per worker per segment from a queue, idle workers split a running band, next frame parsed early on the game thread | Busiest worker -1.4 to -1.9 ms; stragglers on slow cores no longer set the frame |
| **Total** | | **3.0-3.9x** less GS CPU per frame (9.7-11.7 ns per pixel); busiest of 6 workers 3.7-5.1 ms; a 3-worker run went from 50-84 % speed to full speed |

After the ladder the exact model costs 2.0-2.4x the emulator's software renderer on
one core (6-8x before), and the game thread, not the GS, sets the tick.

### 7.3 Threading rules that keep it exact

- **A pixel must receive the writes one sequential model would make, in list
  order.** Rows are the unit: each band of rows is drawn by one worker, its
  primitives in list order with the state they were queued with. Any partition of
  rows gives the same bytes; N workers must equal 1 worker in a test run under the
  thread sanitizer.
- **Barriers** (4.2) split the frame into segments; every band of a segment ends
  before any band of the next starts.
- **Parse once.** The first design had every worker replay every register write and
  set up every primitive (static 4-row interleave): +2.1 ms CPU per extra worker,
  about 75 % efficiency at 7 workers, 8 worse than 7, and the frame waited for the
  slowest core at every barrier.
- **Dynamic bands** matter on mixed core types: a band on an efficiency core is
  split for a faster worker. Thread affinity and per-thread core type are not
  available on Apple platforms, so a weighted static partition is not an option.
  [TOOL]
- **CLUT loads are the parser's only memory read.** A load from a page the frame's
  own spans draw ends the segment and waits until everything so far is drawn. An
  earlier version refused such frames when more than one worker drew, which made the
  worker count decide whether a frame was drawable; fixed.
- **Per-worker caches need stamps for work the worker skipped.** Each worker's
  decoded-texture copies must be told the pages written by spans other workers drew.
- **More workers cost more total CPU** for the same bytes (17-54 % more from 3 to 6
  to 10 workers). The latency-optimal count is not the energy-optimal one; choosing
  between them is a product decision.
- One-worker hosts draw on the game thread and ran at 49-78 % speed. Give every
  platform worker threads (or at least one worker beside the game thread) before
  judging it.

### 7.4 What did not help, or was declined

| Idea | Outcome |
|---|---|
| `-O3`, LTO, `-mcpu` tuning | Same bytes, no shorter tick (-O3: +0.8-1.7 % on one pass, slower game thread). Kept `-O2` |
| Texture-lookup "cliff" (1024-entry linear search) | Cliff never reached (348 entries max), but the linear search itself cost 0.5-0.9 ms per tick: made a hash. Counters before theories |
| Gating diagnostics digests / host floats in VU programs | Real main-thread gains (0.6-1.9 ms) but no change where the GS workers set the tick. Find the critical path first |
| NEON/SIMD in the span loops ("L1", estimated 2-4x on the loops) | **Declined by the project owner**: not needed on the development machine after the ladder, and moving the work to GPU compute was judged the better energy route. Ask before starting it. If done: lane-wise float ops match scalar rounding on AArch64, but never use a fused multiply-add where the source has two roundings |
| Cheaper shared arithmetic (replace the model's binary64 chains with an exact rational form) | Not done: changes the reference; needs the whole proof set with unchanged counts |
| Skipping or cheapening the feedback pass, dynamic resolution, frame skipping, fewer particles | Change the picture or the game: Enhanced-profile decisions only, never the faithful path |
| Exact GS on the GPU ("L2") | Built as a demo, byte-identical, CPU time down 5-7x, wall time worse than 6 workers, energy unmeasured: [gs_on_gpu.md](gs_on_gpu.md) |

Project rule [CONV]: a faster route that keeps the faithful picture exact is always
taken; exactness is never traded; the measure is energy and CPU time, not "fits the
tick on my machine".

### 7.5 How each optimization was proven

1. **A fixed proof set**, run with the exhaustive switch for every step: the
   conformance tests (colour and Z, pixel for pixel, same open counts line for line),
   N-workers-equal-one under the thread sanitizer, captured-frame tests (all of local
   memory), fog and memory references, the pixel harness, the level smokes.
2. **A random differential against the previous build.** Seeded batches of random
   states and primitives over every format, wrap, CLUT mode, test, blend and scissor,
   biased toward the optimized states; compare a hash of all 4 MiB plus drawn and
   refused counts per frame.
3. **Negative controls.** Plant plausible single-rule mistakes in a copy of the
   sources; the differential or a unit test must catch every one (8, 12 and 15
   mutants in three steps). One mutant escaped the differential and was caught only
   by a deterministic unit test: write that test, do not rely on random coverage.
4. **A live self-check switch**: draw each primitive by the generic path, restore
   its words, draw it by the fast path, compare (1.12 billion primitives on the real
   route, 0 differences).
5. **A census before specializing**: a measurement-only build that times each drawn
   primitive by state decides which loops to write. In Extermination four families
   (textured triangles 54 %, the feedback pass 35 %, flat untextured triangles 8 %,
   effect sprites) covered 97 % of GS CPU.
6. **Tables are samples of the reference functions**, tested exhaustively against
   them (2.15 billion addresses), so they define no layout of their own.

The differentials found real concurrency bugs that no game frame had exposed:
palette snapshots keyed per list while two frames' lists were alive, a band reading
its segment's end before the published count, a missing barrier for a second read
after a barrier, and a read of uploaded memory racing its first draw.

### 7.6 Exactness hazards for any rasterizer change

- **Fused multiply-add.** [TOOL: Apple clang contracts `a*b+c` within an expression
  on arm64; GCC contracts across statements; baseline x86-64 has no FMA] Without the
  pin the same source built different arithmetic per platform: 13 fused sites in the
  rasterizer's draw path (sprite S/T interpolation, the triangle Z row start and step,
  barycentric weights and the S/T/Q sums), 915 across the port. The proof set could
  not tell the forms apart, so the pin was chosen on principle: every `a*b+c` rounds
  twice, as written and as the PS2's FPU and VUs compute (they have no fused form
  [HW]). Windows needs `/fp:precise` without contraction or
  `clang-cl /clang:-ffp-contract=off`. **unverified**: which form the reference
  renderer uses at each site.
- **Do not regroup float expressions.** Stepping Z incrementally instead of
  `zrow + (x - xd) * zstep`, or reordering a sum, changes bits. Optimizations hoist
  and cache; they copy coordinate expressions verbatim.
- **Runtime-compiled shaders default to fast math** [TOOL: Metal]. Irrelevant to the
  CPU model, but any shader that claims a GS rule needs a conformance test against the
  C form.
- **Machine load dominates multi-thread measurements.** Gate each run on idle CPU
  (70 % idle, three readings), interleave arms (A B B A), log background processes,
  compare only interleaved pairs. Background load once produced 78-740 of 1,300 ticks
  over the period against 0-23 on a quiet machine.
- **A late tick is slow motion, not a dropped frame**: the original runs one logic
  tick per frame and never skips, so the faithful port does the same. Speed =
  n x period / sum(max(wall, period)).

---

## 8. Pitfall checklist

- [ ] No game file includes a GPU or backend header; no platform file includes a GPU
      header; `src/gs` includes neither.
- [ ] The renderer's inputs are register words / GIF data, not host floats or meshes.
- [ ] Every renderer call has a fail-stop return and no stand-in.
- [ ] The frame is recorded and drawn at the kick, head first.
- [ ] Texture residency and draw/read barriers are checked by the recorder.
- [ ] 2D (HUD, fades, text) goes through the model too, in the list's order.
- [ ] Whole GS memory can be dumped and compared after any frame.
- [ ] Headless target, null presenter and raster skip exist; the skip is decided in
      `main()` and proven not to feed game logic.
- [ ] `-ffp-contract=off` in every build, test and shader that claims a GS rule.
- [ ] N workers equal 1 worker under the thread sanitizer, with barrier cases drawn
      deterministically.
- [ ] Every optimization has a differential against the previous build and planted
      mutants.
- [ ] The drawable is acquired at commit, not at frame start.
- [ ] Pixel comparisons state the game-state alignment (field phase, random stream).

---

## Sources

Port repo (`extermination-port` @ aaa50ba1):
- `src/em_gfx.h`, `src/gs/em_gs_world.h`, `src/gs/em_gs_raster.h`, `src/gs/em_gs_frame.h`,
  `src/gs/em_gs_display.h`
- `src/gfx/offscreen/em_gfx_offscreen.c`, `src/gfx/d3d12/em_gfx_d3d12.c`,
  `src/gfx/vulkan/em_gfx_vk.c`, `src/gfx/metal/em_gfx_metal.m` (structure only),
  `src/gfx/metal/em_fog_gs.h`, `em_background_gs.h`, `em_shadow_gs.h`
- `docs/GS_EXACT.md` (intro, sections 1, 6, 9, 10, 10.1, 10.2, 12)
- `docs/PERFORMANCE.md` (sections 1-7, Progress P1-P19, the review appendix)
- `docs/PORT_PROFILES.md`, `docs/LINUX.md`, `docs/LEVEL_MATERIALS.md`,
  `docs/BACKGROUND.md`, `docs/DISC_TEXTURES.md`, `docs/RENDER_VERIFY_REST.md`
- `CLAUDE.md` ("Hard rules", "Architecture", "Verification")

Decomp repo (`Extermination` @ 61be81f3):
- `docs/PIPELINE_PERF.md` (headless raster skip, paced CPU figures)

Project memory: `performance-energy-principle.md`, `finish-line-goal.md`,
`port-two-profiles.md`.
