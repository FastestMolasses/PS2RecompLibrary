#!/usr/bin/env python3
"""Origin: extermination-port/tools/export_level_module_pack.py @ 61ae64aa
Status: reference
Adapt:  a thin wrapper: the area list is Extermination's route. Needs level_asset_audit.py
        (tools/assets/pipeline/ in this library) on the import path for private_assets().
Library changes: ROOT comes from tools/iop/_roots.py; the serializer is called next to this file
        instead of at <port>/tools/.

Export complete module delivery for every recorded level-2..15 area.

The existing descriptor-driven exporter remains the serializer. This opt-in
pack lives separately from the installed first-level pack. No live selector
changes, capture bytes or original data are embedded in this tool.

A developer asset: the game never opens it (it reads the single module-loader pack), so the
recipe and the app's first-launch build do not make it. It is written to build/levels/ for the
level-pack reference test, which makes it when missing.
"""
import argparse
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _roots import DECOMP, PORT as ROOT  # PS2RecompLibrary: roots from ps2project.toml

import export_module_loader as M
from level_asset_audit import private_assets

# Union of the route recordings in LEVEL_READINESS, plus the AREA11 start.
# A reload of the same area/sub uses the same complete disc delivery.
# The second half's areas follow (docs/SECOND_HALF_AREAS.md): no recording yet.
AREAS = ((0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1), (2, 2), (3, 0), (4, 0),
         (6, 0), (6, 1), (11, 0), (13, 0), (15, 0), (15, 1), (19, 0),
         (19, 1), (22, 0), (8, 0), (8, 2), (8, 3), (7, 0), (7, 2), (7, 3),
         (14, 0), (16, 0), (16, 1), (17, 0), (18, 0), (20, 0), (21, 0), (0, 2))
DEFAULT = ROOT / 'build/levels/modules.emml'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=DEFAULT)
    parser.add_argument('--iso', type=Path, default=M.DECOMP/'Extermination-rebuilt.iso')
    args = parser.parse_args()
    out = args.out.absolute()
    if out.is_relative_to(ROOT/'assets'):
        private_assets(ROOT)
    if not any(out.is_relative_to(ROOT/p) for p in ('assets', 'build')):
        parser.error('--out must be in this worktree assets/ or build/')
    if out.is_symlink() or any(p.is_symlink() for p in out.parents):
        parser.error('symlink output path')
    subprocess.run([sys.executable, str(Path(__file__).resolve().parent/'export_module_loader.py'),
                    '--iso', str(args.iso), '--areas',
                    ','.join(f'{a}:{s}' for a, s in AREAS), '--out', str(out)],
                   cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
