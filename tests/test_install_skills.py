"""tools/install_skills.py: link or copy, never touch what it did not install."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from _util import LIB, run_tool

SKILLS = sorted(p.name for p in (LIB / ".claude" / "skills").iterdir() if (p / "SKILL.md").is_file())


class InstallSkillsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.proj = Path(self.tmp.name).resolve() / "proj"
        self.proj.mkdir()
        self.dest = self.proj / ".claude" / "skills"

    def run_it(self, *args: str):
        proc = run_tool("tools/install_skills.py", *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_needs_exactly_one_target(self):
        self.assertNotEqual(run_tool("tools/install_skills.py").returncode, 0)
        self.assertNotEqual(run_tool("tools/install_skills.py", "--user", str(self.proj)).returncode, 0)

    def test_link_then_remove(self):
        out = self.run_it(str(self.proj))
        for name in SKILLS:
            self.assertTrue((self.dest / name / "SKILL.md").is_file(), name)
        # Where the host refuses links (Windows without the privilege) it copies and says so.
        if not (self.dest / SKILLS[0]).is_symlink():
            self.assertIn("copying instead", out)
        self.run_it("--remove", str(self.proj))
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()), [])

    def test_copy_force_refresh_and_remove(self):
        self.run_it("--copy", str(self.proj))
        one = self.dest / SKILLS[0]
        self.assertTrue(one.is_dir() and not one.is_symlink())
        self.assertTrue((one / ".from-ps2-recomp-library").is_file())
        (one / "SKILL.md").write_text("stale\n", encoding="utf-8")
        self.assertIn("skip", self.run_it("--copy", str(self.proj)))        # left alone
        self.assertEqual((one / "SKILL.md").read_text(encoding="utf-8"), "stale\n")
        self.run_it("--copy", "--force", str(self.proj))                    # refreshed
        self.assertNotEqual((one / "SKILL.md").read_text(encoding="utf-8"), "stale\n")
        self.run_it("--remove", str(self.proj))
        self.assertFalse(one.exists())

    def test_a_foreign_skill_of_the_same_name_is_kept(self):
        foreign = self.dest / SKILLS[0]
        foreign.mkdir(parents=True)
        (foreign / "SKILL.md").write_text("someone else's\n", encoding="utf-8")
        self.run_it("--force", str(self.proj))
        self.assertEqual((foreign / "SKILL.md").read_text(encoding="utf-8"), "someone else's\n")
        out = self.run_it("--remove", str(self.proj))
        self.assertIn("kept", out)
        self.assertTrue(foreign.is_dir())


if __name__ == "__main__":
    unittest.main()
