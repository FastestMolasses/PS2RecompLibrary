"""tools/emulator/adopt_regenerated.py on synthetic state files (stored ZIP entries, no disc,
no zstandard): a proven pair replaces the old file under every name; anything else is left."""
from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from _util import run_tool

TOOL = "tools/emulator/adopt_regenerated.py"
SPU2_MACHINE = 0x210004


def make_state(path: Path, version: int, iop: bytes, spu2_tail: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr("PCSX2 Savestate Version.id", version.to_bytes(4, "little"))
        z.writestr("eeMemory.bin", b"\x01" * 64)
        z.writestr("Scratchpad.bin", b"\x01" * 64)
        z.writestr("iopMemory.bin", iop)
        # the registers and sound RAM, 4 bytes to the next 8-byte field, then the structures
        z.writestr("SPU2.bin", b"\x02" * SPU2_MACHINE + b"\x03" * 4 + spu2_tail)


class AdoptRegeneratedTest(unittest.TestCase):
    def project(self, tmp: Path) -> Path:
        (tmp / "ps2project.toml").write_text(
            '[paths]\nbuild = "build"\n\n[tool.adopt_regenerated]\n'
            'state_trees = [["refs", "refs_regen"]]\n', encoding="utf-8")
        build = tmp / "build"
        # a: identical but for host addresses in the SPU2 structures (zero in the new file)
        make_state(build / "refs/a/state.p2s", 0x9A590000, b"\x05" * 32, b"\x11" * 16)
        make_state(build / "refs_regen/a/state.p2s", 0x9A5D0000, b"\x05" * 32, bytes(16))
        # b: equal EE memory, one byte of IOP memory differs: not proven
        make_state(build / "refs/b/state.p2s", 0x9A590000, b"\x05" * 32, bytes(16))
        make_state(build / "refs_regen/b/state.p2s", 0x9A5D0000, b"\x05" * 31 + b"\x06", bytes(16))
        for twin in ("a", "b"):
            (build / "refs_regen" / twin / "regen.json").write_text(json.dumps({"identical": True}),
                                                                     encoding="utf-8")
        (build / "refs/a/next_source.p2s").hardlink_to(build / "refs/a/state.p2s")
        return build

    def test_report_changes_nothing_and_apply_needs_yes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            build = self.project(tmp)
            before = (build / "refs/a/state.p2s").read_bytes()
            proc = run_tool(TOOL, "report", cwd=tmp)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("proven identical: 1", proc.stdout)
            self.assertIn("memory differs: iopMemory.bin", proc.stdout)
            self.assertEqual((build / "refs/a/state.p2s").read_bytes(), before)
            refused = run_tool(TOOL, "apply", cwd=tmp)
            self.assertNotEqual(refused.returncode, 0)
            self.assertEqual((build / "refs/a/state.p2s").read_bytes(), before)

    def test_apply_replaces_every_name_and_keeps_the_unproven(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            build = self.project(tmp)
            new_a = (build / "refs_regen/a/state.p2s").read_bytes()
            old_b = (build / "refs/b/state.p2s").read_bytes()
            proc = run_tool(TOOL, "apply", "--yes", cwd=tmp)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual((build / "refs/a/state.p2s").read_bytes(), new_a)
            self.assertEqual((build / "refs/a/next_source.p2s").read_bytes(), new_a)
            self.assertTrue((build / "refs/a/regen.json").exists())
            self.assertEqual((build / "refs/b/state.p2s").read_bytes(), old_b)
            self.assertTrue((build / "refs_regen/b/state.p2s").exists())
            log = json.loads((build / "adopted_regenerated.json").read_text(encoding="utf-8"))
            self.assertEqual(log[-1]["proven"], 1)


if __name__ == "__main__":
    unittest.main()
