"""The private view of apt, against small repositories and a computer in a folder (aptrepo.py): what it reads, what it
leaves alone, what it says of the person's own sources (design 4.6; TC-CONV-06, 09, 15)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import logging
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

from aptrepo import FOREIGN, LOTUS, MINT, OFFICIAL, PACKAGE_DIR, PPA, UBUNTU, Machine, signing_key
from harness import PATH, require_tools

from caramos_convert import view as view_module
from caramos_convert.view import CARAMOS, CONFIG, OWN, Aside, Simulation, View, ViewError, whose

META = "caramos-desktop-cinnamon"
WHOLE = [META, "vlc"]
# With WHOLE on a Mint that has Cinnamon.
COMES = {META, "vlc", "caramos-ota", "caramos-settings-common", "caramos-settings-cinnamon", "caramos-branding",
         "dconf-cli", "fcitx5", "fcitx5-lotus"}
PPA_LINE = f"deb [arch=amd64 signed-by=/etc/apt/keyrings/old.gpg] {PPA} noble main\n"
LOTUS_LINE = f"deb [signed-by=/etc/apt/keyrings/old.gpg] {LOTUS} noble main\n"
FOREIGN_LINE = f"deb [trusted=yes] {FOREIGN} stable main\n"
PARTS = Path("/etc/apt/sources.list.d")


def nothing(done: int, total: int) -> None:
    """A progress bar that nobody looks at."""


class ViewCase(unittest.TestCase):
    # Whether the repositories of CaramOS and Lotus are signed, as the real ones are.
    signed = False

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-view-")
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.machine = Machine(self.tmp).with_caramos(signed=self.signed)

    def view(self) -> View:
        """A view that has read its sources."""
        view = self.machine.view()
        view.prepare(release="22.3")
        result = view.update()
        self.assertEqual((result.failed, result.offline), ([], False))
        return view

    def view_text(self, view: View) -> str:
        return "\n".join(path.read_text(encoding="utf-8") for path in sorted(view.sources.iterdir()))


class ComputerStaysTests(ViewCase):
    def test_prepare_changes_nothing(self) -> None:
        """Review Focus 2: the person reads the offer and says "later". The programs that a computer runs around an
        `apt-get update` or an install do not run either, and a folder for downloads that the person chose is not used."""
        machine = self.machine
        machine.source("lotus.list", LOTUS_LINE)
        machine.write("/etc/apt/keyrings/fcitx5-lotus.gpg", "old key")
        machine.installed("fcitx5", "0.5", status="hold ok installed")
        hooks = "".join(f'{name} {{ "touch {machine.root}/{name.replace("::", "-")}"; }};\n' for name in (
            "APT::Update::Pre-Invoke", "APT::Update::Post-Invoke", "APT::Update::Post-Invoke-Success",
            "APT::Install::Pre-Invoke", "AptCli::Hooks::Install", "Binary::apt-get::APT::Install::Pre-Invoke"))
        folders = f'Dir::Cache::Archives "{machine.root}/downloads";\nDir::State::Lists "{machine.root}/lists";\n'
        machine.write("/etc/apt/apt.conf.d/50person", hooks + folders)
        view = machine.view()
        view.work.mkdir()
        before = machine.snapshot()
        view.prepare(release="22.3")
        view.update()
        self.assertEqual(set(view.simulate(WHOLE).installs), COMES - {"fcitx5"})
        view.simulate(["cinnamon"], purge=True)
        view.states()
        view.check()
        view.candidates([META])
        view.fetch(["vlc", "caramos-ota"], nothing)
        self.assertTrue((view.work / "archives/vlc_1_all.deb").exists())
        self.assertEqual(machine.snapshot(), before)

    def test_simulation_never_installs(self) -> None:
        """apt asks nobody when nothing comes, or goes, but the packages that the command names. `--assume-no` then
        installs them for real."""
        self.machine.installed("vlc", "0.9")
        view = self.view()
        view.fetch(["vlc", "flameshot"], nothing)
        before = self.machine.snapshot()
        self.assertEqual(view.simulate(["flameshot"]).installs, ("flameshot",))
        self.assertEqual(view.simulate(["vlc"]).upgrades, ("vlc",))
        self.assertEqual(view.simulate(["mint-meta-cinnamon"], purge=True).removals, ("mint-meta-cinnamon",))
        self.assertEqual(self.machine.snapshot(), before)

    def test_package_stays_marked_automatic(self) -> None:
        """When there is nothing to do, apt notes that somebody wants the packages that a command names, also with
        --print-uris. Then `apt autoremove` would never take them away again."""
        # Of the size that the repository says: with another one apt takes it for another package of the same version.
        self.machine.installed("vlc", fields="Installed-Size: 2048\n")
        self.machine.write("/var/lib/apt/extended_states", "Package: vlc\nArchitecture: amd64\nAuto-Installed: 1\n\n")
        view = self.view()
        before = self.machine.snapshot()
        self.assertEqual(view.simulate(["vlc"]), Simulation())
        self.assertEqual(self.machine.snapshot(), before)
        seen: list[tuple[int, int]] = []
        with self.assertLogs("caramos_convert", logging.INFO) as logs:
            view.fetch(["vlc"], lambda done, total: seen.append((done, total)))
        self.assertEqual((seen, self.machine.snapshot()), ([(0, 0)], before))
        self.assertNotIn("--download-only", "\n".join(logs.output))

    def test_waits_for_nobody(self) -> None:
        """Somebody installs a program while the offer is made or the packages come down."""
        view = self.view()
        program = ("import fcntl, sys\nfiles = [open(name, 'w') for name in sys.argv[1:]]\n"
                   "for file in files:\n    fcntl.lockf(file, fcntl.LOCK_EX)\nprint(flush=True)\ninput()")
        locks = [self.machine.root / "var/lib/dpkg" / name for name in ("lock-frontend", "lock")]
        short = CONFIG.replace('DPkg::Lock::Timeout "600"', 'DPkg::Lock::Timeout "1"')
        with (unittest.mock.patch("caramos_convert.view.CONFIG", short),
              subprocess.Popen([sys.executable, "-c", program, *locks], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               text=True) as other):
            other.stdout.readline()
            self.assertEqual(view.simulate(WHOLE).error, "")
            self.assertEqual(view.check(), "")
            view.fetch(WHOLE, nothing)
            # The install does wait.
            self.assertIn("lock", self.machine.install(view, WHOLE).stderr)
            other.communicate("\n")

    def test_a_new_process_goes_on_without_prepare(self) -> None:
        """The boot unit after a cut: the sources of the view are those of before, whatever is in /etc/apt by now."""
        self.view().fetch(WHOLE, nothing)
        self.machine.source("caramos-ppa.sources", "Types: deb\nURIs: https://other.example.org\nSuites: x\nComponents: y\n")
        view = self.machine.view()
        self.assertEqual(set(view.simulate(WHOLE).installs), COMES)
        self.assertEqual(view.simulate(WHOLE).download_bytes, 0)

    def test_speaks_english_with_apt(self) -> None:
        view = self.machine.view()
        with unittest.mock.patch.dict("os.environ", {"LANG": "vi_VN.UTF-8", "LANGUAGE": "vi", "LC_MESSAGES": "vi_VN.UTF-8",
                                                     "https_proxy": "http://proxy.example.org:3128"}):
            env = view.environment()
            self.machine.write("/etc/default/locale", "LANG=en_US.UTF-8\nLANGUAGE=vi\nLC_TIME=vi_VN\n")
            of_the_computer = view.environment()
        for found, lang in ((env, None), (of_the_computer, "en_US.UTF-8")):
            self.assertEqual({name: found.get(name) for name in ("LANG", "LANGUAGE", "LC_MESSAGES", "LC_TIME", "LC_ALL")},
                             {"LANG": lang, "LANGUAGE": None, "LC_MESSAGES": None, "LC_TIME": None, "LC_ALL": "C.UTF-8"})
        self.assertEqual(env["https_proxy"], "http://proxy.example.org:3128")

    def test_no_credentials_in_log(self) -> None:
        """Nor in anything that goes on to the window. The copy in the view is for root only."""
        with_password = FOREIGN.replace("://", "://user:secret@")
        path = self.machine.source("mine.list", f"deb [trusted=yes] {with_password} stable main\n")
        self.machine.source("gone.list", "deb https://user:secret@gone.example.org/deb stable main\n")
        self.machine.repository(FOREIGN, "stable").add("tool")
        self.machine.publish()
        path.chmod(0o600)
        view = self.machine.view()
        with self.assertLogs("caramos_convert", logging.DEBUG) as logs:
            view.prepare(release="22.3")
            result = view.update()
            simulation = view.simulate(["tool", "nosuch"])
            view.fetch(["tool"], nothing)
            shutil.rmtree(view.work / "archives")
            (self.machine.repositories[FOREIGN].folder / "pool/tool_1_all.deb").unlink()
            with self.assertRaisesRegex(ViewError, "Failed to fetch https://") as error:
                view.fetch(["tool"], nothing)
            # apt mostly hides the password itself, but not here.
            self.machine.source("two.list", f"deb [trusted=no] {with_password} stable main\n")
            self.machine.view().prepare(release="22.3")
            conflict = self.machine.view().simulate(["tool"]).error
            self.assertIn(f"Conflicting values set for option Trusted regarding source {FOREIGN}", conflict)
        self.assertIn(f"{with_password}/pool/tool_1_all.deb", self.machine.requests())
        text = "\n".join(logs.output)
        self.assertIn("https://gone.example.org/deb", text)
        self.assertNotIn("secret", text)
        self.assertEqual(result.failed, ["https://gone.example.org/deb"])
        self.assertNotIn("secret", repr((result, simulation, view.addresses(), error.exception)))
        self.assertEqual(view.sources.stat().st_mode & 0o777, 0o700)
        self.assertEqual({path.stat().st_mode & 0o777 for path in view.sources.iterdir()}, {0o600})


class SourceTests(ViewCase):
    signed = True

    def asides(self) -> list[Aside]:
        return self.machine.view().prepare(release="22.3")

    def test_plain_mint_has_nothing_in_the_way(self) -> None:
        view = self.machine.view()
        self.assertEqual(view.prepare(release="22.3"), [])
        self.assertEqual(sorted(path.name for path in view.sources.iterdir()),
                         sorted(["00-sources.list", OFFICIAL, "caramos-ppa.sources", "fcitx5-lotus.list"]))
        text = self.view_text(view)
        for name in ("caramos-archive-keyring.gpg", "fcitx5-lotus.gpg"):
            self.assertIn(f"{self.machine.root}/usr/share/caramos-convert/apt/{name}", text)
        # And on a real computer.
        self.assertNotIn(" /usr/share/keyrings", text)
        self.assertNotIn("=/etc/apt/keyrings", text)

    def test_same_repository_other_key(self) -> None:
        """Review Focus 4: with both, apt stops at "Conflicting values set for option Signed-By" for every source."""
        self.machine.write("/etc/apt/keyrings/old.gpg", signing_key().read_bytes())
        self.machine.source("caramos.list", PPA_LINE)
        self.machine.source("lotus.sources", f"Types: deb deb-src\nURIs: {LOTUS}/\nSuites: noble\nComponents: main\n"
                            "Signed-By: /etc/apt/keyrings/old.gpg\n")
        self.assertEqual(self.asides(), [Aside(PARTS / "caramos.list", CARAMOS, None), Aside(PARTS / "lotus.sources", OWN, None)])
        self.assertEqual(set(self.view().simulate(WHOLE).installs), COMES)

    def test_every_form_of_the_address(self) -> None:
        for uri, kind in (
            ("https://fcitx5-lotus.pages.dev/apt/noble", OWN),
            ("http://FCITX5-Lotus.pages.dev/apt/", OWN),
            ("https://user:pass@fcitx5-lotus.pages.dev:443/apt/jammy/", OWN),
            ("tor+https://fcitx5-lotus.pages.dev/apt", OWN),
            ("https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu/", CARAMOS),
            ("http://ppa.launchpad.net/vietnamlinuxfamily/caram-os/ubuntu", CARAMOS),
            ("https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu", None),
            ("https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu-old", None),
            ("https://ppa.launchpadcontent.net/somebody/caram-os/ubuntu", None),
            ("https://example.org/vietnamlinuxfamily/caram-os/ubuntu", None),
            ("https://fcitx5-lotus.pages.dev/", None),
            ("https://example.org/fcitx5-lotus.pages.dev/apt", None),
            ("cdrom:[Linux", None),
            ("file:/srv/fcitx5-lotus.pages.dev/apt", None),
        ):
            with self.subTest(uri=uri):
                self.assertEqual(whose(uri), kind)

    def test_lotus_line_in_sources_list_is_named(self) -> None:
        main = self.machine.write("/etc/apt/sources.list", f"# mine\n\n{FOREIGN_LINE}{LOTUS_LINE}deb-src {PPA}/ noble main # x\n")
        view = self.machine.view()
        self.assertEqual(view.prepare(release="22.3"), [Aside(Path("/etc/apt/sources.list"), OWN, 4),
                                                        Aside(Path("/etc/apt/sources.list"), CARAMOS, 5)])
        self.assertEqual((view.sources / "00-sources.list").read_text(encoding="utf-8"), f"# mine\n\n{FOREIGN_LINE}\n\n")
        # Alone in it as well: this file is never moved.
        main.write_text(LOTUS_LINE, encoding="utf-8")
        self.assertEqual(self.asides(), [Aside(Path("/etc/apt/sources.list"), OWN, 1)])

    def test_mixed_file_is_named(self) -> None:
        self.machine.source("all.list", f"{FOREIGN_LINE}{LOTUS_LINE}")
        self.machine.source("all.sources", f"""\
