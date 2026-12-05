export const meta = {
  name: 'ps2-combined-wave',
  description: 'One wave, two lanes: game-region funcs via mwcc 2.3.3, SDK-region funcs via ee-gcc 2.9 (avoids running two concurrent workflows against the container daemon)',
  phases: [{ title: 'Harvest', detail: 'mwcc233 game lane + eegcc SDK lane, both NEARMISS-aware' }],
}
// combined_wave.js: one wave, two lanes (CodeWarrior game code + ee-gcc SDK code) so only one workflow talks to the container service
//
// Origin: <decomp>/tools/match/combined_wave.js @ edcd99d9
// Status: reference (a Claude Code Workflow script; the prompt text is the lesson)
// Adapt:  replace every <<PLACEHOLDER>> (see README.md in this folder). Function and data
//         names of the form func_00XXXXXX / D_00XXXXXX / jtbl_00XXXXXX inside the prompt
//         are EXTERMINATION EXAMPLES cited as evidence for a rule: swap in your own
//         project's worked examples, or delete them. Compiler tags (991202, 2.3.3, 2.4)
//         are that game's CodeWarrior builds.
//
// CORRECTED in the prompt (source commit 0183ab84, carried here): the ee-gcc prompt's park list used to name
// frame-stride, list-scheduler swap, sibling-call and register colouring as confirmed walls.
// Each was later overturned or narrowed (knowledge/compilers/eegcc.md section 6); the list now
// gives the lever to try first for each, including the per-file alternate assembler
// (// EEGCC_AS:). The mwcc prompt used to name 'jr-table dispatch (PROVEN dead)' and FPU-MAC
// as walls; both corrected in place.
const MWCC_SCHEMA = {
  type: 'object', additionalProperties: false,
  properties: { results: { type: 'array', items: {
    type: 'object', additionalProperties: false,
    properties: {
      func: { type: 'string' }, pct_991202: { type: 'number' }, pct_233: { type: 'number' },
      matched: { type: 'boolean' }, compiler: { type: 'string' }, c_source: { type: 'string' }, wall: { type: 'string' },
    }, required: ['func', 'pct_991202', 'pct_233', 'matched', 'compiler', 'c_source', 'wall'],
  } } }, required: ['results'],
}
const EEGCC_SCHEMA = {
  type: 'object', additionalProperties: false,
  properties: { results: { type: 'array', items: {
    type: 'object', additionalProperties: false,
    properties: {
      func: { type: 'string' }, pct: { type: 'number' }, matched: { type: 'boolean' },
      c_source: { type: 'string' }, wall: { type: 'string' },
    }, required: ['func', 'pct', 'matched', 'c_source', 'wall'],
  } } }, required: ['results'],
}
const input = typeof args === 'string' ? JSON.parse(args) : args
const gameFuncs = input.game || []
const sdkFuncs = input.sdk || []
const BATCH = 3
const chunk = (a) => { const o = []; for (let i = 0; i < a.length; i += BATCH) o.push(a.slice(i, i + BATCH)); return o }

