export const meta = {
  name: 'ps2-jtbl-wave',
  description: 'Match jump-table dispatcher functions (newly decodable via jtbl_prep resymbolization)',
  phases: [{ title: 'JtblMatch', detail: 'decode jtbl dispatchers from jtbl-aware m2c base, push to objdiff 100%' }],
}
// jtbl_wave.js: first jump-table dispatcher wave (decode via jtbl_prep + m2c)
//
// Origin: <decomp>/tools/match/jtbl_wave.js @ 59061b1e
// Status: reference (a Claude Code Workflow script; the prompt text is the lesson)
// Adapt:  replace every <<PLACEHOLDER>> (see README.md in this folder). Function and data
//         names of the form func_00XXXXXX / D_00XXXXXX / jtbl_00XXXXXX inside the prompt
//         are EXTERMINATION EXAMPLES cited as evidence for a rule: swap in your own
//         project's worked examples, or delete them. Compiler tags (991202, 2.3.3, 2.4)
//         are that game's CodeWarrior builds.
//
// HISTORICAL: written while the expected object still lacked the function's own table, so this wave matched nothing (21 functions reached 89-98%). Use jtbl_nearmiss_wave.js; this file is kept as the 'before' of that lesson.
const SCHEMA = {
  type: 'object', additionalProperties: false,
  properties: { results: { type: 'array', items: {
    type: 'object', additionalProperties: false,
    properties: {
      func: { type: 'string' }, baseline_pct: { type: 'number' }, final_pct: { type: 'number' },
      matched: { type: 'boolean' }, c_source: { type: 'string' }, idiomUsed: { type: 'string' }, wall: { type: 'string' },
    }, required: ['func', 'baseline_pct', 'final_pct', 'matched', 'c_source', 'idiomUsed', 'wall'],
  } } }, required: ['results'],
}
const cands = typeof args === 'string' ? JSON.parse(args) : args
const BATCH = 4
const batches = []
for (let i = 0; i < cands.length; i += BATCH) batches.push(cands.slice(i, i + BATCH))

