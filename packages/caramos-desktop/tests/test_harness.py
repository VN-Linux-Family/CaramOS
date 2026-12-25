"""The fake root itself: isolation from the host (no root, own HOME, minimal environment), the strace check of every
dpkg call and its parser, and the list of what a purge leaves (qa.md 3.2, TC-MS-19)."""

from __future__ import annotations

import ast
import os
import shutil
import signal
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import harness
from fakepkg import composed_deb, failpoints, make_deb
from harness import (
    NEEDRESTART_HOOK,
    NEEDRESTART_PROGRAM,
    FakeRoot,
    dpkg_hook_commands,
    hook_processes,
    without_mkdir_above,
    written_paths,
)

# caramos-ota's test of caramos-package-helper runs it under strace with a copy of this harness's write list and parser
# (the Launchpad-like build of caramos-ota sees only packages/caramos-ota).
PACKAGE_HELPER_TEST = Path(__file__).resolve().parents[2] / "caramos-ota/tests/test_package_helper.py"
COPIED_TO_PACKAGE_HELPER_TEST = (
    "TRACED",
    "TRACED_CALLS",
    "PROCESS_CALLS",
    "FORK_CALLS",
    "CHDIR_CALLS",
    "UNFINISHED",
    "SUCCESS_RE",
    "LINE_RE",
    "RESULT_RE",
    "ARGUMENT_RE",
    "OPEN_WRITE_FLAGS",
    "NEW_NAME_ONLY",
    "parse_line",
    "fork_parents",
    "call_paths",
    "written_paths",
)
ALLOWED_ENV = frozenset(("PATH", "LANG", "LC_ALL", "TMPDIR", "HOME"))
HOST_SESSION = {
    "DISPLAY": ":0",
    "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
    "XDG_RUNTIME_DIR": "/run/user/1000",
    "LD_PRELOAD": "/nonexistent/libhost.so",
    "QA_FAIL_AT": "from-the-host",
    # With it, fakeroot would not try the real chown, and strace would not see a chown outside the root.
    "FAKEROOTDONTTRYCHOWN": "1",
}


def build_deb(folder: Path, name: str, scripts: dict[str, str]) -> Path:
    """A small Architecture: all package with the given maintainer scripts (name -> body after `#!/bin/sh`)."""
    tree = folder / name
    (tree / "DEBIAN").mkdir(parents=True)
    (tree / "DEBIAN/control").write_text(
        f"Package: {name}\nVersion: 1.0\nArchitecture: all\nMaintainer: Test <test@example.invalid>\n"
        f"Description: harness test package\n",
        encoding="utf-8",
    )
    for script, body in scripts.items():
        path = tree / "DEBIAN" / script
        path.write_text(f"#!/bin/sh\nset -e\n{body}\nexit 0\n", encoding="utf-8")
        path.chmod(0o755)
    deb = folder / f"{name}.deb"
    subprocess.run(
        ["dpkg-deb", "--root-owner-group", "--build", str(tree), str(deb)], check=True, capture_output=True
    )
    return deb


def needs_dpkg_tools() -> None:
    harness.require_tools("dpkg", "dpkg-deb", "fakeroot")


class IsolationTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def fake_root(self, **options: bool) -> FakeRoot:
        root = FakeRoot(self.base, **options)
        self.addCleanup(root.close)
        return root

    def test_refuses_to_run_as_root(self) -> None:
        # As root, a maintainer script path without $DPKG_ROOT would change the real /etc: scripts run chrootless.
        with mock.patch.object(harness.os, "geteuid", return_value=0):
            with self.assertRaisesRegex(RuntimeError, "root"):
                FakeRoot(self.base)

    def test_home_is_outside_the_root(self) -> None:
        root = self.fake_root()
        self.assertTrue(root.home.is_dir())
        self.assertFalse(root.home.resolve().is_relative_to(root.base), root.home)
        self.assertEqual(root.env()["HOME"], str(root.home))

    def test_home_goes_with_close(self) -> None:
        root = FakeRoot(self.base)
        root.close()
        self.assertFalse(root.home.exists())

    def test_environment_is_minimal(self) -> None:
        root = self.fake_root()
        with mock.patch.dict(os.environ, HOST_SESSION):
            env = root.env()
            failing = root.env("postinst")
            killing = root.env(kill_at=3)
        self.assertEqual(set(env), ALLOWED_ENV)
        self.assertEqual(set(failing), ALLOWED_ENV | {"QA_FAIL_AT"})
        self.assertEqual(failing["QA_FAIL_AT"], "postinst")
        self.assertEqual(set(killing), ALLOWED_ENV | {"QA_KILL_AT"})
        self.assertEqual(killing["QA_KILL_AT"], "3")
        self.assertEqual(env["TMPDIR"], str(root.base / "tmp"))

    def test_path_include_given(self) -> None:
        # After the host's configuration, so a host path-exclude (a minimized image) drops nothing in the fake root.
        argv = self.fake_root().argv("-i", "x.deb")
        self.assertIn("--path-include=*", argv)
        self.assertLess(argv.index("--path-include=*"), argv.index("-i"))

    def test_scripts_see_only_the_minimal_environment(self) -> None:
        needs_dpkg_tools()
        root = self.fake_root()
        with tempfile.TemporaryDirectory(prefix="caramos-desktop-debs-") as debs:
            deb = build_deb(Path(debs), "caramos-env-probe", {"postinst": 'env > "$DPKG_ROOT/env.txt"'})
            with mock.patch.dict(os.environ, HOST_SESSION):
                root.install(deb)
        seen = dict(line.split("=", 1) for line in (root.base / "env.txt").read_text().splitlines() if "=" in line)
        for name, value in HOST_SESSION.items():
            # fakeroot sets an LD_PRELOAD of its own; the host's must not reach the scripts.
            self.assertNotIn(value, seen.get(name, ""), name)
        for name in ("DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "QA_FAIL_AT", "FAKEROOTDONTTRYCHOWN"):
            self.assertNotIn(name, seen)
        self.assertEqual(seen["HOME"], str(root.home))

    def test_extract_unpacks_without_dpkg(self) -> None:
        # How caramos-ota gets into the fake root: its files only, no database entry, no maintainer script.
        needs_dpkg_tools()
        root = self.fake_root()
        with tempfile.TemporaryDirectory(prefix="caramos-desktop-debs-") as debs:
            payload = Path(debs, "caramos-unpacked/usr/lib/caramos-unpacked")
            payload.mkdir(parents=True)
            (payload / "tool").write_text("#!/bin/sh\n", encoding="utf-8")
            deb = build_deb(Path(debs), "caramos-unpacked", {"postinst": 'touch "$DPKG_ROOT/postinst-ran"'})
            added = root.extract(deb)
        self.assertEqual(added, ["usr", "usr/lib", "usr/lib/caramos-unpacked", "usr/lib/caramos-unpacked/tool"])
        self.assertFalse((root.base / "postinst-ran").exists())
        self.assertEqual(root.status("caramos-unpacked"), "")


class TargetPathTests(unittest.TestCase):
    """write, read, mint and diversions: a test names files as they are called on an installed system."""

    def setUp(self) -> None:
        needs_dpkg_tools()
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.root = FakeRoot(Path(tmp.name) / "root")
        self.addCleanup(self.root.close)
        self.debs = Path(tmp.name) / "debs"
        self.debs.mkdir()

    def test_write_and_read(self) -> None:
        self.root.write("/etc/x/a.conf", "tiếng Việt\r\n", mode=0o600)
        path = self.root.base / "etc/x/a.conf"
        self.assertEqual(path.read_bytes(), "tiếng Việt\r\n".encode())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.root.read("/etc/x/a.conf"), "tiếng Việt\r\n")
        # Bytes that are no UTF-8 come back as they were.
        self.root.write("/b", b"\xff\x00")
        self.root.write("/c", self.root.read("/b"))
        self.assertEqual((self.root.base / "c").read_bytes(), b"\xff\x00")

    def test_links_stay_inside_the_root(self) -> None:
        # An absolute link in the fake root names a file of the fake root, never the host's.
        (self.root.base / "etc").mkdir()
        for name, target in (("abs", "/usr/x"), ("rel", "../usr/x"), ("up", "../../../../../usr/x"), ("two", "abs")):
            with self.subTest(target=target):
                (self.root.base / "etc" / name).symlink_to(target)
                self.root.write("/usr/x", name)
                self.assertEqual(self.root.read(f"/etc/{name}"), name)
                self.root.write(f"/etc/{name}", "through the link")
                self.assertEqual(self.root.read("/usr/x"), "through the link")
                self.assertTrue((self.root.base / "etc" / name).is_symlink())
        (self.root.base / "etc/hostname").symlink_to("/etc/hostname-of-nobody")
        with self.assertRaises(FileNotFoundError):
            self.root.read("/etc/hostname")
        with self.assertRaisesRegex(ValueError, "/etc/passwd"):
            self.root.read("etc/passwd")

    def test_mint(self) -> None:
        self.root.mint()
        info = self.root.read("/etc/linuxmint/info")
        self.assertIn('\nEDITION="Cinnamon"\n', info)
        self.assertIn("RELEASE=22.3\n", info)
        self.assertTrue(info.endswith("GRUB_TITLE=Linux Mint 22.3 Cinnamon\n"))
        self.root.mint("MATE")
        self.assertIn('\nEDITION="MATE"\n', self.root.read("/etc/linuxmint/info"))

    def test_diversions(self) -> None:
        self.assertEqual(self.root.diversions(), {})
        divert = (
            "dpkg-divert --quiet --package p --no-rename --divert /usr/a.real --add /usr/a\n"
            "dpkg-divert --quiet --local --no-rename --divert /usr/b.distrib --add /usr/b"
        )
        self.root.install(build_deb(self.debs, "p", {"postinst": divert}))
        self.assertEqual(
            self.root.diversions(), {"/usr/a": ("/usr/a.real", "p"), "/usr/b": ("/usr/b.distrib", "LOCAL")}
        )

    def test_trigger_of_a_package_with_missing_dependencies(self) -> None:
        # Real packages depend on mint-meta-cinnamon, patch and others, which no fake root has. dpkg would leave their
        # triggers pending without a word, and `--configure -a` would end with "triggers looping".
        depends = "patch, caramos-x (>= 1.7.0~), caramos-y (= 3) | nobody, caramos-z (>> 1), given"
        listener = make_deb(
            self.debs,
            "listener",
            depends=depends,
            postinst='#!/bin/sh\necho "listener $1"\n',
            triggers="interest-noawait /usr/share/x/f\n",
        )
        result = self.root.install(listener, make_deb(self.debs, "given"))
        self.assertNotIn("dependency problems", result.stderr)
        for version in ("1", "2"):
            result = self.root.install(make_deb(self.debs, "owner", {"usr/share/x/f": version}, version=version))
            self.assertIn("listener triggered\n", result.stdout)
        self.assertEqual((self.root.status("listener"), self.root.status("patch")), ("ii", "un"))
        # The stand-in has no files, and the real package can still come later, as a new one.
        preinst = '#!/bin/sh\necho "patch $1"\n'
        real = make_deb(self.debs, "patch", {"usr/bin/patch": "x"}, preinst=preinst, depends="more")
        self.assertIn("patch install\n", self.root.install(real).stdout)
        self.root.purge("listener", "owner", "given", "patch")
        self.assertEqual(self.root.leftovers(), [])

    def test_unattended_keeps_the_persons_file(self) -> None:
        # Without UNATTENDED dpkg asks, and a test never waits for the terminal it was started from.
        for version, content in (("1", "one"), ("2", "two")):
            deb = make_deb(self.debs, "p", {"etc/p.conf": content}, version=version)
            if version == "1":
                self.root.install(deb)
                self.root.write("/etc/p.conf", "mine")
        result = self.root.dpkg("--install", str(deb))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("end of file on stdin", result.stderr)
        self.root.install(*FakeRoot.UNATTENDED, deb)
        self.assertEqual(self.root.read("/etc/p.conf"), "mine")
        self.assertEqual(self.root.read("/etc/p.conf.dpkg-dist"), "two")


