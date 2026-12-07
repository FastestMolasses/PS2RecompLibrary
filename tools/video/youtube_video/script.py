"""Origin: <decomp>/tools/youtube_video/script.py @ bfc66380
Status: reference
Adapt: the caption file format `yt-captions/2` and the drafting method carry over (objectives
from the take timeline's beats, locations and ticker events from its events, every entry with
its `source`; hand-written notes are kept across re-drafts). The event kinds, the threat
monitor's file (threats.json: hits, an "infection" vital, melee, sightings) and the wording
are the source project's: rewrite threat_events / plain / ticker for your game's timeline.
Paths and wording come from [tool.youtube_video] (takes_dir, scripts_dir, vital_marks,
pickup_text, use_text). scripts/example_take.json shows the format with made-up captions.
Docs: `docs/FULL_RUN_PLAN.md 8.9` and the take names (gNN_...) below are the source project's;
the distilled version is knowledge/emulator/video_compare.md in this library.

script.py - the caption script of one kept take, as an editable data file.

    .venv/bin/python tools/youtube_video/script.py draft g09_storage_boss

writes (or refreshes) tools/youtube_video/scripts/<take>.json, format
`yt-captions/2`, all times in take vsyncs (chain time = (chain offset + vsync) / 59.94):

  objectives  one per beat, from the take's timeline.json (segments.OBJECTIVES)
  locations   the take's location events (the name at the top of the left bar)
  events      the left bar's list, worded like the game's own messages (the pickup line's
              wording is [tool.youtube_video].pickup_text; `{...}` is drawn in the game's
              item-name colour): timeline.json pickups /
              supplies / heals / movies / scenes / fights, and threats.json (the
              monitor): hits, infections, melee attacks and the first sighting of every
              non-bug threat within 600 ticks. The draft is a first pass: edit it by
              hand (the item names as the item screen shows them; drop what a viewer
              does not need). A draft keeps the events already in the file; `--events`
              drafts them again.
  notes       the plan, the right bar: "what Claude was thinking or trying", written by
              hand (or by an agent) from docs/FULL_RUN_PLAN.md and the beat docstrings
              in tools/guided_run/segments.py; every note names its `source` (`tag` is
              the kind of source; it is not shown). A draft keeps the notes in the file.

The text must stay inside the game's font (ASCII and Latin-1, no '$'): compose.py
stops on a character the font lacks or a word wider than a bar.

Every entry carries `source` so a caption can be traced to the run's records.
Nothing is invented: a note without a recorded source does not belong here.
Run with the decomp .venv python (reads the take's rows.tbl for threats' ticks).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))               # tools/video: videocfg
import videocfg  # noqa: E402

_CFG = videocfg.tool('youtube_video')
ROOT = videocfg.root()
GP = videocfg.takes_dir()                          # the kept chain (chain.json): the recorder's own folder
# the caption scripts are the project's own text and live in the project, one <take>.json per take
SCRIPTS = videocfg.tool_path('youtube_video', 'scripts_dir', 'tools/youtube_video/scripts')

TICKER_KINDS = ('pickup', 'supply', 'heal', 'use', 'movie', 'scene', 'fight', 'save')
NEAR_GAP = 600
BAG_REWRITE = 5          # item events on one tick from which they are the game's own bag rewrite
# Extermination example: the "infection" vital is shown only when it passes one of these marks
INFECTION_MARKS = tuple(_CFG.get('vital_marks', (50, 75, 100)))
# The wording of a pickup / a use in the events list; {name} is the item's name, and the braces
# around it mark the game's item-name colour. Put your game's own message wording in the config.
PICKUP_TEXT = _CFG.get('pickup_text', 'Picked up: {{{name}}}')
USE_TEXT = _CFG.get('use_text', 'Used: {{{name}}}')


def start_infection(take: Path) -> float:
    """The infection the take starts with: the previous kept take's end checkpoint in the chain
    (build/guided_play/chain.json, the vitals `record_guided_run.py list` prints)."""
    chain = take.parent / 'chain.json'
    if not chain.exists():
        return 0.0
    names = [t['name'] for t in json.loads(chain.read_text())['takes']]
    takes = json.loads(chain.read_text())['takes']
    i = names.index(take.name) if take.name in names else 0
    return float(takes[i - 1]['checkpoint']['inf']) if i > 0 else 0.0


def infection_text(prev: float, now: float) -> str | None:
    """A ticker line only when infection passes a mark: 'Infection passes 50%', 'Infection reaches 100%'."""
    passed = [m for m in INFECTION_MARKS if prev < m <= now]
    if not passed:
        return None
    m = passed[-1]
    return f'Infection reaches {m}%' if m == 100 else f'Infection passes {m}%'


def threat_events(take: Path) -> list:
    path = take / 'threats.json'
    if not path.exists():
        return []
    videocfg.add_pcsx2dbg()                          # the fork's own Python client package
    from pcsx2dbg.tables import Table
    rows = Table(take / 'rows.tbl').rows()
    vs = [r['vsync'] for r in rows]

    def vsync(t: int) -> int:                # threats.json's t is the take's tick + 3 (FULL_RUN_PLAN 8.8)
        return vs[min(max(t - 3, 0), len(vs) - 1)] - vs[0]
    out, seen = [], {}
    inf = start_infection(take)
    for e in json.loads(path.read_text())['events']:
        k, v = e['kind'], vsync(e['t'])
        src = f"threats.json t {e['t']} {k}"
        if k == 'hit':
            near = ', '.join(n for n, _d in e.get('near', [])[:1])
            out.append(dict(vsync=v, kind='hit', text=(f'Hit by a {near}' if near else 'Hit')
                            + f": health {e['hp'] + e['lost']:g} to {e['hp']:g}", source=src))
        elif k == 'infected':
            text = infection_text(inf, e['inf'])
            inf = e['inf']
            if text:
                out.append(dict(vsync=v, kind='infected', text=text, source=src))
        elif k == 'melee':
            out.append(dict(vsync=v, kind='melee', text=f"Melee attack on a {e['what']}", source=src))
        elif k == 'near' and e['what'] != 'bug':
            if e['t'] - seen.get(e['what'], -10 ** 9) >= NEAR_GAP:
                out.append(dict(vsync=v, kind='near', text=f"{e['what'].capitalize()} nearby",
                                source=src))
            seen[e['what']] = e['t']
    return out


def plain(e: dict) -> str:
    """A ticker event in the game's own message wording; `{...}` is drawn in the item-name colour.
    The name is the run log's: replace it by hand with the name the item screen shows."""
    label = e['label']
    if e['kind'] == 'pickup' and label.startswith('Got '):
        return PICKUP_TEXT.format(name=label[4:].upper())
    if e['kind'] == 'heal' and label.startswith('Used '):
        return USE_TEXT.format(name=label[5:].upper())
    if e['kind'] == 'scene' and label.startswith('Scene: '):
        return label
    return label.replace(' -> ', ' to ')


