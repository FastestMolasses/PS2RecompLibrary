# tools/match: the matching-wave toolkit

Use this when you are turning stubs and near-misses into byte-identical C at scale:
ranking candidates, briefing agents, measuring their trials, and integrating results
without trusting anyone's percentage. The method is in
[knowledge/decomp/matching_waves.md](../../knowledge/decomp/matching_waves.md); the
compilers in [eegcc.md](../../knowledge/compilers/eegcc.md),
[permuter.md](../../knowledge/compilers/permuter.md),
[m2c.md](../../knowledge/compilers/m2c.md) and
[toolchain_setup.md](../../knowledge/compilers/toolchain_setup.md).

Source: `<decomp>/tools/match/` @ 61be81f3, refreshed to edcd99d9 (every file of ours), plus three scratch
tools and two briefs of the final waves from `<decomp>/build/agentkit/` (untracked
there; our own code). Nothing here ran on a second game. What was actually executed on
these copies: `python3 -m py_compile` on every `.py`; `test_integrate_nearmiss.py`
(17 tests, pass); `spad_symbolize.py --selftest` (18 cases, pass); a smoke run of the
read-only tools on a synthetic project; a syntax parse of every workflow `.js`; the
no-disassembly guard over every file (workflow prompts scanned as prose).

## Configuration

Every script imports `matchlib.py`, which loads `ps2project.toml`
(`tools/common/ps2project.py`) and changes directory to the project root. Keys:
`[paths]`, `[container]` and `[tool.match]`. The compiler table, the PE runner and the
default flags fall back to the build's own `[tool.build]` keys
(`templates/config/ps2project.toml`), so a project that configured `tools/decomp`
usually adds only `[tool.match.compiler_names]`. `ps2project.match.example.toml` lists
every key with Extermination's values. The
shell wrappers under `permuter_wrappers/` read `permuter_env.sh` instead.

Dependencies on the project's build module (`tools/decomp/build.py` in this library):
`normalize_asm(name)`, `renormalize_expected(names)`, `compile_cmd(name)`,
`container(script)`, and for the scratchpad tools `ASM_DIR`, `SRC`, `_ASM_FIXUPS`,
`_symbolize_hoisted_hi`, `_symbolize_scratchpad`, `_spad_directives`; also
`inject_relocs.py`, `reloc_normalize.py`, `rel_order.py`, `tu_static.py`. A project
whose objects need none of these sets the matching key to `""` or adapts the caller.

## Files

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `matchlib.py` | shared config, command strings, container call, objdiff %, `.text` size guard, wave-JSON loader | needs-config | `ps2project.toml` | the keys |
| `ps2project.match.example.toml` | every key `matchlib` reads | reference | | copy into your config |
| `PIPELINE.txt` | one-page map of the loop | reference | | |
| `m2c_clean.py` | make m2c output compile under CodeWarrior | generic | stdin | |
| `baseline.py` | m2c-only match % per function (ranking) | needs-config | function names | `baseline_flags` |
| `classify.py` | bucket baseline deltas by likely technique | needs-config | list file | bucket heuristics |
| `next_wave.py` | next N candidates, attempted list | needs-config | pool lists in `<scratch>/` | pool builders, stub markers |
| `jtbl_prep.py` | resymbolize jump tables for m2c | needs-config | function name | regexes for your splat version |
| `gen_jtbl_rodata.py` | per-function jump tables for the target object | needs-config | function names or none | `jtbl_prefix`, `code_range` |
| `integrate_nearmiss.py` | THE integrator: re-measure, KEEP / NEARMISS / REVERT, registry | needs-config | wave JSON, optional floor, `--score-only` | compiler table, registry |
| `test_integrate_nearmiss.py` | regression tests for the integrator's guards | generic | none (synthetic) | |
| `verify_batch.py` | objdiff + size check over a list | needs-config | list file | |
| `clean_registry.py` | drop stale / duplicate registry rows | needs-config | `--check` | registry table shape |
| `audit_protos.py` | externs that contradict the matched corpus (voted) | needs-config | flags | `proto_name_regex` |
| `cluster_residuals.py` | cluster near-misses by residual kind | needs-config | `--refresh`, `--min-cluster` | register regex |
| `spad_symbolize.py` | scratchpad literal -> relocated extern (rewrites C) | needs-config | `--addr`, functions, `--list`, `--selftest` | `spad_addrs` |
| `spad_sweep.py` | measure literal vs extern per address | needs-config | out dir, functions | build-module internals |
| `permute.py` | m2c base -> decomp-permuter | needs-config | functions | `permuter_dir` |
| `trim_prelude.py` | trim an inlined m2c prelude to used symbols | needs-config | files | `prelude_guard` |
| `harvest_nearmiss.py` | recover near-miss C from agent scratch | needs-config | `--probe`, `--write` | `harvest_glob`, `harvest_compiler` |
| `integrate.py` | first integrator (100% only) | reference, RETIRED: exits with a pointer to `integrate_nearmiss.py` | matches JSON | |
| `process_wave.py` | first end-to-end processor (trims the prelude) | reference, RETIRED: exits with a pointer | wave JSON | CSV layout |
| `integrate_wave.py` | second integrator (adds the size guard) | needs-config, superseded | wave JSON | |
| `permuter_wrappers/` | our scripts around decomp-permuter | needs-config | see its README | `permuter_env.sh` |
| `m2c_support/` | our half of the m2c prelude + its generator | generic | see its README | |
| `workflows/` | the agent-workflow scripts (prompts = lessons) | reference | see its README | placeholders |
| `wavekit/` | per-function trial tool, prototype scan, promote, two briefs | needs-config / template | see its README | |