const PROTO = (id, funcs) => `Matching-decomp subagent for PS2 game <<GAME>>. These functions are JUMP-TABLE DISPATCHERS (they switch on a field via a jtbl_XXXX jump table). They were previously un-decodable because splat stored the jump tables as raw \`.word 0xADDR\` blobs; we built tools/match/jtbl_prep.py which re-symbolizes them so m2c can now decode the switch. Your job: turn the m2c base into TRUE objdiff 100% byte-identical C. NEVER fake a match.

DIR: <<REPO>>   AGENT: ${id}   SCRATCH: build/agent_${id}/ (use ONLY this)
YOUR FUNCS: ${funcs.map(f => (typeof f === 'string' ? f : `${f.func}${f.pct != null ? ' (currently ' + f.pct + '%' + (f.cflags ? ', CFLAGS ' + f.cflags : '') + ')' : ''}`)).join('  ')}

=== STEP 0 — GET THE JTBL-AWARE m2c BASE (critical, do this FIRST per func) ===
Run jtbl_prep to resymbolize the jump table, then feed BOTH files to m2c:
  PAIR=$(.venv/bin/python3 tools/match/jtbl_prep.py <F>)          # prints two paths: "<F>.s <F>.jtbl.s"
  .venv/bin/python3 tools/m2c/m2c.py --target mipsee-mwcc-c --valid-syntax \${=PAIR} 2>/dev/null | .venv/bin/python3 tools/match/m2c_clean.py
  (zsh: use \${=PAIR} to word-split; bash: \$PAIR is fine. If jtbl_prep prints NOJTBL/ERROR, fall back to plain m2c on <<ASM_DIR>>/<F>.s)
The decoded output will contain a real \`switch (x) { case 0: ... }\`. If m2c instead leaves a raw \`*((idx*4)+&jtbl_XXXX)\` expression, recover the switch BY HAND from the target .s: the dispatch loads the index byte, bounds-checks it against N, loads the table entry and jumps through it; read the N jtbl entries (jtbl_prep printed the .jtbl.s with the \`.word .L<addr>\` targets in case order) and write \`switch(idx){case 0..N-1}\`.

=== SWITCH / JUMP-TABLE IDIOMS (apply these first — they govern dispatcher codegen) ===
A) ASCENDING CASE ORDER (idiom-3): write cases in ASCENDING source order (case 0; case 1; ... case N) using a REAL \`switch\`, NOT if-else-if. mwcc tests the compare-chain in REVERSE of source order, matching CW's jr-table dispatch. A default that falls through goes last.
B) PER-CASE likely vs plain branch (idiom-13/14): a case dispatch slot gets the likely form ONLY if that case-body's FIRST emitted instruction is a speculatable pure-ALU op (a constant load, an add, a shift, or the integer half of a float-constant move). A case whose body leads with a load/store/call gets the plain branch and an empty slot. Order statements so the first instr matches the target's slot.
C) idiom-14 STORE-OF-LIVE-VALUE de-wall: a clean store of an already-live value (\`p->f=0\`, \`p->f=<param>\`, \`p->f=<live local>\`) leaves a cond-branch delay slot a NOP at zero cost (the store follows the nop). Only a MATERIALIZED-const store (\`p->f=3\`: load-immediate then byte store) fills the slot = genuine wall.
D) JTBL ENTRY VALUE/ORDER: do not reorder cases to "optimize"; the jr-table is positional — case k must be the k-th entry. Keep the exact case count (including empty/fallthrough cases) the target dispatches.

=== FULL IDIOM CATALOGUE (apply whichever matches the per-instruction delta) ===
1) FP odd/even coloring: a single-prec producer (cvt.s.w/lwc1/mtc1) colors dest to the ODD companion (f1) when it's the FIRST/longer-lived operand of a float binop. Chain conversion into a binop. Only ONE float const live at a time.
2) float-arg prototype hygiene: declare EVERY called function's FPU args as single \`float\`, exact arity, no K&R/unprototyped extern (promotes float->double->GPR via dsll32), no stray double.
4) saved-reg direction: raw params used across a call -> mwcc assigns saved regs TOP-DOWN (3 params a0=s2,a1=s1,a2=s0). Copy each param into a surviving local (used in arithmetic) -> BOTTOM-UP (a0=s0..). Match target polarity.
5) float early-return-0 two-exit: write float early \`return 0\` as the FALL-THROUGH after a positive-condition if; duplicate \`return 0\` at each nesting level.
6/13) RMW fills delay slot only for read-modify-write (\`p->f|=1\`: byte load, OR-immediate, byte store); clean const store always fills slot = wall.
7) \$at compare: keep a branch-feeding compare in a NAMED gpr only if the boolean is ALSO stored (\`c=v<N; p->flag=c; if(c)\`). Pure branch = \$at, no lever. Cache unsigned-byte field into int before compare for signed slti.
8) field-address CSE: access \`p->field\` DIRECTLY in every read+write (no pointer-typed local alias \`u8 *q=&p->f\`) so mwcc keeps only the base in a saved reg.
9) jal-delay saved-reg copy: mwcc fills a call's delay slot with the LAST callee-saved param copy when 2+ params live across the call and result is discarded/stored. saved-reg number = first-use-after-call order.
10) address-escaped loop counter: if target reloads counter from stack each iter, escape its address once (\`int i; h(&i);\`), use \`do{...i++;}while(i<K);\`.
11) FP-load coloring = operand position: LEFT operand of single-prec binop -> ODD f1/f3; RIGHT -> EVEN f0. Put the f1-value on the LEFT.
12) FP-param pairing POSITIONAL: N float params live across a call save TOP-DOWN, param k -> f(20+(N-1)-k). Inline \`0.0f\` literal when the float compare's operands are f0 then f21.
13b) dead-const re-materialization: force a dead-dup via if/else-if arms all passing the SAME large two-half (upper/lower immediate) const to a call, or two stores of the same nonzero const straddling a branch with no store for the slot.
15) reload vs CSE across a call: read \`base->field\` AFTER the call for a fresh reload-per-call; into a surviving local BEFORE for a kept value.
16) const-in-delay-slot: write a const store / last const call-arg as the LAST stmt before a call -> sinks into the j/jal slot, materialization hoisted early.
17) paddub timing: with >=2 params live across a call, ONE saved-reg copy fills the following branch/jal slot; rest hoist before. saved-reg number = first-use-after-call order.
18) s64-param store: declare a 64-bit-stored param \`long long\` for a 64-bit store of its saved register (no sign-extension shift pair).
(Full detail in <<IDIOM_GUIDE>> "MWCC POST-RA SCHEDULER MODEL".)

PER-FUNCTION LOOP (S=build/agent_${id}):
1. Get jtbl-aware m2c base (STEP 0). Decode the switch + body.
2. Build .c: first line "// CFLAGS: -O4,p -sdatathreshold 0" then the contents of <<M2C_PRELUDE>> then your decoded body. Use -sdatathreshold 4 if the func uses %gp_rel small globals.
3. Compile + diff. CORRECTION: this step used to say 'the jtbl reloc is external; the jr-table itself lives in another .s, you don't emit it'. That premise was FALSE and produced the recorded jr-table wall: the table is .rodata of the function's OWN object, the compiler emits it, and the target must carry it too. The command below still assembles the RAW splat .s (no table, so a true match reads about 99.9); for a real score assemble build/.asmnorm/<F>.s instead (tools/decomp/build.py normalize_asm appends the function's table from tools/match/gen_jtbl_rodata.py), as jtbl_nearmiss_wave.js does:
   <<RUNTIME>> run --rm -v "$PWD:/work" -w /work <<IMAGE>> sh -c 'mipsel-linux-gnu-as -march=r5900 config/asm_prelude.inc build/macro.inc <<ASM_DIR>>/<F>.s -o build/agent_${id}/expected/<F>.o 2>/dev/null; qemu-i386 tools/bin/wibo32 <<CC_DEFAULT>> -c <FLAGS> -o build/agent_${id}/obj/<F>.o build/agent_${id}/src/<F>.c 2>&1 | grep -viE "MWCIncludes|Usage|environment"'
   Then diff on HOST: tools/bin/objdiff-cli diff -1 build/agent_${id}/expected/<F>.o -2 build/agent_${id}/obj/<F>.o <F> -o - --format json   (read match_percent + per-instruction deltas).
4. Iterate to 100.0 (cap ~12 attempts — these have real switch structure, push hard). Read the per-instruction delta each round to pick the idiom.
RULES: touch ONLY build/agent_${id}/ ; never canonical build/obj|expected, src/, objdiff.json; never run build.py/verify_all or git. Do not paste original disc disassembly to any external context.
Report per func: func, baseline_pct (jtbl-aware m2c-only baseline if known else 0), final_pct, matched (true ONLY at verified objdiff 100.0), c_source (FULL file incl // CFLAGS line, ONLY if matched), idiomUsed, wall (if not matched, name the precise per-instruction wall).`

phase('JtblMatch')
const results = await parallel(batches.map((funcs, i) => () =>
  agent(PROTO(`jt${i}`, funcs), { label: `jtbl:jt${i}`, phase: 'JtblMatch', schema: SCHEMA, agentType: 'general-purpose', effort: 'high' })
))
return { results: results.filter(Boolean).flatMap(r => r.results) }
