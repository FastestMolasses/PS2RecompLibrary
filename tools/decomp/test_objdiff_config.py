#!/usr/bin/env python3
# Origin: <decomp>/tools/decomp/test_objdiff_config.py @ edcd99d9
# Status: generic
# Adapt: nothing (synthetic tree; verify_all sits beside build.py in this layout).
"""Regression: old objects/configuration cannot keep a demoted unit counted."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
import verify
import verify_all


class CurrentUnitsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        for directory in ("src", build.ASM_DIR, "build/obj", "build/expected"):
            (self.root / directory).mkdir(parents=True, exist_ok=True)
        for name in ("kept", "demoted", "removed", "new"):
            (self.root / build.ASM_DIR / f"{name}.s").write_text("fixture\n")
            for directory in ("obj", "expected"):
                (self.root / "build" / directory / f"{name}.o").write_bytes(b"stale")
        (self.root / "src/kept.c").write_text("void kept(void) {}\n")
        (self.root / "src/new.c").write_text("void new(void) {}\n")
        (self.root / "src/demoted.c").write_text("\n// NEARMISS demoted 99.0%\nvoid demoted(void) {}\n")
        self.cached = json.dumps({"units": [{"name": n} for n in ("kept", "demoted", "removed")]})
        (self.root / "objdiff.json").write_text(self.cached)
        for module in (build,):
            for name, value in (("ROOT", self.root), ("SRC", self.root / "src"),
                                ("BUILD", self.root / "build"),
                                ("OBJDIFF_JSON", self.root / "objdiff.json")):
                p = patch.object(module, name, value)
                p.start()
                self.addCleanup(p.stop)

    def test_generated_config_removes_demoted_and_missing_sources(self):
        with contextlib.redirect_stdout(io.StringIO()):
            build.write_objdiff()
        cfg = json.loads((self.root / "objdiff.json").read_text())
        self.assertEqual([u["name"] for u in cfg["units"]], ["kept", "new"])
        self.assertEqual(cfg["units"][0]["base_path"], "build/obj/kept.o")

    def test_per_function_report_ignores_cached_config(self):
        names = []
        def match(unit):
            names.append(unit["name"])
            return 100.0
        with patch.object(verify, "match_percent", match), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(verify.main([]), 0)
        self.assertEqual(names, ["kept", "new"])
        self.assertEqual((self.root / "objdiff.json").read_text(), self.cached)

    def test_gate_uses_fresh_isolated_config_without_editing_cached_one(self):
        cli = self.root / "fixture-cli"
        cli.touch()
        def run(command, **_kwargs):
            project = Path(command[command.index("-p")+1])
            cfg = json.loads((project / "objdiff.json").read_text())
            self.assertEqual([u["name"] for u in cfg["units"]], ["kept", "new"])
            self.assertEqual(cfg["units"][0]["base_path"], str(self.root / "build/obj/kept.o"))
            Path(command[command.index("-o")+1]).write_text(json.dumps({
                "measures": {"matched_code_percent": 100.0,
                             "matched_functions": 2, "total_functions": 2}}))
            return subprocess.CompletedProcess(command, 0, "", "")
        stage = verify_all.Stage("match", False)
        with patch.object(verify_all, "ROOT", self.root), patch.object(verify_all, "OBJDIFF_CLI", cli), \
                patch.object(verify_all.subprocess, "run", run):
            verify_all.run_match(stage, 95.0)
        self.assertTrue(stage.ok)
        self.assertIn("functions 2/2", stage.detail)
        self.assertEqual((self.root / "objdiff.json").read_text(), self.cached)

    def test_gate_stops_on_a_unit_without_its_expected_object(self):
        # `as` deletes its output on an error: the unit silently loses its target.
        # Here the coverage check always runs and reports a SKIP (the origin runs it
        # only under --strict and fails); --strict then counts that skip as a failure.
        cli = self.root / "fixture-cli"
        cli.touch()
        (self.root / "build/expected/new.o").unlink()
        def run(command, **_kwargs):
            self.fail("the coverage check must stop the stage before objdiff runs")
        stage = verify_all.Stage("match", False)
        with patch.object(verify_all, "ROOT", self.root), patch.object(verify_all, "OBJDIFF_CLI", cli), \
                patch.object(verify_all.subprocess, "run", run):
            verify_all.run_match(stage, 95.0)
        self.assertIsNone(stage.ok)
        self.assertIn("1 of 2 unit(s)", stage.detail)
        self.assertIn("new", stage.detail)

    def test_strict_turns_a_skipped_stage_into_a_failure(self):
        missing_cli = self.root / "no-such-cli"
        for argv, expected in ((["--only", "match"], 0), (["--only", "match", "--strict"], 1)):
            # _T is the project's [tool.verify_all] table: the template sets strict = true,
            # so the non-strict case must not inherit the surrounding project's default.
            with patch.object(verify_all, "ROOT", self.root), \
                    patch.object(verify_all, "_T", {}), \
                    patch.object(verify_all, "OBJDIFF_CLI", missing_cli), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(verify_all.main(argv), expected)
            self.assertIn("SKIP", out.getvalue())

    def test_a_game_without_runtime_modules_has_no_overlays_stage(self):
        # No [overlays] table: not a skip (which --strict would fail), the stage is absent.
        # Asked for by name it still reports a skip, so the claim is never silent.
        class NoOverlays:
            root = self.root
            def get(self, dotted, default=None):
                return default
        passes = lambda st, *rest: setattr(st, "ok", True)
        for argv, word in ((["--strict"], "n/a"), (["--only", "overlays"], "SKIP")):
            with patch.object(verify_all, "ROOT", self.root), patch.object(verify_all, "_T", {}), \
                    patch.object(verify_all, "P", NoOverlays()), \
                    patch.object(verify_all, "run_match", passes), \
                    patch.object(verify_all, "run_boot_elf", passes), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                rc = verify_all.main(argv)
            self.assertIn(word, out.getvalue())
            if word == "n/a":
                self.assertEqual(rc, 0, out.getvalue())      # strict, and still a pass
                self.assertNotIn("overlays  ", out.getvalue().split("summary")[1])


if __name__ == "__main__":
    unittest.main()
