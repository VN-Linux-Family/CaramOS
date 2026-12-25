"""Homes on drives that the trial copy does not have, and drives that do not answer (review of 1.0.1: I1, M3, M4).

A network drive is a folder here that /proc/self/mountinfo of the test's computer calls one. A server that is switched off
is a program in which every look below that folder sleeps: the time limit has to end it."""

from __future__ import annotations

import json
import os
import shutil
import time
import unittest
from pathlib import Path
from unittest import mock

from test_homes import GID, OTHER, UID, HomesCase

from caramos_convert import accounts, checks, drives, homes, rehearse, texts
from caramos_convert.homes import Finding
from caramos_convert.trial import Mount

IDENT = "0f2c1d6e-6a0b-4d5e-9a57-0d3c8f3f9b11"
# In front of the program of the other process: this drive never answers.
ASLEEP = """\
import os, time
def _sleeping(call):
    def ask(path, *more, **how):
        if "/nethome" in os.fsdecode(path):
            time.sleep(600)
        return call(path, *more, **how)
    return ask
os.stat, os.open, os.lstat = map(_sleeping, (os.stat, os.open, os.lstat))
"""


class DrivesCase(HomesCase):
    def setUp(self) -> None:
        super().setUp()
        self.mounted({"/": "ext4"})

    def mounted(self, kinds: dict[str, str]) -> None:
        folder = self.root / "proc/self"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "mountinfo").write_text("".join(
            f"{number} 1 0:{number} / {place} rw,relatime shared:1 - {kind} server:/x rw\n"
            for number, (place, kind) in enumerate(kinds.items(), 20)))

    def at(self, user: str, uid: int, home: str, *, there: bool = True) -> Path:
        """An account whose home is somewhere else than in /home."""
        self.accounts.append(f"{user}:x:{uid}:{GID}::{home}:/bin/bash\n")
        (self.root / "etc/passwd").write_text("root:x:0:0::/root:/bin/sh\n" + "".join(self.accounts))
        folder = self.root / home.lstrip("/")
        if there:
            folder.mkdir(parents=True)
        return folder

    def asleep(self, seconds: float = 1) -> None:
        for name, value in (("PROGRAM", ASLEEP + drives.PROGRAM), ("SECONDS", seconds)):
            patch = mock.patch.object(drives, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def told(self) -> list[tuple[str, str, bool]]:
        return [(item.code, item.detail, item.stops) for item in self.problems()]


class UntriedTests(DrivesCase):
    def test_a_home_on_a_network_drive_is_named(self) -> None:
        """Also when root can read it, and nothing else speaks against it."""
        self.account("minh", OTHER, settings=False)
        self.at("lan", UID, "/nethome/lan")
        self.assertEqual([], [item for item in self.look() if item.user == "lan"])
        for kinds in ({"/": "ext4", "/nethome": "nfs4"}, {"/": "ext4", "/nethome": "autofs"}, {"/": "ext4", "/nethome": "ntfs3"},
                      # On a disk of this computer, but below a drive that the copy does not have.
                      {"/": "ext4", "/nethome": "nfs4", "/nethome/lan": "ext4"}):
            with self.subTest(kinds=kinds):
                self.mounted(kinds)
                self.assertIn(Finding("lan", homes.UNTRIED, None), self.look())

    def test_the_kinds_that_the_copy_has(self) -> None:
        self.at("lan", UID, "/data/lan")
        for kinds in ({"/": "ext4"}, {"/": "btrfs", "/data": "xfs"}, {"/": "ext4", "/data/lan": "ecryptfs"}, {}):
            with self.subTest(kinds=kinds):
                self.mounted(kinds)
                self.assertEqual([], self.look())

    def test_a_link_to_a_network_drive(self) -> None:
        self.at("lan", UID, "/nethome/lan")
        self.accounts.clear()
        self.at("lan", UID, "/home/lan", there=False)
        (self.root / "home").mkdir()
        (self.root / "home/lan").symlink_to("../nethome/lan")
        self.mounted({"/": "ext4", "/nethome": "nfs4"})
        self.assertEqual([Finding("lan", homes.UNTRIED, None)], self.look())
        [person] = rehearse.people(self.root)
        self.assertEqual(Path("/nethome/lan"), person.home)

    def test_the_way_to_a_home(self) -> None:
        mounts = [Mount(Path("/"), "ext4"), Mount(Path("/nethome"), "nfs4")]
        (self.root / "home").mkdir()
        for name, target in (("a", "/nethome/a"), ("b", "../srv/./b"), ("c", "c"), ("d", "/home/a/deep")):
            (self.root / "home" / name).symlink_to(target)
        for home, found in (("/home/a", ("/nethome/a", True)), ("/home/b/", ("/srv/b", False)), ("/home/new", ("/home/new", False)),
                            ("/home/d/../x", ("/nethome/a/x", True)), ("/nethome", ("/nethome", True)), ("/", ("/", False))):
            with self.subTest(home=home):
                self.assertEqual((Path(found[0]), found[1]), drives.resolve(self.root, mounts, home))
        # A link to itself has an end too.
        self.assertFalse(drives.resolve(self.root, mounts, "/home/c")[1])

    def test_a_fault_there_still_stops(self) -> None:
        """What can be seen before the yes is said before the yes."""
        home = self.at("lan", UID, "/nethome/lan")
        (home / ".config/dconf").mkdir(parents=True)
        (home / ".config/dconf/user").write_bytes(b"x")
        (home / ".config/dconf").chmod(0o500)
        self.mounted({"/": "ext4", "/nethome": "nfs4"})
        self.assertEqual([("lan", "not-writable", "/nethome/lan/.config/dconf/")], self.codes())

    def test_some_can_be_tried_and_some_cannot(self) -> None:
        self.account("lan", UID)
        self.at("minh", OTHER, "/nethome/minh")
        self.at("thao", OTHER + 1, "/nethome/thao")
        self.mounted({"/": "ext4", "/nethome": "nfs4"})
        # In the test the folders are not those of the two accounts, so nobody looks into them.
        with mock.patch.object(homes, "_from_afar", return_value={}):
            self.assertEqual([("home-untried", "minh thao", False)], self.told())

    def test_nobody_can_be_tried(self) -> None:
        self.at("lan", UID, "/home/lan")
        self.mounted({"/": "ext4", "/home": "nfs4"})
        self.assertEqual([("home-none", "drive:lan", True)], self.told())
        # An account whose home is open to its owner alone, and nobody else.
        self.mounted({"/": "ext4"})
        with mock.patch.object(homes, "_fscrypt_locked", lambda fd: True):
            self.assertEqual([("home-none", "closed:lan", True)], self.told())
        # A computer with no account at all has nobody to be tried.
        self.clear()
        (self.root / "etc/passwd").write_text("root:x:0:0::/root:/bin/sh\n")
        self.assertEqual([], self.told())


class SilentTests(DrivesCase):
    """The server is away, and the mount is a "hard" one: whoever looks waits in the kernel."""

    def setUp(self) -> None:
        super().setUp()
        self.account("lan", UID)
        self.at("minh", OTHER, "/nethome/minh")
        self.mounted({"/": "ext4", "/nethome": "nfs4"})
        self.asleep()
        self.begun = time.monotonic()

    def in_time(self) -> None:
        self.assertLess(time.monotonic() - self.begun, 20)

    def test_the_look_ends_and_names_the_account(self) -> None:
        self.assertEqual([("home-untried", "minh", False)], self.told())
        self.in_time()

    def test_the_account_is_in_the_list(self) -> None:
        accounts.write(self.root, IDENT)
        data = json.loads((self.root / accounts.ACCOUNTS).read_text(encoding="utf-8"))
        self.assertEqual({str(UID): "lan", str(OTHER): "minh"}, {uid: entry["user"] for uid, entry in data["accounts"].items()})
        self.in_time()

    def test_the_rehearsal_does_not_wait_either(self) -> None:
        self.assertEqual(["lan", "minh"], [person.name for person in rehearse.people(self.root)])
        self.in_time()

    def test_a_look_that_dies_is_in_the_log(self) -> None:
        """The accounts count as untried, and the log has to say why."""
        with (mock.patch.object(drives, "PROGRAM", "raise SystemExit(9)"),
              self.assertLogs("caramos_convert", "WARNING") as logged):
            self.assertEqual({}, drives.ask("there", ["/nethome/minh"]))
        self.assertIn("ended by itself, without 1 of 1", logged.output[0])

    def test_nothing_of_the_other_process_stays(self) -> None:
        self.look()
        mine = {line.split()[1] for path in Path("/proc").glob("[0-9]*/status")
                for line in _lines(path) if line == f"PPid:\t{os.getpid()}"}
        self.assertEqual(set(), mine)


def _lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


class AwayTests(DrivesCase):
    """The drive is not mounted, as at a start of the computer before the network is up."""

    def setUp(self) -> None:
        super().setUp()
        self.account("lan", UID)
        self.at("minh", OTHER, "/nethome/minh", there=False)

    def listed(self, known: dict[int, str] | None = None) -> list[str]:
        shutil.rmtree(self.root / "var", ignore_errors=True)
        accounts.write(self.root, IDENT, known or {})
        data = json.loads((self.root / accounts.ACCOUNTS).read_text(encoding="utf-8"))
        return [entry["user"] for entry in data["accounts"].values()]

    def test_fstab_knows_the_drive(self) -> None:
        self.assertEqual(["lan"], self.listed())
        (self.root / "etc/fstab").write_text("# x\nserver:/x /nethome nfs defaults 0 0\n/dev/sda2 none swap sw 0 0\n")
        self.assertEqual(["lan", "minh"], self.listed())
        self.assertEqual([("home-untried", "minh", False)], self.told())
        # It is mounted, and there is no such folder: the account has no home.
        self.mounted({"/": "ext4", "/nethome": "nfs4"})
        self.assertEqual(["lan"], self.listed())

    def test_the_conversion_knows_the_account(self) -> None:
        """From the journal, which was written while the drive was there."""
        self.assertEqual(["lan", "minh"], self.listed({OTHER: "minh"}))
        # Of somebody who is gone since, or whose number is somebody else's now.
        self.assertEqual(["lan"], self.listed({OTHER: "binh", OTHER + 7: "gone"}))


class WordsTests(unittest.TestCase):
    def test_the_problems(self) -> None:
        self.assertIn("home-untried", texts.NOT_STOPPING)
        self.assertIn("home-untried", checks.WARNINGS)
        self.assertIn("home-none", texts.STOPPING)
        for lang in texts.LANGUAGES:
            with self.subTest(lang=lang):
                self.assertIn(texts.joined(lang, ["lan", "minh"]), texts.problem(lang, "home-untried", "lan minh")[0])
                drive, command = texts.problem(lang, "home-none", "drive:lan drive:minh")
                self.assertIn(texts.joined(lang, ["lan", "minh"]), drive)
                self.assertTrue(command.startswith("sudo adduser --home /srv/"), command)
                closed, command = texts.problem(lang, "home-none", "drive:lan closed:minh")
                # Whoever logs in opens their home: no new account is needed.
                self.assertEqual("", command)
                self.assertIn("minh", closed)
                self.assertNotEqual(drive, closed)
                self.assertNotIn("{", drive + closed)

    def test_one_account_is_not_spoken_of_as_several(self) -> None:
        several = {"vi": ("các tài khoản",), "en": ("These accounts", " their ", "they are checked")}
        for code in texts.UNTRIED:
            for lang in texts.LANGUAGES:
                with self.subTest(code=code, lang=lang):
                    one, two = (texts.problem(lang, code, names)[0] for names in ("minh", "lan minh"))
                    self.assertIn("minh", one)
                    self.assertNotIn("{", one)
                    self.assertEqual([], [word for word in several[lang] if word in one])
                    self.assertIn(several[lang][0], two)

    def test_the_promise_of_the_trial(self) -> None:
        """It says "every account" only when it is every account."""
        offer = {"download_bytes": 1, "disk_bytes": 1, "problems": []}
        some = {"code": "home-untried", "detail": "minh", "stops": False}
        closed = {"code": "home-unseen", "detail": "thao", "stops": False}
        for lang, heading in (("vi", "Bạn nên biết"), ("en", "Good to know")):
            whole, *others = ["\n".join(map(texts.flat, texts.offer_lines(lang, {**offer, "problems": problems})))
                              for problems in ([], [some], [closed], [{"code": "battery", "detail": "3", "stops": False}])]
            self.assertNotIn(heading, whole)
            self.assertIn(heading, others[0])
            self.assertIn(heading, others[1])
            self.assertEqual(whole, others[2])


if __name__ == "__main__":
    unittest.main()
