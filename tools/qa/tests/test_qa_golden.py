"""Tests for qa_golden: capture a fake root through a fake runner, then diff captures."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import file_owners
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


def xfconf_call(channel: str) -> tuple[str, ...]:
    """The D-Bus call that reads every property of a channel with its type."""
    return ("busctl", "--user", "--json=short", "call", "org.xfce.Xfconf", "/org/xfce/Xfconf", "org.xfce.Xfconf",
            "GetAllProperties", "ss", channel, "/")


def variant(kind: str, data: object) -> dict[str, object]:
    return {"type": kind, "data": data}


def properties(**values: dict[str, object]) -> str:
    """What busctl prints for those properties ("a_b" is the property /a/b)."""
    named = {"/" + name.replace("_", "/"): value for name, value in values.items()}
    return json.dumps(variant("a{sv}", [named])) + "\n"


USER_OUTPUT = {
    ("dconf", "dump", "/"): (
        "[org/cinnamon/desktop/background]\npicture-uri='file:///a.png'\n\n[org/cinnamon]\nfavorite-apps=['x']\n"
    ),
    ("xfconf-query", "-l"): "Channels:\n  xfwm4\n",
    xfconf_call("xfwm4"): properties(general_theme=variant("s", "Default"), general_move=variant("b", False)),
}


def fake_run(cmd: list[str], user: str | None) -> str:
    table = ROOT_OUTPUT if user is None else USER_OUTPUT
    try:
        return table[tuple(cmd)]
    except KeyError:
        raise CommandError(f"not faked: {cmd}") from None


def xfconf_runner(panel: str | CommandError, calls: list[list[str]] | None = None):
    """fake_run plus one more channel, xfce4-panel, whose properties are panel (or fail with it)."""

    def run(cmd: list[str], user: str | None) -> str:
        if calls is not None:
            calls.append(cmd)
        if user is not None and cmd == ["xfconf-query", "-l"]:
            return "Channels:\n  xfwm4\n  xfce4-panel\n"
        if user is not None and tuple(cmd) == xfconf_call("xfce4-panel"):
            if isinstance(panel, CommandError):
                raise panel
            return panel
        return fake_run(cmd, user)

    return run


def require_pil() -> None:
    """Skip the calling test without PIL; fail it in CI, where a skip would drop it behind a green job."""
    if importlib.util.find_spec("PIL") is None:
        if os.environ.get("CI"):
            raise AssertionError("PIL is not installed: the screenshot tests must run in CI")
        raise unittest.SkipTest("PIL is not installed")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_root(base: Path) -> Path:
    root = base / "root"
    write(root / "etc/hostname", "caramos\n")
    write(root / "etc/passwd", "root:x:0:0::/root:/bin/bash\nalice:x:1000:1000::/home/alice:/bin/bash\n")
    write(root / "etc/group", "root:x:0:\nalice:x:1000:\n")
    write(root / "etc/shadow", "alice:$6$secret:1::::::\n")
    write(root / "etc/shadow-", "alice:$6$old-secret:1::::::\n")
    write(root / "etc/gshadow", "alice:!::\n")
    write(root / "etc/gshadow-", "alice:!old-secret::\n")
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
    write(root / ICON_THEME / "index.theme", "[Icon Theme]\n")
    write(root / ICON_THEME / "scalable/apps/vlc.svg", "<svg/>\n")
    write(root / ICON_THEME / "scalable/apps/mpv.svg", "<svg>mpv</svg>\n")
    (root / ICON_THEME / "scalable/apps/player.svg").symlink_to("vlc.svg")
    write(root / "home/alice/.config/mimeapps.list", "[Default Applications]\n")
    write(root / "home/alice/.local/state/caramos/user-steps", "20270101000000\n")
    return root


# A fetched icon theme: thousands of files, so its folders are captured, each with a digest of its entries.
ICON_THEME = "usr/share/icons/Tela-circle"


def owner() -> str:
    """user:group of this process, as the fake root's passwd and group files name them."""
    names = {0: "root", 1000: "alice"}
    return f"{names.get(os.getuid(), os.getuid())}:{names.get(os.getgid(), os.getgid())}"