class FailurePointTests(unittest.TestCase):
    """fakepkg.failpoints, and dpkg(fail_at=..., kill_at=...)."""

    # A script that does something before and after its failure points, in the way the composed scripts do.
    MOVES = 'for n in 1 2 3; do mv "$DPKG_ROOT/a$n" "$DPKG_ROOT/b$n"; done'

    def setUp(self) -> None:
        needs_dpkg_tools()
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.count = 0

    def root(self, **options: bool) -> FakeRoot:
        self.count += 1
        root = FakeRoot(self.tmp / f"root{self.count}", **options)
        self.addCleanup(root.close)
        for n in "123":
            root.write(f"/a{n}", n)
        return root

    def deb(self, **scripts: str) -> Path:
        self.count += 1
        folder = self.tmp / f"debs{self.count}"
        folder.mkdir()
        texts = {name: f"#!/bin/sh\nset -e\n{body}\n" for name, body in scripts.items()}
        return failpoints(make_deb(folder, "p", {"usr/share/p": "p"}, **texts), folder)

    def moved(self, root: FakeRoot) -> str:
        return "".join(n for n in "123" if (root.base / f"b{n}").exists())

    def test_failpoints_need_the_variable(self) -> None:
        root = self.root()
        postinst = self.MOVES + '\necho in-postinst "$1"'
        deb = self.deb(preinst="echo in-preinst", postinst=postinst, prerm="echo in-prerm")
        result = root.install(deb)
        self.assertIn("in-preinst\n", result.stdout)
        self.assertIn("in-postinst configure\n", result.stdout)
        self.assertEqual(root.status("p"), "ii")
        self.assertEqual(self.moved(root), "123")
        self.assertIn("in-prerm\n", root.purge("p").stdout)
        self.assertEqual(root.leftovers(), ["b1", "b2", "b3"])

    def test_every_script_has_failure_points(self) -> None:
        # Also a package without any script can fail at each point.
        root = self.root()
        deb = self.deb()
        for point, status in (("preinst", ""), ("unpack", ""), ("postinst", "iF")):
            with self.subTest(point=point):
                self.assertNotEqual(root.dpkg("--install", str(deb), fail_at=point).returncode, 0)
                self.assertEqual(root.status("p").removeprefix("un").removeprefix("in"), status)

    def test_fail_at_preinst(self) -> None:
        # Its last command: what the preinst does is done, and postrm abort-install has to undo it.
        for end in ("", "\nexit 0"):
            with self.subTest(end=end):
                root = self.root()
                deb = self.deb(preinst=self.MOVES + end, postrm='echo "postrm $1"')
                result = root.dpkg("--install", str(deb), fail_at="preinst")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.moved(root), "123")
                self.assertIn("postrm abort-install\n", result.stdout)
                self.assertFalse((root.base / "usr/share/p").exists())

    def test_fail_at_unpack(self) -> None:
        root = self.root()
        deb = self.deb(preinst="echo in-preinst", postrm='echo "postrm $1"')
        result = root.dpkg("--install", str(deb), fail_at="unpack")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("trying to overwrite", result.stderr)
        self.assertIn("in-preinst\n", result.stdout)
        self.assertIn("postrm abort-install\n", result.stdout)
        self.assertEqual(root.status("caramos-qa-blocker"), "")
        self.assertEqual(root.leftovers(), ["a1", "a2", "a3"])
        # The same on an upgrade, where version 1 already owns the file of the conflict.
        root.install(deb)
        result = root.dpkg("--install", str(deb), fail_at="unpack")
        self.assertIn("trying to overwrite", result.stderr)
        self.assertIn("postrm abort-upgrade\n", result.stdout)
        self.assertEqual(root.status("p"), "ii")
        self.assertEqual(root.status("caramos-qa-blocker"), "")
        with self.assertRaisesRegex(ValueError, "unpack"):
            root.dpkg("--configure", "-a", fail_at="unpack")

    def test_fail_at_postinst(self) -> None:
        root = self.root()
        deb = self.deb(postinst=self.MOVES)
        self.assertNotEqual(root.dpkg("--install", str(deb), fail_at="postinst").returncode, 0)
        self.assertEqual(root.status("p"), "iF")
        self.assertEqual(self.moved(root), "")
        self.assertEqual(root.dpkg("--configure", "-a").returncode, 0)
        self.assertEqual((root.status("p"), self.moved(root)), ("ii", "123"))

    def test_kill(self) -> None:
        for end in ("", "\nexit 0"):
            with self.subTest(end=end):
                root = self.root()
                deb = self.deb(preinst=self.MOVES + end, postrm='echo "postrm $1"')
                result = root.dpkg("--install", str(deb), fail_at="kill")
                self.assertEqual(result.returncode, harness.KILLED)
                self.assertEqual(self.moved(root), "123")
                self.assertNotIn("postrm", result.stdout)
                self.assertTrue(root.status("p").startswith("iH"), root.status("p"))
                # A machine that comes back after a power cut.
                self.assertEqual(root.dpkg("--configure", "-a").returncode, 0)
                for n in "123":
                    root.write(f"/a{n}", n)
                root.install(deb)
                self.assertEqual(root.status("p"), "ii")

    def test_points_that_nothing_would_reach_are_refused(self) -> None:
        # A sweep ends when dpkg ends by itself. Without a failure point in any script that is its first round, and the
        # test would be green and have proved nothing.
        folder = self.tmp / "plain"
        folder.mkdir()
        composed = str(composed_deb(folder, "p", {"etc/p.conf": "p"}))
        by_hand = str(make_deb(folder, "q", postinst="#!/bin/sh\nmv /nowhere /x\n"))
        root = self.root()
        cases: list[tuple[str, tuple[str, ...], dict[str, object]]] = [
            ("no value of fail_at", ("--install", composed), {"fail_at": "pre-inst"}),
            ("no value of fail_at", ("--install", composed), {"fail_at": "prerm"}),
            ("kill_at counts from 1", ("--install", composed), {"kill_at": 0}),
            ("kill_at counts from 1", ("--install", composed), {"kill_at": -1}),
            ("not both", ("--install", str(self.deb())), {"fail_at": "unpack", "kill_at": 1}),
            *[
                ("failpoints", ("--install", deb), points)
                for deb in (composed, by_hand)
                for points in (
                    *({"fail_at": point} for point in ("preinst", "kill", "unpack", "postinst")),
                    {"kill_at": 1},
                )
            ],
        ]
        for says, args, points in cases:
            with self.subTest(args=args[1].rpartition("/")[2], points=points):
                with self.assertRaisesRegex(ValueError, says):
                    root.dpkg(*args, **points)
        self.assertEqual(root.status("p"), "")
        self.assertEqual(root.status("caramos-qa-blocker"), "")

    def test_points_are_looked_for_in_the_installed_scripts(self) -> None:
        # Calls without a .deb run the scripts of dpkg's info folder.
        calls = (
            ("--configure", "p"),
            ("--configure", "-a"),
            ("--triggers-only", "-a"),
            ("--remove", "p"),
            ("--purge", "p"),
        )
        folder = self.tmp / "plain"
        folder.mkdir()
        composed = composed_deb(folder, "p", {"etc/p.conf": "p"})
        root = self.root()
        root.mint()
        root.dpkg("--unpack", str(composed))
        for args in calls:
            with self.subTest(args=args):
                with self.assertRaisesRegex(ValueError, "failpoints"):
                    root.dpkg(*args, kill_at=1)
        with self.assertRaisesRegex(ValueError, "failpoints"):
            root.dpkg("--configure", "-a", fail_at="postinst")

        root = self.root()
        root.mint()
        root.dpkg("--unpack", str(failpoints(composed, folder)))
        self.assertNotEqual(root.dpkg("--configure", "-a", fail_at="postinst").returncode, 0)
        self.assertEqual(root.status("p"), "iF")
        for args in calls:
            with self.subTest(args=args):
                self.assertEqual(root.dpkg(*args, kill_at=1000).returncode, 0)
        # Only an unpack runs a preinst.
        for point in ("preinst", "kill"):
            with self.assertRaisesRegex(ValueError, "a .deb"):
                root.dpkg("--configure", "-a", fail_at=point)

    def test_points_and_other_packages_in_one_call(self) -> None:
        folder = self.tmp / "plain"
        folder.mkdir()
        composed = [composed_deb(folder, "p", {"etc/p.conf": v}, version=v) for v in "12"]
        listener = 'if [ "$1" = triggered ]; then mv "$DPKG_ROOT/a1" "$DPKG_ROOT/b1"; fi'
        owner = [make_deb(folder, "owner", {"usr/share/x/f": v}, version=v) for v in "12"]
        root = self.root()
        root.mint()
        # The owner of a patched file has no failure points; the trigger that it fires runs a script that has them.
        fake = make_deb(
            folder, "q", postinst=f"#!/bin/sh\nset -e\n{listener}\n", triggers="interest-noawait /usr/share/x/f\n"
        )
        root.install(failpoints(fake, folder), owner[0])
        self.assertEqual(self.moved(root), "")
        self.assertEqual(root.dpkg("--install", str(owner[1]), kill_at=1).returncode, harness.KILLED)
        # One of ours without them is a forgotten one, whatever else is in the call or on the machine.
        with self.assertRaisesRegex(ValueError, r"\bp\b.*failpoints"):
            root.dpkg("--install", str(composed[0]), str(failpoints(owner[1], folder)), kill_at=1)
        root = self.root()
        root.mint()
        root.install(failpoints(composed[0], folder))
        with self.assertRaisesRegex(ValueError, r"\bp\b.*failpoints"):
            root.dpkg("--install", str(composed[1]), kill_at=1)

    def test_sweep_over_an_owners_update(self) -> None:
        # The call names only the owner of a patched file; the script that is to die is ours, run by the trigger.
        folder = self.tmp / "plain"
        folder.mkdir()
        moves = f'if [ "$1" = triggered ]; then {self.MOVES}; fi\n'
        areas = {"20-a.postinst": moves, "20-a.triggers": "interest-noawait /usr/share/x/f\n"}
        ours = composed_deb(folder, "ours", areas=areas)
        other = composed_deb(folder, "other")
        owner = [make_deb(folder, "owner", {"usr/share/x/f": v}, version=v) for v in "12"]

        kills = 0
        while True:
            root = self.root()
            root.mint()
            root.install(failpoints(ours, folder), owner[0])
            result = root.dpkg("--install", str(owner[1]), kill_at=kills + 1)
            self.assertEqual(self.moved(root), "123"[:kills])
            if result.returncode != harness.KILLED:
                break
            kills += 1
        self.assertEqual((result.returncode, kills), (0, 3))

        # Ours went without failpoints(): the points of another package do not make up for it, and the message names
        # ours, not the owner, whose points would change nothing.
        for name, installed, update in (
            ("nobody has points", (ours,), owner[1]),
            ("the owner has points", (ours,), failpoints(owner[1], folder)),
            ("another one of ours has points", (ours, failpoints(other, folder)), owner[1]),
        ):
            with self.subTest(name):
                root = self.root()
                root.mint()
                root.install(*installed, owner[0])
                with self.assertRaisesRegex(ValueError, r"failure points in the installed ours: .*failpoints"):
                    root.dpkg("--install", str(update), kill_at=1)

    def test_an_upgrade_runs_scripts_of_both_versions(self) -> None:
        # prerm upgrade and postrm upgrade are the old version's: without points a kill in them is not counted.
        folder = self.tmp / "plain"
        folder.mkdir()
        areas = {"20-a.prerm": f'if [ "$1" = upgrade ]; then {self.MOVES}; fi\n'}
        old, new = (composed_deb(folder, "p", version=v, areas=areas) for v in "12")
        root = self.root()
        root.mint()
        root.install(old)
        with self.assertRaisesRegex(ValueError, r"failure points in the installed p: .*failpoints"):
            root.dpkg("--install", str(failpoints(new, folder)), kill_at=1)
        # A failure in the new preinst or postinst asks nothing of the old version.
        self.assertNotEqual(root.dpkg("--install", str(failpoints(new, folder)), fail_at="preinst").returncode, 0)
        root = self.root()
        root.mint()
        root.install(failpoints(old, folder))
        result = root.dpkg("--install", str(failpoints(new, folder)), kill_at=2)
        self.assertEqual((result.returncode, self.moved(root)), (harness.KILLED, "1"))

    def kill_in_a_postinst(self, postinst: str, kill_at: int) -> tuple[int, str]:
        """The exit status of dpkg, and which files were moved."""
        root = self.root()
        result = root.dpkg("--install", str(self.deb(postinst=postinst)), kill_at=kill_at)
        self.assertFalse(list((root.base / "tmp").iterdir()))
        return result.returncode, self.moved(root)

    def test_kill_at_counts(self) -> None:
        for kill_at, expected in ((1, (harness.KILLED, "")), (2, (harness.KILLED, "1")), (4, (0, "123"))):
            with self.subTest(kill_at=kill_at):
                self.assertEqual(self.kill_in_a_postinst(self.MOVES, kill_at), expected)

    def test_kill_at_counts_every_command(self) -> None:
        # The commands that change a file of another package, in the order below; reading a diversion does not count.
        postinst = """
            cd "$DPKG_ROOT/"
            step() { echo "$1" >> steps; }
            step start
            cp a1 c1; step cp
            ln -s a1 l1; step ln
            rm a3; step rm
            patch --version > /dev/null; step patch
            LC_ALL=C dpkg-divert --list > /dev/null
            if dpkg-divert --listpackage /usr/z > /dev/null; then :; fi
            x=$(dpkg-divert --truename /usr/z)
            dpkg-divert --quiet --package p --no-rename --divert /usr/z.real --add /usr/z; step add
            dpkg-divert --quiet --package p --no-rename --remove /usr/z; step remove
            echo "dpkg-divert --add is only a word here"
        """
        steps = ["start", "cp", "ln", "rm", "patch", "add", "remove"]
        for kill_at in range(1, len(steps) + 1):
            with self.subTest(kill_at=kill_at):
                root = self.root()
                result = root.dpkg("--install", str(self.deb(postinst=postinst)), kill_at=kill_at)
                self.assertEqual(result.returncode, 0 if kill_at == len(steps) else harness.KILLED, result.stderr)
                self.assertEqual(root.read("/steps").split(), steps[:kill_at])

    def assert_nothing_lives_on(self, postinst: str) -> None:
        """Killed at the second move, the postinst has moved one file, and no part of it goes on. The call ends only
        when every process of it has (WAIT_FOR_ALL), so what a part that lives on would do is done by then."""
        root = self.root()
        result = root.dpkg("--install", str(self.deb(postinst=postinst)), kill_at=2)
        self.assertEqual((result.returncode, self.moved(root)), (harness.KILLED, "1"))
        self.assertNotRegex(result.stdout, "outer|after")

    def test_kill_at_reaches_a_subshell(self) -> None:
        # In a subshell $$ is the script's number: killing dpkg and $$ alone lets the subshell run on to its end.
        self.assert_nothing_lives_on(f"( {self.MOVES} )\necho after")

    def test_kill_at_reaches_nested_subshells(self) -> None:
        # A fragment runs in a subshell already, so its own $( ), pipe or ( ) is one level more: killing the process
        # that would run the command, dpkg and $$ would let the level between them run on.
        for postinst in (
            f"( ( {self.MOVES} ) || true; echo outer )\necho after",
            f"( x=$( {self.MOVES} ) || true; echo outer )\necho after",
            f"( echo x | while read -r _; do {self.MOVES}; done || true; echo outer )\necho after",
        ):
            with self.subTest(postinst=postinst):
                self.assert_nothing_lives_on(postinst)

    def test_kill_at_under_strace(self) -> None:
        root = self.root(traced=True)
        result = root.dpkg("--install", str(self.deb(postinst=f"( {self.MOVES} )\necho after")), kill_at=2)
        self.assertEqual((result.returncode, self.moved(root)), (harness.KILLED, "1"))
        self.assertEqual(root.outside(root.writes), [])


