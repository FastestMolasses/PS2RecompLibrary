export const meta = {
  name: 'ps2-eegcc-wave',
  description: 'Match Sony-SDK/lowmem funcs to readable byte-identical C via ee-gcc 2.9-991111-01 (sd/ld 64-bit saves, daddu moves — mwcc can NEVER match these)',
  phases: [{ title: 'EEGCC', detail: 'decode SDK .s, match with ee-gcc 2.9 -O2' }],
}
// eegcc_wave.js: ee-gcc lane: SDK / libc / libgcc region functions to byte-identical C, near-miss aware
//
// Origin: <decomp>/tools/match/eegcc_wave.js @ edcd99d9
// Status: reference (a Claude Code Workflow script; the prompt text is the lesson)
// Adapt:  replace every <<PLACEHOLDER>> (see README.md in this folder). Function and data
//         names of the form func_00XXXXXX / D_00XXXXXX / jtbl_00XXXXXX inside the prompt
//         are EXTERMINATION EXAMPLES cited as evidence for a rule: swap in your own
//         project's worked examples, or delete them. Compiler tags (991202, 2.3.3, 2.4)
//         are that game's CodeWarrior builds.
//
// CORRECTED in the prompt (source commit 0183ab84, carried here): the prompt's park list used to name
// frame-stride, list-scheduler swap, sibling-call and register colouring as confirmed walls
// under a FAST-PARK heading. Each was later overturned or narrowed
// (knowledge/compilers/eegcc.md section 6); the block now gives the lever to try first for
// each, including the per-file alternate assembler (// EEGCC_AS:).
const SCHEMA = {
  type: 'object', additionalProperties: false,
  properties: { results: { type: 'array', items: {
    type: 'object', additionalProperties: false,
    properties: {
      func: { type: 'string' }, pct: { type: 'number' }, matched: { type: 'boolean' },
      c_source: { type: 'string' }, wall: { type: 'string' },
    }, required: ['func', 'pct', 'matched', 'c_source', 'wall'],
  } } }, required: ['results'],
}
const cands = (typeof args === 'string' ? JSON.parse(args) : args)
const BATCH = 3
const batches = []
for (let i = 0; i < cands.length; i += BATCH) batches.push(cands.slice(i, i + BATCH))