Types: deb
URIs: {FOREIGN}
# A comment in the middle of a field.
 {PPA}
Suites: stable
Components: main
Trusted: yes

URIs: {LOTUS}
Types: deb
Suites: noble
Components: main
Signed-By:
 -----BEGIN PGP PUBLIC KEY BLOCK-----
 .
 URIs: x
""")
        self.assertEqual(self.asides(), [Aside(PARTS / "all.list", OWN, 2), Aside(PARTS / "all.sources", CARAMOS, 4),
                                         Aside(PARTS / "all.sources", OWN, 9)])
        # The rest of both files is in the view, so everything else about this computer is known at once.
        self.machine.repository(FOREIGN, "stable").add("tool")
        self.machine.publish()
        view = self.view()
        self.assertEqual(self.view_text(view).count(FOREIGN), 2)
        self.assertEqual(view.simulate(["tool", META]).error, "")

    def test_both_of_ours_in_one_file(self) -> None:
        """It moves as one of CaramOS's, whatever its name: put back, it would bring CaramOS's packages again."""
        for name in ("vnlf.list", "fcitx5-lotus.list"):
            path = self.machine.source(name, LOTUS_LINE + PPA_LINE)
            self.assertEqual(self.asides(), [Aside(PARTS / name, CARAMOS, None)])
            path.unlink()

    def test_disabled_entry_is_no_duplicate(self) -> None:
        files = {
            "a.list": f"#{LOTUS_LINE}# {PPA_LINE}",
            "b.sources": f"Enabled: no\nTypes: deb\nURIs: {PPA}\nSuites: noble\nComponents: main\n",
            "c.sources": f"Types: deb\nURIs: {LOTUS}\nSuites: noble\nComponents: main\nenabled:  False\n",
            # apt does not read files with such names.
            "lotus.list.save": LOTUS_LINE,
            "lotus (1).list": LOTUS_LINE,
        }
        for name, text in files.items():
            self.machine.source(name, text)
        self.assertEqual(self.asides(), [])
        self.assertEqual(self.view().addresses().keys(), {PPA, LOTUS, MINT, UBUNTU})

    def test_disabled_file_at_our_path(self) -> None:
        """dpkg would keep it, and the computer would never get an update from there."""
        self.machine.source("caramos-ppa.sources", f"Enabled: no\nTypes: deb\nURIs: {PPA}\nSuites: noble\nComponents: main\n")
        self.machine.source("fcitx5-lotus.list", f"# {LOTUS_LINE}")
        self.assertEqual(self.asides(), [Aside(PARTS / "caramos-ppa.sources", CARAMOS, None),
                                         Aside(PARTS / "fcitx5-lotus.list", OWN, None)])
        self.assertEqual(set(self.view().simulate(WHOLE).installs), COMES)

    def test_old_key_at_our_path(self) -> None:
        """Whatever it is: other bytes, an armored key, the right key, a link to nowhere."""
        ppa_key, lotus_key = Path("/usr/share/keyrings/caramos-archive-keyring.gpg"), Path("/etc/apt/keyrings/fcitx5-lotus.gpg")
        both = [Aside(ppa_key, CARAMOS, None), Aside(lotus_key, OWN, None)]
        for content in (b"other bytes", b"-----BEGIN PGP PUBLIC KEY BLOCK-----\n", signing_key().read_bytes()):
            for key in (ppa_key, lotus_key):
                self.machine.write(str(key), content)
            self.assertEqual(self.asides(), both)
        for key in (ppa_key, lotus_key):
            path = self.machine.root / key.relative_to("/")
            path.unlink()
            path.symlink_to("/nowhere")
        self.assertEqual(self.asides(), both)

    def test_other_repository_in_a_file_at_our_path(self) -> None:
        """Moving the file would take that repository away from the person: its line is named."""
        self.machine.source("fcitx5-lotus.list", f"{LOTUS_LINE}{FOREIGN_LINE}")
        view = self.machine.view()
        self.assertEqual(view.prepare(release="22.3"), [Aside(PARTS / "fcitx5-lotus.list", OWN, 2)])
        self.assertIn(FOREIGN, view.addresses())
        self.assertEqual(view.addresses()[LOTUS], {"x-fcitx5-lotus.list"})

    def test_unreadable_file_is_apts_to_judge(self) -> None:
        """A file that apt cannot read stops every `apt update` of this computer. The view must not hide that, but one at
        our own path goes away."""
        self.machine.source("fcitx5-lotus.list", "nonsense\n")
        self.assertEqual(self.view().simulate(WHOLE).error, "")
        for text in ("deb http://\n", "nonsense\n"):
            self.machine.source("bad.list", text)
            view = self.machine.view()
            view.prepare(release="22.3")
            view.update()
            self.assertIn("bad.list", view.simulate(WHOLE).error)

    def test_extra_sources_only_from_root(self) -> None:
        """What a test computer gets the packages of the test PPA with. As somebody who is not root, a file there is
        nothing. fakeroot stands in for root."""
        require_tools("fakeroot")
        text = "Types: deb\nURIs: https://{0}.example.org/deb\nSuites: noble\nComponents: main\n"
        self.machine.write("/etc/caramos-convert.d/old.list", "deb https://old.example.org/deb noble main\n")
        for name in ("good.sources", "other.sources", "writable.sources"):
            self.machine.write(f"/etc/caramos-convert.d/{name}", text.format(name.split(".")[0]))
        folder = self.machine.root / "etc/caramos-convert.d"
        (folder / "link.sources").symlink_to(folder / "good.sources")
        program = """
