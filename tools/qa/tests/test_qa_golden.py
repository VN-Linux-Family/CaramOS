"""Tests for qa_golden: capture a fake root through a fake runner, then diff captures."""

from __future__ import annotations

import io
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stdout
from pathlib import Path

import qa_golden
from qa_golden import AllowRule, CommandError, Difference

DPKG_QUERY = ("dpkg-query", "-W", "-f", "${Package} ${Version} ${Status}\n")

ROOT_OUTPUT = {
    DPKG_QUERY: "vlc 3.0.20 install ok installed\nbash 5.2 install ok installed\n",
    ("apt-mark", "showmanual"): "vlc\nbash\n",
    ("apt-mark", "showhold"): "",
    ("dpkg-divert", "--list"): "diversion of /usr/bin/x to /usr/bin/x.distrib by caramos-foo\n",
    ("systemctl", "list-unit-files", "--state=enabled", "--no-legend", "--no-pager"): (
        "ssh.service enabled enabled\ncron.service   enabled enabled\n"
    ),
    ("systemctl", "--global", "list-unit-files", "--state=enabled", "--no-legend", "--no-pager"): (
        "pipewire.socket enabled enabled\n"
    ),
    ("efibootmgr", "-v"): "BootCurrent: 0001\nBootOrder: 0001\n",
    ("os-prober",): "",
}

USER_OUTPUT = {
    ("dconf", "dump", "/"): (
        "[org/cinnamon/desktop/background]\npicture-uri='file:///a.png'\n\n[org/cinnamon]\nfavorite-apps=['x']\n"
    ),
    ("xfconf-query", "-l"): "Channels:\n  xfwm4\n",
    ("xfconf-query", "-c", "xfwm4", "-lv"): "/general/theme      Default\n/general/box_move   false\n",
}


def fake_run(cmd: list[str], user: str | None) -> str:
    table = ROOT_OUTPUT if user is None else USER_OUTPUT
    try:
        return table[tuple(cmd)]
    except KeyError:
        raise CommandError(f"not faked: {cmd}") from None


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_root(base: Path) -> Path:
    root = base / "root"
    write(root / "etc/hostname", "caramos\n")
    write(root / "etc/passwd", "root:x:0:0::/root:/bin/bash\nalice:x:1000:1000::/home/alice:/bin/bash\n")
    write(root / "etc/group", "root:x:0:\nalice:x:1000:\n")
    write(root / "etc/shadow", "alice:$6$secret:1::::::\n")
    write(root / "etc/gshadow", "alice:!::\n")
    write(root / "etc/machine-id", "0123456789abcdef0123456789abcdef\n")
    write(root / "etc/ssh/ssh_host_ed25519_key", "-----BEGIN OPENSSH PRIVATE KEY-----\n")
    write(root / "etc/NetworkManager/system-connections/home.nmconnection", "[wifi-security]\npsk=secret\n")
    write(root / "etc/os-release", 'NAME="CaramOS"\n')
    write(root / "usr/share/applications/vlc.desktop", "[Desktop Entry]\nName=VLC\n")
    write(root / "usr/bin/xfconf-query", "")  # an Xfce system; tests delete it for Cinnamon
    write(root / "boot/grub/grub.cfg", "set default=0\nmenuentry 'CaramOS' {\n  linux /vmlinuz\n}\n")
    write(root / "home/alice/.config/mimeapps.list", "[Default Applications]\n")
    write(root / "home/alice/.local/state/caramos/user-steps", "20270101000000\n")
    return root


def files_in(capture: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(capture)): path.read_bytes()
        for path in sorted(capture.rglob("*"))
        if path.is_file() and path.name != "meta.json"
    }


class CaptureTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = make_root(self.tmp)

    def test_capture_skips_secrets(self) -> None:
        capture = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        paths = [line.split("\t")[0] for line in (capture / "files.tsv").read_text().splitlines()]
        self.assertIn("/etc/hostname", paths)
        for secret in (
            "/etc/shadow",
            "/etc/gshadow",
            "/etc/machine-id",
            "/etc/ssh/ssh_host_ed25519_key",
            "/etc/NetworkManager/system-connections/home.nmconnection",
        ):
            self.assertNotIn(secret, paths)
        # Nothing secret leaks into any other captured file either.
        for name, data in files_in(capture).items():
            self.assertNotIn(b"secret", data, name)

    def test_capture_is_stable(self) -> None:
        first = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        second = qa_golden.capture("b", self.tmp / "out", root=self.root, run=fake_run)
        self.assertEqual(files_in(first), files_in(second))
        self.assertTrue((first / "meta.json").is_file())
        self.assertTrue((first / "users/alice/dconf.ini").is_file())
        self.assertTrue((first / "users/alice/xfconf/xfwm4.txt").is_file())
        self.assertEqual((first / "users/alice/stamp.txt").read_text(), "20270101000000\n")
        self.assertEqual((first / "identity/etc/os-release").read_text(), 'NAME="CaramOS"\n')


    def test_capture_records_failed_xfconf_listing(self) -> None:
        def failing_xfconf(cmd: list[str], user: str | None) -> str:
            if cmd == ["xfconf-query", "-l"]:
                raise CommandError("xfconf-query exited 1: cannot connect")
            return fake_run(cmd, user)

        capture = qa_golden.capture("a", self.tmp / "out", root=self.root, run=failing_xfconf)
        channels = capture / "users/alice/xfconf/!channels.txt"
        self.assertEqual(channels.read_text(), "!error xfconf-query exited 1: cannot connect\n")
        good = qa_golden.capture("b", self.tmp / "out", root=self.root, run=fake_run)
        not_allowed, _ = qa_golden.diff(good, capture, [])
        self.assertIn(
            Difference("xfconf:alice", "!channels", None, "!error xfconf-query exited 1: cannot connect"),
            not_allowed,
        )

    def test_capture_without_xfconf_query(self) -> None:
        (self.root / "usr/bin/xfconf-query").unlink()
        capture = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        self.assertFalse((capture / "users/alice/xfconf").exists())


class DiffTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.a = self.tmp / "a"
        self.b = self.tmp / "b"

    def test_diff_changed_added_removed(self) -> None:
        write(self.a / "files.tsv", "/etc/kept\taa\t0644\troot:root\n/etc/old\tbb\t0644\troot:root\n"
              "/etc/same\tcc\t0644\troot:root\n")
        write(self.b / "files.tsv", "/etc/kept\tdd\t0644\troot:root\n/etc/new\tee\t0644\troot:root\n"
              "/etc/same\tcc\t0644\troot:root\n")
        not_allowed, allowed = qa_golden.diff(self.a, self.b, [])
        self.assertEqual(allowed, [])
        self.assertEqual(
            not_allowed,
            [
                Difference("files", "/etc/kept", "aa\t0644\troot:root", "dd\t0644\troot:root"),
                Difference("files", "/etc/new", None, "ee\t0644\troot:root"),
                Difference("files", "/etc/old", "bb\t0644\troot:root", None),
            ],
        )

    def test_allow_rule_needs_reason(self) -> None:
        allow = self.tmp / "allow.txt"
        write(allow, "files:/etc/foo\n")
        with self.assertRaises(ValueError):
            qa_golden.load_allow(allow)

    def test_allow_rule_matches(self) -> None:
        allow = self.tmp / "allow.txt"
        write(allow, "# comments and blank lines are skipped\n\n"
              "dconf:*:/org/cinnamon/desktop/background/*  # wallpaper\n")
        rules = qa_golden.load_allow(allow)
        self.assertEqual(rules, [AllowRule("dconf:*:/org/cinnamon/desktop/background/*", "wallpaper")])
        write(self.a / "users/alice/dconf.ini",
              "[org/cinnamon]\nfavorite-apps=['x']\n\n[org/cinnamon/desktop/background]\npicture-uri='a'\n")
        write(self.b / "users/alice/dconf.ini",
              "[org/cinnamon]\nfavorite-apps=['y']\n\n[org/cinnamon/desktop/background]\npicture-uri='b'\n")
        not_allowed, allowed = qa_golden.diff(self.a, self.b, rules)
        self.assertEqual(allowed, [Difference("dconf:alice", "/org/cinnamon/desktop/background/picture-uri",
                                              "'a'", "'b'")])
        self.assertEqual(not_allowed, [Difference("dconf:alice", "/org/cinnamon/favorite-apps", "['x']", "['y']")])

    def test_diff_cli_exit_codes(self) -> None:
        write(self.a / "hold.txt", "")
        write(self.b / "hold.txt", "vlc\n")
        allow = self.tmp / "allow.txt"
        bad = self.tmp / "bad.txt"
        write(allow, "hold:vlc  # held on purpose\n")
        write(bad, "hold:vlc\n")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(qa_golden.main(["diff", str(self.a), str(self.b)]), 1)
            self.assertEqual(qa_golden.main(["diff", str(self.a), str(self.b), "--allow", str(allow)]), 0)
        with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(qa_golden.main(["diff", str(self.a), str(self.b), "--allow", str(bad)]), 2)


class ImageDiffTest(unittest.TestCase):
    def test_image_diff_ratio(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("PIL is not installed")
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        image = Image.new("RGB", (10, 10), (255, 255, 255))
        image.save(tmp / "a.png")
        image.putpixel((3, 4), (0, 0, 0))
        image.save(tmp / "b.png")
        self.assertAlmostEqual(qa_golden.image_diff_ratio(tmp / "a.png", tmp / "b.png"), 0.01)


if __name__ == "__main__":
    unittest.main()
