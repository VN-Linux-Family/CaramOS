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
            ok) cp "$SCENE/served.deb" "$out" ;;
            offline) echo 'curl: (6) Could not resolve host: download.example' >&2; exit 6 ;;
            broken) head -c 3000 "$SCENE/served.deb" > "$out"; echo 'curl: (18) end of response' >&2; exit 18 ;;
            short) head -c 3000 "$SCENE/served.deb" > "$out" ;;
            other) printf 'not the package\\n' > "$out" ;;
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
    # Each call takes the next line of $SCENE/apt-<update|install>: ok, lock, or a file of apt's words to print.
    "apt-get": """\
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
            is-active) cat "$SCENE/unit" 2>/dev/null || echo inactive ;;
            list-jobs) ;;
        esac
        """,
    "loginctl": """\
        case "$1 $2" in
            'show-seat seat0') [ -e "$SCENE/seat" ] && echo c2 ;;
            'show-session c2') cat "$SCENE/seat" ;;
            'show-session 7') cat "$SCENE/own" ;;
        esac
        """,
    "caramos-convert": """\
        echo 'the text form asks here'
        exit "$(cat "$SCENE/convert-status" 2>/dev/null || echo 4)"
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

    def run_script(self, script: str | None = None, **env: str) -> subprocess.CompletedProcess:
        """`curl … | sudo bash`: the script on bash's stdin, as root after sudo, with a person behind it."""
        environment = {"PATH": str(self.bin), "SCENE": str(self.scene), "TMPDIR": str(self.tmp), "SUDO_UID": PERSON,
                       "SUDO_USER": "an", "LANG": "en_US.UTF-8", "HOME": "/root", **env}
        environment = {key: value for key, value in environment.items() if value is not None}
        before = self.tree(self.root)
        # A line after the end, as a pipe may still hold: a program that reads its stdin would eat it.
        text = (self.script if script is None else script) + "# the pipe goes on\n"
        result = subprocess.run([str(self.bin / "bash")], input=text,
                                capture_output=True, text=True, env=environment, timeout=60, check=False)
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

    def test_the_screen_of_somebody_else_is_no_screen(self) -> None:
        self.set("seat", SEAT.replace("User=1000", "User=1001"))
        self.run_script()
        self.assertEqual(self.calls("caramos-convert"), ["caramos-convert "])

    def test_without_sudo_from_a_person_it_asks_in_the_terminal(self) -> None:
        self.set("seat", SEAT)
        self.run_script(SUDO_UID=None)
        self.assertEqual(self.calls("caramos-convert"), ["caramos-convert "])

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
        self.assertIn("--https-only", self.calls("wget")[0])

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
        self.assertIn("still at work after 15 minutes", self.result.stderr)
        self.assertEqual(self.calls("caramos-convert"), [])

    def test_what_apt_says_in_plain_words(self) -> None:
        words = {
            "E: dpkg was interrupted, you must manually run 'sudo dpkg --configure -a' to correct the problem.":
                "sudo dpkg --configure -a",
            "E: You don't have enough free space in /var/cache/apt/archives/.": "The disk is full",
            "E: Unable to correct problems, you have held broken packages.": "Update Manager",
            "E: Failed to fetch http://archive.ubuntu.com/ubuntu/pool/main/p/python3/x.deb  Temporary failure resolving":
                "Check the network",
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


class CutScriptTests(ScriptCase):
    def test_a_script_cut_anywhere_runs_nothing(self) -> None:
        """Every end of a line, and every 97th byte between them."""
        data = self.script.encode("utf-8")
        ends = {i + 1 for i, byte in enumerate(data) if byte == 0x0A} | set(range(1, len(data), 97))
        ends.discard(len(data))
        script = "\n".join(f"head -c {end} \"$1\" | bash >/dev/null 2>&1" for end in sorted(ends))
        whole = self.top / "whole.sh"
        whole.write_bytes(data)
        self.set("seat", SEAT)
        subprocess.run([str(self.bin / "bash"), "-c", script, "cuts", str(whole)], check=False, timeout=600,
                       env={"PATH": str(self.bin), "SCENE": str(self.scene), "TMPDIR": str(self.tmp),
                            "SUDO_UID": PERSON})
        self.assertEqual(self.read("log"), "")
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertGreater(len(ends), 300)

    def test_main_is_called_last_in_braces(self) -> None:
        self.assertTrue(TEMPLATE.read_text(encoding="utf-8").endswith('\n{\n    main "$@"\n}\n'))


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
                          (f"https://{NAME}", f"/{NAME}"),
                          (f"https://download.example/caramos-convert_0.9.0_all.deb", f"/{NAME}")):
            with self.subTest(url=url):
                self.refuse(self.deb, url, says)

    def test_a_file_with_another_name_is_refused(self) -> None:
        other = self.top / "renamed.deb"
        shutil.copy(self.deb, other)
        self.refuse(other, URL, NAME)

    def test_the_make_target(self) -> None:
        result = subprocess.run(["make", "-n", "-C", str(PACKAGE), "web", f"URL={URL}"], capture_output=True,
                                text=True, check=True)
        self.assertIn(f"web/fill.sh 'build/{NAME}' '{URL}' 'build/install-caramos-mint.sh'", result.stdout)

    def test_the_filled_file_is_readable_by_everybody(self) -> None:
        out = self.top / "filled.sh"
        self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o644)
        self.assertNotIn("@VERSION@", out.read_text())


if __name__ == "__main__":
    unittest.main()