class NoCallWaitsForEverTests(unittest.TestCase):
    """fakeroot ends its server as soon as its command ends. A program that starts after that makes the server's message
    queues and semaphore anew and waits for an answer for ever; with dpkg's stderr still open the call never ended. On
    GitHub's runners that program was needrestart's status-logger, which dpkg starts and does not wait for."""

    # Under fakeroot: the key of the server's queues, to look for them after the call.
    WRITE_KEY = 'echo "$FAKEROOTKEY" > "$DPKG_ROOT/tmp/key"'
    # A daemon that is still starting when fakeroot ends dies by itself now and then, and then none is left to be found:
    # libfakeroot ends a program whose server goes away in the middle of a question (seen on 26.04, 1 of 60 under load).
    STARTED = "sleep 1"

    def setUp(self) -> None:
        needs_dpkg_tools()
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def root(self, name: str, **options: bool) -> FakeRoot:
        root = FakeRoot(self.tmp / name, **options)
        self.addCleanup(root.close)
        return root

    def assert_nothing_left(self, root: FakeRoot) -> None:
        self.assertEqual(root.processes(), [])
        key = int(root.read("/tmp/key"))
        self.assertEqual(harness.ipc_keys() & set(harness.fakeroot_ipc_keys(key)), set())

    def test_a_hook_that_outlives_dpkg_is_waited_for(self) -> None:
        # The hook of the runner, slowed down: it goes on when dpkg closes its pipe, and then starts a program.
        for options in ({}, {"traced": True}):
            with self.subTest(**options):
                root = self.root(f"hook{len(options)}", **options)
                late = (
                    "import sys, time, os; sys.stdin.buffer.read(); time.sleep(1); "
                    f'os.execv("/bin/sh", ["sh", "-c", "touch {root.base}/tmp/late"])'
                )
                (root.home / ".dpkg.cfg").write_text(f"status-logger=exec python3 -c '{late}'\n", encoding="utf-8")
                deb = build_deb(self.tmp, f"p{len(options)}", {"postinst": f"{self.WRITE_KEY}\nsleep 1"})
                with mock.patch.object(harness, "CALL_LIMIT", 30):
                    root.install(deb)
                self.assertTrue((root.base / "tmp/late").exists())
                self.assert_nothing_left(root)

    def test_a_call_that_does_not_end_is_ended(self) -> None:
        for options in ({}, {"traced": True}):
            with self.subTest(**options):
                root = self.root(f"stuck{len(options)}", **options)
                stuck = f"{self.WRITE_KEY}\nsleep 1000 > /dev/null 2>&1 &\nsleep 2000"
                deb = build_deb(self.tmp, f"stuck{len(options)}", {"postinst": stuck})
                with mock.patch.object(harness, "CALL_LIMIT", 8 if options else 4):
                    with self.assertRaises(AssertionError) as caught:
                        root.install(deb)
                message = str(caught.exception)
                self.assertRegex(message, r"did not end within [48] s")
                self.assertIn(f"--install {deb}", message)
                for command in ("dpkg", "sleep 1000", "sleep 2000", "faked"):
                    self.assertRegex(message, rf"(?m)^ +\d+ .*{command}")
                self.assert_nothing_left(root)
                # The root can be used again.
                self.assertEqual(root.dpkg("--configure", "--pending", "--no-act").returncode, 0)

    def test_a_process_without_the_environment_is_ended_too(self) -> None:
        root = self.root("bare-environment")
        deb = build_deb(self.tmp, "bare", {"postinst": f"{self.WRITE_KEY}\nenv -i sleep 1000 &\nsleep 2000"})
        with mock.patch.object(harness, "CALL_LIMIT", 4):
            with self.assertRaisesRegex(AssertionError, r"sleep 1000(?s:.*)sleep 2000"):
                root.install(deb)
        self.assert_nothing_left(root)

    def test_a_daemon_left_running_fails_the_call(self) -> None:
        # All its descriptors closed, as a daemon does: WAIT_FOR_ALL has nothing to wait for. A traced call needs no
        # check of its own: strace -f waits for the daemon, so CALL_LIMIT ends it.
        root = self.root("daemon")
        daemon = f"{self.WRITE_KEY}\nsleep 1000 < /dev/null > /dev/null 2>&1 8>&- &\n{self.STARTED}"
        deb = build_deb(self.tmp, "daemon", {"postinst": daemon})
        with self.assertRaisesRegex(AssertionError, r"left these processes running(?s:.*)sleep 1000"):
            root.install(deb)
        self.assert_nothing_left(root)

    def test_a_daemon_without_the_environment_fails_the_call_too(self) -> None:
        # Nothing in /proc but its session says that it is this call's.
        root = self.root("bare-daemon")
        daemon = f"{self.WRITE_KEY}\nenv -i sleep 1000 < /dev/null > /dev/null 2>&1 8>&- &\n{self.STARTED}"
        deb = build_deb(self.tmp, "bare-daemon", {"postinst": daemon})
        with self.assertRaisesRegex(AssertionError, r"left these processes running(?s:.*)sleep 1000"):
            root.install(deb)
        self.assert_nothing_left(root)

    def test_an_interrupted_call_leaves_nothing(self) -> None:
        # Ctrl+C, while dpkg runs.
        def interrupt(*_: object) -> None:
            raise KeyboardInterrupt

        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, interrupt))
        root = self.root("interrupted")
        deb = build_deb(self.tmp, "interrupted", {"postinst": f"{self.WRITE_KEY}\nsleep 1000"})
        signal.alarm(4)
        with self.assertRaises(KeyboardInterrupt):
            root.install(deb)
        self.assert_nothing_left(root)

    def test_nothing_is_left_after_a_call(self) -> None:
        moves = 'cd "$DPKG_ROOT/tmp"; touch a b; mv a c; ( mv b d; ls > /dev/null ); ls > /dev/null'
        scripts = {name: f"{self.WRITE_KEY}\n{moves}" for name in ("preinst", "postinst", "prerm")}
        deb = failpoints(build_deb(self.tmp, "p", scripts), self.tmp)
        for name, points, ends in (
            ("whole", {}, 0),
            ("failed", {"fail_at": "postinst"}, 1),
            ("killed-in-preinst", {"fail_at": "kill"}, harness.KILLED),
            ("killed", {"kill_at": 1}, harness.KILLED),
            ("killed-in-a-subshell", {"kill_at": 2}, harness.KILLED),
        ):
            for traced in (False, True):
                with self.subTest(name, traced=traced):
                    root = self.root(f"{name}-{traced}", traced=traced)
                    self.assertEqual(root.dpkg("--install", str(deb), **points).returncode, ends)
                    self.assert_nothing_left(root)


