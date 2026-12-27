"""The whole conversion of a Linux Mint in a fake root, with the real apt, dpkg, caramos-convert and caramos-desktop
packages (whole.py; plan-phase-3 Task 9; TC-MS-22, TC-CONV-08). What a converted computer has is compared with what a
CaramOS computer has that got the same packages without a conversion, not with what the code writes."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import types
import unittest
import unittest.mock
from pathlib import Path

import cuts
from aptrepo import LOTUS, MINT, PPA
from computer import ACCOUNT
from whole import (ACCOUNTS, APP, COMMON, CONVERT, FLAG, FOUR, LEDGER, OTA, PARTS, RELEASE, STARTED, Whole,
                   differences, fresh_folder, ours, processes)

from caramos_convert import finish, install, locks, offer, support

# It says what the build of the ISO marks as installed by hand.
ISO_IMAGE = Path(__file__).resolve().parents[3] / "tools/build/iso_image.py"
ASIDE = "var/lib/caramos/before-caramos"
WAY_BACK = f"{ASIDE}/CACH-QUAY-LAI.txt"
# What a person may have added: a second entry for Lotus and for CaramOS's PPA under other names (TC-MS-22), and a PPA of
# somebody else's.
PERSONS_LOTUS = f"/{PARTS}/lotus.list", f"deb [trusted=yes] {LOTUS} noble main\n"
PERSONS_PPA = f"/{PARTS}/caram-os.list", f"deb [trusted=yes] {PPA} noble main\n"
OTHER_PPA = (f"/{PARTS}/someone-else-ubuntu-tools-noble.sources",
             "Types: deb\nURIs: https://ppa.launchpadcontent.net/someone-else/tools/ubuntu/\nSuites: noble\n"
             "Components: main\nSigned-By: /etc/apt/keyrings/someone-else.gpg\n")
# Files with other bytes at the four paths: an old key of Lotus, a source that is switched off (TC-MS-22).
OTHER_BYTES = {
    f"/{PARTS}/caramos-ppa.sources": f"Types: deb\nURIs: {PPA}\nSuites: noble\nComponents: main\nEnabled: no\n",
    "/usr/share/keyrings/caramos-archive-keyring.gpg": b"an old key of the PPA\n",
    f"/{PARTS}/fcitx5-lotus.list": f"# deb [trusted=yes] {LOTUS} noble main\n",
    "/etc/apt/keyrings/fcitx5-lotus.gpg": b"an older key of Lotus\n",
}
# The packages of CaramOS that a computer has after a conversion of each edition.
CARAMOS = {edition: {f"caramos-desktop-{edition}", f"caramos-settings-{edition}", COMMON, "caramos-branding", OTA}
           for edition in ("cinnamon", "xfce")}


class WholeCase(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.tmp = fresh_folder(self.addCleanup, "caramos-convert-whole-")
        self.number = 0

    def computer(self, **how: object) -> Whole:
        self.number += 1
        return Whole(self.tmp / str(self.number), **how)

    def convert(self, computer: Whole, *argv: str) -> None:
        code = computer.run(*argv)
        self.assertEqual(code, 0, f"{computer.output()[-4000:]}\n{computer.story()}")
        self.assertEqual(computer.result()["code"], "converted")

    def assert_caramos(self, computer: Whole) -> None:
        """What every converted computer has."""
        # Before what_is_missing(), whose look at apt makes the folder of the private view.
        self.assertFalse((computer.root / "var/cache/caramos-convert").exists())
        self.assertFalse((computer.root / "usr/share/caramos-convert").exists())
        states = computer.states()
        self.assertEqual({name: state for name, state in states.items() if state != "ii"}, {})
        self.assertNotIn(CONVERT, states)
        self.assertLessEqual(CARAMOS[computer.edition], set(states))
        self.assertEqual(finish.what_is_missing(computer.edition, computer.root), [])
        ledger = json.loads(computer.read(LEDGER))
        self.assertIsInstance(ledger["seeded"], dict)
        self.assertTrue((computer.root / RELEASE).exists())
        self.assertEqual(finish._system(computer.root), "caramos")
        accounts = json.loads(computer.read(ACCOUNTS))
        self.assertEqual((accounts["schema"], accounts["system"]), (1, "converted"))
        self.assertEqual(accounts["accounts"], {str(ACCOUNT): {"user": "lan", "mode": "converted"}})
        self.assertTrue((computer.root / FLAG).exists())
        self.assertIsNone(computer.journal())
        left = [path.relative_to(computer.root).as_posix() for path in computer.root.rglob("*")
                if re.search(r"\.dpkg-(dist|old|new|tmp|bak)$|\.ucf-", path.name)]
        self.assertEqual(left, [])
        self.assertLessEqual({OTA, COMMON, "caramos-branding", f"caramos-settings-{computer.edition}", "fcitx5-lotus"},
                             computer.manual())

    def entries(self, computer: Whole) -> list[str]:
        """Every switched-on address of a source of the computer, once for each time it is there."""
        found = []
        files = [computer.root / "etc/apt/sources.list", *sorted((computer.root / PARTS).iterdir())]
        for path in files:
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".sources":
                for stanza in text.split("\n\n"):
                    if re.search(r"^Enabled:\s*no", stanza, re.MULTILINE | re.IGNORECASE):
                        continue
                    found += [uri for line in re.findall(r"^URIs:(.*)$", stanza, re.MULTILINE) for uri in line.split()]
            else:
                found += [match for match in re.findall(r"^\s*deb\s+(?:\[[^]]*\]\s+)?(\S+)", text, re.MULTILINE)]
        return [uri.rstrip("/") for uri in found]

    def fresh(self, edition: str) -> Whole:
        """A CaramOS of that edition that got the same packages without a conversion, as the ISO build installs them
        (design 4.7 step 3): the desktop package and by name what CaramOS's packages recommend, then those marked "manual"
        that the build marks."""
        computer = self.computer(edition=edition)
        view = computer.view
        with unittest.mock.patch.dict(os.environ, computer.environment, clear=True):
            view.release = "22.3"
            view.prepare(release="22.3")
            view.update()
            names, _ = offer.packages(view, edition)
            names = install.wanted(names, edition)
            view.fetch(names, lambda *_: None)
            done = locks.run([*view.install_command(names), "--no-remove"], view.environment() | locks.UNATTENDED)
            self.assertEqual(done.returncode, 0, f"{done.stdout}{done.stderr}")
            manual = subprocess.run([sys.executable, "-I", "-B", str(ISO_IMAGE), "manual", str(computer.root), "--edition", edition],
                                    capture_output=True, text=True, check=True).stdout.split()
            self.assertEqual(locks.run(["apt-mark", "-c", str(view.work / "apt.conf"), "manual", *manual],
                                       view.environment()).returncode, 0)
        computer.dpkg_ok("--purge", CONVERT)
        self.assertFalse((computer.root / "var/cache/caramos-convert").exists())
        return computer


class HostHookTests(WholeCase):
    def test_a_hook_that_outlives_dpkg_is_waited_for(self) -> None:
        """dpkg does not wait for a status-logger of the computer that runs the tests, such as needrestart's on GitHub's
        runners. One that starts a program after fakeroot has ended its server waits for ever, and with it who reads
        dpkg's stderr (harness.py): a cut hung that way now and then. Here is a hook that is always late."""
        def too_long(*_: object) -> None:
            raise AssertionError("the call does not end:\n" + "\n".join(processes(base)))

        base = (self.tmp / "1").resolve()
        self.addCleanup(Whole.end_leftovers, types.SimpleNamespace(base=base))
        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, too_long))
        self.addCleanup(signal.alarm, 0)
        # With a hook of its own on the computer that runs the tests, the first install can come to it too.
        signal.alarm(120)
        computer = self.computer()
        self.assertEqual(computer.apt("update").returncode, 0)
        for number, (program, *args) in enumerate(((computer.dpkg, "--configure", "-a"),
                                                   (computer.dpkg, "--install", "/nowhere.deb"),
                                                   (computer.apt, "install", "nemo"))):
            with self.subTest(args=args):
                late = computer.root / f"tmp/late{number}"
                (base / "home/.dpkg.cfg").write_text(
                    "status-logger=exec python3 -c 'import sys, time, os; sys.stdin.buffer.read(); time.sleep(1); "
                    f'os.execv("/bin/sh", ["sh", "-c", "touch {late}"])\'\n', encoding="utf-8")
                signal.alarm(30)
                done = program(*args)
                signal.alarm(0)
                self.assertEqual(done.returncode != 0, "/nowhere.deb" in args, done.stdout + done.stderr)
                # apt gives dpkg a terminal of its own, so a hook that outlives apt holds nothing that somebody reads.
                self.assertTrue(late.exists() or program == computer.apt, done.stdout + done.stderr)


