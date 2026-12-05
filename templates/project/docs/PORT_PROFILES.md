<!--
SKELETON: port docs/PORT_PROFILES.md. Decide it with the user before rendering work.
Rules of use: stable; changes only by the user's decision, quoted and dated.
Delete this comment in the project copy.
-->

# Port profiles — Original and Enhanced

User decision, <DATE>. The port ships **two profiles** built from **one codebase**:

| | Original | Enhanced |
|---|---|---|
| Purpose | Faithful to the PS2 game in every way that can be measured | The user's improvements |
| Game logic | The translated original code | **The same code.** Differences are opt-in switches |
| Resolution | The exact framebuffer the GS draws, shown at <aspect> | Higher resolution, other aspects |
| Scaling | Nearest-neighbour, **no smoothing** | Filtering and AA of the user's choosing |
| Colours | GS-exact (blend, fog, alpha test, dither, clamp arithmetic) | May differ |
| CRT / scanline simulation | **None** | <planned or not> |
| Frame rate and timing | The game's own tick. Hardware timing is not reproduced; measured hardware timing is an optional switch, off by default | Higher display rates; logic and streamed audio stay at the game's tick |
| Controls | The original pad mapping and behaviour | Better controls |
| Content | Only what the shipped game reaches | May restore cut content |

## Rules

1. **Original is the default** and the only thing the fidelity work measures.
2. **Enhanced never forks the logic.** Every enhancement is a named switch with an
   Original value. With every switch at its Original value, Enhanced is Original.
3. **Enhancements are built on byte-faithful code, never in its place.** A gameplay
   enhancement is a patch on top of a translated original function, behind its switch.
4. **Enhancement work comes after fidelity work**, unless the user asks for an item.
5. **Cut content comes from the disc only**, as documented (decoded) in the decomp's
   `docs/CURIOSITIES.md`. Each restored item gets its own switch.

## Options and pending decisions

Every option with its Original value, and every decision the user still has to review:
`docs/LAUNCHER_OPTIONS.md`.
