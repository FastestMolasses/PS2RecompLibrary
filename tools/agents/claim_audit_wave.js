// Claim-audit wave: one agent per subsystem verifies or refutes every DECODED /
// VERIFIED claim in the port against the decomp's recovered C, and fixes the code.
//
// Origin: <port>/tools/claim_audit_wave.js @ aaa50ba1
// Status: needs-config (a prompt template; untested on a second game)
// Adapt:  set GAME / PORT / DECOMP below (or pass them in args), keep or adjust the
//         authority rules to your decomp's markers, and build the candidate list with
//         audit_claims.py --json. The prompt text is kept as it ran: it encodes the
//         lessons (assume nothing, fix the code, never invent, honest coverage).
//
// This is a Claude Code Workflow script (globals: args, agent, parallel, log). Other
// agent runners cannot execute it; read it as the specification of the prompt, the
// result schema and the fan-out. Results from the run this came from: two rounds over
// 671 claim instances, 110 CORRECTED. RUN AT LEAST TWO ROUNDS: a single agent's
// CORRECTED verdict can itself be a regression; verify reversals yourself.
//
// args: either a list of candidates, or { game, port, decomp, cands }.
//   candidate = { id: "enemies", files: ["src/game/em_enemy.c", ...], claim_count: 42 }
// Give each agent a DISJOINT set of files.

export const meta = {
  name: 'port-claim-audit',
  description: 'Verify or refute every DECODED/VERIFIED claim in the port against the decomp\'s recovered C',
  phases: [{ title: 'Audit', detail: 'one subsystem per agent: check each claim, fix the code' }],
}

const SCHEMA = {
  type: 'object', additionalProperties: false,
  properties: {
    subsystem: { type: 'string' },
    verdicts: {
      type: 'array',
      items: {
        type: 'object', additionalProperties: false,
        properties: {
          where: { type: 'string' },
          claim_was: { type: 'string' },
          verdict: { type: 'string' },
          evidence: { type: 'string' },
          code_changed: { type: 'boolean' },
          change: { type: 'string' },
        },
        required: ['where', 'claim_was', 'verdict', 'evidence', 'code_changed', 'change'],
      },
    },
    claims_seen: { type: 'number' },
    claims_total: { type: 'number' },
    builds: { type: 'boolean' },
    notes: { type: 'string' },
  },
  required: ['subsystem', 'verdicts', 'claims_seen', 'claims_total', 'builds', 'notes'],
}

const input = (typeof args === 'string' ? JSON.parse(args) : args)
const cands = Array.isArray(input) ? input : input.cands

// EDIT (or pass in args): the game's name and the two repository roots.
const GAME = (!Array.isArray(input) && input.game) || '<GAME>'
const PORT = (!Array.isArray(input) && input.port) || '<ABSOLUTE PATH OF THE PORT REPO>'
const DECOMP = (!Array.isArray(input) && input.decomp) || '<ABSOLUTE PATH OF THE DECOMP REPO>'
// EDIT: your project's hard-rules block (knowledge/agents/lane_briefs.md, section 3).
const HARD_RULES = `<PASTE THE PROJECT'S HARD-RULES BLOCK HERE>`

