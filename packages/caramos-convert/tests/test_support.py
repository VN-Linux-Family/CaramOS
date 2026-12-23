"""support/support.sh: which computer CaramOS converts, and what the others are told (design 4.6; TC-CONV-04, 08)."""

from __future__ import annotations

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import machines

SUPPORT = Path(__file__).resolve().parents[1] / "support/support.sh"
# Every answer but ok.
REFUSALS = (
    "arch",
    "caramos",
    "caramos-ota",
    "not-mint",
    "lmde",
    "mint-old",
    "mint-27",
    "mint-new",
    "mate",
    "edition",
)
JOURNAL = "var/lib/caramos/converting"
VIETNAMESE_LETTER_RE = re.compile("[ăâđêôơưàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ]", re.IGNORECASE)


class SupportCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-support-")
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.root = self.new_root("root")

    def new_root(self, name: str) -> Path:
        root = self.top / name
        (root / "var/lib/dpkg").mkdir(parents=True)
        (root / "var/lib/dpkg/status").touch()
        return root

    def dpkg_status(self, *packages: tuple[str, str]) -> None:
        """dpkg's status file with these (package, state) between two others, as dpkg writes it."""
        stanzas = [
            f"Package: {name}\nStatus: install ok {state}\nPriority: optional\nArchitecture: all\nVersion: 1\n"
            f"Description: x\n names caramos-desktop-cinnamon and\n Package: caramos-ota\n"
            for name, state in (("bash", "installed"), *packages, ("zlib1g", "installed"))
        ]
        (self.root / "var/lib/dpkg/status").write_text("\n".join(stanzas) + "\n", encoding="utf-8")

    def shell(self, call: str, *args: str) -> tuple[int, str]:
        """A call of a function of support.sh, in a shell as strict as a maintainer script can be: its exit status and
        what it printed. It prints nothing on stderr."""
        command = ["sh", "-euc", f'. "$1"; shift; {call}', "sh", str(SUPPORT), *args]
        result = subprocess.run(command, cwd=self.top, capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(result.stderr, "")
        return result.returncode, result.stdout

    def support(self, arch: str = "amd64", root: Path | None = None) -> str:
        """The line of caramos_convert_support, whose exit status is 0 for ok and only for ok."""
        status, line = self.shell('caramos_convert_support "$@"', str(root or self.root), arch)
        self.assertRegex(line, r"\A[a-z0-9-]+ (?:cinnamon|xfce|-)\n\Z")
        self.assertEqual(status, 0 if line.startswith("ok ") else 1, line)
        return line.rstrip("\n")


class SupportTests(SupportCase):
    def test_every_supported_release(self) -> None:
        for release in machines.SUPPORTED:
            for edition in machines.EDITIONS:
                with self.subTest(release=release, edition=edition):
                    machines.mint(self.root, release, edition)
                    self.assertEqual(self.support(), f"ok {edition.lower()}")

    def test_refusals(self) -> None:
        def edition(name: str) -> None:
            machines.mint(self.root, "22.3", name)

        table = (
            ("20.3", "mint-old", lambda: machines.mint(self.root, "20.3")),
            ("21.3", "mint-old", lambda: machines.mint(self.root, "21.3")),
            ("21.3 MATE", "mint-old", lambda: machines.mint(self.root, "21.3", "MATE")),
            ("22.4", "mint-new", lambda: machines.mint(self.root, "22.4")),
            ("27", "mint-27", lambda: machines.mint(self.root, "27")),
            ("27 Xfce", "mint-27", lambda: machines.mint(self.root, "27", "Xfce")),
            ("LMDE 7, whose info says Cinnamon", "lmde", lambda: machines.lmde(self.root)),
            ("22.3 MATE", "mate", lambda: edition("MATE")),
            ("22.3 of no edition that Mint has", "edition", lambda: edition("KDE")),
            ("22.3 of an edition without a name", "edition", lambda: edition("")),
            ("Ubuntu", "not-mint", lambda: machines.ubuntu(self.root)),
        )
        for name, code, make in table:
            with self.subTest(name):
                make()
                self.assertEqual(self.support(), f"{code} -")

    def test_release_and_codename_belong_together(self) -> None:
        """A number of one release with the name of another is a release that nobody has tried."""
        info = self.root / "etc/linuxmint/info"
        machines.mint(self.root)
        for release, codename in (("22.3", "zara"), ("22", "zena"), ("22.3.1", "zena"), ("2", "zena"), ("", "")):
            with self.subTest(release=release, codename=codename):
                info.write_text(f'RELEASE={release}\nCODENAME={codename}\nEDITION="Cinnamon"\n', encoding="utf-8")
                self.assertEqual(self.support(), "mint-new -")

    def test_27_by_number_or_by_base(self) -> None:
        machines.mint(self.root, "27")
        info, os_release = self.root / "etc/linuxmint/info", self.root / "usr/lib/os-release"
        new_info, new_base = info.read_text(encoding="utf-8"), os_release.read_text(encoding="utf-8")
        machines.mint(self.root)
        old_info = info.read_text(encoding="utf-8")
        info.write_text(new_info.replace("RELEASE=27", "RELEASE=27.1"), encoding="utf-8")
        self.assertEqual(self.support(), "mint-27 -")
        info.write_text(old_info, encoding="utf-8")
        os_release.write_text(new_base, encoding="utf-8")
        self.assertEqual(self.support(), "mint-27 -")

    def test_mate_with_cinnamon_added(self) -> None:
        """The packages' own edition guard lets this computer in, because of mint-info-cinnamon."""
        machines.mint(self.root, "22.3", "MATE")
        self.dpkg_status(("mint-info-cinnamon", "installed"), ("mint-info-mate", "installed"))
        self.assertEqual(self.support(), "mate -")

    def test_other_processor(self) -> None:
        machines.mint(self.root)
        for arch in ("arm64", "i386", ""):
            with self.subTest(arch=arch):
                self.assertEqual(self.support(arch), "arch -")

    def test_caramos_already(self) -> None:
        present = ("installed", "unpacked", "half-installed", "half-configured", "triggers-awaited", "triggers-pending")
        desktop = ("caramos-settings-common", "caramos-desktop-cinnamon", "caramos-desktop-xfce")
        machines.mint(self.root)
        for state in present:
            for name in desktop:
                with self.subTest(name=name, state=state):
                    self.dpkg_status((name, state))
                    self.assertEqual(self.support(), "caramos -")
                    self.dpkg_status(("caramos-ota", "installed"), (name, state))
                    self.assertEqual(self.support(), "caramos -")
            with self.subTest(name="caramos-ota", state=state):
                self.dpkg_status(("caramos-ota", state))
                self.assertEqual(self.support(), "caramos-ota -")
        for state in ("config-files", "not-installed"):
            with self.subTest(state=state):
                self.dpkg_status(*((name, state) for name in ("caramos-ota", *desktop)))
                self.assertEqual(self.support(), "ok cinnamon")
        # Names that only begin like ours, this package itself, and what somebody can have on Mint from the PPA.
        self.dpkg_status(*((name, "installed") for name in ("caramos-convert", "caramos-ota-x", "xcaramos-ota",
                                                            "caramos-settings-common2", "caramos-app-center")))
        self.assertEqual(self.support(), "ok cinnamon")

    def test_order_of_the_answers(self) -> None:
        """The first line of the plan's table that fits gives the answer."""
        machines.mint(self.root, "27", "MATE")
        self.dpkg_status(("caramos-ota", "installed"), ("caramos-settings-common", "installed"))
        self.assertEqual(self.support("arm64"), "arch -")
        self.assertEqual(self.support(), "caramos -")
        self.dpkg_status(("caramos-ota", "installed"))
        self.assertEqual(self.support(), "caramos-ota -")
        self.dpkg_status()
        self.assertEqual(self.support(), "mint-27 -")
        machines.ubuntu(self.root)
        self.dpkg_status(("caramos-ota", "installed"))
        self.assertEqual(self.support(), "caramos-ota -")

    def test_cut_conversion_may_go_on(self) -> None:
        """Whatever the computer looks like in the middle, it must be able to get out of there."""
        (self.root / JOURNAL).parent.mkdir(parents=True)
        (self.root / JOURNAL).write_text('{"schema": 1, "stage": "caramos"}\n', encoding="utf-8")
        for edition in machines.EDITIONS:
            for release in ("22.1", "22.3", "27"):
                with self.subTest(edition=edition, release=release):
                    machines.mint(self.root, release, edition)
                    self.dpkg_status(("caramos-settings-common", "half-installed"), ("caramos-ota", "installed"))
                    self.assertEqual(self.support(), f"ok {edition.lower()}")
        for make in (machines.ubuntu, lambda root: machines.mint(root, "22.3", "MATE")):
            make(self.root)
            self.assertEqual(self.support("arm64"), "ok -")
        (self.root / JOURNAL).write_text("", encoding="utf-8")  # a journal nobody can read is one all the same
        self.assertEqual(self.support(), "ok -")

    def test_info_file_is_not_executed(self) -> None:
        machines.mint(self.root)
        info = self.root / "etc/linuxmint/info"
        for release in ("$(touch x)", "`touch x`", "22.3; touch x", '"22.3"; touch "x"', "22.3 & touch x"):
            with self.subTest(release=release):
                info.write_text(f"RELEASE={release}\nCODENAME=zena\nEDITION=Cinnamon\n", encoding="utf-8")
                self.assertEqual(self.support(), "mint-new -")
        info.write_text('RELEASE=22.3\nCODENAME=zena\nEDITION="$(touch x)"\n', encoding="utf-8")
        self.assertEqual(self.support(), "edition -")
        self.assertEqual([path for path in self.top.rglob("x")], [])

    def test_spellings_of_a_value(self) -> None:
        """What a shell would read the same way is the same; the last line of a name counts."""
        machines.mint(self.root)
        info, os_release = self.root / "etc/linuxmint/info", self.root / "usr/lib/os-release"
        info.write_text("#RELEASE=27\nRELEASE='22.3'\nXRELEASE=27\nCODENAME=\"zena\"\nEDITION=MATE\nEDITION=XFCE  \r\n",
                        encoding="utf-8")
        os_release.write_text('UBUNTU_CODENAME="jammy"\nUBUNTU_CODENAME="noble"', encoding="utf-8")
        self.assertEqual(self.support(), "ok xfce")

    def test_root_with_a_blank_in_its_name(self) -> None:
        root = self.new_root("a root")
        machines.mint(root, "22.1", "Xfce")
        self.assertEqual(self.support(root=root), "ok xfce")

    def test_missing_files(self) -> None:
        machines.mint(self.root)
        (self.root / "var/lib/dpkg/status").unlink()
        self.assertEqual(self.support(), "ok cinnamon")
        (self.root / "etc/os-release").unlink()
        self.assertEqual(self.support(), "lmde -")


class RefusalTests(SupportCase):
    def refusal(self, code: str) -> list[str]:
        status, text = self.shell('caramos_convert_refusal "$@"', code)
        self.assertEqual(status, 0)
        self.assertTrue(text.endswith("\n"))
        return text.splitlines()

    def test_every_code_has_both_languages(self) -> None:
        for code in REFUSALS:
            with self.subTest(code=code):
                lines = self.refusal(code)
                self.assertEqual(len(lines), 2, lines)
                vietnamese, english = lines
                self.assertGreater(len(VIETNAMESE_LETTER_RE.findall(vietnamese)), 5)
                self.assertTrue(english.isascii(), english)
                for text in lines:
                    self.assertTrue(text.endswith("."), text)
                    self.assertLessEqual(len(re.findall(r"[.!?](?= |$)", text)), 2, text)
                    self.assertNotIn("—", text)
                self.assertNotIn("vui lòng", vietnamese.lower())
        self.assertEqual(len({line for code in REFUSALS for line in self.refusal(code)}), 2 * len(REFUSALS))

    def test_words_of_the_plan(self) -> None:
        words = {
            "mint-27": "Máy này đang chạy Linux Mint 27. CaramOS 2.0 sẽ hỗ trợ bản này, còn CaramOS 1.7 chỉ chuyển được "
            "máy Mint 22.",
            "caramos": "Máy này đã là CaramOS rồi, không cần chuyển nữa.",
            "caramos-ota": "Máy này đang nhận bản cập nhật của CaramOS rồi, không cần gói này. Bạn mở Trung tâm cập nhật "
            "CaramOS để lên bản mới nhất.",
        }
        for code, text in words.items():
            with self.subTest(code=code):
                self.assertEqual(self.refusal(code)[0], text)

    def test_unknown_code_is_an_error(self) -> None:
        for code in ("ok", "", "no-such-code"):
            with self.subTest(code=code):
                self.assertEqual(self.shell('caramos_convert_refusal "$@"', code), (1, ""))

    def test_the_codes_are_those_of_the_support_check(self) -> None:
        """A code that support.sh can print and has no text for would refuse without a word."""
        source = SUPPORT.read_text(encoding="utf-8")
        texts = source.partition("caramos_convert_refusal() {")[2]
        self.assertEqual(set(re.findall(r"^        ([a-z0-9-]+)\)$", texts, re.MULTILINE)), set(REFUSALS))


if __name__ == "__main__":
    unittest.main()
