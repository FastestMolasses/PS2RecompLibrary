#!/usr/bin/env python3
"""setup_assets.py - make every asset a native port needs from the player's own disc image, in one command.

Origin: extermination-recomp/tools/setup_assets.py @ bf0e9d25
Status: needs-config (the first project's one-command setup, generalized: every game name,
        path, hash and preparation step moved to [tool.setup_assets] in ps2project.toml;
        tests/test_setup_assets.py runs it on a synthetic ISO9660 image and a made-up
        recipe; untested on a second game)
Adapt:  write [tool.setup_assets] (keys below), generate the recipe (build_asset_recipe.py)
        and the required list (tools/testing/openlog), then run it on an empty checkout.

    python3 tools/setup_assets.py --disc /path/to/game.iso

Reads only the disc image it is given and writes only into the project's ignored folders
(the assets tree, the logs, and whatever the configured preparation writes in a sibling
checkout). No emulator and no capture is involved: that is the point of the tool
(knowledge/assets/disc_only_assets.md).

What it does, in order:
  1. checks the image: an ISO9660 disc whose boot ELF (SYSTEM.CNF's, or [target]
     boot_elf_name) has the pinned [target] boot_elf_sha1;
  2. prepares, once each (a step is skipped when its `done_when` path exists): writes the
     boot ELF where the exporters read it, links the image under the name they expect,
     copies whole disc folders out, runs preparation commands (archive unpackers) with
     disc files copied to a temporary folder, and makes a Python environment with the
     exporters' packages;
  3. runs every step of the recipe in its order (each logged to <logs>/<step>.log);
  4. checks that every file of the required list exists (the files a whole playthrough
     opens), and runs the optional `stamp` command (an asset freshness record).

Configuration (ps2project.toml of the port; paths relative to the config's folder):

    [tool.setup_assets]
    recipe     = "tools/asset_recipe.json"   # {"steps": [{name, cwd, cmd, outputs}]}, generated
    required   = "tools/asset_required.txt"  # one path per line, '#' comments; optional
    logs       = "build/setup_assets"
    assets_dir = "assets"
    elf_dest   = "../game-decomp/config/BOOT.ELF"   # where the boot ELF is written; optional
    iso_link   = "../game-decomp/game.iso"          # a link to the image; optional
    venv       = "../game-decomp/.venv"             # "python3" in a step runs this env's python;
    packages   = ["numpy"]                          #   made with these packages when missing
    stamp      = ["python3", "tools/asset_freshness.py", "stamp"]   # optional, after a full run
    [tool.setup_assets.cwd]                         # a step's "cwd" word -> folder
    decomp     = "../game-decomp"                   # (default for a missing word: the config folder)
    [[tool.setup_assets.copy_dir]]                  # a whole disc folder, files only
    disc       = "OVERLAY"
    dest       = "../game-decomp/extract/OVERLAY"
    [[tool.setup_assets.prepare]]                   # a command over disc files
    name       = "extract"
    done_when  = "../game-decomp/extract/manifest.txt"
    from_disc  = ["DATA/INDEX.IDX", "DATA/DATA.DAT"]     # copied into {tmp}/<file name>
    cwd        = "decomp"
    cmd        = ["python3", "tools/extract_data.py", "--index", "{tmp}/INDEX.IDX",
                  "--data", "{tmp}/DATA.DAT", "--out", "extract"]

Options:
  --list             print the steps and exit
  --from NAME        start at step NAME (after a failure; earlier steps' files are kept)
  --only NAME        run one step
  --skip-setup       skip steps 1 and 2
  --keep-going       run every step even after a failure; list the failures at the end
  --elf FILE         use this boot ELF instead of the disc's (an image whose ELF was
                     rebuilt by the repack tools); it must still have the pinned hash

Pure Python 3.11, no mounting (the ISO9660 reader is tools/common/pin_target.py's). The
first project ran it on macOS only; here it is tested on synthetic data on every CI
system. Windows: a link to the image needs developer mode or falls back to a hard link
(same volume), else the tool asks for a copy. Plain 2048-byte-sector .iso only (convert a
.bin/.cue first).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "common"))
import pin_target  # noqa: E402  (ISO9660 reader, SYSTEM.CNF parser)
import ps2project  # noqa: E402

COPY_BLOCK = 1 << 22


class StepFailed(Exception):
    pass


def say(msg: str) -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------------------
# The disc image (ISO9660, read-only)

class Disc:
    def __init__(self, path: Path):
        self.path = path
        try:
            with path.open("rb") as fh:
                self.files = {k.upper(): v for k, v in pin_target.iso_tree(fh).items()}
        except pin_target.TargetError as e:
            raise SystemExit(f"{path}: {e}")

    def entry(self, name: str) -> tuple[int, int]:
        key = name.strip("/").upper()
        if key not in self.files:
            raise SystemExit(f"{self.path}: /{name.strip('/')} is not on this disc; is it the right game?")
        return self.files[key]

    def listdir(self, folder: str) -> list[str]:
        prefix = folder.strip("/").upper() + "/"
        return sorted(k[len(prefix):] for k in self.files if k.startswith(prefix) and "/" not in k[len(prefix):])

    def read(self, name: str) -> bytes:
        with self.path.open("rb") as fh:
            data = pin_target.read_file(fh, self.entry(name))
        if len(data) != self.entry(name)[1]:
            raise SystemExit(f"{self.path}: truncated at /{name}")
        return data

    def copy(self, name: str, dest: Path) -> None:
        lba, left = self.entry(name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("rb") as src, dest.open("wb") as out:
            src.seek(lba * pin_target.SECTOR)
            while left:
                block = src.read(min(left, COPY_BLOCK))
                if not block:
                    raise SystemExit(f"{self.path}: truncated at /{name}")
                out.write(block)
                left -= len(block)

    def boot_name(self, configured: str) -> str:
        if configured:
            return configured
        boot = pin_target.parse_system_cnf(self.read("SYSTEM.CNF").decode("ascii", "replace"))["boot_file"]
        if not boot:
            raise SystemExit("SYSTEM.CNF names no BOOT2 file; set [target] boot_elf_name")
        return boot


# ---------------------------------------------------------------------------
# Configuration

class Setup:
    def __init__(self, cfg: ps2project.Project):
        self.cfg = cfg
        self.root = cfg.root
        t = cfg.tool("setup_assets")
        self.t = t
        self.recipe = self.at(t.get("recipe", "tools/asset_recipe.json"))
        self.required = self.at(t["required"]) if t.get("required") else None
        self.logs = self.at(t.get("logs", "build/setup_assets"))
        self.assets = self.at(t.get("assets_dir", "assets"))
        self.cwds = {k: self.at(v) for k, v in t.get("cwd", {}).items()}
        self.venv = self.at(t["venv"]) if t.get("venv") else None
        self.sha1 = str(cfg.target.get("boot_elf_sha1") or "").lower()

    def at(self, rel: str) -> Path:
        p = Path(os.path.expanduser(str(rel)))
        return p if p.is_absolute() else (self.root / p).resolve()

    def python(self) -> str:
        if not self.venv:
            return sys.executable
        sub = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
        return str(self.venv / sub[0] / sub[1])

    def cwd(self, word: str | None) -> Path:
        if not word or word in ("port", "."):
            return self.root
        if word not in self.cwds:
            raise SystemExit(f"step cwd '{word}' is not in [tool.setup_assets.cwd]")
        return self.cwds[word]

    def command(self, cmd: list[str], tmp: str = "") -> list[str]:
        out = [self.python() if c in ("python3", "python") and i == 0 else c for i, c in enumerate(cmd)]
        return [c.replace("{tmp}", tmp) for c in out]


def run(cmd: list[str], cwd: Path, log: Path) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as out:
        out.write(f"$ {' '.join(map(str, cmd))}  (in {cwd})\n")
        out.flush()
        try:
            rc = subprocess.run(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT).returncode
        except OSError as e:
            out.write(f"{e}\n")
            rc = 127
    if rc:
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
        raise StepFailed("\n".join(tail))


def prepare(s: Setup, disc: Disc, elf: bytes) -> None:
    t = s.t
    if t.get("elf_dest"):
        dest = s.at(t["elf_dest"])
        if not dest.is_file() or hashlib.sha1(dest.read_bytes()).hexdigest() != s.sha1:
            say(f"setup: writing the boot ELF to {dest}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(elf)
    if t.get("iso_link"):
        link = s.at(t["iso_link"])
        if not link.exists():
            say(f"setup: linking {link} -> {disc.path}")
            link.parent.mkdir(parents=True, exist_ok=True)
            try:
                link.symlink_to(disc.path)
            except OSError:
                try:
                    os.link(disc.path, link)
                except OSError:
                    raise SystemExit(f"could not link {link} to {disc.path}; copy the image there and rerun")
    for item in t.get("copy_dir", []):
        dest = s.at(item["dest"])
        names = disc.listdir(item["disc"])
        have = {p.name.upper() for p in dest.iterdir()} if dest.is_dir() else set()
        if not set(names) <= have:
            say(f"setup: copying {len(names)} files of /{item['disc']} into {dest}")
            for name in names:
                disc.copy(f"{item['disc']}/{name}", dest / name)
    for item in t.get("prepare", []):
        if item.get("done_when") and s.at(item["done_when"]).exists():
            continue
        say(f"setup: {item['name']}")
        cwd = s.cwd(item.get("cwd"))
        with tempfile.TemporaryDirectory(dir=cwd) as tmp:
            for name in item.get("from_disc", []):
                disc.copy(name, Path(tmp) / Path(name).name)
            run(s.command(item["cmd"], tmp), cwd, s.logs / f"setup_{item['name']}.log")
    if s.venv and not Path(s.python()).is_file():
        say(f"setup: making the Python environment {s.venv} (needs the internet once)")
        log = s.logs / "venv.log"
        run([sys.executable, "-m", "venv", str(s.venv)], s.root, log)
        if t.get("packages"):
            run([s.python(), "-m", "pip", "install", "-q", *t["packages"]], s.root, log)


def load_recipe(s: Setup) -> list[dict]:
    if not s.recipe.is_file():
        raise SystemExit(f"{s.recipe} is missing (build_asset_recipe.py writes it)")
    return json.loads(s.recipe.read_text(encoding="utf-8"))["steps"]


def missing_required(s: Setup) -> list[str]:
    if not s.required or not s.required.is_file():
        return []
    out = []
    for line in s.required.read_text(encoding="utf-8").splitlines():
        rel = line.strip()
        if rel and not rel.startswith("#") and not (s.root / rel).exists():
            out.append(rel)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--disc", type=Path, help="your own disc image (.iso)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--from", dest="start")
    ap.add_argument("--only")
    ap.add_argument("--skip-setup", action="store_true")
    ap.add_argument("--keep-going", action="store_true")
    ap.add_argument("--elf", type=Path, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    s = Setup(ps2project.load())
    steps = load_recipe(s)
    if a.list:
        for i, st in enumerate(steps, 1):
            print(f"{i:3d} {st['name']:40} ({st.get('cwd') or 'port'})")
        return 0
    if not a.skip_setup:
        if not a.disc:
            raise SystemExit("give your disc image: setup_assets.py --disc /path/to/game.iso")
        if not s.sha1:
            raise SystemExit("ps2project.toml: [target] boot_elf_sha1 is blank; pin it first (tools/common/pin_target.py)")
        disc = Disc(a.disc.expanduser().resolve())
        name = disc.boot_name(str(s.cfg.target.get("boot_elf_name") or ""))
        elf = a.elf.expanduser().read_bytes() if a.elf else disc.read(name)
        if hashlib.sha1(elf).hexdigest() != s.sha1:
            raise SystemExit(f"this disc's {name} is not the pinned boot ELF ([target] boot_elf_sha1): "
                             "the port is built for one release, unmodified")
        s.logs.mkdir(parents=True, exist_ok=True)
        prepare(s, disc, elf)
    names = [st["name"] for st in steps]
    for want in (a.start, a.only):
        if want and want not in names:
            raise SystemExit(f"no step named {want}; --list shows them")
    if a.only:
        steps = [st for st in steps if st["name"] == a.only]
    elif a.start:
        steps = steps[names.index(a.start):]
    s.assets.mkdir(parents=True, exist_ok=True)
    t0, failed = time.time(), []
    for i, st in enumerate(steps, 1):
        say(f"[{i}/{len(steps)}] {st['name']}")
        log = s.logs / f"{st['name']}.log"
        if log.exists():
            log.unlink()
        try:
            run(s.command(st["cmd"]), s.cwd(st.get("cwd")), log)
        except StepFailed as e:
            say(f"\nStep {st['name']} failed. The end of its log ({log}):\n{e}\n")
            if not a.keep_going:
                say(f"After fixing the cause, continue with: setup_assets.py --skip-setup --from {st['name']}")
                return 1
            failed.append(st["name"])
    if failed:
        say(f"\n{len(failed)} steps failed: {' '.join(failed)}")
    missing = missing_required(s)
    if missing:
        s.logs.mkdir(parents=True, exist_ok=True)
        (s.logs / "missing.txt").write_text("\n".join(missing) + "\n", encoding="utf-8")
        say(f"\n{len(missing)} files the game opens were not made, e.g. {missing[0]} "
            f"(all in {s.logs / 'missing.txt'})")
        return 1
    if failed:
        return 1
    if not a.only and s.t.get("stamp"):
        subprocess.run(s.command(s.t["stamp"]), cwd=s.root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    say(f"\nDone in {int(time.time() - t0) // 60} min.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
