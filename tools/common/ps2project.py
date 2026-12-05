"""Project configuration loader shared by every generalized tool in this library.

Status: generic.

A PS2 decomp/recomp project keeps ONE file, ``ps2project.toml``, at its root. Tools
call :func:`load` instead of hard-coding the game's serial, addresses or paths, so
the same tool runs on the next game unchanged.

    from ps2project import load
    cfg = load()
    elf = cfg.path("boot_elf")          # absolute Path, resolved against the root
                                        # (boot_elf defaults to [paths] original_elf)
    gp  = cfg.target["gp"]              # ints may be written 0x... in the TOML
    mine = cfg.tool("rodata_pin")       # the free-form [tool.rodata_pin] table

Lookup order for the file: the ``PS2PROJECT`` environment variable (a file or a
directory), then the current directory and its parents.

The loader validates only what it needs (the file exists and parses). Each tool
checks for its own keys with :meth:`Project.require` so a missing key fails with a
message naming the key and the tool, not with a KeyError deep in a run.

The emulator profile. What the debugging emulator fork needs to know about the game
(the tick PC, named memory ranges, the pad) lives in a second small file, the fork's
per-game profile (JSON, schema ``pcsx2-agent-profile/1``; the fork documents it in its
``agent/docs/PROFILES.md``). ``[emulator] profile`` names it and
:meth:`Project.emulator_profile` reads it, so library tools and the fork's own tools
(its MCP server, its tests) take the same addresses from one file. This reader needs
nothing from the fork: the format is plain JSON. The fork compares the profile's
``serial`` and optional ``crc`` with the running game before it applies the profile, and
an optional ``timing.probe_blocks`` pins the timing model a project's older recordings
were made under; both are read here too (:class:`EmulatorProfile`).

The keep root. What the emulator writes on request (captures, states, input logs,
tables) goes under the fork's keep root, which no cleaning command deletes; the fork's
default is under the temp directory, which the operating system clears by itself.
``[emulator] keep_root`` names a durable folder and :meth:`Project.emulator_keep_root`
reads it (``$PCSX2_AGENT_KEEP`` wins, as the fork's own tools read that variable).
"""
from __future__ import annotations

import json
import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CONFIG_NAME = "ps2project.toml"
PROFILE_SCHEMA = "pcsx2-agent-profile/1"     # the debugging fork's per-game profile format
PROFILE_ENV = "PCSX2_AGENT_PROFILE"          # the variable the fork's own tools read
KEEP_ENV = "PCSX2_AGENT_KEEP"                # the fork's keep root: what the emulator writes on request
PROBE_BLOCKS = ("split", "whole")            # profile timing.probe_blocks (fork 0.8.0)


class ConfigError(RuntimeError):
    """The project config is missing, unreadable, or lacks a required key."""