def files_table(capture: Path, name: str = "files.tsv") -> dict[str, list[str]]:
    """path -> [content, mode, owner] of a captured file table."""
    rows = [line.split("\t") for line in (capture / name).read_text().splitlines()]
    return {path: fields for path, *fields in rows}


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
            "/etc/shadow-",
            "/etc/gshadow",
            "/etc/gshadow-",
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

    def test_capture_does_not_depend_on_the_order_of_the_input(self) -> None:
        def reversed_run(cmd: list[str], user: str | None) -> str:
            text = fake_run(cmd, user)
            if cmd[0] in ("dpkg-query", "apt-mark", "dpkg-divert", "systemctl"):
                return "".join(reversed(text.splitlines(keepends=True)))
            if cmd[0] == "dconf":
                return "\n".join(reversed(text.split("\n\n"))).replace("\n\n", "\n") + "\n"
            if cmd[0] == "busctl":
                answer = json.loads(text)
                answer["data"][0] = dict(reversed(answer["data"][0].items()))
                return json.dumps(answer)
            return text

        real_walk = os.walk

        def reversed_walk(top, *args, **kwargs):
            for directory, dirnames, filenames in real_walk(top, *args, **kwargs):
                dirnames.sort(reverse=True)
                yield directory, dirnames, sorted(filenames, reverse=True)

        first = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        with mock.patch("os.walk", reversed_walk):
            second = qa_golden.capture("b", self.tmp / "out", root=self.root, run=reversed_run)
        self.assertEqual(files_in(first), files_in(second))

    def test_capture_normalises_systemctl_columns(self) -> None:
        # systemctl pads to the longest unit name, so one new long name would change every line.
        def wide_run(cmd: list[str], user: str | None) -> str:
            text = fake_run(cmd, user)
            return text.replace(" ", "      ") if cmd[0] == "systemctl" else text

        first = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        second = qa_golden.capture("b", self.tmp / "out", root=self.root, run=wide_run)
        self.assertEqual(
            (second / "services.txt").read_text(), "cron.service enabled enabled\nssh.service enabled enabled\n"
        )
        self.assertEqual((second / "user-units.txt").read_text(), "pipewire.socket enabled enabled\n")
        self.assertEqual(files_in(first), files_in(second))

    def test_capture_records_its_format(self) -> None:
        capture = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        self.assertEqual(json.loads((capture / "meta.json").read_text())["format"], qa_golden.CAPTURE_FORMAT)

    def test_crashed_capture_leaves_nothing_behind(self) -> None:
        def crashing_run(cmd: list[str], user: str | None) -> str:
            if user is not None:
                raise RuntimeError("a bug")
            return fake_run(cmd, user)

        out = self.tmp / "out"
        with self.assertRaisesRegex(RuntimeError, "a bug"):
            qa_golden.capture("a", out, root=self.root, run=crashing_run)
        self.assertEqual(list(out.iterdir()), [])
        capture = qa_golden.capture("a", out, root=self.root, run=fake_run)
        self.assertEqual(list(out.iterdir()), [capture])

    def test_killed_capture_does_not_block_the_next(self) -> None:
        # A power cut or SIGKILL runs no cleanup: the unfinished capture stays, but not under the capture's name.
        script = (
            "import os, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import qa_golden\n"
            "def run(cmd, user): return '' if user is None else os._exit(9)\n"
            "qa_golden.capture('a', Path(sys.argv[3]), root=Path(sys.argv[2]), run=run)\n"
        )
        out = self.tmp / "out"
        tool = Path(qa_golden.__file__).parent
        command = [sys.executable, "-I", "-B", "-c", script, str(tool), str(self.root), str(out)]
        self.assertEqual(subprocess.run(command, check=False).returncode, 9)
        self.assertFalse((out / "a").exists())
        self.assertEqual(len(list(out.iterdir())), 1, "the unfinished capture was not found: the test checks nothing")
        capture = qa_golden.capture("a", out, root=self.root, run=fake_run)
        whole = qa_golden.capture("b", out, root=self.root, run=fake_run)
        self.assertEqual(files_in(capture), files_in(whole))
        self.assertEqual(sorted(out.iterdir()), [capture, whole])

    def test_capture_never_replaces_another(self) -> None:
        capture = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        before = files_in(capture)
        with self.assertRaisesRegex(FileExistsError, "already holds a capture"):
            qa_golden.capture("a", self.tmp / "out", root=self.root, run=xfconf_runner(properties()))
        self.assertEqual(files_in(capture), before)

    @unittest.skipIf(os.geteuid() == 0, "root reads every folder")
    def test_capture_records_unreadable_folders(self) -> None:
        good = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        write(self.root / "etc/xdg/closed/file", "x\n")
        write(self.root / "etc/default/grub.d/50_x.cfg", "x\n")
        write(self.root / "usr/share/caramos/x", "x\n")
        closed = [self.root / name for name in ("etc/xdg/closed", "etc/default/grub.d", "usr/share")]
        for folder in closed:
            folder.chmod(0o300)
            self.addCleanup(folder.chmod, 0o755)
        capture = qa_golden.capture("b", self.tmp / "out", root=self.root, run=fake_run)
        table = files_table(capture)
        for name in ("/etc/xdg/closed", "/etc/default/grub.d", "/usr/share"):
            # The same columns as an unreadable file: the reason instead of the hash, never just "dir".
            self.assertEqual(table[name], ["!error Permission denied", "0300", owner()])
        self.assertEqual((capture / "identity/etc/default/grub.d").read_text(), "!error Permission denied\n")
        not_allowed, _ = qa_golden.diff(good, capture, [])
        found = {(item.kind, item.key) for item in not_allowed}
        self.assertLessEqual(
            {("files", "/etc/xdg/closed"), ("files", "/usr/share"), ("identity", "/etc/default/grub.d")}, found
        )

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

    def recapture(self) -> list[Difference]:
        """The differences of a second capture, after the test changed the root, from the first one."""
        out = self.tmp / "out"
        if not (out / "first").exists():
            qa_golden.capture("first", out, root=self.root, run=fake_run)
            return []
        number = len(list(out.iterdir()))
        later = qa_golden.capture(f"later{number}", out, root=self.root, run=fake_run)
        not_allowed, allowed = qa_golden.diff(out / "first", later, [])
        self.assertEqual(allowed, [])
        return not_allowed

    def test_capture_records_folders(self) -> None:
        # dpkg and the overlay copy set a folder's mode and owner in different ways; a folder can also be empty.
        (self.root / "etc/caramos").mkdir(mode=0o755)
        (self.root / "etc/caramos").chmod(0o755)
        self.assertEqual(self.recapture(), [])
        (self.root / "etc/caramos").chmod(0o777)
        (self.root / "etc/sudoers.d").mkdir()
        (self.root / "etc/sudoers.d").chmod(0o750)
        (self.root / "home/alice/.config/autostart").mkdir()
        (self.root / "home/alice/.config/autostart").chmod(0o700)
        self.assertEqual(
            self.recapture(),
            [
                Difference("files", "/etc/caramos", f"dir\t0755\t{owner()}", f"dir\t0777\t{owner()}"),
                Difference("files", "/etc/sudoers.d", None, f"dir\t0750\t{owner()}"),
                Difference("files:alice", "~/.config/autostart", None, f"dir\t0700\t{owner()}"),
            ],
        )

    def test_capture_records_the_folder_of_secrets_but_not_its_files(self) -> None:
        (self.root / "etc/NetworkManager/system-connections").chmod(0o700)
        table = files_table(qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run))
        self.assertEqual(table["/etc/NetworkManager/system-connections"], ["dir", "0700", owner()])
        self.assertFalse([path for path in table if path.startswith("/etc/NetworkManager/system-connections/")])

    def test_capture_names_what_is_neither_file_nor_folder(self) -> None:
        os.mkfifo(self.root / "etc/pipe", 0o600)
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(self.root / "etc/s"))
            table = files_table(qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run))
        self.assertEqual(table["/etc/pipe"], ["fifo", "0600", owner()])
        self.assertEqual(table["/etc/s"][0], "socket")

    def test_icon_theme_folders_have_a_digest(self) -> None:
        table = files_table(qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run))
        theme = {path: fields[0] for path, fields in table.items() if path.startswith("/" + ICON_THEME)}
        self.assertEqual(
            sorted(theme), [f"/{ICON_THEME}", f"/{ICON_THEME}/scalable", f"/{ICON_THEME}/scalable/apps"]
        )
        self.assertRegex(theme[f"/{ICON_THEME}/scalable/apps"], r"^dir [0-9a-f]{64} of 3 entries$")
        self.assertRegex(theme[f"/{ICON_THEME}/scalable"], r"^dir [0-9a-f]{64} of 0 entries$")

    def test_any_change_in_an_icon_theme_shows_on_its_folder(self) -> None:
        apps = self.root / ICON_THEME / "scalable/apps"
        self.assertEqual(self.recapture(), [])

        def retarget() -> None:
            (apps / "player.svg").unlink()
            (apps / "player.svg").symlink_to("mpv.svg")

        changes = {
            "content": lambda: write(apps / "vlc.svg", "<svg>other</svg>\n"),
            "link target": retarget,
            "mode": lambda: (apps / "mpv.svg").chmod(0o600),
            "removed": lambda: (apps / "vlc.svg").unlink(),
            "renamed": lambda: (apps / "mpv.svg").rename(apps / "smplayer.svg"),
        }
        previous = None
        for name, change in changes.items():
            with self.subTest(name):
                change()
                (difference,) = self.recapture()
                self.assertEqual((difference.kind, difference.key), ("files", f"/{ICON_THEME}/scalable/apps"))
                self.assertNotEqual(difference.after, previous)  # not only different from the first capture
                previous = difference.after

    def test_icon_cache_and_unreadable_icons_have_their_own_line(self) -> None:
        # The cache is made on the machine: were it in the digest, an allow rule for it would hide the folder.
        self.assertEqual(self.recapture(), [])
        write(self.root / ICON_THEME / "icon-theme.cache", "cache")
        (cache,) = self.recapture()
        self.assertEqual((cache.key, cache.before), (f"/{ICON_THEME}/icon-theme.cache", None))
        if os.geteuid() != 0:  # root reads every file
            (self.root / ICON_THEME / "scalable/apps/vlc.svg").chmod(0)
            table = files_table(qa_golden.capture("b", self.tmp / "out", root=self.root, run=fake_run))
            self.assertEqual(table[f"/{ICON_THEME}/scalable/apps/vlc.svg"][0], "!error Permission denied")
            self.assertRegex(table[f"/{ICON_THEME}/scalable/apps"][0], " of 2 entries$")

    def test_caramos_icons_in_an_icon_theme_have_their_own_line(self) -> None:
        apps = self.root / ICON_THEME / "scalable/apps"
        own = ("caramos-logo.svg", "fcitx-lotus-default.svg", "linuxmint-logo-ring-symbolic.svg", "start-here.svg")
        for name in own:
            write(apps / name, f"<svg>{name}</svg>\n")
        first = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        table = files_table(first)
        folder = f"/{ICON_THEME}/scalable/apps"
        self.assertRegex(table[folder][0], " of 3 entries$")  # vlc.svg, mpv.svg and player.svg
        for name in own:
            self.assertRegex(table[f"{folder}/{name}"][0], "^[0-9a-f]{64}$")

        def not_allowed(capture: str, *rules: str) -> list[str]:
            later = qa_golden.capture(capture, self.tmp / "out", root=self.root, run=fake_run)
            allow = [AllowRule(rule, "changed on purpose") for rule in rules]
            return [f"{item.kind}:{item.key}" for item in qa_golden.diff(first, later, allow)[0]]

        write(apps / "start-here.svg", "<svg>new</svg>\n")
        one_logo = f"files:{folder}/start-here.svg"
        self.assertEqual(not_allowed("b"), [one_logo])  # the folder's digest does not change with it
        self.assertEqual(not_allowed("c", one_logo), [])
        # The rule for one logo hides neither the loss of another nor a change in the rest of the folder,
        (apps / "caramos-logo.svg").unlink()
        self.assertEqual(not_allowed("d", one_logo), [f"files:{folder}/caramos-logo.svg"])
        (apps / "vlc.svg").unlink()
        self.assertEqual(not_allowed("e", one_logo), [f"files:{folder}", f"files:{folder}/caramos-logo.svg"])
        # and a rule for the folder does not hide a logo.
        self.assertEqual(not_allowed("f", one_logo, f"files:{folder}"), [f"files:{folder}/caramos-logo.svg"])

    def test_capture_finds_wildcards_in_the_middle_of_a_path(self) -> None:
        for name in ("48x48/apps/caramos-logo.png", "scalable/places/start-here.svg", "48x48/apps/vlc.png"):
            write(self.root / "usr/share/icons/hicolor" / name, "x")
        table = files_table(qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run))
        self.assertEqual(
            [path for path in table if "hicolor" in path],
            ["/usr/share/icons/hicolor/48x48/apps/caramos-logo.png",
             "/usr/share/icons/hicolor/scalable/places/start-here.svg"],
        )

    def test_grub_menu_has_no_uuid(self) -> None:
        # Every installed machine has file systems of its own; a renamed or a moved entry must still show.
        def menu(root_uuid: str, other_uuid: str, title: str = "CaramOS") -> str:
            write(self.root / "boot/grub/grub.cfg",
                  f"menuentry '{title}' --id 'gnulinux-simple-{root_uuid}' {{\n}}\n"
                  f"submenu 'Advanced' 'gnulinux-advanced-{root_uuid}' {{\n}}\n"
                  f"menuentry 'Debian' 'osprober-gnulinux-simple-{other_uuid}' {{\n}}\n")
            name = f"menu{len(list((self.tmp / 'out').glob('*')))}"
            return (qa_golden.capture(name, self.tmp / "out", root=self.root, run=fake_run) / "boot.txt").read_text()

        first = menu("0a1b2c3d-1111-2222-3333-444455556666", "aaaaaaaa-1111-2222-3333-444455556666")
        self.assertIn("menuentry 'CaramOS' --id 'gnulinux-simple-<uuid1>' {", first)
        self.assertIn("submenu 'Advanced' 'gnulinux-advanced-<uuid1>' {", first)
        self.assertIn("'osprober-gnulinux-simple-<uuid2>'", first)
        self.assertEqual(menu("BBBBBBBB-1111-2222-3333-444455556666", "cccccccc-1111-2222-3333-444455556666"), first)
        self.assertNotEqual(menu("0a1b2c3d-1111-2222-3333-444455556666", "0a1b2c3d-1111-2222-3333-444455556666"), first)
        self.assertNotEqual(menu("0a1b2c3d-1111-2222-3333-444455556666", "aaaaaaaa-1111-2222-3333-444455556666",
                                 "Mint"), first)

    @unittest.skipIf(os.geteuid() == 0, "root reads every file")
    def test_unreadable_stamp_and_identity_file_are_not_absent(self) -> None:
        state = self.root / "home/alice/.local/state/caramos"
        state.chmod(0)
        self.addCleanup(state.chmod, 0o755)
        (self.root / "etc/os-release").chmod(0)
        capture = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        self.assertEqual((capture / "users/alice/stamp.txt").read_text(), "!error Permission denied\n")
        self.assertEqual((capture / "identity/etc/os-release").read_text(), "!error Permission denied\n")
        state.chmod(0o755)
        (state / "user-steps").unlink()
        capture = qa_golden.capture("b", self.tmp / "out", root=self.root, run=fake_run)
        self.assertEqual((capture / "users/alice/stamp.txt").read_text(), "absent\n")

    def panel_file(self, name: str, panel: str | CommandError) -> tuple[Path, str]:
        capture = qa_golden.capture(name, self.tmp / "out", root=self.root, run=xfconf_runner(panel))
        return capture, (capture / "users/alice/xfconf/xfce4-panel.txt").read_text()

    def test_capture_reads_xfconf_arrays(self) -> None:
        ids = [variant("i", 1), variant("i", 100), variant("i", 3)]
        size = variant("u", 32)
        first, text = self.panel_file("a", properties(plugins=variant("av", ids), size=size))
        self.assertEqual(text, "/plugins\t[int 1, int 100, int 3]\n/size\tuint 32\n")

        second, _ = self.panel_file("b", properties(plugins=variant("av", [ids[1], ids[0], ids[2]]), size=size))
        change = Difference("xfconf:alice", "/xfce4-panel/plugins",
                            "[int 1, int 100, int 3]", "[int 100, int 1, int 3]")
        self.assertEqual(qa_golden.diff(first, second, []), ([change], []))
        rules = [AllowRule("xfconf:*:/xfce4-panel/plugins", "panel layout changed on purpose")]
        self.assertEqual(qa_golden.diff(first, second, rules), ([], [change]))

    def test_capture_records_the_types_of_xfconf_values(self) -> None:
        # The panel reads an int array of plugin ids; the same digits as strings are another setting.
        first, _ = self.panel_file("a", properties(ids=variant("av", [variant("i", 1)]), size=variant("u", 32)))
        second, _ = self.panel_file("b", properties(ids=variant("av", [variant("s", "1")]), size=variant("s", "32")))
        self.assertEqual(
            qa_golden.diff(first, second, []),
            (
                [
                    Difference("xfconf:alice", "/xfce4-panel/ids", "[int 1]", '[string "1"]'),
                    Difference("xfconf:alice", "/xfce4-panel/size", "uint 32", 'string "32"'),
                ],
                [],
            ),
        )

    def test_capture_xfconf_values(self) -> None:
        # The types busctl printed for a real xfconfd 4.18 (int, uint, int64, double, bool, string, array), plus a
        # type xfconf has no name for here, which keeps its D-Bus signature.
        _, text = self.panel_file("a", properties(
            big=variant("x", 9007199254740993),
            bool=variant("b", True),
            double=variant("d", 0.1),
            empty=variant("av", []),
            mixed=variant("av", [variant("i", 1), variant("s", "a, b"), variant("b", False), variant("s", "")]),
            other=variant("n", 7),
            text=variant("s", ""),
            unsupported=variant("s", "<<UNSUPPORTED>>"),
            wide=variant("s", "Tiếng \u2028\tViệt\nline 2"),
        ))
        self.assertEqual(
            text,
            "/big\tint64 9007199254740993\n"
            "/bool\tbool true\n"
            "/double\tdouble 0.1\n"
            "/empty\t[]\n"
            '/mixed\t[int 1, string "a, b", bool false, string ""]\n'
            "/other\tn 7\n"
            '/text\tstring ""\n'
            '/unsupported\tstring "<<UNSUPPORTED>>"\n'
            '/wide\tstring "Ti\\u1ebfng \\u2028\\tVi\\u1ec7t\\nline 2"\n',
        )

    def test_capture_records_a_failed_channel_as_an_error_value(self) -> None:
        good, _ = self.panel_file("a", properties(size=variant("u", 32)))
        failure = "busctl exited 1: Call failed: Channel \"xfce4-panel\" is locked"
        bad, text = self.panel_file("b", CommandError(failure))
        self.assertEqual(text, f"!error {failure}\n")
        self.assertEqual(
            qa_golden.diff(good, bad, []),
            (
                [
                    Difference("not-captured", "xfconf:alice:/xfce4-panel", None, f"!error {failure}"),
                    Difference("xfconf:alice", "/xfce4-panel", None, f"!error {failure}"),
                    Difference("xfconf:alice", "/xfce4-panel/size", "uint 32", None),
                ],
                [],
            ),
        )
        # The capture went on after the failed read: the other channel and the account's files are there.
        self.assertTrue((bad / "users/alice/xfconf/xfwm4.txt").is_file())
        self.assertTrue((bad / "users/alice/stamp.txt").is_file())

    def test_capture_records_an_answer_that_is_not_a_property_list(self) -> None:
        for number, answer in enumerate(("", "not JSON\n", "[]", '{"type":"a{sv}"}', '{"type":"s","data":["x"]}',
                                         '{"type":"a{sv}","data":[{"/size":{"type":"i"}}]}')):
            with self.subTest(answer=answer):
                _, text = self.panel_file(f"c{number}", answer)
                self.assertEqual(text.count("\n"), 1)
                self.assertRegex(text, r"^!error busctl printed no property list: \S")

    def test_capture_without_xfconf_query(self) -> None:
        (self.root / "usr/bin/xfconf-query").unlink()
        capture = qa_golden.capture("a", self.tmp / "out", root=self.root, run=fake_run)
        self.assertFalse((capture / "users/alice/xfconf").exists())


