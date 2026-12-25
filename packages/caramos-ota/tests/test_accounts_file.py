"""Who was here before the handover (caramos_ota_update.accounts_file; plan 4b Task 7, design 4.3 and 4.5).

Every test has a root of its own with an /etc/passwd, a folder of user steps and a ledger. The files are read back by
the ones that read them on a computer: the per-user runner of caramos-settings-common and its login snippet, from
packages/caramos-desktop. The source package of caramos-ota has no other packages, so those tests are left out there.
"""

from __future__ import annotations

import errno
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from uuid import UUID

from caramos_ota_update import accounts_file
from caramos_ota_update.accounts_file import accounts, baseline, write, write_done
from caramos_ota_update.seed import SEED_SOURCE, runs_on_packages

REPO = Path(__file__).resolve().parents[3]
COMMON = REPO / "packages/caramos-desktop/payload/caramos-settings-common"
LIBRARY = COMMON / "usr/lib/caramos"
SNIPPET = COMMON / "etc/X11/Xsession.d/97caramos-user-steps"

NOW = "2027-01-10T08:00:00+07:00"
RELEASE = "1.7.0.1"
ACCOUNTS = "var/lib/caramos/accounts.json"
DONE = "var/lib/caramos/handover-done"
STEPS = "usr/share/caramos/user-steps"

FIRST = "20261001090000_first"
SECOND = "20261002090000_second"
THIRD = "20261003090000_third"

SYSTEM_USERS = """root:x:0:0:root:/root:/bin/bash
daemon:x:1:1:daemon:/usr/sbin:/usr/sbin/nologin
systemd-network:x:998:998:systemd Network Management:/:/usr/sbin/nologin
nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin
libvirt-qemu:x:64055:994:Libvirt Qemu,,,:/var/lib/libvirt:/usr/sbin/nologin
"""
LAN = "lan:x:1000:1000:Lan,,,:/home/lan:/bin/bash\n"


def person(uid: int, name: str) -> str:
    return f"{name}:x:{uid}:{uid}:{name}:/home/{name}:/bin/bash\n"


def ledger_of(*ran: str, superseded: tuple[str, ...] = ()) -> dict:
    """A ledger as the runner writes it: a migration that ran has its manifest as the source."""

    records = [{"id": name, "applied_at": NOW, "source": f"/usr/lib/python3/{name}/manifest.json"} for name in ran]
    records += [{"id": name, "applied_at": NOW, "source": SEED_SOURCE} for name in superseded]
    return {"schema": 1, "applied_migrations": records}


class AccountsCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-accounts-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "root"
        self.steps = self.root / STEPS
        self.steps.mkdir(parents=True)
        (self.root / "etc").mkdir()
        self.passwd(SYSTEM_USERS + LAN)

    def passwd(self, text: str | bytes) -> None:
        (self.root / "etc/passwd").write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))

    def login_defs(self, text: str) -> None:
        (self.root / "etc/login.defs").write_text(text, encoding="utf-8")

    def add_step(self, number: int, migration: str | None, scope: str = "all", *, before: int = 0) -> Path:
        """A step file; `before`: how many lines stand above the one that names the migration."""

        path = self.steps / f"{number:04d}-{scope}-fix.py"
        line = f"# migration: {migration}\n" if migration is not None else ""
        path.write_text("#\n" * before + line + '"""A step."""\n\n\ndef run(session):\n    pass\n', encoding="utf-8")
        return path

    def write(self, ledger: dict | None = None) -> dict:
        write(self.root, ledger=ledger if ledger is not None else ledger_of(), now=NOW)
        return self.read(ACCOUNTS)

    def read(self, relative: str) -> dict:
        return json.loads((self.root / relative).read_text(encoding="utf-8"))