@dataclass
class Project:
    root: Path
    data: dict[str, Any] = field(default_factory=dict)

    # -- sections -----------------------------------------------------------
    @property
    def target(self) -> dict[str, Any]:
        return self.data.get("target", {})

    @property
    def paths(self) -> dict[str, Any]:
        return self.data.get("paths", {})

    @property
    def compilers(self) -> dict[str, Any]:
        return self.data.get("compilers", {})

    @property
    def emulator(self) -> dict[str, Any]:
        return self.data.get("emulator", {})

    def tool(self, name: str) -> dict[str, Any]:
        """The free-form ``[tool.<name>]`` table (empty when absent)."""
        return self.data.get("tool", {}).get(name, {})

    # -- helpers ------------------------------------------------------------
    def path(self, key: str, default: str | None = None) -> Path:
        """A ``[paths]`` entry as an absolute path (relative ones join the root).

        A key left ``""`` (the template's blank) counts as absent: joining it to the
        root would hand the tool the project folder itself. ``boot_elf`` (the ELF the
        analysis tools read: oracle, float measurement, VU disassembler, the emulator's
        ``-elf``) defaults to ``original_elf``, whose load segment is the same bytes."""
        value = self.paths.get(key) or default
        if not value and key == "boot_elf":
            value = self.paths.get("original_elf")
        if not value:
            raise ConfigError(
                f"{CONFIG_NAME}: [paths] '{key}' is missing or blank (needed by {_caller()})"
            )
        p = Path(os.path.expanduser(str(value)))
        return p if p.is_absolute() else (self.root / p)

    def require(self, dotted: str) -> Any:
        """Fetch ``section.key[.sub]`` or fail with a message naming it."""
        node: Any = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                raise ConfigError(
                    f"{CONFIG_NAME}: missing '{dotted}' (needed by {_caller()})"
                )
            node = node[part]
        if node == "":      # the template's blank string: required means filled in
            raise ConfigError(
                f"{CONFIG_NAME}: '{dotted}' is still blank (needed by {_caller()})"
            )
        return node

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    # -- the emulator fork's per-game profile ---------------------------------
    def emulator_profile_path(self) -> Path | None:
        """``$PCSX2_AGENT_PROFILE``, else ``[emulator] profile``; None when neither is set."""
        value = os.environ.get(PROFILE_ENV) or self.emulator.get("profile")
        if not value:
            return None
        p = Path(os.path.expanduser(str(value)))
        return p if p.is_absolute() else (self.root / p)

    def emulator_keep_root(self) -> Path | None:
        """``$PCSX2_AGENT_KEEP``, else ``[emulator] keep_root``; None when neither is set.

        The fork's keep root: every instance's write root (captures, states, input
        logs, tables) and its log live under it, and no cleaning command deletes them.
        None means the fork's own default, a folder under its scratch base in the temp
        directory, which the operating system clears by itself: name a durable folder
        for anything the project relies on (outside any repository that must stay free
        of game data; on macOS not under ``~/Documents``)."""
        value = os.environ.get(KEEP_ENV) or self.emulator.get("keep_root")
        if not value:
            return None
        p = Path(os.path.expanduser(str(value)))
        return p if p.is_absolute() else (self.root / p)

    def emulator_profile(self) -> "EmulatorProfile | None":
        """The project's emulator profile, or None when the project names none.

        A named profile that is missing, is not JSON, carries another schema or lacks
        ``tick.pc`` fails with a message naming the file and the key."""
        path = self.emulator_profile_path()
        if path is None:
            return None
        cached = getattr(self, "_profile_cache", None)
        if cached is not None and cached.path == path:
            return cached
        prof = EmulatorProfile.load(path)
        object.__setattr__(self, "_profile_cache", prof)
        return prof


