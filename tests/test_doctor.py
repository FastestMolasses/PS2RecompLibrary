"""tools/doctor.py: it reports, it never fails a machine, and it names the doc for a gap."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from _util import LIB, run_tool


class DoctorTest(unittest.TestCase):
    def test_machine_report_runs_everywhere(self):
        proc = run_tool("tools/doctor.py", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rows = {row["item"]: row for row in json.loads(proc.stdout)}
        self.assertEqual(rows["Python 3.11+"]["state"], "ok")
        self.assertEqual(rows["git"]["state"], "ok")
        self.assertIn("container runtime", rows)
        # No project given: the fork is reported as not configured unless the environment names it.
        self.assertIn("emulator fork checkout", rows)
        for row in rows.values():
            self.assertIn(row["state"], {"ok", "miss", "warn", "info"})

    def test_project_report_names_blank_keys_and_docs(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp).resolve() / "game-decomp"
            made = run_tool("tools/new_project.py", "--name", "Sample Racer", "--serial", "SLUS-99999",
                            "--dest", str(dest))
            self.assertEqual(made.returncode, 0, made.stderr)
            proc = run_tool("tools/doctor.py", "--project", str(dest), "--json",
                            env={"PS2_PCSX2_FORK_REPO": "", "PCSX2_AGENT_BIOS_DIR": "",
                                 "PCSX2_AGENT_KEEP": ""})
            rows = {row["item"]: row for row in json.loads(proc.stdout)}
            self.assertEqual(rows["ps2project.toml"]["state"], "ok")
            self.assertEqual(rows["target pinned"]["state"], "miss")
            self.assertIn("[target] gp", rows["target pinned"]["detail"])
            self.assertIn("pin_target.py", rows["target pinned"]["doc"])
            self.assertEqual(rows["disc image"]["state"], "miss")
            self.assertIn("USER", rows["disc image"]["detail"])
            self.assertEqual(rows["emulator profile"]["state"], "miss")      # still the template
            # no keep root named: recordings would land in the temp folder (a warning, not a gap)
            self.assertEqual(rows["emulator keep root"]["state"], "warn")
            self.assertIn("keep_root", rows["emulator keep root"]["detail"])
            named = run_tool("tools/doctor.py", "--project", str(dest), "--json",
                             env={"PS2_PCSX2_FORK_REPO": "", "PCSX2_AGENT_BIOS_DIR": "",
                                  "PCSX2_AGENT_KEEP": str(Path(tmp).resolve() / "keep")})
            named_rows = {row["item"]: row for row in json.loads(named.stdout)}
            self.assertEqual(named_rows["emulator keep root"]["state"], "ok")
            self.assertEqual(rows["leak guard"]["state"], "ok")
            # a profile the fork's `profile discover` drafted is filled in but not yet checked
            profile = dest / "config" / "pcsx2-agent-profile.json"
            profile.write_text(json.dumps({"schema": "pcsx2-agent-profile/1", "serial": "SLUS-99999",
                                           "tick": {"pc": "0x00100000"}, "extra": {"draft": True}}),
                               encoding="utf-8")
            drafted = run_tool("tools/doctor.py", "--project", str(dest), "--json",
                               env={"PS2_PCSX2_FORK_REPO": "", "PCSX2_AGENT_BIOS_DIR": "",
                                    "PCSX2_AGENT_KEEP": ""})
            draft_row = {row["item"]: row for row in json.loads(drafted.stdout)}["emulator profile"]
            self.assertEqual(draft_row["state"], "miss")
            self.assertIn("draft", draft_row["detail"])
            profile.write_text(json.dumps({"schema": "pcsx2-agent-profile/1", "serial": "SLUS-99999",
                                           "tick": {"pc": "0x00100000"}, "extra": {}}), encoding="utf-8")
            checked = run_tool("tools/doctor.py", "--project", str(dest), "--json",
                               env={"PS2_PCSX2_FORK_REPO": "", "PCSX2_AGENT_BIOS_DIR": "",
                                    "PCSX2_AGENT_KEEP": ""})
            self.assertEqual({row["item"]: row for row in json.loads(checked.stdout)}["emulator profile"]["state"],
                             "ok")
            strict = run_tool("tools/doctor.py", "--project", str(dest), "--strict")
            self.assertEqual(strict.returncode, 1)
            self.assertIn("Nothing was installed or changed", strict.stdout)

    def test_every_library_doc_it_cites_exists(self):
        text = (LIB / "tools" / "doctor.py").read_text(encoding="utf-8")
        import re
        for rel in set(re.findall(r"\b((?:knowledge|templates|tools)/[\w./-]+\.(?:md|py))", text)):
            self.assertTrue((LIB / rel).is_file(), rel)


if __name__ == "__main__":
    unittest.main()
