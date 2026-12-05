"""Project roots for the IOP / disc tools in this folder.

Origin: new for the library. It replaces the `ROOT = Path(__file__).resolve().parents[1]`
        and `DECOMP = ROOT.parent / 'Extermination'` lines (and one absolute home path) the
        Extermination port's tools used to find the two checkouts.
Status: generic

Two names, both read from the project's ``ps2project.toml`` through
``tools/common/ps2project.py`` (lookup: ``PS2PROJECT``, then the cwd and its parents):

``DECOMP``  the decomp checkout: the folder that holds ``ps2project.toml``. The recording
            tools import the emulator-session helpers from ``DECOMP/tools`` and keep the
            recordings under ``DECOMP/build``.
``PORT``    the native port's checkout: ``[tool.iop] port_root`` (absolute, or relative to
            the config's folder). The exporters write the port's local, ignored
            ``assets/`` there; the replay tables are merged under ``PORT/build``.

Importing this module with no config in reach fails with ConfigError naming what is
missing: nothing falls back to another game's paths or to the library's own folders.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _cand in (_HERE.parent / "common", _HERE / "common", _HERE):
    if (_cand / "ps2project.py").is_file() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))
        break
import ps2project  # noqa: E402

_CFG = ps2project.load()
DECOMP: Path = _CFG.root
_port = _CFG.require("tool.iop.port_root")
_port_path = Path(os.path.expanduser(str(_port)))
PORT: Path = _port_path if _port_path.is_absolute() else (_CFG.root / _port_path).resolve()