class NeedrestartLinesTests(unittest.TestCase):
    """needrestart's hook cannot write in /run on GitHub's runners and says so on dpkg's stderr.

    A runner has the real hook, and it runs in these tests too, next to dpkg. Its touch writes a message in several
    pieces, so two programs that speak at once give one mixed line, which no filter knows. So the hook never runs twice,
    and the postinst speaks after it."""

    # The hook says all it has to say when it starts and when the package is unpacked, before the postinst runs.
    HOOK_WAIT = f"if [ -x {NEEDRESTART_PROGRAM} ]; then sleep 2; fi"

    HOOK_LINES = (
        "mkdir: cannot create directory '/run/needrestart': Permission denied",
        "mkdir: cannot create directory ‘/run/needrestart’: Permission denied",
        "touch: cannot touch '/run/needrestart/unpacked': Permission denied",
        "touch: cannot touch '/run/needrestart/errored': No such file or directory",
    )
    OTHER_LINES = (
        "touch: cannot touch '/run/needrestart.conf': Permission denied",
        "touch: cannot touch '/run/other/unpacked': Permission denied",
        "mkdir: cannot create directory ‘/run/needrestart.d’: Permission denied",
        "rm: cannot remove '/run/needrestart/unpacked': Permission denied",
        "p: touch: cannot touch '/run/needrestart/unpacked': Permission denied",
    )

    def stderr(self, hook: str | None, lines: tuple[str, ...], **options: bool) -> list[str]:
        """dpkg's stderr as a test gets it, when a postinst writes the lines; `hook` is a status-logger of the host."""
        needs_dpkg_tools()
        with tempfile.TemporaryDirectory(prefix="caramos-desktop-root-") as tmp:
            root = FakeRoot(Path(tmp) / "root", **options)
            self.addCleanup(root.close)
            if hook is not None and hook not in dpkg_hook_commands(root.home):
                (root.home / ".dpkg.cfg").write_text(f"status-logger={hook}\n", encoding="utf-8")
            text = "\n".join(lines)
            deb = build_deb(Path(tmp), "p", {"postinst": f"{self.HOOK_WAIT}\ncat >&2 <<'END'\n{text}\nEND"})
            return root.install(deb).stderr.splitlines()

    def test_only_the_hooks_own_lines_are_left_out(self) -> None:
        lines = tuple(line for pair in zip(self.OTHER_LINES, (*self.HOOK_LINES, "end"), strict=True) for line in pair)
        for options in ({}, {"traced": True}):
            with self.subTest(**options):
                self.assertEqual(self.stderr(NEEDRESTART_HOOK, lines, **options), [*self.OTHER_LINES, "end"])

    def test_without_the_hook_every_line_stays(self) -> None:
        # On a computer that has the real hook, as GitHub's runners do, its own lines come on top.
        with mock.patch.object(harness, "dpkg_hook_commands", return_value=frozenset()):
            lines = self.stderr(None, self.HOOK_LINES)
        for line in self.HOOK_LINES:
            with self.subTest(line=line):
                self.assertIn(line, lines)