import os, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from caramos_convert.view import View
root = Path(sys.argv[2])
folder = root / "etc/caramos-convert.d"
os.chown(folder / "other.sources", 1000, 1000)
view = View(root, root / "var/cache/caramos-convert")
for change in (lambda: None, lambda: folder.chmod(0o777), lambda: (folder.chmod(0o755), os.chown(folder, 1000, 0))):
    change()
    view.prepare(release="22.3")
    print(*sorted(address for address in view.addresses() if "example.org" in address))
"""
        folder.chmod(0o755)
        (folder / "writable.sources").chmod(0o664)
        result = subprocess.run(["fakeroot", sys.executable, "-B", "-c", program, PACKAGE_DIR / "src", self.machine.root],
                                env={"PATH": PATH, "LC_ALL": "C.UTF-8"}, capture_output=True, text=True, check=False)
        self.assertEqual((result.stdout, result.stderr), ("https://good.example.org/deb\n\n\n", ""))
        self.assertEqual(self.asides(), [])
        self.assertNotIn("example.org", self.view_text(self.machine.view()))


class UpdateTests(ViewCase):
    signed = True

    def failed(self) -> tuple[list[str], bool]:
        view = self.machine.view()
        view.prepare(release="22.3")
        result = view.update()
        return result.failed, result.offline

    def test_dead_source_is_named_and_the_rest_goes_on(self) -> None:
        self.machine.source("gone.list", FOREIGN_LINE)
        self.assertEqual(self.failed(), ([FOREIGN], False))
        self.assertEqual(set(self.machine.view().simulate(WHOLE).installs), COMES)

    def test_every_way_to_fail(self) -> None:
        """A suite that is not there, a key that is not the one, an index that does not fit: one address for each."""
        no_suite, wrong_key, old_index, unsigned = (f"https://{name}.example.org/deb" for name in "abcd")
        for uri, signed in ((no_suite, False), (wrong_key, True), (old_index, False), (unsigned, False)):
            self.machine.repository(uri, "stable", signed=signed).add("tool")
        self.machine.publish()
        (self.machine.net / "c.example.org/deb/dists/stable/main/binary-amd64/Packages").write_text("x", encoding="utf-8")
        self.machine.write("/etc/apt/keyrings/other.gpg", (PACKAGE_DIR / "apt/fcitx5-lotus.gpg").read_bytes())
        self.machine.source("mine.list", f"deb [trusted=yes] {no_suite} testing main\ndeb [trusted=yes] {old_index} stable main\n"
                            f"deb [signed-by={self.machine.root}/etc/apt/keyrings/other.gpg] {wrong_key} stable main\n"
                            f"deb {unsigned} stable main\n")
        failed, offline = self.failed()
        self.assertEqual((sorted(failed), offline), ([no_suite, wrong_key, old_index, unsigned], False))

    def test_repository_without_a_release_file(self) -> None:
        """What people make with dpkg-scanpackages. apt asks for the index in every form of compression, and each that is
        missing is an "Err:" of its own, before it finds the one that is there."""
        repository = self.machine.repository(FOREIGN, "stable")
        repository.add("tool")
        self.machine.publish()
        shutil.move(repository.folder / "dists/stable/main/binary-amd64/Packages", repository.folder)
        shutil.rmtree(repository.folder / "dists")
        self.machine.source("mine.list", f"deb [trusted=yes] {FOREIGN} ./\n")
        self.assertEqual(self.failed(), ([], False))
        self.assertEqual(self.machine.view().simulate(["tool"]).installs, ("tool",))
        (repository.folder / "Packages").unlink()
        self.assertEqual(self.failed(), ([FOREIGN], False))

    def test_key_that_changed(self) -> None:
        """apt goes on with the list it had, and the source is one that could not be read all the same. What the person
        wants to have started then does not start."""
        ran = self.machine.root / "ran"
        self.machine.write("/etc/apt/apt.conf.d/50person", f'APT::Update::Auth-Failure {{ "touch {ran}"; }};\n')
        self.assertEqual(self.failed(), ([], False))
        for uri in (PPA, LOTUS):
            release = self.machine.repositories[uri].folder / "dists/noble/InRelease"
            release.write_text(release.read_text(encoding="utf-8").replace("Suite: noble", "Suite: other"), encoding="utf-8")
        failed, offline = self.failed()
        self.assertEqual((set(failed), offline, ran.exists()), ({PPA, LOTUS}, False, False))

    def test_only_what_an_install_needs(self) -> None:
        """Pictures for Software Manager and the search of command-not-found are most of what Mint's apt downloads."""
        names = ("DEP-11", "DEP-11-icons-small", "DEP-11-icons", "DEP-11-icons-hidpi", "CNF")
        self.machine.write("/etc/apt/apt.conf.d/50appstream", "".join(
            f'Acquire::IndexTargets::deb::{name} {{ MetaKey "$(COMPONENT)/{name}"; ShortDescription "{name}";'
            f' Description "$(RELEASE)/$(COMPONENT) {name}"; }};\n' for name in names)
            + 'Acquire::Languages { "vi"; "en"; };\n')
        view = self.view()
        for options, wanted in (([], set(names)), (view.install_command([])[1:3], set())):
            dump = subprocess.run(["apt-config", *options, "dump"], env=view.environment(), capture_output=True, text=True,
                                  check=True).stdout
            self.assertEqual({name for name in names if f"Acquire::IndexTargets::deb::{name}::" in dump}, wanted)
            self.assertEqual('Acquire::Languages:: "vi"' in dump, bool(wanted))

    def test_address_below_another(self) -> None:
        for uri in (FOREIGN, f"{FOREIGN}/extra"):
            self.machine.repository(uri, "stable").add("tool")
        self.machine.publish()
        self.machine.source("two.list", FOREIGN_LINE + FOREIGN_LINE.replace(FOREIGN, f"{FOREIGN}/extra"))
        self.assertEqual(self.failed(), ([], False))
        shutil.rmtree(self.machine.repositories[f"{FOREIGN}/extra"].folder)
        self.assertEqual(self.failed(), ([f"{FOREIGN}/extra"], False))

    def test_offline(self) -> None:
        """A repository on this disk still answers then, and that is no network."""
        self.machine.source("disk.list", f"deb [trusted=yes] file:{self.machine.net}/archive.ubuntu.com/ubuntu noble main\n")
        servers = Path(shutil.move(self.machine.net, self.tmp / "away"))
        self.machine.net.mkdir()
        shutil.move(servers / "archive.ubuntu.com", self.tmp / "disk")
        self.machine.source("disk.list", f"deb [trusted=yes] file:{self.tmp}/disk/ubuntu noble main\n")
        failed, offline = self.failed()
        self.assertEqual((set(failed), offline), ({PPA, LOTUS, MINT, UBUNTU}, True))


