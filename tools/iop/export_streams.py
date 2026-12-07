#!/usr/bin/env python3
"""Origin: extermination-port/tools/export_streams.py @ 6f123884
Status: reference
Adapt:  the technique is general (walk the code's own cue tables, export only the sectors the
        game can ask for, keep the original sector numbers so the reader is addressed as the
        original addresses the disc); every table address, row count, cue number, file name
        and the pinned ELF hash is Extermination's. Needs the port's export_spawn_table.py
        (not in the library) for the spawn-music walk.
Library changes: the two default roots come from tools/iop/_roots.py (ps2project.toml) instead of
        this file's location; nothing else changed. No disc data is embedded: the cue lists are
        cue numbers with our own provenance notes.

Export AREA11, AREA01, AREA00, AREA02, AREA04, AREA22, AREA06, AREA13 and the later areas' stream sectors from the user's own disc.

The port's IOP stream backend (src/game/em_iop_stream.c, docs/IOP_STREAM.md)
reads music and voice sectors by disc sector number, exactly as the lanes
(em_stream_lanes_original) ask for them through 00112610.  This tool writes
those sectors, and the original tables the lanes and the backend read, into
one local file:

  assets/streams/streams.emst   the EMST container (layout below)
  assets/streams/streams.json   a report: cue provenance, extents, sha256s

Sources (all supplied by the user; nothing here is ever committed):
  --iso    the user's disc image; the start sectors of \\STREAM\\MUSIC.DAT and
           \\STREAM\\VOICE.DAT come from its ISO9660 directory (default: the
           decomp's locally rebuilt image, like the other exporters)
  --music / --voice   the two files extracted from the user's disc instead;
           then --music-lsn / --voice-lsn must give their directory start
           sectors (read them from the disc's directory; they are not guessed)
  --elf    the pinned boot ELF (sha256 checked): the clip rows D_0025DD30
           (68 music rows) and D_0025E170 (179 voice rows), the two search
           names D_0026EBB0 / D_0026EBD0 that sub_O_STREAM_MUSIC_DAT_1 looks
           up, and the area/line stream table D_0026EC60

Which cues are exported (the first level's):
  music: every D_0026EC60 row of area 11 (the opening's line 0x66, the Roger
         encounter's trigger 0 and trigger 25), cue 25 (AREA11's 001FAE70
         selection, captured at D_00282178[0] in every AREA11 image), cue 0x18
         (001FAE70's override cue), cue 0x1B (the game over's 001FA790) and
         cue 13 (playing right after the AREA11 exit, captured)
  voice: 143..151 (the director's and Roger's lines) and 1 (line 0x13, Roger's
         talk after the encounter, script 0x828810: its area-11 message
         record's voice word, which 001FD580 pushes; the BRANCH capture
         br_14_roger_talk plays it, decomp docs/CAPTURES_C10.md "BRANCH")
A read of any other sector faults in the backend (fail-stop): nothing outside
these cues is substituted.

AREA01 adds every cue its D_0026EC60 rows name, the spawn selections 13/22
and script 0x826BA0's cue 20, and each voice in its original message-record
table D_00264DD0[2]. The message table extent is derived from the original
pointer tables exactly as export_message_data.py does. No captured runtime
values or replacement audio are exported.

AREA00 (since 2026-10-19) adds its D_0026EC60 rows (area 0) and each voice of
its message-record table D_00264DD0[1], derived the same way (the fork's
AREA00 recordings read voices 19..28 at the arrival, 30 at door [51] and
31 / 32 at the cage terminal). A record whose voice row is empty (cue 0: no
sectors) has nothing to export.

AREA02 and AREA04 (since 2026-10-29: the AREA02 route through door [25]
into AREA04's arrival) add their D_0026EC60 rows (area 2 has none, area 4
five) and each voice of their message-record tables D_00264DD0[3] and [5],
derived the same way.

AREA22 and AREA06 (2026-10-30, lane C1: the middle of the route to the
first boss) add their D_0026EC60 rows (none) and each voice of AREA06's
message-record table D_00264DD0[7] (AREA22's D_00264DD0[0x17] is 0); AREA01, AREA04, AREA06 and
AREA22 add the music cue of every spawn record (word +0x1C bits 8..14,
which 001B0250 copies into D_008106C8 and 001FAE70 plays).

The later areas (AREA13, AREA15, AREA03, AREA19, AREA08, AREA07 and, since
lane P14c 2026-11-16, AREA14: the constructed start k01's arrival; its
first run faulted at 00112610, code 8) add the same three kinds: their
D_0026EC60 rows, their spawn records' music and their message-record
tables (AREA14's D_00264DD0[0x0F]); lane PORT-LIVE2 2026-11-17 adds AREA17 (D_00264DD0[0x12]; the
first run from the guided card g46 faulted at 00112610, code 8) and lane PORT-LIVE-A16 AREA16
(D_00264DD0[0x11], both subs' spawn music)), lane PORT-LIVE-A2021 AREA20 and AREA21
(D_00264DD0[0x15] / [0x16], their spawn music); lane PORT-A18A14 AREA18 (its spawn music only:
D_00264DD0[0x13] is 0 and no D_0026EC60 row names area 0x12).

EMST layout (little endian):
  0x00  'EMST', u32 version 1
  0x08  u32 music_lsn, u32 voice_lsn, u32 music_sectors, u32 voice_sectors
  0x18  u32 music_rows (68), u32 voice_rows (179), u32 extent_count, u32 0
  0x28  char search[2][32]  D_0026EBB0, D_0026EBD0 (the ELF strings)
  0x68  char path[2][32]    the two directory paths as the disc names them
  0xA8  rows: (music_rows + voice_rows) x 16 bytes, the ELF rows verbatim
        extents: extent_count x {u32 lsn, u32 sectors, u32 offset, u32 file}
        sector data (offset is from the start of the file)
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _roots import DECOMP, PORT as ROOT  # PS2RecompLibrary: roots from ps2project.toml

ELF_SHA256 = 'ee052236783e7d3e865754d3ff9fee71290addeb7d146c86caa7ff2724d1e17a'
SECTOR = 2048
MUSIC_ROWS, VOICE_ROWS = 68, 179
MUSIC_TABLE, VOICE_TABLE = 0x25DD30, 0x25E170
SEARCH_NAMES = (0x26EBB0, 0x26EBD0)
STREAM_TABLE = 0x26EC60
AREAS = (11, 1, 0, 2, 4, 0x16, 6, 0x0D, 0x0F, 3, 0x13, 8, 7, 0x0E, 0x11, 0x10, 0x14, 0x15, 0x12)
# D_00264DD0 indices of the exported areas' message-record tables.
# AREA22 has none: D_00264DD0[0x17] is 0 (export_area22_tables.py).
MESSAGE_TABLES = {2: 'AREA01', 1: 'AREA00', 3: 'AREA02', 5: 'AREA04', 7: 'AREA06', 14: 'AREA13', 0x10: 'AREA15', 4: 'AREA03',
                  0x14: 'AREA19', 9: 'AREA08', 8: 'AREA07', 0x0F: 'AREA14', 0x12: 'AREA17', 0x11: 'AREA16',
                  0x15: 'AREA20', 0x16: 'AREA21'}
# The spawn records 001B0250 copies into D_008106C8 (D_0024D650[area][room]
# + entry * 0x30, word +0x1C): 001FAE70's music cue is its bits 8..14. The
# middle of the route to the first boss (AREA01's upper-floor entries, AREA04,
# AREA06, AREA22) plays these at the area loads.
SPAWN_TABLE, SPAWN_RECORD, SPAWN_AREAS = 0x24D650, 0x30, (1, 4, 6, 0x0D, 0x0F, 3, 0x13, 0x16, 8, 7, 0x0E, 0x11, 0x10,
                                                  0x14, 0x15, 0x12)
# Cues named by original code paths (see the module docstring).
MUSIC_EXTRA = {25: '001FAE70 AREA11 selection (captured D_00282178[0] = 25)',
               0x18: '001FAE70 override cue (D_008104E4 == 1)',
               0x1B: 'game over 001FA790(0, 0x1B)',
               13: 'AREA01 sub-0 spawn selection (also captured at the AREA11 exit)',
               22: 'AREA01 sub-1 spawn selection (spawn music word 0x9600)',
               20: 'AREA01 overlay 00826BA0, script 0082BAD0 completion: 001FB0B0(20)',
               0x13: 'AREA02 overlay 0x823980 (switch [31]), script 0x826780 completion: 001FA790(0, 0x13)',
               0xF: 'AREA04 overlay 0x823B90 (the director [1]), after the arrival script 0x8275A0: 001FB0B0(0xF)',
               9: 'AREA07 overlay 0x823C20, AREA08 0x824870, the second terminal: 001FB0B0(9)',
               0x11: 'AREA08 overlay 0x824460, script 0x825AA0 op09: 001FA790(0, 0x11)',
               0x12: 'AREA13 overlay 0x824520 ([44] step 3), +5 3: 001FA790(0, 0x12)',
               0xB: 'AREA17 overlay 0x823BA0 ([30]): 001FB0B0(0xB) at the arrival script 0x826A20\'s end or its skip',
               0x15: 'AREA06 overlay 0x825E20 (sub 1 entry 3, out of AREA16: g67), after its script 0x8276C0: '
                     '001FB0B0(0x15)',
               0xC: 'AREA21 overlay 0x826310 ([43] / [44], +3 0), at the end of script 0x82B5E0: 001FB0B0(0xC) '
                    '(g77: the Origin fight\'s start)'}
VOICE_CUES = {c: 'director / Roger voiced lines (docs/STREAM_LANES.md item 6)'
              for c in range(143, 152)}
VOICE_CUES[1] = ('line 0x13: Roger\'s talk after the encounter (script 0x828810, BRANCH br_14); '
                 'its area-11 message record\'s voice word (docs/MESSAGE_SERVICE.md)')
PATHS = ('/STREAM/MUSIC.DAT', '/STREAM/VOICE.DAT')
HEADER = 0xA8


class Elf:
    def __init__(self, path: Path):
        self.data = path.read_bytes()
        digest = hashlib.sha256(self.data).hexdigest()
        if digest != ELF_SHA256:
            raise ValueError(f'{path}: sha256 {digest} is not the pinned SCUS-97112 boot ELF')

    def read(self, vram: int, size: int) -> bytes:
        offset = vram - 0x100000 + 0x300
        if offset < 0 or offset + size > len(self.data):
            raise ValueError(f'vram {vram:#x} outside the boot ELF')
        return self.data[offset:offset + size]


def iso_entry(iso: Path, name: str) -> tuple[int, int, str]:
    """(start sector, size, directory path) of one ISO9660 file, read-only."""
    with iso.open('rb') as file:
        file.seek(16 * SECTOR)
        pvd = file.read(SECTOR)
        if pvd[:7] != b'\x01CD001\x01':
            raise ValueError(f'{iso}: missing ISO9660 primary volume descriptor')
        record = pvd[156:]
        extent, length = struct.unpack_from('<I', record, 2)[0], struct.unpack_from('<I', record, 10)[0]
        path = ''
        for component in name.strip('/').split('/'):
            file.seek(extent * SECTOR)
            directory = file.read(length)
            pos, found = 0, None
            while pos < len(directory):
                size = directory[pos]
                if not size:
                    pos = (pos // SECTOR + 1) * SECTOR
                    continue
                item = directory[pos:pos + size]
                ident = item[33:33 + item[32]].decode('ascii')
                if ident.split(';')[0] == component:
                    found = (item, ident)
                    break
                pos += size
            if found is None:
                raise ValueError(f'{component} not found in {iso}')
            item, ident = found
            path += '\\' + ident
            extent, length = struct.unpack_from('<I', item, 2)[0], struct.unpack_from('<I', item, 10)[0]
        return extent, length, path


def iso_read(iso: Path, sector: int, size: int) -> bytes:
    with iso.open('rb') as file:
        file.seek(sector * SECTOR)
        data = file.read(size)
    if len(data) != size:
        raise ValueError(f'{iso}: truncated file extent at sector {sector}')
    return data


def cue_list(elf: Elf):
    music = {}
    for index in range(512):
        area, _zero, trigger, cue = struct.unpack('<4i', elf.read(STREAM_TABLE + 16 * index, 16))
        if area == -1:
            break
        if area in AREAS:
            music.setdefault(cue, f'D_0026EC60 row {index}: area {area}, trigger {trigger:#x}')
    else:
        raise ValueError('D_0026EC60 has no terminator')
    for cue, why in MUSIC_EXTRA.items():
        music.setdefault(cue, why)
    import export_spawn_table as spawn
    areas, _ranges = spawn.walk(elf.read)
    starts = sorted({e for _t, rooms in areas.values() for e in rooms})
    floor = min(t for t, _r in areas.values())
    for area in SPAWN_AREAS:
        for room, entries in enumerate(areas[area][1]):
            later = [a for a in starts if a > entries]
            end = later[0] if later else min(floor, SPAWN_TABLE)
            for entry in range((end - entries) // SPAWN_RECORD):
                word = struct.unpack('<I', elf.read(entries + SPAWN_RECORD * entry + 0x1C, 4))[0]
                cue = (word >> 8) & 0x7F
                if cue:
                    music.setdefault(cue, f'spawn record area {area:#x} room {room} entry {entry}: '
                                          f'word +0x1C {word:#x} (001B0250 -> D_008106C8; 001FAE70)')
    voice = dict(VOICE_CUES)
    pointers = struct.unpack('<24I', elf.read(0x264DD0, 24 * 4))
    starts = {p for p in pointers if p}
    starts.update(struct.unpack('<2I', elf.read(0x275848, 8)))
    starts.update(struct.unpack('<23I', elf.read(0x264E40, 23 * 4)))
    for table, area in MESSAGE_TABLES.items():
        begin = pointers[table]
        end = min(p for p in starts if p > begin)
        if not begin or (end - begin) % 8:
            raise ValueError(f'{area} message table is not whole eight-byte records')
        for offset in range(0, end - begin, 8):
            cue = struct.unpack_from('<h', elf.read(begin + offset, 8), 2)[0]
            if cue == -1:
                continue
            if cue == 0 and struct.unpack('<4i', elf.read(VOICE_TABLE, 16)) == (0, 0, 0, 0):
                continue    # voice row 0 is empty: no sectors
            if not 0 < cue < VOICE_ROWS:
                raise ValueError(f'{area} message record {offset // 8}: invalid voice cue {cue}')
            voice.setdefault(cue, f'{area} message record {offset // 8} at {begin + offset:#x}: '
                                 '001FD580/001FD6A0 voice halfword +2')
    return dict(sorted(music.items())), dict(sorted(voice.items()))


def extents_for(rows, cues, file_index, file_sectors):
    spans = []
    for cue in cues:
        sector, start, size, _loop = rows[cue]
        if cue == 0 or size <= 0 or start != sector * SECTOR:
            raise ValueError(f'unsupported row for cue {cue} in file {file_index}')
        count = (size + SECTOR - 1) // SECTOR
        if sector + count > file_sectors:
            raise ValueError(f'cue {cue} runs past the end of file {file_index}')
        spans.append([sector, sector + count])
    spans.sort()
    merged = []
    for lo, hi in spans:
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return merged


def export(args) -> dict:
    decomp = args.decomp_root.resolve()
    elf = Elf(args.elf or decomp / 'config/SCUS_971.12')
    rows_raw = elf.read(MUSIC_TABLE, 16 * MUSIC_ROWS) + elf.read(VOICE_TABLE, 16 * VOICE_ROWS)
    music_rows = [struct.unpack_from('<4i', rows_raw, 16 * i) for i in range(MUSIC_ROWS)]
    voice_rows = [struct.unpack_from('<4i', rows_raw, 16 * (MUSIC_ROWS + i)) for i in range(VOICE_ROWS)]
    search = [elf.read(a, 32).split(b'\0')[0] for a in SEARCH_NAMES]
    for name in search:
        if not name.startswith(b'\\') or len(name) >= 32:
            raise ValueError(f'unexpected search name {name!r}')

    sources = []
    if args.music or args.voice:
        if not (args.music and args.voice and args.music_lsn is not None and args.voice_lsn is not None):
            raise ValueError('--music/--voice need both files and --music-lsn/--voice-lsn')
        for path, lsn, disc_path in ((args.music, args.music_lsn, PATHS[0]), (args.voice, args.voice_lsn, PATHS[1])):
            size = path.stat().st_size
            sources.append(dict(lsn=lsn, size=size, path=disc_path.replace('/', '\\') + ';1',
                                read=lambda s, n, p=path: p.read_bytes()[s * SECTOR:s * SECTOR + n]))
    else:
        iso = (args.iso or decomp / 'Extermination-rebuilt.iso').resolve()
        for disc_path in PATHS:
            lsn, size, path = iso_entry(iso, disc_path)
            sources.append(dict(lsn=lsn, size=size, path=path,
                                read=lambda s, n, base=lsn: iso_read(iso, base + s, n)))
    for source in sources:
        if source['size'] % SECTOR:
            raise ValueError(f"{source['path']}: size {source['size']} is not whole sectors")
    for source, name in zip(sources, search):
        if source['path'].encode() != name:
            raise ValueError(f"directory path {source['path']} does not match the ELF name {name!r}")

    music_cues, voice_cues = cue_list(elf)
    extents = []
    for file_index, (rows, cues) in enumerate(((music_rows, music_cues), (voice_rows, voice_cues))):
        for lo, hi in extents_for(rows, cues, file_index, sources[file_index]['size'] // SECTOR):
            extents.append((file_index, lo, hi))

    table_end = HEADER + len(rows_raw) + 16 * len(extents)
    blobs, records, offset, report_extents = [], [], table_end, []
    for file_index, lo, hi in extents:
        data = sources[file_index]['read'](lo, (hi - lo) * SECTOR)
        if len(data) != (hi - lo) * SECTOR:
            raise ValueError('short read from the stream source')
        lsn = sources[file_index]['lsn'] + lo
        records.append(struct.pack('<4I', lsn, hi - lo, offset, file_index))
        report_extents.append(dict(file=file_index, lsn=lsn, sectors=hi - lo, offset=offset,
                                   sha256=hashlib.sha256(data).hexdigest()))
        blobs.append(data)
        offset += len(data)

    header = struct.pack('<4sI4I4I', b'EMST', 1,
                         sources[0]['lsn'], sources[1]['lsn'],
                         sources[0]['size'] // SECTOR, sources[1]['size'] // SECTOR,
                         MUSIC_ROWS, VOICE_ROWS, len(extents), 0)
    header += b''.join(name.ljust(32, b'\0') for name in search)
    header += b''.join(s['path'].encode().ljust(32, b'\0') for s in sources)
    assert len(header) == HEADER
    blob = header + rows_raw + b''.join(records) + b''.join(blobs)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / 'streams.emst').write_bytes(blob)
    report = dict(format='EMST 1', music_lsn=sources[0]['lsn'], voice_lsn=sources[1]['lsn'],
                  paths=[s['path'] for s in sources], search=[n.decode() for n in search],
                  music_cues={str(k): v for k, v in music_cues.items()},
                  voice_cues={str(k): v for k, v in voice_cues.items()},
                  extents=report_extents, bytes=len(blob),
                  sha256=hashlib.sha256(blob).hexdigest())
    (args.out / 'streams.json').write_text(json.dumps(report, indent=2) + '\n')
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--decomp-root', type=Path, default=DECOMP)
    p.add_argument('--iso', type=Path)
    p.add_argument('--music', type=Path)
    p.add_argument('--voice', type=Path)
    p.add_argument('--music-lsn', type=int)
    p.add_argument('--voice-lsn', type=int)
    p.add_argument('--elf', type=Path)
    p.add_argument('--out', type=Path, default=ROOT / 'assets/streams')
    args = p.parse_args()
    try:
        report = export(args)
    except (OSError, ValueError, struct.error) as error:
        p.exit(1, f'error: {error}\n')
    print(f"streams: {len(report['extents'])} extents, {report['bytes']:,} bytes, "
          f"music LSN {report['music_lsn']}, voice LSN {report['voice_lsn']} -> {args.out}/streams.emst")


if __name__ == '__main__':
    main()