def write_meta(capture: Path, **fields: object) -> None:
    write(capture / "meta.json", json.dumps({"name": capture.name, "format": qa_golden.CAPTURE_FORMAT} | fields))


class DiffTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.a = self.tmp / "a"
        self.b = self.tmp / "b"
        write_meta(self.a)
        write_meta(self.b)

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

    def refused(self) -> str:
        """diff's message, on stderr, when it refuses the two captures (exit 2, nothing on stdout)."""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(qa_golden.main(["diff", str(self.a), str(self.b)]), 2)
        self.assertEqual(out.getvalue(), "")
        return err.getvalue()

    def test_captures_of_different_formats_are_refused(self) -> None:
        write(self.a / "hold.txt", "")
        write(self.b / "hold.txt", "vlc\n")
        write(self.a / "meta.json", json.dumps({"name": "a"}))  # a capture from before the format had a version
        message = self.refused()
        self.assertRegex(message, rf"a is format 1, .*b is format {qa_golden.CAPTURE_FORMAT}")
        self.assertIn("capture both sides with the same qa_golden.py", message)

    def test_folder_that_is_no_whole_capture_is_refused(self) -> None:
        # Without meta.json the capture was cut short (or it is another folder): its format is unknown.
        for text in (None, "{", "[]", '{"format": "2"}', '{"format": true}'):
            with self.subTest(meta=text):
                (self.b / "meta.json").unlink(missing_ok=True)
                if text is not None:
                    write(self.b / "meta.json", text)
                self.assertRegex(self.refused(), r"qa-golden diff: .*/b(/meta\.json)?: ")

    def test_two_captures_of_another_format_are_refused(self) -> None:
        # Format 1 hides types and unreadable folders on both sides; a format this script does not know may hide more.
        for number in (None, 1, qa_golden.CAPTURE_FORMAT + 1):
            with self.subTest(format=number):
                for capture in (self.a, self.b):
                    write(capture / "meta.json", json.dumps({} if number is None else {"format": number}))
                self.assertRegex(self.refused(), rf"a is format {number or 1}, .*b is format {number or 1}")

    def test_diff_says_what_it_compared(self) -> None:
        # A capture without any account or screenshot compares as clean: the counts show it.
        write(self.a / "hold.txt", "vlc\n")
        write(self.b / "hold.txt", "vlc\n")
        write(self.b / "users/alice/stamp.txt", "absent\n")
        write(self.b / "users/bob/stamp.txt", "absent\n")
        out = io.StringIO()
        with redirect_stdout(out):
            qa_golden.main(["diff", str(self.a), str(self.b)])
        self.assertEqual(
            out.getvalue().splitlines()[:2],
            [f"{self.a}: 1 record, 0 accounts, 0 screenshots", f"{self.b}: 3 records, 2 accounts, 0 screenshots"],
        )