class AccountsTests(AccountsCase):
    def test_system_accounts_and_nobody_are_not_listed(self) -> None:
        self.passwd(SYSTEM_USERS + LAN + person(1001, "minh") + person(60000, "last") + person(60001, "container"))
        self.assertEqual({1000: "lan", 1001: "minh", 60000: "last"}, accounts(self.root))

    def test_thirty_accounts(self) -> None:
        """A school's computer: every pupil is in the file."""

        names = {1000 + number: f"hs{number:02d}" for number in range(30)}
        self.passwd(SYSTEM_USERS + "".join(person(uid, name) for uid, name in names.items()))
        data = self.write()
        self.assertEqual({str(uid): {"user": name, "mode": "handover"} for uid, name in names.items()},
                         data["accounts"])
        self.assertEqual(sorted(data["accounts"], key=int), list(data["accounts"]))

    def test_the_range_of_login_defs(self) -> None:
        self.passwd(person(500, "old") + LAN + person(70000, "far"))
        self.login_defs("# UID_MIN 1\nMAIL_DIR /var/mail\nUID_MIN\t\t\t  500\nUID_MAX\t\t\t69999\nSYS_UID_MIN 100\n")
        self.assertEqual({500: "old", 1000: "lan"}, accounts(self.root))
        # A line that useradd does not understand either: its own number counts.
        self.login_defs("UID_MIN many\nUID_MAX\n")
        self.assertEqual({1000: "lan"}, accounts(self.root))

    def test_a_passwd_file_as_people_leave_it(self) -> None:
        """What glibc skips is skipped, two names of one uid give the one that a login gets, and a name in an old
        encoding harms nobody else's entry."""

        self.passwd(b"\n#gone:x:1001:1001::/home/gone:/bin/bash\n+:::::::\n+@staff:x:1002:1002:::\n"
                    b"  lan:x:1000:1000:L\xea Lan:/home/lan:/bin/bash\nlan2:x:1000:1000::/home/lan:/bin/bash\n"
                    b":x:1003:1003::/home/x:/bin/bash\nbroken:x\nword:x:one:1::/:/bin/sh\nminh:x:1004:1004::/m:/bin/sh")
        self.assertEqual({1000: "lan", 1004: "minh"}, accounts(self.root))

    def test_no_directory_server_is_asked(self) -> None:
        """Only the file is read: getent, and Python's pwd, ask a school's directory server, which may be slow."""

        refuse = mock.Mock(side_effect=AssertionError("a command or a name service was asked"))
        with mock.patch("subprocess.Popen", refuse), mock.patch("os.posix_spawn", refuse), \
                mock.patch("pwd.getpwall", refuse), mock.patch("pwd.getpwuid", refuse), \
                mock.patch("pwd.getpwnam", refuse):
            self.assertEqual({"1000": {"user": "lan", "mode": "handover"}}, self.write()["accounts"])


class BaselineTests(AccountsCase):
    def test_baseline_stops_at_a_skipped_migration(self) -> None:
        """H3: the migration of step 2 came after the handover in the same plan and changed no account."""

        self.add_step(1, FIRST)
        self.add_step(2, SECOND)
        self.add_step(3, THIRD)
        self.assertEqual({"cinnamon": 1, "xfce": 1},
                         baseline(self.steps, ledger_of(FIRST, THIRD, superseded=(SECOND,))))
        self.assertEqual({"cinnamon": 1, "xfce": 1}, baseline(self.steps, ledger_of(FIRST, THIRD)))
        self.assertEqual({"cinnamon": 3, "xfce": 3}, baseline(self.steps, ledger_of(FIRST, SECOND, THIRD)))
        self.assertEqual({"cinnamon": 0, "xfce": 0}, baseline(self.steps, ledger_of()))

    def test_baseline_per_desktop(self) -> None:
        self.add_step(1, FIRST, "cinnamon")
        self.add_step(2, SECOND, "xfce")
        self.add_step(3, THIRD, "all")
        self.assertEqual({"cinnamon": 3, "xfce": 0},
                         baseline(self.steps, ledger_of(FIRST, THIRD, superseded=(SECOND,))))
        self.assertEqual({"cinnamon": 0, "xfce": 3}, baseline(self.steps, ledger_of(SECOND, THIRD)))
        self.assertEqual({"cinnamon": 1, "xfce": 2}, baseline(self.steps, ledger_of(FIRST, SECOND)))

    def test_a_step_without_a_migration_stops_it(self) -> None:
        for named in ("none", None):
            with self.subTest(named=named):
                self.add_step(1, FIRST)
                self.add_step(2, named)
                self.add_step(3, THIRD)
                self.assertEqual({"cinnamon": 1, "xfce": 1}, baseline(self.steps, ledger_of(FIRST, THIRD)))

    def test_the_line_is_one_of_the_first_twenty(self) -> None:
        self.add_step(1, FIRST, before=19)
        self.add_step(2, SECOND, before=20)
        self.assertEqual({"cinnamon": 1, "xfce": 1}, baseline(self.steps, ledger_of(FIRST, SECOND)))

    def test_no_steps(self) -> None:
        self.assertEqual({"cinnamon": 0, "xfce": 0}, baseline(self.steps, ledger_of(FIRST)))
        self.assertEqual({"cinnamon": 0, "xfce": 0}, baseline(self.root / "missing", ledger_of(FIRST)))

    def test_a_migration_of_a_version_ran(self) -> None:
        """The record that a 1.0.x computer got from its version number counts as one that ran."""

        self.add_step(1, "v1_0_9")
        ledger = {"schema": 1, "applied_migrations": [
            {"id": "v1_0_9", "release": "1.0.9", "applied_at": None, "source": "legacy-version-bootstrap"}]}
        self.assertEqual({"cinnamon": 1, "xfce": 1}, baseline(self.steps, ledger))


