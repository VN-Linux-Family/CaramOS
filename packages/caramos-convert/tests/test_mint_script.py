"""The script of the one line on the website (web/install-caramos-mint.sh) and the make target that fills it (web/fill.sh).

The script runs as `curl … | sudo bash` does: bash reads it from a pipe. Every program it calls is a stand-in in a folder
of its own, which writes its arguments into a log and answers as the test says. Only the tools that do not change a
computer (sed, grep, tar, dpkg-deb, sha256sum…) are the real ones. The .deb is a small one with the real support.sh.
"""

from __future__ import annotations

import gzip
import os
import re
import shutil
import stat
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

import machines

PACKAGE = Path(__file__).resolve().parents[1]
TEMPLATE = PACKAGE / "web/install-caramos-mint.sh"
FILL = PACKAGE / "web/fill.sh"
SUPPORT = PACKAGE / "support/support.sh"
VERSION = "1.0.0"
NAME = f"caramos-convert_{VERSION}_all.deb"
URL = f"https://download.example/linux-mint/{NAME}"
# The real tools the script may use. Everything else is a stand-in or missing.
REAL = ("bash", "sh", "sed", "grep", "cut", "head", "tail", "mktemp", "chmod", "rm", "sha256sum", "tar", "gzip",
        "tee", "cat", "dpkg-deb", "basename", "dirname", "mkdir", "mv", "env", "printf", "tr", "awk", "ls", "xz",
        "zstd", "dd", "cp", "touch")
PERSON = "1000"

STANDINS = {
    # Every stand-in logs its name and arguments, one line per call, and what it found on its stdin.
    "_log": """\
        log() { printf '%s\\n' "$*" >> "$SCENE/log"; }
        log "$(basename "$0") $*"
        if [ ! -t 0 ]; then
            input=$(cat 2>/dev/null || true)
            [ -z "$input" ] || printf '%s\\n' "$(basename "$0")" >> "$SCENE/ate-stdin"
        fi
        """,
    "id": """\
        cat "$SCENE/uid" 2>/dev/null || echo 0
        """,
    "curl": """\
        out=''
        while [ $# -gt 0 ]; do
            case "$1" in -o) out=$2; shift ;; esac
            shift
        done
        case "$(cat "$SCENE/download" 2>/dev/null || echo ok)" in
            ok) cp "$SCENE/served.deb" "$out"
                # Files that the script is about to write, on a disk that is full by now.
                for file in $(cat "$SCENE/no-room" 2>/dev/null); do
                    # The script reads its logs, and /dev/full never ends.
                    case "$file" in *.log) to=/nowhere/log ;; *) to=/dev/full ;; esac
                    /bin/ln -s "$to" "$(dirname "$out")/$file"
                done ;;
            offline) echo 'curl: (6) Could not resolve host: download.example' >&2; exit 6 ;;
            broken) head -c 3000 "$SCENE/served.deb" > "$out"; echo 'curl: (18) end of response' >&2; exit 18 ;;
            short) head -c 3000 "$SCENE/served.deb" > "$out" ;;
            other) printf 'not the package\\n' > "$out" ;;
            gone) echo 'curl: (22) The requested URL returned error: 404' >&2; exit 22 ;;
            full) echo 'curl: (23) Failure writing output to destination' >&2; exit 23 ;;
        esac
        """,
    "dpkg": """\
        case "$1" in
            --print-architecture) cat "$SCENE/arch" 2>/dev/null || echo amd64 ;;
            *) exit 2 ;;
        esac
        """,
    "dpkg-query": """\
        [ -e "$SCENE/installed" ] && printf 'install ok installed'
        """,
    # Each call takes the next line of $SCENE/apt-<update|install>: ok, lock, or a file of apt's words to print. As the
    # real one it speaks the language of its surroundings.
    "apt-get": """\
        if [ "${LC_ALL:-}" != C.UTF-8 ]; then
            echo 'E: Không thể sửa trục trặc này, bạn đã giữ lại một số gói bị hỏng.' >&2
            exit 100
        fi
        for file; do :; done
        case "$file" in */*.deb) ls -ld "$(dirname "$file")" "$file" | cut -c 1-10 > "$SCENE/modes" ;; esac
        case " $* " in *' update '*) what=update ;; *' install '*) what=install ;; *) exit 2 ;; esac
        plan="$SCENE/apt-$what"
        line=$(head -n 1 "$plan" 2>/dev/null || true)
        [ -n "$line" ] || line=ok
        if [ -s "$plan" ]; then sed -i 1d "$plan"; fi
        case "$line" in
            ok)
                echo "Reading package lists... Done"
                [ "$what" = install ] && touch "$SCENE/installed"
                exit 0 ;;
            lock)
                echo 'E: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 4242 (mintUpdate)' >&2
                echo 'E: Unable to acquire the dpkg frontend lock (/var/lib/dpkg/lock-frontend), is another process using it?' >&2
                exit 100 ;;
            *) cat "$SCENE/$line" >&2; exit 100 ;;
        esac
        """,
    "sleep": "",
    "systemctl": """\
        case "$1" in
            is-active)
                # The next line of $SCENE/unit; the last one stays.
                head -n 1 "$SCENE/unit" 2>/dev/null || echo inactive
                if [ "$(grep -c . "$SCENE/unit" 2>/dev/null)" -gt 1 ]; then sed -i 1d "$SCENE/unit"; fi ;;
            list-jobs) ;;
        esac
        """,
    "loginctl": """\
        case "$1 $2" in
            'show-seat seat0') [ -e "$SCENE/seat" ] && echo c2 ;;
            'show-session c2') cat "$SCENE/seat" ;;
            'show-session 7') cat "$SCENE/own" ;;
            'show-user 1000') [ -e "$SCENE/afar" ] && echo c9 ;;
            'show-session c9') cat "$SCENE/afar" ;;
        esac
        """,
    "caramos-convert": """\
        echo 'the text form asks here'
        case "$*" in --window) status=0 ;; *) status=4 ;; esac
        exit "$(cat "$SCENE/convert-status" 2>/dev/null || echo "$status")"
        """,
}
SEAT = "User=1000\nType=x11\nClass=user\nActive=yes\nRemote=no\n"


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


class ScriptCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-mint-script-")
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.scene = self.top / "scene"
        self.root = self.top / "root"
        self.tmp = self.top / "tmp"
        self.bin = self.top / "bin"
        for path in (self.scene, self.root / "var/lib/dpkg", self.tmp, self.bin, self.root / "proc/self",
                     self.root / "etc/apt/sources.list.d"):
            path.mkdir(parents=True)
        (self.root / "var/lib/dpkg/status").touch()
        (self.root / "etc/apt/sources.list.d/official-package-repositories.list").write_text("deb x noble main\n")
        (self.root / "proc/self/cgroup").write_text("0::/user.slice/user-1000.slice/user@1000.service/app.slice/"
                                                    "app-org.gnome.Terminal.slice/vte-spawn-1.scope\n")
        machines.mint(self.root)
        self.tty = self.top / "tty"
        self.tty.touch()
        self.deb = self.build_deb(self.top / "deb")
        shutil.copy(self.deb, self.scene / "served.deb")
        self.script = self.fill(self.deb)
        self.make_bin()

    # -- the pieces --------------------------------------------------------------------------------------------------
    def build_deb(self, where: Path, distribution: str = "noble") -> Path:
        tree = where / "tree"
        (tree / "DEBIAN").mkdir(parents=True)
        (tree / "usr/lib/caramos-convert").mkdir(parents=True)
        (tree / "usr/share/doc/caramos-convert").mkdir(parents=True)
        shutil.copy(SUPPORT, tree / "usr/lib/caramos-convert/support.sh")
        changelog = f"caramos-convert ({VERSION}) {distribution}; urgency=medium\n\n  * x\n\n -- x <x@x>  Wed, 23 Dec 2026 07:30:00 +0700\n"
        (tree / "usr/share/doc/caramos-convert/changelog.gz").write_bytes(gzip.compress(changelog.encode()))
        (tree / "DEBIAN/control").write_text(
            f"Package: caramos-convert\nVersion: {VERSION}\nArchitecture: all\nMaintainer: x <x@x>\n"
            "Description: test\n", encoding="utf-8")
        deb = where / NAME
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(tree), str(deb)], check=True,
                       capture_output=True)
        return deb

    def fill(self, deb: Path, url: str = URL) -> str:
        out = self.top / "filled.sh"
        result = subprocess.run([str(FILL), str(deb), url, str(out)], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = out.read_text(encoding="utf-8")
        return self.place(text)

    def place(self, text: str) -> str:
        """The constants that tie the script to this computer, pointed at the test's own."""
        for old, new in ((f"ROOT=''", f"ROOT='{self.root}'"), ("TTY='/dev/tty'", f"TTY='{self.tty}'")):
            self.assertEqual(text.count(f"\n{old}\n"), 1, old)
            text = text.replace(f"\n{old}\n", f"\n{new}\n")
        return text

    def make_bin(self) -> None:
        log = textwrap.dedent(STANDINS["_log"])
        for name, body in STANDINS.items():
            if not name.startswith("_"):
                write_executable(self.bin / name, "#!/bin/sh\n" + log + textwrap.dedent(body))
        for name in REAL:
            found = shutil.which(name)
            if found:
                (self.bin / name).symlink_to(found)

    def without(self, name: str) -> None:
        (self.bin / name).unlink()

    def set(self, name: str, text: str) -> None:
        (self.scene / name).write_text(text, encoding="utf-8")

    def run_script(self, script: str | None = None, umask: int = -1, **env: str) -> subprocess.CompletedProcess:
        """`curl … | sudo bash`: the script on bash's stdin, as root after sudo, with a person behind it."""
        environment = {"PATH": str(self.bin), "SCENE": str(self.scene), "TMPDIR": str(self.tmp), "SUDO_UID": PERSON,
                       "SUDO_USER": "an", "LANG": "en_US.UTF-8", "HOME": "/root", **env}
        environment = {key: value for key, value in environment.items() if value is not None}
        before = self.tree(self.root)
        # A line after the end, as a pipe may still hold: a program that reads its stdin would eat it.
        text = (self.script if script is None else script) + "# the pipe goes on\n"
        result = subprocess.run([str(self.bin / "bash")], input=text,
                                capture_output=True, text=True, env=environment, timeout=60, check=False,
                                umask=umask)
        # Whatever happened: its own folder is gone, the computer's files are as they were, nothing ate the script.
        self.assertEqual(list(self.tmp.iterdir()), [], result.stdout + result.stderr)
        self.assertEqual(self.tree(self.root), before)
        self.assertFalse((self.scene / "ate-stdin").exists(), self.read("ate-stdin"))
        self.result = result
        return result

    @staticmethod
    def tree(root: Path) -> dict[str, bytes]:
        return {str(path.relative_to(root)): path.read_bytes() if path.is_file() else b"dir"
                for path in sorted(root.rglob("*"))}

    def read(self, name: str) -> str:
        path = self.scene / name
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def calls(self, name: str | None = None) -> list[str]:
        lines = self.read("log").splitlines()
        return [line for line in lines if name is None or line.split(" ")[0] == name]

    def output(self) -> str:
        return self.result.stdout + self.result.stderr

    def refusal(self, code: str) -> str:
        return subprocess.run(["sh", "-c", '. "$1"; caramos_convert_refusal "$2"', "sh", str(SUPPORT), code],
                              capture_output=True, text=True, check=True).stdout

    def assert_installed(self) -> None:
        self.assertEqual(self.result.returncode, 0, self.output())
        install = self.calls("apt-get")[-1]
        self.assertIn(" install -y ", f" {install} ")
        self.assertTrue(install.endswith(f"/{NAME}"), install)
        self.assertTrue((self.scene / "installed").exists())

    def assert_nothing_installed(self) -> None:
        self.assertNotEqual(self.result.returncode, 0, self.output())
        self.assertEqual(self.calls("apt-get"), [], self.output())
        self.assertEqual(self.calls("caramos-convert"), [])


class FilledTests(ScriptCase):
    def test_the_whole_way_to_the_window(self) -> None:
        self.set("seat", SEAT)
        self.run_script()
        self.assert_installed()
        self.assertEqual([line.split(" ")[1] for line in self.calls("apt-get")[:1]], ["-q"])
        self.assertIn("update", self.calls("apt-get")[0])
        self.assertEqual(self.calls("caramos-convert"), ["caramos-convert --window"])
        self.assertIn("SHA-256", self.output())
        self.assertIn('"Chuyển sang CaramOS"', self.output())
        self.assertIn("Để sau", self.output())

    def test_it_never_converts_by_itself(self) -> None:
        for seat in (SEAT, None):
            with self.subTest(seat=bool(seat)):
                (self.scene / "seat").unlink(missing_ok=True)
                if seat:
                    self.set("seat", seat)
                self.run_script()
                for line in self.calls("caramos-convert"):
                    self.assertNotIn("--yes", line)
                self.assertNotIn("add-apt-repository", self.read("log"))

    def test_the_window_that_the_postinst_opened_stays(self) -> None:
        self.set("seat", SEAT)
        self.set("unit", "activating\n")
        self.run_script()
        self.assert_installed()
        self.assertEqual(self.calls("caramos-convert"), [])

    def test_without_a_screen_it_asks_in_the_terminal(self) -> None:
        self.run_script()
        self.assert_installed()
        self.assertEqual(self.calls("caramos-convert"), ["caramos-convert "])
        self.assertIn("the text form asks here", self.tty.read_text())
        self.assertIn("sudo caramos-convert", self.output())

    def test_over_ssh_it_asks_in_the_terminal_even_when_the_person_sits_at_the_screen(self) -> None:
        self.set("seat", SEAT)
        (self.root / "proc/self/cgroup").write_text("0::/user.slice/user-1000.slice/session-7.scope\n")
        self.set("own", "Type=tty\nRemote=yes\n")
        self.run_script()
        self.assertEqual(self.calls("caramos-convert"), ["caramos-convert "])

    def test_a_desktop_from_afar_has_the_window(self) -> None:
        """xrdp: its session has no seat, and the postinst opens the window there."""
        self.set("afar", SEAT + "Seat=\n")
        self.set("unit", "active\n")
        self.run_script()
        self.assert_installed()
        self.assertEqual(self.calls("caramos-convert") + self.calls("sleep"), [])
        self.assertIn("is opening on the screen", self.output())

    def test_a_desktop_that_another_person_has_covered_is_no_screen(self) -> None:
        """Two people are logged in at the screen: only the one in front has the seat now."""
        self.set("afar", SEAT + "Seat=seat0\n")
        self.run_script()
        self.assertEqual(self.calls("caramos-convert"), ["caramos-convert "])

    def test_the_screen_of_somebody_else_is_no_screen(self) -> None:
        self.set("seat", SEAT.replace("User=1000", "User=1001"))
        self.run_script()
        self.assertEqual(self.calls("caramos-convert"), ["caramos-convert "])

    def test_without_sudo_from_a_person_it_asks_in_the_terminal(self) -> None:
        self.set("seat", SEAT)
        self.run_script(SUDO_UID=None)
        self.assertEqual(self.calls("caramos-convert"), ["caramos-convert "])

    def test_root_itself_is_nobody_at_the_screen(self) -> None:
        """sudo in a shell of root sets SUDO_UID=0."""
        self.set("seat", SEAT.replace("User=1000", "User=0"))
        self.run_script(SUDO_UID="0")
        self.assertEqual(self.calls("caramos-convert"), ["caramos-convert "])

    def test_the_terminal_form_waits_for_the_unit_of_the_postinst(self) -> None:
        self.set("unit", "activating\nactivating\ninactive\n")
        self.run_script()
        calls = [line for line in self.calls() if line.split(" ")[0] in ("sleep", "caramos-convert")]
        self.assertEqual(calls, ["sleep 1", "sleep 1", "caramos-convert "])

    def test_a_window_that_cannot_start_is_not_called_open(self) -> None:
        self.set("seat", SEAT)
        self.set("convert-status", "1\n")
        self.run_script()
        self.assertEqual(self.calls("caramos-convert"), ["caramos-convert --window"])
        self.assertNotIn("is opening on the screen", self.output())
        self.assertIn("sudo caramos-convert", self.output())

    def test_nobody_else_can_change_the_file_before_the_install(self) -> None:
        for umask in (0o000, 0o022, 0o077):
            with self.subTest(umask=oct(umask)):
                self.run_script(umask=umask)
                self.assert_installed()
                self.assertEqual(self.read("modes").split(), ["drwxr-xr-x", "-rw-r--r--"])

    def test_without_any_terminal_it_says_the_command(self) -> None:
        self.tty.unlink()
        self.run_script()
        self.assert_installed()
        self.assertEqual(self.calls("caramos-convert"), [])
        self.assertIn("sudo caramos-convert", self.output())

    def test_a_second_run_is_harmless(self) -> None:
        self.set("seat", SEAT)
        self.run_script()
        first = self.calls()
        (self.scene / "log").unlink()
        self.run_script()
        self.assert_installed()
        folder = re.compile(r"caramos-mint\.\w+")
        self.assertEqual([folder.sub("…", line) for line in self.calls()], [folder.sub("…", line) for line in first])

    def test_a_converted_computer_is_told_so(self) -> None:
        self.run_script()
        (self.scene / "log").unlink()
        (self.root / "var/lib/dpkg/status").write_text(
            "Package: caramos-settings-common\nStatus: install ok installed\nVersion: 1.7.0\n\n", encoding="utf-8")
        self.run_script()
        self.assert_nothing_installed()
        self.assertIn(self.refusal("caramos"), self.result.stderr)

    def test_with_wget_only(self) -> None:
        curl = (self.bin / "curl").read_text()
        self.without("curl")
        write_executable(self.bin / "wget", curl.replace("-o)", "-O)"))
        self.run_script()
        self.assert_installed()
        self.assertTrue(self.calls("wget")[0].endswith(URL))

    def test_with_wget_a_wrong_file_is_refused_by_its_checksum(self) -> None:
        """wget follows a redirect to http (--https-only is for recursive downloads): the checksum is the guard."""
        curl = (self.bin / "curl").read_text()
        self.without("curl")
        write_executable(self.bin / "wget", curl.replace("-o)", "-O)"))
        self.set("download", "other")
        self.run_script()
        self.assert_nothing_installed()
        self.assertIn("SHA-256", self.result.stderr)
        self.assertNotIn("--https-only", self.calls("wget")[0])

    def test_without_curl_and_wget(self) -> None:
        self.without("curl")
        self.run_script()
        self.assert_nothing_installed()
        self.assertIn("curl", self.result.stderr)

    def test_curl_takes_https_only(self) -> None:
        self.run_script()
        line = self.calls("curl")[0]
        self.assertIn("--proto =https --proto-redir =https", line)
        self.assertTrue(line.endswith(URL))

    def test_a_download_that_stands_still_ends(self) -> None:
        """Without these two a curl whose cable is pulled out in the middle waits for ever (seen on 24/12/2026)."""
        self.run_script()
        line = self.calls("curl")[0]
        self.assertIn("--speed-limit 1 --speed-time 30", line)
        # Without this one curl begins again three times, 154 seconds in all (measured in the review of 1.0.1).
        self.assertIn("--retry-max-time 30", line)

    def test_vietnamese_alone_on_a_vietnamese_computer(self) -> None:
        self.run_script(LANG="vi_VN.UTF-8")
        self.assertIn("Tải chương trình", self.output())
        self.assertNotIn("Downloading", self.output())
        self.run_script(LANG=None)
        self.assertIn("Downloading", self.output())
        (self.root / "etc/default").mkdir(parents=True)
        (self.root / "etc/default/locale").write_text('LANG="vi_VN.UTF-8"\n')
        self.run_script(LANG=None)
        self.assertNotIn("Downloading", self.output())

    def test_english_beside_the_vietnamese_elsewhere(self) -> None:
        self.run_script()
        out = self.output()
        self.assertLess(out.index("Tải chương trình"), out.index("Downloading"))


class DownloadTests(ScriptCase):
    def test_a_wrong_checksum_stops_it(self) -> None:
        self.set("download", "other")
        self.run_script()
        self.assert_nothing_installed()
        self.assertIn("SHA-256", self.result.stderr)
        self.assertIn("Nothing on the computer has changed", self.result.stderr)

    def test_a_file_that_was_cut_is_a_wrong_checksum(self) -> None:
        self.set("download", "short")
        self.run_script()
        self.assert_nothing_installed()
        self.assertIn("SHA-256", self.result.stderr)

    def test_a_download_that_breaks_off(self) -> None:
        self.set("download", "broken")
        self.run_script()
        self.assert_nothing_installed()
        self.assertIn("Check the network", self.result.stderr)

    def test_no_network(self) -> None:
        self.set("download", "offline")
        self.run_script()
        self.assert_nothing_installed()
        self.assertIn("Không tải được file", self.result.stderr)

    def test_a_file_that_is_no_longer_on_the_server(self) -> None:
        self.set("download", "gone")
        self.run_script()
        self.assert_nothing_installed()
        self.assertIn("copy the line again", self.result.stderr)
        self.assertNotIn("Check the network", self.result.stderr)

    def test_a_disk_that_fills_up_after_the_download(self) -> None:
        """"Run it again in a few minutes" helps nobody then."""
        self.set("no-room", "support.sh room")
        self.run_script()
        self.assertEqual(1, self.result.returncode)
        self.assert_nothing_installed()
        self.assertIn("The disk is full", self.result.stderr)
        self.assertNotIn("cannot be read", self.result.stderr)

    def test_an_install_whose_log_has_no_room(self) -> None:
        """It worked, and says so."""
        self.set("no-room", "update.log install.log room")
        self.run_script()
        self.assertEqual(0, self.result.returncode, self.result.stderr)
        self.assertIn("Installed.", self.output())
        self.assertNotIn("E:", self.result.stderr)

    def test_a_failed_install_whose_log_has_no_room(self) -> None:
        self.set("no-room", "update.log install.log room")
        (self.scene / "words").write_text("E: Sub-process /usr/bin/dpkg returned an error code (1)\n")
        self.set("apt-install", "words")
        self.run_script()
        self.assertEqual(1, self.result.returncode)
        self.assertIn("The disk is full", self.result.stderr)

    def test_no_private_folder(self) -> None:
        """mktemp has only a line in English."""
        for language, words in (("vi_VN.UTF-8", "Ổ đĩa hết chỗ hoặc không ghi được"), ("en_US.UTF-8", "The disk is full or cannot be written")):
            with self.subTest(language=language):
                self.tmp.chmod(0o500)
                self.addCleanup(self.tmp.chmod, 0o700)
                self.run_script(LANG=language)
                self.assertEqual(1, self.result.returncode)
                self.assertIn(words, self.result.stderr)
                self.assertEqual([], self.calls("curl"))

    def test_a_disk_that_is_full_at_the_download(self) -> None:
        self.set("download", "full")
        self.run_script()
        self.assert_nothing_installed()
        self.assertIn("The disk is full", self.result.stderr)
        self.assertNotIn("Check the network", self.result.stderr)

    def test_another_package_with_the_same_checksum_cannot_be(self) -> None:
        """The checksum is the one written into the script: a new .deb on the server is refused too."""
        other = self.build_deb(self.top / "other", "noble-backports")
        shutil.copy(other, self.scene / "served.deb")
        self.run_script()
        self.assert_nothing_installed()


class RefusalTests(ScriptCase):
    def refused(self, code: str) -> None:
        self.run_script()
        self.assert_nothing_installed()
        self.assertIn(self.refusal(code), self.result.stderr)

    def test_each_refusal_of_the_package(self) -> None:
        machines_of = {
            "lmde": lambda: machines.lmde(self.root),
            "mint-old": lambda: machines.mint(self.root, "21.3"),
            "mint-27": lambda: machines.mint(self.root, "27"),
            "mint-new": lambda: machines.mint(self.root, "22.4"),
            "mate": lambda: machines.mint(self.root, "22.3", "MATE"),
            "edition": lambda: machines.mint(self.root, "22.3", "KDE"),
        }
        for code, make in machines_of.items():
            with self.subTest(code=code):
                make()
                self.refused(code)
                (self.scene / "log").unlink()

    def test_caramos_ota_alone(self) -> None:
        (self.root / "var/lib/dpkg/status").write_text(
            "Package: caramos-ota\nStatus: install ok installed\nVersion: 1.6.0\n\n", encoding="utf-8")
        self.refused("caramos-ota")

    def test_vietnamese_alone_for_a_refusal_too(self) -> None:
        machines.mint(self.root, "27")
        self.run_script(LANG="vi_VN.UTF-8")
        vietnamese, english = self.refusal("mint-27").splitlines()
        self.assertIn(vietnamese, self.result.stderr)
        self.assertNotIn(english, self.result.stderr)

    def test_a_conversion_that_was_cut_goes_on(self) -> None:
        machines.lmde(self.root)
        (self.root / "var/lib/caramos").mkdir(parents=True)
        (self.root / "var/lib/caramos/converting").write_text("{}\n")
        self.run_script()
        self.assert_installed()

    def test_not_mint_before_the_download(self) -> None:
        machines.ubuntu(self.root)
        self.run_script()
        self.assert_nothing_installed()
        self.assertEqual(self.calls("curl"), [])
        self.assertIn("does not run Linux Mint", self.result.stderr)

    def test_not_amd64_before_the_download(self) -> None:
        self.set("arch", "arm64\n")
        self.run_script()
        self.assert_nothing_installed()
        self.assertEqual(self.calls("curl"), [])
        self.assertIn("64-bit Intel or AMD", self.result.stderr)

    def test_without_dpkg(self) -> None:
        self.without("dpkg")
        self.run_script()
        self.assert_nothing_installed()
        self.assertEqual(self.calls("curl"), [])

    def test_without_sudo(self) -> None:
        self.set("uid", "1000\n")
        self.run_script(SUDO_UID=None)
        self.assert_nothing_installed()
        self.assertEqual(self.calls("curl"), [])
        self.assertIn("curl -fsSL https://caramos.vietnamlinuxfamily.net/install-caramos-mint.sh | sudo bash",
                      self.result.stderr)


class AptTests(ScriptCase):
    def test_it_waits_for_the_update_manager(self) -> None:
        self.set("apt-install", "lock\nlock\nok\n")
        self.run_script()
        self.assert_installed()
        self.assertEqual(len(self.calls("apt-get")), 4)
        self.assertEqual(self.output().count("Update Manager of Linux Mint or another installer"), 1)
        self.assertEqual(self.calls("sleep"), ["sleep 10", "sleep 10"])

    def test_it_waits_at_the_update_too(self) -> None:
        self.set("apt-update", "lock\nok\n")
        self.run_script()
        self.assert_installed()
        self.assertEqual(len(self.calls("sleep")), 1)

    def test_a_lock_that_stays(self) -> None:
        self.script = self.script.replace("\nWAIT_TRIES=90\n", "\nWAIT_TRIES=3\n")
        self.set("apt-install", "lock\n" * 5)
        self.run_script()
        self.assertEqual(self.result.returncode, 1)
        self.assertEqual(len(self.calls("sleep")), 2)
        self.assertIn("still running after 15 minutes", self.result.stderr)
        self.assertEqual(self.calls("caramos-convert"), [])

    def test_what_apt_says_in_plain_words(self) -> None:
        words = {
            "E: dpkg was interrupted, you must manually run 'sudo dpkg --configure -a' to correct the problem.":
                "sudo dpkg --configure -a",
            "E: You don't have enough free space in /var/cache/apt/archives/.": "The disk is full",
            "E: Unable to correct problems, you have held broken packages.": "Update Manager",
            "E: Failed to fetch http://archive.ubuntu.com/ubuntu/pool/main/p/python3/x.deb  Temporary failure resolving":
                "Check the network",
            "E: Packages were downgraded and -y was used without --allow-downgrades.": "a newer version",
            "E: Sub-process /usr/bin/dpkg returned an error code (1)": "lines that begin with E:",
        }
        for said, told in words.items():
            with self.subTest(said=said):
                self.set("said", said + "\n")
                self.set("apt-install", "said\n")
                (self.scene / "log").unlink(missing_ok=True)
                self.run_script()
                self.assertEqual(self.result.returncode, 1)
                self.assertIn(told, self.result.stderr)
                self.assertIn("has not been converted", self.result.stderr)
                self.assertEqual(self.calls("caramos-convert"), [])

    def test_apt_speaks_english_to_the_script_on_a_vietnamese_computer(self) -> None:
        """The reasons are found by apt's words, and Vietnamese is the language of most people this is made for."""
        vietnamese = {"LANG": "vi_VN.UTF-8", "LANGUAGE": "vi:en", "LC_ALL": "vi_VN.UTF-8"}
        for said, told in (("E: You don't have enough free space in /var/cache/apt/archives/.", "Ổ đĩa hết chỗ"),
                           ("E: Unable to correct problems, you have held broken packages.", "gói phần mềm hỏng"),
                           ("E: Failed to fetch http://x/y.deb  Could not connect to x:80", "kiểm tra mạng")):
            with self.subTest(said=said):
                self.set("said", said + "\n")
                self.set("apt-install", "said\n")
                self.run_script(**vietnamese)
                self.assertEqual(self.result.returncode, 1)
                self.assertIn(told, self.result.stderr)
        self.set("apt-install", "lock\nok\n")
        self.run_script(**vietnamese)
        self.assert_installed()
        self.assertIn("Trình cập nhật của Linux Mint", self.output())

    def test_an_update_that_fails_does_not_stop_it(self) -> None:
        self.set("said", "E: The repository 'http://ppa.example/x noble Release' does not have a Release file.\n")
        self.set("apt-update", "said\n")
        self.run_script()
        self.assert_installed()
        self.assertIn("A software source could not be updated", self.output())

    def test_an_install_that_says_ok_but_leaves_nothing(self) -> None:
        write_executable(self.bin / "dpkg-query", "#!/bin/sh\nexit 1\n")
        self.run_script()
        self.assertEqual(self.result.returncode, 1)
        self.assertEqual(self.calls("caramos-convert"), [])


class CutConversionTests(ScriptCase):
    """The power went off in the middle of a conversion: the converter is there and repairs what apt stumbles over."""

    INTERRUPTED = "E: dpkg was interrupted, you must manually run 'sudo dpkg --configure -a' to correct the problem."

    def setUp(self) -> None:
        super().setUp()
        self.script = self.script.replace("\nWAIT_TRIES=90\n", "\nWAIT_TRIES=3\n")
        (self.root / "var/lib/caramos").mkdir(parents=True)
        (self.root / "var/lib/caramos/converting").write_text("{}\n")
        (self.scene / "installed").touch()

    def assert_goes_on(self, *arguments: str) -> None:
        self.assertEqual(self.result.returncode, 0, self.output())
        self.assertEqual(self.calls("caramos-convert"), [" ".join(["caramos-convert", *arguments]) if arguments
                                                         else "caramos-convert "])
        for wrong in ("dpkg --configure -a\n", "has not been converted", "install all updates", "has changed",
                      "leaves everything as it is", "asks you"):
            self.assertNotIn(wrong, self.output().replace(self.INTERRUPTED, ""))
        self.assertIn("continues", self.output())

    def test_an_install_that_apt_refuses(self) -> None:
        for said in (self.INTERRUPTED, "E: Unmet dependencies. Try 'apt --fix-broken install' with no packages."):
            for seat in (True, False):
                with self.subTest(said=said, seat=seat):
                    (self.scene / "log").unlink(missing_ok=True)
                    (self.scene / "seat").unlink(missing_ok=True)
                    if seat:
                        self.set("seat", SEAT)
                    self.set("said", said + "\n")
                    self.set("apt-update", "said\n")
                    self.set("apt-install", "said\n")
                    self.run_script()
                    self.assert_goes_on(*(["--window"] if seat else []))

    def test_a_lock_that_stays(self) -> None:
        for what in ("update", "install"):
            with self.subTest(what=what):
                (self.scene / "log").unlink(missing_ok=True)
                (self.scene / "apt-update").unlink(missing_ok=True)
                self.set(f"apt-{what}", "lock\n" * 3)
                self.run_script()
                self.assert_goes_on()

    def test_an_install_that_works(self) -> None:
        """A newer package with a repair in it still arrives, and no sentence speaks of an untouched computer."""
        self.run_script()
        self.assert_installed()
        self.assert_goes_on()

    def test_without_any_terminal(self) -> None:
        self.tty.unlink()
        self.run_script()
        self.assertEqual(self.result.returncode, 0)
        self.assertIn("sudo caramos-convert", self.output())
        self.assertNotIn("has changed", self.output())

    def test_a_download_that_fails_does_not_call_the_computer_unchanged(self) -> None:
        for download in ("offline", "other"):
            with self.subTest(download=download):
                self.set("download", download)
                self.run_script()
                self.assert_nothing_installed()
                self.assertNotIn("has changed", self.output())

    def test_without_the_converter_it_stops(self) -> None:
        (self.scene / "installed").unlink()
        self.set("said", self.INTERRUPTED + "\n")
        self.set("apt-install", "said\n")
        self.run_script()
        self.assertEqual(self.result.returncode, 1)
        self.assertEqual(self.calls("caramos-convert"), [])
        self.assertIn("Run sudo dpkg --configure -a", self.result.stderr)

    def test_without_a_conversion_it_stops_though_the_converter_is_there(self) -> None:
        (self.root / "var/lib/caramos/converting").unlink()
        self.set("said", self.INTERRUPTED + "\n")
        self.set("apt-install", "said\n")
        self.run_script()
        self.assertEqual(self.result.returncode, 1)
        self.assertEqual(self.calls("caramos-convert"), [])


class OtherShellTests(ScriptCase):
    def test_sh_says_what_to_type(self) -> None:
        """`curl … | sudo sh` ended with "Syntax error: redirection unexpected"."""
        dash = shutil.which("dash")
        if not dash:
            self.skipTest("no dash")
        ended = subprocess.run([dash], input=self.script, capture_output=True, text=True, timeout=60, check=False,
                               env={"PATH": str(self.top / "nothing"), "LANG": "vi_VN"})
        self.assertEqual((1, ""), (ended.returncode, ended.stdout))
        self.assertIn("cần bash", ended.stderr)
        self.assertIn("| sudo bash\n", ended.stderr)
        self.assertNotIn("error", ended.stderr.lower())


class CutScriptTests(ScriptCase):
    # Runs each beginning of the script. No program can be found there, and bash gives every name that it does not find
    # to command_not_found_handle: that stands in for all of them, also for one that only a cut makes ("make" of
    # make_work, "w" of wget). What a builtin such as `set` prints would be on stdout.
    CUTS = """\
        LC_ALL=C
        IFS= read -r -d '' text < "$1"
        command_not_found_handle() { printf '%s\\n' "$*" >> "$LOG"; }
        export -f command_not_found_handle
        export PATH="$2"
        for ((end = $3; end < ${#text}; end += $4)); do
            printf '%s' "${text:0:end}" | "$BASH" 2>/dev/null
        done
        exit 0
        """

    def cuts(self, text: str, first: int = 1) -> tuple[str, str]:
        """(what was called, what was printed) by all the beginnings of `text` from `first` bytes on."""
        whole, empty, log = self.top / "whole.sh", self.top / "empty", self.top / "called"
        whole.write_text(text, encoding="utf-8")
        empty.mkdir(exist_ok=True)
        log.write_text("")
        workers = os.cpu_count() or 1
        runs = [subprocess.Popen([shutil.which("bash"), "-c", textwrap.dedent(self.CUTS), "cuts", str(whole), str(empty),
                                  str(first + worker), str(workers)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 text=True, env={"LOG": str(log), "TMPDIR": str(self.tmp), "SUDO_UID": PERSON})
                for worker in range(workers)]
        printed = "".join(run.communicate(timeout=800)[0] for run in runs)
        self.assertEqual([run.returncode for run in runs], [0] * workers)
        return log.read_text(), printed

    def test_a_script_cut_at_any_byte_runs_nothing(self) -> None:
        # Up to the byte before the closing brace; with the brace the script is whole.
        self.assertEqual(self.cuts(self.script.rstrip("\n")), ("", ""))

    def test_the_cuts_would_be_seen(self) -> None:
        """The same with a script without braces around it, and with the whole one: the stand-ins are called."""
        called, _ = self.cuts("f() { :; }\nmake_work x\n")
        self.assertIn("make\n", called)
        called, _ = self.cuts(self.script + "#", len(self.script.encode()))
        self.assertIn("id -u", called)

    def test_everything_is_in_braces(self) -> None:
        lines = TEMPLATE.read_text(encoding="utf-8").splitlines()
        code = [line for line in lines if line and not line.startswith("#")]
        # Before the braces there is only the word to a shell that is not bash; the cuts above go through it too.
        start = code.index("{")
        guard = code[:start]
        self.assertEqual((guard[0], guard[-2:]), ('[ -n "${BASH_VERSION:-}" ] || {', ["    exit 1", "}"]))
        self.assertTrue(all(line.startswith("    echo ") for line in guard[1:-2]), guard)
        self.assertEqual(code[-2:], ['main "$@"', "}"])
        self.assertEqual(lines[-1], "}")


class TemplateTests(ScriptCase):
    def test_the_unfilled_template_stops_with_one_sentence(self) -> None:
        self.run_script(self.place(TEMPLATE.read_text(encoding="utf-8")))
        self.assertEqual(self.result.returncode, 1)
        self.assertEqual(self.read("log"), "")
        self.assertIn("unfilled template", self.result.stderr)
        self.assertEqual(self.result.stdout, "")

    def test_a_half_filled_one_too(self) -> None:
        half = self.script.replace(f"DEB_URL='{URL}'", f"DEB_URL='http://download.example/{NAME}'")
        self.run_script(half)
        self.assertIn("unfilled template", self.result.stderr)
        self.assertEqual(self.read("log"), "")

    def test_the_values_of_the_file(self) -> None:
        sha = subprocess.run(["sha256sum", str(self.deb)], capture_output=True, text=True, check=True).stdout.split()[0]
        for line in (f"DEB_VERSION='{VERSION}'", f"DEB_URL='{URL}'", f"DEB_SHA256='{sha}'"):
            self.assertEqual(self.script.splitlines().count(line), 1, line)


class FillTests(ScriptCase):
    def refuse(self, deb: Path | str, url: str, says: str) -> None:
        out = self.top / "refused.sh"
        result = subprocess.run([str(FILL), str(deb), url, str(out)], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(says, result.stderr)
        self.assertFalse(out.exists())
        self.assertEqual([path.name for path in self.top.iterdir() if path.name.startswith("refused")], [])

    def test_unreleased_is_refused(self) -> None:
        self.refuse(self.build_deb(self.top / "unreleased", "UNRELEASED"), URL, "UNRELEASED")

    def test_missing_values_are_refused(self) -> None:
        self.refuse(self.deb, "", "no address")
        self.refuse(self.top / "none" / NAME, URL, "no such file")
        self.refuse("", URL, "no .deb")

    def test_bad_addresses_are_refused(self) -> None:
        for url, says in ((f"http://download.example/{NAME}", "https://"),
                          ("https://download.example/tai/linux-mint", f"/{NAME}"),
                          (f"https://download.example/{NAME}?x=1", "?"),
                          (f"https://download.example/a b/{NAME}", "spaces"),
                          (f"https://download.example/[1-2]/{NAME}", "brackets"),
                          (f"https://download.example/{{a,b}}/{NAME}", "brackets"),
                          (f"https://{NAME}", f"/{NAME}"),
                          (f"https://download.example/caramos-convert_0.9.0_all.deb", f"/{NAME}")):
            with self.subTest(url=url):
                self.refuse(self.deb, url, says)

    def test_a_file_with_another_name_is_refused(self) -> None:
        other = self.top / "renamed.deb"
        shutil.copy(self.deb, other)
        self.refuse(other, URL, NAME)

    def test_the_make_target(self) -> None:
        version = subprocess.run(["dpkg-parsechangelog", "-S", "Version"], cwd=PACKAGE, capture_output=True, text=True,
                                 check=True).stdout.strip()
        result = subprocess.run(["make", "-n", "-C", str(PACKAGE), "web", f"URL={URL}"], capture_output=True,
                                text=True, check=True)
        self.assertIn(f"web/fill.sh 'build/caramos-convert_{version}_all.deb' '{URL}' 'build/install-caramos-mint.sh'",
                      result.stdout)

    def test_the_filled_file_is_readable_by_everybody(self) -> None:
        out = self.top / "filled.sh"
        self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o644)
        self.assertNotIn("@VERSION@", out.read_text())


if __name__ == "__main__":
    unittest.main()
