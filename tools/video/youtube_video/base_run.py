"""Origin: <decomp>/tools/youtube_video/base_run.py @ 61be81f3
Status: needs-config
Adapt: [tool.youtube_video] out_dir / takes_dir / tick_hz_nominal / floor_gb / store_bytes_per_field /
archive_bytes_per_field (the two sizes are measurements of ONE game's picture: re-measure on a
sample window before trusting the disk guard). The loop itself has no game knowledge: capture
a whole take, verify, pack beside the next capture, delete the store, join the boundaries,
write MANIFEST.json. Untested on a second game.
Docs: `docs/FULL_RUN_PLAN.md 8.9` and the take names (gNN_...) below are the source project's;
the distilled version is knowledge/emulator/video_compare.md in this library.

base_run.py - the base video of the whole guided run: every kept take captured whole,
packed into its lossless native archive, its capture store deleted, every take boundary
joined, and the archive's MANIFEST.json written (FULL_RUN_PLAN 8.9 "The base video").

    .venv/bin/python tools/youtube_video/base_run.py run [TAKE ...]
    .venv/bin/python tools/youtube_video/base_run.py manifest

`run` (default: every chain take that has no whole archive yet, in chain order), one take
at a time:
  1. capture.py TAKE --from 0 --to N (a tail of 3 vsyncs into the next take): hidden fork
     replay, software renderer, exact fields + SPU2 tap; the capture is proved the kept
     play by its end machine or, failing that, by the input log + rows + scenes check.
     A take that diverges in play is not packed: its capture is deleted (its capture.json
     is kept in the log folder) and the run goes on with the next take.
  2. fields.py pack (nice'd, beside the next take's capture): native/.TAKE.packing, which
     the packer verifies by decoding; the replay's input log / rows / movie tables go to
     its verify/; it is then renamed to native/TAKE and the capture store deleted.
  3. fields.py join with the previous and the next take's archive, when they exist
     (verify/join_from_gNN.json in the later take).
At most one capture store waits for its packer while the next take is captured, and a
capture starts only when the disk keeps FLOOR_GB free after its store and archive. Any
failure other than a play divergence stops the run (after the packer in flight).

A partial archive already in native/TAKE (a window, not the whole take: g80's finale-clip
capture 0..8,846) is moved, unchanged, to native/_partial/TAKE_V0_V1 before the take is
captured whole.

`manifest` writes native/MANIFEST.json in chain order: per take the folder, fields,
seconds, bytes, chain start, the check it passed and the join with the next take; the
totals. The archives are derived from the user's disc: build/ only, never committed.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))               # tools/video: videocfg
import videocfg  # noqa: E402

_CFG = videocfg.tool('youtube_video')
ROOT = videocfg.root()
YT = videocfg.tool_path('youtube_video', 'out_dir', 'build/youtube_video')
CAPTURE = YT / 'capture'
NATIVE = YT / 'native'
LOG = YT / 'base_log'
GP = videocfg.takes_dir()                          # the kept chain (chain.json): the recorder's own folder
PY = sys.executable
TICK_HZ = videocfg.tick_hz_nominal()                   # as compose.py: one nominal rate everywhere
FLOOR_GB = float(_CFG.get('floor_gb', 12.0))           # free disk kept after a capture's store and archive
# Extermination measurements (a 512x224 24-bit picture): about 150 KB a field in the fork's frame
# store, about 49 KB a field packed (+ PCM). Re-measure for your game.
STORE_PER_FIELD = int(_CFG.get('store_bytes_per_field', 160_000))
ARCHIVE_PER_FIELD = int(_CFG.get('archive_bytes_per_field', 60_000))
FW, FH = videocfg.field_size('youtube_video')
VERIFY_FILES = ('replay_input.log', 'replay_rows.tbl', 'replay_rows.tbl.json', 'replay_movie.tbl',
                'replay_movie.tbl.json')


def chain() -> list[str]:
    return [t['name'] for t in json.loads((GP / 'chain.json').read_text())['takes']]


def take_vsyncs(name: str) -> int:
    s, e = (json.loads((GP / name / f).read_text()) for f in ('start.json', 'end.json'))
    return e['vsync'] - s.get('vsync', 0)


def short(name: str) -> str:
    return name.split('_')[0]


def log(msg: str) -> None:
    line = f'{time.strftime("%Y-%m-%d %H:%M:%S")} {msg}'
    print(line, flush=True)
    with open(LOG / 'run.log', 'a') as f:
        f.write(line + '\n')


def record(take: str, **kw) -> None:
    p = LOG / 'takes.json'
    doc = json.loads(p.read_text()) if p.exists() else {}
    doc.setdefault(take, {}).update(kw)
    p.write_text(json.dumps(doc, indent=1) + '\n')


def remove(path: Path) -> None:
    """Delete one generated folder; refuses anything outside the video output folder (YT)."""
    p = Path(path).resolve()
    if YT.resolve() not in p.parents or p == YT.resolve() or not p.is_dir():
        raise SystemExit(f'refusing to remove {p}')
    shutil.rmtree(p)


def free_gb() -> float:
    return shutil.disk_usage(ROOT).free / 1e9


def whole(folder: Path, name: str) -> bool:
    """An archive of the whole take (window 0..N)."""
    try:
        c = json.loads((folder / 'capture.json').read_text())
    except FileNotFoundError:
        return False
    return (folder / 'native.json').exists() and c['window'] == [0, take_vsyncs(name)]


class Stop(Exception):
    pass


class Packer:
    """The packer in flight: one capture store waiting for its archive."""

    def __init__(self, take: str, cap: Path):
        self.take, self.cap = take, cap
        self.tmp = NATIVE / f'.{take}.packing'
        if self.tmp.exists():
            raise Stop(f'{self.tmp} exists (an interrupted pack): remove it first')
        self.t0 = time.monotonic()
        self.done = False
        self.out = open(LOG / f'{take}.pack.log', 'w')
        self.proc = subprocess.Popen(['nice', '-n', '10', PY, str(HERE / 'fields.py'), 'pack', str(cap), '--out',
                                      str(self.tmp)], stdout=self.out, stderr=subprocess.STDOUT)
        log(f'{take}: packing')

    def finish(self) -> None:
        if self.done:
            return
        self.done = True
        rc = self.proc.wait()
        self.out.close()
        if rc != 0:
            raise Stop(f'{self.take}: pack failed (exit {rc}), see {LOG / (self.take + ".pack.log")}; '
                       f'its capture {self.cap} is kept')
        res = json.loads((LOG / f'{self.take}.pack.log').read_text().strip().splitlines()[-1])
        (self.tmp / 'verify').mkdir()
        for f in VERIFY_FILES:
            shutil.copyfile(self.cap / f, self.tmp / 'verify' / f)
        dest = NATIVE / self.take
        if dest.exists():
            raise Stop(f'{dest} exists')
        self.tmp.rename(dest)
        remove(self.cap)
        record(self.take, pack=dict(res, seconds=round(time.monotonic() - self.t0, 1)), archive=str(dest))
        log(f'{self.take}: packed {res["fields"]} fields, {res["video_bytes"]:,} video bytes, decode verified; '
            f'capture store deleted; {free_gb():.1f} GB free')
        joins_around(self.take)


def join(a: str, b: str) -> dict | None:
    pa, pb = NATIVE / a, NATIVE / b
    if not (pa / 'native.json').exists() or not (pb / 'native.json').exists():
        return None
    out = pb / 'verify' / f'join_from_{short(a)}.json'
    if out.exists():
        return json.loads(out.read_text())
    r = subprocess.run([PY, str(HERE / 'fields.py'), 'join', str(pa), str(pb)], capture_output=True, text=True)
    try:
        res = json.loads(r.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        res = dict(ok=False, reason=f'join exit {r.returncode}: {r.stderr.strip()[-400:]}')
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(res) + '\n')
    log(f'join {short(a)} -> {short(b)}: {"ok" if res.get("ok") else "FAILED " + json.dumps(res)}')
    return res


def joins_around(take: str) -> None:
    names = chain()
    i = names.index(take)
    if i:
        join(names[i - 1], take)
    if i + 1 < len(names):
        join(take, names[i + 1])


def capture(take: str, packer: Packer | None) -> tuple[Path | None, Packer | None]:
    """Capture one whole take; returns its verified capture folder (None: diverged) and the packer still in flight."""
    n = take_vsyncs(take)
    need = (n + 4) * (STORE_PER_FIELD + ARCHIVE_PER_FIELD) / 1e9
    if free_gb() - need < FLOOR_GB and packer:
        log(f'{take}: waiting for {packer.take}\'s packer to free disk ({free_gb():.1f} GB free, {need:.1f} GB needed)')
        packer.finish()
        packer = None
    if free_gb() - need < FLOOR_GB:
        raise Stop(f'{take}: {free_gb():.1f} GB free, {need:.1f} GB needed above the {FLOOR_GB} GB floor')
    cap = CAPTURE / f'{take}_0_{n}'
    if cap.exists():
        raise Stop(f'{cap} exists (an interrupted capture): remove it first')
    log(f'{take}: capturing {n} vsyncs ({n / TICK_HZ / 60:.1f} min of run); {free_gb():.1f} GB free')
    t0 = time.monotonic()
    with open(LOG / f'{take}.capture.log', 'w') as out:
        rc = subprocess.run([PY, str(HERE / 'capture.py'), take, '--from', '0', '--to', str(n)], stdout=out,
                            stderr=subprocess.STDOUT).returncode
    info = cap / 'capture.json'
    if not info.exists():
        if packer:
            packer.finish()
        raise Stop(f'{take}: capture failed (exit {rc}), see {LOG / (take + ".capture.log")}')
    c = json.loads(info.read_text())
    play = c['play']
    rec = dict(take_vsyncs=n, verified_by=c['verified_by'], end_machine_exact=c['end_machine_exact'],
               blocks=c['blocks'], card_reseats=c['card_reseats'], tail=c.get('tail_vsyncs'),
               play=dict(same_play=play['same_play'], summary=play['summary'], ee_cycle=play['ee_cycle'],
                         rows_first_difference=play['rows_first_difference']),
               capture_seconds=c['capture_seconds'], seconds=round(time.monotonic() - t0, 1))
    record(take, capture=rec)
    if not c['verified_by']:
        shutil.copyfile(info, LOG / f'{take}.diverged.capture.json')
        remove(cap)
        log(f'{take}: DIVERGED in play ({json.dumps(play["summary"])}, first row difference '
            f'{json.dumps(play["rows_first_difference"])}): not packed, capture deleted; going on')
        return None, packer
    log(f'{take}: captured in {rec["seconds"]} s, verified by {c["verified_by"]} '
        f'({json.dumps(play["summary"])}, blocks {c["blocks"]})')
    return cap, packer


def run(takes: list[str]) -> int:
    videocfg.require('youtube_video base_run')
    LOG.mkdir(parents=True, exist_ok=True)
    NATIVE.mkdir(parents=True, exist_ok=True)
    names = chain()
    todo = takes or [t for t in names if not whole(NATIVE / t, t)]
    for t in todo:
        if t not in names:
            sys.exit(f'{t} is not a kept take')
    log(f'run: {len(todo)} takes: {" ".join(short(t) for t in todo)}; {free_gb():.1f} GB free')
    packer = None
    try:
        for take in todo:
            dest = NATIVE / take
            if dest.exists():
                if whole(dest, take):
                    log(f'{take}: whole archive exists, skipped')
                    continue
                w = json.loads((dest / 'capture.json').read_text())['window']
                part = NATIVE / '_partial' / f'{take}_{w[0]}_{w[1]}'
                part.parent.mkdir(exist_ok=True)
                if part.exists():
                    raise Stop(f'{part} exists')
                dest.rename(part)
                log(f'{take}: the partial archive (window {w}) moved unchanged to {part}')
            cap, packer = capture(take, packer)
            if cap is None:
                continue
            if packer:
                packer.finish()
            packer = Packer(take, cap)
        if packer:
            packer.finish()
            packer = None
    except Stop as e:
        log(f'STOP: {e}')
        if packer:
            try:
                packer.finish()
            except Stop as e2:
                log(f'STOP: {e2}')
        return 1
    log(f'run: done; {free_gb():.1f} GB free')
    return 0


def folder_bytes(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob('*') if f.is_file())


def clock(seconds: float) -> str:
    s = int(seconds)
    return f'{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}'


def manifest() -> int:
    videocfg.require('youtube_video base_run')
    names = chain()
    rows, at, total_bytes, missing, partial = [], 0, 0, [], []
    for i, t in enumerate(names):
        n = take_vsyncs(t)
        d = NATIVE / t
        row = dict(take=t, folder=t, take_vsyncs=n, seconds=round(n / TICK_HZ, 3),
                   chain_start=clock(at / TICK_HZ), chain_vsync=at)
        if (d / 'native.json').exists():
            c, m = (json.loads((d / f).read_text()) for f in ('capture.json', 'native.json'))
            if not whole(d, t):
                partial.append(t)
                row['window'] = c['window']          # a window of the take, not the whole take
            b = folder_bytes(d)
            total_bytes += b
            row.update(fields=m['fields'], span=m['span'], tail=c.get('tail_vsyncs'), bytes=b,
                       check=c['verified_by'], end_machine_exact=c['end_machine_exact'], blocks=c['blocks'],
                       fields_sha256=m['fields_sha256'])
            if i + 1 < len(names):
                row['join_next'] = join(t, names[i + 1])
        else:
            missing.append(t)
            row['missing'] = True
        rows.append(row)
        at += n
    joins = [r.get('join_next') for r in rows[:-1]]
    doc = dict(format='yt-native-manifest/1', fps='%d/%d' % videocfg.tick_fraction(), tick_hz=TICK_HZ,
               note=f'Whole takes in chain order. Each archive: fields.mkv (the raw {FW}x{FH} fields, x264rgb -qp 0, '
                    'one per vsync from take vsync 1, a tail of 3 vsyncs into the next take), native.json (half '
                    'line per field, vitals, audio marks, the stream SHA-256), audio.wav (+ .marks, the SPU2 tap), '
                    'capture.json (the capture and its check), verify/ (the replay tables, the join from the '
                    'previous take). Derived from the user\'s disc: never committed or published.',
               takes=rows,
               totals=dict(takes=len(names), archived=len(names) - len(missing), missing=missing, partial=partial, vsyncs=at,
                           duration=clock(at / TICK_HZ), seconds=round(at / TICK_HZ, 3), bytes=total_bytes,
                           gib=round(total_bytes / 2 ** 30, 2),
                           checks={k: sum(1 for r in rows if r.get('check') == k)
                                   for k in sorted({r.get('check') for r in rows if r.get('check')})},
                           joins_ok=sum(1 for j in joins if j and j.get('ok')), joins=len(joins)))
    (NATIVE / 'MANIFEST.json').write_text(json.dumps(doc, indent=1) + '\n')
    print(json.dumps(doc['totals']))
    return 0 if not missing and not partial and doc['totals']['joins_ok'] == len(joins) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('run', 'manifest'))
    ap.add_argument('takes', nargs='*')
    a = ap.parse_args()
    return run(a.takes) if a.cmd == 'run' else manifest()


if __name__ == '__main__':
    sys.exit(main())
