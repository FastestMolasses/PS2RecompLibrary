# decomp-permuter on PS2 code: setup, use, limits

Use this when a function's body already matches and the residual is register choice or
instruction arrangement, and you are deciding whether a randomized source search is
worth the machine time. It records the pinned version, our wrappers and weights, the
classes it cracked and did not crack, the ways its score misleads, and measured yields
and costs.

Measured with CodeWarrior for PS2 (mwcc 2.3 build 991202 and 2.3.3) and ee-gcc
2.9-991111-01 on one game. The tool is third-party (`simonlindholm/decomp-permuter`,
MIT) and is not part of this library; our wrappers are in
`tools/match/permuter_wrappers/`.

## 1. What it is, in one paragraph

The permuter takes one near-matching C function (`base.c`), applies random
source-level rewrites (introduce a temporary, reorder declarations or statements, split
an assignment, swap commutative operands, ...), compiles each variant with your
compiler, and scores the object against a target object. Score 0 is byte-identical. It
changes the compiler's *allocation and scheduling state* without changing meaning. It
cannot fix a wrong body, a wrong prototype, a pipeline artifact, or an instruction the
compiler chooses for another reason.

## 2. Setup

1. Clone it into the project (ignored), pinned. The source project used commit
   `efc5c5e7d9850f7267323b7dca6b41bc30a42d1f` (2026-04-03).
2. **One local change**: in its `src/objdump.py`, the MIPS settings pass another MIPS
   CPU's machine name to objdump; change it to the R5900 (`mips:5900`). Without it the
   scorer mis-decodes EE-only instructions. Re-apply after every pull.
3. Image: the full toolchain image (`templates/config/toolchain/Containerfile.permuter`):
   adds `python3-toml`, `python3-levenshtein`, `python3-pycparser`, `cpp`, `gcc`, and a
   symlink so the permuter finds a MIPS objdump under the name it expects.
4. Copy `tools/match/permuter_wrappers/*` next to `permuter.py`; fill `permuter_env.sh`.

Per function, a work dir `<permuter>/work/<func>/` holds:

| File | Content | Rule |
|---|---|---|
| `base.c` | your near-miss | PLAIN, pycparser-parseable C: externs + the one function; no directive comment lines; no `__attribute__`; no inline asm; plain casts. 128-bit types need a parseable stand-in under `-DPERMUTER` (the m2c prelude has one). |
| `target.o` | the target object | assemble it from the build's **normalized** `.s` (fixups + the function's own jump table), never the raw splat `.s` |
| `compile.sh` | called as `compile.sh <in.c> -o <out.o>` | must `cd` to the project root; carries the per-file flags (small-data threshold) |
| `settings.toml` | `func_name`, `compiler_type` (`mwcc` or `gcc`), optional `[weight_overrides]` | |

`run_func.sh` / `run_func_tuned.sh` write the last three for you.

## 3. Running it

- **One container invocation per run**, so thousands of compiles share one container:
  `<runtime> run --rm -v "$PWD:/work" -w /work <image> sh -c '<permuter>/run_func_tuned.sh <func> <sdt> 1500 2'`.
- **One permuter per work dir** (two collide creating `output-N`); **one container
  workflow at a time** (the service wedges under concurrent runs,
  [toolchain_setup.md](toolchain_setup.md) section 5).
- Flags used: `--stop-on-zero --best-only -j <2-4>`. Budgets that worked: 600-1500 s
  per pass, 2-3 passes.
- **Seed and deepen**: when it plateaus above 0, copy the best `output-<n>-*/source.c`
  over `base.c` and run again. `sweep.sh` automates three passes over every prepared
  work dir and collects score-0 sources.
- Score scale: lower is better. A body-identical function with a two-register
  permutation typically starts between 60 and 150; a typical path is 150 -> 60 -> 0.
- Pick the small-data threshold (0 / 4 / 8) that maximizes your *objdiff* score before
  permuting, and pass the same value.
- Clean up: the work dirs hold objects assembled from the original. Delete them when
  done (literal paths, never a wildcard), and leave no permuter process running.

## 4. Tuned weights

`run_func_tuned.sh` writes these overrides (derived from which randomizers actually
moved register-allocation order or scheduling state in this compiler family):

| Raised | Weight | Zeroed (cosmetic for this purpose) |
|---|---|---|
| `perm_temp_for_expr` | 120 | `perm_sameline` |
| `perm_reorder_decls` | 90 | `perm_struct_ref` |
| `perm_reorder_stmts` | 60 | `perm_cast_simple` |
| `perm_split_assignment`, `perm_add_self_assignment` | 40 | `perm_dummy_comma_expr` |
| `perm_commutative`, `perm_expand_expr` | 30 | `perm_inequalities` |
| `perm_add_sub`, `perm_ins_block` | 20 | `perm_empty_stmt` |
| `perm_condition` | 15 | `perm_refer_to_var` |

Zeroing `perm_dummy_comma_expr` and friends also reduces output you would reject
anyway (section 6).

## 5. When it helps, when it does not

*compiler behaviour (mwcc 2.3 / 2.3.3 for PS2), measured over seeded waves:*

| Crackable (feed it) | Resistant (do not; it plateaus) |
|---|---|
| general-register naming / order swaps | FPU register colouring |
| saved-register colouring order | order of a pair of integer-to-FPU moves |
| call-argument / store order around a delay slot | commutative-operand canonicalization |
| argument-save emission order | temporary-class vs argument-class register choice |
| | induction-variable priority, loop-invariant hoisting |
| | three-way cyclic colouring |
| | a delay slot the compiler fills with a constant load (an instruction-selection matter) |
| | several interacting branch-likely residuals |

