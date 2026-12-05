# Cut, hidden and unused content: how to catalogue it

Use this when the decomp or the asset work turns up something the shipped game does not
seem to reach (an unused clip, an unreachable room, a voice line no script plays, a
hidden menu row) and you need to record it so that it is neither lost nor over-claimed,
and so a port can later offer it as an optional switch.

Tools: `tools/assets/cut_content_census.py`, `character_census.py` (reference).

## 1. One catalogue file, with strict statuses

Keep a single `docs/CURIOSITIES.md` in the decomp repo. It is the **only** source for
a port's cut-content switches.

**Statuses** (*project convention*):

| Status | Meaning |
|---|---|
| **decoded** | the behaviour is proven from the original code (byte-matched C, an original-instruction oracle, or a static decode that names every step) or from an original capture |
| **partial** | some of it is proven, the rest is open; the entry says which part is which |
| **unverified** | an inference, a label or a single observation |
| **withdrawn** | contradicted or superseded; kept in a last section under its number so the claim is not reintroduced |

**Rules:**

1. **Only `decoded` entries may become switches**, and only when their kind is
   restorable content (below).
2. Every entry points at its evidence: a findings section, a port doc, a capture. A
   name, a file id or a description is not evidence; an entry built on one is
   `unverified`.
3. Entry numbers are stable ids; other docs cite them. A withdrawn entry keeps its
   number. New entries take the next number.
4. No disassembly, no game text (describe a line, do not quote it), no disc data.
5. Update the entry **in the same session** that finds, decodes or disproves it. Keep
   the file clean: no stale labels, duplicates or unsupported claims.
6. Review the whole file periodically; record the review date and what changed.

**Kinds** (each entry names one):

| Restorable (may be a switch when decoded) | Trivia (never a switch) |
|---|---|
| hidden system | shipped feature / optional content (already in normal play) |
| hidden or unreached UI | design detail, assets |
| unreached content | clips once thought unused |
| cut content that left something on the disc | dead code |
| | engine quirk (it is original behaviour; a fix is a *bug-fix option*, listed elsewhere) |
| | cut content with nothing left to restore |

Why engine quirks are excluded: the faithful profile reproduces them. Offering a fix is
a different kind of option with a different list.

## 2. Entry shape

```
## <number>. <short title> — <status>

*Kind: <kind>.* One or two sentences: what it is.

- **Corrected / decoded:** the proven part, with the functions that prove it (addresses),
  and how (byte-matched C, executed original, capture).
- **On the recorded route / not seen on the route:** whether a recorded playthrough
  reaches it.
- **Unverified:** each inference, named as such, with what would settle it.
- Open: the remaining questions.
```

Extermination example: the entry that began as a flagship "light-based stealth system"
is now `partial`: three byte-matched callers showed the flag belongs to the actor passed,
not to the player's light; a "12.5 degree view cone" was a misread argument; one small
behaviour does react to the gun light and is `decoded`. The old reading sits in the
withdrawn section.

## 3. "Unused" is a claim about code, so prove it with a census

A thing is not unused because nobody remembers seeing it. Three levels, in rising
strength:

| Claim | What supports it |
|---|---|
| not seen on the recorded route(s) | route captures / request probes; says nothing about other routes |
| no static requester found | a scan of the executable **and every overlay** for constants, table entries and call arguments that name it; state the scan's blind spots |
| unreachable | every requester is identified and each one's gate is shown never to pass (or the data to reach it is absent from every load set) |

State which level an entry has. Blind spots to list every time: ids computed at run
time, binds through function pointers, a slot overwritten by another loader, scripts
started from object code.

### The reference census (dialogue, voice, streams)

Method of `cut_content_census.py` (*static; reads the user's ELF, extracted data,
overlays and optionally the image*):

1. Enumerate the **producers**: every record table that can name a line or a cue (per
   area), every cue table row.