def ticker(events: list) -> list:
    """timeline.json's ticker events. Five or more item events on one tick are not play: the game
    rewrote the bag (g80's New Game+ reset at 5:33, FULL_RUN_PLAN section 71); they become one line."""
    items = ('pickup', 'use', 'supply', 'heal')
    per_tick: dict = {}
    for e in events:
        if e['kind'] in items:
            per_tick.setdefault(e['tick'], []).append(e)
    out, done = [], set()
    for e in events:
        if e['kind'] not in TICKER_KINDS:
            continue
        group = per_tick.get(e['tick'], []) if e['kind'] in items else []
        if len(group) >= BAG_REWRITE:
            if e['tick'] not in done:
                done.add(e['tick'])
                out.append(dict(vsync=e['vsync'], kind='bag', text=f'The game rewrites the bag ({len(group)} items)',
                                source=f"timeline.json: {len(group)} item events on tick {e['tick']} (not play)"))
            continue
        out.append(dict(vsync=e['vsync'], kind=e['kind'], text=plain(e),
                        source=f"timeline.json {e['kind']} ({e['source']})"))
    return out


def draft(name: str, events_again: bool = False) -> Path:
    videocfg.require('youtube_video script')
    take = GP / name
    tl = json.loads((take / 'timeline.json').read_text())
    path = SCRIPTS / f'{name}.json'
    old = json.loads(path.read_text()) if path.exists() else {}
    doc = dict(format='yt-captions/2', take=name, stretch=tl.get('stretch'), vsyncs=tl['vsyncs'],
               objectives=[dict(vsync=b['start_vsync'], until=b['end_vsync'], text=b['objective'],
                                source=f"timeline.json beat {b['beat']} ({b['source']})") for b in tl['beats']],
               locations=[dict(vsync=e['vsync'], text=e['label'], area=e.get('area'), sub=e.get('sub'),
                               source='timeline.json location') for e in tl['events'] if e['kind'] == 'location'],
               events=(old['events'] if old.get('format') == 'yt-captions/2' and not events_again else
                       sorted(ticker(tl['events']) + threat_events(take), key=lambda e: e['vsync'])),
               notes=old.get('notes', []))
    SCRIPTS.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + '\n')
    print(f'{path}: {len(doc["objectives"])} objectives, {len(doc["events"])} events, {len(doc["notes"])} notes')
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('draft',))
    ap.add_argument('takes', nargs='+')
    ap.add_argument('--events', action='store_true', help='draft the events again (drops hand edits)')
    a = ap.parse_args()
    for name in a.takes:
        draft(name, a.events)
    return 0


if __name__ == '__main__':
    sys.exit(main())
