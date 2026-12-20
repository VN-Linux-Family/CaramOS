"""Tests for qa_golden: capture a fake root through a fake runner, then diff captures."""

from __future__ import annotations

import io
import subprocess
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


# What xfconf-query 4.18 prints on the Xfce 1.5.4 VM: `-lv` hides arrays, `-p` lists their items.
PANEL_LV = (
    "/panels                       <<UNSUPPORTED>>\n"
    "/panels/panel-1/plugin-ids    <<UNSUPPORTED>>\n"
    "/panels/panel-1/size          32\n"
)


def array_output(*items: str) -> str:
    return f"Value is an array with {len(items)} items:\n\n" + "".join(item + "\n" for item in items)


def xfconf_runner(channel_lv: str, arrays: dict[str, str], calls: list[list[str]] | None = None):
    """fake_run plus one more channel, xfce4-panel, whose `-p` reads answer from arrays (missing: failure)."""

    def run(cmd: list[str], user: str | None) -> str:
        if calls is not None:
            calls.append(cmd)
        if user is not None and cmd == ["xfconf-query", "-l"]:
            return "Channels:\n  xfwm4\n  xfce4-panel\n"
        if user is not None and cmd == ["xfconf-query", "-c", "xfce4-panel", "-lv"]:
            return channel_lv
        if user is not None and cmd[:4] == ["xfconf-query", "-c", "xfce4-panel", "-p"]:
            if cmd[4] not in arrays:
                raise CommandError(f'xfconf-query exited 1: Property "{cmd[4]}" does not exist')
            return arrays[cmd[4]]
        return fake_run(cmd, user)

    return run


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
    # The greeter account's GTK CSS that migrations 20261210190000, 20261213200100 and 20261215100100 write, and
    # its X cookie, which qa-golden must not read.
    write(root / "var/lib/lightdm/.config/gtk-3.0/gtk.css", "/* CaramOS: the names on the login screen */\n")
    write(root / "var/lib/lightdm/.Xauthority", "secret cookie\n")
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

    def test_capture_records_greeter_css(self) -> None:
        capture = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        paths = [line.split("\t")[0] for line in (capture / "files.tsv").read_text().splitlines()]
        self.assertIn("/var/lib/lightdm/.config/gtk-3.0/gtk.css", paths)
        self.assertNotIn("/var/lib/lightdm/.Xauthority", paths)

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

    def test_capture_reads_xfconf_arrays(self) -> None:
        calls: list[list[str]] = []
        arrays = {"/panels": array_output("1", "2"), "/panels/panel-1/plugin-ids": array_output("1", "100", "3")}
        capture = qa_golden.capture("a", self.tmp / "out", root=self.root, run=xfconf_runner(PANEL_LV, arrays, calls))
        self.assertEqual(
            (capture / "users/alice/xfconf/xfce4-panel.txt").read_text(),
            '/panels\t["1", "2"]\n/panels/panel-1/plugin-ids\t["1", "100", "3"]\n/panels/panel-1/size\t32\n',
        )
        reads = [cmd[4] for cmd in calls if cmd[3:4] == ["-p"]]
        self.assertEqual(reads, ["/panels", "/panels/panel-1/plugin-ids"])  # scalars need no second read

        reordered = dict(arrays, **{"/panels/panel-1/plugin-ids": array_output("100", "1", "3")})
        other = qa_golden.capture("b", self.tmp / "out", root=self.root, run=xfconf_runner(PANEL_LV, reordered))
        change = Difference("xfconf:alice", "/xfce4-panel/panels/panel-1/plugin-ids",
                            '["1", "100", "3"]', '["100", "1", "3"]')
        self.assertEqual(qa_golden.diff(capture, other, []), ([change], []))
        rules = [AllowRule("xfconf:*:/xfce4-panel/panels/*/plugin-ids", "panel layout changed on purpose")]
        self.assertEqual(qa_golden.diff(capture, other, rules), ([], [change]))

    def test_capture_xfconf_empty_and_unreadable_arrays(self) -> None:
        lv = (
            "/empty  <<UNSUPPORTED>>\n/gone  <<UNSUPPORTED>>\n/odd  <<UNSUPPORTED>>\n/quiet  <<UNSUPPORTED>>\n"
            "/spaces  <<UNSUPPORTED>>\n/wide  <<UNSUPPORTED>>\n"
        )
        arrays = {
            "/empty": "Value is an array with 0 items:\n\n",
            "/odd": "Property is not an array\n",
            "/quiet": "",
            "/wide": array_output("Tiếng Việt", "a\u2028b"),
            "/spaces": array_output("fcitx5 tray window", "", "--daemon"),
        }
        capture = qa_golden.capture("a", self.tmp / "out", root=self.root, run=xfconf_runner(lv, arrays))
        self.assertEqual(
            (capture / "users/alice/xfconf/xfce4-panel.txt").read_text(),
            "/empty\t[]\n"
            '/gone\t!error xfconf-query exited 1: Property "/gone" does not exist\n'
            "/odd\t!error xfconf-query -p printed no array: Property is not an array\n"
            "/quiet\t!error xfconf-query -p printed no array: (empty output)\n"
            '/spaces\t["fcitx5 tray window", "", "--daemon"]\n'
            '/wide\t["Ti\\u1ebfng Vi\\u1ec7t", "a\\u2028b"]\n',
        )
        # The capture went on after the failed read: the other channel and the account's files are there.
        self.assertTrue((capture / "users/alice/xfconf/xfwm4.txt").is_file())
        self.assertTrue((capture / "users/alice/stamp.txt").is_file())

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


