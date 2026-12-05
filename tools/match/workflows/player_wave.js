export const meta = {
  name: 'ps2-player-wave',
  description: 'Decode player gameplay functions (movement/health/combat) to READABLE byte-matched C — the form the port effort needs',
  phases: [{ title: 'PlayerMatch', detail: 'decode + idiom-finish + dual-compile (991202/2.3.3) to objdiff 100%' }],
}
// player_wave.js: priority-list wave: named gameplay functions the port needs first, with their roles
//
// Origin: <decomp>/tools/match/player_wave.js @ edcd99d9
// Status: reference (a Claude Code Workflow script; the prompt text is the lesson)
// Adapt:  replace every <<PLACEHOLDER>> (see README.md in this folder). Function and data
//         names of the form func_00XXXXXX / D_00XXXXXX / jtbl_00XXXXXX inside the prompt
//         are EXTERMINATION EXAMPLES cited as evidence for a rule: swap in your own
//         project's worked examples, or delete them. Compiler tags (991202, 2.3.3, 2.4)
//         are that game's CodeWarrior builds.
//
// CORRECTED in the prompt (source commit 0183ab84, carried here): the wall list used to name jump-table dispatch ('PROVEN dead') and FPU-MAC association. Both overturned; corrected in place.
const SCHEMA = {
  type: 'object', additionalProperties: false,
  properties: { results: { type: 'array', items: {
    type: 'object', additionalProperties: false,
    properties: {
      func: { type: 'string' }, role: { type: 'string' }, pct_991202: { type: 'number' }, pct_233: { type: 'number' },
      matched: { type: 'boolean' }, compiler: { type: 'string' }, c_source: { type: 'string' }, wall: { type: 'string' },
    }, required: ['func', 'role', 'pct_991202', 'pct_233', 'matched', 'compiler', 'c_source', 'wall'],
  } } }, required: ['results'],
}
const cands = typeof args === 'string' ? JSON.parse(args) : args  // [{func, role}]
const BATCH = 2
const batches = []
for (let i = 0; i < cands.length; i += BATCH) batches.push(cands.slice(i, i + BATCH))