const MWCC_PROTO = (id, funcs) => `Matching-decomp subagent for PS2 game <<GAME>>. PROVEN: mwcc 2.3.3 (mwcps2-2.3.3-000906) byte-matches the clean-store idiom-13 delay-slot-nop case that the pinned 991202 build CANNOT (it fills the branch delay slot with the safe constant load). Your funcs are walled (stub or asm-void) on that wall. Produce TRUE objdiff 100.0 byte-identical READABLE C — the goal is readable C (so it must NOT be asm-void; write plain C with normal control flow), matched with whichever mwcc build hits 100.0. NEVER fake a match.

DIR: <<REPO>>   AGENT: ${id}   SCRATCH: build/agent_${id}/ (ONLY this)
YOUR FUNCS: ${funcs.map(f => (typeof f === 'string' ? f : `${f.func}${f.pct != null ? ' (currently ' + f.pct + '%' + (f.cflags ? ', CFLAGS ' + f.cflags : '') + ')' : ''}`)).join('  ')}

THE PROVEN RECIPE:
1. DECODE to readable PLAIN C: m2c base — .venv/bin/python3 tools/m2c/m2c.py --target mipsee-mwcc-c --valid-syntax <<ASM_DIR>>/<F>.s 2>/dev/null | .venv/bin/python3 tools/match/m2c_clean.py — then rewrite in the COMMITTED-SRC convention: NO prelude/typedefs/M2C_ macros; use PLAIN C (int/char/unsigned char/float, explicit casts, \`extern\` decls, struct access as \`*(type *)(p + off)\` or array index). Apply <<IDIOM_GUIDE>> idioms. Existing stub/asm-void file in src/<F>.c often documents SEMANTICS and the near-miss C — read it and PRESERVE the semantic comments.
2. Build .c in build/agent_${id}/src/<F>.c: leading "// CFLAGS: -O4,p -sdatathreshold 0" (or 4/8 if the func uses small/gp-rel globals — match what maximizes the score). PLAIN C body.
3. Compile with BOTH builds + assemble expected + objdiff (HOST):
   <<RUNTIME>> run --rm -v "$PWD:/work" -w /work <<IMAGE>> sh -c 'mipsel-linux-gnu-as -march=r5900 config/asm_prelude.inc build/macro.inc <<ASM_DIR>>/<F>.s -o build/agent_${id}/exp/<F>.o 2>/dev/null; qemu-i386 tools/bin/wibo32 <<CC_DEFAULT>> -c <FLAGS> -o build/agent_${id}/o991/<F>.o build/agent_${id}/src/<F>.c 2>&1 | grep -viE "MWCIncludes|Usage|environment"; qemu-i386 tools/bin/wibo32 <<CC_233>> -c <FLAGS> -o build/agent_${id}/o233/<F>.o build/agent_${id}/src/<F>.c 2>&1 | grep -viE "MWCIncludes|Usage|environment"'
   Diff each: tools/bin/objdiff-cli diff -1 build/agent_${id}/exp/<F>.o -2 build/agent_${id}/o991/<F>.o <F> -o - --format json   (and o233). Read match_percent + instructions[].diff_kind.
4. Iterate the C until ONE build hits 100.0 (cap ~10 attempts). If 991202 ALSO hits 100.0, prefer it (compiler="mwcc"). If only 233 hits 100.0, compiler="mwcc233".
5. ALSO verify SIZE: the compiled .text size must EQUAL the expected .text size (objdiff ignores extra trailing instructions and will false-positive an oversized compile).

KEY IDIOMS (full catalogue in <<IDIOM_GUIDE>> — READ IT):
- idiom-21 FLOAT COMPOUND-ASSIGN: \`x = x + y\` loads the LHS first (into $f2, and the float add's first source is that LHS); \`x += y\` loads the RHS first (into $f1) but the add still takes the LHS/accumulator ($f0) as its first source and the freshly loaded RHS ($f1) second = the CW form. Flip the spelling when the residual is add.s operand order / FP numbering. (Cracked func_0016D130: 9 sites, 99.87 -> 100.0.)
- idiom-22 VOLATILE SCRATCHPAD: the original treats 0x7000xxxx as volatile — accesses never reorder or CSE. When the residual is scratchpad load/store ORDER, declare them \`*(volatile int *)0x700038A0\`. (func_00144040: 94.6 -> 96.8; also load-bearing in func_00206030's D_00275C7C/D_00275C80.)
- idiom-20 BRANCH-LIKELY: mwcc DOES emit likely branches — never park "mwcc can't do branch-likely". It emits one when the delay slot can hold a speculatable pure-ALU op from the TAKEN path. Switch state machines: \`switch(st)\` on a LOCAL \`st = *(unsigned char*)(e+6)\`, ASCENDING case labels, advance written as \`*(unsigned char*)(e+6) = st + 1;\` USING the local.
- SWITCH vs IF-CHAIN: mwcc lowers \`switch\` to a DESCENDING beq chain. If the target has an ASCENDING bnez/bne chain, write if/else-if, NOT a switch.
- idiom-19 INVERSE-CSE: if the target recomputes a subexpression at each use but mwcc CSEs it into a callee-saved reg (frame grows 0x90->0xa0), INLINE the expression at every use site INCLUDING inside the guarding branch condition.
- FP-ARG-ORDER: when the target moves the trailing 0.0f into f13 BEFORE it moves the preceding float arg into f12, write the trailing 0.0f as an assign-in-arg temp: \`f(p, idx, A, (z = 0.0f));\`. (Does NOT work for lui-materialized nonzero constants.)
- saved-reg direction, $at compares, field-address CSE, FP odd/even coloring: see the guide.

KNOWN WALLS 2.3.3 does NOT fix (park, report wall): CW branch-target alignment nop, regalloc/coloring permutation, list-scheduler adjacent-op swap, ee-gcc codegen. The other entries are hypotheses recorded early, not proofs: several were matched later (mwcc 2.3.3 per file, levers in <<IDIOM_GUIDE>>), so check the guide and grep the matched corpus before parking on one.
CORRECTIONS (this list used to name jr-table dispatch as 'PROVEN dead' and FPU-MAC as a wall): jr-table dispatch is NOT a wall: an early 'PROVEN dead/unmatchable' verdict was overturned. A switch jump table is .rodata of the function's OWN object, and with that local .rodata pinned at its original address (tools/decomp/rodata_pin.py) dispatchers link from C (Extermination: func_001B8FC0, func_001B82D0, func_001AD360, func_001AEE70, func_001A97B0 match). Write a plain C switch. Score it against the build's normalized target (build/.asmnorm/<F>.s, which carries the function's own table; tools/match/gen_jtbl_rodata.py), NOT the raw splat .s: without its table the target leaves the table symbol undefined and a true match reads about 99.9. FPU multiply-accumulate is NOT a wall either: mwcc 2.3.3 emits the float multiply-accumulate pair for a sum of products such as a * a + b * b; the earlier parks were register-colouring or loop-hoist residuals, so treat such a residual as colouring/scheduling.
DO NOT run the decomp-permuter — it is slow and the orchestrator runs a dedicated pass. Cap ~8 attempts on a regalloc/scheduling permutation, then report the best readable C.
RULES: touch ONLY build/agent_${id}/; never canonical build/obj|expected, src/, objdiff.json, tools/; never run build.py/verify_all/git. No disc disasm to external context.

NEARMISS HARVEST (readable near-miss C IS committable as port ground truth): if you canNOT reach 100.0 but you FULLY RECOVERED THE LOGIC and the sole residual is a genuine compiler artifact (register coloring / scheduling / param-save order / FP-coloring / branch-likely-sense / frame-stride / sibling-call — body/structure correct), STILL return your best READABLE c_source (plain C, NOT permuter-mangled) with matched=false, the real measured pct, and a precise wall. Leave c_source EMPTY only for: VU0 (no plain-C form; jr-table dispatchers DO have one, a C switch), or a decode you are NOT confident is logically correct. Better faithful readable C at 70% than nothing.
STRUCTURAL NOTE: if objdiff caps below 100 because splat gave the symbol TWO entry points (a second \`alabel\`/entry inside the same symbol, so a C TU must emit two symbols), say so explicitly in \`wall\` with the byte ranges — that is a splat symbol-table issue, not a codegen wall, and the orchestrator can fix it.

Report per func: func, pct_991202, pct_233, matched, compiler, c_source (full committed-ready file: "// COMPILER: mwcc233" line ONLY if compiler==mwcc233, then "// CFLAGS: ...", then semantic comments, then plain-C body), wall (precise reason if not 100.0).`

