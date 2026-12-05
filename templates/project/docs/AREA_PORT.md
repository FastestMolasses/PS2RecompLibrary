<!--
SKELETON: port docs/<AREA>_PORT.md, one per area / level / loadable module.
Rules of use
- One doc per area. It answers: what plays, proven against which recording; what the
  merge must re-export; what is open.
- Each lane that works on the area adds ONE dated results section ("Lane X (date,
  branch)") with its evidence lines; it does not rewrite other lanes' sections.
- "Open items" is the list a later lane starts from; number the items (other docs cite
  them) and never renumber.
- Original addresses and behaviour in words; no disassembly, no game text, no disc data.
Delete this comment in the project copy.
-->

# <AREA> in the port

<One paragraph: what the area is in game terms and in code terms (module id, how it is
entered and left), and its place in the route.>

## Beats

| Beat | What happens | Recording (take / capture) | Port state |
|---|---|---|---|
| <id> | | | on the row (N of N ticks) / diverges at row N / not ported |

## What is translated and bound

| Original owner (address) | What it does | Port module | Oracle test | Bound live? |
|---|---|---|---|---|

## Asset exports

Run after a merge, in main, in this order (exporters form chains):

1. `<command>` -> `<asset path>`
2. ...

## After the merge (in main)

<the checks and the reference counts for this area: chain commands and expected lines>

## Checks of this lane

<each check run, exact verdict line>

## Open items

1. <item; what is known; what would prove it>

## Lane <NAME> (<DATE>, branch `<branch>`)

<what it did, evidence lines, commit>
