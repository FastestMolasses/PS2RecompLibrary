export const meta = {
  name: 'ps2-mwcc233-wave',
  description: 'Convert clean-store idiom-13 walls to READABLE byte-matched C via mwcc 2.3.3 (fixes the delay-slot nop 991202 cannot)',
  phases: [{ title: 'Match233', detail: 'decode to readable C, match with mwcc 2.3.3 (or 991202)' }],
}
// mwcc233_wave.js: dual-compile wave: default build vs one later point release, for the delay-slot family the default build cannot reproduce
//
// Origin: <decomp>/tools/match/mwcc233_wave.js @ 59061b1e
// Status: reference (a Claude Code Workflow script; the prompt text is the lesson)
// Adapt:  replace every <<PLACEHOLDER>> (see README.md in this folder). Function and data
//         names of the form func_00XXXXXX / D_00XXXXXX / jtbl_00XXXXXX inside the prompt
//         are EXTERMINATION EXAMPLES cited as evidence for a rule: swap in your own
//         project's worked examples, or delete them. Compiler tags (991202, 2.3.3, 2.4)
//         are that game's CodeWarrior builds.
//
// CORRECTED in the prompt (source commit 0183ab84, carried here): the prompt used to name 'jr-table dispatch (PROVEN dead)' and 'FPU-MAC' as walls. Both were overturned; the wall list and the near-miss clause now say so.
const SCHEMA = {
  type: 'object', additionalProperties: false,
  properties: { results: { type: 'array', items: {
    type: 'object', additionalProperties: false,
    properties: {
      func: { type: 'string' }, pct_991202: { type: 'number' }, pct_233: { type: 'number' },
      matched: { type: 'boolean' }, compiler: { type: 'string' }, c_source: { type: 'string' }, wall: { type: 'string' },
    }, required: ['func', 'pct_991202', 'pct_233', 'matched', 'compiler', 'c_source', 'wall'],
  } } }, required: ['results'],
}
const cands = typeof args === 'string' ? JSON.parse(args) : args
const BATCH = 3
const batches = []
for (let i = 0; i < cands.length; i += BATCH) batches.push(cands.slice(i, i + BATCH))

