"""accounts.json as the conversion writes it (S7 of plan-phase-2b.md), read back by the runner that converts the accounts."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGES / "caramos-desktop/payload/caramos-settings-common/usr/lib/caramos"))

from caramos_user_steps.accounts import ACCOUNTS, Entry, read_accounts  # noqa: E402 (not on any path by itself)

from caramos_convert import accounts  # noqa: E402

IDENT = "0f2c1d6e-6a0b-4d5e-9a57-0d3c8f3f9b11"
OTHER = "11111111-2222-4333-8444-555555555555"
PASSWD = """\
root:x:0:0:root:/root:/bin/bash
nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin
system:x:999:999::/home/system:/usr/sbin/nologin
lan:x:1000:1000:Lan,,,:/home/lan:/bin/bash
minh:x:1001:1001:Minh:/srv/people/minh:/bin/bash
"""


class AccountsCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-accounts-")))
        (self.root / "etc").mkdir()
        self.path = self.root / ACCOUNTS
        self.people(PASSWD, "/home/system", "/home/lan", "/srv/people/minh")

    def people(self, passwd: str | bytes, *homes: str) -> None:
        (self.root / "etc/passwd").write_bytes(passwd if isinstance(passwd, bytes) else passwd.encode())
        for home in homes:
            (self.root / home.lstrip("/")).mkdir(parents=True, exist_ok=True)

    def listed(self) -> dict[int, str]:
        self.path.unlink(missing_ok=True)
        accounts.write(self.root, IDENT)
        return {uid: entry.user for uid, entry in read_accounts(self.path).accounts.items()}

    def test_form_of_s7(self) -> None:
        accounts.write(self.root, IDENT)
        found = read_accounts(self.path)
        self.assertEqual((found.id, found.system, found.baseline), (IDENT, "converted", {}))
        self.assertEqual(found.accounts, {1000: Entry("lan", "converted"), 1001: Entry("minh", "converted")})
        recorded = datetime.fromisoformat(found.recorded_at)
        self.assertLess(abs(datetime.now(timezone.utc) - recorded), timedelta(minutes=1))
        text = self.path.read_text(encoding="ascii")
        # The login snippet reads the id in shell: on a line of its own, and the first one there is.
        self.assertEqual([line for line in text.splitlines() if '"id"' in line], [f' "id": "{IDENT}",'])
        self.assertEqual(list(json.loads(text)), ["schema", "id", "system", "recorded_at", "baseline", "accounts"])
        self.assertEqual([oct(path.stat().st_mode & 0o777) for path in (self.path.parent, self.path)], ["0o755", "0o644"])
        self.assertEqual(os.listdir(self.path.parent), ["accounts.json"])

    def test_who_is_listed(self) -> None:
        people = {"a": 999, "b": 1000, "c": 59999, "d": 60000, "e": 1002, "f": 1003, "g": 1004}
        text = "".join(f"{name}:x:{uid}:{uid}::/home/{name}:/bin/sh\n" for name, uid in people.items())
        self.people(text, *(f"/home/{name}" for name in "abcdf"))
        (self.root / "home/g").write_text("a file\n", encoding="utf-8")
        self.assertEqual(self.listed(), {1000: "b", 59999: "c", 1003: "f"})

    def test_lines_that_are_no_account(self) -> None:
        """NIS, comments, half a line, no home; a full name in an old encoding keeps nobody out. Of two names for one uid
        a login gets the first."""
        self.people(b"+nis:x:1005:1005::/home/lan:/bin/sh\n#off:x:1006:1006::/home/lan:/bin/sh\n-no:x:1007:1::/home/lan:/x\n"
                    b"short:x:1008\nword:x:one:1::/home/lan:/x\nempty:x:1009:1:::/x\n:x:1010:1::/home/lan:/x\n\n"
                    b"lan:x:1000:1000:L\xe2n:/home/lan:/bin/bash\nalias:x:1000:1000::/home/lan:/bin/bash\n")
        self.assertEqual(self.listed(), {1000: "lan"})

    def test_home_that_refuses_even_root_is_there(self) -> None:
        """A file system of the person's own (gocryptfs, sshfs). Here a folder that lets nobody in does the same."""
        folder = self.root / "home/private"
        self.people(PASSWD.replace("/home/lan:", "/home/private/lan:"), "/home/private/lan")
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        self.assertEqual(self.listed(), {1000: "lan", 1001: "minh"})

    def test_same_id_is_not_written_again(self) -> None:
        """After a cut the stage begins once more. An account that was made meanwhile gets the new defaults anyway."""
        accounts.write(self.root, IDENT)
        before = (self.path.read_bytes(), self.path.stat().st_ino)
        self.people(PASSWD + "new:x:1002:1002::/home/new:/bin/sh\n", "/home/new")
        accounts.write(self.root, IDENT)
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_ino), before)

    def test_file_of_another_conversion_is_replaced(self) -> None:
        for content in (json.dumps({"schema": 1, "id": OTHER, "system": "converted"}), "{", "[]", "", "[" * 200_000):
            with self.subTest(content=content[:80]):
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(content, encoding="utf-8")
                accounts.write(self.root, IDENT)
                self.assertEqual(read_accounts(self.path).id, IDENT)

    def test_undo_takes_only_its_own(self) -> None:
        accounts.write(self.root, OTHER)
        accounts.remove(self.root, IDENT)
        self.assertTrue(self.path.exists())
        accounts.remove(self.root, OTHER)
        self.assertEqual(os.listdir(self.path.parent), [])
        accounts.remove(self.root, OTHER)


if __name__ == "__main__":
    unittest.main()
