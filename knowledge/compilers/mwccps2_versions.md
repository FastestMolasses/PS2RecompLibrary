# mwccps2 builds, flags and per-file routing

Use this when you set up the CodeWarrior side of a PS2 matching build, decide which
compiler build a file should use, or meet a residual that no source spelling moves and
wonder whether it is a compiler-version difference. How to get and run the binaries
(wibo, qemu, container) is in [toolchain_setup.md](toolchain_setup.md); ee-gcc is in
[eegcc.md](eegcc.md).

Claims are *compiler behaviour* (build named), *tool behaviour* or *project convention*
as marked. "Ext." = Extermination (SCUS-97112), whose boot ELF `.comment` reads
`MW MIPS C Compiler (2.3.1.01)`.

## 1. The builds

| Routing name | Product build (decomp.me compiler id) | Reports in `.comment` | Status in the project |
|---|---|---|---|
| `mwcc` (default) | 2.3, build 991202 (`mwcps2-2.3-991202`, `mwccmips.exe`) | 2.3.1.01 | Installed; about 570 files still build with it (the first-matched small functions and the assembly-bodied units) |
| `mwcc233` | 2.3.3, build 000906 (`mwcps2-2.3.3-000906`, `mwccps2.exe`) | 2.3.1.01 | Installed; the workhorse: 1709 of 2955 files |
| `mwcc24` | 2.4, build 001213 | 2.4.1.01 | Installed; 2 files |
| `mwcc30`, `mwcc301` | 3.0 build 011126, 3.0.1 build 020123 | 2.4.1.01 | Tried and removed: different code generation |
| (the original's) | unknown; behaves like something between 991202 and 000906 | 2.3.1.01 | Not available |

- The `.comment` string is the compiler **core** version, not the product build: both
  991202 and 000906 emit `2.3.1.01`. It narrows the family; it does not identify the
  build. *Tool behaviour, measured on the binaries.*
- Legitimacy (*project convention*): byte-identity of the loadable image is the only
  criterion, and `.comment` is not in the loadable region. A later build that reproduces
  a function's bytes is a valid match, exactly as with the SDK's ee-gcc objects.
- 3.0 / 3.0.1 save registers with 64-bit stores and move with 64-bit adds where the game
  has 128-bit saves and byte-add moves: 43..88% on near-misses, useless. 2.4-001213
  produced the same bytes as 2.3.3 on every near-miss of the regalloc / branch-layout
  class it was tried on, and copies slot fillers like 2.3.3.

## 2. What differs between 991202 and 2.3.3

| Behaviour | 991202 | 2.3.3 (and 2.4) | Original (Ext.) |
|---|---|---|---|
| Conditional slot when the successor starts with a constant store / safe op | Fills from the fall-through | Leaves empty in the "clean store" family | Empty |
| Float-branch, unconditional-branch and store-address upper-half fills | Speculates | Does not, in the measured family | Does not |
| Slot filler taken from a branch target | **Moved** (no copy left) | **Copied** (dead duplicate stays at the label) | Both occur, in different functions |
| Relocated upper-half load into switch slots | Speculates | Does not | Sometimes (with 2.3.3-style loops) |
| Jump-table address build | Index shift scheduled before / between the address halves | Halves adjacent | Halves adjacent |
| Sum of products (one note) | Separate multiply and add in some distance functions | Multiply-accumulate pair | Pair |
| Join label inside a loop | "never padded" (early note) | Padded to 8 bytes on final offsets | Padded on offsets that omit hazard no-ops |
| Calls to float runtime helpers (float-to-int, float-to-double) | not measured separately | Ordinary one-float-argument call | First two argument registers treated as read by the call |

Measured cost of a global switch (*project measurement*): moving all 1102 then-matched
991202 units to 2.3.3 gave 966 unchanged, 12 fixed, **41 regressed**. So never change
the project default to chase a few functions; route per file.

History worth knowing (so old notes can be read correctly):

1. First conclusion: "the compiler is pinned exactly (`.comment` identical), so every
   residual is a source puzzle" and "the game was built with 991202, not 2.3.3".
2. Then 2.3.3 used **per file** matched the whole "empty delay slot" family: about 500
   functions in one campaign. The earlier warning applied to a global switch only.
3. Final state: most game code matches only under 2.3.3, a minority only under 991202,
   and a residue (the classes in §5) needs slot behaviour of one with scheduling of the
   other. The project's reading is that the original build sits between them. That
   reading is an inference from residuals; **unverified** until such a build is measured.
4. "Compiler mix" parks can be spellings: one function filed as "needs 991202's slot
   fill" matched under 2.3.3 once a gate became a block-local
   `unsigned int t = (flags & 1) ? 0x40 : 0;`. Re-try before believing the class.

## 3. Per-file routing (*project convention*)

A source file names its compiler and flags in its **leading comment block**:

```c
// COMPILER: mwcc233
// CFLAGS: -O4,p -sdatathreshold 4
```

- Defaults: compiler `mwcc` (991202) and flags `-O4,p`; an ee-gcc file defaults to `-O2`.
- Other directives read from the same block: `// TU_STATIC: callee ...` (same-file
  static callee), `// SPAD:` / `// NOSPAD:` (which unsymbolized addresses the expected
  object should carry as relocations), `// EEGCC_AS:` (assembler choice for ee-gcc
  files), and the first-line markers `// INCLUDE_ASM` / `// NEARMISS` (not compiled;
  linked from the disassembly). The build side of all of these is described in
  [../decomp/pipeline.md](../decomp/pipeline.md).
- The stub markers are detected on the **first non-empty line only**: a comment placed
  above `// INCLUDE_ASM` turned eight data stubs into compiled C and broke the image.
  Cost: one failed gate.
- The directive parser must scan the whole leading block. A parser that stopped at the
  first non-directive comment silently dropped the declared flags of 628 files (every
  file whose first line was a banner) and went unnoticed because those files were not
  part of the canonical build. If you write such a parser, test it on a file with a
  banner line first.
- Invocation (one unit): `<runner> <compiler.exe> -c <flags> -o <unit>.o <unit>.c`,
  where the runner is a Win32 loader (wibo under qemu-i386 on arm64 hosts). Setting the
  `MWCIncludes` environment variable to an empty directory silences a two-line warning
  per unit (4,300 of 6,700 build log lines) without changing the objects.

## 4. Flags

| Flag | Use | Notes |
|---|---|---|
| `-c` | compile only | |
| `-O4,p` | optimisation level 4, optimise for speed | Matched all game code of Ext. `-O3,p` and `-O4` gave identical output where tried; `-O2,p` and `-O4,s` do not match |
| `-sdatathreshold N` | small-data threshold in bytes | Per file. Default when omitted is **8**. Wrong value costs about 0.5% and can read as 0% when the first instruction's addressing differs. Ext. distribution over mwcc files: 0 in 1223, 4 in 374, 8 in 205, and 1 / 2 / 16 / 0x20 / 128 in a handful |
| `-relax_pointers` | accept mismatched pointer types | Measurement variants only |
| `-help all` | list options | Shows no interprocedural option |

Choosing the threshold: look at which globals the target addresses through the global
pointer. All small globals gp-relative -> 4 or 8 (8 if a 64-bit global is gp-relative);
none -> 0; mixed -> the threshold that fits most, with the exceptions over-declared as
arrays (idiom A20). Files of one original translation unit share a threshold, which also
helps to guess TU boundaries. Pragmas and other probes: scheduler model §16.

## 5. Version walls (nothing on hand reproduces them)

Check these *before* spending attempts; they account for about 37 of the 175 near-misses
left at the end of Ext.

### 5.1 Float-helper argument registers (24 units, 17 of them at 99%+)

- Mechanism (as read from the target): the original compiler counts the first two
  argument registers as *read* by a call of the float-to-integer runtime helper (and of
  the float-to-double helper). On every path that reaches such a call without another
  call in between, those two registers are busy. mwcc 2.3.3 treats the helper as an
  ordinary one-float-argument call.
- Symptoms: a switch value, index or byte test in the **third** argument register where
  ours uses the first; constants and pointer temporaries two argument registers higher;
  a loop-bottom branch-likely where ours is a plain branch; a literal kept in a saved
  register across the helper call. The site can be far from the call.
- Tried without effect: casts to other unsigned widths, a variadic prototype, an
  unprototyped declaration (passes a double), extra parameters, 2.4 and 991202, calls
  with uninitialised int arguments (they get a saved register and moves).
- Triage rule: a value two argument registers higher than ours, in a function that calls
  such a helper, is this wall. Skip on sight. 35 of 167 near-miss files called the
  float-to-int helper.

### 5.2 Compiler mix: slot-fill and padding policy (12 units)

- Slots filled the 991202 way (moved filler, no dead copy; fills from the fall-through)
  inside functions whose scheduling and argument order need 2.3.3; dead zeroing copies
  in compare slots; loop-label no-ops in other places (scheduler model §5).
- A scan of 985 + 721 matched targets found no function showing the combination under
  either build.

### 5.3 Possibly version-dependent, no estimate

Commutative operand order, scratch and float colouring ties, scheduling slots, the
aggregate-copy last word (71 units together) could move either way under another point
release. Classes and what was tried: [walls_and_overturned_walls.md](walls_and_overturned_walls.md).

### 5.4 Estimate for the missing build (*project estimate, unverified*)

Assuming §5.1 is read correctly: about 17 units would match with no source change, up to
about 37 are plausible, out of 175. Obtaining another build is a legal / ownership
question for the project owner, same rules as the other binaries.

## 6. Procedure for a new game

1. Read `.comment`; collect every obtainable build that reports that core version.
2. Before any source work on a unit, compile it with every build at thresholds 0 / 4 / 8
   and keep the best (*Ext.: 29 of 85 old units matched with no source change this way;
   ten of them only needed 2.3.3*).
3. Record the winning build and flags in the file; keep the default build unchanged.
4. Neighbours usually share a build: when one function of a cluster needs another build,
   re-measure the cluster.
5. When a residual class appears in many functions and no matched function shows the
   pattern under any build, note it as a candidate version wall, with the mechanism and
   the forms tried, and move on.
6. Re-test "needs another compiler" verdicts after every new lever: several were
   spellings (§2 item 4; a "2.3.1-only codegen" verdict was a ternary-min spelling).

## Sources

- `tools/decomp/build.py` (`compile_cmd`, `file_cflags`, `file_compiler`, `is_asm_stub`,
  `container`); directive tallies counted over `src/*.c` at the source commit.
- `docs/fanout/MATCHING_REFERENCE.md` §2; `docs/fanout/NEARMISS_CENSUS.md`.
- `docs/fanout/MATCHING_GUIDE.md` (lanes MATCH-A21, MATCH-4, MATCH-5, MATCH-9; queue
  batches 3, 6, 7) and `git show 533daada:docs/fanout/MATCHING_GUIDE.md` (sixth batch:
  the compiler-mix class).
- `docs/PROGRESS.md` (s82..s84 entries); `docs/AREA14_OVERLAY.md`;
  `docs/AREA21_OVERLAY.md`.
- Project memory: `mwcc-scheduler-model.md`, `mwcc233-idiom13-unlock.md`,
  `include-asm-first-line.md`, `matching-frontier-wall-bound.md`.