const PROMPT = (t) => `You are auditing the ${GAME} NATIVE PORT for FAITHFULNESS to the original game.

THE PROBLEM. The port's comments assert things — "DECODED", "VERIFIED", "CONFIRMED",
"LIVE-VERIFIED". Many were written by EARLIER sessions, BEFORE the decompilation
recovered the functions they cite. Earlier sessions on such projects also record
"compiler walls" that turn out to be defects in our own inputs, and "proven impossible"
verdicts that are simply false. **Assume nothing in these comments is true until you
check it.** Your job is to find the places where the port plays or behaves incorrectly
and fix them.

YOUR SUBSYSTEM: ${t.files.join(', ')}
CLAIMS TO CHECK: ${t.claim_count}. Enumerate them first — for each of your files run:
${t.files.map(f => `  cd ${PORT} && python3 tools/audit_claims.py --file ${f.split('/').pop()}`).join('\n')}
That prints one line per claim: location, the claim word, its bucket (CHECKABLE /
UNGROUNDED / DATA), and which original functions it cites with each one's decomp status.
Work the CHECKABLE ones first — that is where real behaviour bugs hide.

GROUND TRUTH. ${DECOMP}/src/<func>.c is our recovered C.
  * First line NOT "// NEARMISS" => BYTE-MATCHED: it compiles to the original machine
    code. It is authoritative, full stop.
  * "// NEARMISS" => body-correct readable C; its LOGIC is authoritative, only its
    instruction scheduling is not byte-exact.
  * "INCLUDE_ASM" => still undecompiled. It CANNOT support a "decoded" claim.
Follow callees (grep ${DECOMP}/src for the name). ${DECOMP}/docs/FINDINGS.md has decoded
formats (grep it; do not read it whole). Do NOT copy disassembly into the port — the
decomp's C may inform you, raw disassembly must never land here.

PER CLAIM, decide one verdict:
  CONFIRMED  — the recovered C says exactly what the comment says. Tighten the citation to
               name the byte-matched function so the next reader can re-check it fast.
  CORRECTED  — the recovered C says something DIFFERENT. **Fix the CODE**, then fix the
               comment. This is the point of the exercise; a wrong constant, threshold,
               frame count, ordering or state transition is a behaviour bug.
  DOWNGRADED — the claim cites a still-undecompiled stub, or cites nothing. It was never
               decoded. Reword it honestly ("observed", "port stand-in") so nobody
               downstream trusts it as source-derived. Leave behaviour alone unless you
               have real evidence.
  UNRESOLVED — you could not settle it. Say why. This is a fine answer.

RULES:
* NEVER invent. If the decomp does not settle a question, UNRESOLVED or DOWNGRADED — not a
  plausible-sounding guess. A wrong "fix" is worse than an honest unknown.
* NEVER claim the decomp says something it does not. Quote the concrete constant/branch you
  read, and name the file you read it in.
* Follow a branch to its TARGETS before you decide what a compare means; do not stop at
  the compare.
* Keep the port's own idioms and naming. You are correcting behaviour and provenance, not
  transliterating machine code. This is native C for modern platforms.
* Do NOT move functions between files or restructure — a separate pass owns layout.
* ONLY touch: ${t.files.join(', ')}. Another agent owns every other file.
* Verify before finishing: cd ${PORT} && make 2>&1 | tail -20   (it MUST compile)

${HARD_RULES}

Return the schema. claims_seen = how many you actually examined; claims_total = ${t.claim_count}.
Be honest if you did not get through them all — partial coverage truthfully reported is far
more useful than a false "all done".`

const results = await parallel(cands.map(t => () =>
  agent(PROMPT(t), { label: `audit:${t.id}`, phase: 'Audit', schema: SCHEMA, effort: 'high' })
))

const ok = results.filter(Boolean)
let corrected = 0, confirmed = 0, downgraded = 0, unresolved = 0, seen = 0
for (const r of ok) {
  seen += r.claims_seen || 0
  for (const v of r.verdicts || []) {
    if (v.verdict === 'CORRECTED') corrected++
    else if (v.verdict === 'CONFIRMED') confirmed++
    else if (v.verdict === 'DOWNGRADED') downgraded++
    else unresolved++
  }
}
log(`subsystems: ${ok.length}/${cands.length}   claims examined: ${seen}`)
log(`CORRECTED ${corrected}  CONFIRMED ${confirmed}  DOWNGRADED ${downgraded}  UNRESOLVED ${unresolved}`)
for (const r of ok) log(`  ${r.subsystem}: ${r.claims_seen}/${r.claims_total} seen, builds=${r.builds}`)
// Added for the library: a dropped agent returns nothing. Diff the input ids against the
// returned subsystems and requeue the gap; never record those as audited.
if (ok.length < cands.length) log(`REQUEUE: ${cands.length - ok.length} candidate(s) returned nothing`)
return { results: ok }
