"""Shim: the one copy of this module is tools/iop/record_drive_replay_guided.py in the library layout.

Origin: none (library glue); the real file carries the Origin of the source it came from.
Status: generic

The same module is needed from two tool folders. To keep a single copy, this file
loads the canonical one and stands in for it, both for `import record_drive_replay_guided` and when run
as a script. If you copy this folder into a project without the canonical folder,
copy that folder too (tools/new_project.py does).
"""
import importlib.util
import runpy
import sys
from pathlib import Path

_CANON = (Path(__file__).resolve().parent / "../../iop/record_drive_replay_guided.py").resolve()
if not _CANON.is_file():
    raise ImportError(
        f"{Path(__file__).name} is a shim for {_CANON}, which is missing: "
        "copy that tool folder next to this one"
    )
_dir = str(_CANON.parent)
if _dir not in sys.path:
    sys.path.insert(1, _dir)  # the canonical module's own sibling imports

if __name__ == "__main__":
    sys.argv[0] = str(_CANON)
    runpy.run_path(str(_CANON), run_name="__main__")
else:
    _spec = importlib.util.spec_from_file_location(__name__, _CANON)
    _module = importlib.util.module_from_spec(_spec)
    sys.modules[__name__] = _module
    _spec.loader.exec_module(_module)