class FileTests(AccountsCase):
    def test_the_accounts_file(self) -> None:
        """S7, field by field."""

        self.add_step(1, FIRST, "cinnamon")
        data = self.write(ledger_of(FIRST))
        self.assertEqual({"schema": 1, "id": data["id"], "system": "handover", "recorded_at": NOW,
                          "baseline": {"cinnamon": 1, "xfce": 0},
                          "accounts": {"1000": {"user": "lan", "mode": "handover"}}}, data)
        self.assertEqual(4, UUID(data["id"]).version)
        self.assertIn(f' "id": "{data["id"]}",', (self.root / ACCOUNTS).read_text(encoding="utf-8").splitlines())
        self.assertFalse(runs_on_packages(root=self.root), "the marker is written by write_done alone")

    def test_the_done_marker(self) -> None:
        write_done(self.root, release=RELEASE, now=NOW)
        self.assertEqual({"schema": 1, "release": RELEASE, "at": NOW}, self.read(DONE))
        self.assertTrue(runs_on_packages(root=self.root))

    def test_the_time_of_the_files(self) -> None:
        """The runner at the login compares a home with the time of the file, not with what is written in it: on a
        computer whose clock runs behind the step gives another time than the clock's (handover_step._now)."""

        self.write()
        write_done(self.root, release=RELEASE, now=NOW)
        for name in (ACCOUNTS, DONE):
            self.assertEqual(datetime.fromisoformat(NOW).timestamp(), (self.root / name).stat().st_mtime, name)

    def test_a_second_run_writes_a_new_file(self) -> None:
        """A handover that was cut before its marker writes the file again: another id, the accounts of now."""

        first = self.write()
        self.passwd(SYSTEM_USERS + LAN + person(1001, "minh"))
        second = self.write()
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(["1000", "1001"], list(second["accounts"]))

    def test_the_modes(self) -> None:
        """Every account reads both files at its login, whatever umask the update runs with, and also when the folder
        was made for root alone."""

        for before in (None, 0o700):
            with self.subTest(folder=before):
                folder = self.root / "var/lib/caramos"
                if before is not None:
                    folder.chmod(before)
                old = os.umask(0o077)
                try:
                    self.write()
                    write_done(self.root, release=RELEASE, now=NOW)
                finally:
                    os.umask(old)
                self.assertEqual(0o755, stat.S_IMODE(folder.stat().st_mode))
                self.assertEqual({"accounts.json": 0o644, "handover-done": 0o644},
                                 {path.name: stat.S_IMODE(path.lstat().st_mode) for path in folder.iterdir()})

    def test_a_link_is_not_written_through(self) -> None:
        """A link in the place of the file, or of the temporary one, is replaced; what it leads to stays."""

        folder = self.root / "var/lib/caramos"
        folder.mkdir(parents=True)
        target = self.root / "target"
        for relative in (ACCOUNTS, DONE):
            path = self.root / relative
            for link in (path, path.with_name(f".{path.name}{accounts_file.TEMPORARY}")):
                with self.subTest(link=link.name):
                    path.unlink(missing_ok=True)
                    target.write_text("keep\n", encoding="utf-8")
                    link.symlink_to(target)
                    self.write()
                    write_done(self.root, release=RELEASE, now=NOW)
                    self.assertEqual("keep\n", target.read_text(encoding="utf-8"))
                    self.assertEqual(["accounts.json", "handover-done"], sorted(os.listdir(folder)))
                    self.assertFalse(path.is_symlink())

    def test_synced_before_its_name(self) -> None:
        """After a power cut each file is whole or not there: its content is synced before the rename, the folder
        after it."""

        for relative, call in ((ACCOUNTS, lambda: write(self.root, ledger=ledger_of(), now=NOW)),
                               (DONE, lambda: write_done(self.root, release=RELEASE, now=NOW))):
            with self.subTest(file=relative):
                order: list[str] = []
                fsync, replace = os.fsync, os.replace

                def logged_fsync(fd: int) -> None:
                    order.append(f"sync {Path(os.readlink(f'/proc/self/fd/{fd}')).relative_to(self.root)}")
                    fsync(fd)

                def logged_replace(source: Path, target: Path) -> None:
                    order.append(f"rename {Path(target).relative_to(self.root)}")
                    replace(source, target)

                with mock.patch("os.fsync", logged_fsync), mock.patch("os.replace", logged_replace):
                    call()
                name = Path(relative).name
                self.assertEqual([f"sync var/lib/caramos/.{name}{accounts_file.TEMPORARY}", f"rename {relative}",
                                  "sync var/lib/caramos"], order[-3:])
                if relative == ACCOUNTS:
                    self.assertEqual("sync var/lib", order[0], "the new folder itself is on the disk")

    def test_a_full_disk_leaves_what_was_there(self) -> None:
        """The error keeps its number, which the step reads as "disk"; no half file, no temporary file."""

        before = self.write()
        for name, call in (("accounts.json", self.write),
                           ("handover-done", lambda: write_done(self.root, release=RELEASE, now=NOW))):
            with self.subTest(file=name):
                full = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
                with mock.patch("os.fsync", side_effect=full), self.assertRaises(OSError) as caught:
                    call()
                self.assertEqual(errno.ENOSPC, caught.exception.errno)
                self.assertEqual(["accounts.json"], os.listdir(self.root / "var/lib/caramos"))
                self.assertEqual(before, self.read(ACCOUNTS))


