# Origin: new glue written for this library (replaces the per-module ROOT / OUTPUT_ROOT /
#         RESIZABLE / safe_output constants of <decomp>/tools/repack/{archive,iso}.py @ 61be81f3)
# Status: generic
# Adapt: add a [tool.repack] table to ps2project.toml (keys below); with no config the
#        package still runs, rooted at the folder that contains tools/, with nothing resizable.
"""Project settings shared by every module of the repack package.

Every game-specific name the generic modules need comes from the project
config (``ps2project.toml``, read through ``tools/common/ps2project.py``):

    [tool.repack]
    output_root        = "build/repack"          # every generated file must stay below it
    schema_prefix      = "mygame"                # manifests are tagged "<prefix>-iso-v1", ...
    resizable_files    = ["DATA/DATA.DAT", "DATA/INDEX.IDX"]   # ISO files that may change size
    stream_files       = ["STREAM/MUSIC.DAT"]    # may resize only through a verified bundle
    udf_verbatim_files = ["DUMMY.BIN"]           # oversized dummy files kept byte-for-byte

    [tool.repack.classes]                        # inventory labels; first match wins
    rebuilt-source = ["SLUS_123.45", "OVERLAY/*"]
    known-archive  = ["DATA/*"]
    stream         = ["MOVIE/*", "STREAM/*"]

    [tool.repack.texture_presets]                # named TEX0 lists for textures.py
    title = ["0x2005F00621322A00"]               # (example shape; values are per game)

Tests (and one-off scripts) may change the module-level sets directly
(``_project.RESIZABLE.add("DATA/DATA.DAT")``); the other modules read them at call
time, never at import.
"""
from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path
import sys

_HERE = Path(__file__).resolve()
_TOOLS = _HERE.parents[1]
# Sibling tool folders used by the format modules (swizzle tables, ADPCM decoder).
for _extra in (_TOOLS / "common", _TOOLS / "assets"):
    if _extra.is_dir() and str(_extra) not in sys.path:
        sys.path.insert(0, str(_extra))

try:
    import ps2project as _ps2project
    _cfg = _ps2project.load()
    ROOT = _cfg.root.resolve()
    _tool = _cfg.tool("repack")
    BOOT_ELF_NAME = _cfg.target.get("boot_elf_name", "")
    SERIAL = _cfg.target.get("serial", "")
except Exception:                      # no config: run rooted at the folder holding tools/
    ROOT = _HERE.parents[2]
    _tool = {}
    BOOT_ELF_NAME = ""
    SERIAL = ""

OUTPUT_ROOT = ROOT / _tool.get("output_root", "build/repack")
SCHEMA_PREFIX = _tool.get("schema_prefix", "ps2")
RESIZABLE: set[str] = set(_tool.get("resizable_files", ()))
STREAM_FILES: set[str] = set(_tool.get("stream_files", ()))
UDF_VERBATIM: set[str] = {name.casefold() for name in _tool.get("udf_verbatim_files", ())}
CLASSES: dict[str, list[str]] = {k: list(v) for k, v in _tool.get("classes", {}).items()}
TEXTURE_PRESETS: dict[str, list[int]] = {
    name: [int(v, 0) if isinstance(v, str) else int(v) for v in values]
    for name, values in _tool.get("texture_presets", {}).items()}


class ArchiveError(ValueError):
    """Invalid archive, unsafe destination, or unsupported structural edit."""


def schema(name: str) -> str:
    """Manifest schema tag, e.g. schema("iso-v1") -> "<prefix>-iso-v1"."""
    return f"{SCHEMA_PREFIX}-{name}"


def classify(path: str) -> str:
    """Inventory label of one disc path (configured globs; first match wins)."""
    for label, patterns in CLASSES.items():
        if any(fnmatchcase(path, pattern) for pattern in patterns):
            return label
    if path in RESIZABLE:
        return "known-archive"
    if path in STREAM_FILES:
        return "stream"
    return "opaque"


def safe_output(path: Path) -> Path:
    """Resolve a generated output; it must be a child of the output root.

    Disc-derived material is only ever written below one ignored folder, so a
    mistyped destination can neither overwrite an input nor land in a tracked
    directory.
    """
    resolved = Path(path).resolve()
    root = OUTPUT_ROOT.resolve()
    if not root.is_relative_to(ROOT.resolve()) or not resolved.is_relative_to(root):
        raise ArchiveError(f"generated output must stay under {OUTPUT_ROOT}")
    if resolved == root:
        raise ArchiveError(f"choose a child of {OUTPUT_ROOT} as the output")
    return resolved
