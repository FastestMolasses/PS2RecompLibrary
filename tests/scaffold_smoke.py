#!/usr/bin/env python3
"""Scaffold a decomp and a port project into a temp folder and run what needs no disc.

Status: generic (library-internal). Runs on macOS, Linux and Windows; CI runs it on all
three (.github/workflows/ci.yml). It is the proof behind the "CI" rows of PLATFORMS.md.

    python3 tests/scaffold_smoke.py            # everything
    python3 tests/scaffold_smoke.py --keep     # keep the temp folder and print its path
    python3 tests/scaffold_smoke.py --list     # print the commands without running them

What it does, with a made-up game name and serial (no disc, compiler toolchain or
emulator is involved, and nothing is written inside the library):

  1. `tools/new_project.py` for a decomp (with --library-access) and a port, then checks
     the scaffold: key files exist, the name and serial were filled in, the config parses.
  2. In each scaffolded project, every bundled unit test that needs neither a period
     compiler, a disc nor an emulator (the list is BUNDLED below; each tool folder's
     README names its tests). Tests marked "cc" need a host C compiler and are skipped,
     and reported as skipped, where none is on PATH.
  3. `tools/install_skills.py` into a temp project: link, remove, copy, remove.

Bundled tools are started with PYTHONUTF8=1: many of them read and print UTF-8 text
without naming the encoding, which fails on a Windows console with a legacy code page.
PLATFORMS.md gives that as a requirement on Windows; the library's own helpers
(new_project, install_skills, sync_sources, selfcheck, doctor, build_index) are run
without it by tests/test_*.py.

Exit status 1 when any step fails. A skipped step is printed and does not fail.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent
NAME, SERIAL = "Sample Racer", "SLUS-99999"

# (project kind, argv after the interpreter, needs)
#   needs: "" nothing beyond Python; "cc" a host C compiler on PATH;
#          "posix" POSIX-only today (the PLATFORMS.md row says why).
BUNDLED: list[tuple[str, list[str], str]] = [
    ("decomp", ["tools/common/ps2project.py", "target.serial"], ""),
    ("decomp", ["tools/common/pin_target.py", "--help"], ""),
    ("decomp", ["tools/agents/check_no_disassembly.py", "--self-test"], ""),
    ("decomp", ["tools/decomp/test_reloc_normalize.py"], ""),
    ("decomp", ["tools/decomp/test_tu_static.py"], ""),
    ("decomp", ["tools/decomp/test_objdiff_config.py"], ""),
    ("decomp", ["tools/decomp/test_build_audit.py"], "posix"),
    ("decomp", ["tools/match/test_integrate_nearmiss.py"], ""),
    ("decomp", ["tools/assets/test_clut_layout.py"], ""),
    ("decomp", ["-m", "unittest", "discover", "-s", "tools/repack", "-p", "test_*.py"], ""),
    ("decomp", ["tools/testing/census/test_cut_content_census.py"], ""),
    ("decomp", ["tools/emulator/test_pcsx2_session_fork.py"], ""),
    ("port", ["tools/common/ps2project.py", "target.serial"], ""),
    ("port", ["tools/agents/check_no_disassembly.py", "--self-test"], ""),
    ("port", ["tools/oracle/selftest_ee_core.py"], ""),
    ("port", ["tools/audio/test_spu2_output_compare_unit.py"], ""),
    ("port", ["tools/emulator/test_pcsx2_session_fork.py"], ""),
    ("port", ["tools/eefloat/test_vu_host_lanes.py"], "cc"),
]

EXPECT = {
    "decomp": ["CLAUDE.md", ".gitignore", "ps2project.toml", "config/splat.yaml",
               "config/pcsx2-agent-profile.json", "docs/HANDOFF.md", "docs/LIBRARY_INBOX.md",
               "docs/briefs", ".claude/skills/orchestrator/SKILL.md",
               "tools/common/ps2project.py", "tools/decomp/build.py",
               "tools/agents/check_no_disassembly.py", "iso", "src", "build"],
    "port": ["CLAUDE.md", ".gitignore", "ps2project.toml", "Makefile.reference",
             "docs/HANDOFF.md", "docs/FINISH_LINE.md", "runtime/eefloat",
             "tools/oracle/ee_core.py", "tools/common/ps2project.py"],
}


class Run:
    def __init__(self, dry: bool):
        self.dry = dry
        self.failed: list[str] = []
        self.skipped: list[str] = []
        self.passed = 0

    def step(self, label: str, argv: list[str], cwd: Path, env: dict | None = None,
             expect_rc: int = 0) -> str:
        shown = " ".join(argv[1:]) if argv and argv[0] == sys.executable else " ".join(argv)
        if self.dry:
            print(f"      {label}: python {shown}")
            return ""
        t0 = time.time()
        proc = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        secs = time.time() - t0
        out = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode == expect_rc:
            self.passed += 1
            print(f"PASS  {label} ({secs:.1f}s)")
        else:
            self.failed.append(label)
            print(f"FAIL  {label} (exit {proc.returncode}, {secs:.1f}s)")
            for line in out.strip().splitlines()[-160:]:
                print(f"      | {line}")
        return out

    def check(self, label: str, ok: bool, detail: str = "") -> None:
        if self.dry:
            return
        if ok:
            self.passed += 1
            print(f"PASS  {label}")
        else:
            self.failed.append(label)
            print(f"FAIL  {label} {detail}")

    def skip(self, label: str, why: str) -> None:
        self.skipped.append(f"{label}: {why}")
        print(f"SKIP  {label} ({why})")


def have_cc() -> bool:
    return any(shutil.which(c) for c in (os.environ.get("CC") or "cc", "cc", "gcc", "clang"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--keep", action="store_true", help="keep the temp folder")
    ap.add_argument("--list", action="store_true", help="print the commands only")
    args = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    run = Run(args.list)
    py = sys.executable
    work = Path(tempfile.mkdtemp(prefix="ps2lib-smoke-")).resolve()
    tool_env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    tool_env.pop("PS2PROJECT", None)
    try:
        dest = {"decomp": work / "sample-racer-decomp", "port": work / "sample-racer-port"}

        # 1. scaffold
        run.step("new_project decomp --library-access",
                 [py, str(LIB / "tools/new_project.py"), "--name", NAME, "--serial", SERIAL,
                  "--dest", str(dest["decomp"]), "--library-access"], LIB)
        run.step("new_project port",
                 [py, str(LIB / "tools/new_project.py"), "--kind", "port", "--name", NAME,
                  "--serial", SERIAL, "--dest", str(dest["port"])], LIB)
        run.step("new_project refuses a non-empty folder",
                 [py, str(LIB / "tools/new_project.py"), "--name", NAME, "--serial", SERIAL,
                  "--dest", str(dest["decomp"])], LIB, expect_rc=1)
        run.step("new_project --force adds only missing files",
                 [py, str(LIB / "tools/new_project.py"), "--name", NAME, "--serial", SERIAL,
                  "--dest", str(dest["decomp"]), "--force"], LIB)
        if not args.list:
            for kind, root in dest.items():
                missing = [rel for rel in EXPECT[kind] if not (root / rel).exists()]
                run.check(f"{kind} scaffold has its key files", not missing, f"missing: {missing}")
                claude = (root / "CLAUDE.md").read_text(encoding="utf-8")
                run.check(f"{kind} CLAUDE.md names the game and serial",
                          NAME in claude and SERIAL in claude and "<GAME>" not in claude
                          and "<SERIAL>" not in claude)
                with (root / "ps2project.toml").open("rb") as fh:
                    cfg = tomllib.load(fh)
                run.check(f"{kind} ps2project.toml parses with name and serial",
                          cfg["target"]["name"] == NAME and cfg["target"]["serial"] == SERIAL)
            # the emulator fork's 0.6.0-0.8.0 keys: the scaffold must name them and start neutral
            profile = json.loads((dest["decomp"] / "config/pcsx2-agent-profile.json").read_text(encoding="utf-8"))
            run.check("the scaffolded emulator profile carries crc and timing, both unset",
                      "crc" in profile and profile["crc"] is None
                      and "timing" in profile and profile["timing"] is None
                      and all(k in profile["extra"] for k in ("note_serial", "note_crc", "note_timing")))
            toml_text = (dest["decomp"] / "ps2project.toml").read_text(encoding="utf-8")
            run.check("the scaffolded ps2project.toml documents [emulator] keep_root",
                      "keep_root" in toml_text and "PCSX2_AGENT_KEEP" in toml_text)
            settings = dest["decomp"] / ".claude" / "settings.local.json"
            dirs = json.loads(settings.read_text(encoding="utf-8"))["permissions"]["additionalDirectories"]
            run.check("--library-access lists the library folder", str(LIB) in dirs)
            ignore = (dest["decomp"] / ".gitignore").read_text(encoding="utf-8")
            run.check("the scaffolded .gitignore keeps the per-machine library wiring out of git",
                      ".claude/skills/ps2-*" in ignore and ".claude/settings.local.json" in ignore)
            run.check("--library-access installed the skills",
                      (dest["decomp"] / ".claude/skills/ps2-new-project/SKILL.md").is_file())

        run.step("doctor --project (reports, never fails a fresh scaffold)",
                 [py, str(LIB / "tools/doctor.py"), "--project", str(dest["decomp"])], LIB)

        # 2. bundled tests inside the scaffolded projects
        cc = have_cc()
        for kind, argv, needs in BUNDLED:
            label = f"{kind}: {' '.join(argv)}"
            if needs == "cc" and not cc:
                run.skip(label, "no host C compiler on PATH")
                continue
            if needs == "posix" and os.name == "nt":
                run.skip(label, "POSIX-only today; see PLATFORMS.md")
                continue
            run.step(label, [py, *argv], dest[kind], tool_env)

        # 3. install_skills: link, remove, copy, remove
        target = work / "skills-target"
        target.mkdir()
        installer = str(LIB / "tools/install_skills.py")
        skill = target / ".claude/skills/ps2-recomp-library"
        out = run.step("install_skills (link)", [py, installer, str(target)], LIB)
        if not args.list:
            linked = skill.is_symlink()
            run.check("install_skills: skill present after link" +
                      ("" if linked else " (the host refused a link: copied)"),
                      (skill / "SKILL.md").is_file(), out[-300:])
        run.step("install_skills --remove", [py, installer, "--remove", str(target)], LIB)
        run.check("install_skills: nothing left after remove", not skill.exists() and not skill.is_symlink())
        run.step("install_skills --copy", [py, installer, "--copy", str(target)], LIB)
        if not args.list:
            run.check("install_skills: a copy is a real folder with the marker",
                      skill.is_dir() and not skill.is_symlink()
                      and (skill / ".from-ps2-recomp-library").is_file())
        run.step("install_skills --copy --force (refresh)", [py, installer, "--copy", "--force", str(target)], LIB)
        run.step("install_skills --remove (copies)", [py, installer, "--remove", str(target)], LIB)
        run.check("install_skills: copies removed", not skill.exists())
    finally:
        if args.keep:
            print(f"kept {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)

    if args.list:
        return 0
    print(f"\n{run.passed} passed, {len(run.failed)} failed, {len(run.skipped)} skipped")
    for item in run.skipped:
        print(f"  skipped: {item}")
    for item in run.failed:
        print(f"  FAILED: {item}")
    return 1 if run.failed else 0


if __name__ == "__main__":
    sys.exit(main())