Preconditions that decide the outcome more than the class:

- **Seed quality.** It cracks near-misses at 95%+ whose residual is a *pure*
  source-reorderable permutation. Far seeds (around 84%) and raw m2c output go nowhere.
- **The body must be right.** A wrong prototype or a wrong branch reads as a colouring
  residual and no permutation fixes it. Run the prototype audits first
  (`tools/match/audit_protos.py`, `tools/match/wavekit/protoscan.py`).
- **ee-gcc: no.** Five cleanest colouring near-misses, zero reached 0
  ([eegcc.md](eegcc.md) section 7).
- **A family with no matched exemplar is a respelling problem, not a search problem.**
  Extermination example: a strength-reduced multiply whose final shift used a fresh
  register in seven functions was pure register colouring, the permuter did not crack
  it, and a hand-directed source-spelling sweep did (compound assignments on one
  variable). Mine the matched corpus and sweep spellings before permuting.

## 6. How it misleads

- **Its score is not objdiff's percentage.** Always re-measure permuter output with
  objdiff and the `.text` size check. On **delay-slot residuals** the two were
  *anti-correlated*: lower permuter score, lower objdiff similarity. Do not use the
  permuter there; try the idioms.
- **The scorer normalizes things that matter.** It treated the annul bit of a likely
  branch as equal to the plain branch (a false 0), and it normalized a frame-size
  immediate. A score 0 on such a function is not a match.
- **A raw target invents a residual it can never remove.** With `target.o` assembled
  from the raw splat `.s`, every jump-table function carries an undefined-external
  table reference that no C reproduces; the run burns its whole budget on an artifact
  of its own setup. (Found by an agent, fixed in `run_func_tuned.sh`.)
- **A "no-op" run still exits non-zero**: see the host-venv trap in
  `run_func_tuned.sh`'s comments; check that `target.o` was rebuilt and `output-*`
  cleared before believing "no improvement".
- **Its output is often not honest C**: comma expressions, write-only locals,
  self-assignments. The source project rejected such matches (one function reached 0
  only through a self-assignment and stayed a near-miss). Treat the output as a *hint
  about which state change matters*, then express that change in plain C.
- **"Confirmed by N thousand iterations" is not a proof.** Two functions were recorded
  as genuine walls after about 25k and 31k iterations each; one later matched when its
  callee was recognized as a same-file static of the original (a translation-unit
  fact no permutation can discover).

What it legitimately found, later promoted to idioms: assigning the comparison inside
the loop condition (`while ((c = i < N))`) to keep the compare result out of the
assembler temporary; writing a trailing float argument as an assign-in-argument
temporary to flip the order of two argument moves; comparing against a local that
holds the constant.

## 7. Measured results and cost

| When | Setup | Result |
|---|---|---|
| first campaign | default weights, default compiler, hand-made near-misses | cracked 2 register-permutation functions that hand attempts had not; 34 seeds left parked |
| m2c-seeded campaign | raw / lightly finished m2c bases | about 6% (2 of 31) |
| seeded tuned waves (crackable class only, one agent per function, tuned weights, 2.3.3) | exact prior residual + threshold given to the agent | 3/6, 4/6, 2/6 = 50-67% |
| ee-gcc | compile wrapper, `compiler_type = "gcc"` | 0 of 5 |
| final waves | optional, per agent, capped at 10 min and 2 jobs, after source levers | occasional; most wins came from prototypes, bodies and spellings instead |

Cost and throughput (seeded tuned waves): a wave of up to 6 functions took 50-130
minutes; about 1-2 matches per 40 minutes, against about 4 per 12 minutes for a decode
wave while easy candidates lasted. Token cost was the reverse: about 8 matches per
million agent tokens (the permuter runs in the container and costs no tokens) against
about 1.4 for decode waves. So: decode waves while the pool is rich, permuter waves
interleaved on the closest crackable near-misses, never both at once.

The crackable pool is small and drains: after seven waves about five such functions
remained.

## 8. Decision rule

Use the permuter when **all** hold: the function is at 97%+ with objdiff; the residual
rows are register-only (`tools/match/cluster_residuals.py` shows `REG:` tokens only);
prototypes were audited; the class is in the crackable column; the compiler is
CodeWarrior. Otherwise spend the time on the body, the prototypes, a point-release
sweep, or a family spelling.

## Sources

- `docs/fanout/PERMUTER_GUIDE.md`, `docs/fanout/EEGCC_GUIDE.md` (permuter section),
  `docs/fanout/MATCHING_REFERENCE.md` sections 7, 9, `docs/fanout/MATCHING_GUIDE.md`
  (wave summary: rejected permuter output)
- `tools/match/permuter/*.sh`, `tools/match/permute.py`, `tools/match/permuter*_wave.js`,
  decomp `docker/permuter.Containerfile` (formerly the untracked `tools/permuter/Containerfile`), the one-line local diff in the permuter checkout
- `docs/PROGRESS.md` (s82 permuter outcome, s83 campaign)
- project memory: `permuter-campaign-ready.md`, `producer-vein-mined-out.md`,
  `m2c-permuter-pipeline.md`, `eegcc-branch-likely-wall.md`
