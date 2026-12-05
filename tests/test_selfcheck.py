"""tools/selfcheck.py: every check must catch the violation it exists for."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from _util import load_tool, run_tool

selfcheck = load_tool("tools/selfcheck.py", "_t_selfcheck")


class SelfcheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        patcher = patch.object(selfcheck, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def put(self, rel: str, text: str = "") -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_check(self, name: str) -> list[str]:
        return dict(selfcheck.CHECKS)[name](selfcheck.files())

    def test_the_library_itself_passes(self):
        proc = run_tool("tools/selfcheck.py", "--quiet")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("FAIL", proc.stdout)

    def test_links(self):
        self.put("a.md", "[ok](b.md) [anchor](b.md#x) [web](https://example.org) "
                         "[gone](missing.md) `[code](nope.md)`\n```\n[fenced](nope2.md)\n```\n")
        self.put("b.md")
        self.assertEqual(self.run_check("links"), ["a.md -> missing.md"])

    def test_python_syntax(self):
        self.put("good.py", "x = 1\n")
        self.put("bad.py", "def (:\n")
        problems = self.run_check("python")
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("bad.py"))

    def test_headers_only_under_copied_roots(self):
        self.put("tools/x/with.py", '"""Origin: <decomp>/tools/x.py @ abcdef1\nStatus: needs-config\n"""\n')
        self.put("tools/x/generic.py", '"""Status: generic\n"""\n')
        self.put("tools/x/bare.py", "x = 1\n")
        self.put("tools/x/README.md", "no header needed\n")
        self.put("tests/free.py", "x = 1\n")
        self.assertEqual(self.run_check("headers"), ["tools/x/bare.py"])

    def test_readmes(self):
        self.put("tools/with/a.py")
        self.put("tools/with/README.md")
        self.put("runtime/without/a.c")
        self.assertEqual(self.run_check("readmes"), ["runtime/without"])

    def test_forbidden_suffixes(self):
        for name in ("disc.iso", "SLUS.ELF", "x.o", "dump.bin", "fine.md"):
            self.put(name)
        self.assertEqual(sorted(self.run_check("forbidden")), ["SLUS.ELF", "disc.iso", "dump.bin", "x.o"])

    def test_personal_data(self):
        self.put("home_mac.md", "see /Users/" + "someone/Developer/x\n")
        self.put("home_linux.md", "see /home/" + "someone/x\n")
        self.put("home_win.md", "see C:\\Users\\" + "someone\\x\n")
        self.put("mail.md", "write to person" + "@" + "mailhost.org\n")
        self.put("fine.md", "~/Developer/x, <repo>/tools, noreply@anthropic.com, a@example.com\n")
        problems = self.run_check("personal")
        self.assertEqual(sorted(p.split(":")[0] for p in problems),
                         ["home_linux.md", "home_mac.md", "home_win.md", "mail.md"])

    def test_index_drift(self):
        self.put("knowledge/a.md", "1\n2\n")
        self.put("knowledge/b.md", "1\n")
        self.put("INDEX.md", "| [a.md](knowledge/a.md) | 5 | x |\n")
        problems = self.run_check("index")
        self.assertTrue(any("a.md is 2 lines, the index says 5" in p for p in problems), problems)
        self.assertTrue(any("knowledge/b.md is not listed" in p for p in problems), problems)

    def test_paths_named_by_entry_docs_and_skills_must_exist(self):
        self.put("knowledge/real.md")
        self.put("tools/real/x.py")
        self.put("START_HERE.md", "Read `knowledge/real.md`, `knowledge/gone.md`, `tools/real/*.py`, "
                                  "`tools/none/*.py`, `tools/bin/objdiff-cli` (a project path), "
                                  "`knowledge/<topic>.md`, `docs/HANDOFF.md`, `USING.md`.\n"
                                  "```bash\npython3 tools/absent.py --flag\n```\n"
                                  "Run `python3 tools/missing.py --x` then.\n")
        self.put(".claude/skills/s/SKILL.md", "See `knowledge/also_gone.md` and `knowledge/real.md#part`.\n")
        self.put("knowledge/unchecked.md", "`knowledge/whatever.md` in a knowledge doc is not checked here\n")
        problems = self.run_check("paths")
        self.assertEqual(problems, [
            ".claude/skills/s/SKILL.md: `knowledge/also_gone.md` does not exist in the library",
            "START_HERE.md: `USING.md` does not exist in the library",
            "START_HERE.md: `knowledge/gone.md` does not exist in the library",
            "START_HERE.md: `tools/missing.py` does not exist in the library",
            "START_HERE.md: `tools/none/*.py` does not exist in the library",
        ])

    def test_asm_listing(self):
        # Built at run time so this file holds no listing of its own (the guard scans tests too).
        reg = "$" + "sp"
        listing = "\n".join([f"addiu {reg}, {reg}, -32", f"sw $" + f"ra, 16({reg})",
                             f"lw $" + f"a0, 4({reg})", ""])
        self.put("doc.md", "Three instruction lines in a row:\n" + listing)
        self.put("prose.md", "A single mnemonic such as addiu named in prose is fine.\n")
        problems = self.run_check("asm")
        self.assertTrue(any(p.startswith("doc.md") for p in problems), problems)
        self.assertFalse(any(p.startswith("prose.md") for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