class EditionTests(WholeCase):
    def test_both_editions(self) -> None:
        for edition in ("cinnamon", "xfce"):
            with self.subTest(edition=edition):
                computer = self.computer(edition=edition)
                self.convert(computer)
                self.assert_caramos(computer)
                self.assertEqual(computer.reboots(), 0)
                self.assertIn("window result:converted", computer.story())
                # As a CaramOS computer that got the same packages without a conversion: apart from what the conversion
                # leaves for the way back and for the runner, and caramos-ota's lock file, which the conversion held and
                # which caramos-ota opens anew, empty, at its first check (caramos_ota/privilege.py). The wish for the App
                # Center is the conversion's alone: the ISO has it already, and that check takes the wish away.
                converted, made = computer.end_state(), self.fresh(edition).end_state()
                for state in (converted, made):
                    state["files"] = {name: entry for name, entry in state["files"].items()
                                      if not name.startswith((ASIDE, ACCOUNTS, "var/lib/caramos-ota/lock"))}
                self.assertIn(str(finish.APP_CENTER), converted["files"])
                del converted["files"][str(finish.APP_CENTER)]
                self.assertEqual(differences(converted, made), [])
                self.assertEqual(computer.manual(), self.fresh_manual)

    def setUp(self) -> None:
        super().setUp()
        self.fresh_manual: set[str] = set()

    def fresh(self, edition: str) -> Whole:
        computer = super().fresh(edition)
        self.fresh_manual = computer.manual()
        return computer

    def test_from_22_1_xfce(self) -> None:
        """Mint's own way to 22.3 first (Task 5), then CaramOS."""
        computer = self.computer(edition="xfce", release="22.1")
        computer.write(*PERSONS_LOTUS)
        self.convert(computer)
        self.assert_caramos(computer)
        self.assertEqual(support.release(computer.root), ("22.3", "zena"))
        self.assertNotIn("gdebi", computer.states())
        self.assertEqual(computer.states()["captain"], "ii")
        mint_list = computer.read(f"/{PARTS}/official-package-repositories.list")
        self.assertIn(f"{MINT} zena main", mint_list)
        self.assertNotIn("xia", mint_list)
        self.assertTrue((computer.root / ASIDE / "apt-mint/official-package-repositories.list").exists())
        self.assertNotIn("official-package-repositories", computer.read(f"/{WAY_BACK}"))
        self.assertEqual((computer.root / "var/lib/caramos/before-caramos/apt/lotus.list").read_text(encoding="utf-8"),
                         PERSONS_LOTUS[1])


