"""Overlay settings shared by the tools in this folder ([overlays] in ps2project.toml).

Origin: new for the library (replaces the arena/gp/name constants each Extermination
        overlay tool hard-coded).
Status: generic

Keys ([overlays]):
  arena_base        address every overlay module loads at (required)
  arena_end         loose upper bound of overlay addresses (default arena_base + 1 MiB);
                    a func_<addr> symbol outside [arena_base, arena_end] is treated as
                    a boot-ELF address and defined absolutely
  names             module names in disc order (default: stems of extract_dir/file_glob)
  disc_dir          folder on the disc ("OVERLAY")
  file_glob         module file pattern inside it ("*.BIN")
  extract_dir       where the user's own modules are extracted ("extract/<disc_dir>")
  default_cflags    compiler flags for overlay C ("-O4,p -sdatathreshold 4")
  header_size       container header size (0x40 for MWo3; informational, the MWo3
                    readers in these tools hard-code the layout)
  [overlays.extra_abs_symbols]   name -> address of boot-ELF runtime helpers the
                    compiler calls by name (Extermination: a float-to-unsigned helper)

Compilers come from [tool.build] (runner, default_compiler_exe, compiler_exes), the
same table tools/decomp/build.py uses; $gp from [target] gp.

Importing this module without [overlays] arena_base raises ConfigError: the overlay
tools cannot do anything useful without it, and no other game's value is assumed.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _cand in (_HERE.parent / "decomp", _HERE):
    if (_cand / "_project.py").is_file() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))
        break
from _project import P, ConfigError  # noqa: E402

_O = P.get("overlays") or {}
if "arena_base" not in _O:
    raise ConfigError("ps2project.toml: missing [overlays] arena_base (needed by the "
                      "overlay tools); see templates/config/ps2project.toml")

ARENA_BASE = int(_O["arena_base"])
ARENA_END = int(_O.get("arena_end", ARENA_BASE + 0x100000))
HEADER_SIZE = int(_O.get("header_size", 0x40))
GP_VALUE = P.gp
DISC_DIR = str(_O.get("disc_dir", "OVERLAY"))
FILE_GLOB = str(_O.get("file_glob", "*.BIN"))
FILE_SUFFIX = Path(FILE_GLOB).suffix or ".BIN"
ORIG_DIR = P.root / str(_O.get("extract_dir", f"extract/{DISC_DIR}"))
DEFAULT_CFLAGS = str(_O.get("default_cflags", "-O4,p -sdatathreshold 4"))
EXTRA_ABS_SYMBOLS = {str(k): int(v) for k, v in _O.get("extra_abs_symbols", {}).items()}

_B = P.tool("build")
RUNNER = str(_B.get("runner", "qemu-i386 tools/bin/wibo32"))
DEFAULT_EXE = str(_B.get("default_compiler_exe", "tools/mwccps2/mwccmips.exe"))
COMPILER_EXES = {str(k): str(v) for k, v in _B.get("compiler_exes", {}).items()}


def names() -> list[str]:
    """Overlay module names: the configured list, else what was extracted."""
    listed = _O.get("names")
    if listed:
        return [str(n) for n in listed]
    return sorted(p.stem for p in ORIG_DIR.glob(FILE_GLOB))


def orig_path(name: str) -> Path:
    """The user's own extracted module (never committed)."""
    return ORIG_DIR / f"{name}{FILE_SUFFIX}"


def orig_rel(name: str) -> str:
    return orig_path(name).relative_to(P.root).as_posix()


def default_iso() -> Path:
    """The ISO copy the pipeline reads modules from ([paths] rebuilt_iso)."""
    return P.game_path("rebuilt_iso")


def container_image() -> str:
    return P.container_image
