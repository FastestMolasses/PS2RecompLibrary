"""tools/assets/pipeline/setup_assets.py and build_asset_recipe.py on a made-up project.

Status: generic (library-internal). A synthetic ISO9660 image (the builder of
test_pin_target.py), a ps2project.toml and a three-step recipe in a temp folder; no disc
data, no emulator.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from _util import load_tool, run_tool
from test_pin_target import make_elf, make_iso

R = load_tool("tools/assets/pipeline/build_asset_recipe.py")


def write_json(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")


class SetupAssetsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.port = self.work / "game-recomp"
        self.side = self.work / "game-decomp"
        self.port.mkdir()
        self.side.mkdir()
        elf = make_elf()
        self.iso = self.work / "game.iso"
        self.iso.write_bytes(make_iso(
            {"SYSTEM.CNF": b"BOOT2 = cdrom0:\\SLUS_999.99;1\r\n", "SLUS_999.99": elf, "DATA.DAT": b"\x55" * 5000},
            {"SOUND.IRX": b"\x7fELF" + b"\0" * 28, "PAD.IRX": b"\x7fELF" + b"\0" * 28}))
        sha1 = hashlib.sha1(elf).hexdigest()
        (self.port / "ps2project.toml").write_text(f'''
[target]
boot_elf_sha1 = "{sha1}"
[tool.setup_assets]
recipe   = "tools/asset_recipe.json"
required = "tools/asset_required.txt"
elf_dest = "../game-decomp/config/BOOT.ELF"
[tool.setup_assets.cwd]
decomp = "../game-decomp"
[[tool.setup_assets.copy_dir]]
disc = "MODULES"
dest = "../game-decomp/extract/MODULES"
[[tool.setup_assets.prepare]]
name      = "unpack"
done_when = "../game-decomp/extract/size.txt"
from_disc = ["DATA.DAT"]
cwd       = "decomp"
cmd       = ["python3", "-c", "import os,sys; os.makedirs('extract', exist_ok=True); open('extract/size.txt','w').write(str(os.path.getsize(sys.argv[1])))", "{{tmp}}/DATA.DAT"]
''', encoding="utf-8")
        step = lambda name, cwd, code, out: {"name": name, "cwd": cwd, "outputs": [out],
                                             "cmd": ["python3", "-c", code]}
        self.steps = [
            step("a", "port", "import os; os.makedirs('assets', exist_ok=True); open('assets/a.bin','wb').write(b'a')", "assets/a.bin"),
            step("b", "decomp", "open('../game-recomp/assets/b.bin','w').write(open('extract/size.txt').read())", "assets/b.bin"),
        ]
        write_json(self.port / "tools/asset_recipe.json", {"steps": self.steps})
        (self.port / "tools/asset_required.txt").write_text("# made up\nassets/a.bin\nassets/b.bin\n", encoding="utf-8")

    def run_setup(self, *args):
        return run_tool("tools/assets/pipeline/setup_assets.py", *args, cwd=self.port,
                        env={"PS2PROJECT": str(self.port)})

    def test_whole_run_from_the_disc(self):
        proc = self.run_setup("--disc", str(self.iso))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual((self.port / "assets/b.bin").read_text(encoding="utf-8"), "5000")
        self.assertTrue((self.side / "config/BOOT.ELF").is_file())
        self.assertEqual(sorted(p.name for p in (self.side / "extract/MODULES").iterdir()), ["PAD.IRX", "SOUND.IRX"])
        self.assertTrue((self.port / "build/setup_assets/b.log").is_file())

    def test_wrong_elf_is_refused(self):
        toml = self.port / "ps2project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace('boot_elf_sha1 = "', 'boot_elf_sha1 = "0'), encoding="utf-8")
        proc = self.run_setup("--disc", str(self.iso))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("pinned boot ELF", proc.stdout + proc.stderr)

    def test_missing_required_file_fails_and_is_listed(self):
        (self.port / "tools/asset_required.txt").write_text("assets/a.bin\nassets/never.bin\n", encoding="utf-8")
        proc = self.run_setup("--disc", str(self.iso))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("assets/never.bin", (self.port / "build/setup_assets/missing.txt").read_text(encoding="utf-8"))

    def test_failure_then_from(self):
        bad = dict(self.steps[1], cmd=["python3", "-c", "raise SystemExit(3)"])
        write_json(self.port / "tools/asset_recipe.json", {"steps": [self.steps[0], bad]})
        proc = self.run_setup("--disc", str(self.iso))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("--from b", proc.stdout)
        write_json(self.port / "tools/asset_recipe.json", {"steps": self.steps})
        proc = self.run_setup("--skip-setup", "--from", "b")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_list(self):
        proc = self.run_setup("--list")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("(decomp)", proc.stdout)


class ComposeTest(unittest.TestCase):
    def s(self, name, outputs=()):
        return {"name": name, "cwd": "port", "cmd": ["python3", f"tools/export_{name}.py"], "outputs": list(outputs)}

    def test_rules(self):
        base = [self.s("first", ["assets/first.bin"])]
        steps_map = {n: {"cmd": ["python3", f"tools/export_{n}.py"], "outputs": [f"assets/{n}.bin"]}
                     for n in ("first", "p", "split", "q", "late", "anchor")}
        rules = {"producers": {"split": ["tools/export_split_level.py"]},
                 "extra_before": {"split": [self.s("tex")]},
                 "move_before": {"q": "p"},
                 "move_after": {"split": "anchor"},
                 "extra_outputs": {"late": ["assets/late2.bin"]},
                 "extra": [{"after": "late", "steps": [self.s("hand")]}, {"after": None, "steps": [self.s("movie")]}]}
        steps = R.compose(base, steps_map, rules)
        self.assertEqual([s["name"] for s in steps],
                         ["first", "q", "p", "late", "hand", "anchor", "split_level", "tex", "split", "movie"])
        self.assertEqual(next(s for s in steps if s["name"] == "late")["outputs"], ["assets/late.bin", "assets/late2.bin"])

    def test_one_file_one_writer(self):
        with self.assertRaises(SystemExit):
            R.compose([self.s("first", ["assets/x.bin"])], {"other": {"cmd": [], "outputs": ["assets/x.bin"]}}, {})

    def test_duplicate_name(self):
        with self.assertRaises(SystemExit):
            R.compose([self.s("a")], {"b": {"cmd": [], "outputs": []}}, {"extra": [{"after": None, "steps": [self.s("a")]}]})

    def test_example_rules_parse(self):
        rules = json.loads((Path(R.__file__).parent / "asset_recipe_rules.example.json").read_text(encoding="utf-8"))
        self.assertIn("producers", rules)


if __name__ == "__main__":
    unittest.main()
