"""The hooks that Ubiquity runs in target-config: their stdout is the pipe on which the installer talks to debconf."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[3] / "config/includes.chroot/usr/lib/ubiquity/target-config"

# The tools of the hook, as they answer on a fresh ext4 partition without a name. Each says something on stdout.
TOOLS = {
    "findmnt": "echo /dev/vda2",
    "blkid": 'case "$*" in *TYPE*) echo ext4 ;; esac',
    "e2label": "true",
    "lsblk": 'case "$*" in *PTTYPE*) echo gpt ;; *PARTLABEL*) ;; *PKNAME*) echo vda ;; *PARTN*) echo 2 ;; *TYPE*) echo part ;; esac',
    "sfdisk": "echo \"Partition name changed from '' to 'CaramOS'.\"",
}


class RootLabel(unittest.TestCase):
    def test_nothing_goes_to_the_pipe_of_debconf(self):
        # A line there together with the installer's next command: both sides waited for ever (24 December 2026).
        with tempfile.TemporaryDirectory() as folder:
            for name, body in TOOLS.items():
                tool = Path(folder, name)
                tool.write_text(f"#!/bin/sh\n{body}\n")
                tool.chmod(0o755)
            run = subprocess.run(["sh", str(HOOKS / "50caramos_root_label")], capture_output=True, text=True,
                                 env={"PATH": f"{folder}:{os.environ['PATH']}", "CARAMOS_TARGET": f"{folder}/target"})
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("name of partition 2 of /dev/vda set to CaramOS", run.stderr)
        self.assertEqual(run.stdout, "")


if __name__ == "__main__":
    unittest.main()
