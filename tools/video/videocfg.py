"""videocfg.py - project-config access shared by the two video pipelines.

Origin: new in this library (no source-repo counterpart).
Status: generic.
Adapt: nothing; add keys to your ps2project.toml (tools/video/README.md lists them).

Both pipelines (video_compare/, youtube_video/) used to hard-code their repo root,
the port checkout, the emulator fork checkout and the game's constants. They now ask
this module, which reads `ps2project.toml` through tools/common/ps2project.py. The
emulator keys are the ones tools/emulator/pcsx2_session.py reads ([emulator] run_lock,
fork_repo, fork_python, fork_app, bios_dir, ini, profile, keep_root, iso, vsync_hz), so
one config serves both. The fork keys follow the general fork's layout (client 23474dc19,
version 0.8.0: folder agent/, PCSX2_AGENT_* environment, the keep root exported as
PCSX2_AGENT_KEEP, the profile's timing.probe_blocks carried into the launch defaults);
that part has not been run against an emulator.

The config is looked up on first use and the lookup is tolerant: without a
ps2project.toml every getter returns the default it was given, so a module can be
imported (and `--help` printed) anywhere. A tool that must not run on defaults calls
:func:`require` at the start of its real work.

    import videocfg
    ROOT = videocfg.root()                                   # the project root
    OUT = videocfg.tool_path("video_compare", "out_dir", "build/video_compare")
    ADDR = videocfg.addr("video_compare", EXAMPLE_ADDR)      # [tool.video_compare.addr]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent                                # <library>/tools
sys.path.insert(0, str(TOOLS / "common"))

_UNSET = object()
_project: Any = _UNSET


def project():
    """The loaded Project, or None when no ps2project.toml is in reach."""
    global _project
    if _project is _UNSET:
        try:
            from ps2project import ConfigError, load
        except ImportError:
            _project = None
            return None
        try:
            _project = load()
        except ConfigError:
            _project = None
    return _project


def require(tool: str) -> None:
    """Stop with a clear message when a tool that needs the config has none."""
    if project() is None:
        raise SystemExit(f"{tool}: no ps2project.toml found from {Path.cwd()} upward (or set PS2PROJECT); "
                         "this tool takes its paths and game constants from it "
                         "(tools/video/README.md, 'Config keys')")


def root() -> Path:
    """The project root (the folder of ps2project.toml); the cwd without one."""
    p = project()
    return p.root if p else Path.cwd()


def _resolve(value: str | os.PathLike) -> Path:
    p = Path(os.path.expanduser(str(value)))
    return p if p.is_absolute() else root() / p


def tool(name: str) -> dict:
    p = project()
    return p.tool(name) if p else {}


def value(name: str, key: str, default: Any = None) -> Any:
    """`[tool.<name>].<key>`, or the default."""
    return tool(name).get(key, default)


def tool_path(name: str, key: str, default: str) -> Path:
    """`[tool.<name>].<key>` as a path (relative ones join the project root)."""
    return _resolve(tool(name).get(key, default))


def _paths() -> dict:
    p = project()
    return p.paths if p else {}


def _emulator() -> dict:
    p = project()
    return p.emulator if p else {}


def project_path(key: str, default: str) -> Path:
    """`[paths].<key>` as a path (relative ones join the project root)."""
    return _resolve(_paths().get(key, default))


def emulator(key: str, default: Any = None) -> Any:
    return _emulator().get(key, default)


def pick_path(name: str, key: str, fallbacks: tuple, default: str) -> Path:
    """The first that is set of `[tool.<name>].<key>` and then each fallback
    ("emulator.iso", "paths.iso", "<other tool>.<key>", ...), else the default."""
    v = tool(name).get(key)
    if v:
        return _resolve(v)
    for dotted in fallbacks:
        section, _, k = dotted.partition(".")
        table = _paths() if section == "paths" else _emulator() if section == "emulator" else tool(section)
        if table.get(k):
            return _resolve(table[k])
    return _resolve(default)


def addr(name: str, examples: dict) -> dict:
    """The tool's address table: the labelled example values, overridden key by
    key from `[tool.<name>.addr]`. A reference tool keeps its worked example
    this way and still runs on another game once the table is filled in."""
    out = dict(examples)
    out.update(tool(name).get("addr", {}))
    return out


def run_lock() -> Path:
    """The emulator run lock (`[emulator].run_lock`), one per project."""
    return _resolve(emulator("run_lock", "build/.pcsx2.lock"))


def fork_dir() -> Path:
    """The debugging-emulator checkout: env PS2_PCSX2_FORK_REPO (this library's
    driver variable, as in tools/emulator/pcsx2_session.py), `[emulator].fork_repo`,
    else `<project>/../pcsx2-agent`."""
    env = os.environ.get("PS2_PCSX2_FORK_REPO")
    return Path(env) if env else _resolve(emulator("fork_repo", "../pcsx2-agent"))


def fork_launch_defaults() -> dict:
    """The LaunchConfig fields every launch of this project passes: the emulator, the
    user's BIOS folder and the base ini. The general fork has no built-in BIOS folder
    or ini. Each is the fork client's own variable when set (PCSX2_AGENT_APP,
    PCSX2_AGENT_BIOS_DIR, PCSX2_AGENT_INI), else `[emulator]` fork_app / bios_dir /
    ini; a field with neither is left out, so the client's own default applies.
    `split_probe_blocks=True` is added when the project's profile pins
    `timing.probe_blocks: "split"` (a project that keeps recordings made by fork
    engines 0.4.0 to 0.7.x: they replay exactly only under that timing model)."""
    out = {}
    for field, env, key in (("app", "PCSX2_AGENT_APP", "fork_app"),
                            ("bios_dir", "PCSX2_AGENT_BIOS_DIR", "bios_dir"),
                            ("ini", "PCSX2_AGENT_INI", "ini")):
        v = os.environ.get(env) or emulator(key)
        if v:
            out[field] = _resolve(v)
    if probe_blocks() == "split":
        out["split_probe_blocks"] = True
    return out


def keep_root() -> Path | None:
    """Where the fork's launcher puts every instance's write root (fork 0.7.0+: a folder no
    cleaning command deletes): `PCSX2_AGENT_KEEP`, else `[emulator].keep_root`; None = the
    fork's default, `<scratch base>/keep`, which is in the temp directory."""
    v = os.environ.get("PCSX2_AGENT_KEEP") or emulator("keep_root")
    return _resolve(v) if v else None


