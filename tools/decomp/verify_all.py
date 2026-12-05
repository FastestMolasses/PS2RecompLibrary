#!/usr/bin/env python3
# Origin: <decomp>/tools/verify_all.py @ edcd99d9
# Status: needs-config
# Adapt: the three core stages (boot-elf, overlays, match) are kept; Extermination's
#        asset stages (glTF export round-trip, animation decoder self-test, emulator
#        save-state GS offset cross-check) became config-defined stages
#        ([[tool.verify_all.stage]]). New here: --strict / strict = true (a skipped
#        stage fails), the expected-object coverage pre-check, and the load-size
#        check of the boot-elf stage. Untested on a second game. The source gained
#        its own opt-in --strict in 0183ab84 (there the coverage check runs only
#        under --strict and FAILS; here it always runs and SKIPS, which --strict
#        turns into a failure: same outcome for a quoted run).
"""verify_all.py — one-command regression gate for a PS2 matching decomp.

Runs the verification stages and prints a per-stage PASS/FAIL/SKIP table with one
exit code (0 = nothing failed, 1 = a failure). Run it after any change to the build
pipeline, the symbol map, a source file (comment-only edits included: stub markers
are syntax) or the asset tools.

Stage table (core stages; each can be left out with --only / --no-container):

  boot-elf   [container]  fill_unmatched --clean + link.py --no-fill; the rebuilt
                          boot ELF's loadable bytes must equal the original's, over
                          the original's full load size, and every pinned local
                          .rodata must sit at its original address.
  overlays   [container]  build every runtime overlay; N/N must be byte-identical.
                          Skipped when ps2project.toml has no [overlays] table.
  match      [host]       objdiff report over a FRESH unit list (never the cached
                          objdiff.json); matched_code_percent must not fall below
                          the floor. It measures the objects already in build/obj
                          and build/expected: run `build.py build` first.

Project stages come from ps2project.toml, in file order, after the core ones:

  [[tool.verify_all.stage]]
  name      = "selftest"
  cmd       = ["{python}", "tools/my_decoder.py", "--selftest"]   # argv; {python} = this interpreter
  container = false            # true: run `sh -c "<cmd joined>"` in the toolchain container
  requires  = ["extract/sample.bin"]   # any path missing -> SKIP
  pass_regex = ""              # optional: stdout must match (default: exit status 0)
  timeout   = 600

Good project stages are cheap proofs that an asset tool still round-trips (an
exporter whose output a strict parser accepts, a decoder self-test, two independent
derivations of the same offset agreeing on a real capture).

Options in [tool.verify_all]: match_floor (95.0), strict (false), fill_jobs,
overlay_build ("tools/overlay/build.py"), compile_overlays (false: when true the
overlay stage first runs compile_overlay_src.py --all, otherwise edited overlay C is
NOT recompiled by the gate).

Usage:
    .venv/bin/python tools/decomp/verify_all.py
    .venv/bin/python tools/decomp/verify_all.py --no-container      # host stages only
    .venv/bin/python tools/decomp/verify_all.py --only match,selftest
    .venv/bin/python tools/decomp/verify_all.py --match-floor 96.0 --strict

A SKIP is an untested claim. Use --strict (or strict = true) for any run whose
result you will quote or commit on.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _project import P  # noqa: E402
from build import objdiff_config  # noqa: E402

ROOT = P.root
OBJDIFF_CLI = P.objdiff_cli
VENV_PY = Path(sys.executable)
_T = P.tool("verify_all")

# ANSI (only if stdout is a tty).
_TTY = sys.stdout.isatty()
def _c(code: str, s: str) -> str:
    return f"\033[{code}m{s}\033[0m" if _TTY else s
GREEN = lambda s: _c("32", s)
RED   = lambda s: _c("31", s)
DIM   = lambda s: _c("2", s)


class Stage:
    def __init__(self, name: str, container: bool):
        self.name = name
        self.container = container
        self.ok: bool | None = None
        self.detail = ""
        self.secs = 0.0


# fill_unmatched's assembler jobs (Extermination: 146 s with one job, 32 s with 8,
# the same objects). VERIFY_FILL_JOBS=1 restores one job.
FILL_JOBS = (int(os.environ.get("VERIFY_FILL_JOBS", "0") or 0) or int(_T.get("fill_jobs", 0) or 0)
             or max(1, min(8, (os.cpu_count() or 4) - 2)))


def _tools_rel() -> str:
    """This folder relative to the project root (the container sees the root at /work)."""
    try:
        return Path(__file__).resolve().parent.relative_to(ROOT).as_posix()
    except ValueError:
        return "tools/decomp"


def container_sh(script: str, timeout: int = 900, cpus: int | None = None) -> subprocess.CompletedProcess:
    """Run a shell script inside the toolchain container, repo bind-mounted."""
    return subprocess.run(P.container_argv(script, cpus), capture_output=True, text=True,
                          timeout=timeout)


# ---------------------------------------------------------------- boot-elf

def run_boot_elf(st: Stage) -> None:
    """fill + link inside the container; assert byte-identical loadable region.

    `--clean` on the fill is the point of the gate: every filler object is rebuilt,
    so a stale object or an edit to the force lists cannot hide. The single retry
    covers an intermittent EDEADLK seen when the bind mount held cloud-evicted
    (dataless) files; keep build trees out of synced folders.
    """
    tools = _tools_rel()
    for attempt in range(2):
        r = container_sh(
            f"python3 {tools}/fill_unmatched.py --clean --jobs {FILL_JOBS} 2>&1 | tail -2",
            cpus=FILL_JOBS)
        if "Resource deadlock" not in r.stdout:
            break
        time.sleep(1)
    r = container_sh(
        f"python3 {tools}/link.py --no-fill 2>&1 | grep -E '(PASS|FAIL|verify)'")
    out = r.stdout
    # link.py also prints "[verify] FAIL" when a pinned local .rodata table is
    # not at its original address (check_pinned_map); either failure fails.
    m = re.search(r"PASS — (0x[0-9a-f]+) loadable bytes are identical", out)
    if not m or "FAIL" in out:
        st.ok = False
        st.detail = (out.strip().splitlines() or ["link produced no verify line"])[-1]
        return
    # link.py compares min(linked, original) bytes; a short link must not pass.
    compared = int(m.group(1), 16)
    try:
        want = P.load_filesz
    except Exception as exc:  # noqa: BLE001
        st.ok = False
        st.detail = f"cannot determine the original load size: {exc}"[:160]
        return
    if compared != want:
        st.ok = False
        st.detail = f"compared 0x{compared:x} bytes, the original loads 0x{want:x}"
        return
    st.ok = True
    st.detail = f"boot ELF byte-identical (0x{compared:x} loadable bytes)"


# ---------------------------------------------------------------- overlays

def run_overlays(st: Stage) -> None:
    if not P.get("overlays"):
        st.ok = None
        st.detail = "skipped (no [overlays] table in ps2project.toml)"
        return
    build_py = str(_T.get("overlay_build", "tools/overlay/build.py"))
    pre = ""
    if _T.get("compile_overlays", False):
        pre = f"python3 {Path(build_py).parent.as_posix()}/compile_overlay_src.py --all >/dev/null 2>&1; "
    r = container_sh(
        f"{pre}python3 {build_py} --all --no-extract --no-yaml --no-splat 2>&1 | tail -25")
    passed = None
    for line in r.stdout.splitlines():
        line = line.strip()
        if line.endswith("overlays passed"):
            passed = line
    m = re.match(r"(\d+)/(\d+) overlays passed", passed or "")
    names = P.get("overlays.names")
    if m and m.group(1) == m.group(2) and int(m.group(2)) > 0 and (
            not names or int(m.group(2)) == len(names)):
        st.ok = True
        st.detail = passed
    else:
        st.ok = False
        st.detail = passed or "no overlay summary line found"


# ---------------------------------------------------------------- match

def run_match(st: Stage, floor: float) -> None:
    """objdiff report; assert matched_code_percent >= floor."""
    if not OBJDIFF_CLI.exists():
        st.ok = None
        st.detail = f"skipped (objdiff-cli not at {OBJDIFF_CLI})"
        return
    expected = ROOT / "build" / "expected"
    obj = ROOT / "build" / "obj"
    if not (expected.is_dir() and any(expected.glob("*.o"))
            and obj.is_dir() and any(obj.glob("*.o"))):
        st.ok = None
        st.detail = "skipped (no build/expected+obj — run build.py build first)"
        return
    out_json = ROOT / "scratch" / "verify_report.json"
    out_json.parent.mkdir(exist_ok=True)
    report_project = ROOT / "build" / "verify_objdiff"
    report_project.mkdir(parents=True, exist_ok=True)
    # A fresh, isolated configuration: a unit that became a stub or NEARMISS must
    # drop out even while old objects and an interactive objdiff.json still exist.
    cfg = objdiff_config(absolute_paths=True)
    # Expected-object coverage: `as` deletes its output on error, so a unit that
    # fails to assemble silently loses its target object.
    missing = [u["name"] for u in cfg["units"]
               if not (Path(u["target_path"]).exists() and Path(u["base_path"]).exists())]
    if missing:
        st.ok = None
        st.detail = (f"skipped ({len(missing)} of {len(cfg['units'])} unit(s) lack an object, "
                     f"e.g. {missing[0]} — run build.py build)")
        return
    (report_project / "objdiff.json").write_text(json.dumps(cfg, indent=2)+"\n")
    r = subprocess.run(
        [str(OBJDIFF_CLI), "report", "generate", "-p", str(report_project),
         "-o", str(out_json)],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        msg = (r.stderr or r.stdout)
        # A missing .o means build/expected or build/obj is stale vs the current
        # unit list (e.g. after a rename + splat re-segment): rebuild first.
        if "No such file" in msg or "os error 2" in msg:
            st.ok = None
            st.detail = ("skipped (build/expected stale vs the unit list — "
                         "run build.py build)")
        else:
            st.ok = False
            st.detail = msg.strip().splitlines()[-1][:120]
        return
    m = json.loads(out_json.read_text())["measures"]
    pct = m.get("matched_code_percent", 0.0)
    fn = m.get("matched_functions", 0)
    tot = m.get("total_functions", 0)
    st.ok = pct >= floor
    st.detail = (f"matched_code {pct:.2f}% (floor {floor:.1f}), "
                 f"functions {fn}/{tot}")


# ---------------------------------------------------------------- project stages

def run_project_stage(st: Stage, spec: dict) -> None:
    for need in spec.get("requires", []):
        if not (ROOT / str(need)).exists():
            st.ok = None
            st.detail = f"skipped ({need} is absent)"
            return
    argv = [str(a).replace("{python}", str(VENV_PY)) for a in spec.get("cmd", [])]
    if not argv:
        st.ok = False
        st.detail = "stage has no cmd"
        return
    timeout = int(spec.get("timeout", 600))
    if spec.get("container", False):
        r = container_sh(" ".join(argv), timeout=timeout)
    else:
        r = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    text = (r.stdout or "") + (r.stderr or "")
    pat = str(spec.get("pass_regex", "") or "")
    st.ok = (r.returncode == 0) if not pat else bool(re.search(pat, text))
    lines = text.strip().splitlines()
    st.detail = (lines[-1][:120] if lines else ("ok" if st.ok else "failed with no output"))


CORE = ["boot-elf", "overlays", "match"]
CORE_CONTAINER = {"boot-elf": True, "overlays": True, "match": False}


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--no-container", action="store_true",
                   help="skip the container stages")
    p.add_argument("--only", help="comma-separated stage list to run")
    p.add_argument("--match-floor", type=float, default=float(_T.get("match_floor", 95.0)),
                   help="fail if matched_code_percent drops below this")
    p.add_argument("--strict", action="store_true", default=bool(_T.get("strict", False)),
                   help="a skipped stage counts as a failure")
    args = p.parse_args(argv)

    project = {str(s.get("name")): s for s in _T.get("stage", [])}
    order = CORE + [n for n in project if n not in CORE]
    if args.only:
        want = {s.strip() for s in args.only.split(",")}
        unknown = want - set(order)
        if unknown:
            p.error(f"unknown stage(s): {', '.join(sorted(unknown))}")
        order = [s for s in order if s in want]

    stages = []
    for name in order:
        is_container = CORE_CONTAINER.get(name, bool(project.get(name, {}).get("container", False)))
        if args.no_container and is_container:
            continue
        if name == "overlays" and not P.get("overlays"):
            # No [overlays] table = the game loads no code at run time. That is a fact
            # about the game, not an untested claim: the stage does not exist, so
            # --strict (a skip fails) still passes. Asked for by name, it still skips.
            if not (args.only and "overlays" in {s.strip() for s in args.only.split(",")}):
                print(DIM("[n/a] overlays: no [overlays] table in ps2project.toml "
                          "(the game has no run-time modules)"), flush=True)
                continue
        stages.append(Stage(name, is_container))

    for st in stages:
        t0 = time.time()
        print(DIM(f"[run] {st.name} ..."), flush=True)
        try:
            if st.name == "match":
                run_match(st, args.match_floor)
            elif st.name == "boot-elf":
                run_boot_elf(st)
            elif st.name == "overlays":
                run_overlays(st)
            else:
                run_project_stage(st, project[st.name])
        except Exception as e:  # noqa: BLE001
            st.ok = False
            st.detail = f"exception: {e}"[:160]
        st.secs = time.time() - t0

    print()
    print("=" * 72)
    print("  verify_all summary" + ("  (strict: a skip fails)" if args.strict else ""))
    print("=" * 72)
    any_fail = False
    for st in stages:
        if st.ok is True:
            tag = GREEN("PASS")
        elif st.ok is None:
            tag = RED("SKIP") if args.strict else DIM("SKIP")
            any_fail = any_fail or args.strict
        else:
            tag = RED("FAIL")
            any_fail = True
        print(f"  {st.name:<10} {tag}  {st.detail}  {DIM(f'({st.secs:.1f}s)')}")
    print("=" * 72)
    if any_fail:
        print(RED("  RESULT: FAIL — see failing stage(s) above"))
        return 1
    print(GREEN("  RESULT: all checks passed"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