def png_header(width: int, height: int) -> bytes:
    """The start of a PNG file: signature and IHDR chunk, enough for its pixel size."""
    size = width.to_bytes(4, "big") + height.to_bytes(4, "big")
    return b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR" + size


class ShotSizeTest(unittest.TestCase):
    """A screenshot named WxH.png must be W x H pixels: `vm154n.sh shot 1920x1080` only names the file."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.a = self.tmp / "a"
        self.b = self.tmp / "b"

    def shoot(self, capture: Path, name: str, width: int, height: int) -> None:
        path = capture / "shots" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png_header(width, height))

    def test_shot_of_another_size_than_its_name(self) -> None:
        self.shoot(self.a, "1920x1080.png", 1366, 768)
        self.shoot(self.b, "1920x1080.png", 1920, 1080)
        self.shoot(self.a, "1366x768.png", 1366, 768)
        self.shoot(self.b, "1366x768.png", 1366, 768)
        with mock.patch.object(qa_golden, "image_diff_ratio", return_value=1.0):
            not_allowed, _allowed = qa_golden.diff(self.a, self.b, [])
        self.assertIn(Difference("shot-size", "1920x1080.png", "1366x768", "1920x1080"), not_allowed)
        self.assertNotIn("1366x768.png", [item.key for item in not_allowed if item.kind == "shot-size"])

    def test_same_wrong_size_on_both_sides(self) -> None:
        self.shoot(self.a, "1920x1080.png", 1366, 768)
        self.shoot(self.b, "1920x1080.png", 1366, 768)
        not_allowed, _allowed = qa_golden.diff(self.a, self.b, [])
        self.assertEqual(not_allowed, [Difference("shot-size", "1920x1080.png", "1366x768", "1366x768")])

    def test_other_names_are_not_checked(self) -> None:
        self.shoot(self.a, "login.png", 1366, 768)
        self.shoot(self.b, "login.png", 1366, 768)
        self.assertEqual(qa_golden.diff(self.a, self.b, []), ([], []))


class RunCommandTest(unittest.TestCase):
    def test_error_keeps_whole_stderr_on_one_line(self) -> None:
        # What efibootmgr prints on a BIOS machine, with a blank line and padding added.
        script = ("echo 'EFI variables are not supported on this system.' >&2; echo >&2;"
                  " echo '  error trace:' >&2; exit 2")
        with self.assertRaises(CommandError) as caught:
            qa_golden.run_command(["sh", "-c", script], None)
        self.assertEqual(
            str(caught.exception), "sh exited 2: EFI variables are not supported on this system. | error trace:"
        )

    def test_error_reason_is_capped(self) -> None:
        with self.assertRaises(CommandError) as caught:
            qa_golden.run_command(["sh", "-c", "printf '%0400d\\n' 0 >&2; echo second >&2; exit 1"], None)
        message = str(caught.exception)
        self.assertNotIn("\n", message)
        reason = message.removeprefix("sh exited 1: ")
        self.assertEqual(len(reason), 300)
        self.assertTrue(reason.startswith("0000"))
        self.assertTrue(reason.endswith("…"))

    def test_error_drops_private_bus_chatter(self) -> None:
        # dbus-run-session's bus and the xfconfd it starts write to the command's stderr, with pids and times.
        stderr = (
            "dbus-daemon[162636]: [session uid=1000 pid=162636] Activating service name='org.xfce.Xfconf' "
            "requested by ':1.0' (uid=1000 pid=162637 comm=\"xfconf-query -c xfce4-panel -p /nope\" "
            "label=\"unconfined\")\n"
            "dbus-daemon[162636]: [session uid=1000 pid=162636] Successfully activated service 'org.xfce.Xfconf'\n"
            'Property "/nope" does not exist on channel "xfce4-panel".\n'
            "\n"
            "(xfconfd:162642): xfconfd-WARNING **: 16:39:22.396: Name org.xfce.Xfconf lost on the message dbus, "
            "exiting.\n"
        )
        done = subprocess.CompletedProcess([], 1, stdout="", stderr=stderr)
        with mock.patch("subprocess.run", return_value=done), mock.patch("pwd.getpwnam") as getpwnam:
            getpwnam.return_value.pw_dir = "/home/alice"
            with self.assertRaises(CommandError) as caught:
                qa_golden.run_command(["xfconf-query", "-c", "xfce4-panel", "-p", "/nope"], "alice")
        self.assertEqual(
            str(caught.exception),
            'xfconf-query exited 1: Property "/nope" does not exist on channel "xfce4-panel".',
        )


class ErrorReasonTest(unittest.TestCase):
    def test_bus_failure_keeps_its_cause(self) -> None:
        stderr = (
            "dbus-daemon[5]: Failed to start message bus: no such dir\n"
            "dbus-run-session: EOF reading address from bus daemon\n"
        )
        self.assertEqual(
            qa_golden.error_reason(stderr),
            "dbus-run-session: EOF reading address from bus daemon"
            " | dbus-daemon: Failed to start message bus: no such dir",
        )

    def test_xfconfd_problem_is_kept_after_the_command_reason(self) -> None:
        stderr = (
            "dbus-daemon[162636]: [session uid=1000 pid=162636] Successfully activated service 'org.xfce.Xfconf'\n"
            "(xfconfd:162642): xfconfd-CRITICAL **: 16:39:22.396: Unable to parse xfce4-panel.xml\n"
            'Property "/nope" does not exist on channel "xfce4-panel".\n'
            "(xfconfd:162642): xfconfd-WARNING **: 16:39:22.400: Name org.xfce.Xfconf lost on the message dbus, "
            "exiting.\n"
        )
        self.assertEqual(
            qa_golden.error_reason(stderr),
            'Property "/nope" does not exist on channel "xfce4-panel". | '
            "xfconfd: xfconfd-CRITICAL **: Unable to parse xfce4-panel.xml",
        )

    def test_kept_bus_lines_read_the_same_in_two_runs(self) -> None:
        first = "(xfconfd:11): xfconfd-CRITICAL **: 10:00:00.001: broken\ndbus-daemon[12]: [session uid=100 pid=12] odd"
        second = "(xfconfd:91): xfconfd-CRITICAL **: 11:30:59.999: broken\ndbus-daemon[92]: [session uid=1 pid=92] odd"
        self.assertEqual(qa_golden.error_reason(first), qa_golden.error_reason(second))
        self.assertEqual(
            qa_golden.error_reason(first), "xfconfd: xfconfd-CRITICAL **: broken | dbus-daemon: [session] odd"
        )

    def test_only_benign_lines_fall_back_to_all_of_them(self) -> None:
        stderr = (
            "dbus-daemon[5]: [session uid=1000 pid=5] Activating service name='org.xfce.Xfconf' requested by ':1.0'\n"
            "(xfconfd:9): xfconfd-WARNING **: 16:39:22.396: Name org.xfce.Xfconf lost on the message dbus, exiting.\n"
        )
        self.assertEqual(
            qa_golden.error_reason(stderr),
            "dbus-daemon: [session] Activating service name='org.xfce.Xfconf' requested by ':1.0' | "
            "xfconfd: xfconfd-WARNING **: Name org.xfce.Xfconf lost on the message dbus, exiting.",
        )

    def test_empty_stderr(self) -> None:
        self.assertEqual(qa_golden.error_reason(" \n\n"), "(no message)")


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
