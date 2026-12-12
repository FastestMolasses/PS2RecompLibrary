#!/usr/bin/env python3
# Origin: <port>/tools/assetbuild/check_exporter_pins.py @ 61ae64aa
# Origin: <port>/tools/assetbuild/compare_native.py @ 61ae64aa
# Origin: <port>/tools/assetbuild/trace_step.py @ 61ae64aa
# Status: needs-config (untested on a second game; the three native-proof tools below share it)
# Adapt: [tool.build_asset_recipe] out (the recipe); [tool.asset_freshness] step_cwds, retarget (what a step's "cwd" names, as for asset_freshness.py)
"""The recipe and the steps' folders, as the native-proof tools (check_exporter_pins.py,
compare_native.py, trace_step.py) read them.

The recipe is the generated step list build_asset_recipe.py writes (steps: name, cwd, cmd,
outputs). A step's `cwd` names a repository: "port" is the project root, other names are
looked up in [tool.asset_freshness] step_cwds (e.g. decomp = "../my-decomp").  `retarget`
lists path prefixes that a step of ANOTHER repository uses to name this checkout (for example
"../my-port/"): they are replaced by this checkout's root, so a worktree runs the step against
its own assets/ and never writes through to the main checkout.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'common'))
import ps2project  # noqa: E402

CFG = ps2project.load()
ROOT = CFG.root.resolve()


def under(rel: str) -> Path:
    p = Path(os.path.expanduser(str(rel)))
    return (p if p.is_absolute() else ROOT / p).resolve()


_FRESH = CFG.tool('asset_freshness')
RECIPE = under(CFG.tool('build_asset_recipe').get('out', 'tools/asset_recipe.json'))
STEP_CWDS = {k: under(v) for k, v in {'port': '.', **_FRESH.get('step_cwds', {})}.items()}
RETARGET = list(_FRESH.get('retarget', []))


def steps() -> dict:
    """{name: step} in run order."""
    return {s['name']: s for s in json.loads(RECIPE.read_text(encoding='utf-8'))['steps']}


def cwd_of(step: dict) -> Path:
    return STEP_CWDS.get(step.get('cwd', 'port'), ROOT)


def command(step: dict) -> list[str]:
    """The step's argv with this checkout's root substituted for the retarget prefixes (a step of
    another repository only)."""
    cmd = list(step['cmd'])
    if cwd_of(step) != ROOT:
        for prefix in RETARGET:
            cmd = [c.replace(prefix, str(ROOT) + '/') for c in cmd]
    return cmd
