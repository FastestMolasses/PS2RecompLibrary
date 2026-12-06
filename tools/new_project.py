#!/usr/bin/env python3
"""Scaffold a new PS2 decomp or port repository from this library.

Status: generic (library-internal). Copies; nothing in the new repo links back here.

    python3 tools/new_project.py --name "Game Title" --serial SLUS-12345 \\
        --dest ~/Developer/game-decomp                 # the matching decomp (default)
    python3 tools/new_project.py --kind port --name "Game Title" --serial SLUS-12345 \\
        --dest ~/Developer/game-port --decomp-repo game-decomp

What lands in the new folder
  decomp: CLAUDE.md, .gitignore, ps2project.toml, config/ (splat yaml, linker script
          skeleton, symbol list, objdiff config, asm prelude, the emulator fork's
          per-game profile with placeholder addresses: the fork's `profile discover`
          drafts the real ones once the game runs), docker/ (toolchain image
          files), docs/ (hand-off, index, progress, findings, curiosities, near-miss
          registry, pipeline costs, per-overlay skeleton, lane briefs), the orchestrator
          skill, and tools/ (common, decomp, overlay, match, agents, emulator, iop,
          services, repack, assets, gs, testing).
  port:   CLAUDE.md, .gitignore, docs/ (finish line, launcher options, fidelity
          features, profiles, per-area skeleton), Makefile.reference, tools/ (common,
          agents, oracle, eefloat, testing, gs, audio, iop, services, emulator) and the
          runtime code under runtime/ (the same layout as the library, so tool defaults hold).

It fills in the game name, serial and repo names; every other <PLACEHOLDER> is left
for you to replace after the day-one decisions (START_HERE.md, section 0). It refuses
to write into a folder that already has files unless --force is given, and it never
overwrites an existing file.

Nothing disc-derived is involved: the new repo starts with only original code,
templates and tooling. Put the user's own disc image where ps2project.toml says.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent

DECOMP_DOCS = ["HANDOFF.md", "INDEX.md", "PROGRESS.md", "FINDINGS.md", "CURIOSITIES.md",
               "NEARMISS.md", "PIPELINE_PERF.md", "AREA_OVERLAY.md", "LIBRARY_INBOX.md"]
PORT_DOCS = ["HANDOFF.md", "INDEX.md", "FINISH_LINE.md", "LAUNCHER_OPTIONS.md",
             "FIDELITY_FEATURES.md", "PORT_PROFILES.md", "AREA_PORT.md", "LIBRARY_INBOX.md"]
# Folders travel with the folders they import from (assets -> gs, emulator, testing;
# services -> emulator; emulator/port_side_reference -> iop, services).
DECOMP_TOOLS = ["common", "decomp", "overlay", "match", "agents", "emulator", "iop",
                "services", "repack", "assets", "gs", "testing"]
PORT_TOOLS = ["common", "agents", "oracle", "eefloat", "testing", "gs", "audio", "iop",
              "services", "emulator"]
SKIP_NAMES = {"__pycache__", ".DS_Store"}
TEXT_SUFFIXES = {".md", ".toml", ".yaml", ".yml", ".txt", ".json", ".inc", ".lcf", ".sh",
                 ".template", ".reference", ""}


class Plan:
    def __init__(self, dest: Path, subs: dict[str, str], dry: bool):
        self.dest, self.subs, self.dry = dest, subs, dry
        self.written: list[str] = []
        self.skipped: list[str] = []

    def _fill(self, text: str) -> str:
        for key, value in self.subs.items():
            text = text.replace(key, value)
        return text

    def file(self, src: Path, rel: str) -> None:
        if not src.is_file():
            self.skipped.append(f"{rel} (missing in library: {src.relative_to(LIB)})")
            return
        out = self.dest / rel
        if out.exists():
            self.skipped.append(f"{rel} (exists)")
            return
        self.written.append(rel)
        if self.dry:
            return
        out.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix in TEXT_SUFFIXES and src.name != "Makefile.reference":
            try:
                out.write_text(self._fill(src.read_text(encoding="utf-8")), encoding="utf-8")
                shutil.copymode(src, out)
                return
            except UnicodeDecodeError:
                pass
        shutil.copy2(src, out)

    def tree(self, src: Path, rel: str) -> None:
        if not src.is_dir():
            self.skipped.append(f"{rel}/ (missing in library)")
            return
        for p in sorted(src.rglob("*")):
            if p.is_file() and not (set(p.relative_to(src).parts) & SKIP_NAMES):
                self.file(p, f"{rel}/{p.relative_to(src).as_posix()}")


def grant_library_access(dest: Path) -> None:
    """Let Claude Code sessions in `dest` use the library folder (opt-in, local only).

    Writes `permissions.additionalDirectories` into .claude/settings.local.json (a
    per-machine file Claude Code keeps out of git) and links the library skills into
    .claude/skills. Existing settings are merged, never replaced.
    """
    import json
    import subprocess

    settings = dest / ".claude" / "settings.local.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if settings.is_file():
        try:
            data = json.loads(settings.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            print(f"left {settings} alone (not valid JSON); add the library folder by hand")
            data = None
    if data is not None:
        dirs = data.setdefault("permissions", {}).setdefault("additionalDirectories", [])
        if str(LIB) not in dirs:
            dirs.append(str(LIB))
        settings.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"library access: {settings} lists {LIB}")
    subprocess.run([sys.executable, str(LIB / "tools" / "install_skills.py"), str(dest)], check=False)


def set_toml_value(text: str, key: str, value: str) -> str:
    """Fill an empty `key = ""` line in the template config (first match only)."""
    pattern = re.compile(rf'^({re.escape(key)}\s*=\s*)""', re.M)
    return pattern.sub(lambda m: f'{m.group(1)}"{value}"', text, count=1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--name", required=True, help="game title")
    ap.add_argument("--serial", required=True, help="regional serial, e.g. SLUS-12345")
    ap.add_argument("--dest", required=True, help="folder to create")
    ap.add_argument("--kind", choices=["decomp", "port"], default="decomp")
    ap.add_argument("--decomp-repo", default=None, help="sibling decomp repo folder name")
    ap.add_argument("--port-repo", default=None, help="sibling port repo folder name")
    ap.add_argument("--force", action="store_true", help="allow a non-empty destination")
    ap.add_argument("--library-access", action="store_true",
                    help="also write .claude/settings.local.json so sessions in the new "
                         "project may read and write the library folder, and link the "
                         "library's skills into the project")
    ap.add_argument("--dry-run", action="store_true", help="list what would be written")
    args = ap.parse_args()

    dest = Path(args.dest).expanduser().resolve()
    if LIB in dest.parents or dest == LIB:
        sys.exit("refusing to scaffold inside the library itself")
    if dest.exists() and any(dest.iterdir()) and not args.force:
        sys.exit(f"{dest} is not empty (use --force to add missing files only)")

    slug = re.sub(r"[^a-z0-9]+", "-", args.name.lower()).strip("-")
    decomp_repo = args.decomp_repo or (dest.name if args.kind == "decomp" else f"{slug}-decomp")
    port_repo = args.port_repo or (dest.name if args.kind == "port" else f"{slug}-port")
    subs = {
        "<GAME>": args.name,
        "<SERIAL>": args.serial,
        "<PATH TO LIBRARY>": str(LIB).replace(str(Path.home()), "~"),
        "<PORT REPO>": port_repo,
        "<DECOMP REPO>": decomp_repo,
    }
    plan = Plan(dest, subs, args.dry_run)
    t = LIB / "templates"

    if args.kind == "decomp":
        plan.file(t / "project/CLAUDE.decomp.md", "CLAUDE.md")
        plan.file(t / "project/gitignore.decomp", ".gitignore")
        plan.file(t / "config/ps2project.toml", "ps2project.toml")
        for name in ("splat.yaml", "linker_script.lcf", "symbol_addrs.txt",
                     "asm_prelude.inc", "objdiff.json", "pcsx2-agent-profile.json", "README.md"):
            plan.file(t / "config" / name, f"config/{name}")
        plan.tree(t / "config/toolchain", "docker")
        for name in DECOMP_DOCS:
            plan.file(t / "project/docs" / name, f"docs/{name}")
        tools = DECOMP_TOOLS
    else:
        plan.file(t / "project/CLAUDE.port.md", "CLAUDE.md")
        plan.file(t / "project/gitignore.port", ".gitignore")
        plan.file(t / "config/ps2project.toml", "ps2project.toml")
        plan.file(t / "config/port/Makefile.reference", "Makefile.reference")
        for name in PORT_DOCS:
            plan.file(t / "project/docs" / name, f"docs/{name}")
        # Same relative layout as the library, so tool defaults (tools/eefloat -> runtime/eefloat)
        # work unchanged; move it later and point the tools at it in ps2project.toml.
        plan.tree(LIB / "runtime", "runtime")
        tools = PORT_TOOLS

    plan.tree(t / "briefs", "docs/briefs")
    plan.tree(t / "skills/orchestrator", ".claude/skills/orchestrator")
    for group in tools:
        plan.tree(LIB / "tools" / group, f"tools/{group}")

    if not args.dry_run:
        cfg = dest / "ps2project.toml"
        if cfg.is_file() and "ps2project.toml" in plan.written:
            text = set_toml_value(cfg.read_text(encoding="utf-8"), "name", args.name)
            text = set_toml_value(text, "serial", args.serial)
            cfg.write_text(text, encoding="utf-8")
        for folder in ("iso", "src", "build"):
            (dest / folder).mkdir(exist_ok=True)
        if args.library_access:
            grant_library_access(dest)

    verb = "would write" if args.dry_run else "wrote"
    print(f"{verb} {len(plan.written)} files under {dest}")
    by_top: dict[str, int] = {}
    for rel in plan.written:
        top = rel.split("/", 2)
        key = "/".join(top[:2]) if top[0] in ("tools", "runtime", "docs", ".claude") and len(top) > 2 else top[0]
        by_top[key] = by_top.get(key, 0) + 1
    for key in sorted(by_top):
        print(f"  {by_top[key]:4d}  {key}")
    if plan.skipped:
        print(f"skipped {len(plan.skipped)}:")
        for item in plan.skipped[:20]:
            print(f"  {item}")
    print("""
next:
  1. git init; check `git status` shows nothing disc-derived.
  2. Ask the user the day-one questions (library START_HERE.md, section 0) and replace
     every remaining <PLACEHOLDER> in CLAUDE.md and docs/.
  3. Fill ps2project.toml: pin the target (serial, hashes, load address, entry, gp).
  4. Copied tools are marked generic / needs-config / reference in each folder README;
     needs-config tools have not run on a second game: prove each on its first use.
  5. Let sessions here use the library (skills + folder access): re-run with
     --library-access --force, or see the library's USING.md for the other ways.
  6. A decomp's config/pcsx2-agent-profile.json holds placeholder addresses. Once the
     emulator fork runs the game, draft the real ones with its `profile discover`
     and check every value by hand: the draft's tick PC is usually right, its counters
     and pad word are leads (library START_HERE.md, "The emulator").
  7. Record the original from power-on from the first day, with the fork's own
     boot-rooted recording; the recorders under tools/emulator make state-rooted takes
     (the first project's legacy path).""")
    return 0


if __name__ == "__main__":
    sys.exit(main())