const PROTO = (id, items) => `Matching-decomp subagent for PS2 game <<GAME>>. GOAL: turn PLAYER GAMEPLAY functions into TRUE objdiff 100.0 byte-identical READABLE C. These drive the native-port effort, so the output MUST be readable plain C (NOT asm-void / .word blocks) with the decoded behavior captured in comments. NEVER fake a match.

DIR: <<REPO>>   AGENT: ${id}   SCRATCH: build/agent_${id}/ (ONLY this)
YOUR FUNCS (with their gameplay role):
${items.map(x => `  ${x.func} — ${x.role}`).join('\n')}

TWO COMPILERS AVAILABLE (per-file): the pinned 991202 (<<CC_DEFAULT>>) and 2.3.3 (<<CC_233>>). 2.3.3 byte-matches the clean-store idiom-13 delay-slot-nop case 991202 cannot (proven on func_001872C0). Try 991202 first; if the SOLE residual is the clean-store delay-slot nop (991202 fills the branch slot with a constant load, the target leaves it empty), try 2.3.3 — it likely hits 100.0.

PER-FUNCTION LOOP (S=build/agent_${id}):
1. DECODE: m2c base — .venv/bin/python3 tools/m2c/m2c.py --target mipsee-mwcc-c --valid-syntax <<ASM_DIR>>/<F>.s 2>/dev/null | .venv/bin/python3 tools/match/m2c_clean.py. The existing src/<F>.c (stub or asm-void) usually documents SEMANTICS — read & PRESERVE them. Rewrite in COMMITTED-SRC convention: PLAIN C (int/char/unsigned char/short/float, explicit casts, \`extern\` decls, fields as \`*(type *)(p + off)\`), NO prelude/M2C_ macros. Apply MATCHING_GUIDE idioms (struct field types, exact callee prototypes incl float args, the if(p){...}return 0 shape, etc.).
2. Build build/agent_${id}/src/<F>.c: leading "// CFLAGS: -O4,p -sdatathreshold 0" (try 4/8 if it uses small/gp-rel globals). PLAIN C body.
3. Compile BOTH + assemble expected + objdiff (HOST):
   <<RUNTIME>> run --rm -v "$PWD:/work" -w /work <<IMAGE>> sh -c 'mipsel-linux-gnu-as -march=r5900 config/asm_prelude.inc build/macro.inc <<ASM_DIR>>/<F>.s -o build/agent_${id}/exp/<F>.o 2>/dev/null; qemu-i386 tools/bin/wibo32 <<CC_DEFAULT>> -c <FLAGS> -o build/agent_${id}/o991/<F>.o build/agent_${id}/src/<F>.c 2>&1 | grep -viE "MWCIncludes|Usage|environment"; qemu-i386 tools/bin/wibo32 <<CC_233>> -c <FLAGS> -o build/agent_${id}/o233/<F>.o build/agent_${id}/src/<F>.c 2>&1 | grep -viE "MWCIncludes|Usage|environment"'
   Diff each: tools/bin/objdiff-cli diff -1 build/agent_${id}/exp/<F>.o -2 build/agent_${id}/o991/<F>.o <F> -o - --format json  (and o233). Read match_percent + instructions[].diff_kind.
4. Iterate to 100.0 (cap ~12 attempts — push HARD, these are high value). Get the BODY byte-identical first via idioms, then resolve the tail/delay-slot. Prefer 991202 if both hit 100.0.
KNOWN WALLS (park, report precise wall): CW branch-target alignment nop, mwcc-vs-CW branch lowering (dead trailing return-0 block; 2.3.3 does NOT fix this), register-allocation permutation, ee-gcc codegen. For these, leave readable C at its best % but matched=false. The other entries are hypotheses recorded early, not proofs: several were matched later (mwcc 2.3.3 per file, levers in <<IDIOM_GUIDE>>), so check the guide and grep the matched corpus before parking on one.
CORRECTIONS (this list used to name jr-table dispatch as 'PROVEN dead' and FPU-MAC association as a wall): jr-table dispatch is NOT a wall: an early 'PROVEN dead/unmatchable' verdict was overturned. A switch jump table is .rodata of the function's OWN object, and with that local .rodata pinned at its original address (tools/decomp/rodata_pin.py) dispatchers link from C (Extermination: func_001B8FC0, func_001B82D0, func_001AD360, func_001AEE70, func_001A97B0 match). Write a plain C switch. Score it against the build's normalized target (build/.asmnorm/<F>.s, which carries the function's own table; tools/match/gen_jtbl_rodata.py), NOT the raw splat .s: without its table the target leaves the table symbol undefined and a true match reads about 99.9. FPU multiply-accumulate is NOT a wall either: mwcc 2.3.3 emits the float multiply-accumulate pair for a sum of products such as a * a + b * b; the earlier parks were register-colouring or loop-hoist residuals, so treat such a residual as colouring/scheduling.

On 100.0: matched=true, compiler ("mwcc" or "mwcc233"), c_source = FULL committed-ready file: leading "// COMPILER: mwcc233" ONLY if compiler==mwcc233, then "// CFLAGS: ...", then concise SEMANTIC comments (what the function does — for the port), then the plain-C body. role = the gameplay role.

RULES: touch ONLY build/agent_${id}/; never canonical build/obj|expected, src/, objdiff.json, tools/; never run build.py/verify_all/git. No disc disasm to external context.
Report per func: func, role, pct_991202, pct_233, matched, compiler, c_source (full file ONLY if matched), wall.`

phase('PlayerMatch')
const results = await parallel(batches.map((items, i) => () =>
  agent(PROTO(`pl${i}`, items), { label: `player:${items.map(x=>x.func.slice(5)).join(',')}`, phase: 'PlayerMatch', schema: SCHEMA, agentType: 'general-purpose', effort: 'high' })
))
return { results: results.filter(Boolean).flatMap(r => r.results) }
