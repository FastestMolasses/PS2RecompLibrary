#!/usr/bin/env python3
# Origin: extermination-port/tools/compare_card_image.py @ aaa50ba1
# Status: needs-config
# Adapt: the save block's size and base address (--block-size / --block-base, or [tool.compare_card_image]
#        in ps2project.toml); the card reader itself has no game knowledge. Parameterized for the library and
#        NOT run after the change (py_compile only); untested on a second game.
"""A save the port wrote against the original's, byte for byte.

Reads a raw 8 MB PS2 card image (528-byte pages, 512 of data; a fork session's
Mcd001.ps2, as tools/record_original_play.py keeps it) and compares its files
with a port host card folder (em_memcard's slot directory). For a file whose
size is the game's save block (--block-size, or [tool.compare_card_image]
block_size in ps2project.toml) the bytes that differ are listed by their
address in the game's memory (--block-base / block_base); every other file by
its offset.

Usage (native arm64 macOS):
  python3 compare_card_image.py <card.ps2> <slot dir> [--block-size N --block-base ADDR]

Both inputs hold disc-derived bytes (the icon, the game's state): they stay
under ignored build/ folders.
"""
import struct
import sys
from pathlib import Path

PAGE, RAW = 512, 528


def block_params(argv):
    """(arguments, block size, block base): the game's save block, from the
    command line, else from ps2project.toml's [tool.compare_card_image]
    (block_size, block_base), else (0, 0): every difference by file offset.
    (Extermination example: block_size 0x640, block_base 0x00810700.)"""
    size = base = None
    rest = []
    it = iter(argv)
    for a in it:
        if a == '--block-size':
            size = int(next(it), 0)
        elif a == '--block-base':
            base = int(next(it), 0)
        else:
            rest.append(a)
    if size is None or base is None:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'common'))
            import ps2project
            table = ps2project.load().tool('compare_card_image')
        except Exception:      # no project config: offsets only
            table = {}
        size = table.get('block_size', 0) if size is None else size
        base = table.get('block_base', 0) if base is None else base
    return rest, size, base


class Card:
    def __init__(self, path):
        raw = Path(path).read_bytes()
        self.data = b''.join(raw[i:i + PAGE] for i in range(0, len(raw), RAW))
        head = self.data
        if not head.startswith(b'Sony PS2 Memory Card Format'):
            raise SystemExit(f'{path}: not a formatted PS2 card image')
        self.cluster_size = PAGE * struct.unpack_from('<H', head, 42)[0]
        self.alloc, = struct.unpack_from('<I', head, 52)
        self.root, = struct.unpack_from('<I', head, 60)
        self.ifc, = struct.unpack_from('<I', head, 0x50)

    def cluster(self, n):
        return self.data[n * self.cluster_size:(n + 1) * self.cluster_size]

    def fat(self, n):
        per = self.cluster_size // 4
        fat_cluster = struct.unpack_from('<I', self.cluster(self.ifc), 4 * (n // per))[0]
        return struct.unpack_from('<I', self.cluster(fat_cluster), 4 * (n % per))[0]

    def chain(self, first):
        n = first
        while True:
            yield self.cluster(self.alloc + n)
            entry = self.fat(n)
            if entry == 0xFFFFFFFF or not entry & 0x80000000:
                return
            n = entry & 0x7FFFFFFF

    def read(self, first, size):
        return b''.join(self.chain(first))[:size]

    def entries(self, first, count):
        table = b''.join(self.chain(first))
        for i in range(count):
            e = table[i * 512:(i + 1) * 512]
            mode, length = struct.unpack_from('<HxxI', e, 0)
            cluster, = struct.unpack_from('<I', e, 0x10)
            name = e[0x40:0x60].split(b'\0')[0].decode('ascii', 'replace')
            if mode & 0x8000 and name not in ('.', '..'):
                yield name, mode, length, cluster

    def files(self):
        out = {}
        root_size = struct.unpack_from('<I', self.read(self.root, 512), 4)[0]
        for name, mode, length, cluster in self.entries(self.root, root_size):
            if mode & 0x20:
                for sub, m, n, c in self.entries(cluster, length):
                    out[f'{name}/{sub}'] = None if m & 0x20 else self.read(c, n)
            else:
                out[name] = self.read(cluster, length)
        return out


def main():
    args, block, base = block_params(sys.argv[1:])
    if len(args) != 2:
        raise SystemExit(__doc__)
    want = Card(args[0]).files()
    root = Path(args[1])
    got = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}
    print(f'{len(want)} files on the card, {len(got)} in the folder')
    same = True
    for name in sorted(set(want) | set(got)):
        a, b = want.get(name), got.get(name)
        if a == b:
            print(f'  {name}: {len(a)} bytes, equal')
            continue
        same = False
        if a is None or b is None:
            print(f'  {name}: only on the {"card" if b is None else "host"}')
            continue
        diff = [i for i in range(min(len(a), len(b))) if a[i] != b[i]]
        print(f'  {name}: {len(a)} / {len(b)} bytes, {len(diff)} differ')
        at = base if block and len(a) == block == len(b) else 0
        for i in diff[:64]:
            print(f'    {at + i:#010x}: original {a[i]:02x} port {b[i]:02x}')
    return 0 if same else 1


if __name__ == '__main__':
    sys.exit(main())