class AppletListTest(unittest.TestCase):
    """org/cinnamon/enabled-applets is compared without the position field: Cinnamon renumbers the places of a zone
    without gaps, but which applets stand there, in which order and with which instance, still counts."""

    KEY = "/org/cinnamon/enabled-applets"
    GAPS = ("['panel1:left:0:Cinnamenu@json:0', 'panel1:right:0:systray@cinnamon.org:2', "
            "'panel1:right:3:notifications@cinnamon.org:5', 'panel1:right:7:caramos-help@caramos:8']")

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.a = self.tmp / "a"
        self.b = self.tmp / "b"
        write_meta(self.a)
        write_meta(self.b)
        write(self.a / "users/alice/dconf.ini", f"[org/cinnamon]\nenabled-applets={self.GAPS}\n")

    def compare(self, after: str) -> list[Difference]:
        write(self.b / "users/alice/dconf.ini", f"[org/cinnamon]\nenabled-applets={after}\n")
        return qa_golden.diff(self.a, self.b, [])[0]

    def test_places_counted_without_gaps_compare_equal(self) -> None:
        self.assertEqual(self.compare(
            "['panel1:left:0:Cinnamenu@json:0', 'panel1:right:0:systray@cinnamon.org:2', "
            "'panel1:right:1:notifications@cinnamon.org:5', 'panel1:right:2:caramos-help@caramos:8']"), [])

    def test_the_order_of_the_list_itself_does_not_count(self) -> None:
        self.assertEqual(self.compare(
            "['panel1:right:7:caramos-help@caramos:8', 'panel1:right:0:systray@cinnamon.org:2', "
            "'panel1:left:0:Cinnamenu@json:0', 'panel1:right:3:notifications@cinnamon.org:5']"), [])

    def test_a_lost_applet_is_reported_with_both_whole_values(self) -> None:
        after = ("['panel1:left:0:Cinnamenu@json:0', 'panel1:right:0:systray@cinnamon.org:2', "
                 "'panel1:right:1:notifications@cinnamon.org:5']")
        self.assertEqual(self.compare(after), [Difference("dconf:alice", self.KEY, self.GAPS, after)])

    def test_only_the_start_menu_left_is_reported(self) -> None:
        self.assertEqual(len(self.compare("['panel1:left:0:Cinnamenu@json:0']")), 1)

    def test_two_applets_that_change_places_are_reported(self) -> None:
        self.assertEqual(len(self.compare(
            "['panel1:left:0:Cinnamenu@json:0', 'panel1:right:0:notifications@cinnamon.org:5', "
            "'panel1:right:1:systray@cinnamon.org:2', 'panel1:right:2:caramos-help@caramos:8']")), 1)

    def test_another_instance_number_or_zone_is_reported(self) -> None:
        for after in (
            "['panel1:left:0:Cinnamenu@json:0', 'panel1:right:0:systray@cinnamon.org:2', "
            "'panel1:right:1:notifications@cinnamon.org:6', 'panel1:right:2:caramos-help@caramos:8']",
            "['panel1:left:0:Cinnamenu@json:0', 'panel1:center:0:systray@cinnamon.org:2', "
            "'panel1:right:1:notifications@cinnamon.org:5', 'panel1:right:2:caramos-help@caramos:8']",
        ):
            with self.subTest(after=after):
                self.assertEqual(len(self.compare(after)), 1)

    def test_a_value_that_is_not_a_list_of_applets_is_compared_as_it_is(self) -> None:
        write(self.a / "users/alice/dconf.ini", "[org/cinnamon]\nenabled-applets=['odd:1']\n")
        self.assertEqual(len(self.compare("['odd:2']")), 1)
        self.assertEqual(self.compare("['odd:1']"), [])

    def test_other_keys_keep_their_positions(self) -> None:
        write(self.a / "users/alice/dconf.ini", "[org/cinnamon]\nenabled-desklets=['panel1:right:3:x@y:5']\n")
        write(self.b / "users/alice/dconf.ini", "[org/cinnamon]\nenabled-desklets=['panel1:right:1:x@y:5']\n")
        self.assertEqual(len(qa_golden.diff(self.a, self.b, [])[0]), 1)


