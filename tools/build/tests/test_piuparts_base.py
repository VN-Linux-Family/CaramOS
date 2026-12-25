"""piuparts-base.sh: gpg works in a home of its own.

The script needs root, debootstrap and a network, so it is read here, not run. The piuparts job builds three bases side
by side as root; a gpg without --homedir made /root/.gnupg in each, and one of them stopped with "can't create directory
'/root/.gnupg': File exists".
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "tools/build/piuparts-base.sh"


class GpgHomeTests(unittest.TestCase):
    def test_every_gpg_call_has_a_home_of_its_own_that_is_removed(self) -> None:
        text = SCRIPT.read_text(encoding="utf-8")
        calls = [line for line in text.splitlines()
                 if not line.lstrip().startswith("#") and re.search(r"(^|[\s;|&(])gpg\s", line)]
        self.assertTrue(calls, "the script reads the Lotus key with gpg")
        for line in calls:
            self.assertIn('--homedir "${gnupg}"', line)
        self.assertRegex(text, r'gnupg="\$\(mktemp -d "\$\{TMPDIR:-/tmp\}/[^"/]+"\)"',
                         "the home is a new folder of its own, not inside the base that is packed")
        cleanup = text[text.index("cleanup() {"):]
        cleanup = cleanup[:cleanup.index("\n}")]
        self.assertIn('"${gnupg}"', cleanup, "the home goes away with the script, also when it stops early")


if __name__ == "__main__":
    unittest.main()