def _num(value: Any, what: str) -> int:
    """A profile number: a JSON integer or a "0x..." string."""
    if isinstance(value, bool):
        raise ConfigError(f"{what}: expected a number or a \"0x...\" string, got {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value, 0)
        except ValueError:
            pass
    raise ConfigError(f"{what}: expected a number or a \"0x...\" string, got {value!r}")


@dataclass
class EmulatorProfile:
    """The parts of a ``pcsx2-agent-profile/1`` file the library tools read.

    ``memory`` maps a name to ``{"addr", "len", "space"}``. Four names have a meaning
    the fork documents (``loop_counter``, ``vsync_counter``, ``pad``, ``rng``); any
    other name is the project's own. ``extra`` is the project's own table.

    ``serial`` and ``crc`` (optional; the disc's CRC as the fork's ``hello.game.crc``
    reports it) are what the fork compares with the running game before it applies the
    profile (fork 0.6.0+): a profile for another game is refused. ``probe_blocks`` is
    the optional ``timing.probe_blocks`` (``"split"`` or ``"whole"``, fork 0.8.0+): the
    stop-probe block shape the project's recordings were made under. None = the
    engine's default (whole). A project that keeps recordings made by fork engines
    0.4.0 to 0.7.x with the tick armed pins ``"split"``."""

    path: Path
    tick_pc: int
    tick_cpu: str = "ee"
    name: str = ""
    serial: str = ""
    memory: dict[str, dict[str, Any]] = field(default_factory=dict)
    pad: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
    crc: int | None = None
    probe_blocks: str | None = None

    @classmethod
    def load(cls, path: Path) -> "EmulatorProfile":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except OSError as exc:
            raise ConfigError(f"emulator profile {path}: {exc}") from None
        except ValueError as exc:
            raise ConfigError(f"emulator profile {path}: not valid JSON ({exc})") from None
        if not isinstance(data, dict) or data.get("schema") != PROFILE_SCHEMA:
            raise ConfigError(f"emulator profile {path}: schema must be \"{PROFILE_SCHEMA}\"")
        if "is a placeholder" in str(data.get("name") or ""):
            # The scaffolded template: its addresses look valid and are not. Fail here
            # rather than let a recorder or a probe run on made-up addresses.
            raise ConfigError(f"emulator profile {path}: still the template (its name says the "
                              "addresses are placeholders). Measure tick.pc, the loop counter and "
                              "the pad word, then replace the name (the fork's agent/docs/PROFILES.md)")
        tick = data.get("tick")
        if not isinstance(tick, dict) or "pc" not in tick:
            raise ConfigError(f"emulator profile {path}: tick.pc is required (the main-loop top)")
        memory: dict[str, dict[str, Any]] = {}
        for name, m in (data.get("memory") or {}).items():
            if not isinstance(m, dict) or "addr" not in m:
                raise ConfigError(f"emulator profile {path}: memory.{name} needs addr")
            memory[str(name)] = {"addr": _num(m["addr"], f"{path}: memory.{name}.addr"),
                                 "len": _num(m.get("len", 4), f"{path}: memory.{name}.len"),
                                 "space": str(m.get("space") or "ee")}
        pad = dict(data.get("pad") or {})
        if pad.get("latency_ticks") is not None:
            pad["latency_ticks"] = _num(pad["latency_ticks"], f"{path}: pad.latency_ticks")
        pad.setdefault("memory", "pad" if "pad" in memory else "")
        crc = None
        if data.get("crc") is not None:
            crc = _num(data["crc"], f"{path}: crc")
            if not 0 < crc <= 0xFFFFFFFF:
                raise ConfigError(f"emulator profile {path}: crc must be a non-zero 32-bit number "
                                  "(the disc's CRC as the fork's hello.game.crc reports it), or absent")
        timing = data.get("timing") or {}
        if not isinstance(timing, dict) or timing.get("probe_blocks") not in (None, *PROBE_BLOCKS):
            raise ConfigError(f"emulator profile {path}: timing must be an object and "
                              "timing.probe_blocks \"split\" or \"whole\" (or absent)")
        return cls(path=Path(path), tick_pc=_num(tick["pc"], f"{path}: tick.pc"),
                   tick_cpu=str(tick.get("cpu") or "ee"), name=str(data.get("name") or ""),
                   serial=str(data.get("serial") or ""), memory=memory, pad=pad,
                   extra=dict(data.get("extra") or {}), crc=crc,
                   probe_blocks=timing.get("probe_blocks"))

    def addr(self, name: str) -> int | None:
        """The address of ``memory.<name>``, or None when the profile has no such range."""
        entry = self.memory.get(name)
        return None if entry is None else int(entry["addr"])


def _caller() -> str:
    return Path(sys.argv[0]).name if sys.argv and sys.argv[0] else "a tool"


def find_config(start: Path | None = None) -> Path:
    env = os.environ.get("PS2PROJECT")
    if env:
        p = Path(os.path.expanduser(env))
        if p.is_dir():
            p = p / CONFIG_NAME
        if not p.is_file():
            raise ConfigError(f"PS2PROJECT points at {p}, which is not a file")
        return p
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        candidate = folder / CONFIG_NAME
        if candidate.is_file():
            return candidate
    raise ConfigError(
        f"no {CONFIG_NAME} found from {here} upward; create one from "
        "templates/config/ps2project.toml or set PS2PROJECT"
    )


def load(start: Path | None = None) -> Project:
    """Load the nearest project config."""
    path = find_config(start)
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    return Project(root=path.parent, data=data)


if __name__ == "__main__":
    # `python3 ps2project.py [dotted.key]` prints the config or one value.
    try:
        project = load()
    except ConfigError as exc:
        sys.exit(str(exc))
    if len(sys.argv) > 1:
        print(project.require(sys.argv[1]))
    else:
        import json

        print(f"root: {project.root}")
        print(json.dumps(project.data, indent=2, default=str))
