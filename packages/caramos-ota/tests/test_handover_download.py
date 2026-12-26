"""Everything the handover needs is on the disk before the start that installs it (caramos_ota/handover_download.py,
plan 4b Task 2, design 4.5).

handover.check is faked, and every apt and dpkg command. What they answer has the form of the real apt 2.8.4 and dpkg
1.22.6 (tried in a private root on 23/12/2026): apt-get --print-uris names no file that is in its archives folder
already, --download-only leaves a file of the right size as it is, and dpkg --verify ends with 0 whatever it finds. The
.deb files are real ones, made and read with dpkg-deb. Nothing here reads this computer's apt or dpkg database or
reaches a network.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import apt, auto_update, handover, handover_download, own_apps, stopping

RELEASE = "1.7.0.2"
VERSION = "1.7.0.2-0caramos1"
ARTWORK = "0.1"
META = f"caramos-desktop-cinnamon={VERSION}"
ASKED = (META, f"caramos-settings-common={VERSION}", f"caramos-settings-cinnamon={VERSION}",
         f"caramos-branding={VERSION}", f"caramos-artwork={ARTWORK}")
# A dependency that the computer does not have, with an epoch.
EXTRA = "mint-extra"
EXTRA_VERSION = "2:1.4-1"
INSTALLS = {"caramos-artwork": ARTWORK, "caramos-settings-common": VERSION, "caramos-branding": VERSION,
            "caramos-settings-cinnamon": VERSION, "caramos-desktop-cinnamon": VERSION, EXTRA: EXTRA_VERSION}
CHOSEN = handover.Set("cinnamon", ASKED, INSTALLS, False)
CINNAMON = "6.6.4+zena"

APPLET = "/usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js"
SEARCH = "/usr/share/cinnamon/cinnamon-settings/bin/util.py"
ACTION = "/usr/share/nemo/actions/change-background.nemo_action"
REPORT = "/usr/lib/linuxmint/mintreport/app.py"
DOCK, DOCK_VERSION = "/usr/share/xfce4/panel/plugins/docklike.desktop", "0.4.2-1+caramos3"
KNOWN = b"// the calendar as CaramOS 1.5.4 left it\n"

ICONS = "usr/share/icons/Tela-circle"
FIREFOX = f"{ICONS}/scalable/apps/firefox.svg"
CHROME = f"{ICONS}/scalable/apps/google-chrome.svg"
CHROME_LINK = f"{ICONS}/scalable/apps/chrome.svg"
FONT = "usr/share/fonts/truetype/be-vietnam-pro/BeVietnamPro[wght].ttf"
THEME = "usr/share/themes/Cinnamon-Delight/gtk-3.0/gtk.css"
DOC = "usr/share/doc/caramos-artwork/copyright"
PICTURES = {FIREFOX: b"<svg>firefox</svg>\n", CHROME: b"<svg>chrome</svg>\n", FONT: b"font\n", THEME: b"css\n",
            DOC: b"licence\n"}
LINKS = {CHROME_LINK: "google-chrome.svg"}
OLD_THEME = b"css of CaramOS 1.4.0, before the migrations that this computer still lacks\n"
# As long as the package's own icon: only the content tells them apart.
MINE = b"<svg>FIREFOX</svg>\n"

BUSY = "E: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 7603 (aptk)\n" \
       "E: Unable to acquire the dpkg frontend lock (/var/lib/dpkg/lock-frontend), is another process using it?\n"
NO_NETWORK = "E: Failed to fetch https://ppa.launchpadcontent.net/x.deb  Could not resolve " \
             "'ppa.launchpadcontent.net'\nE: Some files failed to download\n"


class Cut(BaseException):
    """The power goes: nothing after it runs."""


def make_deb(folder: Path, name: str, version: str, files: dict[str, bytes] | None = None,
             links: dict[str, str] | None = None) -> None:
    """A real .deb with its md5sums, under the name that apt gives it in its archives folder."""

    with tempfile.TemporaryDirectory(prefix="deb-", dir=folder) as work:
        tree = Path(work)
        (tree / "DEBIAN").mkdir(mode=0o755)
        for path, data in (files or {}).items():
            (tree / path).parent.mkdir(parents=True, exist_ok=True)
            (tree / path).write_bytes(data)
        for path, target in (links or {}).items():
            (tree / path).parent.mkdir(parents=True, exist_ok=True)
            (tree / path).symlink_to(target)
        (tree / "DEBIAN/control").write_text(
            f"Package: {name}\nVersion: {version}\nArchitecture: all\nMaintainer: Nobody <nobody@localhost>\n"
            "Description: test\n", encoding="utf-8")
        (tree / "DEBIAN/md5sums").write_text(
            "".join(f"{hashlib.md5(data).hexdigest()}  {path}\n" for path, data in sorted((files or {}).items())),
            encoding="utf-8")
        tree.chmod(0o755)
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zgzip", "-z1", "-b", str(tree),
                        str(folder / apt.deb_file_name(name, version))], check=True, stdout=subprocess.DEVNULL)


def table(**rows: bytes) -> bytes:
    return ("# a comment\n" + "".join(f"{path}\t{hashlib.sha256(data).hexdigest()}\tiso:1.5.4-cinnamon\n"
                                      for path, data in rows.items())).encode()


def manifest(*lines: tuple[str, str, str]) -> bytes:
    return "".join(f"{group}\t{target}\t{owner}\t.real\t\n" for group, target, owner in lines).encode()


class World:
    """A computer whose check() says go: its files under a private root, the PPA as a folder of real .deb files, apt
    and dpkg faked."""

    def __init__(self, tmp: Path, ppa: Path) -> None:
        self.root = tmp / "root"
        self.ppa = ppa
        self.archives = self.root / "var/cache/apt/archives"
        self.archives.mkdir(parents=True)
        self.state = self.root / "var/lib/caramos-ota/handover.json"
        self.aside = self.root / "var/lib/caramos/set-aside"
        self.answers: list[object] = [CHOSEN]
        self.installs = dict(INSTALLS)
        self.candidates = {**INSTALLS, "cinnamon-common": CINNAMON}
        self.begun = False
        self.full = ""                                 # what handover.nearly_full() says
        # name → (${db:Status-Abbrev}, ${Version})
        self.dpkg = {"cinnamon-common": ("ii ", CINNAMON), "nemo-data": ("ii ", "6.6.3+zena"),
                     "mintreport": ("ii ", "1.6.1")}
        self.verify = ""
        self.verify_exit = 0
        self.offered = {f"cinnamon-common={CINNAMON}"}
        self.owned: dict[str, str] = {}
        self.owners_exit: int | None = None
        self.lists: dict[str, str] = {}                # what a print-uris answer is replaced with, by its size
        self.no_checksum: set[str] = set()             # and those that apt knows no SHA-256 of
        self.fail: dict[str, str] = {}                 # "print-uris", "download" or "reinstall" → apt's stderr
        self.kernel = "6.14.0-37-generic"
        self.autoremove: list[str] = []
        self.needed_by: dict[str, str] = {}            # a kernel package → what goes with it
        self.instead: list[str] = []                   # what comes in when kernels go
        self.remove_exit = 0
        self.commands: list[list[str]] = []
        self.environments: list[dict[str, str]] = []
        self.logged: list[str] = []
        self.step = SimpleNamespace(migration_id="20270105100000_hand_over_to_packages", module_path=self.write(
            "steps/migration.py", f'HANDOVER_RELEASE = "{RELEASE}"\n'.encode()))
        self.write(APPLET, KNOWN)

    def write(self, path: str, data: bytes) -> Path:
        target = self.root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def pictures(self) -> None:
        """The pictures as CaramOS 1.5.4 has them: the package's, owned by nobody."""

        for path, data in PICTURES.items():
            if path != DOC:
                self.write(path, data)
        for path, target in LINKS.items():
            (self.root / path).symlink_to(target)

    # The commands -------------------------------------------------------------------------------------------------

    def command(self, args: list[str], *, capture: bool = False, allow_fail: bool = False,
                env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        args = [str(arg) for arg in args]
        self.commands.append(args)
        self.environments.append(env or {})
        code, out, err = self.answer(args)
        if code and not allow_fail:
            raise subprocess.CalledProcessError(code, args, out, err)
        return subprocess.CompletedProcess(args, code, out, err)

    def answer(self, args: list[str]) -> tuple[int, str, str]:
        named = args[args.index("--") + 1:] if "--" in args else []
        if args[:2] == ["dpkg-query", "-W"]:
            status, version = self.dpkg.get(args[-1], ("", ""))
            return (0, f"{status}|{version}", "") if status else (1, "", "dpkg-query: no packages found\n")
        if args[:2] == ["dpkg-query", "-S"]:
            if self.owners_exit is not None:
                return self.owners_exit, "", "dpkg-query: error: parsing file\n"
            found = "".join(f"{package}: {path}\n" for path, package in self.owned.items())
            return 1, "local diversion from: /usr/share/icons/Tela-circle/x: y\n" + found, "no path found matching\n"
        if args[:2] == ["dpkg", "--verify"]:
            return self.verify_exit, self.verify, ""
        if args[:2] == ["apt-cache", "policy"]:
            return 0, "".join(f"{name}:\n  Installed: (none)\n  Candidate: {self.candidates[name]}\n  Version table:\n"
                              for name in args[2:] if name in self.candidates), ""
        if args[0] != "apt-get":
            raise AssertionError(f"unexpected command {args}")
        if "clean" in args:
            self.apt_cleans_up()
            return 0, "", ""
        if "autoremove" in args:
            assert "-s" in args, args
            return 0, "".join(f"Remv {name} [1.0]\n" for name in self.autoremove), ""
        if "remove" in args:
            gone = named + [self.needed_by[name] for name in named if name in self.needed_by]
            return 0 if "-s" in args else self.remove_exit, "".join(
                [*(f"Remv {name} [1.0]\n" for name in gone),
                 *(f"Inst {name} (2.0 Ubuntu:24.04/noble [amd64])\n" for name in self.instead)]), ""
        return self.install(args, named)

    def install(self, args: list[str], named: list[str]) -> tuple[int, str, str]:
        assert "install" in args, args
        if "--reinstall" in args:
            wanted = dict(spec.split("=", 1) for spec in named if spec in self.offered)
        else:
            wanted = self.installs
        debs = {name: self.ppa / apt.deb_file_name(name, version) for name, version in wanted.items()}
        if "-s" in args:
            return 0, "".join(f"Inst {name} [1.0] ({version} Mint [all])\n" for name, version in wanted.items()), ""
        if "--print-uris" in args:
            if "print-uris" in self.fail:
                return 100, "", self.fail["print-uris"]
            folder = Path(next(arg for arg in args if arg.startswith("Dir::Cache::archives=")).partition("=")[2])
            kind, make = ("SHA256", hashlib.sha256) if "Acquire::ForceHash=SHA256" in args else ("MD5Sum", hashlib.md5)
            lines = []
            for name, deb in debs.items():
                if not (folder / deb.name).exists():
                    size = self.lists.get(name, deb.stat().st_size)
                    checksum = "" if name in self.no_checksum else f"{kind}:{make(deb.read_bytes()).hexdigest()}"
                    lines.append(f"'https://ppa.example/pool/{name}.deb' {deb.name} {size} {checksum}\n")
            return 0, "Reading package lists...\nNeed to get 9 B of archives.\n" + "".join(lines), ""
        assert "--download-only" in args, args
        error = self.fail.get("reinstall" if "--reinstall" in args else "download")
        if error:
            return 100, "", error
        for deb in debs.values():
            have = self.archives / deb.name
            if not have.exists() or have.stat().st_size != deb.stat().st_size:
                have.write_bytes(deb.read_bytes())
        return 0, "Download complete and in download only mode\n", ""

    # The run ------------------------------------------------------------------------------------------------------

    def check(self, step: object, *, manual: bool) -> object:
        """The answers in their order; the last one stays."""

        self.commands.append(["check", str(manual)])
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def call(self, function: object, *args: object, **kwargs: object) -> object:
        here = handover_download
        patches = [
            mock.patch.object(own_apps, "run_command", self.command),
            mock.patch.object(apt, "run_command", self.command),
            mock.patch.object(here, "run_command", self.command),
            mock.patch.object(here.handover, "check", self.check),
            mock.patch.object(here.handover, "begun", lambda: self.begun),
            mock.patch.object(here.handover, "nearly_full", lambda: self.full),
            mock.patch.object(here.os, "uname", lambda: SimpleNamespace(release=self.kernel)),
            mock.patch.object(here, "ROOT", self.root),
            mock.patch.object(here, "ARCHIVES", self.archives),
            mock.patch.object(here, "STATE", self.state),
            mock.patch.object(here, "SET_ASIDE", self.aside),
            mock.patch.object(here, "ARTWORK_SEEN", self.state.with_name("handover-artwork")),
            *(mock.patch.object(module, name, self.logged.append) for module in (here, own_apps)
              for name in ("log_info", "log_warn", "log_error")),
        ]
        for patch in patches:
            patch.start()
        try:
            return function(*args, **kwargs)
        finally:
            for patch in reversed(patches):
                patch.stop()

    def prepare(self, *, manual: bool = False) -> handover_download.Readiness:
        return self.call(handover_download.prepare, self.step, manual=manual)

    def ready(self) -> handover_download.Prepared | None:
        return self.call(handover_download.ready_files, self.step)

    def edited(self) -> None:
        """The calendar in a form that CaramOS does not know."""

        self.write(APPLET, b"edited\n")
        self.verify = f"??5??????   {APPLET}\n"

    def apt_cleans_up(self) -> None:
        for deb in self.archives.glob("*.deb"):
            deb.unlink()

    def zeros(self, name: str, version: str = VERSION) -> Path:
        """What a power cut can leave: a file of the right size without its content."""

        deb = self.archives / apt.deb_file_name(name, version)
        deb.write_bytes(bytes((self.ppa / deb.name).stat().st_size))
        return deb

    def downloads(self) -> list[list[str]]:
        return [args for args in self.commands if "--download-only" in args]

    def real(self, word: str) -> list[list[str]]:
        """The commands with that word that are no simulation."""

        return [args for args in self.commands if word in args and "-s" not in args]

    def log(self) -> str:
        return "\n".join(self.logged)


READY = handover_download.Readiness(True)


class DownloadTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-handover-ppa-")
        cls.addClassCleanup(tmp.cleanup)
        cls.ppa = Path(tmp.name)
        adoption, patches = "usr/share/caramos/adoption", "usr/share/caramos/patches"
        make_deb(cls.ppa, "caramos-settings-common", VERSION, {
            f"{adoption}/known-checksums.tsv": table(**{APPLET: KNOWN, REPORT: b"known\n", SEARCH: b"other\n",
                                                             "/" + THEME: OLD_THEME}),
            f"{patches}/caramos-settings-common/manifest": manifest(("mintreport-look", REPORT, "mintreport"))})
        make_deb(cls.ppa, "caramos-settings-cinnamon", VERSION, {
            f"{patches}/caramos-settings-cinnamon/manifest": manifest(
                ("lunar", APPLET, "cinnamon-common"), ("nemo-menu-spaces", ACTION, "nemo-data"))})
        make_deb(cls.ppa, "caramos-artwork", ARTWORK, PICTURES, LINKS)
        make_deb(cls.ppa, "caramos-settings-xfce", VERSION, {
            f"{patches}/caramos-settings-xfce/manifest": manifest(
                ("docklike-in-panel", DOCK, "xfce4-docklike-plugin"))})
        make_deb(cls.ppa, "cinnamon-common", CINNAMON)
        make_deb(cls.ppa, "xfce4-docklike-plugin", DOCK_VERSION)
        for name in ("caramos-branding", "caramos-desktop-cinnamon"):
            make_deb(cls.ppa, name, VERSION)
        make_deb(cls.ppa, EXTRA, EXTRA_VERSION)

    def world(self) -> World:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-handover-download-")
        self.addCleanup(tmp.cleanup)
        return World(Path(tmp.name), self.ppa)

    def prepared(self) -> World:
        world = self.world()
        self.assertEqual(READY, world.prepare(), world.log())
        world.commands.clear()
        world.logged.clear()
        return world


class PrepareTests(DownloadTestCase):
    def test_download_comes_after_the_questions(self) -> None:
        for wait in (handover.Wait("ppa-disabled", "off"), handover.Wait("rollout", "5%"),
                     handover.Wait("rollout-unreachable"), handover.Wait("not-published", "caramos-branding"),
                     handover.Wait("held", "xfce4-whiskermenu-plugin"), handover.Wait("disk", "/ 740"),
                     handover.Wait("disk", "/boot read-only")):
            world = self.world()
            world.answers = [wait]
            with self.subTest(wait=wait):
                self.assertEqual(handover_download.Readiness(False, wait.reason, wait.detail), world.prepare())
                self.assertFalse([args for args in world.commands
                                  if "--download-only" in args or "--print-uris" in args])
                self.assertFalse(world.state.exists())
                self.assertFalse(world.aside.exists())

        world = self.world()
        world.prepare(manual=True)
        self.assertEqual(["check", "True"], world.commands[0])

    def test_it_never_raises(self) -> None:
        for error in (handover.HandoverError("the edition is MATE"), RuntimeError("a mistake"),
                      OSError(errno.EIO, "I/O error")):
            world = self.world()
            world.answers = [error]
            with self.subTest(error=error):
                answer = world.prepare()
                self.assertFalse(answer.ready)
                self.assertEqual("", answer.reason)
                self.assertIn(str(error), answer.error)
                self.assertIn(str(error), world.log())

        for number in (errno.ENOSPC, errno.EDQUOT):
            world = self.world()
            world.answers = [OSError(number, "No space left on device")]
            with self.subTest(number=number):
                answer = world.prepare()
                self.assertEqual(("disk", ""), (answer.reason, answer.error))
                self.assertRegex(answer.detail, r"^/\S* 50$")

        world.answers = [OSError(errno.ENOSPC, "No space left on device", "/proc/caramos-ota-uris.x")]
        self.assertEqual("/proc 50", world.prepare().detail, "the drive of the file that could not be written")

    def test_download_command(self) -> None:
        world = self.world()
        world.edited()
        with mock.patch.dict(os.environ, {"LC_ALL": "vi_VN.UTF-8", "LANGUAGE": "vi"}):
            self.assertEqual(READY, world.prepare(), world.log())
        first, second = world.downloads()
        self.assertEqual("apt-get", first[0])
        at = first.index("install")
        self.assertEqual(["--download-only", "--yes", "--no-install-recommends"], first[at + 1:at + 4])
        self.assertIn("--no-remove", first)
        self.assertIn("Dpkg::Options::=--force-confold", first)
        self.assertNotIn("--reinstall", first)
        self.assertEqual(list(ASKED), first[first.index("--") + 1:])
        self.assertIn("--reinstall", second)
        self.assertIn("--no-install-recommends", second)
        self.assertEqual([f"cinnamon-common={CINNAMON}"], second[second.index("--") + 1:])
        environment = world.environments[world.commands.index(first) - 1]   # "check" has no environment
        self.assertEqual("C.UTF-8", environment.get("LC_ALL"), "lock_held reads apt's messages")
        self.assertNotIn("LANGUAGE", environment)
        self.assertEqual("noninteractive", environment.get("DEBIAN_FRONTEND"))

        for command in ("download", "print-uris"):
            for error, reason in ((NO_NETWORK, "not-downloaded"), (BUSY, "apt-busy")):
                world = self.world()
                world.fail[command] = error
                with self.subTest(command=command, reason=reason):
                    self.assertEqual(handover_download.Readiness(False, reason), world.prepare())
                    self.assertFalse(world.state.exists())
                    self.assertIn(error.partition("\n")[0], world.log())
                    self.assertEqual(command == "download", bool(world.downloads()))

    def test_a_reinstall_that_cannot_be_fetched_does_not_hold_the_handover(self) -> None:
        # An unknown form stays as it is, with its feature, until the owner's next update: no reason to wait.
        for error, answer, reinstall in ((NO_NETWORK, READY, ()),
                                         (BUSY, handover_download.Readiness(False, "apt-busy"), None)):
            world = self.world()
            world.edited()
            world.fail["reinstall"] = error
            with self.subTest(error=error):
                self.assertEqual(answer, world.prepare())
                found = world.ready()
                self.assertEqual(reinstall, found.reinstall if found else None)

    def test_a_reinstall_that_failed_is_tried_at_the_next_check(self) -> None:
        def failed() -> World:
            world = self.world()
            world.edited()
            world.fail["reinstall"] = NO_NETWORK
            self.assertEqual(READY, world.prepare(), world.log())
            world.commands.clear()
            return world

        world = failed()
        for error in (NO_NETWORK, BUSY):   # the set is there: nothing to wait for
            world.fail["reinstall"] = error
            world.commands.clear()
            with self.subTest(error=error):
                self.assertEqual(READY, world.prepare(), world.log())
                self.assertEqual([True], ["--reinstall" in args for args in world.downloads()], "once in a check")
                self.assertEqual((), world.ready().reinstall)
        del world.fail["reinstall"]
        world.verify = ""   # the packages went in meanwhile: the file is diverted, dpkg --verify is silent about it
        world.commands.clear()
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertEqual([True], ["--reinstall" in args for args in world.downloads()], "not the whole set")
        found = world.ready()
        self.assertEqual((f"cinnamon-common={CINNAMON}",), found.reinstall)
        self.assertEqual(len(INSTALLS) + 1, len(found.files))
        world.commands.clear()
        self.assertEqual(READY, world.prepare())
        self.assertEqual([], [args for args in world.commands if args[0] == "apt-get"], "all of it is there")

        # Mint's update brought the clean file meanwhile, or that version is gone: nothing is left to try.
        for change in (lambda world: world.dpkg.update({"cinnamon-common": ("ii ", "6.6.9+zena")}),
                       lambda world: world.offered.clear()):
            world = failed()
            world.verify = ""
            change(world)
            self.assertEqual(READY, world.prepare(), world.log())
            self.assertEqual([], world.downloads())
            world.commands.clear()
            self.assertEqual(READY, world.prepare(), world.log())
            self.assertEqual([], [args for args in world.commands if args[0] == "apt-get"])

    def test_the_files_come_from_print_uris(self) -> None:
        world = self.world()
        # A file that apt has already: --print-uris does not name it when it looks into the real folder.
        have = apt.deb_file_name("caramos-branding", VERSION)
        (world.archives / have).write_bytes((self.ppa / have).read_bytes())
        self.assertEqual(READY, world.prepare(), world.log())
        expected = {apt.deb_file_name(name, version): (self.ppa / apt.deb_file_name(name, version)).stat().st_size
                    for name, version in INSTALLS.items()}
        self.assertIn("mint-extra_2%3a1.4-1_all.deb", expected)
        self.assertEqual(expected, dict(world.ready().files))
        asked = next(args for args in world.commands if "--print-uris" in args)
        got = world.downloads()[0]
        self.assertEqual(got[got.index("--"):], asked[asked.index("--"):], "the same request")
        self.assertIn("--no-install-recommends", asked)

        world = self.world()
        world.lists["caramos-branding"] = "17"
        self.assertEqual(handover_download.Readiness(False, "not-downloaded"), world.prepare())
        self.assertFalse(world.state.exists())
        self.assertIn(have, world.log())

        world = self.world()
        world.no_checksum.add("caramos-branding")
        answer = world.prepare()
        self.assertEqual((False, ""), (answer.ready, answer.reason))
        self.assertIn("SHA256", answer.error)
        self.assertEqual([], world.downloads())

    def test_a_package_that_apt_does_not_offer_as_a_file(self) -> None:
        world = self.world()
        del world.installs[EXTRA]
        self.assertEqual(handover_download.Readiness(False, "not-downloaded"), world.prepare())
        self.assertIn(EXTRA, world.log())

    def test_the_state_file(self) -> None:
        world = self.prepared()
        state = json.loads(world.state.read_text(encoding="utf-8"))
        self.assertEqual({"schema", "release", "edition", "asked", "reinstall", "files", "without_meta", "at",
                          "sha256", "later", "complete"}, set(state))
        self.assertEqual({name: hashlib.sha256((self.ppa / name).read_bytes()).hexdigest()
                          for name, _size in state["files"]}, state["sha256"])
        self.assertEqual((1, RELEASE, "cinnamon", list(ASKED), [], False),
                         tuple(state[key] for key in ("schema", "release", "edition", "asked", "reinstall",
                                                      "without_meta")))
        self.assertRegex(state["at"], r"^\d{4}-\d\d-\d\dT")
        self.assertEqual(0o644, world.state.stat().st_mode & 0o777)

    def test_apt_cleaned_up_meanwhile(self) -> None:
        # Mint's 90mintsystem: apt deletes downloaded files after 7 days or above 500 MB.
        world = self.prepared()
        gone = "the downloaded packages are gone from apt's folder, downloading again"
        next(iter(world.archives.glob("caramos-artwork_*"))).unlink()
        self.assertIsNone(world.ready())
        self.assertEqual(READY, world.prepare())
        self.assertIn(gone, world.log())
        self.assertEqual(1, len(world.downloads()))
        self.assertIsNotNone(world.ready())
        world = self.world()
        world.prepare()
        self.assertNotIn(gone, world.log(), "there were none")

    def test_a_reinstall_found_before_is_downloaded_again(self) -> None:
        # Once the packages are in, the edited file is diverted and dpkg --verify says nothing about it any more.
        world = self.world()
        world.edited()
        world.prepare()
        world.verify = ""
        world.apt_cleans_up()
        world.fail["download"] = NO_NETWORK
        self.assertEqual("not-downloaded", world.prepare().reason)
        del world.fail["download"]
        self.assertEqual(READY, world.prepare())
        self.assertEqual((f"cinnamon-common={CINNAMON}",), world.ready().reinstall)

    def test_a_cut_while_it_downloads_again(self) -> None:
        # The files are whole here, but nothing has synced them yet: an old state file must not vouch for them.
        world = self.world()
        world.edited()
        world.prepare()
        world.verify = ""
        world.apt_cleans_up()

        def cut(args: list[str], named: list[str]) -> tuple[int, str, str]:
            answer = World.install(world, args, named)
            if "--download-only" in args:
                (world.archives / apt.deb_file_name("cinnamon-common", CINNAMON)).write_bytes(
                    (self.ppa / apt.deb_file_name("cinnamon-common", CINNAMON)).read_bytes())
                raise Cut
            return answer

        world.install = cut
        with self.assertRaises(Cut):
            world.prepare()
        self.assertIsNone(world.ready())
        del world.install
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertEqual((f"cinnamon-common={CINNAMON}",), world.ready().reinstall, "not forgotten")

    def test_the_state_file_comes_last(self) -> None:
        world = self.world()
        world.pictures()
        world.write(FIREFOX, MINE)
        synced: list[Path] = []
        fsync = os.fsync

        def note(number: int) -> None:
            synced.append(Path(os.readlink(f"/proc/self/fd/{number}")))
            fsync(number)

        with mock.patch.object(os, "fsync", note):
            self.assertEqual(READY, world.prepare(), world.log())
        files = [world.archives / name for name, _size in world.ready().files]
        state = synced.index(world.state.with_name(".handover.json.tmp"))
        self.assertEqual(len(INSTALLS), len(files))
        self.assertLess(max(synced.index(file) for file in files), synced.index(world.archives))
        self.assertLess(synced.index(world.archives), state)
        self.assertLess(synced.index(world.aside / ".artwork.tar.xz.tmp"), synced.index(world.aside))
        self.assertLess(synced.index(world.aside), state)

        world = self.world()
        world.pictures()
        world.write(FIREFOX, MINE)
        with mock.patch.object(handover_download, "_pack", side_effect=OSError(errno.ENOSPC, "No space left")):
            self.assertEqual("disk", world.prepare().reason)
        self.assertIsNone(world.ready())
        self.assertEqual(READY, world.prepare(), "the next check")

    def test_already_prepared_does_nothing_again(self) -> None:
        world = self.prepared()
        with mock.patch.object(handover_download, "_changed_artwork", side_effect=AssertionError("a second look")):
            self.assertEqual(READY, world.prepare())
        self.assertEqual([], [args for args in world.commands if args[0] == "apt-get"])
        self.assertFalse([args for args in world.commands if args[:2] == ["dpkg", "--verify"]])

    def test_another_set_is_downloaded(self) -> None:
        plain = ASKED[1:]
        world = self.prepared()
        world.answers = [handover.Set("cinnamon", plain, INSTALLS, True)]
        self.assertEqual(READY, world.prepare())
        self.assertEqual(1, len(world.downloads()))
        found = world.ready()
        self.assertEqual((plain, True), (found.asked, found.without_meta))

        for change in ({"edition": "xfce"}, {"without_meta": True}):
            world = self.prepared()
            state = json.loads(world.state.read_text(encoding="utf-8"))
            world.state.write_text(json.dumps({**state, **change}), encoding="utf-8")
            with self.subTest(change=change):
                self.assertEqual(READY, world.prepare())
                self.assertEqual(("cinnamon", False), (world.ready().edition, world.ready().without_meta))

        # The same request, but the computer lost a package that it had: its file is not there.
        world = self.prepared()
        world.answers = [handover.Set("cinnamon", ASKED, {**INSTALLS, "bulky": "4.2"}, False)]
        self.assertEqual("not-downloaded", world.prepare().reason)
        self.assertEqual(1, len(world.downloads()))

    def test_a_damaged_file_goes(self) -> None:
        # Left by a power cut, before there was a state file. apt takes a file of the right size as it is, and these
        # two are read by nothing before dpkg does it at the start: one check finds them both.
        world = self.world()
        damaged = [world.zeros("caramos-branding"), world.zeros("caramos-desktop-cinnamon")]
        self.assertEqual(handover_download.Readiness(False, "not-downloaded"), world.prepare())
        self.assertFalse(world.state.exists())
        for deb in damaged:
            self.assertFalse(deb.exists())
            self.assertIn(deb.name, world.log())
        self.assertEqual(READY, world.prepare(), world.log())

        world = self.world()
        world.edited()
        deb = world.zeros("cinnamon-common", CINNAMON)
        self.assertEqual(READY, world.prepare(), "only the reinstall is damaged")
        self.assertFalse(deb.exists())
        self.assertEqual(READY, world.prepare())
        self.assertEqual((f"cinnamon-common={CINNAMON}",), world.ready().reinstall)

    def test_a_file_that_cannot_be_read_goes_too(self) -> None:
        world = self.world()
        bad = apt.deb_file_name("caramos-branding", VERSION)
        digest = hashlib.file_digest

        def read(handle: object, kind: str) -> object:
            if handle.name.endswith(bad):
                raise OSError(errno.EIO, "Input/output error")
            return digest(handle, kind)

        with mock.patch.object(hashlib, "file_digest", read):
            self.assertEqual(handover_download.Readiness(False, "not-downloaded"), world.prepare())
        self.assertFalse((world.archives / bad).exists())

    def with_dpkg_deb(self, world: World, script: str) -> object:
        """dpkg-deb as it is with a file that went bad after it was compared."""

        tool = world.write("tools/dpkg-deb", f"#!/bin/sh\n{script}\n".encode())
        tool.chmod(0o755)
        return mock.patch.dict(os.environ, {"PATH": f"{tool.parent}:{os.environ['PATH']}"})

    def test_data_that_ends_in_the_middle_of_a_file(self) -> None:
        world = self.world()
        with tempfile.TemporaryDirectory(prefix="caramos-handover-ppa-") as folder:
            world.ppa = Path(folder)
            for deb in self.ppa.glob("*.deb"):
                (world.ppa / deb.name).symlink_to(deb)
            (world.ppa / apt.deb_file_name("caramos-settings-common", VERSION)).unlink()
            make_deb(world.ppa, "caramos-settings-common", VERSION, {handover_download.CHECKSUMS: b"#\n" * 50000})
            with self.with_dpkg_deb(world, '/usr/bin/dpkg-deb "$@" | head -c 60000'):
                self.assertEqual(handover_download.Readiness(False, "not-downloaded"), world.prepare(), world.log())
            self.assertFalse((world.archives / apt.deb_file_name("caramos-settings-common", VERSION)).exists())
            self.assertEqual(READY, world.prepare(), world.log())

    def test_dpkg_deb_that_fails_at_the_end(self) -> None:
        world = self.world()
        world.pictures()
        with self.with_dpkg_deb(world, '/usr/bin/dpkg-deb "$@"; exit 2'):
            self.assertEqual(handover_download.Readiness(False, "not-downloaded"), world.prepare())
        self.assertFalse((world.archives / apt.deb_file_name("caramos-artwork", ARTWORK)).exists())


class ReadyFilesTests(DownloadTestCase):
    def test_ready_files(self) -> None:
        world = self.prepared()
        found = world.ready()
        self.assertEqual((RELEASE, "cinnamon", ASKED, (), False),
                         (found.release, found.edition, found.asked, found.reinstall, found.without_meta))
        self.assertEqual({"apt-cache"}, {args[0] for args in world.commands}, "no network and no lock")

        deb = apt.deb_file_name("caramos-artwork", ARTWORK)

        def shorter(world: World) -> None:
            (world.archives / deb).write_bytes((world.archives / deb).read_bytes()[:-1])

        def linked(world: World) -> None:
            (world.archives / deb).rename(world.root / "elsewhere")
            (world.archives / deb).symlink_to(world.root / "elsewhere")

        def edit(**changes: object):
            def change(world: World) -> None:
                state = json.loads(world.state.read_text(encoding="utf-8"))
                state.update(changes)
                world.state.write_text(json.dumps(state), encoding="utf-8")
            return change

        for name, damage in {
            "one deleted": lambda world: (world.archives / deb).unlink(),
            "one shorter": shorter,
            "a link": linked,
            "no state file": lambda world: world.state.unlink(),
            "a broken state file": lambda world: world.state.write_text('{"schema": 1, "rel', encoding="utf-8"),
            "not an object": lambda world: world.state.write_text("[]", encoding="utf-8"),
            "another schema": edit(schema=2),
            "an older release": edit(release="1.7.0.1"),
            "no list of files": edit(files="x"),
            "a file without its size": edit(files=[[deb]]),
            "a file outside apt's folder": edit(files=[["../../../../etc/passwd", 1]]),
            "asked is no list of name=version": edit(asked=["--allow-downgrades"]),
            "nothing asked": edit(asked=[]),
            "no list of checksums": edit(sha256=[]),
            "a file without its checksum": edit(sha256={}),
            "a cut download": edit(complete=False),
            "later is no list of name=version": edit(later=["--allow-downgrades"]),
            "an unknown edition": edit(edition="mate"),
            "a newer candidate of what is asked": lambda world: world.candidates.update(
                {"caramos-desktop-cinnamon": "1.7.0.3-0caramos1"}),
            "a newer candidate of what comes along": lambda world: world.candidates.update(
                {"caramos-artwork": "0.2"}),
            "a newer candidate with an epoch": lambda world: world.candidates.update({EXTRA: "3:0.1"}),
            "the source is gone": lambda world: world.candidates.clear(),
            "a step that cannot be read": lambda world: world.step.module_path.unlink(),
        }.items():
            world = self.prepared()
            damage(world)
            with self.subTest(name):
                self.assertIsNone(world.ready())

    def test_a_file_that_went_bad(self) -> None:
        # A worn disk, or a cut: apt would take it at the start, and dpkg would stop half-way through the packages.
        world = self.prepared()
        deb = world.zeros("caramos-branding")
        self.assertIsNone(world.ready())
        self.assertFalse(deb.exists())
        self.assertIn(deb.name, world.log())
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertIsNotNone(world.ready())

        world = self.prepared()
        world.zeros("caramos-branding")
        self.assertEqual(READY, world.prepare(), "one check finds it and downloads it again")
        self.assertIsNotNone(world.ready())

    def test_a_reinstall_whose_owner_was_updated_is_left_out(self) -> None:
        world = self.world()
        world.edited()
        world.prepare()
        deb = apt.deb_file_name("cinnamon-common", CINNAMON)
        found = world.ready()
        self.assertEqual((f"cinnamon-common={CINNAMON}",), found.reinstall)
        self.assertIn(deb, dict(found.files))

        world.dpkg["cinnamon-common"] = ("ii ", "6.6.9+zena")
        (world.archives / deb).unlink()
        found = world.ready()
        self.assertIsNotNone(found, "Mint's update brought the clean file")
        self.assertEqual((), found.reinstall)
        self.assertNotIn(deb, dict(found.files))

    def test_the_file_of_a_reinstall_that_was_cut_is_fetched_again(self) -> None:
        """The start that installed was cut in the middle of cinnamon-common, and its file is gone (Task 11). A check
        under an open desktop only prepares: without the file no start could finish that package."""

        for status in ("iHR", "iU ", "iF "):
            for verify in ("", None):       # its files are clean by now, or the edited one is still there
                with self.subTest(status=status, verify=verify):
                    world = self.world()
                    world.edited()
                    world.prepare()
                    world.begun = True
                    world.dpkg["cinnamon-common"] = (status, CINNAMON)
                    world.verify = world.verify if verify is None else verify
                    deb = world.archives / apt.deb_file_name("cinnamon-common", CINNAMON)
                    self.assertEqual((f"cinnamon-common={CINNAMON}",), world.ready().reinstall)
                    deb.unlink()
                    self.assertIsNone(world.ready())
                    self.assertEqual(READY, world.prepare(), world.log())
                    self.assertTrue(deb.exists())
                    self.assertEqual((f"cinnamon-common={CINNAMON}",), world.ready().reinstall)

    def test_forget(self) -> None:
        world = self.prepared()
        other = world.archives / "gimp_2.10_amd64.deb"
        other.write_bytes(b"x")
        world.call(handover_download.forget)
        self.assertEqual([other], sorted(world.archives.glob("*.deb")))
        self.assertEqual([], sorted(world.state.parent.iterdir()))
        world.call(handover_download.forget)

        world = self.prepared()
        victim = world.write("etc/important", b"x")
        state = json.loads(world.state.read_text(encoding="utf-8"))
        state["files"].append(["../../../../etc/important", 1])
        world.state.write_text(json.dumps(state), encoding="utf-8")
        world.call(handover_download.forget)
        self.assertTrue(victim.exists())
        self.assertFalse(world.state.exists())

        world = self.prepared()
        with mock.patch.object(Path, "unlink", side_effect=OSError(errno.EROFS, "Read-only file system")):
            world.call(handover_download.forget)
        self.assertIn("Read-only", world.log())


class RoomTests(DownloadTestCase):
    KERNEL = "linux-image-6.14.0-29-generic"
    SHORT = handover.Wait("disk", "/ 740")

    def test_make_room_removes_kernels_only(self) -> None:
        world = self.world()
        world.autoremove = [self.KERNEL, "gimp"]
        world.call(handover_download.make_room)
        self.assertEqual(["apt-get", "clean"], [world.commands[0][0], world.commands[0][-1]])
        command = world.real("remove")
        self.assertEqual(1, len(command))
        self.assertEqual([self.KERNEL], command[0][command[0].index("--") + 1:])
        self.assertIn("--yes", command[0])
        self.assertIn("APT::Get::AutomaticRemove=false", command[0])
        self.assertIn("DPkg::Lock::Timeout=0", command[0], "what another program installed meanwhile was not simulated")

        world = self.world()
        world.autoremove = [self.KERNEL, "gimp"]
        world.needed_by = {self.KERNEL: "virtualbox"}
        world.call(handover_download.make_room)
        self.assertEqual([], world.real("remove"), "it would take something else along")
        self.assertIn("virtualbox", world.log())

        parts = ["linux-headers-6.14.0-29-generic", "linux-hwe-6.14-headers-6.14.0-29", self.KERNEL,
                 "linux-modules-6.14.0-29-generic", "linux-modules-nvidia-580-6.14.0-29-generic"]
        world = self.world()
        world.autoremove = [*parts, "linux-image-6.14.0-37-generic", "linux-hwe-6.14-headers-6.14.0-37",
                            "linux-generic-hwe-24.04", "linux-firmware", "linux-base", "gimp"]
        world.call(handover_download.make_room)
        command = world.real("remove")[0]
        self.assertEqual(parts, command[command.index("--") + 1:], "never the running kernel, never a metapackage")

        world = self.world()
        world.autoremove = [self.KERNEL, "linux-image-6.11.0-29-generic"]
        with mock.patch("caramos_ota.old_kernel.kept", return_value="6.14.0-29-generic"):
            world.call(handover_download.make_room)
        command = world.real("remove")[0]
        self.assertEqual(["linux-image-6.11.0-29-generic"], command[command.index("--") + 1:],
                         "never the kernel that is kept for a driver")

        world = self.world()
        world.autoremove = ["linux-image-6.14.0-37-generic", "gimp"]
        world.call(handover_download.make_room)
        self.assertEqual([], [args for args in world.commands if "remove" in args])

    def test_the_kernel_kept_for_a_driver_stays(self) -> None:
        """A freed computer (old_kernel) whose person starts the newest kernel once: autoremove names the kernel that the
        boot menu starts. Without it GRUB starts the newest one, in which the driver does not work."""

        from caramos_ota import old_kernel

        kept = ["linux-headers-6.14.0-29-generic", "linux-hwe-6.14-headers-6.14.0-29", self.KERNEL]
        world = self.world()
        world.autoremove = [*kept, "linux-image-6.11.0-26-generic"]
        with mock.patch.object(old_kernel, "kept", return_value="6.14.0-29-generic"):
            world.call(handover_download.make_room)
        command = world.real("remove")[0]
        self.assertEqual(["linux-image-6.11.0-26-generic"], command[command.index("--") + 1:])

        world = self.world()
        world.autoremove = [self.KERNEL]
        with mock.patch.object(old_kernel, "kept", side_effect=ValueError("broken")):
            world.call(handover_download.make_room)
        self.assertEqual(1, len(world.real("remove")), "a broken module changes nothing")

    def test_kernels_only_when_clean_was_not_enough(self) -> None:
        world = self.world()
        world.autoremove = [self.KERNEL]
        world.answers = [self.SHORT, CHOSEN]
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertEqual(1, len(world.real("clean")))
        self.assertEqual([], world.real("remove"))

        world = self.world()
        world.autoremove = [self.KERNEL]
        world.answers = [self.SHORT, self.SHORT, CHOSEN]
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertEqual(1, len(world.real("remove")))

        world = self.world()
        world.autoremove = [self.KERNEL]
        world.answers = [self.SHORT, self.SHORT, handover.Wait("disk", "/ 12")]
        self.assertEqual(handover_download.Readiness(False, "disk", "/ 12"), world.prepare(), "what is still missing")
        self.assertEqual(1, len(world.real("clean")), "once")

        world = self.world()
        world.answers = [handover.Wait("disk", "/boot read-only")]
        world.prepare()
        self.assertEqual([["check", "False"]], world.commands, "nothing can be deleted there")

    def test_a_drive_so_full_that_apt_says_nothing(self) -> None:
        """Up to 24/12 it was told as an error, or as other packages being half installed: nobody heard of the drive."""

        error = handover.HandoverError("apt cannot install caramos-branding=1: E: Write error")
        world = self.world()
        world.full, world.answers = "/ 1536", [error]
        self.assertEqual(handover_download.Readiness(False, "disk", "/ 1536"), world.prepare(), world.log())
        self.assertEqual(1, len(world.real("clean")), "room is made there too")

        world = self.world()
        world.full, world.answers = "/ 1536", [error, CHOSEN]
        self.assertEqual(READY, world.prepare(), "apt's packages were what filled it")

        world = self.world()
        world.full, world.answers = "/ 1536", [error, self.SHORT]
        self.assertEqual(handover_download.Readiness(False, "disk", "/ 740"), world.prepare(), "the exact number")

    def test_a_handover_that_has_begun_keeps_its_files(self) -> None:
        # The next start is to finish from them, whatever the room says; freeing them frees nothing for long.
        world = self.prepared()
        world.begun = True
        world.autoremove = [self.KERNEL]
        world.answers = [self.SHORT]
        self.assertEqual(handover_download.Readiness(False, "disk", "/ 740"), world.prepare())
        self.assertEqual([], world.real("clean"))
        self.assertEqual(1, len(world.real("remove")), "the old kernels may go")
        self.assertIsNotNone(world.ready())

    def test_kernels_that_went_although_apt_failed(self) -> None:
        # apt ends with 100 when a package that has nothing to do with them cannot be configured.
        world = self.world()
        world.autoremove, world.remove_exit = [self.KERNEL], 100
        world.answers = [self.SHORT, self.SHORT, CHOSEN]
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertIn("exit code 100", world.log())

    def test_nothing_comes_in_for_a_kernel(self) -> None:
        world = self.world()
        world.autoremove, world.instead = [self.KERNEL], ["linux-image-unsigned-6.14.0-29-generic"]
        world.call(handover_download.make_room)
        self.assertEqual([], world.real("remove"))
        self.assertIn("linux-image-unsigned", world.log())

    def test_a_shutdown_does_not_cut_the_removal(self) -> None:
        # The unit has KillMode=mixed: SIGTERM goes to caramos-ota alone, and what is left when it ends is killed. So
        # apt-get must have ended first. The real prepare() and run_command(), with a stand-in for apt-get.
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-r", str(folder)], check=False))
        (folder / "bin").mkdir()
        apt_get = folder / "bin/apt-get"
        apt_get.write_text(f"""#!/bin/sh
case " $* " in
*" -s "*) echo "Remv linux-image-1.0.0-1-generic [1.0]" ;;
*" remove "*) : > "{folder}/begun"
    until [ -e "{folder}/asked" ]; do sleep 0.02; done
    sleep 1; : > "{folder}/ended" ;;
esac
""", encoding="utf-8")
        apt_get.chmod(0o755)
        (folder / "migration.py").write_text(f'HANDOVER_RELEASE = "{RELEASE}"\n', encoding="utf-8")
        program = """if True:
            import sys
            from types import SimpleNamespace
            from caramos_ota import handover, handover_download
            handover.check = lambda step, *, manual: handover.Wait("disk", "/ 740")
            handover.begun = lambda: False
            handover_download.prepare(SimpleNamespace(migration_id="x_hand_over_to_packages", module_path=sys.argv[1]))
            """
        child = subprocess.Popen([sys.executable, "-c", program, str(folder / "migration.py")],
                                 env={**os.environ, "PATH": f"{folder / 'bin'}:{os.environ['PATH']}",
                                      "PYTHONPATH": os.pathsep.join(path for path in sys.path if path)},
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.addCleanup(child.stderr.close)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        limit = time.monotonic() + 60
        while not (folder / "begun").exists():
            self.assertIsNone(child.poll(), "it ended before the removal")
            self.assertLess(time.monotonic(), limit)
            time.sleep(0.01)
        child.send_signal(signal.SIGTERM)
        (folder / "asked").touch()      # the removal is still at work when the signal comes, and a second longer
        # Not communicate(): the stand-in would hold the pipe open and hide who ended first.
        child.wait(timeout=60)
        self.assertTrue((folder / "ended").exists(), "caramos-ota ended in the middle of the removal")
        self.assertEqual(stopping.EXIT_STOPPED, child.returncode, child.stderr.read())


class FormsTests(DownloadTestCase):
    def forms(self, world: World) -> tuple[str, ...]:
        self.assertEqual(READY, world.prepare(), world.log())
        return world.ready().reinstall

    def test_unknown_patched_forms(self) -> None:
        world = self.world()
        world.verify = f"??5??????   {APPLET}\n"
        self.assertEqual((), self.forms(world), "a content CaramOS once wrote")
        asked = next(args for args in world.commands if args[:2] == ["dpkg", "--verify"])
        self.assertEqual({"cinnamon-common", "nemo-data", "mintreport"}, set(asked[2:]))

        world.write(APPLET, b"edited\n")
        world.state.unlink()
        self.assertEqual((f"cinnamon-common={CINNAMON}",), self.forms(world))
        self.assertIn(APPLET, world.log())

        world = self.world()
        world.edited()
        world.offered = set()
        self.assertEqual((), self.forms(world), "that version is not offered any more")
        self.assertIn(f"cinnamon-common {CINNAMON}", world.log())
        self.assertEqual(1, len(world.downloads()))

        world = self.world()
        world.write(SEARCH, b"edited\n")
        world.verify = f"??5??????   {SEARCH}\n??5?????? c /etc/xdg/x.conf\n"
        self.assertEqual((), self.forms(world), "a file the package does not patch")

    def test_the_other_edition(self) -> None:
        world = self.world()
        del world.installs["caramos-settings-cinnamon"]
        world.installs["caramos-settings-xfce"] = VERSION
        world.answers = [handover.Set("xfce", ("caramos-desktop-xfce=" + VERSION,), dict(world.installs), False)]
        world.candidates["caramos-desktop-xfce"] = world.candidates["caramos-settings-xfce"] = VERSION
        world.dpkg["xfce4-docklike-plugin"] = ("ii ", DOCK_VERSION)
        world.offered = {f"xfce4-docklike-plugin={DOCK_VERSION}"}
        world.write(DOCK, b"edited\n")
        world.write(APPLET, b"edited\n")
        world.verify = f"??5??????   {DOCK}\n??5??????   {APPLET}\n"
        self.assertEqual((f"xfce4-docklike-plugin={DOCK_VERSION}",), self.forms(world),
                         "the Cinnamon that is on this computer too is patched by no package of the Xfce edition")

        # The set brings a newer version of it along: that one is clean.
        world = self.world()
        world.installs["cinnamon-common"] = CINNAMON
        world.answers = [handover.Set("cinnamon", ASKED, dict(world.installs), False)]
        world.edited()
        self.assertEqual((), self.forms(world))

    def test_what_does_not_count_as_a_form(self) -> None:
        world = self.world()
        world.verify = f"missing     {APPLET}\n???????T?   {APPLET}\n"
        (world.root / APPLET[1:]).unlink()
        self.assertEqual((), self.forms(world), "deleted, or only its time differs")

        world = self.world()
        (world.root / APPLET[1:]).unlink()
        (world.root / APPLET[1:]).symlink_to("/home/an/applet.js")
        world.verify = f"??5??????   {APPLET}\n"
        self.assertEqual((), self.forms(world), "somebody's link is used as it is")

    def test_packages_that_are_not_there(self) -> None:
        world = self.world()
        world.dpkg = {"mintreport": ("ii ", "1.6.1"), "nemo-data": ("rc ", "6.6.3+zena")}
        self.assertEqual((), self.forms(world))
        asked = next(args for args in world.commands if args[:2] == ["dpkg", "--verify"])
        self.assertEqual(["mintreport"], asked[2:])

        world = self.world()
        world.dpkg = {}
        self.assertEqual((), self.forms(world))
        self.assertFalse([args for args in world.commands if args[:2] == ["dpkg", "--verify"]])

    def test_dpkg_cannot_tell(self) -> None:
        world = self.world()
        world.write(APPLET, b"edited\n")
        world.verify, world.verify_exit = f"??5??????   {APPLET}\n", 2
        self.assertEqual((), self.forms(world))
        self.assertIn("dpkg --verify", world.log())

    def test_the_tables_of_an_installed_package(self) -> None:
        # The settings packages are in already (cut before the metapackage): apt downloads them no more.
        world = self.world()
        for name in ("caramos-settings-common", "caramos-settings-cinnamon"):
            del world.installs[name]
            subprocess.run(["dpkg-deb", "-x", str(self.ppa / apt.deb_file_name(name, VERSION)), str(world.root)],
                           check=True)
        world.answers = [handover.Set("cinnamon", ASKED, dict(world.installs), False)]
        world.edited()
        self.assertEqual((f"cinnamon-common={CINNAMON}",), self.forms(world))


class ArtworkTests(DownloadTestCase):
    def kept(self, world: World) -> dict[str, bytes | str]:
        archive = world.aside / "artwork.tar.xz"
        self.assertEqual(0o600, archive.stat().st_mode & 0o777)
        self.assertEqual(0o700, world.aside.stat().st_mode & 0o777)
        with tarfile.open(archive, "r:xz") as tar:
            return {item.name: item.linkname if item.issym() else tar.extractfile(item).read() for item in tar}

    def test_edited_artwork_is_kept(self) -> None:
        world = self.world()
        world.pictures()
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertFalse(world.aside.exists(), "no difference")

        world = self.world()
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertFalse(world.aside.exists(), "none of the pictures is there")

        world = self.world()
        world.pictures()
        world.write(FIREFOX, MINE)
        world.write(THEME, b"my css\n")
        world.write(FONT, b"my font\n")
        world.write(f"{ICONS}/scalable/apps/my-app.svg", b"dpkg leaves this one alone\n")
        world.write(DOC, b"no picture\n")
        world.owned = {"/" + THEME: "somebodys-theme, another"}
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertEqual({FIREFOX: MINE, FONT: b"my font\n"}, self.kept(world))
        self.assertEqual(MINE, (world.root / FIREFOX).read_bytes(), "it stays in use")
        self.assertFalse((world.aside / "artwork.txt").exists())

    def test_what_1x_wrote_is_nobodys_work(self) -> None:
        # A computer of 1.4.0 straight to 1.7.0.2: the download looks before the migrations that it still lacks run.
        world = self.world()
        world.pictures()
        world.write(THEME, OLD_THEME)
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertFalse(world.aside.exists())

        world = self.world()
        world.pictures()
        world.write(THEME, OLD_THEME + b"my line\n")
        world.write(FONT, OLD_THEME)
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertEqual({THEME: OLD_THEME + b"my line\n", FONT: OLD_THEME}, self.kept(world))

    def test_links_count_too(self) -> None:
        # More than half of Tela's names are links: an icon put in the place of one would be lost as well.
        world = self.world()
        world.pictures()
        (world.root / CHROME_LINK).unlink()
        world.write(CHROME_LINK, MINE)
        (world.root / FIREFOX).unlink()
        (world.root / FIREFOX).symlink_to("google-chrome.svg")
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertEqual({CHROME_LINK: MINE, FIREFOX: "google-chrome.svg"}, self.kept(world))

        world = self.world()
        world.pictures()
        (world.root / CHROME_LINK).unlink()
        (world.root / CHROME_LINK).symlink_to("firefox.svg")
        world.write(FIREFOX, MINE)
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertEqual({CHROME_LINK: "firefox.svg", FIREFOX: MINE}, self.kept(world))

        world = self.world()
        world.pictures()
        (world.root / CHROME_LINK).unlink()
        (world.root / CHROME_LINK).mkdir()
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertFalse(world.aside.exists(), "dpkg leaves a folder where it is")

    def test_the_same_link_in_other_words(self) -> None:
        # 1.x took Tela as its install script wrote it ("./x.svg") and gave Lotus's icons whole paths; debhelper wrote
        # both the short way into caramos-artwork: 100 links of every computer in use that nobody has changed.
        folder = os.path.dirname(CHROME_LINK)
        for link in (f"./{os.path.basename(CHROME)}", f"/{CHROME}", f"/{folder}/../{os.path.basename(folder)}/"
                     f"{os.path.basename(CHROME)}"):
            with self.subTest(link=link):
                world = self.world()
                world.pictures()
                (world.root / CHROME_LINK).unlink()
                (world.root / CHROME_LINK).symlink_to(link)
                self.assertEqual(READY, world.prepare(), world.log())
                self.assertFalse(world.aside.exists(), "it leads to the same picture")

    def test_a_style_sheet_that_lacks_a_part_of_ours(self) -> None:
        # Migrations of 1.x wrote parts into the theme, each between two marks of its own; the one for Cinnamon's panel
        # is not on Xfce computers. A sheet that differs in that alone is CaramOS's own.
        def part(number: int, rules: str) -> str:
            name = f"CARAMOS_2026112010{number:04}_PART_{number}"
            return f"/* {name}_START */\n{rules}\n/* {name}_END */\n"

        shipped = f"css\n{part(1, 'a {}')}\n{part(2, 'b {}')}"
        cases = [(f"css\n{part(2, 'b {}')}", False), ("css\n", False), (f"css\n{part(2, 'mine {}')}", True),
                 (f"css, mine\n{part(2, 'b {}')}", True), (f"css\n{part(3, 'c {}')}", True)]
        self.style_sheets(shipped, cases)

    def test_a_style_sheet_that_lacks_a_file_of_ours(self) -> None:
        # The GTK theme takes in two files of caramos-ota, each with a line that says so. The one for Xfce's panel is not
        # on a computer that was installed with Cinnamon.
        def taken(name: str, what: str) -> str:
            return f'/* CaramOS{what} (caramos-ota). */\n@import url("file:///usr/share/caramos-ota/{name}.css");\n'

        xfce, both = taken("xfce/panel-islands", " Xfce: the panel islands"), taken("gtk/round-menus", ": round menus, on both")
        cases = [(f"css\n\n{both}", False), ("css\n", False), (f"css\n{xfce}", False), (f"css {{}}\n\n{both}", True),
                 (f"css\n\n{both}@import url(\"mine.css\");\n", True)]
        self.style_sheets(f"css\n\n{xfce}\n{both}", cases)

    def style_sheets(self, shipped: str, cases: list[tuple[str, bool]]) -> None:
        with tempfile.TemporaryDirectory() as folder:
            deb = Path(folder) / apt.deb_file_name("caramos-artwork", ARTWORK)
            make_deb(Path(folder), "caramos-artwork", ARTWORK, {**PICTURES, THEME: shipped.encode()}, LINKS)
            for on_disk, mine in cases:
                with self.subTest(on_disk=on_disk):
                    world = self.world()
                    world.pictures()
                    world.write(THEME, on_disk.encode())
                    self.assertEqual([THEME] if mine else [], world.call(handover_download._changed_artwork, deb))

    def test_two_names_of_one_file(self) -> None:
        world = self.world()
        world.pictures()
        world.write(FIREFOX, MINE)
        (world.root / CHROME).unlink()
        os.link(world.root / FIREFOX, world.root / CHROME)
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertEqual({CHROME: MINE, FIREFOX: MINE}, self.kept(world))

    def test_once_for_each_version(self) -> None:
        world = self.world()
        world.pictures()
        world.write(FIREFOX, MINE)
        world.prepare()
        # The packages went in half-way: the pictures are the package's now, and apt's files are gone.
        world.write(FIREFOX, PICTURES[FIREFOX])
        world.write(THEME, b"half a file")
        world.apt_cleans_up()
        self.assertEqual(READY, world.prepare())
        self.assertEqual({FIREFOX: MINE}, self.kept(world), "the first one stays")

        # Another version, while the handover has begun: what is on the disk is no longer the person's.
        seen = world.state.with_name("handover-artwork")
        seen.write_text("0.0\n", encoding="utf-8")
        world.begun = True
        world.state.unlink()
        self.assertEqual(READY, world.prepare())
        self.assertEqual({FIREFOX: MINE}, self.kept(world))

        world.begun = False
        world.state.unlink()
        self.assertEqual(READY, world.prepare())
        self.assertEqual({THEME: b"half a file"}, self.kept(world), "a new version, not begun: it looks again")

    def test_too_much_for_an_archive(self) -> None:
        world = self.world()
        world.pictures()
        for size in (1500, 3000):   # both together, or each alone
            world.write(FIREFOX, os.urandom(size))
            world.write(FONT, os.urandom(size))
            world.state.with_name("handover-artwork").unlink(missing_ok=True)
            world.state.unlink(missing_ok=True)
            with self.subTest(size=size), mock.patch.object(handover_download, "ARTWORK_LIMIT", 2000):
                self.assertEqual(READY, world.prepare(), world.log())
                self.assertEqual(["artwork.txt"], sorted(path.name for path in world.aside.iterdir()))
                self.assertEqual(sorted(["/" + FIREFOX, "/" + FONT]),
                                 (world.aside / "artwork.txt").read_text(encoding="utf-8").splitlines())

    def test_dpkg_cannot_say_who_owns_them(self) -> None:
        world = self.world()
        world.pictures()
        world.write(FIREFOX, MINE)
        world.owned, world.owners_exit = {"/" + FIREFOX: "x"}, 2
        self.assertEqual(READY, world.prepare(), world.log())
        self.assertEqual({FIREFOX: MINE}, self.kept(world), "rather one too many")

    def test_a_picture_that_cannot_be_read(self) -> None:
        world = self.world()
        world.pictures()
        world.write(FIREFOX, MINE)
        world.write(CHROME, b"<svg>on a bad sector</svg>\n")
        read = Path.read_bytes

        def bad(path: Path) -> bytes:
            if path.name == "google-chrome.svg":
                raise OSError(errno.EIO, "Input/output error")
            return read(path)

        with mock.patch.object(Path, "read_bytes", bad):
            self.assertEqual(READY, world.prepare(), world.log())
        self.assertEqual({FIREFOX: MINE}, self.kept(world))
        self.assertIn(CHROME, world.log())


class ModuleTests(unittest.TestCase):
    def test_the_codes_and_the_paths(self) -> None:
        self.assertIn(auto_update.NOT_DOWNLOADED, auto_update.REASONS)
        self.assertEqual(Path("/var/lib/caramos-ota/handover.json"), handover_download.STATE)
        self.assertEqual(Path("/var/lib/caramos/set-aside"), handover_download.SET_ASIDE)
        self.assertEqual(auto_update.APT_ARCHIVES, handover_download.ARCHIVES)
        self.assertEqual(50 * 1024 * 1024, handover_download.ARTWORK_LIMIT)

    def test_nothing_loads_it_at_the_start(self) -> None:
        # A mistake in it must not stop the self-update that brings its fix.
        folder = Path(handover_download.__file__).parent
        users = [path.name for path in folder.glob("*.py")
                 if re.search(r"^(from|import) .*\bhandover_download\b", path.read_text(encoding="utf-8"), re.M)]
        self.assertEqual([], users)


if __name__ == "__main__":
    unittest.main()