Behaviour changes made while generalizing (everything else is mechanical):

- Report files go to `<scratch>/` (`wave_pass.txt`, `wave_nearmiss.txt`,
  `verify_pass.txt`, `nearmiss_best.json`), not `/tmp`.
- `integrate_nearmiss.py`: the scoring-preparation step now runs inside the rollback
  block. One image is used for the whole batch (the origin split it over two).
- `verify_batch.py` and `process_wave.py` apply the `.text` size guard too.
- `process_wave.py` compiles through `matchlib` in one container call. The origin
  ran the host build driver *inside* the container, which cannot have worked once the
  host interpreter became a macOS virtualenv.
- `trim_prelude.py` reads the definitions from the inlined prelude instead of holding
  its own copy of them.
- `spad_symbolize.py` takes its addresses from `--addr` / `spad_addrs`; the origin
  hard-coded two.
- `audit_protos.py` audits every identifier by default; the origin listed the
  project's renamed-function prefixes.
- `harvest_nearmiss.py` takes the candidate file as an argument and the lane compiler
  from the config; the origin was fixed to one ee-gcc scratch layout.
- `test_integrate_nearmiss.py`: the fixture was repaired (see its docstring); in the
  source repository 13 of its 16 cases errored until its commit 0183ab84 took the
  same repair and added a 17th case (a failure while preparing the score restores
  the sources), which is carried here.
- `integrate.py` and `process_wave.py` exit with a message, as in the source since
  0183ab84: their expected objects come from the raw disassembly behind an
  only-if-missing guard, the pattern that filed genuine matches as near-misses.

## How these fit together

```
candidates          baseline.py -> classify.py -> next_wave.py            (rank, pick)
                    jtbl_prep.py / gen_jtbl_rodata.py                     (dispatchers)
agents              workflows/*.js or wavekit/BRIEF_*.md
                    each agent: wavekit/trial.py, scratch only            (measure)
integration         integrate_nearmiss.py  ->  project build + gate       (decide)
                    clean_registry.py, verify_batch.py
between waves       cluster_residuals.py, audit_protos.py, wavekit/protoscan.py,
                    spad_sweep.py / spad_symbolize.py, permute.py + permuter_wrappers/
after a tool fix    integrate_nearmiss.py --score-only  ->  wavekit/promote.py
```

Order on a new project: stand up the toolchain and the build first
(`templates/config/toolchain/`, `tools/decomp/`), get one leaf function to 100%, then
fill `[tool.match]`, run `test_integrate_nearmiss.py`, and only then launch a wave.
