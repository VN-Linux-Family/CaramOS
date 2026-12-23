"""The boot program takes away the Lotus server links of deleted accounts (M7 of the first Xfce trial of 1.7.0).

After `deluser mai` and a restart, `systemctl --failed` showed fcitx5-lotus-server@mai.service at every start:
/usr/libexec/caramos/caramos-fcitx5-lotus-system-enable enables the server of every account and nobody took the link
away. Now it keeps a record of the accounts it enabled and, for a name of that record that is gone, takes away the link
to Lotus' template. Never a link that somebody else made, never when the accounts could not be read, and never for a
name that may be an account of a directory server: getent says "not found" (2) for those too while the server is away
(tried on noble with nss_sss without sssd and nss_ldapd without nslcd), so its answer counts only where
/etc/nsswitch.conf names nothing but the computer's own files.

The program runs from a copy whose system paths point into a folder; systemctl and getent are stand-ins in front of PATH.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

PROGRAM = (
    Path(__file__).resolve().parents[1]
    / "payload/caramos-settings-common/usr/libexec/caramos/caramos-fcitx5-lotus-system-enable"
)
TEMPLATE = "/usr/lib/systemd/system/fcitx5-lotus-server@.service"

# systemctl: is-enabled looks for the link, enable makes it as systemctl does, start and stop are written down.
SYSTEMCTL = r"""#!/bin/sh
wants="$UNITS/multi-user.target.wants"
case $1 in
    is-enabled) [ -L "$wants/$3" ] ;;
    enable) mkdir -p "$wants" && ln -s "$TEMPLATE" "$wants/$3" ;;
    start | stop) echo "$1 $3" >> "$LOG" ;;
    *) exit 9 ;;