class NotCapturedTest(unittest.TestCase):
    """What a capture could not read is a difference of its own, also when neither side could read it."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = make_root(self.tmp)

    def capture(self, name: str, run) -> Path:
        return qa_golden.capture(name, self.tmp / "out", root=self.root, run=run)

    def test_the_same_failure_on_both_sides(self) -> None:
        def failing(cmd: list[str], user: str | None) -> str:
            raise CommandError(f"{cmd[0]} exited 1: broken")

        (self.root / "boot/grub/grub.cfg").unlink()
        first, second = self.capture("a", failing), self.capture("b", failing)
        not_allowed, allowed = qa_golden.diff(first, second, [])
        self.assertEqual(allowed, [])
        self.assertEqual({item.kind for item in not_allowed}, {"not-captured"})
        self.assertTrue(all(item.before == item.after for item in not_allowed))
        self.assertEqual(
            [item.key for item in not_allowed],
            [
                "boot:efibootmgr -v",
                "boot:grub.cfg menuentry",
                "boot:os-prober",
                "dconf:alice:!error",
                "diversions:!error dpkg-divert exited 1: broken",
                "hold:!error apt-mark exited 1: broken",
                "manual:!error apt-mark exited 1: broken",
                "packages:!error",
                "services:!error",
                "user-units:!error",
                "xfconf:alice:!channels",
            ],
        )

    @unittest.skipIf(os.geteuid() == 0, "root reads every file")
    def test_unreadable_files_on_both_sides(self) -> None:
        for name in ("etc/hostname", "etc/os-release", "home/alice/.config/mimeapps.list",
                     "home/alice/.local/state/caramos"):
            path = self.root / name
            self.addCleanup(path.chmod, path.stat().st_mode & 0o777)
            path.chmod(0)
        first, second = self.capture("a", fake_run), self.capture("b", fake_run)
        self.assertEqual(
            [f"{item.kind} {item.key}" for item in qa_golden.diff(first, second, [])[0]],
            [
                "not-captured files:/etc/hostname",
                "not-captured files:/etc/os-release",
                "not-captured files:alice:~/.config/mimeapps.list",
                "not-captured identity:/etc/os-release",
                "not-captured stamp:alice:~/.local/state/caramos/user-steps",
            ],
        )

    def test_it_needs_a_rule_of_its_own(self) -> None:
        def panel(answer: str | CommandError):
            return xfconf_runner(answer)

        good = self.capture("a", panel(properties(size=variant("u", 32))))
        bad = self.capture("b", panel(CommandError("busctl exited 1: locked")))
        broad = AllowRule("xfconf:*:/xfce4-panel*", "the panel changed on purpose")
        not_allowed, allowed = qa_golden.diff(good, bad, [broad])
        self.assertEqual(
            [f"{item.kind} {item.key}" for item in not_allowed], ["not-captured xfconf:alice:/xfce4-panel"]
        )
        self.assertEqual(len(allowed), 2)
        own = AllowRule("not-captured:xfconf:*:/xfce4-panel", "no panel on this VM")
        self.assertEqual(qa_golden.diff(good, bad, [broad, own])[0], [])

    def test_a_whole_capture_has_none(self) -> None:
        first, second = self.capture("a", fake_run), self.capture("b", fake_run)
        self.assertEqual(qa_golden.diff(first, second, []), ([], []))


# Paths of takeover-paths.txt that no capture can hold, each with the reason. None today: even the installer's files
# (ubiquity) are captured, as far as the installer leaves them on the machine.
NOT_CAPTURED: dict[str, str] = {}
TAKEOVER_PATHS = Path(__file__).resolve().parents[3] / "docs/caramos-1.7-packages/research/takeover-paths.txt"


class TakeoverPathsTest(unittest.TestCase):
    """Every path the 1.7 packages take over is in a capture, so that a file a package forgets shows in `diff`."""

    def test_every_takeover_path_is_captured(self) -> None:
        paths = file_owners.read_paths(TAKEOVER_PATHS)
        self.assertGreater(len(paths), 400)
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = make_root(tmp)
        folders = {str(parent) for path in paths for parent in Path(path).parents}
        for path in paths:
            target = root / path.lstrip("/")
            if path in folders:
                target.mkdir(parents=True, exist_ok=True)
            else:
                write(target, path)
        capture = qa_golden.capture("a", tmp / "out", root=root, run=fake_run)
        table = files_table(capture)

        # A line of its own for each: a folder's digest would not say which path changed.
        missing = [
            path for path in paths if path not in table and not (capture / "identity" / path.lstrip("/")).is_file()
        ]
        self.assertEqual(missing, sorted(NOT_CAPTURED), "add a tree to qa_golden.py and qa.md 3.1, or a reason here")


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
        write_meta(self.a)
        write_meta(self.b)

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


class BrokenShotTest(unittest.TestCase):
    """A screenshot PIL cannot decode is a finding on that shot, not a crash of the whole comparison."""

    def setUp(self) -> None:
        require_pil()
        from PIL import Image

        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.a = self.tmp / "a"
        self.b = self.tmp / "b"
        write_meta(self.a)
        write_meta(self.b)
        # Noise, so that the pixels fill a file worth cutting short.
        image = Image.frombytes("RGB", (64, 64), bytes(range(256)) * 48)
        stream = io.BytesIO()
        image.save(stream, "PNG")
        self.good = stream.getvalue()

    def shoot(self, before: bytes, after: bytes) -> list[Difference]:
        for capture, data in ((self.a, before), (self.b, after)):
            (capture / "shots").mkdir(exist_ok=True)
            (capture / "shots/login.png").write_bytes(data)
        write(self.b / "hold.txt", "vlc\n")
        not_allowed, _ = qa_golden.diff(self.a, self.b, [])
        self.assertIn(Difference("hold", "vlc", None, "listed"), not_allowed)  # the rest is still compared
        return [item for item in not_allowed if item.kind == "shots"]

    def test_broken_png_is_a_finding(self) -> None:
        half = len(self.good) // 2
        broken = {
            "truncated": self.good[:half],
            "header only": self.good[:33],
            "empty": b"",
            "not an image": b"<html>",
            "corrupt pixels": self.good[:half] + bytes(64) + self.good[half + 64:],
        }
        for name, data in broken.items():
            with self.subTest(name):
                (finding,) = self.shoot(self.good, data)
                self.assertEqual((finding.key, finding.before), ("login.png", "readable"))
                self.assertRegex(finding.after or "", r"^cannot be read: \w+")
                self.assertNotIn(str(self.tmp), finding.after or "")  # the same text wherever the captures are
                (finding,) = self.shoot(data, self.good)
                self.assertEqual((finding.key, finding.after), ("login.png", "readable"))

    def test_both_broken(self) -> None:
        (finding,) = self.shoot(b"", b"<html>")
        self.assertRegex(finding.before or "", "^cannot be read: ")
        self.assertRegex(finding.after or "", "^cannot be read: ")


class RunCommandTest(unittest.TestCase):
    def test_root_command_runs_as_it_is(self) -> None:
        done = subprocess.CompletedProcess([], 0, stdout="vlc\n", stderr="")
        with mock.patch("subprocess.run", return_value=done) as run:
            self.assertEqual(qa_golden.run_command(["apt-mark", "showhold"], None), "vlc\n")
        self.assertEqual(run.call_args.args, (["apt-mark", "showhold"],))
        self.assertNotIn("HOME", run.call_args.kwargs["env"])

    def test_user_command_runs_as_the_account_in_a_session_bus(self) -> None:
        done = subprocess.CompletedProcess([], 0, stdout="[/]\n", stderr="")
        with mock.patch("subprocess.run", return_value=done) as run, mock.patch("pwd.getpwnam") as getpwnam:
            getpwnam.return_value.pw_dir = "/home/alice"
            self.assertEqual(qa_golden.run_command(["dconf", "dump", "/"], "alice"), "[/]\n")
        getpwnam.assert_called_once_with("alice")
        self.assertEqual(
            run.call_args.args,
            (["runuser", "-u", "alice", "--", "dbus-run-session", "--", "dconf", "dump", "/"],),
        )
        env = run.call_args.kwargs["env"]
        self.assertEqual(env["HOME"], "/home/alice")
        # Nothing of root's own session reaches the account's command.
        self.assertEqual(set(env), {"PATH", "LANG", "LC_ALL", "HOME"})

    def test_unknown_account(self) -> None:
        with mock.patch("pwd.getpwnam", side_effect=KeyError("bob")):
            with self.assertRaisesRegex(CommandError, "^no such user: bob$"):
                qa_golden.run_command(["dconf", "dump", "/"], "bob")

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

    def test_requester_pid_is_dropped(self) -> None:
        # Only benign lines are left, so they are kept: they must not carry the pid of the command that failed.
        def activation(bus: int, requester: int) -> str:
            return (
                f"dbus-daemon[{bus}]: [session uid=1000 pid={bus}] Activating service name='org.xfce.Xfconf' "
                f"requested by ':1.0' (uid=1000 pid={requester} comm=\"busctl --user\" label=\"unconfined\")\n"
            )

        self.assertEqual(
            qa_golden.error_reason(activation(5, 6)),
            "dbus-daemon: [session] Activating service name='org.xfce.Xfconf' requested by ':1.0' "
            "(uid=1000 comm=\"busctl --user\" label=\"unconfined\")",
        )
        self.assertEqual(qa_golden.error_reason(activation(5, 6)), qa_golden.error_reason(activation(105, 106)))

    def test_own_glib_lines_lose_their_pid_and_time(self) -> None:
        # The forms g_log prints: with a domain, without one, and a message, which has a time but no pid.
        cases = {
            "(process:{pid}): GLib-GIO-CRITICAL **: {time}: no such key": "process: GLib-GIO-CRITICAL **: no such key",
            "(dconf dump:{pid}): dconf-WARNING **: {time}: failed": "dconf dump: dconf-WARNING **: failed",
            "** (process:{pid}): WARNING **: {time}: bad": "** process: WARNING **: bad",
            "(process:{pid}): GLib-ERROR (recursed) **: {time}: worse": "process: GLib-ERROR (recursed) **: worse",
            "Gtk-Message: {time}: Failed to load module": "Gtk-Message: Failed to load module",
            "** Message: {time}: hello": "** Message: hello",
            "(process:{pid}): GLib-WARNING **: without a time": "process: GLib-WARNING **: without a time",
        }
        for line, expected in cases.items():
            with self.subTest(line):
                self.assertEqual(qa_golden.error_reason(line.format(pid=1234, time="10:00:00.001")), expected)
                self.assertEqual(qa_golden.error_reason(line.format(pid=9, time="23:59:59.999")), expected)

    def test_only_the_glib_prefix_is_normalised(self) -> None:
        # Numbers and times in the message itself are the message.
        for line in (
            "cannot open x (process:1234)",
            "(rules:12): syntax error",
            "(rules:12): ERROR: bad syntax",
            "failed **: 10:00:00.001: still here",
            "timeout at 10:00:00.001: gave up",
        ):
            with self.subTest(line):
                self.assertEqual(qa_golden.error_reason(line), line)
        self.assertEqual(
            qa_golden.error_reason("(xfconfd:7): xfconfd-WARNING **: due **: 11:22:33.444: left"),
            "xfconfd: xfconfd-WARNING **: due **: 11:22:33.444: left",
        )

    def test_empty_stderr(self) -> None:
        self.assertEqual(qa_golden.error_reason(" \n\n"), "(no message)")


class ImageDiffTest(unittest.TestCase):
    def test_image_diff_ratio(self) -> None:
        require_pil()
        from PIL import Image

        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        image = Image.new("RGB", (10, 10), (255, 255, 255))
        image.save(tmp / "a.png")
        image.putpixel((3, 4), (0, 0, 0))
        image.save(tmp / "b.png")
        self.assertAlmostEqual(qa_golden.image_diff_ratio(tmp / "a.png", tmp / "b.png"), 0.01)


if __name__ == "__main__":
    unittest.main()
