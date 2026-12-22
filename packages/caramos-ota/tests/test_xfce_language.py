"""CaramOS Xfce speaks English by default (owner, 2026-11-19): the school lab edition follows Windows in the Tin học
textbooks, and Xfce's own Vietnamese translations are partial and often wrong. The Cinnamon edition stays Vietnamese.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
HOOK = REPO / "config/hooks/live/0100-caramos-setup.hook.chroot"
BOOT_CONFIG = REPO / "scripts/boot_config.sh"


def locale_files(hook: str) -> tuple[str, str]:
    """The /etc/default/locale the hook writes for the Xfce edition and for Cinnamon."""

    block = hook.split("# --- Locale/timezone/identity ---", 1)[1].split("ln -snf /usr/share/zoneinfo", 1)[0]
    files = re.findall(r"cat > /etc/default/locale <<'LOCALE'\n(.*?)\nLOCALE", block, re.S)
    if 'if [ "${MINT_EDITION:-cinnamon}" = xfce ]; then' not in block or len(files) != 2:
        raise AssertionError("the hook no longer writes one locale file per edition")
    return files[0], files[1]


@unittest.skipUnless(HOOK.is_file(), "the source package has no config/")
class XfceLanguageTests(unittest.TestCase):
    def test_xfce_installs_in_english_with_vietnamese_paper(self) -> None:
        xfce, cinnamon = locale_files(HOOK.read_text(encoding="utf-8"))
        self.assertEqual(["LANG=en_US.UTF-8", "LC_PAPER=vi_VN.UTF-8", "LC_MEASUREMENT=vi_VN.UTF-8"], xfce.splitlines())
        # No LANGUAGE: the installer rewrites only LANG, so choosing Vietnamese there still gives Vietnamese.
        self.assertNotIn("LANGUAGE", xfce)
        self.assertEqual(["LANG=vi_VN.UTF-8", "LANGUAGE=vi_VN:vi"], cinnamon.splitlines())

    def test_the_live_session_and_the_installer_start_in_english(self) -> None:
        script = BOOT_CONFIG.read_text(encoding="utf-8")
        self.assertIn('local LIVE_LOCALE="vi_VN.UTF-8"', script)
        self.assertRegex(script, r'if \[ "\$\{MINT_EDITION:-cinnamon\}" = xfce \]; then\n\s+LIVE_LOCALE="en_US\.UTF-8"\n')
        # The live session takes /etc/default/locale from the squashfs; the boot line only tells the installer, with
        # casper's debian-installer/locale?= (24preseed). A locale= there made casper run locale-gen at every boot
        # (14locales): ~30 s on a 2 GB lab computer (2026-11-30). GRUB gets it quoted ("?" is a wildcard there).
        self.assertNotIn("boot=casper locale=", script)
        self.assertEqual(1, script.count("s|boot=casper|boot=casper debian-installer/locale?=${LIVE_LOCALE}|gI"),
                         "isolinux")
        self.assertEqual(1, script.count("s|boot=casper|boot=casper 'debian-installer/locale?=${LIVE_LOCALE}'|gI"),
                         "GRUB")
        # Running boot_config again on the same tree (make quick) replaces the token instead of adding another.
        self.assertIn('-e "s| *debian-installer/locale?=[^[:space:]]*||gI"', script)
        self.assertIn('-e "s| *\'debian-installer/locale?=[^[:space:]]*\'||gI"', script)

    def test_the_squashfs_carries_vi_vn(self) -> None:
        # casper no longer runs locale-gen at boot, so the hook must compile vi_VN.UTF-8: the old pattern
        # "# vi_VN.UTF-8 UTF-8" did not match Ubuntu's "# vi_VN UTF-8", and the 1.5.2 squashfs had no vi_VN.
        import subprocess
        hook = HOOK.read_text(encoding="utf-8")
        expression = re.search(r"sed -i -E '([^']*vi_VN[^']*)' /etc/locale.gen", hook).group(1)
        sample = "# vi VN\n# vi_VN UTF-8\n#  vi_VN.UTF-8 UTF-8\n# vi_VN.TCVN TCVN5712-1\n"
        result = subprocess.run(["sed", "-E", expression], input=sample, text=True, capture_output=True,
                                check=True).stdout.splitlines()
        self.assertEqual(["# vi VN", "vi_VN UTF-8", "vi_VN.UTF-8 UTF-8", "# vi_VN.TCVN TCVN5712-1"], result)
        self.assertIn("locale -a | grep -qx 'vi_VN.utf8'", hook, "the build stops when vi_VN is missing")

    def test_the_boot_line_edits_work_and_can_run_twice(self) -> None:
        # The two sed programs of boot_config.sh on a Mint isolinux APPEND line and a GRUB linux line, twice.
        import subprocess
        script = BOOT_CONFIG.read_text(encoding="utf-8")
        lines = {
            "isolinux": ("  append  file=/cdrom/preseed/linuxmint.seed boot=casper initrd=/casper/initrd.lz quiet splash --",
                         "debian-installer/locale?=vi_VN.UTF-8 initrd"),
            "grub": ("\tlinux\t/casper/vmlinuz  file=/cdrom/preseed/linuxmint.seed boot=casper quiet splash --",
                     "'debian-installer/locale?=vi_VN.UTF-8' quiet"),
        }
        programs = re.findall(r'(-e "s\| \*\'?debian-installer[^"]*"[^\n]*\n\s+-e "s/locale=[^"]*"[^\n]*\n\s+'
                              r'-e "s\|boot=casper\|[^"]*")', script)
        self.assertEqual(2, len(programs))
        for (name, (line, expected)), program in zip(lines.items(), programs):
            args = [part.replace("${LIVE_LOCALE}", "vi_VN.UTF-8") for part in re.findall(r'-e "([^"]*)"', program)]
            command = ["sed"] + [arg for expression in args for arg in ("-e", expression)]
            once = subprocess.run(command, input=line, text=True, capture_output=True, check=True).stdout
            twice = subprocess.run(command, input=once, text=True, capture_output=True, check=True).stdout
            self.assertIn(expected, once, name)
            self.assertEqual(once, twice, name)
            self.assertNotIn(" locale=", once, name)

    def test_the_boot_menu_names_the_caramos_version_on_both_editions(self) -> None:
        # The Xfce menu said "Start CaramOS 22.3 Xfce": the patterns only knew Mint's Cinnamon title (22/12).
        import subprocess
        script = BOOT_CONFIG.read_text(encoding="utf-8")
        programs = re.findall(r'-e "(s/[^"]*Linux Mint[^"]*)"', script.split("GRUB_FILES=", 1)[1])
        for edition in ("Cinnamon", "Xfce"):
            values = {"${BRAND_TITLE}": f"CaramOS 1.6.0 {edition} 64-bit", "${BRAND_NAME}": "CaramOS",
                      "${BRAND_VERSION}": "1.6.0"}
            command = ["sed"]
            for expression in programs:
                for name, value in values.items():
                    expression = expression.replace(name, value)
                command += ["-e", expression]
            menu = f'menuentry "Start Linux Mint 22.3 {edition} 64-bit (compatibility mode)" {{'
            result = subprocess.run(command, input=menu, text=True, capture_output=True, check=True).stdout
            self.assertEqual(f'menuentry "Start CaramOS 1.6.0 {edition} 64-bit (compatibility mode)" {{', result)


if __name__ == "__main__":
    unittest.main()
