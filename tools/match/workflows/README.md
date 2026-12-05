# workflows: agent fan-out scripts (templates)

Use this when you launch a matching wave with the Claude Code `Workflow` tool, or when
you want the prompt of a wave type as a specification for any other agent runner. Each
script encodes three things: the prompt (the lessons), the result schema (what the
integrator consumes), and the batching. The wave types, their order and their measured
yields are in [knowledge/decomp/matching_waves.md](../../../knowledge/decomp/matching_waves.md).

Status of every file: **reference**. They are the scripts of one project with paths and
names replaced by placeholders; none was run after the edit (they were parsed for
syntax only). Instruction fragments the original prompts quoted were rewritten in
words. Prompts keep Extermination function names where a rule cites its evidence;
those are examples. Several prompts used to carry wall verdicts that were later
overturned (jump-table dispatch, FPU multiply-accumulate, the ee-gcc fast-park list).
The source project corrected the prompt text itself in its end-of-project audit
(commit 0183ab84) and these templates carry the corrected text, with a
`CORRECTED in the prompt` header line naming what changed. The prompts are still
dated: check any wall statement against your project's idiom guide before reuse.

## Placeholders

| Placeholder | Meaning | Extermination |
|---|---|---|
| `<<REPO>>` | absolute project root | |
| `<<GAME>>`, `<<SERIAL>>` | game name, disc serial | |
| `<<RUNTIME>>` | container CLI | `container` |
| `<<IMAGE>>` | toolchain image | `exterm-permuter` |
| `<<ASM_DIR>>` | splat's per-function `.s` dir | `build/asm/matchings/main/code` |
| `<<CC_DEFAULT>>`, `<<CC_233>>`, `<<CC_24>>`, `<<CC_30>>`, `<<CC_301>>` | compiler executables per point release | `tools/mwccps2*/...` |
| `<<M2C_PRELUDE>>` | generated m2c prelude | `tools/m2c/exterm_prelude.h` |
| `<<IDIOM_GUIDE>>`, `<<EEGCC_GUIDE>>`, `<<PERMUTER_GUIDE>>` | the project's working guides | `docs/fanout/*.md` |
| `<<NEARMISS_REGISTRY>>` | near-miss registry | `docs/NEARMISS.md` |

Paths left as written are this library's conventions (`tools/match/...`,
`tools/bin/objdiff-cli`, `tools/bin/wibo32`, `tools/eegcc/ee-compile.sh`,
`config/asm_prelude.inc`, `build/macro.inc`, `build/agent_<id>/`).

## Files

| File | Wave type | Batch | Input (`args`) | Notes |
|---|---|---|---|---|
| `general_wave.js` | breadth: fresh stubs from the m2c base + idiom catalogue | 3 | names or `{func,pct,cflags}` | jump-table verdict corrected in the prompt |
| `mwcc233_wave.js` | dual-compile: default build vs one later point release | 3 | same | near-miss harvest clause |
| `eegcc_wave.js` | ee-gcc SDK lane | 3 | same | idioms 1, 29-31 of that compiler |
| `combined_wave.js` | both lanes in one workflow | 3 | `{game:[...], sdk:[...]}` | exists so only one workflow uses the container |
| `multicc_wave.js` | sweep every installed point release | 3 | same as general | lists levers to try before blaming a build |
| `brlikely_wave.js` | re-attack a class parked on a false wall | 3 | same | names matched exemplars to study first |
| `redecode_wave.js` | last-1% levers on >=99% parks | 3 | `{func,pct,wall}` | "the prior note is often wrong" |
| `permuter_wave.js` | decode then permute, default compiler | 2 | same as general | first permuter wave |
| `permuter233_wave.js` | tuned permuter on pure register permutations | 3 | same | |
| `permuter_seeded_wave.js` | one agent per function with the exact residual | 1 | names or `{func,pct,sdt,wall}` | normalizes bare-name input |
| `jtbl_wave.js` | first dispatcher wave | 4 | names | historical: matched nothing, see header; its false premise is now flagged inside step 3 |
| `jtbl_nearmiss_wave.js` | dispatcher wave after the target fix | 3 | names | the class is matchable |
| `jtbl_research.js` | N hypotheses + adversarial verify | 5 agents | none | reuse the shape; its premise was false |
| `randscale_idiom_wave.js` | family crack: 5 lenses on one exemplar, then rollout | 5 + family | none (lists inline) | replace exemplar, family, lenses |
| `player_wave.js` | priority list with roles (what the port needs first) | 2 | `{func,role}` | jump-table and FPU-MAC verdicts corrected in the prompt |
| `vu0_readable_wave.js` | readability wave for vector / SIMD / privileged stubs | by instruction budget | `{func,instrs}` | not byte-matching |

## How these fit together

A wave is: pick candidates (`../next_wave.py` or a hand list) -> run ONE workflow ->
save its returned JSON -> `../integrate_nearmiss.py <json>`. Every script returns
`{results: [{func, c_source, wall, ...}]}`, which is the shape the integrator reads.
Diff the input list against `results` and requeue what is missing: a dead agent's
functions are silently absent.

Rules baked into every prompt, worth keeping when you write your own: scratch only
(`build/agent_<id>/`), one container call per measurement batch, measure on the host
with objdiff, check the `.text` size, never fake a match, return readable C even
below 100% when the logic is fully recovered, report a structural problem instead of
grinding against it, and send nothing disc-derived to an outside service.
