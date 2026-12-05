<!--
SKELETON: docs/CURIOSITIES.md.
Rules of use (keep these two blocks at the top of the project copy)
Delete this comment in the project copy.
-->

# <GAME> — Curiosities, hidden systems and engine quirks

Cut, hidden, unused or unreached content and notable engine quirks found during the
decompilation and the port work. This file is the source for the port's Enhanced
cut-content switches (port `docs/PORT_PROFILES.md` and `docs/LAUNCHER_OPTIONS.md`).

**Statuses**

- **decoded** — the behaviour is proven from the original code (byte-matched C, an
  original-instruction oracle, or a static decode that names every step) or from an
  original capture.
- **partial** — some of it is proven, the rest is open; the entry says which.
- **unverified** — an inference, a label or a single observation; nothing proves it yet.
- **withdrawn** — contradicted or superseded; retained in the last section under its
  stable entry number so the claim is not reintroduced.

**Rules**

- Only **decoded** entries may become Enhanced cut-content switches, and only when their
  kind is restorable content. Engine quirks are Original behaviour that the port
  reproduces; a fix for one belongs in `LAUNCHER_OPTIONS.md` as a bug-fix option.
- **Kinds.** Restorable: *hidden system*, *hidden or unreached UI*, *unreached content*,
  *cut content* that left something on the disc. Trivia, never a switch: *shipped
  feature*, *optional content*, *design detail*, *assets*, *dead code*, *engine quirk*,
  cut content with nothing left to restore.
- Every entry points at its evidence (a FINDINGS section title, a port doc, a capture).
  A label is not evidence: an entry built on a name or a description is unverified.
- Entry numbers are stable IDs. Withdrawn entries keep their number in the last section.
  New entries take the next number.
- No disassembly, no game text (describe, don't quote) and no disc data.
- Only the user's own retail dump is a source. Findings from other builds never appear
  here.

Last full review: <DATE> (<what was re-checked>).

---

## 1. <Title> — <status>

*Kind: <kind>.* <What it is, in words. What is proven and how (function addresses,
capture names). What is open.>

---

## Withdrawn entries

## <N>. <Title> — withdrawn (<DATE>)

<The old claim in one line, and what disproved it.>
