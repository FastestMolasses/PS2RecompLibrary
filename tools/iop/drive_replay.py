"""Origin: extermination-port/tools/drive_replay.py @ 6f123884
Status: reference
Adapt:  the table formats and the merge / refuse rules are reusable as they are (a table whose
        recording did not reproduce is refused; overlapping tables are refused; anchors per
        phase or none for input playback). loader_reads() decodes this game's loader task record
        (byte offsets in the trace's `slots` hex) and must be rewritten for another loader.
Library changes: ROOT and the two recording folders come from tools/iop/_roots.py.

The comparison-only drive replay for the level 2-4 harnesses.

The PS2 drive's seek time varies read by read in the fork recordings; the
port's drive model serves each distance class one value (docs/IOP_STREAM.md
"Drive model"). Under the developer switch EM_PS2_DRIVE_REPLAY (user
decision 2026-10-19; never a player or launcher option) each read takes the
seek fields the fork recording measured for it (IOP_STREAM.md "Drive
replay"). The per-beat tables are recorded on the fork from the user's own
disc by tools/record_drive_replay.py into ignored build/drive_replay/ (disc-
derived timing data: never committed). A harness merges the tables of the
phases on its path into one file with an anchor per phase ("@ phase
first_counter": the recording's main-loop counter at the phase's row 0;
the level smoke maps the run's counter onto it when it aligns that row).
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _roots import DECOMP, PORT as ROOT  # PS2RecompLibrary: roots from ps2project.toml
DEFAULT_DIR = ROOT / 'build/drive_replay'
REPORT = re.compile(r'^stream drive: replay: (\d+) of (\d+) recorded reads served \((\d+) of them other than '
                    r'the model, (\d+) at a counter other than the recording\'s\), (\d+) reads with no recorded entry \(the model\), (\d+) of them inside the '
                    r'recorded span \(last counter (\d+) sector (\d+)\), (\d+) entries not reached$', re.M)


def read_beat(path):
    reads = []
    for line in Path(path).read_text().splitlines():
        if not line or line.startswith('#'):
            continue
        counter, sector, count, fields = map(int, line.split())
        reads.append((counter, sector, count, fields))
    return reads


# Beats whose fork recording its own source state does not reproduce, so
# record_drive_replay.py keeps the table as <beat>.reads.diverged. a04_05: the
# re-drive from a04_04's state differs from the trace in the walk to door
# [37] (rows 1..163: the player's position by under 0.2 units and m1F0 on
# row 1; two recording attempts in the fork set also disagreed with their
# own check), and is equal from the door's program on, so its stream reads
# stand. Named here so no other diverged table is used by accident.
DIVERGED_ACCEPTED = {'a04_05_progression_exit'}


def find_beat(table_dir, beat):
    """<beat>.reads in table_dir or one of its recording folders (each
    record_drive_replay.py run writes a new one); copies must agree."""
    table_dir = Path(table_dir)
    found = sorted({*table_dir.glob(f'{beat}.reads'), *table_dir.glob(f'*/{beat}.reads')})
    if not found and beat in DIVERGED_ACCEPTED:
        kept = sorted({*table_dir.glob(f'{beat}.reads.diverged'), *table_dir.glob(f'*/{beat}.reads.diverged')})
        assert len(kept) == 1, (beat, 'diverged drive replay tables', kept)
        return kept[0]
    assert found, (f'drive replay table missing: {beat}.reads under {table_dir} (record it on the fork: '
                   f'tools/record_drive_replay.py --out {table_dir}/<new folder> {beat}; or run with '
                   f'--no-drive-replay)')
    for p in found:
        receipt = p.parent / 'receipt.json'
        assert receipt.exists(), (beat, 'drive replay table without its recording receipt', str(p))
        info = [b for b in json.loads(receipt.read_text())['beats'] if b['beat'] == beat]
        assert len(info) == 1 and info[0]['replay_differences'] == 0, \
            (beat, 'the fork re-drive that recorded this table did not reproduce the recording', str(p))
    tables = {tuple(read_beat(p)) for p in found}
    assert len(tables) == 1, (beat, 'recordings of this beat differ', [str(p) for p in found])
    return found[0]


def loader_reads(trace_path, iso=None, stream_reads=None):
    """The module loader's bank-load reads (slot-2 record +8 == 0: 001FF830
    with 001FF3F0) of one fork recording, as "L" entries (counter, file,
    sector, sectors, busy): file 0 = INDEX.IDX, 1 = DATA.DAT, the sector
    inside that file. The recording samples the slot-2 record once per
    main-loop tick and the task dispatches once per tick, so a read issued
    in tick i (the header in step 0 -> 1, a chunk in sub-state 1 -> 2, the
    payload in step 3 -> 4) and completed by the poll of tick j took
    j - i - 1 busy polls (docs/MODULE_LOADER.md 1.7, as the New Game rows).
    Each read's file, sector and count are the user's disc's (the module's
    header sector, tools/export_module_loader.py module_reads). Area loads
    (+8 == 1) keep their established alignment rules and are not listed. A
    load with a retried read (a poll error) is refused. The loader does
    nothing while the stream sequencer's phase D_00282157 is nonzero (a
    stream read in flight), so a row in a poll step counts as a poll only
    while no stream read is in flight: with the beat's stream table
    (`stream_reads`, read_beat) a load overlapping one is refused."""
    import export_module_loader as eml
    rows = json.loads(Path(trace_path).read_text())['rows']
    disc = None
    out, i = [], 0
    def rec(r):
        b = bytes.fromhex(r['slots'])
        return b[0x40], b[0x48], b[0x49], b[0x4B], b[0x4E]
    while i < len(rows):
        slot, state, step, sub, module = rec(rows[i])
        if not (slot and state == 0 and step == 1):
            i += 1
            continue
        assert i == 0 or rec(rows[i - 1])[1:3] != (0, 1), (str(trace_path), 'load starts before the recording')
        if disc is None:
            disc = eml.Disc(Path(iso) if iso else eml.DECOMP / 'Extermination-rebuilt.iso')
        _header, reads = eml.module_reads(disc, disc.index, disc.data, module)
        runs, j, prev = [], i, None
        while j < len(rows):
            k = rec(rows[j])
            if not (k[0] and k[1] == 0 and k[4] == module):
                break
            key = 'header' if k[2] == 1 else 'chunk' if (k[2], k[3]) == (2, 2) else 'payload' if k[2] == 4 else None
            if key and (prev != key or (runs and runs[-1][2] != j - 1)):
                runs.append([key, j, j])
            elif key:
                runs[-1][2] = j
            assert prev is None or k[2] >= rec(rows[j - 1])[2], (str(trace_path), rows[j]['f'], 'loader step moved back (a retried read)')
            prev = key
            j += 1
        assert j < len(rows) and rec(rows[j])[1] == 0x63, (str(trace_path), 'load still running at the recording\'s end')
        names = [w for w, _l, _n in reads]
        kinds = [r[0] for r in runs]
        expect = ['header'] + ['chunk'] * sum(n.startswith('chunk') for n in names) + ['payload']
        assert kinds == expect, (str(trace_path), rows[i]['f'], 'loader reads differ from the module header', kinds, expect)
        if stream_reads is not None:
            c0, c1 = rows[i]['counter'], rows[j]['counter']
            busy = [(c, f) for c, _s, _n, f in stream_reads if c <= c1 and c + f + 1 >= c0]
            assert not busy, (str(trace_path), 'a stream read is in flight during the load', busy)
        for (what, lsn, sectors), (_k, first, last) in zip(reads, runs):
            base = disc.index[0] if what == 'header' else disc.data[0]
            if sectors:
                out.append((rows[first]['counter'], 0 if what == 'header' else 1, lsn - base, sectors,
                            last - first))
        i = j
    return out


def write_table(phases, table_dir, out_path, traces=None, extra_anchors=(), dirs=None):
    """phases: (phase, beat folder name, first_counter) in path order.
    traces: optional {phase: fork trace.json}; their bank-load reads
    (loader_reads) are added as "L" lines for the module loader.
    dirs: optional {phase: table folder} for phases whose recordings live
    elsewhere (the bed branch's). Writes the merged table; returns a summary
    (raises when a table is missing)."""
    table_dir = Path(table_dir)
    lines, entries, anchors, sources, last, loader = [], [], [], [], None, []
    for phase, beat, first in phases:
        path = find_beat((dirs or {}).get(phase, table_dir), beat)
        reads = read_beat(path)
        if traces and phase in traces:
            loader.extend(loader_reads(traces[phase], stream_reads=reads))
        assert all(a[0] <= b[0] for a, b in zip(reads, reads[1:])), (beat, 'table out of counter order')
        if reads and last is not None:
            assert reads[0][0] > last, (phase, 'drive replay tables overlap on this path', reads[0][0], last)
        if reads:
            last = reads[-1][0]
        anchors.append(f'@ {phase} {first}')
        entries.extend(reads)
        sources.append(str(path))
    # Extra anchors re-align a phase that has no table of its own inside
    # another beat's recording (the AREA00 arrival inside a01_07): the
    # run's counter relation changes across the area load.
    anchors.extend(f'@ {phase} {counter}' for phase, counter in extra_anchors)
    lines.append('# merged drive replay (comparison only; disc-derived, never committed)')
    lines.extend(anchors)
    lines.extend('%d %d %d %d' % e for e in entries)
    lines.extend('L %d %d %d %d %d' % e for e in loader)
    Path(out_path).write_text('\n'.join(lines) + '\n')
    return dict(table=str(out_path), sources=sources, phases=[p for p, _, _ in phases],
                entries=len(entries), loader_entries=len(loader))


def report(run_text):
    """The run's replay line as a dict, or None."""
    m = REPORT.search(run_text)
    if not m:
        return None
    keys = ('served', 'entries', 'differed', 'near', 'missed', 'missed_in_span', 'last_missed_counter',
            'last_missed_sector', 'not_reached')
    return dict(zip(keys, map(int, m.groups())))


# Claude's guided takes (tools/record_drive_replay_guided.py; IOP_STREAM.md "Drive
# replay", "Guided takes"): one table per kept take in the decomp's ignored
# build/drive_replay_guided/<take>/, keyed by take.rec's own main-loop counter.
# The input playback (em_replay.c, EM_INPUT_PLAY) maps the run's counter onto the
# recording's every tick it plays (em_stream_live_drive_replay_align), so the
# merged table needs no anchors.
# EM_DRIVE_REPLAY_GUIDED_DIR / EM_DRIVE_REPLAY_TAKES_DIR read another table tree (a
# regeneration on another emulator build; origin 82154a56); table_dir_for picks the tree
# that belongs to a take folder.
GUIDED_DIR = Path(os.environ.get('EM_DRIVE_REPLAY_GUIDED_DIR') or DECOMP / 'build/drive_replay_guided')
# The user's own takes (build/human_play), recorded the same way.
TAKES_DIR = Path(os.environ.get('EM_DRIVE_REPLAY_TAKES_DIR') or DECOMP / 'build/drive_replay_takes')
# take folder -> its table folder (Extermination's regenerated trees sat beside the recordings)
TABLE_TREES = {'guided_play': 'drive_replay_guided', 'guided_play_agent': 'drive_replay_guided_agent',
               'human_play': 'drive_replay_takes', 'human_play_agent': 'drive_replay_takes_agent'}


def table_dir_for(take_root):
    """The table tree of a take folder: the environment override of its kind when set, else
    the tree named after it (TABLE_TREES) beside it, else the default of its kind (a folder
    whose name starts with human_play holds the user's takes; any other, guided takes).
    A replay of a regenerated take tree must read that tree's tables, not the old ones."""
    root = Path(take_root).resolve()
    user = root.name.startswith('human_play')
    env = os.environ.get('EM_DRIVE_REPLAY_TAKES_DIR' if user else 'EM_DRIVE_REPLAY_GUIDED_DIR')
    if env:
        return Path(env)
    if root.name in TABLE_TREES:
        return root.parent / TABLE_TREES[root.name]
    return TAKES_DIR if user else GUIDED_DIR


def guided_loader(take, table_dir=GUIDED_DIR):
    """The take's screen-module loader reads (record_drive_replay_guided.py --loader:
    <take>.loader, "L counter file sector sectors busy"), or None when not recorded.
    A recording whose replay did not reproduce the take is refused."""
    path = Path(table_dir) / take / f'{take}.loader'
    if not path.exists():
        return None
    receipt = json.loads((Path(table_dir) / take / 'loader_receipt.json').read_text())
    assert receipt['exact'], (take, 'the fork replay that recorded the loader reads did not reproduce the take')
    reads = []
    for line in path.read_text().splitlines():
        if line.startswith('L '):
            reads.append(tuple(map(int, line.split()[1:])))
    assert all(a[0] <= b[0] for a, b in zip(reads, reads[1:])), (take, 'loader reads out of counter order')
    return reads


def guided_bank(take, table_dir=GUIDED_DIR):
    """The take's sound-bank transfers (record_drive_replay_guided.py --bank:
    <take>.bank, "B counter end calls answers"), or None when not recorded. A
    recording whose replay did not reproduce the take is refused."""
    path = Path(table_dir) / take / f'{take}.bank'
    if not path.exists():
        return None
    receipt = json.loads((Path(table_dir) / take / 'bank_receipt.json').read_text())
    assert receipt['exact'], (take, 'the fork replay that recorded the sound-bank transfers did not reproduce the take')
    loads, opened, cont = [], None, None
    for line in path.read_text().splitlines():
        f = line.split()
        if line.startswith('B '):
            loads.append((int(f[1]), int(f[2]), int(f[3]), f[4] if len(f) > 4 else ''))
        elif line.startswith('O '):         # running at the take's end: its part (counter calls answers)
            opened = (int(f[1]), int(f[2]), f[3] if len(f) > 3 else '')
        elif line.startswith('C '):         # the previous take's load's rest (end calls answers)
            cont = (int(f[1]), int(f[2]), f[3] if len(f) > 3 else '')
    assert all(a[0] <= b[0] for a, b in zip(loads, loads[1:])), (take, 'bank loads out of counter order')
    return dict(loads=loads, opened=opened, cont=cont)


def guided_table(takes, out_path, table_dir=GUIDED_DIR, loader=True, bank=True):
    """Merge the tables of the chain's takes, in chain order, into out_path.
    A take with no table (not recorded yet) is listed as missing: its reads take
    the model. A take whose replay did not reproduce it (.reads.diverged) is
    refused. With `loader` the takes' recorded screen-module loader reads
    (guided_loader) follow as "L" lines (em_scene_bindings' loader replay: the
    area loads' reads take the original's busy polls); a take without them is
    listed in loader_missing and its loader reads answer as before. With `bank`
    the takes' recorded sound-bank transfers (guided_bank) follow as "B" lines
    (em_sound_bank's replay: the area loads' 001FB370 status and
    acknowledgement answers are the original's); a take without them is listed
    in bank_missing. Returns a summary dict (entries 0: write nothing, no table)."""
    table_dir = Path(table_dir)
    entries, used, missing, last = [], [], [], None
    loads, loader_missing = [], []
    banks, bank_missing, opened = [], [], None
    for take in takes:
        if bank:
            got = guided_bank(take, table_dir)
            if got is None:
                bank_missing.append(take)
                opened = None
            else:
                # a load running across the takes' boundary: the earlier take's part and this one's rest
                if opened and got['cont']:
                    banks.append((opened[0], got['cont'][0], opened[1] + got['cont'][1], opened[2] + got['cont'][2]))
                got_loads = got['loads']
                assert not banks or not got_loads or got_loads[0][0] > banks[-1][0], \
                    (take, 'bank loads overlap on this chain')
                banks.extend(got_loads)
                opened = got['opened']
        if loader:
            got = guided_loader(take, table_dir)
            if got is None:
                loader_missing.append(take)
            else:
                assert not loads or not got or got[0][0] > loads[-1][0], (take, 'loader reads overlap on this chain')
                loads.extend(got)
        path = table_dir / take / f'{take}.reads'
        if not path.exists():
            missing.append(take)
            continue
        receipt = json.loads((table_dir / take / 'receipt.json').read_text())
        assert receipt['exact'], (take, 'the fork replay that recorded this table did not reproduce the take')
        reads = read_beat(path)
        assert all(a[0] <= b[0] for a, b in zip(reads, reads[1:])), (take, 'table out of counter order')
        if reads and last is not None:
            assert reads[0][0] > last, (take, 'drive replay tables overlap on this chain', reads[0][0], last)
        if reads:
            last = reads[-1][0]
        entries.extend(reads)
        used.append(take)
    if entries:
        lines = ['# merged guided drive replay (comparison only; disc-derived, never committed)']
        lines.extend(f'# {take}' for take in used)
        lines.extend('%d %d %d %d' % e for e in entries)
        lines.extend('L %d %d %d %d %d' % e for e in loads)
        lines.extend('B %d %d %d %s' % e for e in banks)
        Path(out_path).write_text('\n'.join(lines) + '\n')
    return dict(table=str(out_path), takes=used, missing=missing, entries=len(entries), loader_entries=len(loads),
                loader_missing=loader_missing, bank_entries=len(banks), bank_missing=bank_missing)
