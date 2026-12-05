"""Where the EE float tools find their inputs and write their scratch output.

Status: generic (written for this library; not copied from a source repo).

Every path has the same lookup order: an environment variable, then the
project's ``ps2project.toml`` (tools/common/ps2project.py), then a default that
works inside this library checkout. Nothing here reads game data.

    EEFLOAT_VECTORS   the recorded emulator vectors (``*.jsonl``, ``instances.json``;
                      ``blockcheck.json`` sits one folder up)
                      toml: [tool.eefloat] vectors = "..."   (default
                      <paths.references>/ee_float/vectors)
    EEFLOAT_RUNTIME   the folder holding em_ee_float.h / em_vu_host_lanes.h
                      toml: [tool.eefloat] runtime_dir = "src/game"
                      (default: this library's runtime/eefloat)
    EEFLOAT_OUT       scratch output for generated shims
                      toml: <paths.build>/<name>   (default: the system temp dir)
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIBRARY = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / 'common'))
sys.path.insert(0, str(HERE.parent / 'testing'))


def project():
    """The nearest project config, or None when the tools run outside a project."""
    try:
        from ps2project import ConfigError, load
    except ImportError:
        return None
    try:
        return load()
    except ConfigError:
        return None


def _rooted(cfg, value) -> Path:
    p = Path(os.path.expanduser(str(value)))
    return p if p.is_absolute() else cfg.root / p


def vectors_dir() -> Path:
    env = os.environ.get('EEFLOAT_VECTORS')
    if env:
        return Path(env)
    cfg = project()
    if cfg is not None:
        value = cfg.tool('eefloat').get('vectors')
        if value:
            return _rooted(cfg, value)
        if 'references' in cfg.paths:
            return cfg.path('references') / 'ee_float' / 'vectors'
    return Path.cwd() / 'build' / 'startup-reference' / 'ee_float' / 'vectors'


def runtime_dir() -> Path:
    env = os.environ.get('EEFLOAT_RUNTIME')
    if env:
        return Path(env)
    cfg = project()
    if cfg is not None and cfg.tool('eefloat').get('runtime_dir'):
        return _rooted(cfg, cfg.tool('eefloat')['runtime_dir'])
    return LIBRARY / 'runtime' / 'eefloat'


def out_dir(name: str) -> Path:
    env = os.environ.get('EEFLOAT_OUT')
    if env:
        return Path(env) / name
    cfg = project()
    if cfg is not None and 'build' in cfg.paths:
        return cfg.path('build') / name
    return Path(tempfile.gettempdir()) / 'ps2recomp_eefloat' / name