class SourcesTests(WholeCase):
    def test_apt_files_have_one_owner(self) -> None:
        """TC-MS-22: on a plain Mint; with a Lotus source and a PPA source of the person's under other names; with files
        of other bytes at all four paths. Before the yes /etc/apt does not change; dpkg asks nothing; at the end each of
        the four files belongs to its package, with its bytes."""
        for case in ("plain", "persons", "other bytes"):
            with self.subTest(case=case):
                computer = self.computer(window={"offer": [{"answer": "later"}]})
                persons = {"persons": dict((PERSONS_LOTUS, PERSONS_PPA)), "other bytes": OTHER_BYTES}.get(case, {})
                for path, content in persons.items():
                    computer.write(path, content)
                before = cuts.tree(computer.root / "etc/apt")
                self.assertEqual(computer.run(), 4)
                self.assertEqual(cuts.tree(computer.root / "etc/apt"), before)
                computer.window({"offer": [STARTED]})
                self.convert(computer)
                self.assert_caramos(computer)
                for path, package in FOUR.items():
                    self.assertEqual(computer.owner(path), package, path)
                self.assertEqual(computer.dpkg("--verify", OTA, COMMON).stdout, "")
                log = computer.read("/var/log/dpkg.log") + computer.output()
                self.assertNotIn("Configuration file", log)
                entries = self.entries(computer)
                # Lotus's address ends with the series that the packages of this run were built for.
                lotus = [entry for entry in entries if entry.startswith(LOTUS.removesuffix("noble"))]
                self.assertEqual((entries.count(PPA), len(lotus)), (1, 1), entries)
                aside = computer.root / ASIDE
                for path, content in persons.items():
                    self.assertFalse((computer.root / path.lstrip("/")).exists() and path not in FOUR, path)
                    kept = [found for found in aside.rglob(Path(path).name) if found.is_file()]
                    data = content if isinstance(content, bytes) else content.encode()
                    self.assertEqual([found.read_bytes() for found in kept], [data], path)
                if case == "persons":
                    self.assertTrue((aside / "apt/lotus.list").exists())
                    self.assertFalse((computer.root / PARTS / "lotus.list").exists())

    def test_files_back_when_nothing_was_unpacked(self) -> None:
        """TC-MS-22: the install fails for good before a package of CaramOS is unpacked (apt's own hook refuses): every file
        of the person's is back at its place, byte for byte, and the computer is the Mint that it was."""
        computer = self.computer()
        for path, content in {**OTHER_BYTES, **dict((PERSONS_LOTUS, PERSONS_PPA))}.items():
            computer.write(path, content)
        computer.window({"offer": [STARTED], "result:undone": ["close"]})
        computer.write("/etc/apt/apt.conf.d/98refuse", 'DPkg::Pre-Invoke { "false"; };\n')
        before = computer.end_state()
        self.assertEqual(computer.run(), 4)
        self.assertEqual(computer.result()["code"], "undone")
        self.assertEqual(differences(before, computer.end_state()), [])
        self.assertEqual(computer.states()[CONVERT], "ii")

    def test_other_ppa_untouched(self) -> None:
        computer = self.computer()
        path, text = OTHER_PPA
        computer.write(path, text, 0o600)
        computer.write("/etc/apt/keyrings/someone-else.gpg", b"\x99\x01key")
        before = {name: cuts.tree(computer.root)[name] for name in (path.lstrip("/"), "etc/apt/keyrings/someone-else.gpg")}
        self.convert(computer)
        self.assertEqual({name: cuts.tree(computer.root)[name] for name in before}, before)


