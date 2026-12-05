"""Project glue for reference tests: the pinned ELF, captured RAM, native builds.

Origin: new for the library (no single source file; see below)
Status: needs-config (written for this library from the pattern every
Extermination reference test repeated inline; untested on a second game).

A reference test needs four things besides the interpreter (ee_core.py):

  1. the user's own boot ELF, checked against the pinned hash so a test can
     never run against another build;
  2. captures of the original (a RAM image and the scratchpad, taken by the
     emulator at a known point), when the routine reads the live world;
  3. the native translation, compiled into a shared library for ctypes with the
     flags the port ships with (no fused multiply-add: -ffp-contract=off);
  4. a scratch folder under the project's ignored build/.

Config (ps2project.toml):

    [target] gp, boot_elf_sha256 (or boot_elf_sha1)
    [paths]  boot_elf, build
    [tool.oracle]
    native_root  = "../my-port"        # where the native sources live (default: the project root)
    include_dirs = ["src"]             # -I, relative to native_root
    cflags       = []                  # extra compiler flags
    ram_name     = "eeMemory.bin"      # file names inside one capture folder
    spad_name    = "scratchpad.bin"

Nothing here embeds or prints original bytes.
"""
from __future__ import annotations

import ctypes
import hashlib
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'common'))
sys.path.insert(0, str(HERE.parent / 'testing'))

from ps2project import load  # noqa: E402

import ee_core  # noqa: E402

BASE_CFLAGS = ['-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-ffp-contract=off', '-shared', '-fPIC']
_CFG = None
_ELF = None


def project():
    global _CFG
    if _CFG is None:
        _CFG = load()
    return _CFG


def tool():
    return project().tool('oracle')


def read_elf() -> bytes:
    """The user's boot ELF, refused unless it is the pinned build."""
    global _ELF
    if _ELF is None:
        cfg = project()
        data = cfg.path('boot_elf').read_bytes()
        target = cfg.target
        if 'boot_elf_sha256' in target:
            ok = hashlib.sha256(data).hexdigest() == str(target['boot_elf_sha256']).lower()
        elif 'boot_elf_sha1' in target:
            ok = hashlib.sha1(data).hexdigest() == str(target['boot_elf_sha1']).lower()
        else:
            raise SystemExit('ps2project.toml: [target] needs boot_elf_sha256 or boot_elf_sha1 '
                             '(a reference test must pin the build it executes)')
        assert ok, 'wrong original executable (hash differs from the pinned one)'
        _ELF = data
    return _ELF


def new_ee(ram=None, spad=None, cls=ee_core.EE):
    """An interpreter over the pinned ELF, or over one capture's RAM and scratchpad."""
    return cls(read_elf(), ram, spad, gp=project().require('target.gp'))


class Capture:
    """One capture folder: the EE RAM image and the scratchpad, read lazily."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self._ram = self._spad = None

    @property
    def ram(self) -> bytes:
        if self._ram is None:
            self._ram = (self.folder / tool().get('ram_name', 'eeMemory.bin')).read_bytes()
            assert len(self._ram) == ee_core.RAM_SIZE, (self.folder, 'RAM image size', len(self._ram))
        return self._ram

    @property
    def spad(self) -> bytes:
        if self._spad is None:
            self._spad = (self.folder / tool().get('spad_name', 'scratchpad.bin')).read_bytes()
            assert len(self._spad) == ee_core.SPAD_SIZE, (self.folder, 'scratchpad size', len(self._spad))
        return self._spad


def captures(pattern, keep=None):
    """Capture folders under <paths.references> matching a glob, optionally
    filtered (keep(capture) -> bool, e.g. "the right overlay is resident").
    No capture is a hard failure: a test that silently runs zero cases proves
    nothing."""
    root = project().path('references')
    ram_name = tool().get('ram_name', 'eeMemory.bin')
    found = [Capture(p) for p in sorted(root.glob(pattern)) if (p / ram_name).exists()]
    if keep:
        found = [c for c in found if keep(c)]
    if not found:
        raise SystemExit(f'no capture matching {pattern} under {root}')
    return found


def out_dir(name) -> Path:
    path = project().path('build') / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def native_root() -> Path:
    cfg = project()
    return (cfg.root / tool().get('native_root', '.')).resolve()


def build_shared(name, sources=(), bridge=None, extra=()):
    """Compile native sources (paths relative to native_root) and an optional
    bridge (C text written to the scratch folder: it #includes a header-only
    module, or a whole .c file to reach its static functions) into a shared
    library, and load it. Warnings are errors, and contraction is off, exactly
    as in the port's own build."""
    out = out_dir(name)
    root = native_root()
    files = [str(root / s) for s in sources]
    if bridge is not None:
        source = out / 'bridge.c'
        source.write_text(bridge)
        files.append(str(source))
    lib = out / (name + ('.dylib' if sys.platform == 'darwin' else '.so'))
    includes = [f'-I{root / d}' for d in tool().get('include_dirs', ['src'])]
    cmd = ['cc', *BASE_CFLAGS, *tool().get('cflags', []), *extra, *includes, *files, '-lm', '-o', str(lib)]
    subprocess.run(cmd, cwd=root, check=True)
    return ctypes.CDLL(str(lib))