def probe_blocks() -> str | None:
    """The probe-block shape the project's emulator profile pins (`timing.probe_blocks`:
    "split" | "whole"), or None (no profile, or no pin: the engine's default, whole)."""
    if project() is None:
        return None
    try:
        prof = project().emulator_profile()
    except Exception:  # noqa: BLE001  a broken profile is reported by the tool that needs it
        return None
    return getattr(prof, "probe_blocks", None) if prof is not None else None


def fork_environment() -> None:
    """Export the project's settings under the names the fork's client reads when it
    is imported: the project's run lock as PCSX2_AGENT_LOCK (always: one project, one
    lock; the client's own default is a per-user lock in the temp folder), and the
    emulator, BIOS folder, base ini, keep root and profile where the config names them
    and the variable is not already set. Without a ps2project.toml nothing is exported."""
    if project() is None:
        return
    os.environ["PCSX2_AGENT_LOCK"] = str(run_lock())
    if keep_root() is not None:
        os.environ.setdefault("PCSX2_AGENT_KEEP", str(keep_root()))
    for field, env in (("app", "PCSX2_AGENT_APP"), ("bios_dir", "PCSX2_AGENT_BIOS_DIR"), ("ini", "PCSX2_AGENT_INI")):
        v = fork_launch_defaults().get(field)
        if v is not None:
            os.environ.setdefault(env, str(v))
    profile = project().emulator_profile_path()
    if profile is not None:
        os.environ.setdefault("PCSX2_AGENT_PROFILE", str(profile))


def add_pcsx2dbg() -> None:
    """Put the fork's own Python client package (`pcsx2dbg`, MIT, shipped with the
    fork; not part of this library) on sys.path: `[emulator].fork_python`, else the
    fork's layout (`<fork_repo>/agent/python`). Exports the project's settings for
    the client first (fork_environment)."""
    fork_environment()
    v = emulator("fork_python")
    p = _resolve(v) if v else fork_dir() / "agent/python"
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


def add_emulator_tools() -> None:
    """Put this library's emulator drivers on sys.path: tools/emulator
    (pcsx2_session, parse_pcsx2_state, record_guided_run, record_original_play)
    and the guided-run modules (timeline.py: `[tool.record_guided_run].segments_dir`,
    else tools/emulator/guided_run_reference)."""
    seg = tool("record_guided_run").get("segments_dir")
    guided = _resolve(seg) if seg else TOOLS / "emulator" / "guided_run_reference"
    for p in (guided, TOOLS / "emulator"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))


def port_dir(name: str = "video_compare") -> Path:
    """The native port's checkout: `[tool.<name>].port_dir`, else
    `[tool.video_compare].port_dir`, else `[paths].port`, else `<project>/../port`."""
    return pick_path(name, "port_dir", ("video_compare.port_dir", "paths.port"), "../port")


def takes_dir() -> Path:
    """The kept chain of takes (chain.json + one folder per take):
    `[tool.youtube_video].takes_dir`, else the recorder's own
    `[tool.record_guided_run].out`, else `build/guided_play`."""
    return pick_path("youtube_video", "takes_dir", ("record_guided_run.out",), "build/guided_play")


def tick_fraction() -> tuple[int, int]:
    """The rate the game logic ticks at, as a fraction (one tick per displayed
    field on an interlaced NTSC title: 60000/1001; a PAL title: 50/1).
    `[tool.video_compare].tick_hz = [num, den]`."""
    num, den = value("video_compare", "tick_hz", [60000, 1001])
    return int(num), int(den)


def tick_hz() -> float:
    num, den = tick_fraction()
    return num / den


def tick_hz_nominal() -> float:
    """The rounded rate used for clock <-> vsync conversions:
    `[tool.youtube_video].tick_hz_nominal`, else `[emulator].vsync_hz`, else 59.94.
    (The source project used 59.94 everywhere, not 60000/1001; keep ONE value
    across the caption scripts, the manifest and the composer.)"""
    return float(value("youtube_video", "tick_hz_nominal", emulator("vsync_hz", 59.94)))


def field_size(name: str = "video_compare") -> tuple[int, int]:
    """One displayed GS field, width x height (`field_size = [512, 224]`)."""
    w, h = tool(name).get("field_size", value("video_compare", "field_size", [512, 224]))
    return int(w), int(h)
