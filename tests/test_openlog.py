"""tools/testing/openlog: the log-to-list step everywhere; the interposer live on macOS.

Status: generic (library-internal). The live test builds the logger with the host C
compiler and runs this Python under it; it is skipped off macOS (the Linux path is
untested), without a C compiler, or when this Python is a system program that macOS
strips DYLD_* from.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from _util import load_tool

O = load_tool("tools/testing/openlog/openlog.py")


class RequiredListTest(unittest.TestCase):
    def test_ok_only_under_root_sorted_unique(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "assets/a").mkdir(parents=True)
            log = root / "open.log"
            log.write_text("\n".join([
                f"ok\t{root / 'assets/a/x.bin'}",
                f"ok\t{root / 'assets/a/x.bin'}",
                f"miss\t{root / 'assets/a/probe.bin'}",
                f"ok\t{root / 'assets/a'}",              # a directory: not a file the game reads
                f"ok\t{root / 'build/log.txt'}",
                "ok\t/somewhere/else/file",
                "ok\tassets/rel.bin",
                "garbage",
            ]) + "\n", encoding="utf-8")
            self.assertEqual(O.required(log, root, "assets/"), ["assets/a/x.bin", "assets/rel.bin"])

    def test_sip_check(self):
        self.assertEqual(O.sip_protected("/usr/bin/timeout"), sys.platform == "darwin")
        self.assertFalse(O.sip_protected(str(Path(tempfile.gettempdir()) / "port")))


@unittest.skipUnless(sys.platform == "darwin", "the interposer is tested on macOS only")
@unittest.skipUnless(shutil.which("cc"), "no C compiler")
@unittest.skipIf(O.sip_protected(sys.executable), "this Python is a system program (SIP strips DYLD_*)")
class LiveTest(unittest.TestCase):
    def test_logs_opens_and_misses(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            lib = O.build(work / "lib")
            (work / "assets").mkdir()
            (work / "assets/here.bin").write_bytes(b"x")
            log = work / "open.log"
            code = ("import os\nopen('assets/here.bin','rb').read()\n"
                    "try:\n    open('assets/gone.bin','rb')\nexcept OSError:\n    pass\n")
            import os
            cwd = os.getcwd()
            os.chdir(work)
            try:
                rc = O.run([sys.executable, "-c", code], log, lib, "assets/")
            finally:
                os.chdir(cwd)
            self.assertEqual(rc, 0)
            text = log.read_text(encoding="utf-8")
            self.assertIn("ok\tassets/here.bin", text)
            self.assertIn("miss\tassets/gone.bin", text)
            self.assertEqual(O.required(log, work, "assets/"), ["assets/here.bin"])


if __name__ == "__main__":
    unittest.main()
