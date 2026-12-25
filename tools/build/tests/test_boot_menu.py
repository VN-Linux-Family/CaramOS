"""The names in the boot menu of the ISO (scripts/boot_config.sh)."""

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
# The menu of Mint 27's ISO after the names of CaramOS are in it; what stands inside the entries does not matter here.
MENU = """menuentry "Start CaramOS 2.0.0 Cinnamon 64-bit" --class linuxmint {
\tlinux\t/casper/vmlinuz  boot=casper quiet splash --
}
menuentry "Start CaramOS 2.0.0 Cinnamon 64-bit (compatibility mode)" {
\tlinux\t/casper/vmlinuz  boot=casper nomodeset --
}
menuentry "OEM install (for manufacturers)" {
}
menuentry 'Boot from next volume' {
}
menuentry 'UEFI Firmware Settings' {
}
menuentry 'Memory test' {
}
"""
VIETNAMESE = ["Dùng thử hoặc cài đặt CaramOS 2.0.0 Cinnamon", "CaramOS (English)",
              "Dùng thử hoặc cài đặt CaramOS 2.0.0 Cinnamon (khi màn hình bị lỗi)", "OEM install (for manufacturers)",
              "Khởi động từ ổ đĩa khác", "Mở cài đặt UEFI (BIOS)", "Kiểm tra RAM"]


class Names(unittest.TestCase):
    def names(self, series: str, edition: str) -> list[str]:
        with tempfile.TemporaryDirectory() as folder:
            menu = Path(folder, "grub.cfg")
            menu.write_text(MENU, encoding="utf-8")
            twice = 'for _ in 1 2; do add_english_entry "$1" grub; vietnamese_entries "$1"; done'  # make quick runs it again
            subprocess.run(["bash", "-euc", f'. "{REPO}/scripts/boot_config.sh"; BRAND_NAME=CaramOS; {twice}', "bash", str(menu)],
                           check=True, env={"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8", "HOME": folder, "UBUNTU_SERIES": series,
                                            "MINT_EDITION": edition})
            return re.findall(r"^menuentry ['\"](.*?)['\"] ", menu.read_text(encoding="utf-8"), re.M)

    def test_vietnamese_on_the_cinnamon_edition_of_2x(self) -> None:
        self.assertEqual(self.names("resolute", "cinnamon"), VIETNAMESE)

    def test_the_others_stay_as_they_are(self) -> None:
        english = re.findall(r"^menuentry ['\"](.*?)['\"] ", MENU, re.M)
        for series, edition in (("noble", "cinnamon"), ("noble", "xfce"), ("resolute", "xfce")):
            self.assertEqual(self.names(series, edition), [english[0], "CaramOS (English)", *english[1:]], (series, edition))


if __name__ == "__main__":
    unittest.main()