class AppsTests(WholeCase):
    def test_apps_stay(self) -> None:
        computer = self.computer()
        self.assertIn(APP, computer.manual())
        self.convert(computer)
        self.assertIn(APP, computer.manual())
        self.assertEqual(computer.states()[APP], "ii")


class AgainTests(WholeCase):
    def test_second_run_refused(self) -> None:
        """TC-CONV-08: the package once more on a CaramOS. Its preinst says so, and nothing changes."""
        computer = self.computer()
        self.convert(computer)
        before, states = computer.end_state(), computer.states()
        done = computer.dpkg("--install", str(ours()[CONVERT]))
        self.assertNotEqual(done.returncode, 0)
        refusal = support.ask(computer.root, "caramos_convert_refusal caramos")
        self.assertTrue(refusal)
        self.assertIn(refusal.splitlines()[0], done.stdout + done.stderr)
        after = computer.end_state()
        self.assertEqual(differences(before, after), [])
        self.assertEqual({name: state for name, state in computer.states().items() if name != CONVERT}, states)
        self.assertNotIn(computer.states().get(CONVERT, ""), ("ii", "iU", "iF", "iH"))

    def once_more(self, computer: Whole) -> None:
        """After a restart, the package once more, and a yes in its window."""
        computer.restart()
        computer.dpkg_ok("--install", str(ours()[CONVERT]))
        computer.trusted()
        computer.forget()
        computer.window({"offer": [STARTED]})

    def caramos_away(self, computer: Whole, how: str) -> None:
        names = sorted(CARAMOS[computer.edition])
        computer.dpkg_ok(how, *names, "caramos-artwork")

    def test_after_a_purge_it_converts_again(self) -> None:
        computer = self.computer()
        self.convert(computer)
        self.caramos_away(computer, "--purge")
        self.once_more(computer)
        self.convert(computer)
        self.assert_caramos(computer)

    def test_after_a_removal_it_converts_again(self) -> None:
        """caramos-ota removed and not purged: its ledger stays, and with it the seed would do nothing. The ledger at the
        end is a seeded one, and the four files are back although their packages had them as configuration files."""
        computer = self.computer()
        self.convert(computer)
        self.caramos_away(computer, "--remove")
        self.assertEqual(computer.states()[OTA], "rc")
        old = computer.read(LEDGER)
        self.assertIsNotNone(old)
        computer.write(f"/{LEDGER}", json.dumps({"applied": ["20261101000000_old"]}))
        self.once_more(computer)
        self.convert(computer)
        self.assert_caramos(computer)
        self.assertNotIn("20261101000000_old", computer.read(LEDGER))
        for path, package in FOUR.items():
            self.assertEqual(computer.owner(path), package, path)


