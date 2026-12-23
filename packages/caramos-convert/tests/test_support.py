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

    def dpkg_status(self, *packages: tuple[str, ...]) -> None:
        """dpkg's status file with these (package, state, version or nothing) between two others, as dpkg writes it."""
        stanzas = [
            f"Package: {name}\nStatus: install ok {state}\nPriority: optional\nArchitecture: all\n"
            f"Version: {version[0] if version else 1}\n"
            f"Description: x\n names caramos-desktop-cinnamon and\n Package: caramos-ota\n Version: 22.3.0\n"
            for name, state, *version in (("bash", "installed"), *packages, ("zlib1g", "installed"))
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
            ("19.3", "mint-old", lambda: machines.mint(self.root, "19.3")),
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
        """Whatever the computer looks like in the middle, it must be able to get out of there. Its edition is in the
        journal only: in the middle the info file can name the wrong one, or none."""
        (self.root / JOURNAL).parent.mkdir(parents=True)
        (self.root / JOURNAL).write_text('{"schema": 1, "stage": "caramos"}\n', encoding="utf-8")
        for edition in machines.EDITIONS:
            for release in ("22.1", "22.3", "27"):
                with self.subTest(edition=edition, release=release):
                    machines.mint(self.root, release, edition)
                    self.dpkg_status(("caramos-settings-common", "half-installed"), ("caramos-ota", "installed"))
                    self.assertEqual(self.support(), "ok -")
        for make in (machines.ubuntu, lambda root: machines.mint(root, "22.3", "MATE")):
            make(self.root)
            self.assertEqual(self.support("arm64"), "ok -")
        (self.root / JOURNAL).write_text("", encoding="utf-8")  # a journal nobody can read is one all the same
        self.assertEqual(self.support(), "ok -")

    # --- a computer that had caramos-ota 1.x, which wrote CaramOS's name into Mint's files and left it there

    def had_caramos(self, release: str = "22.3", edition: str = "Cinnamon", *, desktop: str | None = None,
                    left: str = "config-files") -> None:
        """That release and edition of Mint after caramos-ota: removed, or purged when `left` is empty."""
        machines.mint(self.root, release, edition)
        machines.caramos_1x(self.root, edition.lower() if desktop is None else desktop)
        info = (self.root / "etc/linuxmint/info").read_text(encoding="utf-8")
        self.assertIn("RELEASE=1.5.4.12\nCODENAME=zena\n", info)  # whatever Mint it is
        self.dpkg_status(("base-files", "installed", machines.BASE_FILES[release]),
                         *([("caramos-ota", left, "1.5.4.12~noble")] if left else []),
                         (f"mint-info-{edition.lower()}", "installed", "2025.11.11"))

    def test_mint_that_had_caramos_ota(self) -> None:
        """Review Focus 3 of the plan: it is a Mint 22.x, and converts."""
        for release in ("22", "22.1", "22.2", "22.3"):
            for edition in machines.EDITIONS:
                for left in ("config-files", ""):
                    with self.subTest(release=release, edition=edition, left=left):
                        self.had_caramos(release, edition, left=left)
                        self.assertEqual(self.support(), f"ok {edition.lower()}")

    def test_mint_that_still_has_caramos_ota(self) -> None:
        self.had_caramos(left="installed")
        self.assertEqual(self.support(), "caramos-ota -")

    def test_edition_after_caramos_ota_is_mints(self) -> None:
        """caramos-ota names the first desktop it finds, Cinnamon before Xfce, and Cinnamon when it finds none."""
        self.had_caramos("22.3", "Xfce", desktop="cinnamon")
        self.assertIn('EDITION="Cinnamon"', (self.root / "etc/linuxmint/info").read_text(encoding="utf-8"))
        self.assertEqual(self.support(), "ok xfce")
        self.had_caramos("22.3", "MATE", desktop="")
        self.assertIn('EDITION="Cinnamon"', (self.root / "etc/linuxmint/info").read_text(encoding="utf-8"))
        self.assertEqual(self.support(), "mate -")
        base_files = ("base-files", "installed", machines.BASE_FILES["22.3"])
        cinnamon, xfce = (("mint-info-cinnamon", "installed"), ("mint-info-xfce", "installed"))
        # Two of them is something that dpkg refuses, and without one nobody knows.
        for packages in ((), (cinnamon, xfce), (("mint-info-kde", "installed"),), (("mint-info-xfce", "config-files"),)):
            with self.subTest(packages=packages):
                self.dpkg_status(base_files, *packages)
                self.assertEqual(self.support(), "edition -")
        self.dpkg_status(base_files, ("mint-info-cinnamon", "config-files"), xfce)
        self.assertEqual(self.support(), "ok xfce")

    def test_refusals_after_caramos_ota(self) -> None:
        """caramos-ota wrote UBUNTU_CODENAME=noble and an info file on every one of these."""
        self.had_caramos("22.3")
        mint_info = ("mint-info-cinnamon", "installed", "2025.11.11")
        for version, code in (
            (machines.BASE_FILES["19.3"], "mint-old"),
            (machines.BASE_FILES["20.3"], "mint-old"),
            (machines.BASE_FILES["21.3"], "mint-old"),
            (machines.BASE_FILES["22.4"], "mint-new"),
            (machines.BASE_FILES["27"], "mint-27"),
            (machines.LMDE_BASE_FILES, "lmde"),
            ("13ubuntu10.3", "not-mint"),
            ("13.8+deb13u2", "not-mint"),
            ("12.4", "not-mint"),
        ):
            with self.subTest(version=version):
                self.dpkg_status(("base-files", "installed", version), mint_info)
                self.assertEqual(self.support(), f"{code} -")
        self.dpkg_status(mint_info)
        self.assertEqual(self.support(), "not-mint -")
        machines.ubuntu(self.root)
        machines.caramos_1x(self.root)
        self.dpkg_status(("base-files", "installed", "13ubuntu10.3"))
        self.assertEqual(self.support(), "not-mint -")

    def test_one_file_left_of_caramos_ota(self) -> None:
        """An update of base-files brings Mint's os-release back and leaves the info file; a person can mend one."""
        self.had_caramos("22.1", "Xfce")
        info, os_release = self.root / "etc/linuxmint/info", self.root / "usr/lib/os-release"
        ours = info.read_text(encoding="utf-8"), os_release.read_text(encoding="utf-8")
        machines.mint(self.root, "22.1", "Xfce")
        mints = info.read_text(encoding="utf-8"), os_release.read_text(encoding="utf-8")
        for texts in ((ours[0], mints[1]), (mints[0], ours[1]), mints):
            info.write_text(texts[0], encoding="utf-8")
            os_release.write_text(texts[1], encoding="utf-8")
            self.assertEqual(self.support(), "ok xfce")
            self.assertEqual(self.release(), "22.1 xia")
        info.unlink()
        os_release.write_text(ours[1], encoding="utf-8")
        self.assertEqual(self.support(), "ok xfce")

    def test_first_releases_of_caramos(self) -> None:
        """Before 1.0.18 the codename was wilma, and the first ISOs changed only some lines of Mint's info file."""
        self.had_caramos("22.2")
        info = self.root / "etc/linuxmint/info"
        info.write_text(info.read_text(encoding="utf-8").replace("zena", "wilma"), encoding="utf-8")
        self.assertEqual((self.support(), self.release()), ("ok cinnamon", "22.2 zara"))
        machines.mint(self.root, "22.3")
        text = info.read_text(encoding="utf-8").replace("RELEASE=22.3", "RELEASE=1.0.0")
        info.write_text(text.replace('DESCRIPTION="Linux Mint 22.3 Zena"', 'DESCRIPTION="CaramOS 1.0.0"'), encoding="utf-8")
        self.dpkg_status(("base-files", "installed", machines.BASE_FILES["22.3"]), ("mint-info-cinnamon", "installed"))
        self.assertEqual((self.support(), self.release()), ("ok cinnamon", "22.3 zena"))

    def release(self) -> str:
        status, line = self.shell('caramos_convert_release "$@"', str(self.root))
        self.assertEqual(status, 0)
        return line.removesuffix("\n")

    def test_release(self) -> None:
        """What Mint's own info file says, also where caramos-ota wrote into it: Task 5 upgrades from there."""
        for release in ("22", "22.1", "22.2", "22.3", "27"):
            with self.subTest(release=release):
                machines.mint(self.root, release)
                self.dpkg_status()
                self.assertEqual(self.release(), f"{release} {machines.RELEASES[release][0]}")
                if release != "27":
                    self.had_caramos(release)
                    self.assertEqual(self.release(), f"{release} {machines.RELEASES[release][0]}")
        self.had_caramos("21.3")
        self.assertEqual(self.release(), "21.3 -")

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

    def test_packages_of_dpkg(self) -> None:
        """Each stanza speaks for itself: one without a version does not get that of the one before."""
        (self.root / "var/lib/dpkg/status").write_text(
            "Package: x-a\nStatus: hold ok installed\nVersion: 1:2-3\nDescription: a\n Package: x-b\n .\n more\n\n"
            "Package: x-c\nStatus: install reinstreq half-installed\n\n"
            "Package: x-d\nStatus: deinstall ok config-files\nVersion: 4\n\n"
            "Package: y\nStatus: install ok installed\nVersion: 5\n", encoding="utf-8")
        self.assertEqual(self.shell('caramos_convert_packages "$@"', str(self.root), "^x-"), (0, "x-a 1:2-3\nx-c \n"))
        self.assertEqual(self.shell('caramos_convert_packages "$@"', str(self.root), "^y$"), (0, "y 5\n"))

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

    def test_old_mint_is_shown_the_upgrade(self) -> None:
        """Mint 19 to 21: there will never be a newer package for them."""
        self.assertIn("công cụ nâng cấp của Mint", self.refusal("mint-old")[0])
        self.assertIn("gói mới hơn", self.refusal("mint-new")[0])

    def test_other_processor_speaks_of_the_system(self) -> None:
        """A 32-bit Mint or LMDE can be on a computer whose processor is fine for CaramOS."""
        vietnamese, english = self.refusal("arch")
        self.assertTrue(vietnamese.startswith("Hệ điều hành trên máy này "), vietnamese)
        self.assertTrue(english.startswith("The system on this computer "), english)
        self.assertIn("caramos.vietnamlinuxfamily.net", vietnamese)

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
