"""Hook 0260: the question at the end of the live session, "remove the medium, then press Enter".

data/casper/casper-stop is the file of casper 1.498 (Ubuntu 24.04, GPL-3+, Canonical), as it is in the image; casper 26.04.2 of
Ubuntu 26.04 has the same one."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HOOK = ROOT / "config/hooks/live/0260-casper-stop.hook.chroot"
STOCK = Path(__file__).parent / "data/casper/casper-stop"

# plymouthd forgets a key that nobody waits for. The person presses Enter while the medium comes out.
PLYMOUTH = """#!/bin/sh
case "$1" in
    --ping) exit 0 ;;
    message) printf '%s\\n' "$2" >> said ;;
    watch-keystroke) : > watching; for _ in $(seq 30); do [ -e key ] && exit 0; sleep 0.1; done; echo "nobody heard Enter" >> said; exit 1 ;;
esac
"""
EJECT = "#!/bin/sh\nsleep 0.5\n[ ! -e watching ] || : > key\n"


class CasperStop(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.script = self.folder / "casper-stop"
        shutil.copyfile(STOCK, self.script)

    def hook(self, script=None):
        return subprocess.run(["bash", str(HOOK)], capture_output=True, text=True,
                              env={**os.environ, "CASPER_STOP": str(script or self.script)})

    def end_of_session(self, lang, installer=None):
        """The part of casper-stop from the question to the end, with stand-ins for the splash and the drive. installer: the
        language chosen in the installer, as debconf keeps it."""
        text = self.script.read_text(encoding="utf-8")
        part = text[text.index("    # XXX - i18n"):text.rindex("\n}\n\ndo_stop")]
        for name, body in {"plymouth": PLYMOUTH, "eject": EJECT, "chvt": "#!/bin/sh\n", "clear": "#!/bin/sh\n"}.items():
            tool = self.folder / name
            tool.write_text(body)
            tool.chmod(0o755)
        (self.folder / "locale").write_text(f'LANG="{lang}"\n')
        if installer:
            (self.folder / "config.dat").write_text(
                "Name: debconf/language\nTemplate: debconf/language\nValue: en\nOwners: d-i\n\n"
                f"Name: debian-installer/locale\nTemplate: debian-installer/locale\nValue: {installer}\nOwners: d-i\n\n"
                "Name: debian-installer/main-menu\nTemplate: debian-installer/main-menu\nValue: x\n\n")
        part = part.replace("/bin/plymouth", "./plymouth").replace("/dev/tty1", "/dev/null").replace("/etc/default/locale", "./locale")
        part = part.replace("/var/cache/debconf/config.dat", "./config.dat")
        run = subprocess.run(["sh", "-c", f"do_stop() {{\nprompt=1 watch= device=/dev/sr0\n{part}\n}}\ndo_stop"], cwd=self.folder, capture_output=True,
                             text=True, timeout=20, env={"PATH": f"{self.folder}:{os.environ['PATH']}"})
        self.assertEqual(run.stderr, "")
        return (self.folder / "said").read_text(encoding="utf-8").splitlines()

    def test_enter_is_heard_while_the_medium_still_comes_out(self):
        self.assertEqual(self.hook().returncode, 0)
        self.assertNotIn("nobody heard Enter", self.end_of_session("en_US.UTF-8"))

    def test_the_question_is_in_the_language_of_the_session(self):
        self.hook()
        self.assertEqual(self.end_of_session("vi_VN.UTF-8"), ["--text=Rút USB cài đặt ra, rồi nhấn Enter."])
        (self.folder / "said").unlink()
        for name in ("watching", "key"):
            (self.folder / name).unlink(missing_ok=True)
        self.assertEqual(self.end_of_session("en_US.UTF-8"), ["--text=Please remove the installation medium, then press ENTER: "])

    def test_the_question_is_in_the_language_chosen_in_the_installer(self):
        """The live session of Xfce is English: who installed in Vietnamese got the question in English (the first trial of 2.0)."""
        self.hook()
        for lang, installer, said in (("en_US.UTF-8", "vi_VN.UTF-8", "Rút USB cài đặt ra, rồi nhấn Enter."),
                                      ("vi_VN.UTF-8", "en_US.UTF-8", "Please remove the installation medium, then press ENTER: ")):
            with self.subTest(installer=installer):
                for name in ("said", "watching", "key"):
                    (self.folder / name).unlink(missing_ok=True)
                self.assertEqual(self.end_of_session(lang, installer), [f"--text={said}"])

    def test_everything_that_runs_is_read_before_casper_copies_and_ejects(self):
        """PID 1 stopped for good when a part of a library was not in memory and the medium was out: casper's own copying leaves out
        every library that ldd names by a link, such as libzstd.so.1."""
        self.hook()
        text = self.script.read_text(encoding="utf-8")
        read = next(line for line in text.splitlines() if "/proc/[0-9]*/maps" in line)
        self.assertLess(text.index(read), text.index('cache_path "$path"\n    done\n\n    device='))
        self.assertLess(text.index(read), text.index("eject -p"))
        maps = self.folder / "1"
        maps.mkdir()
        used, device = self.folder / "usr/lib", self.folder / "dev"
        for folder in (used, device):
            folder.mkdir(parents=True)
        for name in ("systemd", "libc.so.6"):
            (used / name).write_text(name + "\n")
        os.mkfifo(device / "card0")  # a device that would never end
        lines = [f"7f0-7f1 r-xp 0 00:1b 5 {path}\n" for path in (used / "systemd", used / "systemd", used / "libc.so.6", device / "card0")]
        (maps / "maps").write_text("".join(lines) + "7f2-7f3 rw-p 0 00:00 0\n7f4-7f5 rw-p 0 00:00 0 [heap]\n")
        read = read.replace("/proc/", f"{self.folder}/").replace('"^/usr/"', f'"^{self.folder}/usr/"').replace("> /dev/null", "> read")
        subprocess.run(["sh", "-ec", read], cwd=self.folder, check=True, timeout=10)
        self.assertEqual((self.folder / "read").read_text(), "systemd\nlibc.so.6\n")

    def test_twice_is_once_and_another_casper_stops_the_build(self):
        self.assertEqual(self.hook().returncode, 0)
        once = self.script.read_bytes()
        self.assertEqual(self.hook().returncode, 0)
        self.assertEqual(self.script.read_bytes(), once)
        self.assertEqual(subprocess.run(["sh", "-n", str(self.script)]).returncode, 0)
        stock = STOCK.read_text(encoding="utf-8")
        for other in (stock.replace("plymouth message", "plymouth say"), stock + "# a later version\n"):
            self.script.write_text(other, encoding="utf-8")
            run = self.hook()
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("khác bản đã biết", run.stderr)
            self.assertEqual(self.script.read_text(encoding="utf-8"), other)


if __name__ == "__main__":
    unittest.main()