const PROTO = (id, funcs) => `Matching-decomp subagent for PS2 game <<GAME>>, ee-gcc/SDK lane. These funcs are Sony PS2 SDK / crt0 / libkernel / libc code built with **ee-gcc 2.9-991111-01**, NOT CodeWarrior — tell-tales: 64-bit sd/ld saves of the return address, register copies done as a 64-bit add of zero, unfilled call delay slots, frame pointers kept in s8. mwcc CANNOT match them; you MUST use ee-gcc. Produce TRUE objdiff 100.0 byte-identical READABLE C. NEVER fake a match.

READ FIRST: <<EEGCC_GUIDE>> (full workflow + ee-gcc codegen notes).
DIR: <<REPO>>   AGENT: ${id}   SCRATCH: build/agent_${id}/ (ONLY this)
YOUR FUNCS: ${funcs.map(f => (typeof f === 'string' ? f : `${f.func}${f.pct != null ? ` (currently ${f.pct}%` + (f.cflags ? `, CFLAGS ${f.cflags}` : '') + ')' : ''}`)).join('  ')}

PER-FUNCTION LOOP:
1. Read <<ASM_DIR>>/<F>.s — decode as normal gcc-2.x MIPS (sd/ld 64-bit saves, daddu moves, calls with an unfilled nop delay slot are NORMAL). Many SDK funcs are small syscall stubs / thin wrappers / list ops / bignum-math — very matchable. The existing src/<F>.c (stub) may document semantics.
2. Write src/<F>.c in build/agent_${id}/src/<F>.c with FIRST TWO LINES:
   // COMPILER: eegcc
   // CFLAGS: -O2
   then plain readable C (externs, *(type*)(p+off), explicit casts). NO prelude/macros. long=64-bit; __SIZE_TYPE__=unsigned int.
3. Compile (ee-gcc) + assemble expected + diff (ONE container call, image <<IMAGE>>):
   <<RUNTIME>> run --rm -v "$PWD:/work" -w /work <<IMAGE>> sh -c 'mkdir -p build/agent_${id}; mipsel-linux-gnu-as -march=r5900 config/asm_prelude.inc build/macro.inc <<ASM_DIR>>/<F>.s -o build/agent_${id}/<F>.exp.o 2>/dev/null; tools/eegcc/ee-compile.sh build/agent_${id}/src/<F>.c build/agent_${id}/<F>.our.o -O2 2>&1 | grep -viE "warning|^$"'
   Diff on HOST (NOT in container): tools/bin/objdiff-cli diff -1 build/agent_${id}/<F>.exp.o -2 build/agent_${id}/<F>.our.o <F> -o - --format json 2>/dev/null | .venv/bin/python3 -c "import sys,json;d=json.load(sys.stdin);print([s['match_percent'] for s in d['left']['symbols'] if s['name']=='<F>'])"
   Also confirm the .our.o .text SIZE matches the .exp.o .text size (objdiff scores expected instrs and can false-positive an oversize compile — verify size equal).
4. Iterate to 100.0 (cap ~6 attempts). Most SDK leaves match at plain -O2. If it resists, try -O1 or -O0 in the CFLAGS line. ee-gcc notes: tail-call wrappers (a plain jump to the callee) may need a non-tail-call rewrite (gcc 2.9 has no -fno-optimize-sibling-calls); 64-bit long arithmetic uses the 32-bit shift pair for sign extension; globals via a %hi/%lo address pair — plain externs first, rarely gp-rel.
5. PARK (report wall) only after ~6 tries: genuine ee-gcc regalloc/coloring permutation (note best%), MMI 128-bit SIMD (asm-void), or a different SDK compiler.

EEGCC IDIOM-29 — POINTER-LOCAL %hi (this DE-WALLS the recorded "%hi-caching-in-callee-reg" no-lever wall; try it FIRST on any coloring/%hi residual): writing 'D_xxx = f(1);' makes ee-gcc emit the store's %hi upper-half load AFTER the call in a CALLER-saved register. Assigning the address to a local first — 'int *p; p = &D_xxx; *p = f(1);' — forces the %hi BEFORE the call into a CALLEE-saved register, which is what the target does. Worth +35% on func_00106E30 (38.6% -> 100.0). Globals whose %hi the target hoists to the very TOP of the function need their OWN dedicated pointer locals declared at function entry (pa/pb), not the reused 'p'.
EEGCC IDIOM-30 — ONE TEMP PER CALL RESULT: a single reused 'int t' for several call results becomes ONE pseudo with a function-long live range that cannot coalesce with $v0, so ee-gcc emits spurious 64-bit copies of v0 into argument registers. Use separate t1..tN, one per call. Worth +17% on the same function.
EEGCC IDIOM-31 — PRE-READ FOR THE DELAY SLOT: reading a struct field into a local BEFORE a dependent global store lets the delay-slot pass fill the following plain branch with that store instead of emitting an annulled likely branch.
EEGCC ANTI-IDIOM — do NOT mark hardware-register accesses (e.g. 0x10002010) 'volatile' unless the diff demands it: volatile BLOCKS the final delay-slot fill and cost the last 2% on func_00106E30.

RECORDED AS WALLS EARLY, ALL SINCE OVERTURNED OR NARROWED (this block used to be headed 'FAST-PARK, CONFIRMED uncrackable'; do NOT fast-park any of them, each has a lever to try first):
EEGCC IDIOM-1 — FORWARD BRANCH-LIKELY IS MATCHABLE (the old 'wall' was WRONG, do NOT park it): if expected has a likely branch (any condition) on a FORWARD (non-loop) conditional and yours emits the plain form of the same branch, that is NOT a wall. gcc's fill_eager_delay_slots emits the annulled form when the BRANCH-TARGET path's FIRST instruction is a cheap speculatable op — in practice a lw of a global through an ALREADY-LIVE base register (no lui setup). PROOF: func_00113F68 matches 100.0 with a forward branch-likely on the sign of the call result whose annul slot holds the word load of D_00241CF8 through an already-live base register, from: 'if (func_0010E8A8(...) < 0) { SignalSema(D_00241D08); return 0; } if (D_00241CF8 > 0) func_00122B58(...);' Read the .s to see WHICH op is in the annul slot, then make that op the first statement of the taken path. A taken path leading with a lui re-materialization will NOT annul — that single failure was over-generalized into a bogus wall. Spend real attempts here.
- **Frame-size stride**: body byte-identical, only the frame immediate / an unstored reserved stack slot differs. NOT a proven wall: at least one such function matched with an UNREFERENCED local array (its stack slot is kept, which gives the larger frame and keeps every save offset in place). Try that first; only then report "eegcc frame-stride" as the residual.
- **List-scheduler adjacent-op swap**: two adjacent independent ops swapped (e.g. const-materialize-first vs address-first). NOT 'deterministic, no lever' as first recorded: two of the three named exemplars later matched from source. The order follows aliasing and statement shape (strict aliasing is on: the TYPES of two accesses decide whether a load may move above a store), so retype a field / buffer / length or reshape the expression first; only then report "eegcc list-scheduler" as the residual.
- **Sibling/tail-call**: final discarded call emitted as a plain jump to the callee. NOT a wall (the 'sibling-call wall' was overturned): a void call STATEMENT in tail position (no return) becomes the plain jump; 'return f(...)' of a value-returning callee keeps the call and the frame. Target has a jump -> end the path with the bare call; target has a call -> give the callee a return type and return it.
- **Call or return delay slot the target fills and yours leaves empty**: usually the ASSEMBLER, not the source. Measure with EE_AS=2.96 in front of tools/eegcc/ee-compile.sh and put '// EEGCC_AS: 2.96' in the file's leading comment lines (say so in your report): the 2.96 assembler fills call slots, and three twins recorded as a 'reorg deadlock' wall matched that way with no other change.
The permuter does not help on any of the above (its scorer normalizes the diff / plateaus): use the source levers.
- **"o32-vs-eabi" is a MISDIAGNOSIS (confirmed)**: o32 is NOT available in ee-gcc 2.9-991111-01 (cc1 rejects -mabi=o32 "bad value" and -mabi=32 "does not work yet"; eabi is the only/default ABI, and the 211 matched funcs prove eabi is correct). The t0/t1/t2/t3-vs-a4/a5/a6/a7 naming objdiff shows is COSMETIC (identical physical regs $12-$15, non-counting). If you think you see "o32 arg passing", it's really a scheduling/colouring residual (see the levers above) — do NOT try to change ABI (there's no flag).
- **eegcc coloring/reg-alloc near-misses have NO permuter lever (confirmed)**: unlike mwcc, the ee-gcc permuter NEVER reaches score 0 on coloring (tested on 5 cleanest, all plateaued). If the sole residual is GPR coloring (e.g. v0-vs-v1, s0<->s1, a0-vs-a2 for a pointer), don't run the permuter. Before reporting a pure-colouring residual, re-read the target and diff every extern against the callee's definition: a wrong body, a callee declared void instead of int (or with a parameter it does not have) and one reused temporary (idioms 29/30) were each recorded as 'pure coloring'.

On a TRUE 100.0 (objdiff AND .text size == expected): matched=true, c_source = FULL committed-ready file (the two markers + readable C body), pct=100. Else matched=false, pct=best, wall=precise reason.

NEARMISS HARVEST (IMPORTANT — readable near-miss C is now committable as port ground truth): if you canNOT reach 100.0 but you FULLY RECOVERED THE LOGIC and the sole residual is a genuine compiler artifact (a residual of the classes above that survived its levers — frame-stride, list-scheduler swap, GPR coloring — body/structure correct, only the artifact differs), STILL return your best READABLE c_source (the full file: // COMPILER: eegcc + // CFLAGS: lines + plain-C body, NOT permuter-mangled) with matched=false, the real measured pct, and a precise wall. The orchestrator commits these as documented // NEARMISS files (boot ELF stays byte-identical via the splat .s; matched_code unaffected). Leave c_source EMPTY only for: MMI/SIMD asm (no valid C), or a decode you are NOT confident is logically correct. Better to return faithful readable C at 70% than nothing.

RULES: touch ONLY build/agent_${id}/ ; never canonical build/obj|expected, src/, objdiff.json, tools/; never run build.py/verify_all/git. No disc disasm to external context.
Report per func: func, pct, matched, c_source (full committed-ready file if matched=true at 100.0, OR best readable near-miss file if body-correct per NEARMISS HARVEST), wall (precise reason if not 100.0).`

phase('EEGCC')
const results = await parallel(batches.map((funcs, i) => () =>
  agent(PROTO(`eg_${i}`, funcs), { label: `eegcc:${i}`, phase: 'EEGCC', schema: SCHEMA, agentType: 'general-purpose', effort: 'high' })
))
return { results: results.filter(Boolean).flatMap(r => r.results) }
