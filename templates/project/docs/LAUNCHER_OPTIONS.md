<!--
SKELETON: port docs/LAUNCHER_OPTIONS.md (the options registry AND the decisions registry).
Rules of use
- The single list of every player option decided or proposed, so none is forgotten when
  the launcher is built, and of every decision the USER still has to review.
- Update it in the same commit that adds, decides or builds an option, or finds a
  candidate (for example an original bug that could get an optional fix).
- A choice the orchestrator made under a broad instruction that is NOT original behaviour
  goes into the first table with status REVIEW, saying what is built today.
- Developer and comparison-only switches are listed in the last section so nobody
  mistakes them for player options.
Delete this comment in the project copy.
-->

# Launcher options (registry)

Rules (from `PORT_PROFILES.md`):

- Every option has an **Original value**. With every option at its Original value the
  port is the Original profile, which is the default and the only thing fidelity work
  measures (`FIDELITY_FEATURES.md`).
- Options never fork the game logic. A gameplay option is a patch applied on top of a
  verified translated function, behind its switch.
- Rendering-only options are kept apart from options that change gameplay.
- Cut content comes from the disc only, and only entries marked **decoded** in the
  decomp's `docs/CURIOSITIES.md` may become options.

Status tags: **REVIEW** (the user has to decide), **DECIDED** (decided, not built yet),
**BUILT** (implemented behind its switch), **CANDIDATE** (a source lists it; needs a
decision and, for cut content, a decode).

---

## Decisions for the user to review

| Option / question | Choices | Notes (what is built today, who chose it, evidence) | Status |
|---|---|---|---|
| **<question>** (opened <DATE>) | (a) ...; (b) ...; (c) ... | | REVIEW |

---

## Timing and authenticity

| Option | Original value | Other values | Notes | Status |
|---|---|---|---|---|
| <Console disc-drive timing> | Off: the disc answers at host speed | On: the measured drive timing | | |

The game's own tick rate is not an option: all game logic counts fields.

## Graphics and display

| Option | Original value | Other values | Notes | Status |
|---|---|---|---|---|
| Resolution | The exact GS framebuffer | Higher resolutions | | CANDIDATE |
| Field presentation (Original profile) | <the user's choice, after seeing the options> | | | REVIEW |

## Controls and quality of life

| Option | Original value | Enhanced value | Status |
|---|---|---|---|

## Bug fixes (original behaviour is the default)

| Candidate | Original behaviour | Notes | Status |
|---|---|---|---|

## Cut and hidden content

| CURIOSITIES entry | Kind | Status |
|---|---|---|

## Not launcher options (recorded so they are not mistaken for options)

- **Developer switches** (environment variables for development, not for players):
  - `<NAME>`: <what it does, the test that proves it>.
- **Comparison-only aids** (replaying recorded hardware timing so a comparison follows
  the recording; never part of the game or the Original profile):
  - `<NAME>`: <what it replays and why>.
