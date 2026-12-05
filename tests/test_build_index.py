"""tools/build_index.py: the index's counts and lists follow the tree."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from _util import load_tool, run_tool

build_index = load_tool("tools/build_index.py", "_t_build_index")


class BuildIndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        for rel, text in {
            "knowledge/a/one.md": "1\n2\n3\n",
            "knowledge/a/two.md": "1\n",
            "tools/grp/README.md": "x\n",
            "tools/helper.py": "x = 1\n",
            ".claude/skills/ps2-thing/SKILL.md": "---\nname: ps2-thing\n---\nbody\n",
            "INDEX.md": ("Read [one](knowledge/a/one.md) (9 lines) first.\n\n"
                         "| Doc | Lines | Holds |\n|---|---:|---|\n"
                         "| [one.md](knowledge/a/one.md) | 7 | things |\n"),
        }.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def test_reports_wrong_counts_and_everything_unlisted(self):
        found, fixed = build_index.problems(self.root)
        self.assertEqual(sum("one.md is 3 lines" in p for p in found), 2)       # the row and the prose
        self.assertIn("INDEX.md: knowledge/a/two.md is not listed (add a row saying what it holds)", found)
        self.assertIn("INDEX.md: tools/grp is not listed", found)
        self.assertIn("INDEX.md: tools/helper.py is not named", found)
        self.assertIn("INDEX.md: skill ps2-thing is not named", found)
        self.assertIn("| [one.md](knowledge/a/one.md) | 3 | things |", fixed)
        self.assertIn("(3 lines) first.", fixed)

    def test_a_complete_index_is_clean(self):
        (self.root / "INDEX.md").write_text(
            "[one](knowledge/a/one.md) (3 lines)\n| [two.md](knowledge/a/two.md) | 1 | x |\n"
            "`tools/grp`, `helper.py`, skill `ps2-thing`\n", encoding="utf-8")
        self.assertEqual(build_index.problems(self.root)[0], [])

    def test_the_library_index_is_current(self):
        proc = run_tool("tools/build_index.py", "--check")
        self.assertEqual(proc.returncode, 0, proc.stdout)

    def test_tokens_mode_prints_measurements(self):
        proc = run_tool("tools/build_index.py", "--tokens")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("knowledge docs:", proc.stdout)


if __name__ == "__main__":
    unittest.main()