class WayBackTests(WholeCase):
    def test_way_back_after_22_1(self) -> None:
        """Way 3 of the text, line by line: the packages purged, the person's sources back, the lists. Mint's list still
        says zena, and nothing is left of CaramOS's PPA."""
        computer = self.computer(release="22.1")
        computer.write(*PERSONS_LOTUS)
        self.convert(computer)
        text = computer.read(f"/{WAY_BACK}")
        way = text[text.index("3. Đưa cả máy"):text.index("Phần cuối")]
        commands = [line.strip() for line in way.splitlines() if line.startswith("    ")]
        self.assertEqual(commands[0], "sudo apt purge 'caramos-*'")
        self.assertEqual(commands[-2:], ["sudo apt update", "systemctl reboot"])
        for command in commands[:-1]:
            words = shlex.split(command)[1:]
            if words[:2] == ["apt", "purge"]:
                installed = [name for name, state in computer.states().items() if name.startswith("caramos-")]
                done = computer.apt("purge", *installed)
            elif words[:2] == ["apt", "update"]:
                done = computer.apt("update")
            else:
                self.assertEqual(words[0], "mv", command)
                source, target = (str(computer.root / word.lstrip("/")) for word in words[1:])
                os.rename(source, target)
                continue
            self.assertEqual(done.returncode, 0, f"{command}\n{done.stdout}{done.stderr}")
        self.assertEqual(computer.read(PERSONS_LOTUS[0]), PERSONS_LOTUS[1])
        mint_list = computer.read(f"/{PARTS}/official-package-repositories.list")
        self.assertIn(f"{MINT} zena main", mint_list)
        self.assertNotIn("xia", mint_list)
        self.assertNotIn(PPA, self.entries(computer))
        self.assertEqual([name for name in computer.states() if name.startswith("caramos-")], [])


if __name__ == "__main__":
    unittest.main()
