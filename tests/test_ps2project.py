"""tools/common/ps2project.py: finding the config, naming a missing key, the profile, the keep root."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from _util import load_tool, run_tool

ps2project = load_tool("tools/common/ps2project.py", "_t_ps2project")

CONFIG = """
[target]
serial = "SLUS-99999"
gp = 0x0027D370
[paths]
iso = "iso/game.iso"
[emulator]
profile = "config/profile.json"
keep_root = "../kept"
[tool.thing]
key = 3
"""


class LoaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / "ps2project.toml").write_text(CONFIG, encoding="utf-8")
        (self.root / "tools" / "deep").mkdir(parents=True)
        patcher = patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("PS2PROJECT", None)
        os.environ.pop("PCSX2_AGENT_PROFILE", None)
        os.environ.pop("PCSX2_AGENT_KEEP", None)

    def test_walks_up_from_a_subfolder(self):
        project = ps2project.load(self.root / "tools" / "deep")
        self.assertEqual(project.root, self.root)
        self.assertEqual(project.target["gp"], 0x0027D370)
        self.assertEqual(project.path("iso"), self.root / "iso" / "game.iso")
        self.assertEqual(project.tool("thing"), {"key": 3})
        self.assertEqual(project.tool("absent"), {})
        self.assertEqual(project.get("target.nothing", 7), 7)

    def test_env_names_a_file_or_a_folder(self):
        elsewhere = Path(tempfile.mkdtemp(dir=self.root))
        for value in (self.root, self.root / "ps2project.toml"):
            os.environ["PS2PROJECT"] = str(value)
            self.assertEqual(ps2project.load(elsewhere).root, self.root)
        os.environ["PS2PROJECT"] = str(self.root / "nope.toml")
        with self.assertRaises(ps2project.ConfigError):
            ps2project.load(elsewhere)

    def test_missing_config_and_missing_key_say_what_to_do(self):
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(ps2project.ConfigError) as ctx:
                ps2project.find_config(Path(empty))
            self.assertIn("templates/config/ps2project.toml", str(ctx.exception))
        project = ps2project.load(self.root)
        with self.assertRaises(ps2project.ConfigError) as ctx:
            project.require("target.boot_elf_sha1")
        self.assertIn("target.boot_elf_sha1", str(ctx.exception))
        with self.assertRaises(ps2project.ConfigError) as ctx:
            project.path("original_elf")
        self.assertIn("original_elf", str(ctx.exception))

    def test_blank_values_count_as_missing_and_boot_elf_defaults_to_the_original(self):
        (self.root / "ps2project.toml").write_text(
            '[target]\nserial = ""\n[paths]\noriginal_elf = ""\nrebuilt_elf = ""\n', encoding="utf-8")
        project = ps2project.load(self.root)
        for key in ("original_elf", "rebuilt_elf", "boot_elf"):     # never the project folder itself
            with self.assertRaises(ps2project.ConfigError) as ctx:
                project.path(key)
            self.assertIn(key, str(ctx.exception))
        with self.assertRaises(ps2project.ConfigError) as ctx:
            project.require("target.serial")
        self.assertIn("still blank", str(ctx.exception))
        (self.root / "ps2project.toml").write_text(
            '[paths]\noriginal_elf = "config/BOOT.ELF"\n', encoding="utf-8")
        project = ps2project.load(self.root)
        self.assertEqual(project.path("boot_elf"), self.root / "config" / "BOOT.ELF")
        (self.root / "ps2project.toml").write_text(
            '[paths]\noriginal_elf = "config/BOOT.ELF"\nboot_elf = "elf/relinked.elf"\n', encoding="utf-8")
        self.assertEqual(ps2project.load(self.root).path("boot_elf"), self.root / "elf" / "relinked.elf")

    def test_broken_toml_is_a_config_error_naming_the_file(self):
        (self.root / "ps2project.toml").write_text("[target\n", encoding="utf-8")
        with self.assertRaises(ps2project.ConfigError) as ctx:
            ps2project.load(self.root)
        self.assertIn("ps2project.toml", str(ctx.exception))

    def test_cli_prints_one_value_or_a_readable_error(self):
        ok = run_tool("tools/common/ps2project.py", "target.serial", cwd=self.root)
        self.assertEqual(ok.stdout.strip(), "SLUS-99999")
        with tempfile.TemporaryDirectory() as empty:
            bad = run_tool("tools/common/ps2project.py", cwd=Path(empty))
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("ps2project.toml", bad.stderr)
        self.assertNotIn("Traceback", bad.stderr)

    def write_profile(self, data) -> Path:
        path = self.root / "config" / "profile.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def test_profile_numbers_may_be_hex_strings(self):
        self.write_profile({"schema": "pcsx2-agent-profile/1", "tick": {"pc": "0x00100200"},
                            "memory": {"loop_counter": {"addr": "0x200000", "len": 4},
                                       "pad": {"addr": 2097408}},
                            "pad": {"latency_ticks": "2"}})
        profile = ps2project.load(self.root).emulator_profile()
        self.assertEqual(profile.tick_pc, 0x00100200)
        self.assertEqual(profile.addr("loop_counter"), 0x200000)
        self.assertEqual(profile.memory["pad"]["len"], 4)
        self.assertEqual(profile.pad, {"latency_ticks": 2, "memory": "pad"})
        self.assertIsNone(profile.addr("rng"))

    def test_profile_errors_name_the_file_and_the_key(self):
        project = ps2project.load(self.root)
        cases = [("not json", "not valid JSON"),
                 ({"schema": "other/9", "tick": {"pc": 1}}, "schema must be"),
                 ({"schema": "pcsx2-agent-profile/1"}, "tick.pc is required"),
                 ({"schema": "pcsx2-agent-profile/1", "tick": {"pc": 1},
                   "name": "Game (every address here is a placeholder; measure each one)"},
                  "still the template"),
                 ({"schema": "pcsx2-agent-profile/1", "tick": {"pc": "<TICK PC>"}}, "tick.pc"),
                 ({"schema": "pcsx2-agent-profile/1", "tick": {"pc": 1},
                   "memory": {"pad": {"len": 4}}}, "memory.pad needs addr")]
        for data, message in cases:
            self.write_profile(data)
            with self.assertRaises(ps2project.ConfigError) as ctx:
                project.emulator_profile()
            self.assertIn(message, str(ctx.exception))
            self.assertIn("profile.json", str(ctx.exception))

    def test_no_profile_named_means_none(self):
        (self.root / "ps2project.toml").write_text('[target]\nserial = "X"\n', encoding="utf-8")
        self.assertIsNone(ps2project.load(self.root).emulator_profile())
        self.assertIsNone(ps2project.load(self.root).emulator_keep_root())

    def test_keep_root_is_the_key_unless_the_environment_names_one(self):
        project = ps2project.load(self.root)
        self.assertEqual(project.emulator_keep_root(), self.root / ".." / "kept")
        elsewhere = self.root / "elsewhere"
        os.environ["PCSX2_AGENT_KEEP"] = str(elsewhere)
        self.assertEqual(project.emulator_keep_root(), elsewhere)

    def test_profile_crc_and_timing(self):
        base = {"schema": "pcsx2-agent-profile/1", "tick": {"pc": "0x00100200"}, "serial": "SLUS-99999"}
        self.write_profile(base)
        profile = ps2project.load(self.root).emulator_profile()
        self.assertIsNone(profile.crc)
        self.assertIsNone(profile.probe_blocks)
        self.write_profile({**base, "crc": None, "timing": None})          # the template's neutral values
        profile = ps2project.load(self.root).emulator_profile()
        self.assertIsNone(profile.crc)
        self.assertIsNone(profile.probe_blocks)
        self.write_profile({**base, "crc": "0x0AE679AF", "timing": {"probe_blocks": "split"}})
        profile = ps2project.load(self.root).emulator_profile()
        self.assertEqual(profile.crc, 0x0AE679AF)
        self.assertEqual(profile.probe_blocks, "split")
        self.assertEqual(profile.serial, "SLUS-99999")
        for bad, message in (({"crc": 0}, "crc must be"), ({"crc": "0x100000000"}, "crc must be"),
                             ({"crc": "<CRC>"}, "crc"), ({"timing": {"probe_blocks": "half"}}, "timing"),
                             ({"timing": "split"}, "timing")):
            self.write_profile({**base, **bad})
            with self.assertRaises(ps2project.ConfigError) as ctx:
                ps2project.load(self.root).emulator_profile()
            self.assertIn(message, str(ctx.exception))
            self.assertIn("profile.json", str(ctx.exception))


class TemplateCoverageTest(unittest.TestCase):
    def test_every_tool_table_a_tool_reads_is_named_in_the_template(self):
        """A needs-config tool whose table the template never mentions is a first-run trap."""
        import re
        from _util import LIB
        template = (LIB / "templates" / "config" / "ps2project.toml").read_text(encoding="utf-8")
        missing = set()
        for path in (LIB / "tools").rglob("*.py"):
            text = path.read_text(encoding="utf-8", errors="replace")
            for name in re.findall(r"\.tool\(\s*[\"']([\w.-]+)[\"']", text):
                if f"[tool.{name}" not in template:
                    missing.add(f"[tool.{name}] (read by {path.relative_to(LIB).as_posix()})")
        self.assertEqual(sorted(missing), [])

    def test_the_template_parses_and_is_blank_where_it_says_required(self):
        import tomllib
        from _util import LIB
        with (LIB / "templates" / "config" / "ps2project.toml").open("rb") as fh:
            data = tomllib.load(fh)
        self.assertEqual(data["paths"]["original_elf"], "")
        self.assertTrue(data["tool"]["verify_all"]["strict"])
        self.assertNotIn("overlays", data)          # opt-in block, commented out


if __name__ == "__main__":
    unittest.main()
