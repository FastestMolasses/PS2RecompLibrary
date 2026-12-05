"""Project settings shared by the decomp and overlay tools in this folder.

Origin: new for the library (replaces the per-file ROOT/ELF/address constants the
        Extermination tools hard-coded).
Status: generic

Every tool here imports ``P`` and reads the game's identity from the project's
``ps2project.toml`` (see ``tools/common/ps2project.py`` and
``templates/config/ps2project.toml``). Two kinds of values:

* The **build-tree layout** is a fixed convention of these tools and has defaults
  (``src/``, ``build/obj``, ``build/expected``, ``build/filler``, ``build/.asmnorm``,
  ``build/jtblrodata``, ``build/asm/matchings/<segment>/code``, ``config/``). A key in
  ``[paths]`` overrides a default.
* The **game identity** (original ELF, rebuilt ELF, $gp, load segment, container
  image, compiler table, force lists) has no default. Reading one that the config
  does not give raises ``ConfigError`` naming the key; nothing falls back to another
  game's value.

A tool imported with no ``ps2project.toml`` in reach (unit tests on synthetic
objects) still imports: the root then is the folder two levels above this file and
only the layout defaults work.
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _cand in (_HERE.parent / "common", _HERE / "common", _HERE):
    if (_cand / "ps2project.py").is_file() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))
        break
try:
    import ps2project
    ConfigError = ps2project.ConfigError
except ImportError:  # the loader was not copied next to the tools
    ps2project = None

    class ConfigError(RuntimeError):
        pass


class _Project:
    def __init__(self) -> None:
        self._cfg = None
        self._loaded = False
        self._load_seg: tuple[int, int, int] | None = None

    # -- config access -------------------------------------------------------
    @property
    def cfg(self):
        if not self._loaded:
            self._loaded = True
            if ps2project is not None:
                for start in (None, _HERE):
                    try:
                        self._cfg = ps2project.load(start)
                        break
                    except ConfigError:
                        continue
        return self._cfg

    @property
    def configured(self) -> bool:
        return self.cfg is not None

    def get(self, dotted: str, default=None):
        return self.cfg.get(dotted, default) if self.cfg is not None else default

    def require(self, dotted: str):
        if self.cfg is None:
            raise ConfigError(f"no ps2project.toml found (needed for '{dotted}'); "
                              "create one from templates/config/ps2project.toml")
        return self.cfg.require(dotted)

    def tool(self, name: str) -> dict:
        return self.cfg.tool(name) if self.cfg is not None else {}

    # -- layout (defaults are the tools' convention) -------------------------
    @property
    def root(self) -> Path:
        return self.cfg.root if self.cfg is not None else _HERE.parents[1]

    def _path(self, key: str, default: str) -> Path:
        value = self.get(f"paths.{key}", default)
        p = Path(os.path.expanduser(str(value)))
        return p if p.is_absolute() else self.root / p

    def _game_path(self, key: str) -> Path:
        """A path with no default. Unset: a placeholder whose name says what to set,
        so a tool that only reports the path still works and one that opens it fails
        with a message that names the key."""
        value = self.get(f"paths.{key}")
        if not value:   # absent or left "" in the template
            return self.root / f"UNSET-ps2project.toml-paths.{key}"
        p = Path(os.path.expanduser(str(value)))
        return p if p.is_absolute() else self.root / p

    def game_path(self, key: str) -> Path:
        """Public form of the no-default lookup, for tool-specific [paths] keys."""
        return self._game_path(key)

    src = property(lambda s: s._path("src", "src"))
    build = property(lambda s: s._path("build", "build"))
    config_dir = property(lambda s: s._path("config", "config"))
    obj = property(lambda s: s._path("obj", "build/obj"))
    expected = property(lambda s: s._path("expected", "build/expected"))
    filler = property(lambda s: s._path("filler", "build/filler"))
    scratch = property(lambda s: s._path("scratch", "scratch"))
    docs = property(lambda s: s._path("docs", "docs"))
    symbol_addrs = property(lambda s: s._path("symbol_addrs", "config/symbol_addrs.txt"))
    functions_csv = property(lambda s: s._path("functions_csv", "docs/FUNCTIONS.csv"))
    objdiff_cli = property(lambda s: s._path("objdiff_cli", "tools/bin/objdiff-cli"))
    overlay_config = property(lambda s: s._path("overlay_config", "config/overlays"))
    overlay_src = property(lambda s: s._path("overlay_src", "src/overlays"))
    overlay_build = property(lambda s: s._path("overlay_build", "build/overlays"))

    @property
    def asm_code_rel(self) -> str:
        """splat's per-function output dir, relative to the root (the segment name in
        the splat yaml decides the middle part; the template calls it ``main``)."""
        return str(self.get("paths.asm_code", "build/asm/matchings/main/code"))

    @property
    def asm_code(self) -> Path:
        return self._path("asm_code", "build/asm/matchings/main/code")

    # -- game identity (no defaults) -----------------------------------------
    original_elf = property(lambda s: s._game_path("original_elf"))
    rebuilt_elf = property(lambda s: s._game_path("rebuilt_elf"))
    splat_yaml = property(lambda s: s._game_path("splat_yaml"))
    linker_script = property(lambda s: s._game_path("linker_script"))
    iso = property(lambda s: s._game_path("iso"))

    def _required(self, dotted: str):
        """A required value; 0 and "" (the template's blanks) count as unset."""
        value = self.require(dotted)
        if not value:
            raise ConfigError(f"ps2project.toml: '{dotted}' is still blank")
        return value

    @property
    def boot_elf_name(self) -> str:
        return str(self._required("target.boot_elf_name"))

    @property
    def gp(self) -> int:
        return int(self._required("target.gp"))

    def load_segment(self) -> tuple[int, int, int]:
        """(file offset, vaddr, filesz) of the boot ELF's loadable content: the
        ``[target] load_offset / load_vaddr / load_filesz`` keys, else the first
        PT_LOAD of the original ELF."""
        if self._load_seg is None:
            off = self.get("target.load_offset")
            vaddr = self.get("target.load_vaddr")
            size = self.get("target.load_filesz")
            if off is None or vaddr is None or not size:   # 0 size = template blank
                off, vaddr, size = first_pt_load(self.original_elf)
            self._load_seg = (int(off), int(vaddr), int(size))
        return self._load_seg

    load_offset = property(lambda s: s.load_segment()[0])
    load_vaddr = property(lambda s: s.load_segment()[1])
    load_filesz = property(lambda s: s.load_segment()[2])
    load_end = property(lambda s: s.load_segment()[1] + s.load_segment()[2])

    # -- toolchain container ---------------------------------------------------
    @property
    def container_runtime(self) -> str:
        return str(self.get("container.runtime", "docker"))

    @property
    def container_image(self) -> str:
        return str(self._required("container.image"))

    def container_argv(self, script: str, cpus: int | None = None,
                       memory: str | None = "2g") -> list[str]:
        """argv that runs ``sh -c script`` in the toolchain container with the project
        bind-mounted at /work (Apple ``container`` and docker take the same flags)."""
        extra = ["--cpus", str(cpus)] if cpus and cpus > 1 else []
        if extra and memory:
            extra += ["--memory", memory]
        return [self.container_runtime, "run", "--rm", *extra,
                "-v", f"{self.root}:/work", "-w", "/work",
                self.container_image, "sh", "-c", script]


def first_pt_load(elf_path: Path) -> tuple[int, int, int]:
    """(file offset, vaddr, filesz) of the first PT_LOAD of an ELF32 LE file."""
    try:
        data = Path(elf_path).read_bytes()
    except OSError as exc:
        raise ConfigError(f"cannot read the original ELF ({elf_path}): {exc}; set "
                          "[paths] original_elf, or [target] load_offset/load_vaddr/"
                          "load_filesz") from exc
    e_phoff = struct.unpack_from("<I", data, 0x1C)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x2A)
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if struct.unpack_from("<I", data, off)[0] == 1:  # PT_LOAD
            p_offset, p_vaddr = struct.unpack_from("<II", data, off + 4)
            p_filesz = struct.unpack_from("<I", data, off + 16)[0]
            return p_offset, p_vaddr, p_filesz
    raise ConfigError(f"no PT_LOAD segment in {elf_path}")


P = _Project()