class LeftoversTests(unittest.TestCase):
    def test_lists_links_directories_and_home(self) -> None:
        with tempfile.TemporaryDirectory(prefix="caramos-desktop-root-") as tmp:
            root = FakeRoot(Path(tmp))
            self.addCleanup(root.close)
            # dpkg's own records are the fake root's skeleton, not leftovers.
            (root.admindir / "info/x.list").write_text("/.\n", encoding="utf-8")
            (root.base / "var/log/dpkg.log").write_text("", encoding="utf-8")
            (root.base / "etc").mkdir()
            (root.base / "etc/caramos-link").symlink_to("/usr/share/caramos/nowhere")
            (root.base / "usr/share/caramos").mkdir(parents=True)
            (root.home / ".leftover").write_text("", encoding="utf-8")
            self.assertEqual(
                root.leftovers(),
                ["etc", "etc/caramos-link", "usr", "usr/share", "usr/share/caramos", "~/.leftover"],
            )


class TracedTests(unittest.TestCase):
    """FakeRoot(traced=True) checks under strace, after every dpkg call, that nothing was written outside it."""

    def setUp(self) -> None:
        needs_dpkg_tools()
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.root = FakeRoot(Path(tmp.name), traced=True)
        self.addCleanup(self.root.close)
        outside = tempfile.TemporaryDirectory(prefix="caramos-desktop-outside-")
        self.addCleanup(outside.cleanup)
        # Resolved, as strace prints the directory behind a descriptor.
        self.outside = Path(outside.name).resolve()
        debs = tempfile.TemporaryDirectory(prefix="caramos-desktop-debs-")
        self.addCleanup(debs.cleanup)
        self.debs = Path(debs.name)

    def test_write_to_home_is_outside(self) -> None:
        deb = build_deb(self.debs, "caramos-home-writer", {"postinst": 'touch "$HOME/written-by-postinst"'})
        with self.assertRaisesRegex(AssertionError, "written-by-postinst"):
            self.root.install(deb)

    def test_purge_is_traced(self) -> None:
        target = self.outside / "written-by-postrm"
        deb = build_deb(
            self.debs, "caramos-purge-writer", {"postrm": f'if [ "$1" = purge ]; then touch "{target}"; fi'}
        )
        self.root.install(deb)
        self.assertTrue(self.root.writes, "strace saw no writing call")
        with self.assertRaisesRegex(AssertionError, "written-by-postrm"):
            self.root.purge("caramos-purge-writer")

    def test_failed_call_is_traced_too(self) -> None:
        # The abort tests of phase 2 make a script fail on purpose; what it wrote before failing is still checked.
        target = self.outside / "written-by-preinst"
        deb = failpoints(build_deb(self.debs, "caramos-abort-writer", {"preinst": f'touch "{target}"'}), self.debs)
        with self.assertRaisesRegex(AssertionError, "written-by-preinst"):
            self.root.dpkg("--install", str(deb), fail_at="preinst")

    def install_outside_writer(self, name: str, postinst: str) -> list[str]:
        """Install a package whose postinst runs `postinst`; the paths outside the fake root that the check saw."""
        deb = build_deb(self.debs, name, {"postinst": postinst})
        with self.assertRaisesRegex(AssertionError, "wrote outside the fake root"):
            self.root.install(deb)
        return self.root.outside(self.root.writes)

    def test_relative_write_outside_is_seen(self) -> None:
        outside = self.install_outside_writer("caramos-relative-writer", f'cd "{self.outside}" && : > x')
        self.assertIn(f"{self.outside}/x", outside)

    def test_dirfd_write_outside_is_seen(self) -> None:
        script = (
            "python3 -c 'import os; "
            f'os.open("x", os.O_WRONLY | os.O_CREAT, dir_fd=os.open("{self.outside}", os.O_RDONLY))\''
        )
        self.assertIn(f"{self.outside}/x", self.install_outside_writer("caramos-dirfd-writer", script))

    def test_rmdir_outside_is_seen(self) -> None:
        # Relative, in a child of the shell that changed directory: the cwd of each pid is followed.
        (self.outside / "d").mkdir()
        outside = self.install_outside_writer("caramos-rmdir-writer", f'cd "{self.outside}" && rmdir d')
        self.assertIn(f"{self.outside}/d", outside)
        self.assertFalse((self.outside / "d").exists())

    def test_truncate_outside_is_seen(self) -> None:
        (self.outside / "f").write_text("kept\n", encoding="utf-8")
        outside = self.install_outside_writer("caramos-truncate-writer", f'truncate -s0 "{self.outside}/f"')
        self.assertIn(f"{self.outside}/f", outside)

    def test_chown_outside_is_seen(self) -> None:
        (self.outside / "f").write_text("", encoding="utf-8")
        outside = self.install_outside_writer("caramos-chown-writer", f'chown "$(id -u)" "{self.outside}/f"')
        self.assertIn(f"{self.outside}/f", outside)

    def python_outside_writer(self, name: str, code: str) -> list[str]:
        """Like install_outside_writer, for Python `code` run on {self.outside}/f, opened read-only as `fd` so that only
        the call under test writes."""
        (self.outside / "f").write_text("", encoding="utf-8")
        script = f"python3 -c 'import os; path = \"{self.outside}/f\"; fd = os.open(path, os.O_RDONLY); {code}'"
        return self.install_outside_writer(name, script)

    def test_fchown_outside_is_seen(self) -> None:
        outside = self.python_outside_writer("caramos-fchown-writer", "os.fchown(fd, os.getuid(), -1)")
        self.assertIn(f"{self.outside}/f", outside)

    def test_fchmod_outside_is_seen(self) -> None:
        outside = self.python_outside_writer("caramos-fchmod-writer", "os.fchmod(fd, 0o644)")
        self.assertIn(f"{self.outside}/f", outside)

    def test_utimensat_outside_is_seen(self) -> None:
        outside = self.python_outside_writer("caramos-utimensat-writer", "os.utime(path)")
        self.assertIn(f"{self.outside}/f", outside)

    def test_fchmodat2_outside_is_seen(self) -> None:
        # glibc 2.39 (noble) makes fchmodat(..., AT_SYMLINK_NOFOLLOW) the fchmodat2 system call: chmod -h, lchmod.
        outside = self.python_outside_writer(
            "caramos-fchmodat2-writer", "os.chmod(path, 0o644, follow_symlinks=False)"
        )
        self.assertIn(f"{self.outside}/f", outside)

    def test_failure_message_has_stderr(self) -> None:
        # dpkg refuses the command line before it locks its database, so nothing is written at all.
        deb = build_deb(self.debs, "caramos-refused", {})
        with self.assertRaises(AssertionError) as caught:
            self.root.dpkg("--install", "--no-such-option", str(deb))
        self.assertIn("unknown option --no-such-option", str(caught.exception))

    def test_writes_inside_pass(self) -> None:
        deb = build_deb(self.debs, "caramos-rooted-writer", {"postinst": 'touch "$DPKG_ROOT/tmp/rooted"'})
        self.root.install(deb)
        self.assertIn(f"{self.root.base}/tmp/rooted", self.root.writes)


class StraceAvailabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_skips_without_strace_on_a_workstation(self) -> None:
        with (
            mock.patch.object(harness, "ptrace_blocked", return_value="strace is not installed"),
            mock.patch.dict(os.environ),
        ):
            os.environ.pop("CI", None)
            with self.assertRaises(unittest.SkipTest):
                FakeRoot(self.base, traced=True)

    def test_fails_without_strace_in_ci(self) -> None:
        # In CI a skip would hide the P0 check MS-19 behind a green job.
        with (
            mock.patch.object(harness, "ptrace_blocked", return_value="strace is not installed"),
            mock.patch.dict(os.environ, {"CI": "true"}),
        ):
            with self.assertRaisesRegex(AssertionError, "strace is not installed"):
                FakeRoot(self.base, traced=True)


class FakerootAvailabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        which = shutil.which
        self.no_fakeroot = mock.patch.object(
            harness.shutil, "which", side_effect=lambda name, path=None: None if name == "fakeroot" else which(name)
        )

    def test_skips_without_fakeroot_on_a_workstation(self) -> None:
        with self.no_fakeroot, mock.patch.dict(os.environ):
            os.environ.pop("CI", None)
            with self.assertRaises(unittest.SkipTest):
                FakeRoot(self.base, traced=True)

    def test_fails_without_fakeroot_in_ci(self) -> None:
        with self.no_fakeroot, mock.patch.dict(os.environ, {"CI": "true"}):
            with self.assertRaisesRegex(AssertionError, "fakeroot"):
                FakeRoot(self.base, traced=True)


class BuiltDebsAvailabilityTests(unittest.TestCase):
    """debs() and ota_deb() skip when `make test` did not give the .deb files, and fail in CI instead."""

    def test_skip_on_a_workstation(self) -> None:
        for find in (harness.debs, harness.ota_deb):
            with self.subTest(find=find.__name__), mock.patch.dict(os.environ):
                for name in ("CI", harness.DEBS_VARIABLE, harness.OTA_DEB_VARIABLE):
                    os.environ.pop(name, None)
                with self.assertRaises(unittest.SkipTest):
                    find()

    def test_fail_in_ci(self) -> None:
        for find, variable in ((harness.debs, harness.DEBS_VARIABLE), (harness.ota_deb, harness.OTA_DEB_VARIABLE)):
            with self.subTest(find=find.__name__), mock.patch.dict(os.environ, {"CI": "true"}):
                os.environ.pop(variable, None)
                try:
                    find()
                except unittest.SkipTest as skip:  # caught here, or the subtest would only be counted as skipped
                    self.fail(f"skipped in CI: {skip}")
                except AssertionError as error:
                    self.assertIn(f"{variable} is not set", str(error))
                else:
                    self.fail(f"{find.__name__}() returned without {variable}")


class WrittenPathsTests(unittest.TestCase):
    def test_link_targets_and_sources_are_not_written(self) -> None:
        trace = "\n".join(
            (
                '12 symlink("/etc/caramos/identity/os-release", "/r/usr/lib/os-release.dpkg-new") = 0',
                '12 symlinkat("/etc/alternatives/x", AT_FDCWD, "/r/usr/bin/x.dpkg-tmp") = 0',
                '12 link("/etc/passwd", "/r/x") = 0',
                '12 linkat(AT_FDCWD, "/etc/group", AT_FDCWD, "/r/y", 0) = 0',
            )
        )
        self.assertEqual(
            written_paths(trace), ["/r/usr/lib/os-release.dpkg-new", "/r/usr/bin/x.dpkg-tmp", "/r/x", "/r/y"]
        )

    def test_rename_writes_both_paths(self) -> None:
        trace = "\n".join(
            (
                '12 rename("/r/a", "/r/b") = 0',
                '[pid 13] renameat(AT_FDCWD, "/r/c", AT_FDCWD, "/r/d") = 0',
                '13 renameat2(AT_FDCWD, "/r/e", AT_FDCWD, "/r/f", RENAME_NOREPLACE) = 0',
            )
        )
        self.assertEqual(written_paths(trace), ["/r/a", "/r/b", "/r/c", "/r/d", "/r/e", "/r/f"])

    def test_openat_counts_only_when_writing(self) -> None:
        trace = "\n".join(
            (
                '12 openat(AT_FDCWD, "/etc/ld.so.cache", O_RDONLY|O_CLOEXEC) = 3',
                '12 openat(AT_FDCWD, "/r/var/lib/dpkg/status-new", O_WRONLY|O_CREAT|O_TRUNC, 0666) = 8',
                '12 openat(AT_FDCWD, "/r/var/lib/dpkg/lock", O_RDWR|O_CREAT|O_TRUNC, 0660) = 4',
                '12 openat(AT_FDCWD, "/r/var/log/dpkg.log", O_WRONLY|O_APPEND <unfinished ...>',
            )
        )
        self.assertEqual(
            written_paths(trace), ["/r/var/lib/dpkg/status-new", "/r/var/lib/dpkg/lock", "/r/var/log/dpkg.log"]
        )


    def test_new_calls_are_traced(self) -> None:
        trace = "\n".join(
            (
                '12 rmdir("/r/d") = 0',
                '12 truncate("/r/t", 0) = 0',
                '12 ftruncate(3</r/ft>, 0) = 0',
                '12 chown("/r/c", 0, 0) = 0',
                '12 lchown("/r/l", 0, 0) = 0',
                '12 fchownat(AT_FDCWD</>, "/r/fc", 0, 0, 0) = 0',
                '12 fchownat(4</r/empty>, "", 0, 0, AT_EMPTY_PATH) = 0',
                '12 fchown(3</r/fo>, 0, -1) = 0',
                '12 fchmod(3</r/fm>, 0644) = 0',
                '12 utimensat(AT_FDCWD</>, "/r/u", NULL, 0) = 0',
                '12 utimensat(3</r/fu>, NULL, NULL, 0) = 0',
                '12 fchmodat2(AT_FDCWD</>, "/r/m2", 0644, AT_SYMLINK_NOFOLLOW) = 0',
            )
        )
        self.assertEqual(
            written_paths(trace),
            ["/r/d", "/r/t", "/r/ft", "/r/c", "/r/l", "/r/fc", "/r/empty", "/r/fo", "/r/fm", "/r/u", "/r/fu", "/r/m2"],
        )

    def test_descriptors_resolve_relative_paths(self) -> None:
        trace = "\n".join(
            (
                '12 openat(AT_FDCWD</h/cwd>, "a", O_WRONLY|O_CREAT|O_TRUNC, 0666) = 3</h/cwd/a>',
                '12 openat(3</h/dir>, "b", O_WRONLY|O_CREAT|O_CLOEXEC, 0777) = 4</h/dir/b>',
                '12 unlinkat(5</h/we\\76ird \\"d>, "c", 0) = 0',
                '12 renameat2(AT_FDCWD</h>, "e", 6</r>, "f", RENAME_NOREPLACE) = 0',
                '12 symlinkat("/etc/x", 7</h/links>, "g") = 0',
            )
        )
        self.assertEqual(
            written_paths(trace),
            ["/h/cwd/a", "/h/dir/b", '/h/we\\76ird \\"d/c', "/h/e", "/r/f", "/h/links/g"],
        )

    def test_mkdir_above_the_root_makes_nothing(self) -> None:
        # Such a folder exists. Anything else done to it counts, and so does a mkdir next to the root.
        trace = """\
12 mkdirat(AT_FDCWD</x>, "/", 0755) = -1 EEXIST (File exists)
12 mkdirat(AT_FDCWD</x>, "/tmp", 0755) = -1 EEXIST (File exists)
12 mkdir("/tmp", 0755 <unfinished ...>
12 <... mkdir resumed>) = -1 EEXIST (File exists)
12 mkdirat(AT_FDCWD</x>, "/tmp/r/var", 0755) = 0
12 mkdirat(AT_FDCWD</x>, "/tmp/other", 0755) = -1 EEXIST (File exists)
12 chmod("/tmp", 0755) = -1 EPERM (Operation not permitted)
"""
        self.assertEqual(written_paths(trace)[:3], ["/", "/tmp", "/tmp"])
        kept = without_mkdir_above(trace, Path("/tmp/r"))
        self.assertEqual(written_paths(kept), ["/tmp/r/var", "/tmp/other", "/tmp"])
        # A relative name is one of the process's own folder, never of the root.
        escape = '12 chdir("/else/a/b") = 0\n12 mkdir("../../mid", 0777) = 0\n'
        self.assertEqual(written_paths(without_mkdir_above(escape, Path("/tmp/mid/r"))), ["/else/mid"])

    def test_cwd_is_followed_per_pid(self) -> None:
        trace = "\n".join(
            (
                '10 mkdir("a", 0777) = 0',
                '10 chdir("/h") = 0',
                '10 chdir("/nowhere") = -1 ENOENT (No such file or directory)',
                '10 mkdir("b", 0777) = 0',
                '10 vfork( <unfinished ...>',
                # The child runs before its parent's vfork returns, in the directory the parent was in.
                '11 rmdir("c") = 0',
                '11 chdir("sub") = 0',
                '11 unlink("d") = 0',
                '10 <... vfork resumed>) = 11',
                '10 creat("e", 0666) = 3</h/e>',
                '10 clone(child_stack=NULL, flags=SIGCHLD) = 12',
                '10 chdir("/r") = 0',
                '12 chmod("f", 0644) = 0',
                '10 fchdir(3</h/sub>) = 0',
                '10 rename("../g", "h") = 0',
            )
        )
        self.assertEqual(
            written_paths(trace, cwd="/start"),
            ["/start/a", "/h/b", "/h/c", "/h/sub/d", "/h/e", "/h/f", "/h/g", "/h/sub/h"],
        )

    def test_dot_dot_is_resolved(self) -> None:
        trace = '12 openat(AT_FDCWD</r>, "../outside/x", O_WRONLY|O_CREAT, 0666) = 3</outside/x>'
        self.assertEqual(written_paths(trace), ["/outside/x"])
        self.assertEqual(written_paths('12 mkdir("/r/../y", 0777) = 0'), ["/y"])