2. Enumerate the **requesters**: find the few functions that start a voice or stream;
   show their only callers pass a record's field; then every script record that names a
   line or a trigger. A line started by a script plays its following records until an
   end flag, so that whole run is reached.
3. Pair text banks with record tables by **structure** (layout scan + equal counts),
   and check each pairing against the load set by the loader's address rule.
4. Subtract: cues no record names; records no script reaches.
5. Output tables (ignored, disc-derived) and counts; decode the orphan cues to WAV
   locally for listening.

Extermination example: 16 of 178 voice cues are named by no record; an earlier census
had listed five dialogue banks where every area has one (it had read extracted files
from their start, ignoring the archive's resident base, see
[archives_and_tables.md](archives_and_tables.md)).

### The binding census (characters, models)

Method of `character_census.py`:

1. Scan the data image for **every mesh** and **every rig** by structure.
2. Compute each area's **load set** from the index (what is resident for area/sub-state).
3. Walk every scripted actor list and every placement table; resolve the mesh, rig,
   face and clip bank each one binds, through the same slots the code uses.
4. Inventory: unique geometries by hash, pair rigs by node count and coherence, render
   contact sheets.
5. Whatever is in the inventory but bound by no actor or placement is a **candidate**;
   look at the renders, then search for a requester before writing an entry.

Other censuses that produced entries: placement tables no door selects; behaviours no
placement can take; sound ids with no sample in the loaded bank; clip ids no code
requests.

## 4. Checking outside claims

Fan sites, guide books and old interviews are **leads**. Check each against the disc
with a census and record the result both ways (confirmed with evidence, or withdrawn
with the reason). Keep a "withdrawn claims" list so a popular wrong claim is not
re-imported later.

Material from a different build (a prototype, a demo, another region) can corroborate
but is not the pinned target. If it was not dumped by the user from their own copy,
keep everything derived from it in a local ignored folder and cite only the retail
evidence in the repository.

## 5. From entry to switch (port side)

- The port ships two profiles: the faithful one (only what the shipped game reaches)
  and an enhanced one that may add switches. Cut-content switches come only from
  `decoded` restorable entries.
- Restoring means wiring up code and data the disc already ships. It never means making
  up new content. Each restored item gets its own switch, applied on top of the
  translated original function and never in place of it; with every switch at its
  original value the enhanced profile is the faithful one.
- Each switch cites its entry number. When an entry is downgraded, its switch goes.

## 6. Pitfalls

- **Reading through link addresses.** An "entry into the middle of a function" was a
  correct call: overlays ran at a fixed offset from their link address. Check the load
  rule before calling code broken.
- **Labels in C headers.** A comment such as "view struct" or "turn-done test" in a
  decompiled file is the decompiler's guess. Quote the code's behaviour, not the label.
- **A status vocabulary that drifts.** Use only the four statuses. (In the first project
  later entries introduced "note" and "not a curiosity", and were appended after the
  withdrawn section, against the file's own rules. Fix the file instead of copying
  that.)
- **Extraction artefacts.** A bank "missing" from an area, or a file that "straddles a
  boundary", can be the extractor's cut, not the game's layout. Re-check against the
  loader's addressing before writing an entry.
- **"Never loads".** A population or room judged unreachable was later reached; treat
  reachability claims as `partial` until a requester census backs them.

## Sources

- decomp `docs/CURIOSITIES.md` (header: statuses, rules, kinds; entries 1 and 3; "Notes
  for the port's candidate lists"; "Withdrawn entries and claims")
- decomp `docs/FINDINGS.md` "Cut-content census: dialogue, voice and cutscene audio"
- decomp `tools/cut_content_census.py`, `tools/character_census.py` (docstrings)
- decomp `CLAUDE.md` ("Project state & documentation": CURIOSITIES rules)
- port `docs/PORT_PROFILES.md` (rule 5: cut-content sources)
- project memory: `docs-hygiene`, `prototype-findings-local-only`, `label-is-not-evidence`
