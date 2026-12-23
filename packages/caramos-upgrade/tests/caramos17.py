"""A made-up computer with CaramOS 1.7, and the servers of both releases, for the tests: caramos-convert's Machine
(aptrepo.py), whose apt and dpkg are the real ones, with what CaramOS and the new release have more."""

from __future__ import annotations

import io
import logging
from pathlib import Path

from aptrepo import FOREIGN, LOTUS, MINT, PPA, UBUNTU, Machine, Repository

from caramos_upgrade import cli
from caramos_upgrade.view import WORK, UpgradeView

PACKAGE_DIR = Path(__file__).resolve().parents[1]
NEW_LOTUS = "https://fcitx5-lotus.pages.dev/apt/resolute"
OLD_BASE, NEW_BASE = "13ubuntu10mint22.3.0", "14ubuntu6mint27.0.2"
OURS = ("caramos-settings-common", "caramos-settings-{}", "caramos-desktop-{}", "caramos-branding", "caramos-ota")
__all__ = ["FOREIGN", "LOTUS", "MINT", "NEW_BASE", "NEW_LOTUS", "OLD_BASE", "PPA", "Repository", "UBUNTU", "Caramos17"]

# The small servers lack most additions of Mint's, and a warning about them is not for the output of the tests.
logging.getLogger("caramos_upgrade").addHandler(logging.NullHandler())


class Caramos17(Machine):
    """`new[<address>]` are the repositories of the new release. publish() after a change."""

    def __init__(self, base: Path, edition: str = "cinnamon") -> None:
        super().__init__(base)
        self.edition = edition
        self.with_caramos()
        self.new = {uri: self._new(uri, suite, origin) for uri, suite, origin in (
            (MINT, "adrien", "linuxmint"), (UBUNTU, "resolute", "Ubuntu"), (PPA, "resolute", ""), (NEW_LOTUS, "resolute", ""))}
        mint, ubuntu, ppa, lotus = self.new.values()
        desktop = {"cinnamon": "cinnamon", "xfce": "xfce4-session"}
        for name, program in desktop.items():
            mint.add(program, "27")
            mint.add(f"mint-meta-{name}", "27", depends=program)
            mint.add(f"mint-info-{name}", "27")
            self.repositories[MINT].add(f"mint-info-{name}")
        mint.add("base-files", NEW_BASE)
        for name in ("mint-meta-codecs", "velocitty", "superlight", "unfold", "labwc", "clockenstein-calendar"):
            mint.add(name, "27", kib=1024)
        ubuntu.add("linux-generic", "7.0", kib=2048)
        ubuntu.add("fcitx5", "5.1.19")
        ubuntu.add("dconf-cli", "2")
        ubuntu.add("os-prober", "2")
        lotus.add("fcitx5-lotus", "7.2", depends="fcitx5 (>= 5.1.19)")
        for name in OURS:
            for one in dict.fromkeys(name.format(each) for each in desktop):
                last = one.rpartition("-")[2]
                ppa.add(one, "2.0.0", depends=f"mint-meta-{last} (>= 27), caramos-settings-{last}, fcitx5-lotus"
                        if one.startswith("caramos-desktop") else "")
        self.publish()
        self._install_old(desktop[edition])

    def _new(self, uri: str, suite: str, origin: str) -> Repository:
        self.repositories[f"{uri} new"] = Repository(self.net, uri, suite, origin=origin)
        return self.repositories[f"{uri} new"]

    def _install_old(self, program: str) -> None:
        (self.root / "var/lib/dpkg/status").write_text("", encoding="utf-8")
        for name in (program, f"mint-meta-{self.edition}", f"mint-info-{self.edition}", "fcitx5", "fcitx5-lotus", "dconf-cli"):
            self.installed(name)
        self.installed("base-files", OLD_BASE)
        for name in OURS:
            self.installed(name.format(self.edition), "1.7.0")
        # As the two packages bring them; the key is not asked for (Trusted).
        for name in ("caramos-ppa.sources", "fcitx5-lotus.list"):
            for folder, share in ((PACKAGE_DIR.parent / "caramos-convert/apt", "/etc/apt/sources.list.d"),
                                  (PACKAGE_DIR / "apt", "/usr/share/caramos-upgrade/apt")):
                text = (folder / name).read_text(encoding="utf-8")
                text = text.replace("Types: deb\n", "Types: deb\nTrusted: yes\n").replace("deb [", "deb [trusted=yes ")
                self.write(f"{share}/{name}", text)
        for key in ("/usr/share/keyrings/caramos-archive-keyring.gpg", "/etc/apt/keyrings/fcitx5-lotus.gpg"):
            self.write(key, "")

    def read_own_lists(self) -> None:
        """`apt update` of the person, with the computer's own settings."""
        view = self.view()
        view._configure()
        done = view._run(["apt-get", "update"])
        assert done.returncode == 0, done.stdout + done.stderr

    def view(self) -> UpgradeView:
        return UpgradeView(self.root, self.root / WORK.relative_to("/"))

    def check(self, *more: str, lang: str = "en_US.UTF-8", euid: int = 0, arch: str = "amd64") -> tuple[int, str]:
        """`caramos-upgrade --check` here."""
        said = io.StringIO()
        code = cli.main(["--check", *more], root=self.root, env={"LANG": lang}, stdout=said, euid=euid, arch=arch)
        return code, said.getvalue()