class HookProcessesTests(unittest.TestCase):
    TRACE = "\n".join(
        (
            '10 clone(child_stack=NULL, flags=SIGCHLD) = 11',
            f'11 execve("/usr/local/bin/sh", ["sh", "-c", "--", "{NEEDRESTART_HOOK}"], 0x1 <unfinished ...>',
            '11 <... execve resumed>) = -1 ENOENT (No such file or directory)',
            f'11 execve("/usr/bin/sh", ["sh", "-c", "--", "{NEEDRESTART_HOOK}"], 0x1) = 0',
            '11 clone(child_stack=NULL, flags=SIGCHLD <unfinished ...>',
            '12 mkdir("/run/needrestart", 0755) = -1 EACCES (Permission denied)',
            '11 <... clone resumed>, child_tidptr=0x7f) = 12',
            '11 openat(AT_FDCWD, "/run/needrestart/unpacked", O_WRONLY|O_CREAT|O_APPEND, 0666) = -1 EACCES',
            '10 clone(child_stack=NULL, flags=SIGCHLD) = 13',
            '13 execve("/r/var/lib/dpkg/info/caramos-branding.postinst", ["/r/var/lib/dpkg/info/caramos-bran'
            'ding.postinst", "configure", ""], 0x1 /* 9 vars */) = 0',
            '13 clone(child_stack=NULL, flags=SIGCHLD) = 14',
            '14 execve("/usr/bin/sh", ["sh", "-c", "touch /etc/x"], 0x1 /* 9 vars */) = 0',
            '14 openat(AT_FDCWD, "/etc/x", O_WRONLY|O_CREAT|O_NOCTTY|O_NONBLOCK, 0666) = 3',
            '10 openat(AT_FDCWD, "/r/var/lib/dpkg/status-new", O_WRONLY|O_CREAT|O_TRUNC, 0666) = 8',
        )
    )
    HOOKS = frozenset((NEEDRESTART_HOOK,))

    def test_hook_and_its_children_only(self) -> None:
        self.assertEqual(hook_processes(self.TRACE, self.HOOKS), frozenset(("11", "12")))

    def test_writes_of_maintainer_scripts_stay(self) -> None:
        paths = written_paths(self.TRACE, hook_processes(self.TRACE, self.HOOKS))
        self.assertEqual(paths, ["/etc/x", "/r/var/lib/dpkg/status-new"])

    def test_no_hooks_no_exclusion(self) -> None:
        self.assertEqual(hook_processes(self.TRACE, frozenset()), frozenset())

    def test_escaped_command(self) -> None:
        trace = '20 execve("/usr/bin/sh", ["sh", "-c", "if [ -x \\"$X\\" ]; then x; fi"], 0x1) = 0'
        self.assertEqual(hook_processes(trace, frozenset(('if [ -x "$X" ]; then x; fi',))), frozenset(("20",)))


class DpkgHookCommandsTests(unittest.TestCase):
    def test_reads_the_files_dpkg_reads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config, home = Path(tmp, "etc-dpkg"), Path(tmp, "home")
            (config / "dpkg.cfg.d").mkdir(parents=True)
            home.mkdir()
            (config / "dpkg.cfg").write_text("# comment\nno-debsig\nlog /var/log/dpkg.log\n", encoding="utf-8")
            (config / "dpkg.cfg.d/needrestart").write_text(
                f"# needrestart\nstatus-logger={NEEDRESTART_HOOK}\n", encoding="utf-8"
            )
            (config / "dpkg.cfg.d/local_hooks").write_text(
                'pre-invoke "echo before"\n  post-invoke = \'echo after\'  \n', encoding="utf-8"
            )
            # dpkg skips fragments whose name has a dot (dpkg(1), FILES).
            (config / "dpkg.cfg.d/old.dpkg-old").write_text("post-invoke=echo skipped\n", encoding="utf-8")
            (home / ".dpkg.cfg").write_text("status-logger cat\n", encoding="utf-8")
            self.assertEqual(
                dpkg_hook_commands(home, config),
                frozenset((NEEDRESTART_HOOK, "echo before", "echo after", "cat")),
            )


def top_level(path: Path) -> dict[str, str]:
    """Every top-level assignment and function of a module, by name, as ast.dump gives it."""
    found: dict[str, str] = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.FunctionDef):
            found[node.name] = ast.dump(node)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            found[node.targets[0].id] = ast.dump(node)
    return found


class PackageHelperCopyTests(unittest.TestCase):
    """caramos-ota's test_package_helper.py traces with the same calls and parser as this harness."""

    def test_traced_lists_are_equal(self) -> None:
        copy = ast.literal_eval(
            next(
                node.value
                for node in ast.parse(PACKAGE_HELPER_TEST.read_text(encoding="utf-8")).body
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "TRACED"
            )
        )
        self.assertEqual(harness.TRACED, copy)

    def test_parser_is_equal(self) -> None:
        ours = top_level(Path(harness.__file__))
        theirs = top_level(PACKAGE_HELPER_TEST)
        for name in COPIED_TO_PACKAGE_HELPER_TEST:
            with self.subTest(name=name):
                self.assertIn(name, theirs)
                self.assertEqual(ours[name], theirs[name])


if __name__ == "__main__":
    unittest.main()