const PROTO = (id, funcs) => `Matching-decomp subagent for PS2 game <<GAME>>. PROVEN: mwcc 2.3.3 (mwcps2-2.3.3-000906) byte-matches the clean-store idiom-13 delay-slot-nop case that the pinned 991202 build CANNOT (it fills the branch delay slot with the safe constant load). Your funcs are walled (stub or asm-void) on that wall. Produce TRUE objdiff 100.0 byte-identical READABLE C — the goal is readable C (so it must NOT be asm-void; write plain C with normal control flow), matched with whichever mwcc build hits 100.0. NEVER fake a match.

DIR: <<REPO>>   AGENT: ${id}   SCRATCH: build/agent_${id}/ (ONLY this)
YOUR FUNCS: ${funcs.map(f => (typeof f === 'string' ? f : `${f.func}${f.pct != null ? ' (currently ' + f.pct + '%' + (f.cflags ? ', CFLAGS ' + f.cflags : '') + ')' : ''}`)).join('  ')}

THE PROVEN RECIPE (worked on func_001872C0):
1. DECODE to readable PLAIN C: m2c base — .venv/bin/python3 tools/m2c/m2c.py --target mipsee-mwcc-c --valid-syntax <<ASM_DIR>>/<F>.s 2>/dev/null | .venv/bin/python3 tools/match/m2c_clean.py — then rewrite in the COMMITTED-SRC convention: NO prelude/typedefs/M2C_ macros; use PLAIN C (int/char/unsigned char/float, explicit casts, \`extern\` decls, struct access as \`*(type *)(p + off)\` or array index). Apply MATCHING_GUIDE idioms to fix structure (struct field types, signatures, float vs int, the if(p){...}return 0; shape). Existing stub/asm-void file in src/<F>.c often documents SEMANTICS and the near-miss C — read it and PRESERVE the semantic comments.
2. Build .c in build/agent_${id}/src/<F>.c: leading "// CFLAGS: -O4,p -sdatathreshold 0" (or 4/8 if the func uses small/gp-rel globals — match what maximizes the score). PLAIN C body. (No "// COMPILER:" line during testing.)
3. Compile with BOTH builds + assemble expected + objdiff (HOST):
   <<RUNTIME>> run --rm -v "$PWD:/work" -w /work <<IMAGE>> sh -c 'mipsel-linux-gnu-as -march=r5900 config/asm_prelude.inc build/macro.inc <<ASM_DIR>>/<F>.s -o build/agent_${id}/exp/<F>.o 2>/dev/null; qemu-i386 tools/bin/wibo32 <<CC_DEFAULT>> -c <FLAGS> -o build/agent_${id}/o991/<F>.o build/agent_${id}/src/<F>.c 2>&1 | grep -viE "MWCIncludes|Usage|environment"; qemu-i386 tools/bin/wibo32 <<CC_233>> -c <FLAGS> -o build/agent_${id}/o233/<F>.o build/agent_${id}/src/<F>.c 2>&1 | grep -viE "MWCIncludes|Usage|environment"'
   Diff each: tools/bin/objdiff-cli diff -1 build/agent_${id}/exp/<F>.o -2 build/agent_${id}/o991/<F>.o <F> -o - --format json   (and o233). Read match_percent + instructions[].diff_kind.
4. Iterate the C until ONE build hits 100.0 (cap ~10 attempts). Read the per-instruction delta: get the BODY byte-identical first (idioms); if the SOLE residual is the clean-store delay-slot nop (991202 fills it, target+233 leave it), 2.3.3 should already be 100.0. If 991202 ALSO hits 100.0, prefer 991202 (use compiler="mwcc"). If only 233 hits 100.0, compiler="mwcc233".
5. KNOWN WALLS 2.3.3 does NOT fix (park, report wall): CW branch-target alignment nop, mwcc-vs-CW branch lowering (dead trailing return-0 block), regalloc permutation, ee-gcc codegen. If after getting the body identical the residual is one of THESE (not the clean-store nop), 2.3.3 won't help — park. The other entries are hypotheses recorded early, not proofs: several were matched later (mwcc 2.3.3 per file, levers in <<IDIOM_GUIDE>>), so check the guide and grep the matched corpus before parking on one.
   CORRECTIONS (this list used to name jr-table dispatch as 'PROVEN dead' and FPU-MAC as a wall): jr-table dispatch is NOT a wall: an early 'PROVEN dead/unmatchable' verdict was overturned. A switch jump table is .rodata of the function's OWN object, and with that local .rodata pinned at its original address (tools/decomp/rodata_pin.py) dispatchers link from C (Extermination: func_001B8FC0, func_001B82D0, func_001AD360, func_001AEE70, func_001A97B0 match). Write a plain C switch. Score it against the build's normalized target (build/.asmnorm/<F>.s, which carries the function's own table; tools/match/gen_jtbl_rodata.py), NOT the raw splat .s: without its table the target leaves the table symbol undefined and a true match reads about 99.9. FPU multiply-accumulate is NOT a wall either: mwcc 2.3.3 emits the float multiply-accumulate pair for a sum of products such as a * a + b * b; the earlier parks were register-colouring or loop-hoist residuals, so treat such a residual as colouring/scheduling.

On a 100.0: report matched=true, compiler ("mwcc" or "mwcc233"), c_source = the FULL committed-ready file: a leading "// COMPILER: mwcc233" line (ONLY if compiler==mwcc233), then "// CFLAGS: ...", then any preserved SEMANTIC comments, then the plain-C body. pct_991202 + pct_233 = the two measured percentages.

FP-ARG-ORDER IDIOM (try this BEFORE parking an fp-move-order near-miss): when a call like anim_clip_init(p, idx, A, 0.0f) has the target moving the trailing 0.0f into the SECOND float argument register BEFORE it moves the A value into the FIRST, but mwcc emits them in the other order, write the trailing 0.0f arg as an assign-in-arg temp to flip mwcc's emit order: 'float z; ... anim_clip_init(p, idx, A, (z = 0.0f));' or 'anim_clip_init(p, idx, A, z=0.0f)'. (This is the permuter-discovered fix for the recurring second-float-argument-first wall — func_00188250/func_00137C80/func_0013B5B0 class.)
INVERSE-CSE IDIOM (idiom-19, try BEFORE parking a frame-size/extra-save near-miss): if the target recomputes a repeated subexpression at each use (the same subtract or add emitted twice) but mwcc CSEs it into a callee-saved reg — adding a save and growing the frame (the 0x90->0xa0 frame-size tell) — do NOT share a temp: INLINE the expression literally at every use site INCLUDING inside the branch condition that guards it, so mwcc recomputes it per-path and keeps the frame small. Pair with a no-prototype call decl ('int f();') when arms pass a varying arg count / carry a leftover param. (Cracked func_00203F40: inlined '(a1-t1)' into its if-condition + both uses.)
BRANCH-LIKELY IDIOM (idiom-20 — mwcc DOES emit likely branches; do NOT park "mwcc can't do branch-likely", that's FALSE, 73 matched mwcc funcs have it, e.g. src/func_0014E4F0.c): mwcc emits a LIKELY branch when it can fill its delay slot with a speculatable pure-ALU op from the TAKEN path. For a switch state-machine: 'switch(st)' on a LOCAL 'st = *(unsigned char*)(e+6)', case labels ASCENDING (mwcc reverses to descending dispatch), and write the state advance as '*(unsigned char*)(e+6) = st + 1;' USING the switch local 'st' (NOT (*(e+6))++ and NOT a reload) -> mwcc drops the state+1 add into the dispatch branch slot through a likely branch. Early-return guard 'if(cond){body} return X;' -> an inverted-condition likely branch to the epilogue with X's setup in the slot. If the sole residual is "target has a likely branch where mine has the plain form", reshape so the target's slot-filler op is the first statement of the taken path.
DO NOT run the decomp-permuter — it is slow and the orchestrator runs a dedicated permuter pass on parked regalloc/scheduling near-misses. If a func walls on a register-allocation-ORDER / scheduling / param-save-order / FP-coloring permutation (not the clean-store nop), get the best readable C, report best %, and PARK it — do not iterate past ~8 attempts.
RULES: touch ONLY build/agent_${id}/; never canonical build/obj|expected, src/, objdiff.json, tools/; never run build.py/verify_all/git. No disc disasm to external context.
NEARMISS HARVEST (IMPORTANT — readable near-miss C is now committable as port ground truth): if you canNOT reach 100.0 but you FULLY RECOVERED THE LOGIC and the sole residual is a genuine compiler artifact (register coloring / instruction scheduling / param-save order / FP-coloring / branch-likely-sense / frame-stride / sibling-call — body/structure correct, only the artifact differs), STILL return your best READABLE c_source (the plain-C version, NOT permuter-mangled) with matched=false, the real measured pct, and a precise wall. The orchestrator commits these as documented // NEARMISS files (boot ELF stays byte-identical via the splat .s; matched_code unaffected). Leave c_source EMPTY only for: VU0 (no plain-C form; jr-table dispatchers DO have one, a C switch), or a decode you are NOT confident is logically correct. Better to return faithful readable C at 70% than nothing.

Report per func: func, pct_991202, pct_233, matched, compiler, c_source (full committed-ready file if matched=true at 100.0, OR best readable near-miss file if body-correct per NEARMISS HARVEST), wall (precise reason if not 100.0).`

phase('Match233')
const results = await parallel(batches.map((funcs, i) => () =>
  agent(PROTO(`m233_${i}`, funcs), { label: `mwcc233:${i}`, phase: 'Match233', schema: SCHEMA, agentType: 'general-purpose', effort: 'high' })
))
return { results: results.filter(Boolean).flatMap(r => r.results) }