@unittest.skipUnless(COMMON.exists(), "the source package has no other packages")
class RunnerTests(AccountsCase):
    """What the per-user runner makes of these files."""

    @classmethod
    def setUpClass(cls) -> None:
        sys.path.insert(0, str(LIBRARY))
        cls.addClassCleanup(sys.path.remove, str(LIBRARY))
        writes = sys.dont_write_bytecode
        sys.dont_write_bytecode = True   # no __pycache__ in the payload of caramos-desktop
        try:
            from caramos_user_steps import accounts as reader, decide, main, stamp, steps
        finally:
            sys.dont_write_bytecode = writes
        cls.reader, cls.decide, cls.main, cls.stamp, cls.step_files = reader, decide, main, stamp, steps

    def test_the_format_is_the_runners(self) -> None:
        self.assertEqual((self.reader.ACCOUNTS, self.reader.HANDOVER_DONE), (Path(ACCOUNTS), Path(DONE)))
        self.assertEqual(self.main.STEPS, Path(STEPS))
        self.add_step(1, FIRST, "cinnamon")
        self.passwd(SYSTEM_USERS + LAN + person(1001, "minh"))
        data = self.write(ledger_of(FIRST))
        read = self.reader.read_accounts(self.root / ACCOUNTS)
        self.assertEqual((data["id"], "handover", NOW, {"cinnamon": 1, "xfce": 0}),
                         (read.id, read.system, read.recorded_at, read.baseline))
        self.assertEqual({1000: ("lan", "handover"), 1001: ("minh", "handover")},
                         {uid: (entry.user, entry.mode) for uid, entry in read.accounts.items()})
        self.assertEqual([], self.snippet_calls(f"cinnamon 1\naccounts {data['id']}\n"),
                         "an account that has been through this file starts no program")
        self.assertEqual(["cinnamon"], self.snippet_calls("cinnamon 1\naccounts another\n"))

    def snippet_calls(self, stamp: str) -> list[str]:
        """One login through the login snippet, for an account with this stamp; how the runner was called."""

        base = self.root.parent
        calls, runner, copy = base / "calls", base / "runner", base / "97caramos-user-steps"
        calls.unlink(missing_ok=True)
        runner.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >>'{calls}'\n", encoding="utf-8")
        runner.chmod(0o755)
        text = SNIPPET.read_text(encoding="utf-8")
        for line, path in (("_caramos_us_runner=/usr/lib/caramos/user-steps", runner),
                           ("_caramos_us_steps=/usr/share/caramos/user-steps", self.steps),
                           ("_caramos_us_accounts=/var/lib/caramos/accounts.json", self.root / ACCOUNTS)):
            self.assertEqual(1, text.count(line + "\n"), line)
            text = text.replace(line + "\n", f"{line.split('=')[0]}='{path}'\n")
        copy.write_text(text, encoding="utf-8")
        stamp_path = base / "home/.local/state/caramos/user-steps"
        stamp_path.parent.mkdir(parents=True, exist_ok=True)
        stamp_path.write_text(stamp, encoding="utf-8")
        result = subprocess.run(["/bin/sh", "-e", "-c", f". '{copy}'"], capture_output=True, text=True, timeout=60,
                                env={"HOME": str(base / "home"), "PATH": "/usr/bin:/bin",
                                     "DESKTOP_SESSION": "cinnamon"})
        self.assertEqual((0, ""), (result.returncode, result.stderr))
        return calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []

    def test_the_same_steps_as_the_runner(self) -> None:
        """Both read the folder alike: with every migration run, the baseline is the runner's newest step."""

        self.add_step(8, FIRST, "cinnamon")
        self.add_step(9, FIRST, "all")
        self.add_step(10, FIRST, "xfce")
        for name in ("0011-gnome-x.py", "0012-all-x.txt", "13-all-x.py", "user-only.dconf-profile"):
            (self.steps / name).write_text(f"# migration: {FIRST}\n", encoding="utf-8")
        (self.steps / "0007-all-folder.py").mkdir()
        found = baseline(self.steps, ledger_of(FIRST))
        self.assertEqual({"cinnamon": 9, "xfce": 10}, found)
        self.assertEqual(found, {name: self.step_files.latest(self.steps, name) for name in found})

    def test_the_first_step_of_cinnamon_runs_for_everybody(self) -> None:
        """Step 0001 (the wallpaper collection) has to run in every account that is there at the handover, also when
        every migration has run."""

        migrations = Path(accounts_file.__file__).with_name("migrations")
        ran = ledger_of(*(path.name for path in migrations.iterdir() if path.is_dir()))
        self.assertGreater(len(ran["applied_migrations"]), 100)
        self.assertEqual(0, baseline(COMMON / STEPS, ran)["cinnamon"])

    def test_decide_with_this_file(self) -> None:
        self.add_step(1, FIRST)
        self.add_step(2, SECOND)
        self.write(ledger_of(FIRST, superseded=(SECOND,)))
        write_done(self.root, release=RELEASE, now=NOW)
        listed = self.decision(1000, "lan", older=False)
        self.assertEqual((self.decide.RUN, 1), (listed.action, listed.start))
        new = self.decision(1001, "minh", older=False)
        self.assertEqual((self.decide.STAMP, 2), (new.action, new.start))
        # Another person with the uid of an account that is gone.
        self.assertEqual(self.decide.STAMP, self.decision(1000, "hoa", older=False).action)
        # An account of a directory server is not in /etc/passwd: its home is older than the marker.
        network = self.decision(1234567, "gv.hoa", older=True)
        self.assertEqual((self.decide.RUN, 1), (network.action, network.start))

    def decision(self, uid: int, user: str, *, older: bool):
        home = self.root.parent / user
        database = home / ".config/dconf/user"
        database.parent.mkdir(parents=True, exist_ok=True)
        database.write_bytes(b"")
        when = (self.root / DONE).stat().st_mtime + (-86400 if older else 60)
        os.utime(database, (when, when))
        return self.decide.decide(
            stamp=self.stamp.Stamp(),
            latest=self.step_files.latest(self.steps, "cinnamon"),
            account=self.decide.Account(uid, user, "cinnamon"),
            home_older=self.main.home_older(home, self.root, {}),
            accounts=self.reader.read_accounts(self.root / ACCOUNTS),
            ready=self.reader.system_ready(self.root),
            converting=self.reader.converting(self.root),
        )


if __name__ == "__main__":
    unittest.main()