esac
"""
# getent: the status of a file named after the account (0 found), 2 without one: not found, or its directory is away.
GETENT = r"""#!/bin/sh
[ "$1" = passwd ] || exit 9
if [ -f "$ROOT/getent/$2" ]; then exit "$(cat "$ROOT/getent/$2")"; fi
exit 2
"""


class DeletedAccountsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-lotus-")))
        stubs = self.root / "bin"
        stubs.mkdir()
        for name, text in (("systemctl", SYSTEMCTL), ("getent", GETENT)):
            (stubs / name).write_text(text, encoding="utf-8")
            (stubs / name).chmod(0o755)
        (self.root / "getent").mkdir()
        (self.root / "template").write_text("[Unit]\n", encoding="utf-8")
        self.units = self.root / "etc/systemd/system"
        self.wants = self.units / "multi-user.target.wants"
        self.record = self.root / "var/lib/caramos/lotus-server-accounts"
        self.passwd = self.root / "etc/passwd"
        self.nsswitch = self.root / "etc/nsswitch.conf"
        self.log = self.root / "log"
        self.sources("files systemd")
        text = PROGRAM.read_text(encoding="utf-8")
        for old, new in (
            ('TEMPLATE_UNIT="/lib/systemd/system/fcitx5-lotus-server@.service"', f'TEMPLATE_UNIT="{self.root}/template"'),
            ('RECORD="/var/lib/caramos/lotus-server-accounts"', f'RECORD="{self.record}"'),
            ('UNITS="/etc/systemd/system"', f'UNITS="{self.units}"'),
            ('PASSWD="/etc/passwd"', f'PASSWD="{self.passwd}"'),
            ('NSSWITCH="/etc/nsswitch.conf"', f'NSSWITCH="{self.nsswitch}"'),
            ('[ -d "$home" ]', f'[ -d "{self.root}$home" ]'),
        ):
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        self.program = self.root / "program"
        self.program.write_text(text, encoding="utf-8")
        self.program.chmod(0o755)
        self.env = {
            **os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "ROOT": str(self.root), "UNITS": str(self.units),
            "TEMPLATE": TEMPLATE, "LOG": str(self.log),
        }  # fmt: skip

    def sources(self, words: str) -> None:
        """Where the computer's accounts come from (noble's own line has files and systemd)."""
        self.nsswitch.parent.mkdir(parents=True, exist_ok=True)
        self.nsswitch.write_text(f"# passwd: sss\npasswd:         {words}\ngroup: files sss\n", encoding="utf-8")

    def recorded(self) -> list[str]:
        return self.record.read_text(encoding="utf-8").splitlines()

    def accounts(self, *names: str) -> None:
        self.passwd.parent.mkdir(parents=True, exist_ok=True)
        lines = ["root:x:0:0:root:/root:/bin/bash"]
        for uid, name in enumerate(names, 1000):
            (self.root / "home" / name).mkdir(parents=True, exist_ok=True)
            lines.append(f"{name}:x:{uid}:{uid}::/home/{name}:/bin/bash")
        self.passwd.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def boot(self) -> subprocess.CompletedProcess[str]:
        result = subprocess.run([str(self.program)], env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def linked(self) -> list[str]:
        if not self.wants.is_dir():
            return []
        return sorted(path.name for path in self.wants.iterdir())

    def started_and_stopped(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def test_the_link_of_a_deleted_account_goes(self) -> None:
        self.accounts("caram", "mai")
        self.boot()
        self.assertEqual(self.linked(), ["fcitx5-lotus-server@caram.service", "fcitx5-lotus-server@mai.service"])
        self.assertEqual(self.recorded(), ["caram local", "mai local"])
        self.accounts("caram")  # deluser mai
        self.log.unlink()
        result = self.boot()
        self.assertEqual(self.linked(), ["fcitx5-lotus-server@caram.service"])
        self.assertEqual(self.recorded(), ["caram local"])
        # The start of that boot was queued already: it is taken back.
        self.assertEqual(self.started_and_stopped(), ["stop fcitx5-lotus-server@mai.service"])
        self.assertIn("mai no longer exists", result.stdout)
        self.boot()
        self.assertEqual(self.linked(), ["fcitx5-lotus-server@caram.service"])

    def test_links_of_1x_count_as_its_own(self) -> None:
        """1.x's program made the links of every account already there: the first boot of 1.7 writes them down."""
        self.accounts("caram", "mai")
        self.wants.mkdir(parents=True)
        for name in ("caram", "mai"):
            (self.wants / f"fcitx5-lotus-server@{name}.service").symlink_to(TEMPLATE)
        self.boot()
        self.assertEqual(self.recorded(), ["caram local", "mai local"])
        self.assertEqual(self.started_and_stopped(), [])

    def test_a_link_it_did_not_make_stays(self) -> None:
        """A name it never wrote down, or a link to something else than Lotus' template, is somebody else's."""
        self.accounts("caram")
        self.boot()
        self.wants.joinpath("fcitx5-lotus-server@old.service").symlink_to(TEMPLATE)
        self.record.write_text("caram local\nmai local\n", encoding="utf-8")
        own = self.units / "fcitx5-lotus-server@mai.service"
        own.write_text("[Service]\n", encoding="utf-8")
        self.wants.joinpath("fcitx5-lotus-server@mai.service").symlink_to(own)
        self.boot()
        self.assertEqual(
            self.linked(),
            ["fcitx5-lotus-server@caram.service", "fcitx5-lotus-server@mai.service", "fcitx5-lotus-server@old.service"],
        )
        self.assertEqual(self.recorded(), ["caram local"])
        self.assertNotIn("stop fcitx5-lotus-server@mai.service", self.started_and_stopped())

    def test_accounts_that_cannot_be_read(self) -> None:
        """An empty or unreadable list of accounts is not "everybody is gone": nothing is taken away."""
        self.accounts("caram")
        self.boot()
        for broken in ("empty", "unreadable"):
            with self.subTest(broken=broken):
                if broken == "empty":
                    self.passwd.write_text("", encoding="utf-8")
                    self.boot()
                else:
                    self.passwd.unlink()
                    result = subprocess.run([str(self.program)], env=self.env, capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.linked(), ["fcitx5-lotus-server@caram.service"])
                self.assertEqual(self.recorded(), ["caram local"])

    def test_a_directory_server_out_of_reach(self) -> None:
        """A computer whose accounts moved from /etc/passwd to a directory server that is away at this start."""
        self.accounts("caram", "an")
        self.boot()
        self.accounts("caram")
        both = ["fcitx5-lotus-server@an.service", "fcitx5-lotus-server@caram.service"]
        for words in ("files systemd sss", "files ldap", "files winbind systemd", "sss files", "compat",
                      "files [NOTFOUND=return] nis", "* files", ""):
            with self.subTest(words):
                self.sources(words)
                self.boot()
                self.assertEqual((self.linked(), self.recorded()), (both, ["an local", "caram local"]))
        self.nsswitch.unlink()
        self.boot()
        self.assertEqual((self.linked(), self.recorded()), (both, ["an local", "caram local"]))
        self.sources("files  # sss")  # the computer's own files only: now the list is complete
        self.boot()
        self.assertEqual((self.linked(), self.recorded()), (both[1:], ["caram local"]))

    def test_an_account_once_seen_on_a_directory_server(self) -> None:
        """getent found it outside /etc/passwd: from then on its link is never taken away, whatever the lists say."""
        self.accounts("caram", "an")
        self.boot()
        self.accounts("caram")
        self.sources("files sss")
        (self.root / "getent/an").write_text("0", encoding="utf-8")
        self.boot()
        self.assertEqual(self.recorded(), ["an network", "caram local"])
        (self.root / "getent/an").unlink()
        self.sources("files")
        self.boot()
        self.assertEqual(self.linked(), ["fcitx5-lotus-server@an.service", "fcitx5-lotus-server@caram.service"])
        self.assertEqual(self.recorded(), ["an network", "caram local"])
        self.accounts("caram", "an")  # and back in /etc/passwd
        self.boot()
        self.assertEqual(self.recorded(), ["an local", "caram local"])

    def test_an_account_that_is_there_but_gets_no_server(self) -> None:
        """Its home is not mounted, or it may not log in: /etc/passwd has it, so it was not deleted."""
        self.accounts("caram", "mai")
        self.boot()
        (self.root / "home/mai").rmdir()
        self.boot()
        self.assertEqual(self.linked(), ["fcitx5-lotus-server@caram.service", "fcitx5-lotus-server@mai.service"])
        self.assertEqual(self.recorded(), ["caram local", "mai local"])

    def test_a_record_with_strange_lines(self) -> None:
        """A line that cannot be an account name names no file; one without its kind takes no link away."""
        self.accounts("caram")
        self.boot()
        self.record.write_text("caram local\n\n../caram local\n.hidden local\n* local\nodd\n", encoding="utf-8")
        self.boot()
        self.assertEqual(self.linked(), ["fcitx5-lotus-server@caram.service"])
        self.assertEqual(self.recorded(), ["caram local", "odd"])


if __name__ == "__main__":
    unittest.main()
