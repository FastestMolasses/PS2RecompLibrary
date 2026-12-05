"""tools/new_project.py: what it writes, what it refuses, how it merges settings."""
from __future__ import annotations

import json
import tempfile
import tomllib
import unittest
from pathlib import Path

from _util import LIB, load_tool, run_tool


class NewProjectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name).resolve()

    def scaffold(self, *extra: str, dest: Path | None = None):
        dest = dest or self.work / "game-decomp"
        return dest, run_tool("tools/new_project.py", "--name", "Sample Racer", "--serial",
                              "SLUS-99999", "--dest", str(dest), *extra)

    def test_dry_run_writes_nothing(self):
        dest, proc = self.scaffold("--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("would write", proc.stdout)
        self.assertFalse(dest.exists())

    def test_decomp_scaffold_fills_names_and_leaves_no_library_link(self):
        dest, proc = self.scaffold()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        claude = (dest / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("Sample Racer", claude)
        self.assertIn("SLUS-99999", claude)
        for token in ("<GAME>", "<SERIAL>", "<PATH TO LIBRARY>", "<PORT REPO>", "<DECOMP REPO>"):
            self.assertNotIn(token, claude)
        self.assertIn("sample-racer-port", claude)          # the sibling's default name
        with (dest / "ps2project.toml").open("rb") as fh:
            cfg = tomllib.load(fh)
        self.assertEqual(cfg["target"]["serial"], "SLUS-99999")
        for folder in ("iso", "src", "build"):
            self.assertTrue((dest / folder).is_dir())
        # No --library-access: nothing in the new repo points back at the library folder.
        self.assertFalse((dest / ".claude" / "settings.local.json").exists())
        # Every placeholder the scaffold leaves is one the project instructions explain.
        self.assertIn("next:", proc.stdout)

    def test_no_personal_path_lands_in_a_scaffolded_file(self):
        dest, proc = self.scaffold()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        home = str(Path.home())
        for p in dest.rglob("*"):
            if p.is_file() and p.suffix in {".md", ".toml", ".json", ".yaml"}:
                self.assertNotIn(home, p.read_text(encoding="utf-8", errors="replace"), p)

    def test_port_scaffold_carries_runtime_and_oracle(self):
        dest, proc = self.scaffold("--kind", "port", dest=self.work / "game-port")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((dest / "runtime" / "eefloat").is_dir())
        self.assertTrue((dest / "tools" / "oracle" / "ee_core.py").is_file())
        self.assertFalse((dest / "tools" / "decomp").exists())

    def test_refuses_non_empty_destination_and_the_library_itself(self):
        dest, _ = self.scaffold()
        _, again = self.scaffold()
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("not empty", again.stderr)
        _, inside = self.scaffold(dest=LIB / "build" / "nope")
        self.assertNotEqual(inside.returncode, 0)
        self.assertIn("inside the library", inside.stderr)
        self.assertFalse((LIB / "build" / "nope").exists())

    def test_force_never_overwrites_an_existing_file(self):
        dest, _ = self.scaffold()
        (dest / "CLAUDE.md").write_text("mine\n", encoding="utf-8")
        (dest / "docs" / "HANDOFF.md").unlink()
        _, proc = self.scaffold("--force")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((dest / "CLAUDE.md").read_text(encoding="utf-8"), "mine\n")
        self.assertTrue((dest / "docs" / "HANDOFF.md").is_file())

    def test_library_access_merges_existing_settings(self):
        dest = self.work / "game-decomp"
        (dest / ".claude").mkdir(parents=True)
        settings = dest / ".claude" / "settings.local.json"
        settings.write_text(json.dumps({"permissions": {"allow": ["Bash(ls)"]}}), encoding="utf-8")
        _, proc = self.scaffold("--force", "--library-access")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(data["permissions"]["allow"], ["Bash(ls)"])
        self.assertEqual(data["permissions"]["additionalDirectories"], [str(LIB)])
        self.assertTrue((dest / ".claude" / "skills" / "ps2-new-project" / "SKILL.md").is_file())

    def test_set_toml_value_fills_only_the_first_empty_key(self):
        mod = load_tool("tools/new_project.py")
        text = 'name = ""   # a\nserial = "kept"\n[x]\nname = ""\n'
        out = mod.set_toml_value(text, "name", "G")
        self.assertEqual(out, 'name = "G"   # a\nserial = "kept"\n[x]\nname = ""\n')
        self.assertEqual(mod.set_toml_value(out, "serial", "S"), out)


if __name__ == "__main__":
    unittest.main()
