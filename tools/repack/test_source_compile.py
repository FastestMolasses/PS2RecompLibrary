# Origin: <decomp>/tools/repack/test_source_compile.py @ 61be81f3
# Status: reference
# Adapt: synthetic
import os
import tempfile
import unittest
from pathlib import Path

from tools.repack import source_compile


@unittest.skipIf(os.name == "nt", "compile command strings are POSIX shell; they run in the Linux container")
class RunCommandTests(unittest.TestCase):
    def test_env_prefix_and_compound(self):
        with tempfile.TemporaryDirectory() as tmp:
            command = 'rm -f out.txt; EE_AS=2.96 sh -c \'echo "$EE_AS" > out.txt\' && test -s out.txt'
            self.assertEqual(source_compile.run_command(command, tmp), 0)
            self.assertEqual((Path(tmp) / "out.txt").read_text().strip(), "2.96")

    def test_failure_status(self):
        self.assertNotEqual(source_compile.run_command("false", "."), 0)


if __name__ == "__main__":
    unittest.main()