const EEGCC_PROTO = (id, funcs) => `Matching-decomp subagent for PS2 game <<GAME>>, ee-gcc/SDK lane. These funcs are Sony PS2 SDK / crt0 / libkernel / libc / libgcc code built with **ee-gcc 2.9-991111-01**, NOT CodeWarrior — tell-tales: 64-bit sd/ld saves of the return address, register copies done as a 64-bit add of zero, unfilled call delay slots, frame pointers kept in s8. mwcc CANNOT match them; you MUST use ee-gcc. Produce TRUE objdiff 100.0 byte-identical READABLE C. NEVER fake a match.

READ FIRST: <<EEGCC_GUIDE>> (full workflow + ee-gcc codegen notes).
DIR: <<REPO>>   AGENT: ${id}   SCRATCH: build/agent_${id}/ (ONLY this)
YOUR FUNCS: ${funcs.map(f => (typeof f === 'string' ? f : `${f.func}${f.pct != null ? ' (currently ' + f.pct + '%' + (f.cflags ? ', CFLAGS ' + f.cflags : '') + ')' : ''}`)).join('  ')}

PER-FUNCTION LOOP:
1. Read <<ASM_DIR>>/<F>.s — decode as normal gcc-2.x MIPS. Many SDK funcs are small syscall stubs / thin wrappers / list ops / bignum-math / libgcc soft-float — very matchable. IDENTIFY THE ORIGINAL SOURCE: much of this region is stock newlib / libgcc2.c / fp-bit.c (recent wins: __divdi3, __udivdi3, __mulsf3, _malloc_trim_r, sprintf). If you recognize the routine, reconstruct the canonical implementation — that is usually an exact match, not an approximation.
2. Write build/agent_${id}/src/<F>.c with FIRST TWO LINES:
   // COMPILER: eegcc
   // CFLAGS: -O2
   then plain readable C (externs, *(type*)(p+off), explicit casts). NO prelude/macros. long=64-bit; __SIZE_TYPE__=unsigned int.
3. Compile + assemble expected + diff (ONE container call, image <<IMAGE>>):
   <<RUNTIME>> run --rm -v "$PWD:/work" -w /work <<IMAGE>> sh -c 'mkdir -p build/agent_${id}; mipsel-linux-gnu-as -march=r5900 config/asm_prelude.inc build/macro.inc <<ASM_DIR>>/<F>.s -o build/agent_${id}/<F>.exp.o 2>/dev/null; tools/eegcc/ee-compile.sh build/agent_${id}/src/<F>.c build/agent_${id}/<F>.our.o -O2 2>&1 | grep -viE "warning|^$"'
   Diff on HOST (NOT in container): tools/bin/objdiff-cli diff -1 build/agent_${id}/<F>.exp.o -2 build/agent_${id}/<F>.our.o <F> -o - --format json 2>/dev/null | .venv/bin/python3 -c "import sys,json;d=json.load(sys.stdin);print([s['match_percent'] for s in d['left']['symbols'] if s['name']=='<F>'])"
   ALSO confirm .our.o .text SIZE == .exp.o .text size (objdiff false-positives an oversize compile).
4. Iterate to 100.0 (cap ~6 attempts). Most SDK leaves match at plain -O2. If it resists, try -O1 or -O0. Notes: 64-bit long arithmetic uses the 32-bit shift pair for sign extension; globals via a %hi/%lo address pair — plain externs first, rarely gp-rel; static helpers in the same TU inline (e.g. __udivmoddi4 static-inlined into __divdi3).

EEGCC IDIOM-1 — FORWARD BRANCH-LIKELY IS MATCHABLE (do NOT park it, the old "wall" was WRONG):
If expected has a likely branch (any condition) on a FORWARD (non-loop) conditional and yours emits the plain form of the same branch, that is NOT a wall. gcc's fill_eager_delay_slots emits the annulled form when the BRANCH-TARGET path's FIRST instruction is a cheap speculatable op — in practice a \`lw\` of a global through a base register that is ALREADY LIVE (no lui setup needed). PROOF: func_00113F68 matches 100.0 with a forward branch-likely on the sign of the call result whose annul slot holds the word load of D_00241CF8 through an already-live base register, from this shape:
    if (func_0010E8A8(...) < 0) { SignalSema(D_00241D08); return 0; }
    if (D_00241CF8 > 0)            /* this global read fills the annul slot */
        func_00122B58(D_0026BC78);
So: read the target .s to see WHICH op sits in the annul slot, then reshape the C so that op is the first statement of the fall-through/taken path (usually "hoist the next global-flag test to immediately after the guard"). A taken path that leads with a lui re-materialization will NOT annul — that specific failure is what was over-generalized into a bogus wall. Spend real attempts here.
RECORDED AS WALLS EARLY, SINCE OVERTURNED OR NARROWED (these bullets used to say PARK; do not fast-park them, each has a lever to try first):
- **Frame-size stride**: body byte-identical, only the frame immediate / an unstored reserved slot differs. NOT a proven wall: at least one such function matched with an UNREFERENCED local array (its stack slot is kept, which gives the larger frame and keeps every save offset in place). Try that first; only then report "eegcc frame-stride" as the residual.
- **List-scheduler adjacent-op swap**: two adjacent independent ops swapped. NOT 'deterministic, no lever' as first recorded: two of the three named exemplars later matched from source. The order follows aliasing and statement shape (strict aliasing is on: the TYPES of two accesses decide whether a load may move above a store), so retype a field / buffer / length or reshape the expression first; only then report "eegcc list-scheduler" as the residual.
- **Sibling/tail-call**: final discarded call emitted as a plain jump to the callee. NOT a wall (the 'sibling-call wall' was overturned): a void call STATEMENT in tail position (no return) becomes the plain jump; 'return f(...)' of a value-returning callee keeps the call and the frame. Target has a jump -> end the path with the bare call; target has a call -> give the callee a return type and return it.
- **Call or return delay slot the target fills and yours leaves empty**: usually the ASSEMBLER, not the source. Measure with EE_AS=2.96 in front of tools/eegcc/ee-compile.sh and put '// EEGCC_AS: 2.96' in the file's leading comment lines (say so in your report): the 2.96 assembler fills call slots, and three twins recorded as a 'reorg deadlock' wall matched that way with no other change.
- **GPR coloring** (v0-vs-v1, s0<->s1, a0-vs-a2): the ee-gcc permuter NEVER reaches 0 on coloring (tested), so don't run it. Before reporting a pure-colouring residual, re-read the target and diff every extern against the callee's definition: a wrong body, a callee declared void instead of int (or with a parameter it does not have) and one reused temporary (idioms 29/30) were each recorded as 'pure coloring'.
- **"o32-vs-eabi" is a MISDIAGNOSIS**: o32 is NOT available in ee-gcc 2.9-991111-01; eabi is the only ABI and 211 matched funcs prove it correct. The t0/t1-vs-a4/a5 naming objdiff shows is COSMETIC (identical physical regs). If you think you see "o32 arg passing", it is really a scheduling/colouring residual (see the levers above).
Do NOT run the permuter on any of the above: use the source levers.

On a TRUE 100.0 (objdiff AND .text size == expected): matched=true, c_source = FULL committed-ready file, pct=100.
NEARMISS HARVEST: if you canNOT reach 100.0 but FULLY RECOVERED THE LOGIC and the residual is one of the classes above that survived its levers (body/structure correct), STILL return your best READABLE c_source (// COMPILER: eegcc + // CFLAGS: + plain-C body) with matched=false, the real measured pct, and a precise wall. Leave c_source EMPTY only for MMI/SIMD asm (no valid C) or a decode you are NOT confident in.
RULES: touch ONLY build/agent_${id}/ ; never canonical build/obj|expected, src/, objdiff.json, tools/; never run build.py/verify_all/git. No disc disasm to external context.
Report per func: func, pct, matched, c_source, wall.`

phase('Harvest')
const jobs = [
  ...chunk(gameFuncs).map((funcs, i) => () =>
    agent(MWCC_PROTO(`cw_g${i}`, funcs), { label: `mwcc:g${i}`, phase: 'Harvest', schema: MWCC_SCHEMA, agentType: 'general-purpose', effort: 'high' })),
  ...chunk(sdkFuncs).map((funcs, i) => () =>
    agent(EEGCC_PROTO(`cw_s${i}`, funcs), { label: `eegcc:s${i}`, phase: 'Harvest', schema: EEGCC_SCHEMA, agentType: 'general-purpose', effort: 'high' })),
]
const results = await parallel(jobs)
return { results: results.filter(Boolean).flatMap(r => r.results) }
