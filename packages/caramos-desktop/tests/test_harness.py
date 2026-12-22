"""The fake root itself: isolation from the host (no root, own HOME, minimal environment), the strace check of every
dpkg call and its parser, and the list of what a purge leaves (qa.md 3.2, TC-MS-19)."""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import harness
from harness import NEEDRESTART_HOOK, FakeRoot, dpkg_hook_commands, hook_processes, written_paths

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
        self.assertEqual(set(env), ALLOWED_ENV)
        self.assertEqual(set(failing), ALLOWED_ENV | {"QA_FAIL_AT"})
        self.assertEqual(failing["QA_FAIL_AT"], "postinst")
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
        deb = build_deb(
            self.debs,
            "caramos-abort-writer",
            {"preinst": f'touch "{target}"\nif [ "$QA_FAIL_AT" = preinst ]; then exit 1; fi'},
        )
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
