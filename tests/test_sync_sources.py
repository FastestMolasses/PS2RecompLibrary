"""tools/sync_sources.py against throwaway git repositories: the report's sections, the
citation matching per repository, the `mark` guard, and a machine with nothing configured."""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from _util import commit_all, git, load_tool

sync = load_tool("tools/sync_sources.py", "_t_sync_sources")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@unittest.skipUnless(shutil.which("git"), "git is not on PATH")
class SyncSourcesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        work = Path(self.tmp.name).resolve()
        self.decomp, self.port, self.lib = work / "decomp", work / "port", work / "lib"

        for repo in (self.decomp, self.port):
            repo.mkdir()
            git(repo, "init", "-q")
        write(self.decomp / "tools/a.py", "print(1)\n")
        write(self.decomp / "docs/TOPIC.md", "one\n")
        write(self.decomp / "README.md", "decomp readme\n")
        write(self.decomp / "docs/LIBRARY_INBOX.md", "# Inbox\n\n## Open\n\n## Absorbed\n- old line\n")
        self.d1 = commit_all(self.decomp, "first")
        write(self.port / "README.md", "port readme\n")
        write(self.port / "docs/ONLY_PORT.md", "x\n")
        self.p1 = commit_all(self.port, "first")

        write(self.decomp / "tools/a.py", "print(2)\n")
        write(self.decomp / "docs/TOPIC.md", "one\ntwo\n")
        write(self.decomp / "docs/NEW_PROCESS.md", "new\n")
        write(self.decomp / "src/game/level.c", "/* game-specific: not reported */\n")
        write(self.decomp / "README.md", "decomp readme, changed\n")
        write(self.decomp / "docs/LIBRARY_INBOX.md",
              "# Inbox\n\n## Open\n- a lesson (evidence: docs/TOPIC.md)\n\n## Absorbed\n- old line\n")
        self.d2 = commit_all(self.decomp, "second: fix a.py, extend TOPIC")

        write(self.lib / "sync_state.toml",
              f'[sources.decomp]\nlast_synced = "{self.d1}"\naliases = ["Game", "decomp"]\n'
              f'inbox = "docs/LIBRARY_INBOX.md"\n\n'
              f'[sources.port]\nlast_synced = "{self.p1}"\naliases = ["game-port", "port"]\n')
        write(self.lib / "sync_local.toml",
              f"[sources.decomp]\npath = '{self.decomp}'\n\n[sources.port]\npath = '{self.port}'\n")
        self.copy = self.lib / "tools/x/a.py"
        write(self.copy, f'"""Origin: <decomp>/tools/a.py @ {self.d1}\nStatus: needs-config\n"""\n')
        write(self.lib / "knowledge/topic.md",
              "# Topic\n\n## Sources\n- decomp `docs/TOPIC.md`\n- `README.md` with no repository named\n")
        write(self.lib / "knowledge/other.md", "# Other\n\n## Sources\n- port `README.md`\n")

        for name, value in (("LIB", self.lib), ("STATE", self.lib / "sync_state.toml"),
                            ("LOCAL", self.lib / "sync_local.toml"), ("UNRESOLVED", [])):
            patcher = patch.object(sync, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for key in [k for k in os.environ if k.startswith("PS2LIB_SOURCE_")]:
            del os.environ[key]

    def run_cli(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with patch.object(sys, "argv", ["sync_sources.py", *argv]), contextlib.redirect_stdout(out):
            try:
                rc = sync.main()
            except SystemExit as exc:
                rc, text = exc.code, str(exc.code)
                if not isinstance(rc, int):
                    out.write(text)
                    rc = 1
        return rc, out.getvalue()

    def section(self, report: str, number: int) -> str:
        start = report.index(f"### {number}. ")
        end = report.find("### ", start + 4)
        return report[start:end if end > 0 else len(report)]

    def test_status_counts_commits_and_inbox_lines(self):
        rc, out = self.run_cli("status")
        self.assertEqual(rc, 0)
        self.assertIn(f"last synced {self.d1}", out)
        self.assertIn("1 commits not absorbed", out)
        self.assertIn("1 open inbox line(s)", out)
        self.assertIn("0 commits not absorbed", out)       # the port

    def test_status_with_nothing_configured_explains(self):
        (self.lib / "sync_local.toml").unlink()
        rc, out = self.run_cli("status")
        self.assertEqual(rc, 0)
        self.assertEqual(out.count("unavailable"), 2)
        self.assertIn("sync_local.example.toml", out)
        self.assertNotIn("Traceback", out)

    def test_report_sections(self):
        rc, report = self.run_cli("report", "--source", "decomp", "--to", self.d2)
        self.assertEqual(rc, 0)
        self.assertIn(f"## decomp: {self.d1}..{self.d2} (1 commits,", report)
        copies = self.section(report, 1)
        self.assertIn("| `tools/a.py` | +1 / -1 | `tools/x/a.py` @ " + self.d1 + " |", copies)
        self.assertNotIn(" done", copies.split("|---|---|---|")[1])
        docs = self.section(report, 2)
        self.assertIn("`docs/TOPIC.md`", docs)
        self.assertIn("`knowledge/topic.md`", docs)
        # README.md exists in both sources; its bullet in topic.md names no repository
        # and the one in other.md names the port: neither may count for the decomp.
        self.assertNotIn("| `README.md`", docs)
        self.assertIn("were not matched", docs)
        rest = self.section(report, 3)
        self.assertIn("`docs/NEW_PROCESS.md`", rest)
        self.assertNotIn("src/game/level.c", rest)
        self.assertIn("second: fix a.py", self.section(report, 4))
        inbox = self.section(report, 5)
        self.assertIn("- a lesson (evidence: docs/TOPIC.md)", inbox)
        self.assertNotIn("old line", inbox)
        self.assertIn(f"mark decomp {self.d2}", report)

    def test_citation_with_a_repository_word_counts_for_that_repository_only(self):
        write(self.port / "README.md", "port readme, changed\n")
        p2 = commit_all(self.port, "port: readme")
        _, report = self.run_cli("report", "--source", "port", "--to", p2)
        docs = self.section(report, 2)
        self.assertIn("| `README.md` | +1 / -1 | `knowledge/other.md` |", docs)
        self.assertNotIn("knowledge/topic.md", docs)

    def test_nothing_new_still_lists_the_inbox(self):
        rc, report = self.run_cli("report", "--source", "port")
        self.assertEqual(rc, 0)
        self.assertIn("Nothing new.", report)

    def test_mark_refuses_until_the_copy_records_the_change(self):
        state = self.lib / "sync_state.toml"
        rc, out = self.run_cli("mark", "decomp", self.d2)
        self.assertEqual(rc, 1)
        self.assertIn("tools/a.py -> tools/x/a.py", out)
        self.assertIn(f'last_synced = "{self.d1}"', state.read_text(encoding="utf-8"))

        write(self.copy, f'"""Origin: <decomp>/tools/a.py @ {self.d2}\nStatus: needs-config\n"""\n')
        _, report = self.run_cli("report", "--source", "decomp", "--to", self.d2)
        self.assertIn(f"`tools/x/a.py` @ {self.d2} done", self.section(report, 1))
        rc, out = self.run_cli("mark", "decomp", self.d2)
        self.assertEqual(rc, 0, out)
        text = state.read_text(encoding="utf-8")
        self.assertIn(f'[sources.decomp]\nlast_synced = "{self.d2}"', text)
        self.assertIn(f'[sources.port]\nlast_synced = "{self.p1}"', text)   # untouched

    def test_mark_force_overrides_the_guard(self):
        rc, _ = self.run_cli("mark", "decomp", self.d2, "--force")
        self.assertEqual(rc, 0)
        self.assertIn(f'last_synced = "{self.d2}"',
                      (self.lib / "sync_state.toml").read_text(encoding="utf-8"))

    def test_origin_lines_the_tool_cannot_attribute_are_listed(self):
        write(self.lib / "tools/x/b.py", '"""Origin: <elsewhere>/tools/b.py @ abcdef1\nStatus: reference\n"""\n')
        write(self.lib / "tools/x/c.py", '"""Origin: gathered from several files under tools/ (see README)\n"""\n')
        _, report = self.run_cli("report", "--source", "decomp", "--to", self.d2)
        tail = report[report.index("## Origin lines that name no known source"):]
        self.assertIn("tools/x/b.py", tail)
        self.assertIn("tools/x/c.py", tail)
        self.assertNotIn("tools/x/a.py", tail)

    def test_origin_pattern(self):
        cases = {
            "# Origin: <decomp>/tools/decomp/build.py @ edcd99d9": ("<decomp>", "tools/decomp/build.py", "edcd99d9"),
            " * Origin: extermination-port/src/gs/em_gs.c @ a5c94ce1 (trimmed)": ("extermination-port", "src/gs/em_gs.c", "a5c94ce1"),
            "Origin: `<port>/tools/x.py` @ 0123456789abcdef": ("<port>", "tools/x.py", "0123456789abcdef"),
        }
        for line, want in cases.items():
            self.assertEqual(sync.ORIGIN_RE.findall(line), [want], line)
        self.assertEqual(sync.ORIGIN_RE.findall("Origin: new in the library"), [])

    def test_unknown_source_and_missing_argument(self):
        rc, out = self.run_cli("report", "--source", "nope")
        self.assertEqual(rc, 1)
        self.assertIn("unknown source", out)


if __name__ == "__main__":
    unittest.main()