class DownloadTests(ViewCase):
    def test_fetch_resumes(self) -> None:
        """TC-CONV-09: the network went away in the middle. What came stays, and the install needs no network at all."""
        view = self.view()
        self.machine.requests()
        half = self.machine.net / "fcitx5-lotus.pages.dev"
        half.rename(self.tmp / "away")
        with self.assertRaisesRegex(ViewError, r"Failed to fetch https://fcitx5-lotus\.pages\.dev/"):
            view.fetch(WHOLE, nothing)
        (self.tmp / "away").rename(half)
        self.machine.requests()
        seen: list[tuple[int, int]] = []
        self.machine.view().fetch(WHOLE, lambda done, total: seen.append((done, total)))
        self.assertEqual([uri.rpartition("/")[2] for uri in self.machine.requests()], ["fcitx5-lotus_1_all.deb"])
        size = (half / "apt/noble/pool/fcitx5-lotus_1_all.deb").stat().st_size
        self.assertEqual((seen[0], seen[-1]), ((0, size), (size, size)))
        shutil.rmtree(self.machine.net)
        result = self.machine.install(self.machine.view(), WHOLE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual({name for name, state in view.states().items() if state == ("install", "installed")},
                         COMES | {"cinnamon", "mint-meta-cinnamon"})
        self.assertEqual(self.machine.requests(), [])

    def test_progress_goes_up(self) -> None:
        seen: list[tuple[int, int]] = []
        self.view().fetch(WHOLE, lambda done, total: seen.append((done, total)))
        size = sum(path.stat().st_size for path in (self.machine.view().work / "archives").glob("*.deb"))
        self.assertEqual({total for _, total in seen}, {size})
        done = [done for done, _ in seen]
        self.assertEqual((done, done[0], done[-1]), (sorted(done), 0, size))
        self.assertGreater(len(set(done)), 3)

    def test_error_in_the_progress_bar_ends_the_download(self) -> None:
        def fails(done: int, total: int) -> None:
            if done:
                raise BrokenPipeError

        view = self.view()
        with self.assertRaises(BrokenPipeError):
            view.fetch(WHOLE, fails)
        # apt's helpers see that it has gone, and go too.
        end = time.monotonic() + 5
        while (left := subprocess.run(["pgrep", "-f", str(self.tmp)], capture_output=True, text=True, check=False).stdout) and time.monotonic() < end:
            time.sleep(0.1)
        self.assertEqual(left, "")
        view.fetch(WHOLE, nothing)

    def test_a_long_download_ends_at_once(self) -> None:
        """apt does not mind that nobody reads its numbers any more. One of 2 GB went on for minutes after "Dừng lại"."""
        view, folder = self.view(), self.tmp / "slow"
        folder.mkdir()
        (folder / "apt-get").write_text(f"""#!{sys.executable}
import signal, sys, time
signal.signal(signal.SIGPIPE, signal.SIG_IGN)
number = next(word for word in sys.argv if word.startswith("APT::Status-Fd=")).partition("=")[2]
for percent in range(200):
    try:
        with open(int(number), "w", closefd=False) as status:
            status.write(f"dlstatus:1:{{percent / 2}}:x\\n")
    except OSError:
        pass
    time.sleep(0.1)
""", encoding="utf-8")
        (folder / "apt-get").chmod(0o755)

        def stop(done: int, _total: int) -> None:
            if done:
                raise BrokenPipeError

        started = time.monotonic()
        with unittest.mock.patch.object(View, "environment", lambda _: {"PATH": f"{folder}:{os.environ['PATH']}"}), \
                self.assertRaises(BrokenPipeError):
            view._download(("install", "vlc"), 1000, stop)
        self.assertLess(time.monotonic() - started, 10)

    def test_fetch_without_a_solution(self) -> None:
        with self.assertRaisesRegex(ViewError, "Unable to locate package nosuch"):
            self.view().fetch(["nosuch"], nothing)

    def test_install_keeps_the_files_of_the_person(self) -> None:
        """What Task 4a runs: from the cache only, with dpkg's answers given, without the recommended packages. The
        person's own settings for apt do not change that."""
        self.machine.write("/etc/apt/apt.conf.d/99person", """\
APT::Get::AutomaticRemove "true";
APT::Keep-Downloaded-Packages "false";
Acquire::Retries "0";
DPkg::Lock::Timeout "0";
Dpkg::Use-Pty "true";
""")
        view = self.view()
        command = view.install_command(WHOLE)
        self.assertEqual(command[0], "apt-get")
        for word in ("--no-download", "--no-install-recommends", "-y"):
            self.assertIn(word, command)
        self.assertEqual(command[-2:], WHOLE)
        dump = subprocess.run(["apt-config", *command[1:3], "dump"], env=view.environment(), capture_output=True, text=True,
                              check=True).stdout
        for option in ("--force-confdef", "--force-confold"):
            self.assertIn(f'DPkg::Options:: "{option}";', dump)
        for line in ('DPkg::Lock::Timeout "600";', 'DPkg::Use-Pty "false";', 'APT::Get::AutomaticRemove "false";',
                     'Acquire::Retries "3";', 'APT::Keep-Downloaded-Packages "true";'):
            self.assertIn(line, dump)
        self.assertNotEqual(self.machine.install(view, WHOLE).returncode, 0)
        self.assertNotIn(META, view.states())

    def test_install_runs_the_hooks_of_the_person(self) -> None:
        """Somebody who has a copy made before every install gets it before this one too."""
        ran = self.machine.root / "ran"
        self.machine.write("/etc/apt/apt.conf.d/50person", f'APT::Install::Pre-Invoke {{ "touch {ran}"; }};\n')
        view = self.view()
        view.fetch(["vlc"], nothing)
        self.assertFalse(ran.exists())
        self.assertEqual(self.machine.install(view, ["vlc"]).returncode, 0)
        self.assertTrue(ran.exists())


class SimulationTests(ViewCase):
    def test_size_is_what_is_still_to_come(self) -> None:
        view = self.view()
        before = view.simulate(WHOLE)
        view.fetch(["vlc"], nothing)
        after = view.simulate(WHOLE)
        come = (view.work / "archives/vlc_1_all.deb").stat().st_size
        self.assertEqual(before.download_bytes - after.download_bytes, come)
        self.assertGreater(after.download_bytes, 0)
        # Installed sizes: the desktop 20480 KiB, fcitx5 10240, vlc and dconf-cli 2048 each, five others 1 each.
        self.assertAlmostEqual(before.disk_bytes, (20480 + 10240 + 2 * 2048 + 5) * 1024, delta=100_000)
        self.assertEqual(after.disk_bytes, before.disk_bytes)
        self.assertEqual(view.simulate(WHOLE, sizes=False).download_bytes, 0)

    def test_settings_of_the_person_do_not_change_the_offer(self) -> None:
        """With the first one everything that a package suggests would come too; the second one hides the disk space."""
        self.machine.repositories[UBUNTU].add("vlc", "2", kib=2048, fields="Suggests: flameshot\n")
        self.machine.publish()
        self.machine.write("/etc/apt/apt.conf.d/50person", 'APT::Install-Suggests "true";\nquiet "2";\n')
        simulation = self.view().simulate(["vlc"])
        self.assertEqual(simulation.installs, ("vlc",))
        self.assertAlmostEqual(simulation.disk_bytes, 2048 * 1024, delta=1000)

    def test_installs_upgrades_removals(self) -> None:
        self.machine.installed("vlc", "0.9")
        self.machine.installed("old-player", fields="Installed-Size: 4096\n")
        self.machine.repositories[UBUNTU].add("vlc", "2", fields="Conflicts: old-player\n")
        self.machine.publish()
        view = self.view()
        simulation = view.simulate(["vlc", "flameshot"])
        self.assertEqual((simulation.installs, simulation.upgrades, simulation.removals, simulation.error),
                         (("flameshot",), ("vlc",), ("old-player",), ""))
        purge = view.simulate(["cinnamon"], purge=True)
        self.assertEqual((purge.installs, set(purge.removals)), ((), {"cinnamon", "mint-meta-cinnamon"}))
        self.assertLess(view.simulate(["old-player"], purge=True).disk_bytes, -4_000_000)

    def test_installed_package_does_not_come_again(self) -> None:
        """apt takes a package with another installed size for another build of the version. So the stand-in of a server
        (aptrepo.py) has to say the size that the file says, as a real one does."""
        control = self.tmp / "app/DEBIAN/control"
        control.parent.mkdir(parents=True)
        control.write_text("Package: app\nVersion: 1\nArchitecture: all\nMaintainer: x <x@example.org>\nInstalled-Size: 7\n"
                           "Description: x\n", encoding="utf-8")
        deb = self.tmp / "app.deb"
        subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(control.parents[1]), str(deb)], check=True,
                       capture_output=True)
        self.machine.repositories[UBUNTU].add("app", deb=deb)
        self.machine.publish()
        self.machine.installed("app", fields="Installed-Size: 7\n")
        simulation = self.view().simulate(["app"])
        self.assertEqual((simulation.installs, simulation.upgrades, simulation.error), ((), (), ""))

    def test_candidate_is_what_would_come(self) -> None:
        """The person's pins count, so it is not always the newest."""
        self.machine.repositories[MINT].add("vlc", "3", fields="Homepage: https://mint\n")
        self.machine.publish()
        self.assertEqual(self.view().candidates(["vlc", "nosuch"])["vlc"]["Version"], "3")
        self.machine.write("/etc/apt/preferences.d/person", "Package: vlc\nPin: version 1\nPin-Priority: 1001\n")
        self.assertEqual({name: fields["Version"] for name, fields in self.view().candidates(["vlc", "nosuch"]).items()},
                         {"vlc": "1"})

    def test_names_are_those_of_apt(self) -> None:
        self.machine.installed("tool", architecture="amd64")
        self.machine.installed("wine32", architecture="i386", status="hold ok installed")
        states = self.machine.view().states()
        self.assertEqual((states["tool"], states["wine32:i386"]), (("install", "installed"), ("hold", "installed")))
        self.assertNotIn("wine32", states)

    def test_error_is_in_the_words_of_apt(self) -> None:
        self.machine.repositories[UBUNTU].add("needy", depends="nothere (>= 2)")
        self.machine.publish()
        error = self.view().simulate(["needy"]).error
        self.assertRegex(error, r"^ needy : Depends: nothere \(>= 2\) but it is not installable\n"
                                r"E: Unable to (correct problems|satisfy dependencies)")

    def test_sync_is_for_the_file_system_of_the_view(self) -> None:
        """os.sync() waits for every one, also for a network drive that does not answer. And nothing waits for ever: a
        program that waits for a disk cannot even be killed."""
        program = self.tmp / "bin/sync"
        program.parent.mkdir()
        view = self.view()
        for text, seconds, level in ((f"echo \"$@\" > '{self.tmp}/asked'", 10, None), ("exit 1", 10, "WARNING"),
                                     ("exec sleep 30", 0.2, "WARNING")):
            with self.subTest(text=text):
                program.write_text(f"#!/bin/sh\n{text}\n", encoding="utf-8")
                program.chmod(0o755)
                start = time.monotonic()
                with (
                    unittest.mock.patch.dict(os.environ, {"PATH": f"{program.parent}:{PATH}"}),
                    unittest.mock.patch.object(view_module, "SYNC_SECONDS", seconds),
                    self.assertLogs("caramos_convert", level) if level else contextlib.nullcontext(),
                ):
                    view.sync()
                self.assertLess(time.monotonic() - start, 5)
        self.assertEqual((self.tmp / "asked").read_text(), f"--file-system {view.work}\n")
        with unittest.mock.patch.dict(os.environ, {"PATH": PATH}), self.assertNoLogs("caramos_convert", "WARNING"):
            view.sync()

    def test_a_release_that_comes_out_after_the_download(self) -> None:
        """The set that was downloaded and tried is whole, and stays the one that apt sees until the next one is whole."""
        view = self.view()
        view.fetch(WHOLE, nothing)
        view.keep()
        lists = {path: path.stat().st_mtime_ns for path in (view.work / "lists").glob("*caram-os*")}
        self.assertTrue(lists)
        self.machine.release_halfway_out()
        for _ in range(2):
            with self.assertLogs("caramos_convert", "WARNING"):
                view.update()
            self.assertEqual(view.not_out_yet(), [])
            planned = view.simulate(WHOLE)
            self.assertEqual((planned.error, planned.download_bytes, set(planned.installs)), ("", 0, COMES))
            # With a newer time apt would not ask the server for the next list.
            self.assertEqual({path: path.stat().st_mtime_ns for path in lists}, lists)
        result = self.machine.install(view, WHOLE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(view.versions()[META], "1.7.0")
        self.machine.repositories[PPA].add("caramos-ota", "1.7.0.1")
        self.machine.publish()
        view.update()
        self.assertEqual(view.candidates([META])[META]["Version"], "1.7.0.1")

    def test_a_release_that_was_halfway_out_before(self) -> None:
        """There is no set to keep then."""
        self.machine.release_halfway_out()
        view = self.view()
        view.keep()
        self.assertEqual((view.kept, view.not_out_yet()), ({}, ["caramos-ota"]))
        view.update()
        self.assertIn("caramos-ota", view.simulate(WHOLE).error)

    def test_the_first_release_has_no_caramos_ota_yet(self) -> None:
        self.machine.repositories[PPA].stanzas.pop(("caramos-ota", "1.7.0"))
        self.machine.publish()
        self.assertEqual(self.view().not_out_yet(), ["caramos-ota"])

    def test_mint_meta_stays(self) -> None:
        """TC-CONV-12: nothing here ever wants mint-meta to go, also not when Mint looks for its own upgrade afterwards."""
        view = self.view()
        self.assertEqual(view.simulate(WHOLE).removals, ())
        view.fetch(WHOLE, nothing)
        result = self.machine.install(view, WHOLE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for name in ("cinnamon", "mint-meta-cinnamon"):
            self.machine.repositories[MINT].add(name, "2", depends="cinnamon (>= 2)" if "meta" in name else "")
        self.machine.publish()
        view.update()
        command = [*view.install_command([])[:3], "-s", "dist-upgrade"]
        output = subprocess.run(command, env=view.environment(), capture_output=True, text=True, check=True).stdout
        self.assertRegex(output, r"(?m)^Inst mint-meta-cinnamon \[1\] \(2 ")
        self.assertNotRegex(output, r"(?m)^Remv ")


class ConffileArchiveTests(unittest.TestCase):
    """View.without_checksum looks into the .deb of the installed version for a configuration file of other bytes."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-archive-")))
        (self.tmp / "work/archives").mkdir(parents=True)
        (self.tmp / "work/archives/mint-info_2_all.deb").write_bytes(b"")
        # The tar of that .deb: the configuration file first, as dpkg-deb has /etc before /usr, then much more.
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as tar:
            for name, data in (("./etc/linuxmint/info", b"package\n"), ("./usr/share/big", bytes(4 << 20))):
                member = tarfile.TarInfo(name)
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
        (self.tmp / "fsys.tar").write_bytes(stream.getvalue())
        bin_folder = self.tmp / "bin"
        bin_folder.mkdir()
        # Writes down when its whole output was read: a pipe holds far less than the 4 MiB.
        (bin_folder / "dpkg-deb").write_text(f"#!/bin/sh\ncat '{self.tmp}/fsys.tar' && : > '{self.tmp}/read-to-the-end'\n",
                                             encoding="utf-8")
        (bin_folder / "dpkg-deb").chmod(0o755)
        self.enterContext(unittest.mock.patch.dict(os.environ, {"PATH": f"{bin_folder}:{os.environ['PATH']}"}))
        self.view = View(self.tmp / "root", self.tmp / "work")

    def has(self, data: bytes) -> bool:
        files = {"/etc/linuxmint/info": hashlib.md5(data).hexdigest()}
        return self.view._has_file_of("mint-info", {"mint-info": "2"}, files)

    def test_the_package_file(self) -> None:
        self.assertTrue(self.has(b"package\n"))

    def test_a_persons_file_stops_after_the_paths(self) -> None:
        """The usual case, a person's change: once each path has been seen the rest of the archive is not read. 19.6 s
        against 0.003 s for a .deb of 146 MB."""
        self.assertFalse(self.has(b"person\n"))
        self.assertFalse((self.tmp / "read-to-the-end").exists())


if __name__ == "__main__":
    unittest.main()
