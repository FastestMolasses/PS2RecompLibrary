#!/usr/bin/env python3
"""Check a machine (and optionally a project) for what a new PS2 project needs.

Status: generic (library-internal). Runs on macOS, Linux and Windows. It only looks:
it never downloads, installs, builds or starts anything, and it prints no personal
path (a home directory is shown as ~).

    python3 tools/doctor.py                       # the machine
    python3 tools/doctor.py --project <repo>      # plus that project's ps2project.toml
    python3 tools/doctor.py --json                # machine-readable
    python3 tools/doctor.py --strict              # exit 1 when a first-week need is missing

Every line names the first-week lane that needs the item (START_HERE.md section 2:
A pipeline, B reference, C oracle, D assets; V = comparison videos, later) and the doc
that explains how to get it. `miss` on a lane you have not started is not a problem.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent
FORK_URL_KEY = ("sources", "fork", "url")


def tidy(path: object) -> str:
    text = str(path)
    home = str(Path.home())
    return "~" + text[len(home):] if text.startswith(home) else text


def version_of(argv: list[str]) -> str:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=15,
                              encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return ""
    lines = (proc.stdout or proc.stderr or "").strip().splitlines()
    return lines[0][:80] if lines else ""


def first_on_path(names: list[str]) -> str:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return ""


class Report:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, state: str, item: str, lane: str, detail: str, doc: str = "") -> None:
        self.rows.append({"state": state, "item": item, "lane": lane, "detail": detail, "doc": doc})

    def program(self, item: str, lane: str, names: list[str], doc: str, ver: list[str] | None = None,
             state_if_missing: str = "miss", missing: str = "not on PATH") -> bool:
        found = first_on_path(names)
        if found:
            self.add("ok", item, lane, version_of([found, *(ver or ["--version"])]) or tidy(found), doc)
        else:
            self.add(state_if_missing, item, lane, missing, doc)
        return bool(found)


def check_machine(r: Report) -> None:
    v = sys.version_info
    r.add("ok" if v >= (3, 11) else "miss", "Python 3.11+", "all",
          f"{v.major}.{v.minor}.{v.micro} on {platform.system()} {platform.machine()}",
          "PLATFORMS.md (tomllib needs 3.11)")
    r.program("git", "all", ["git"], "PLATFORMS.md")
    runtime = first_on_path(["docker", "podman", "container"])
    r.add("ok" if runtime else "miss", "container runtime", "A",
          f"{Path(runtime).name}: {version_of([runtime, '--version'])}" if runtime else
          "none of docker, podman, container (Apple) on PATH: the period compilers run in a Linux container",
          "knowledge/compilers/toolchain_setup.md")
    r.program("objdiff-cli", "A", ["objdiff-cli"], "knowledge/compilers/toolchain_setup.md section 2 (step 8)",
           state_if_missing="warn",
           missing="not on PATH (a project keeps its own at tools/bin/objdiff-cli: [paths] objdiff_cli)")
    splat = importlib.util.find_spec("splat") is not None
    r.add("ok" if splat else "miss", "splat (Python package splat64)", "A",
          "importable by this interpreter" if splat else
          "not importable by this interpreter (use the project's virtualenv: pip install splat64[mips])",
          "knowledge/decomp/pipeline.md section 3; knowledge/compilers/toolchain_setup.md section 2")
    r.program("host C compiler", "C", [os.environ.get("CC") or "cc", "cc", "clang", "gcc", "cl"],
           "tools/oracle/README.md (native side of a reference test), tools/eefloat/README.md",
           missing="none of cc, clang, gcc, cl on PATH")
    r.program("ffmpeg", "V", ["ffmpeg"], "knowledge/emulator/video_compare.md section 4",
           ver=["-version"], state_if_missing="info", missing="not on PATH (only the video tools need it)")
    for module, why, lane in (("zstandard", "reading the emulator's save states", "B"),
                              ("pycdlib", "one ISO test in tools/repack", "D"),
                              ("psutil", "the fork's Python client on Windows", "B")):
        if module == "psutil" and os.name != "nt":
            continue
        present = importlib.util.find_spec(module) is not None
        r.add("ok" if present else "info", f"Python package {module}", lane,
              "importable" if present else f"not importable ({why})", "the tool folder's README")
    if sys.platform == "darwin" and platform.machine() == "arm64":
        ok = subprocess.run(["arch", "-x86_64", "/usr/bin/true"], capture_output=True).returncode == 0
        r.add("ok" if ok else "miss", "Rosetta 2", "B",
              "x86_64 programs run" if ok else "not installed: the emulator fork is an x86_64 build",
              "knowledge/emulator/fork_history_lessons.md section 5")


def load_project(folder: Path) -> tuple[Path, dict] | None:
    for base in (folder, *folder.parents):
        cfg = base / "ps2project.toml"
        if cfg.is_file():
            with cfg.open("rb") as fh:
                return base, tomllib.load(fh)
    return None


def check_emulator(r: Report, root: Path | None, emu: dict) -> None:
    raw = os.environ.get("PS2_PCSX2_FORK_REPO") or emu.get("fork_repo") or ""
    doc = ("knowledge/emulator/debug_fork.md section 12, knowledge/emulator/fork_history_lessons.md "
           "section 5; "
           "the fork's agent/docs/BUILD.md")
    if not raw:
        r.add("miss", "emulator fork checkout", "B",
              "not configured: clone the fork (URL in the library's sync_state.toml, branch "
              "agent-debug) and set [emulator] fork_repo, or PS2_PCSX2_FORK_REPO", doc)
        return
    repo = Path(os.path.expanduser(raw))
    repo = repo if repo.is_absolute() else ((root or Path.cwd()) / repo)
    if not (repo / "agent" / "docs").is_dir():
        r.add("miss", "emulator fork checkout", "B",
              f"{tidy(repo)} has no agent/docs folder: not a checkout, or on the wrong branch "
              "(git switch agent-debug)", doc)
        return
    r.add("ok", "emulator fork checkout", "B", tidy(repo), doc)
    app = os.environ.get("PCSX2_AGENT_APP") or emu.get("fork_app") or ""
    candidates = [Path(os.path.expanduser(app))] if app else sorted(repo.glob("build*/pcsx2-qt/PCSX2.app")) + \
        sorted(repo.glob("build*/pcsx2-qt/pcsx2-qt")) + sorted(repo.glob("build*/**/pcsx2-qt.exe"))
    built = next((c for c in candidates if c.exists()), None)
    r.add("ok" if built else "miss", "emulator fork build", "B",
          tidy(built) if built else "no built emulator found under the checkout (a build takes about "
          "half an hour of dependencies once, then minutes: ask the user before starting it)", doc)
    bios = os.environ.get("PCSX2_AGENT_BIOS_DIR") or emu.get("bios_dir") or ""
    bios_doc = "the fork's agent/docs/SETUP.md section 1 (the user's own BIOS dump; never committed)"
    if not bios:
        r.add("miss", "BIOS folder", "B", "not configured: the USER supplies their own dump; set "
              "[emulator] bios_dir or PCSX2_AGENT_BIOS_DIR", bios_doc)
    else:
        folder = Path(os.path.expanduser(bios))
        count = sum(1 for p in folder.iterdir() if p.is_file()) if folder.is_dir() else 0
        r.add("ok" if count else "miss", "BIOS folder", "B",
              f"{tidy(folder)}: {count} file(s)" if folder.is_dir() else f"{tidy(folder)} does not exist", bios_doc)


def check_project(r: Report, folder: Path) -> None:
    found = load_project(folder)
    if not found:
        r.add("miss", "ps2project.toml", "all", f"none at or above {tidy(folder)}: scaffold with "
              "tools/new_project.py", "START_HERE.md section 1")
        check_emulator(r, None, {})
        return
    root, cfg = found
    r.add("ok", "ps2project.toml", "all", tidy(root / "ps2project.toml"), "templates/config/README.md")
    target, paths = cfg.get("target", {}), cfg.get("paths", {})
    blank = [f"[target] {k}" for k in ("serial", "boot_elf_name", "boot_elf_sha1", "gp", "entry") if not target.get(k)]
    blank += [f"[paths] {k}" for k in ("original_elf",) if not paths.get(k)]
    r.add("ok" if not blank else "miss", "target pinned", "A",
          "serial, boot ELF, hash, entry and gp are filled in" if not blank else
          "still blank: " + ", ".join(blank) + " (run tools/common/pin_target.py on the user's disc image)",
          "START_HERE.md section 1; tools/common/pin_target.py")
    iso = root / str(paths.get("iso", "iso/game.iso"))
    r.add("ok" if iso.is_file() else "miss", "disc image", "A",
          tidy(iso) if iso.is_file() else f"{tidy(iso)} is not there: the USER supplies their own dump",
          "START_HERE.md section 1")
    if paths.get("original_elf"):
        elf = root / str(paths["original_elf"])
        r.add("ok" if elf.is_file() else "miss", "boot ELF", "A",
              tidy(elf) if elf.is_file() else f"{tidy(elf)} is not there (pin_target.py --extract)",
              "tools/common/pin_target.py")
    image = cfg.get("container", {}).get("image")
    r.add("ok" if image else "miss", "[container] image", "A",
          str(image) if image else "blank: build the toolchain image first",
          "knowledge/compilers/toolchain_setup.md; the project's docker/README.md")
    cli = root / str(paths.get("objdiff_cli", "tools/bin/objdiff-cli"))
    if not cli.exists() and not first_on_path(["objdiff-cli"]):
        r.add("miss", "objdiff-cli for this project", "A", f"neither {tidy(cli)} nor PATH",
              "knowledge/compilers/toolchain_setup.md section 2 (step 8)")
    emu = cfg.get("emulator", {})
    check_emulator(r, root, emu)
    profile = root / str(emu.get("profile") or "config/pcsx2-agent-profile.json")
    if profile.is_file():
        text = profile.read_text(encoding="utf-8", errors="replace")
        filled = "<" not in text and "is a placeholder" not in text
        try:
            extra = json.loads(text).get("extra")
            draft = isinstance(extra, dict) and bool(extra.get("draft"))
        except (ValueError, AttributeError):
            draft = False
        if not filled:
            detail = (f"{tidy(profile)} still holds <PLACEHOLDER> addresses: draft them with the fork's "
                      "`profile discover`, then check every value by hand (its counters and pad word are leads)")
        elif draft:
            detail = (f"{tidy(profile)} is still a draft from the fork's `profile discover`: check the tick PC in "
                      "every mode, the counters, the pad word and its latency against the evidence file, then "
                      "remove extra.draft")
        else:
            detail = tidy(profile)
        r.add("ok" if filled and not draft else "miss", "emulator profile", "B", detail,
              "knowledge/emulator/debug_fork.md section 5.3; the fork's agent/docs/PROFILES.md")
    keep = os.environ.get("PCSX2_AGENT_KEEP") or emu.get("keep_root") or ""
    r.add("ok" if keep else "warn", "emulator keep root", "B",
          tidy(Path(os.path.expanduser(keep))) if keep else "not set: recordings, states and input logs go under the temp folder, which the "
          "operating system clears by itself. Set [emulator] keep_root (or PCSX2_AGENT_KEEP) to a durable "
          "folder outside the repository (macOS: not under ~/Documents)",
          "knowledge/emulator/session_safety.md; the fork's agent/docs/SAFETY.md section 6")
    skills = root / ".claude" / "skills" / "ps2-recomp-library"
    r.add("ok" if skills.exists() else "info", "library skills in the project", "all",
          "installed" if skills.exists() else "not installed (tools/install_skills.py <project>)",
          "USING.md section 3")
    guard = root / "tools" / "agents" / "check_no_disassembly.py"
    r.add("ok" if guard.is_file() else "miss", "leak guard", "all",
          "tools/agents/check_no_disassembly.py present" if guard.is_file() else "missing from the project",
          "knowledge/agents/legal_and_safety_rules.md")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--project", type=Path, help="a project folder (reads its ps2project.toml)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true", help="exit 1 when any item is 'miss'")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    report = Report()
    check_machine(report)
    if args.project:
        check_project(report, args.project.expanduser().resolve())
    else:
        check_emulator(report, None, {})
    missing = [row for row in report.rows if row["state"] == "miss"]
    if args.json:
        print(json.dumps(report.rows, indent=2))
    else:
        for row in report.rows:
            print(f"[{row['state']:>4}] {row['item']} (lane {row['lane']}): {row['detail']}")
            if row["state"] != "ok" and row["doc"]:
                print(f"         see {row['doc']}")
        print(f"\n{len(report.rows) - len(missing)} of {len(report.rows)} present; {len(missing)} missing. "
              "Nothing was installed or changed. Items marked USER need the project's owner "
              "(their disc image, their BIOS dump).")
    return 1 if (args.strict and missing) else 0


if __name__ == "__main__":
    sys.exit(main())
