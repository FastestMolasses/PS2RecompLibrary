# permuter_wrappers: our scripts around decomp-permuter

Use this when a near-miss is body-identical and only register order or instruction
arrangement differs. Read [knowledge/compilers/permuter.md](../../../knowledge/compilers/permuter.md)
first: when it helps, when its score misleads, yields and cost.

decomp-permuter itself is NOT here (third-party, MIT, `simonlindholm/decomp-permuter`).
Clone it into the project (untracked), pinned at the commit the Extermination project
used: `efc5c5e7d9850f7267323b7dca6b41bc30a42d1f` (2026-04-03). Then copy this
folder's scripts next to its `permuter.py`.

## One local change to the permuter

In its `src/objdump.py`, the MIPS settings pass the machine name of a different MIPS
CPU to objdump. Change that one argument to the R5900 machine (`mips:5900`), or the
permuter's scorer mis-decodes EE-only instructions (128-bit multimedia and
vector-coprocessor operations). One line; re-apply it after every pull.

## Files

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `permuter_env.sh` | every project value the wrappers use | needs-config | env overrides | all of it |
| `run_func.sh` | one function, default compiler, default weights | needs-config | func, sdatathreshold, timeout, jobs | env |
| `run_func_tuned.sh` | one function, tuned weights, the point release most near-misses use, target assembled from the normalized `.s` | needs-config | + optional compiler exe | env, weights |
| `sweep.sh` | every prepared work dir, 3 passes with reseeding, harvest score-0 | needs-config | none | budgets |
| `ee_compile_wrapper.sh` | `compile.sh` for an ee-gcc unit | needs-config | permuter calls it | wrapper path, flags |
| `run_ee_perm_batch.sh` | bounded ee-gcc pass over several functions | needs-config | function names | env |

Not copied, because they are upstream files that ship with the permuter:
`sort_cands.sh` (ranks `output-*` folders by score), `strip_other_fns.py`,
`prelude.inc`, `permuter_settings_example.toml`, `default_weights.toml`, `import.py`.
The image definition is `templates/config/toolchain/Containerfile.permuter`.

## How these fit together

1. Write `<permuter>/work/<func>/base.c`: plain, pycparser-parseable C (externs + the
   one function; no directive comment lines, no `__attribute__`, no inline asm).
2. Inside ONE container invocation: `run_func_tuned.sh <func> <sdatathreshold> 1500 2`.
3. Plateau above 0: copy the best `output-<n>-*/source.c` over `base.c`, re-run
   (2-3 reseeds), or let `sweep.sh` do it.
4. Score 0 lands in `output-0-*/source.c`. It is a claim: re-measure with objdiff and
   the `.text` size check (`../wavekit/trial.py`), then rewrite permuter artefacts
   into honest C that still matches.

One permuter per work dir; one container workflow at a time; delete work dirs when
done (they hold objects assembled from the original).
