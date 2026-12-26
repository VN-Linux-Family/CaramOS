"""iso_image: reads a CaramOS image (files, packages, manifest) and compares two ISOs (design 4.7, TC-ISO-04, 06, 08).

Every test works on a small made-up root or on two small ISOs made here with mksquashfs and xorriso; nothing reads the
network or a real system path. The `files` tests skip where the two programs are missing, and fail in CI.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import iso_image

from .support import require_tools

TOOLS = Path(__file__).resolve().parents[1]
REPO = TOOLS.parents[1]


def stanza(name: str, version: str = "1.0", status: str = "install ok installed", **fields: str) -> str:
    lines = [f"Package: {name}", f"Status: {status}", "Architecture: all", f"Version: {version}"]
    lines += [f"{key.replace('_', '-')}: {value}" for key, value in fields.items()]
    return "\n".join(lines) + "\n"


def write(root: Path, rel: str, text: str | bytes = "", mode: int | None = None) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    if mode is not None:
        path.chmod(mode)
    return path


def write_status(root: Path, stanzas: list[str]) -> None:
    write(root, "var/lib/dpkg/status", "\n".join(stanzas))


GET_RELEASE = (
    "def get_release():\n"
    "    if get_release.release_info is None:\n"
    "        get_release.release_info = ReleaseInfo(name='CaramOS', version='{v}')\n"
    "    return get_release.release_info\n"
)


def good_root(base: Path, edition: str = "cinnamon", version: str = "1.7.0") -> Path:
    """A root that passes every check of check_root, to be spoiled by one test at a time."""
    root = base / "root"
    stanzas = [
        stanza(f"caramos-desktop-{edition}", Depends=f"caramos-settings-common, mint-meta-{edition}, "
               f"caramos-settings-{edition} (= 1.0), caramos-branding (= 1.0), caramos-ota (>= 1.0~), fcitx5, fcitx5-lotus, "
               "gone | im-config"),
        stanza(f"mint-meta-{edition}"),
        stanza("fcitx5"), stanza("fcitx5-lotus"),
        stanza("im-config"),
        stanza(f"caramos-settings-{edition}"),
        stanza("caramos-settings-common", Recommends="earlyoom"),
        stanza("caramos-branding"),
        stanza("caramos-artwork"),
        stanza("caramos-ota"),
        stanza("caramos-app-center"),
        stanza("earlyoom"),
        stanza("ubiquity", Depends="python3-debconf"),
        stanza("python3-debconf"),
        stanza("fcitx5-modules", "5.1.7-1build3+caramos2"),
        stanza("fastfetch", "2.9.0-1caramos1"),
        stanza("thunderbird-locale-vi"),
        stanza("linux-generic-hwe-24.04"), stanza("linux-image-6.14.0-37-generic"),
    ]
    if edition == "xfce":
        stanzas += [
            stanza("xfdesktop4", "4.18.1-1build3+caramos1"),
            stanza("xfdesktop4-data", "4.18.1-1build3+caramos1"),
            stanza("xfce4-panel", "4.18.4-1ubuntu0.1+caramos1"),
            stanza("libxfce4panel-2.0-4", "4.18.4-1ubuntu0.1+caramos1"),
            stanza("xfce4-caramos-plugin", iso_image.changelog_version("xfce4-caramos-plugin")),
            stanza("xfce4-docklike-plugin"),
        ]
    write_status(root, stanzas)
    write(root, "var/lib/caramos-ota/migrations.json", '{"schema": 1, "seeded": {"by": "caramos-settings-common"}}')
    write(root, "etc/os-release", 'NAME="CaramOS"\nUBUNTU_CODENAME=noble\n')
    write(root, "etc/caramos-release", f'NAME="CaramOS"\nVERSION="{version}"\n')
    for rel in ("etc/dconf/db/local", "usr/lib/locale/locale-archive", "etc/caramos-app-center/first-run",
                "etc/apt/sources.list.d/caramos-ppa.sources", "etc/apt/sources.list.d/fcitx5-lotus.list",
                "usr/share/plymouth/themes/caramos/caramos.plymouth",
                "usr/share/plymouth/themes/caramos-khe/caramos-khe.plymouth",
                "usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml",
                "usr/share/cinnamon/applets/Cinnamenu@json/5.8/settings-schema.json"):
        write(root, rel, "x")
    (root / "etc/alternatives").mkdir(parents=True)
    os.symlink("/usr/share/plymouth/themes/caramos-khe/caramos-khe.plymouth", root / "etc/alternatives/default.plymouth")
    os.symlink("/etc/alternatives/default.plymouth", root / "usr/share/plymouth/themes/default.plymouth")
    write(root, "usr/lib/ubiquity/ubiquity/misc.py", "class ReleaseInfo: pass\n" + GET_RELEASE.format(v=version))
    write(root, "var/lib/apt/extended_states", "Package: python3-debconf\nArchitecture: all\nAuto-Installed: 1\n")
    remove = write(base / "casper", "filesystem.manifest-remove", "ubiquity\npython3-gi\nrhythmbox\n")
    assert remove.exists()
    return root


def check(root: Path, edition: str = "cinnamon", version: str = "1.7.0") -> list[str]:
    return iso_image.check_root(root, edition, version, root.parent / "casper/filesystem.manifest-remove")


def only(fails: list[str], name: str) -> list[str]:
    return [line for line in fails if line.startswith(f"FAIL {name}:")]


class Tmp(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="iso-image-"))
        self.addCleanup(shutil.rmtree, self.dir, True)


class RecommendedTests(Tmp):
    def status(self, *stanzas: str) -> Path:
        root = self.dir / "r"
        write_status(root, list(stanzas))
        return root

    def test_recommended_first_alternative_not_installed(self) -> None:
        recommends = "a | b, c (>= 1), d"
        root = self.status(stanza("caramos-x", Recommends=recommends), stanza("c"))
        self.assertEqual(iso_image.recommended(root), ["a", "d"])
        root = self.status(stanza("caramos-x", Recommends=recommends), stanza("c"), stanza("b"))
        self.assertEqual(iso_image.recommended(root), ["d"])

    def test_a_provided_name_counts_as_installed(self) -> None:
        root = self.status(stanza("caramos-x", Recommends="mta"), stanza("postfix", Provides="mta"))
        self.assertEqual(iso_image.recommended(root), [])

    def test_recommended_reads_all_of_ours(self) -> None:
        root = self.status(
            stanza("caramos-settings-common", Recommends="earlyoom, systemd-zram-generator"),
            stanza("caramos-ota", Recommends="curl"),
            stanza("xfce4-caramos-plugin", Recommends="xfdashboard"),
            stanza("xfdesktop4", Recommends="other-thing"),
            stanza("caramosfoo", Recommends="not-ours-either"),
        )
        self.assertEqual(iso_image.recommended(root), ["curl", "earlyoom", "systemd-zram-generator", "xfdashboard"])

    def test_the_installer_leaves_what_ours_ask_for(self) -> None:
        root = self.status(stanza("caramos-desktop-xfce", Depends="sudo", Recommends="mta | postfix, fdisk (>= 2), libx"),
                           stanza("live", Depends="casper"))
        remove = self.dir / "filesystem.manifest-remove"
        remove.write_text("casper\nfdisk\nlibx:amd64\npostfix\nwngerman\n", encoding="utf-8")
        code, out = run_cli("removes", str(root), "--manifest-remove", str(remove))
        self.assertEqual((code, out), (0, "casper\nwngerman\n"))

    def test_not_installed_packages_recommend_nothing(self) -> None:
        root = self.status(stanza("caramos-x", status="deinstall ok config-files", Recommends="a"))
        self.assertEqual(iso_image.recommended(root), [])

    def test_command_prints_one_name_a_line(self) -> None:
        root = self.status(stanza("caramos-x", Recommends="b, a"))
        code, out = run_cli("recommended", str(root))
        self.assertEqual((code, out), (0, "a\nb\n"))


def run_cli(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        try:
            code = iso_image.main(list(argv))
        except SystemExit as stop:
            code = int(stop.code)
    return code, out.getvalue()


class ManifestTests(Tmp):
    def test_manifest_format(self) -> None:
        root = self.dir / "r"
        write_status(root, [
            stanza("zlib1g", "1:1.3", Architecture="amd64", Multi_Arch="same"),
            stanza("acl", "2.3-1", Architecture="amd64"),
            stanza("gone", status="deinstall ok config-files"),
            stanza("glib-networking-common", "1"),
            stanza("glib-networking", "2", Architecture="amd64", Multi_Arch="same"),
        ])
        # dpkg-query sorts by the name, so `glib-networking:amd64` comes before `glib-networking-common`
        self.assertEqual(iso_image.manifest(root),
                         "acl\t2.3-1\nglib-networking:amd64\t2\nglib-networking-common\t1\nzlib1g:amd64\t1:1.3\n")

    def test_manifest_is_one_line_a_package_of_the_command(self) -> None:
        root = self.dir / "r"
        write_status(root, [stanza("a", "1")])
        self.assertEqual(run_cli("manifest", str(root)), (0, "a\t1\n"))


class SentTests(Tmp):
    """A package of ours in an image that nobody sends to the PPA would never get an update."""

    def sent(self, series: str, **packages: str) -> list[str]:
        root = write(self.dir, "etc/os-release", f"UBUNTU_CODENAME={series}\n").parents[1]
        return iso_image._check_sent(root, {name.replace("_", "-"): {"Version": version}
                                            for name, version in packages.items()})

    def test_a_package_that_no_folder_makes(self) -> None:
        self.assertEqual([], self.sent("resolute", fcitx5="5.1.19-1caramos1", bash="5.3-1", caramos_app_center="1.4.4"))
        found = self.sent("resolute", fcitx5="5.1.19-1caramos1", xfce4_foo="1.0-1+caramos1")
        self.assertEqual(1, len(found), found)
        self.assertIn("FAIL sent: xfce4-foo 1.0-1+caramos1 is ours", found[0])

    def test_a_package_of_the_other_series(self) -> None:
        noble = {"caramos_upgrade": "0.1.0"}
        self.assertEqual([], self.sent("noble", **noble))
        self.assertEqual(1, len(self.sent("resolute", **noble)))


class CheckRootTests(Tmp):
    def test_a_good_root_passes_on_both_editions(self) -> None:
        for edition in ("cinnamon", "xfce"):
            with self.subTest(edition):
                root = good_root(self.dir / edition, edition)
                self.assertEqual(check(root, edition), [])

    def test_missing_recommended_is_named(self) -> None:
        root = good_root(self.dir)
        text = (root / "var/lib/dpkg/status").read_text()
        write(root, "var/lib/dpkg/status", text + "\n" + stanza("caramos-ota2", Recommends="copyq-plugins"))
        self.assertTrue(any("copyq-plugins" in line for line in only(check(root), "packages")))
        self.assertEqual(run_cli("check-root", str(root), "--edition", "cinnamon", "--version", "1.7.0",
                                 "--manifest-remove", str(root.parent / "casper/filesystem.manifest-remove"))[0], 1)

    def test_a_missing_required_package_is_named(self) -> None:
        root = good_root(self.dir)
        text = (root / "var/lib/dpkg/status").read_text().replace("Package: caramos-artwork", "Package: other")
        write(root, "var/lib/dpkg/status", text)
        self.assertTrue(any("caramos-artwork" in line for line in only(check(root), "packages")))

    def test_old_version_is_named(self) -> None:
        root = good_root(self.dir / "x", "xfce")
        plugin = iso_image.changelog_version("xfce4-caramos-plugin")
        older = "1.0.0" if plugin != "1.0.0" else "0.1"
        text = (root / "var/lib/dpkg/status").read_text().replace(f"Version: {plugin}", f"Version: {older}")
        write(root, "var/lib/dpkg/status", text)
        lines = only(check(root, "xfce"), "versions")
        self.assertEqual(len(lines), 1)
        self.assertIn("xfce4-caramos-plugin", lines[0])
        self.assertIn(older, lines[0])

    def test_other_versions(self) -> None:
        root = good_root(self.dir)
        text = (root / "var/lib/dpkg/status").read_text()
        write(root, "var/lib/dpkg/status",
              text.replace("5.1.7-1build3+caramos2", "5.1.7-1build3+caramos1").replace("2.9.0-1caramos1", "2.9.0-1"))
        lines = only(check(root), "versions")
        self.assertEqual(len(lines), 2)
        self.assertIn("fcitx5-modules", lines[0])
        self.assertIn("fastfetch", lines[1])

    def test_the_kernel_is_the_one_that_updates_follow_and_the_only_one(self) -> None:
        root = good_root(self.dir)
        text = (root / "var/lib/dpkg/status").read_text()
        write(root, "var/lib/dpkg/status", text.replace("Package: linux-generic-hwe-24.04", "Package: linux-generic")
              + "\n" + stanza("linux-image-6.8.0-31-generic"))
        self.assertEqual(only(check(root), "kernel"), [
            "FAIL kernel: linux-generic-hwe-24.04 is not installed",
            "FAIL kernel: more than one: linux-image-6.14.0-37-generic, linux-image-6.8.0-31-generic"])
        write(root, "etc/os-release", "UBUNTU_CODENAME=resolute\n")
        self.assertRegex(only(check(root), "kernel")[0], r"linux-generic-hwe-26\.04\S* is not installed")

    def test_the_programs_of_1_x_are_counted_on_every_series_but_noble(self) -> None:
        """Mint's next series gets the check of lost programs too."""
        root = good_root(self.dir)
        self.assertEqual(only(check(root), "lost"), [])
        for series in ("resolute", "stonking"):
            write(root, "etc/os-release", f"UBUNTU_CODENAME={series}\n")
            self.assertIn("FAIL lost: fdisk was in CaramOS 1.x, is not here, and has no row in dropped-packages.tsv",
                          only(check(root), "lost"), series)

    def test_what_the_installer_removes_is_lost_on_the_computer(self) -> None:
        """The check holds the installed computer against an installed 1.x computer, not the live image (I1)."""
        root = good_root(self.dir)
        write(root, "etc/os-release", "UBUNTU_CODENAME=resolute\n")
        text = (root / "var/lib/dpkg/status").read_text()
        write(root, "var/lib/dpkg/status", text + "\n" + stanza("fdisk"))
        self.assertNotIn("fdisk", " ".join(only(check(root), "lost")))
        write(root.parent / "casper", "filesystem.manifest-remove", "ubiquity\nfdisk\n")
        self.assertIn("FAIL lost: fdisk was in CaramOS 1.x, is not here, and has no row in dropped-packages.tsv",
                      only(check(root), "lost"))

    def test_half_configured_is_named(self) -> None:
        root = good_root(self.dir)
        text = (root / "var/lib/dpkg/status").read_text()
        write(root, "var/lib/dpkg/status", text + "\n" + stanza("broken", status="install ok half-configured"))
        lines = only(check(root), "packages")
        self.assertEqual(len(lines), 1)
        self.assertIn("broken", lines[0])

    def test_thunderbird_locale_is_not_thunderbird(self) -> None:
        root = good_root(self.dir)
        self.assertEqual(only(check(root), "removed"), [])
        text = (root / "var/lib/dpkg/status").read_text()
        write(root, "var/lib/dpkg/status", text + "\n" + stanza("thunderbird") + "\n" + stanza("libreoffice-core"))
        lines = only(check(root), "removed")
        self.assertEqual(len(lines), 2)

    def test_nothing_we_need_is_removed_by_the_installer(self) -> None:
        root = good_root(self.dir)
        remove = root.parent / "casper/filesystem.manifest-remove"
        write(root, "var/lib/dpkg/status", "\n".join([
            (root / "var/lib/dpkg/status").read_text(),
            stanza("x", Depends="python3-debconf"),
        ]).replace("Package: caramos-desktop-cinnamon\nStatus: install ok installed\nArchitecture: all\nVersion: 1.0\n"
                   "Depends: caramos-settings-common",
                   "Package: caramos-desktop-cinnamon\nStatus: install ok installed\nArchitecture: all\nVersion: 1.0\n"
                   "Depends: caramos-settings-common, x"))
        remove.write_text("ubiquity\npython3-debconf\n")
        lines = only(check(root), "installer")
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("caramos-desktop-cinnamon > x > python3-debconf", lines[0])

    def reach(self, depends: str, extra: list[str], remove: str = "ubiquity\n") -> list[str]:
        root = good_root(self.dir / "reach")
        text = (root / "var/lib/dpkg/status").read_text().replace(
            "Depends: caramos-settings-common", f"Depends: caramos-settings-common, x")
        write(root, "var/lib/dpkg/status", "\n".join([text, stanza("x", Depends=depends), *extra]))
        (root.parent / "casper/filesystem.manifest-remove").write_text(remove)
        return only(check(root), "installer")

    def test_installer_second_alternative_installed_passes(self) -> None:
        # python3-debconf is not installed here (the stanza is cut away), y is: the first installed one counts
        root = good_root(self.dir / "alt")
        text = (root / "var/lib/dpkg/status").read_text().replace("Package: python3-debconf", "Package: y")
        text = text.replace("Depends: caramos-settings-common", "Depends: caramos-settings-common, x")
        write(root, "var/lib/dpkg/status", "\n".join([text, stanza("x", Depends="python3-debconf | y")]))
        self.assertEqual(only(check(root), "installer"), [])
        (root.parent / "casper/filesystem.manifest-remove").write_text("ubiquity\ny\n")
        self.assertEqual(len(only(check(root), "installer")), 1)

    def test_installer_removes_shim_by_its_own_code(self) -> None:
        lines = self.reach("shim-signed", [stanza("shim-signed")])
        self.assertEqual(len(lines), 1)
        self.assertIn("x > shim-signed", lines[0])

    def test_installer_without_ubiquity_in_the_list_fails(self) -> None:
        self.assertTrue(any("ubiquity" in line for line in self.reach("ubiquity", [], remove="foo\n")))

    def test_seed_by_migrations_fails(self) -> None:
        root = good_root(self.dir)
        write(root, "var/lib/caramos-ota/migrations.json", '{"schema": 1, "applied_migrations": []}')
        self.assertEqual(len(only(check(root), "seed")), 1)

    def test_seed_release_and_pending_mark(self) -> None:
        root = good_root(self.dir)
        write(root, "etc/caramos-release", 'VERSION="1.6.0"\n')
        write(root, "var/lib/caramos-ota/dconf-update-pending", "")
        self.assertEqual(len(only(check(root), "seed")), 2)

    def test_manual_names_automatic_ones(self) -> None:
        root = good_root(self.dir)
        write(root, "var/lib/apt/extended_states",
              "Package: caramos-ota\nArchitecture: all\nAuto-Installed: 1\n\nPackage: fcitx5\nAuto-Installed: 0\n")
        lines = only(check(root), "manual")
        self.assertEqual(len(lines), 1)
        self.assertIn("caramos-ota", lines[0])

    def test_what_only_our_metapackage_needs_is_manual(self) -> None:
        """Somebody removes an app of Mint, and apt takes mint-meta-<edition> and our metapackage along: whatever the
        latter needs has to stay by itself. caramos-artwork is needed by packages that stay."""
        for edition in iso_image.EDITIONS:
            root = good_root(self.dir / edition, edition)
            stay = [f"caramos-desktop-{edition}", "caramos-settings-common", f"caramos-settings-{edition}",
                    "caramos-branding", "caramos-ota", "fcitx5", "fcitx5-lotus", "im-config"]
            self.assertEqual(iso_image.stay_by_name(iso_image.installed(root), edition), stay)
            shown = io.StringIO()
            with contextlib.redirect_stdout(shown):
                self.assertEqual(iso_image.main(["manual", str(root), "--edition", edition]), 0)
            self.assertEqual(shown.getvalue().split(), stay)
            write(root, "var/lib/apt/extended_states", "".join(
                f"Package: {name}\nArchitecture: all\nAuto-Installed: 1\n\n"
                for name in (*stay, f"mint-meta-{edition}", "caramos-artwork")))
            self.assertEqual(only(check(root, edition), "manual"),
                             [f"FAIL manual: {name} is marked automatic" for name in stay])

    def test_left_over_build_source_fails(self) -> None:
        root = good_root(self.dir)
        write(root, "etc/apt/sources.list.d/build.list", "deb [trusted=yes] file:///caramos-local ./\n")
        write(root, "etc/caramos-customized", "")
        write(root, "etc/foo.conf.dpkg-new", "")
        lines = only(check(root), "paths")
        self.assertEqual(len(lines), 3, lines)
        self.assertTrue(any("caramos-local" in line for line in lines))

    def test_the_old_xfce_defaults_are_gone_but_the_menu_order_stays(self) -> None:
        # caramos-ota's own file is there on both editions, and 62caramos-xfce-defaults reads the folder for it.
        order = "etc/xdg/caramos-xfce/menus/applications-merged/caramos-order.menu"
        for edition in ("cinnamon", "xfce"):
            root = good_root(self.dir / edition, edition)
            write(root, order, "<Menu/>\n")
            self.assertEqual(only(check(root, edition), "paths"), [])
            write(root, "etc/xdg/caramos-xfce/xfce4/panel/docklike.rc", "")
            write(root, "etc/xdg/caramos-xfce/xfce-mimeapps.list", "")
            lines = only(check(root, edition), "paths")
            self.assertEqual(len(lines), 2, lines)

    def test_paths_are_read_inside_the_root(self) -> None:
        root = good_root(self.dir)
        # default.plymouth leads out of ROOT to a host path that does not hold the theme: still inside it
        (root / "usr/share/plymouth/themes/default.plymouth").unlink()
        os.symlink("../../../../../../../../../../../tmp/nothing", root / "usr/share/plymouth/themes/default.plymouth")
        self.assertEqual(len(only(check(root), "paths")), 1)

    def test_missing_paths(self) -> None:
        root = good_root(self.dir / "m", "xfce")
        (root / "usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml").unlink()
        shutil.rmtree(root / "usr/lib/locale")
        self.assertEqual(len(only(check(root, "xfce"), "paths")), 2)

    def test_names(self) -> None:
        root = good_root(self.dir)
        write(root, "usr/lib/ubiquity/ubiquity/misc.py", GET_RELEASE.format(v="1.6.0"))
        (line,) = only(check(root), "names")
        for word in ("1.6.0", "1.7.0", "CARAMOS_VERSION", "scripts/config.sh"):  # both numbers, and where the wrong one is from
            self.assertIn(word, line)
        write(root, "usr/lib/ubiquity/ubiquity/misc.py", "def get_release():\n    return ReleaseInfo(name='Linux Mint', version='22.3')\n")
        (line,) = only(check(root), "names")
        self.assertIn("0200", line)
        self.assertNotIn("config.sh", line)

    # ---- fix round 1 -------------------------------------------------------------------------------------

    def test_traces_of_the_local_repository_are_seen_by_name_target_and_content(self) -> None:
        import local_repo
        for rel, content, link in (
            ("etc/apt/preferences.d/zz-caramos-local.pref", local_repo.pin_text() if hasattr(local_repo, "pin_text") else "Pin: release o=CaramOS-local\n", None),
            ("var/lib/apt/lists/_tmp_caramos-local_._Packages", "", "/tmp/caramos-local/Packages"),
            ("var/lib/apt/lists/_tmp_caramos-local_._Release", "Origin: CaramOS-local\n", None),
            ("etc/apt/sources.list.d/other.list", "deb file:///tmp/CARAMOS-LOCAL ./\n", None),
            ("etc/apt/odd.conf", "# o=CaramOS-local\n", None),
        ):
            with self.subTest(rel):
                root = good_root(self.dir / rel.replace("/", "_"))
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                if link:
                    os.symlink(link, path)
                else:
                    path.write_text(content)
                self.assertEqual(len(only(check(root), "paths")), 1, only(check(root), "paths"))

    def test_an_empty_or_dangling_generated_file_fails(self) -> None:
        root = good_root(self.dir)
        write(root, "etc/dconf/db/local", "")
        self.assertEqual(len(only(check(root), "paths")), 1)
        (root / "etc/dconf/db/local").unlink()
        os.symlink("/nowhere", root / "etc/dconf/db/local")
        self.assertEqual(len(only(check(root), "paths")), 1)

    @unittest.skipIf(os.geteuid() == 0, "root reads every file")
    def test_a_file_that_cannot_be_read_is_exit_2(self) -> None:
        root = good_root(self.dir)
        hidden = write(root, "etc/apt/hidden.list", "deb caramos-local\n", 0)
        self.addCleanup(hidden.chmod, 0o600)
        with self.assertRaises(iso_image.IsoError):
            check(root)
        hidden.chmod(0o600)
        extended = root / "var/lib/apt/extended_states"
        extended.chmod(0)
        self.addCleanup(extended.chmod, 0o600)
        with self.assertRaises(iso_image.IsoError):
            check(root)


def squashfs_header(block: int) -> bytes:
    return b"hsqs" + struct.pack("<II", 0, 0) + struct.pack("<I", block) + b"\0" * 80


class CheckMediumTests(Tmp):
    def medium(self, block: int = 131072) -> tuple[Path, Path]:
        root = good_root(self.dir)
        medium = self.dir / "medium"
        write(medium, "casper/filesystem.squashfs", squashfs_header(block))
        write(medium, "casper/filesystem.manifest", iso_image.manifest(root))
        total = sum(os.lstat(p).st_blocks * 512 for p in [root, *root.rglob("*")])
        write(medium, "casper/filesystem.size", str(total))
        (medium / "casper/filesystem.manifest-remove").write_text("ubiquity\n")
        write(root, "boot/initrd.img-6.8.0-1-generic", b"old")
        write(root, "boot/initrd.img-6.8.0-10-generic", b"new")
        write(root, "boot/initrd.img-6.8.0-9-generic", b"older")
        write(medium, "casper/initrd.lz", b"new")
        # the files of ROOT changed after the size above was taken: take it again, when the disk has them (until then a
        # file system may count other blocks than a moment later)
        for path in root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                with open(path, "rb") as file:
                    os.fsync(file.fileno())
        total = sum(os.lstat(p).st_blocks * 512 for p in [root, *root.rglob("*")])
        write(medium, "casper/filesystem.size", str(total))
        import hashlib
        write(medium, "md5sum.txt", "".join(
            f"{hashlib.md5((medium / 'casper' / n).read_bytes()).hexdigest()}  ./casper/{n}\n"
            for n in ("filesystem.squashfs", "filesystem.manifest", "filesystem.size",
                      "filesystem.manifest-remove", "initrd.lz")))
        return medium, root

    def test_a_good_medium_passes(self) -> None:
        medium, root = self.medium()
        self.assertEqual(iso_image.check_medium(medium, root, "cinnamon"), [])

    def test_the_kernel_of_the_medium_is_the_one_of_its_initrd(self) -> None:
        import hashlib
        medium, root = self.medium()
        write(root, "boot/vmlinuz-6.8.0-9-generic", b"")
        write(root, "boot/vmlinuz-6.8.0-10-generic", b"")
        write(medium, "casper/vmlinuz", b"")
        with (medium / "md5sum.txt").open("a") as sums:
            sums.write(f"{hashlib.md5(b'').hexdigest()}  ./casper/vmlinuz\n")
        self.assertEqual(iso_image.check_medium(medium, root, "cinnamon"), [])
        write(medium, "casper/vmlinuz", b"of Mint's own ISO")
        self.assertIn("FAIL medium: casper/vmlinuz is not vmlinuz-6.8.0-10-generic", iso_image.check_medium(medium, root, "cinnamon"))
        (medium / "casper/vmlinuz").unlink()
        self.assertIn("FAIL medium: casper/vmlinuz is not there", iso_image.check_medium(medium, root, "cinnamon"))

    def test_medium_block_size(self) -> None:
        medium, root = self.medium(1048576)
        lines = iso_image.check_medium(medium, root, "cinnamon")
        self.assertEqual(len(lines), 1)
        self.assertIn("1048576", lines[0])

    def test_medium_other_faults(self) -> None:
        medium, root = self.medium()
        (medium / "casper/filesystem.manifest").write_text("other\t1\n")
        (medium / "casper/filesystem.size").write_text("12\n")
        (medium / "casper/filesystem.manifest-remove").write_text("foo\n")
        (medium / "casper/initrd.lz").write_bytes(b"older")
        (medium / "md5sum.txt").write_text("0  ./casper/filesystem.size\n")
        lines = iso_image.check_medium(medium, root, "cinnamon")
        text = "\n".join(lines)
        for fragment in ("filesystem.manifest is not", "whole number", "does not name ubiquity",
                         "initrd.lz is not initrd.img-6.8.0-10-generic", "no line for casper/initrd.lz"):
            self.assertIn(fragment, text)

    def test_the_hashes_of_md5sum_are_checked(self) -> None:
        import hashlib
        medium, root = self.medium()
        names = ["casper/filesystem.squashfs", "casper/filesystem.manifest", "casper/filesystem.size",
                 "casper/filesystem.manifest-remove", "casper/initrd.lz"]
        lines = "".join(f"{hashlib.md5((medium / n).read_bytes()).hexdigest()}  ./{n}\n" for n in names)
        (medium / "md5sum.txt").write_text(lines)
        self.assertEqual(iso_image.check_medium(medium, root, "cinnamon"), [])
        (medium / "casper/initrd.lz").write_bytes(b"new")
        (medium / "md5sum.txt").write_text(lines.replace(lines.splitlines()[4].split()[0], "0" * 32))
        text = "\n".join(iso_image.check_medium(medium, root, "cinnamon"))
        self.assertIn("md5sum.txt has the wrong hash for casper/initrd.lz", text)
        write(medium, "dists/noble/Release", "x")
        write(medium, "isolinux/isolinux.bin", "x")
        write(medium, "isolinux/boot.cat", "x")
        (medium / "md5sum.txt").write_text(lines)
        self.assertEqual(iso_image.check_medium(medium, root, "cinnamon"),
                         ["FAIL medium: md5sum.txt has no line for dists/noble/Release"])
        (medium / "md5sum.txt").write_text(lines + "00000000000000000000000000000000  ./gone\n")
        self.assertIn("md5sum.txt names gone", "\n".join(iso_image.check_medium(medium, root, "cinnamon")))

    def test_size_within_one_percent(self) -> None:
        medium, root = self.medium()
        total = int((medium / "casper/filesystem.size").read_text())
        (medium / "casper/filesystem.size").write_text(str(total + total // 200))
        self.assertEqual([ln for ln in iso_image.check_medium(medium, root, "cinnamon") if "filesystem.size is" in ln], [])


class ChangesTests(Tmp):
    def expected(self, text: str) -> Path:
        return write(self.dir, "expected.tsv", text)

    def test_changes_both_ways(self) -> None:
        expected = self.expected("# header\nboth\t+\tnew-a\tadded\nboth\t-\told-a\tgone\ncinnamon\t+\tonly-cin\tx\nxfce\t+\tonly-xfce\ty\n")
        old = "common\t1\nold-a\t1\nold-b\t1\n"
        new = "common\t1\nnew-a\t1\nnew-b\t1\n"
        lines = iso_image.package_changes(old, new, "cinnamon", expected)
        text = "\n".join(lines)
        self.assertIn("old-b 1 is lost", text)
        self.assertIn("new-b 1 is new", text)
        self.assertIn("only-cin should be new", text)
        self.assertNotIn("only-xfce", text)
        self.assertNotIn("new-a ", text)
        self.assertEqual(len(lines), 3, lines)

    def test_an_expected_change_that_did_not_happen_fails(self) -> None:
        expected = self.expected("both\t+\tnew-a\tadded\nboth\t-\told-a\tgone\n")
        lines = iso_image.package_changes("old-a\t1\n", "old-a\t1\n", "xfce", expected)
        self.assertEqual(len(lines), 2)
        self.assertTrue(all(line.startswith("FAIL changes:") for line in lines))

    def test_lower_version_than_the_reference_fails(self) -> None:
        expected = self.expected("both\t+\tx\tr\n")
        lines = iso_image.package_changes("ca-certificates\t20261130\n", "ca-certificates\t20240203\nx\t1\n",
                                          "cinnamon", expected)
        self.assertEqual(len(lines), 1, lines)
        for fragment in ("ca-certificates", "20261130", "20240203"):
            self.assertIn(fragment, lines[0])

    def test_a_lower_version_with_a_reason_is_accepted_and_must_happen(self) -> None:
        expected = self.expected("both\t<\tpkg\tMint's build is older on purpose\n")
        self.assertEqual(iso_image.package_changes("pkg\t2\n", "pkg\t1\n", "xfce", expected), [])
        self.assertEqual(len(iso_image.package_changes("pkg\t1\n", "pkg\t2\n", "xfce", expected)), 2)

    def test_newer_is_no_fault(self) -> None:
        expected = self.expected("both\t+\tx\tr\n")
        lines = iso_image.package_changes("curl\t8.5.0-2ubuntu10.6\n", "curl\t8.5.0-2ubuntu10.16\nx\t1\n", "xfce", expected)
        self.assertEqual(lines, ["newer curl 8.5.0-2ubuntu10.6 8.5.0-2ubuntu10.16"])
        rules = iso_image.rules_of(lines)
        self.assertEqual(len(rules), 1)
        self.assertTrue(rules[0].startswith("packages:curl  # "))

    def test_version_order_is_dpkg_order(self) -> None:
        pairs = [("1.0~rc1", "1.0"), ("1.0", "1.0+b1"), ("2.0", "1:0.1"), ("1.9", "1.10"), ("2.0-1build3", "2.0-1build10"),
                 ("1.7.0~test0-0caramos1", "1.7.0-0caramos1"), ("5.1.7-1build3+caramos1", "5.1.7-1build3+caramos2")]
        for low, high in pairs:
            with self.subTest(low=low, high=high):
                self.assertEqual(iso_image.compare_versions(low, high), -1)
                self.assertEqual(iso_image.compare_versions(high, low), 1)
                if shutil.which("dpkg"):
                    lt = subprocess.run(["dpkg", "--compare-versions", low, "lt", high]).returncode
                    self.assertEqual(lt, 0)
        self.assertEqual(iso_image.compare_versions("1.0", "1.0"), 0)

    def test_a_name_with_an_architecture_matches_a_row_without_it(self) -> None:
        expected = self.expected("both\t-\tlibqt5quick5\tgone\nboth\t+\tnew-lib\tcame\n")
        old = "libqt5quick5:amd64\t5\nlibc6:amd64\t2\nlibc6:i386\t2\n"
        new = "new-lib:amd64\t1\nlibc6:amd64\t2\nlibc6:i386\t2\n"
        self.assertEqual(iso_image.package_changes(old, new, "xfce", expected), [])
        # with two architectures the full name is the key
        two = self.expected("both\t-\tlibc6\tgone\n")
        self.assertEqual(len(iso_image.package_changes(old, "new-lib:amd64\t1\n", "xfce", two)), 5)

    def test_rules_have_no_architecture(self) -> None:
        lines = iso_image.package_changes("libcurl4t64:amd64\t1\nwget\t1\n", "libcurl4t64:amd64\t2\nwget\t2\n", "xfce",
                                          self.expected(""))
        self.assertEqual([r.split("  # ")[0] for r in iso_image.rules_of(lines)],
                         ["packages:libcurl4t64", "packages:wget"])

    def test_command_rules_and_exit_codes(self) -> None:
        old = write(self.dir, "old", "curl\t1\n")
        new = write(self.dir, "new", "curl\t2\n")
        expected = self.expected("")
        self.assertEqual(run_cli("changes", str(old), str(new), "--edition", "xfce", "--expected", str(expected)),
                         (0, "newer curl 1 2\n"))
        code, out = run_cli("changes", str(old), str(new), "--edition", "xfce", "--expected", str(expected), "--rules")
        self.assertEqual((code, out.startswith("packages:curl  # ")), (0, True))
        code, _ = run_cli("changes", str(new), str(old), "--edition", "xfce", "--expected", str(expected))
        self.assertEqual(code, 1)
        self.assertEqual(run_cli("changes", str(old), str(new), "--edition", "windows")[0], 2)

    def test_a_bad_rule_file_is_exit_2(self) -> None:
        old = write(self.dir, "old", "a\t1\n")
        bad = self.expected("both\t+\tonly-three-fields\n")
        self.assertEqual(run_cli("changes", str(old), str(old), "--edition", "xfce", "--expected", str(bad))[0], 2)


class CommittedExpectationTests(unittest.TestCase):
    def rows(self, name: str, width: int) -> list[list[str]]:
        out = []
        for line in (TOOLS / name).read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.split("\t")
            self.assertEqual(len(fields), width, f"{name}: {line!r}")
            self.assertTrue(all(f.strip() for f in fields), f"{name}: an empty field in {line!r}")
            out.append(fields)
        return out

    def test_committed_expectations(self) -> None:
        packages = self.rows("expected-packages.tsv", 4)
        self.assertTrue(packages)
        seen = set()
        for edition, sign, name, _ in packages:
            self.assertIn(edition, ("both", "cinnamon", "xfce"))
            self.assertIn(sign, ("+", "-", "<"))
            for each in (("cinnamon", "xfce") if edition == "both" else (edition,)):
                self.assertNotIn((each, name), seen, f"{name} is in expected-packages.tsv twice for {each}")
                seen.add((each, name))
        plus = {name for _, sign, name, _ in packages if sign == "+"}
        for name in ("caramos-artwork", "caramos-branding", "caramos-settings-common", "caramos-desktop-xfce",
                     "caramos-settings-cinnamon"):
            self.assertIn(name, plus)
        files = self.rows("expected-files.tsv", 5)
        seen = set()
        for edition, area, kind, path, _ in files:
            self.assertIn(edition, ("both", "cinnamon", "xfce"))
            self.assertIn(area, ("medium", "image"))
            self.assertIn(kind, iso_image.ROW_KINDS)
            for each in (("cinnamon", "xfce") if edition == "both" else (edition,)):
                key = (each, area, kind, path)
                self.assertNotIn(key, seen, f"{key} is in expected-files.tsv twice")
                seen.add(key)

    def test_no_row_for_the_number_of_the_version(self) -> None:
        """`files` takes the number out of these four records; a row would allow any content there, the loss of the
        name of the system or of a title of the boot menu too."""
        rows = self.rows("expected-files.tsv", 5)
        numbered = {*iso_image.NUMBERED_MEDIUM, "volume-label", iso_image.RELEASE_FILE}
        self.assertEqual(numbered & {path for _, _, kind, path, _ in rows if kind == "content"}, set())


# ------------------------------------------------------------------------------------------ whole ISOs


NONE = "explained by dpkg: 0 paths (+ 0, - 0, content 0)"
ONE = "explained by dpkg: 1 paths (+ 0, - 0, content 1)"


class IsoTests(Tmp):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools("mksquashfs", "unsquashfs", "xorriso")
        cls.addClassCleanup(os.umask, os.umask(0o022))  # the modes of the made-up trees are compared

    def tree(self, name: str, files: dict[str, str | bytes] | None = None, packages: list[str] | None = None,
             lists: dict[str, str] | None = None, diversions: str = "") -> Path:
        root = self.dir / f"tree-{name}"
        write(root, "usr/bin/tool", "#!/bin/sh\n", 0o755)
        write(root, "etc/plain.conf", "plain\n", 0o644)
        os.symlink("usr/bin", root / "bin")
        os.symlink("tool", root / "usr/bin/alias")
        write_status(root, packages if packages is not None else [stanza("base", "1")])
        write(root, "var/lib/dpkg/diversions", diversions)
        for package, text in (lists or {"base": "/usr/bin/tool\n/etc/plain.conf\n"}).items():
            write(root, f"var/lib/dpkg/info/{package}.list", text)
        write(root, "var/cache/junk", "junk-" + name)
        for rel, content in (files or {}).items():
            write(root, rel, content)
        return root

    def iso(self, name: str, root: Path, label: str = "CaramOS Test", medium: dict[str, str] | None = None,
            uid: int = 0, args: list[str] | None = None, links: dict[str, str] | None = None) -> Path:
        stage = self.dir / f"stage-{name}"
        (stage / "casper").mkdir(parents=True)
        subprocess.run(["mksquashfs", str(root), str(stage / "casper/filesystem.squashfs"), "-noappend", "-quiet",
                        "-comp", "gzip", "-force-uid", str(uid), "-force-gid", str(uid)], check=True, capture_output=True)
        write(stage, "casper/filesystem.manifest", "x\t1\n")
        write(stage, "md5sum.txt", "same\n")
        write(stage, "boot/grub/grub.cfg", "set timeout=5\n")
        for rel, content in (medium or {}).items():
            write(stage, rel, content)
        for rel, target in (links or {}).items():
            os.symlink(target, stage / rel)
        out = self.dir / f"{name}.iso"
        subprocess.run(["xorriso", "-as", "mkisofs", "-quiet", "-V", label, *(args or []), "-o", str(out), str(stage)],
                       check=True, capture_output=True)
        return out

    def expected(self, text: str = "") -> Path:
        return write(self.dir, "expected-files.tsv", text)

    def files(self, old: Path, new: Path, expected: str = "") -> list[str]:
        return iso_image.file_changes(old, new, "cinnamon", self.expected(expected))

    def pair(self, **new_kwargs) -> tuple[Path, Path]:
        a = self.iso("a", self.tree("a"))
        return a, self.iso("b", self.tree("b", **new_kwargs.pop("tree", {})), **new_kwargs)

    def test_files_equal(self) -> None:
        a = self.iso("a", self.tree("a"))
        b = self.iso("b", self.tree("b"))
        self.assertEqual(self.files(a, b), [NONE])
        self.assertEqual(run_cli("files", str(a), str(b), "--edition", "cinnamon", "--expected", str(self.expected()))[0], 0)

    def test_extra_file_is_named(self) -> None:
        a, b = self.pair(tree={"files": {"opt/extra/leak.txt": "leak"}})
        lines = self.files(a, b)
        self.assertTrue(any("image + opt/extra/leak.txt" in line for line in lines), lines)
        self.assertTrue(any("image + opt/extra:" in line for line in lines), "the folder is a new path too")
        rows = "cinnamon\timage\t+\topt/**\tthe test adds it\n"
        self.assertEqual(self.files(a, b, rows), [NONE])
        self.assertEqual(run_cli("files", str(a), str(b), "--edition", "cinnamon", "--expected", str(self.expected()))[0], 1)

    def test_lost_file(self) -> None:
        a = self.iso("a", self.tree("a", {"opt/old.txt": "old"}))
        b = self.iso("b", self.tree("b"))
        self.assertTrue(any("image - opt/old.txt" in line for line in self.files(a, b)))

    def test_mode_owner_link_content(self) -> None:
        a = self.iso("a", self.tree("a"))
        root = self.tree("b")
        (root / "etc/plain.conf").chmod(0o600)
        os.unlink(root / "usr/bin/alias")
        os.symlink("elsewhere", root / "usr/bin/alias")
        write(root, "usr/bin/tool", "#!/bin/sh\necho changed\n", 0o755)
        b = self.iso("b", root, uid=1234)
        text = "\n".join(self.files(a, b))
        for fragment in ("image mode etc/plain.conf: 644 then 600", "image owner etc/plain.conf: 0:0 then 1234:1234",
                         "image link usr/bin/alias: tool then elsewhere", "image content usr/bin/tool"):
            self.assertIn(fragment, text)

    def test_type_change(self) -> None:
        a = self.iso("a", self.tree("a"))
        root = self.tree("b")
        (root / "etc/plain.conf").unlink()
        os.symlink("x", root / "etc/plain.conf")
        self.assertTrue(any("image type etc/plain.conf: R then S" in line for line in self.files(a, self.iso("b", root))))

    def test_medium_file_and_label(self) -> None:
        a = self.iso("a", self.tree("a"), medium={"boot/grub/extra.cfg": "one"})
        b = self.iso("b", self.tree("b"), label="CaramOS Other", medium={"boot/grub/extra.cfg": "two", "new.txt": "n"})
        text = "\n".join(self.files(a, b))
        self.assertIn("medium content boot/grub/extra.cfg", text)
        self.assertIn("medium + new.txt", text)
        self.assertIn("medium content volume-label: 'CaramOS Test' then 'CaramOS Other'", text)
        self.assertNotIn("md5sum.txt", text)
        self.assertNotIn("filesystem.manifest", text)

    def numbered(self, name: str, version: str, title: str = "CaramOS {v} Cinnamon 64-bit",
                 release: str = 'NAME="CaramOS"\nVERSION="{v}"\nCHANNEL="stable"\n',
                 label: str = "CaramOS {v} Cinnamon") -> Path:
        """An ISO whose boot menus, disc name and /etc/caramos-release carry the number of its version."""
        grub = f'menuentry "{title.format(v=version)}" {{\n}}\nmenuentry "CaramOS (English)" {{\n}}\n'
        live = f"label live\n  menu label {title.format(v=version)}\n"
        root = self.tree(name, {"etc/caramos-release": release.format(v=version)})
        return self.iso(name, root, label=label.format(v=version),
                        medium={"boot/grub/grub.cfg": grub, "isolinux/live.cfg": live})

    def test_another_version_number_alone_is_no_difference(self) -> None:
        old = self.numbered("a", "1.6.0")
        self.assertEqual(self.files(old, self.numbered("b", "1.7.0")), [NONE])
        self.assertEqual(self.files(old, self.numbered("c", "1.6.0.1")), [NONE], "a number that starts like the other")

    def test_a_boot_menu_that_lost_a_title_or_has_mint_again_fails(self) -> None:
        old = self.numbered("a", "1.6.0")
        lines = self.files(old, self.numbered("b", "1.7.0", title="Linux Mint {v} Cinnamon 64-bit"))
        self.assertTrue(any("medium content boot/grub/grub.cfg" in line for line in lines), lines)
        self.assertTrue(any("medium content isolinux/live.cfg" in line for line in lines), lines)
        root = self.tree("c", {"etc/caramos-release": 'NAME="CaramOS"\nVERSION="1.7.0"\nCHANNEL="stable"\n'})
        new = self.iso("c", root, label="CaramOS 1.7.0 Cinnamon", medium={
            "boot/grub/grub.cfg": 'menuentry "CaramOS 1.7.0 Cinnamon 64-bit" {\n}\n',
            "isolinux/live.cfg": "label live\n  menu label CaramOS 1.7.0 Cinnamon 64-bit\n"})
        lines = self.files(old, new)
        self.assertEqual([line for line in lines if line.startswith("FAIL")],
                         [line for line in lines if "boot/grub/grub.cfg" in line], "the English entry is lost")
        self.assertEqual(len([line for line in lines if line.startswith("FAIL")]), 1, lines)

    def test_another_disc_name_or_system_name_fails(self) -> None:
        old = self.numbered("a", "1.6.0")
        lines = self.files(old, self.numbered("b", "1.7.0", label="Linux Mint {v} Cinnamon"))
        self.assertEqual([line for line in lines if line.startswith("FAIL")],
                         ["FAIL files: medium content volume-label: 'CaramOS 1.6.0 Cinnamon' then "
                          "'Linux Mint 1.7.0 Cinnamon', and no row in expected-files.tsv"])
        mint = 'NAME="Linux Mint"\nVERSION="{v}"\nCHANNEL="stable"\n'
        lines = self.files(old, self.numbered("c", "1.7.0", release=mint))
        fails = [line for line in lines if line.startswith("FAIL")]
        self.assertEqual(len(fails), 1, lines)
        self.assertTrue(fails[0].startswith("FAIL files: image content etc/caramos-release: "), fails)

    def test_without_a_version_in_caramos_release_the_number_counts(self) -> None:
        old = self.numbered("a", "1.6.0")
        lines = self.files(old, self.numbered("b", "1.7.0", release='NAME="CaramOS"\n'))
        for path in ("volume-label", "boot/grub/grub.cfg", "isolinux/live.cfg", "etc/caramos-release"):
            self.assertTrue(any(f"content {path}" in line for line in lines if line.startswith("FAIL")), (path, lines))

    def test_package_files_are_explained(self) -> None:
        old = self.iso("a", self.tree("a", {"usr/lib/lib.so": "v1"}, [stanza("base", "1"), stanza("lib", "1")],
                                      {"base": "/usr/bin/tool\n", "lib": "/usr/lib/lib.so\n"}))
        # a new package's file, a newer version's content and file, the same content with another mode
        new_tree = self.tree("b", {"usr/lib/lib.so": "v2", "usr/lib/lib2.so": "v2", "usr/share/new/f": "f"},
                             [stanza("base", "1"), stanza("lib", "2"), stanza("fresh", "1")],
                             {"base": "/usr/bin/tool\n", "lib": "/usr/lib/lib.so\n/usr/lib/lib2.so\n",
                              "fresh": "/usr/share\n/usr/share/new\n/usr/share/new/f\n"})
        new = self.iso("b", new_tree)
        lines = self.files(old, new)
        self.assertEqual(lines, ["explained by dpkg: 5 paths (+ 4, - 0, content 1)"], lines)
        broken = self.tree("c", {"usr/lib/lib.so": "v2"}, [stanza("base", "1"), stanza("lib", "2")],
                           {"base": "/usr/bin/tool\n", "lib": "/usr/lib/lib.so\n"})
        (broken / "usr/lib/lib.so").chmod(0o777)
        lines = self.files(old, self.iso("c", broken))
        self.assertEqual(len([ln for ln in lines if ln.startswith("FAIL")]), 1)
        self.assertIn("image mode usr/lib/lib.so", lines[0])

    def test_a_path_of_a_package_that_both_have_at_one_version_is_not_explained(self) -> None:
        old = self.iso("a", self.tree("a"))
        new = self.iso("b", self.tree("b", {"etc/plain.conf": "edited\n"}))
        self.assertTrue(any("image content etc/plain.conf" in ln for ln in self.files(old, new)))

    def test_moving_packages_explain_their_content(self) -> None:
        pkgs = [stanza("base", "1"), stanza("caramos-ota", "1")]
        lists = {"base": "/usr/bin/tool\n", "caramos-ota": "/opt/ota.py\n"}
        old = self.iso("a", self.tree("a", {"opt/ota.py": "1"}, pkgs, lists))
        new = self.iso("b", self.tree("b", {"opt/ota.py": "2"}, pkgs, lists))
        self.assertEqual(self.files(old, new), [ONE])

    def test_a_diverted_path(self) -> None:
        # /usr/bin/tool is diverted by `diverter` to /usr/bin/tool.real: the file `real` lists for /usr/bin/tool lives
        # at the new place; `diverter`'s own file stays at the old one
        diversions = "/usr/bin/tool\n/usr/bin/tool.real\ndiverter\n"
        pkgs = [stanza("base", "1"), stanza("real", "1")]
        lists = {"base": "/usr/bin/tool\n", "real": "/usr/bin/tool\n"}
        old = self.iso("a", self.tree("a", {"usr/bin/tool.real": "1"}, pkgs, lists, diversions))
        pkgs_b = [stanza("base", "1"), stanza("real", "2")]
        new = self.iso("b", self.tree("b", {"usr/bin/tool.real": "2"}, pkgs_b, lists, diversions))
        self.assertEqual(self.files(old, new), [ONE])
        # without the diversion the same difference is nobody's
        old = self.iso("c", self.tree("c", {"usr/bin/tool.real": "1"}, pkgs, lists, ""))
        new = self.iso("d", self.tree("d", {"usr/bin/tool.real": "2"}, pkgs_b, lists, ""))
        self.assertTrue(any("image content usr/bin/tool.real" in ln for ln in self.files(old, new)))

    def test_merged_usr_paths(self) -> None:
        pkgs = [stanza("base", "1"), stanza("sh", "1")]
        lists = {"base": "/usr/bin/tool\n", "sh": "/bin/ls\n"}
        old = self.iso("a", self.tree("a", {"usr/bin/ls": "1"}, pkgs, lists))
        new = self.iso("b", self.tree("b", {"usr/bin/ls": "2"}, [stanza("base", "1"), stanza("sh", "2")], lists))
        self.assertEqual(self.files(old, new), [ONE])

    def test_scratch_and_generated_files(self) -> None:
        a = self.iso("a", self.tree("a", {"var/log/x": "1", "usr/lib/p/__pycache__/m.pyc": "1", "etc/ld.so.cache": "1",
                                          "usr/share/icons/t/icon-theme.cache": "1"}))
        b = self.iso("b", self.tree("b", {"var/log/x": "2", "usr/lib/p/__pycache__/m.pyc": "2", "etc/ld.so.cache": "2",
                                          "usr/share/icons/t/icon-theme.cache": "2"}))
        self.assertEqual(self.files(a, b), [NONE])
        c = self.tree("c", {"etc/ld.so.cache": "2"})
        (c / "etc/ld.so.cache").chmod(0o600)
        lines = self.files(self.iso("a2", self.tree("a2", {"etc/ld.so.cache": "1"})), self.iso("c", c))
        self.assertTrue(any("image mode etc/ld.so.cache" in ln for ln in lines))

    def test_a_row_that_matches_nothing_fails(self) -> None:
        a = self.iso("a", self.tree("a"))
        b = self.iso("b", self.tree("b"))
        lines = self.files(a, b, "xfce\timage\t+\topt/never\tfor the other edition\n"
                                 "both\timage\t+\topt/never\twhy not\n")
        self.assertEqual(len(lines), 2)
        self.assertIn("matches nothing", lines[0])
        self.assertIn("opt/never", lines[0])
        self.assertNotIn("for the other edition", "\n".join(lines))

    def test_hashes_are_right(self) -> None:
        body = b"hello\n"
        names = {"a/known": body, "a/empty": b"", "a/twin1": b"twin\n", "a/twin2": b"twin\n", "a/with space": b"sp\n",
                 "# first": b"first line of data\n", "a/new\nline": b"nl\n"}
        root = self.tree("h")
        for rel, content in names.items():
            write(root, rel, content)
        os.link(root / "a/known", root / "a/hard link")
        iso = self.iso("h", root)
        media = iso_image.Medium(iso)
        image = iso_image.read_image(iso, media.squashfs_offset())
        import hashlib

        for rel, content in names.items():
            with self.subTest(rel):
                record = image.records[rel]
                self.assertEqual((record[0], record[4], record[5]), ("R", len(content), hashlib.sha256(content).digest()))
        self.assertEqual(image.records["a/hard link"][5], hashlib.sha256(body).digest())
        self.assertEqual(image.records["bin"][:1] + image.records["bin"][5:], ("S", "usr/bin"))
        self.assertEqual(image.records["etc/plain.conf"][1], "644")
        self.assertNotIn("var/cache/junk", image.records)

    def test_an_empty_line_is_skipped(self) -> None:
        image = iso_image.parse_stream(io.BytesIO(b"/ D 0 755 0 0\n\na S 0 777 0 0 b\n#\n# START OF DATA - DO NOT MODIFY\n#\n"))
        self.assertEqual(sorted(image.records), ["/", "a"])

    def test_stream_errors_are_reported(self) -> None:
        with self.assertRaises(iso_image.IsoError):
            iso_image.parse_stream(io.BytesIO(b"/ D 0 755 0 0\n"))
        with self.assertRaises(iso_image.IsoError):
            iso_image.parse_stream(io.BytesIO(b"a R 0 644 0 0 9 0 0\n#\n# START OF DATA - DO NOT MODIFY\n#\nshort"))

    def test_not_an_iso_is_exit_2(self) -> None:
        bad = write(self.dir, "bad.iso", "not an iso")
        self.assertEqual(run_cli("files", str(bad), str(bad), "--edition", "xfce", "--expected", str(self.expected()))[0], 2)

    # ---- fix round 1 -------------------------------------------------------------------------------------

    def fails(self, lines: list[str]) -> list[str]:
        return [ln for ln in lines if ln.startswith("FAIL")]

    def c1_pair(self, package: str, old_v: str, new_v: str, in_new_list: bool = True, new_has_file: bool = False,
                old_has_file: bool = True, new_extra_package: str | None = None) -> list[str]:
        base = stanza("base", "1")
        lists_old = {"base": "/usr/bin/tool\n", package: "/opt\n/opt/x\n/opt/x/f\n"}
        lists_new = {"base": "/usr/bin/tool\n", package: "/opt\n/opt/x\n/opt/x/f\n" if in_new_list else ""}
        old = self.iso("a", self.tree("a", {"opt/x/f": "a"} if old_has_file else {"opt/x/g": "g"},
                                      [base, stanza(package, old_v)], lists_old))
        files = {"opt/x/f": "b"} if new_has_file else {}
        new = self.iso("b", self.tree("b", files, [base, stanza(package, new_v)], lists_new))
        return self.files(old, new)

    def test_a_lost_file_that_the_second_list_still_names_fails(self) -> None:
        lines = self.c1_pair("pkg", "1", "2", in_new_list=True)
        self.assertTrue(any("image - opt/x/f" in ln for ln in self.fails(lines)), lines)

    def test_a_lost_file_of_ours_at_the_same_version_fails(self) -> None:
        lines = self.c1_pair("caramos-ota", "1", "1", in_new_list=True)
        self.assertTrue(any("image - opt/x/f" in ln for ln in self.fails(lines)), lines)

    def test_a_file_of_ours_that_no_package_brings_any_more_fails(self) -> None:
        lines = self.c1_pair("caramos-ota", "1", "2", in_new_list=False)
        self.assertTrue(any("image - opt/x/f" in ln for ln in self.fails(lines)), lines)

    def test_a_lost_file_of_another_package_is_explained_when_no_list_names_it(self) -> None:
        lines = self.c1_pair("pkg", "1", "2", in_new_list=False)
        self.assertEqual(self.fails(lines), [], lines)
        self.assertIn("- 3", lines[-1])

    def test_a_file_that_the_first_list_names_and_the_first_image_lacked_fails(self) -> None:
        lines = self.c1_pair("pkg", "1", "2", in_new_list=True, new_has_file=True, old_has_file=False)
        self.assertTrue(any("image + opt/x/f" in ln for ln in self.fails(lines)), lines)

    def test_a_listed_file_that_the_image_lacks_fails_and_takes_a_row(self) -> None:
        a = self.iso("a", self.tree("a"))
        b = self.iso("b", self.tree("b", {}, [stanza("base", "1"), stanza("newpkg", "1")],
                                    {"base": "/usr/bin/tool\n/etc/plain.conf\n", "newpkg": "/usr/share/np/f\n"}))
        lines = self.files(a, b)
        self.assertTrue(any("image missing usr/share/np/f: listed by newpkg" in ln for ln in lines), lines)
        rows = "cinnamon\timage\tmissing\tusr/share/np/f\tMint's own image lacks it\n"
        self.assertFalse([ln for ln in self.files(a, b, rows) if "usr/share/np/f" in ln])
        # below a link too, wherever that leads
        linked = self.tree("l", {}, [stanza("base", "1"), stanza("newpkg", "1")],
                           {"base": "/usr/bin/tool\n/etc/plain.conf\n", "newpkg": "/usr/share/np/f\n"})
        (linked / "usr/share").mkdir(parents=True, exist_ok=True)
        os.symlink("/nowhere", linked / "usr/share/np")
        self.assertTrue(any("image missing usr/share/np/f" in ln for ln in self.files(a, self.iso("l", linked))))
        # a diverted file is at its new place, and a left-out folder is no fault
        div = self.iso("c", self.tree("c", {"usr/bin/t.real": "x"}, [stanza("base", "1"), stanza("real", "1")],
                                      {"base": "/usr/bin/tool\n", "real": "/usr/bin/t\n/var/log/x\n"},
                                      "/usr/bin/t\n/usr/bin/t.real\ndiverter\n"))
        self.assertEqual([ln for ln in self.files(a, div) if "missing" in ln], [])

    def test_the_folders_that_are_left_out_are_compared_themselves(self) -> None:
        a = self.iso("a", self.tree("a", {"tmp/keep": "x", "var/log/x": "1"}))
        old_tmp = self.tree("b", {})
        (old_tmp / "tmp").mkdir()
        (old_tmp / "tmp").chmod(0o755)
        write(old_tmp, "var/log/x", "")
        shutil.rmtree(old_tmp / "var/log")
        b = self.iso("b", old_tmp)
        text = "\n".join(self.files(a, b))
        self.assertIn("image - var/log", text)
        self.assertNotIn("tmp/keep", text)
        c = self.tree("c", {"tmp/keep": "x"})
        (c / "tmp").chmod(0o1777)
        self.assertTrue(any("image mode tmp: 755 then 1777" in ln for ln in self.files(a, self.iso("c", c))))

    def test_a_package_without_a_state_does_not_explain(self) -> None:
        old = self.iso("a", self.tree("a", {"usr/lib/lib.so": "1"}, [stanza("base", "1"), stanza("lib", "1")],
                                      {"base": "/usr/bin/tool\n", "lib": "/usr/lib/lib.so\n"}))
        stuck = self.tree("b", {"usr/lib/lib.so": "2"},
                          [stanza("base", "1"), stanza("lib", "2", status="install ok triggers-awaited")],
                          {"base": "/usr/bin/tool\n", "lib": "/usr/lib/lib.so\n"})
        lines = self.files(old, self.iso("b", stuck))
        self.assertTrue(any("image content usr/lib/lib.so" in ln for ln in lines), lines)
        for state in ("triggers-awaited", "half-configured", "unpacked"):
            with self.subTest(state):
                lost = self.tree(f"lost-{state}", {},
                                 [stanza("base", "1"), stanza("lib", "2", status=f"install ok {state}")],
                                 {"base": "/usr/bin/tool\n", "lib": "/usr/lib/lib.so\n"})
                lines = self.files(old, self.iso(f"lost-{state}", lost))
                self.assertTrue(any("image - usr/lib/lib.so" in ln for ln in lines), lines)
                self.assertTrue(any("image missing usr/lib/lib.so" in ln for ln in lines), lines)

    def test_a_removed_package_with_files_of_configuration_lists_nothing(self) -> None:
        a = self.iso("a", self.tree("a"))
        gone = [stanza("base", "1"), stanza("lib", "1", status="deinstall ok config-files")]
        b = self.iso("b", self.tree("b", {}, gone, {"base": "/usr/bin/tool\n/etc/plain.conf\n", "lib": "/etc/lib.conf\n"}))
        self.assertEqual(self.files(a, b), [NONE])

    def test_an_image_without_dpkg_state_is_exit_2(self) -> None:
        a = self.iso("a", self.tree("a"))
        root = self.tree("b")
        (root / "var/lib/dpkg/status").unlink()
        b = self.iso("b", root)
        self.assertEqual(run_cli("files", str(a), str(b), "--edition", "xfce", "--expected", str(self.expected()))[0], 2)

    def test_a_hard_link_whose_first_name_is_left_out(self) -> None:
        def make(name: str, text: str) -> Path:
            root = self.tree(name, {"run/one": text})
            os.link(root / "run/one", root / "usr/bin/linked")
            return self.iso(name, root)
        lines = self.files(make("a", "one"), make("b", "two"))
        self.assertTrue(any("image content usr/bin/linked" in ln for ln in lines), lines)

    def test_stderr_of_unsquashfs_cannot_block_it(self) -> None:
        import signal
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        stream = write(self.dir, "stream", "/ D 0 755 0 0\n#\n# START OF DATA - DO NOT MODIFY\n#\n")
        fake = write(bin_dir, "unsquashfs", f"#!/bin/sh\nhead -c 400000 /dev/zero >&2\ncat {stream}\n", 0o755)
        self.assertTrue(fake.exists())
        old = os.environ["PATH"]
        os.environ["PATH"] = f"{bin_dir}:{old}"
        signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(AssertionError("read_image hangs")))
        signal.alarm(20)
        try:
            with self.assertRaises(iso_image.IsoError) as stop:  # it ends, and says that the image has no dpkg
                iso_image.read_image(self.dir / "none.iso", 0)
        finally:
            signal.alarm(0)
            os.environ["PATH"] = old
        self.assertIn("no readable dpkg", str(stop.exception))

    def test_device_numbers_are_compared(self) -> None:
        def records(minor: str) -> dict:
            text = f"null C 0 666 0 0 1 {minor}\\n#\\n# START OF DATA - DO NOT MODIFY\\n#\\n"
            return iso_image.parse_stream(io.BytesIO(text.encode().decode("unicode_escape").encode())).records
        lines = iso_image._compare_records(records("3"), records("8"))
        self.assertEqual([(d[1], d[2]) for d in lines], [("content", "null")])

    def test_links_and_folders_of_the_medium(self) -> None:
        a = self.iso("a", self.tree("a"), links={"dists-stable": "buster"}, medium={"pool/main/f": "x"})
        b = self.iso("b", self.tree("b"), medium={"pool/main/f": "x"})
        text = "\n".join(self.files(a, b))
        self.assertIn("medium - dists-stable", text)
        c = self.iso("c", self.tree("c"), links={"dists-stable": "bookworm"}, medium={"pool/main/f": "x"})
        self.assertIn("medium content dists-stable", "\n".join(self.files(a, c)))
        d = self.iso("d", self.tree("d"), medium={"pool/main/f": "x", "empty/placeholder": "x"})
        e = self.tree("e")
        stage_dir = self.iso("e", e, medium={"pool/main/f": "x"})
        self.assertIn("medium + empty", "\n".join(self.files(stage_dir, d)))

    def test_an_apostrophe_in_a_name_of_the_medium(self) -> None:
        a = self.iso("a", self.tree("a"), medium={"it's here": "1"})
        b = self.iso("b", self.tree("b"), medium={"it's here": "2"})
        self.assertIn("medium content it's here", "\n".join(self.files(a, b)))

    def test_the_last_line_counts_the_kinds_and_the_paths_can_be_shown(self) -> None:
        old = self.iso("a", self.tree("a", {"usr/lib/lib.so": "1"}, [stanza("base", "1"), stanza("lib", "1")],
                                      {"base": "/usr/bin/tool\n", "lib": "/usr/lib/lib.so\n"}))
        new = self.iso("b", self.tree("b", {"usr/lib/lib.so": "2"}, [stanza("base", "1"), stanza("lib", "2")],
                                      {"base": "/usr/bin/tool\n", "lib": "/usr/lib/lib.so\n"}))
        lines = iso_image.file_changes(old, new, "cinnamon", self.expected(), show_explained=True)
        self.assertEqual(lines[0], "explained content usr/lib/lib.so lib")
        self.assertEqual(lines[-1], ONE)
        code, out = run_cli("files", str(old), str(new), "--edition", "cinnamon", "--expected", str(self.expected()),
                            "--show-explained")
        self.assertEqual((code, out.splitlines()[0]), (0, "explained content usr/lib/lib.so lib"))

    def test_an_empty_generated_file_is_a_difference(self) -> None:
        a = self.iso("a", self.tree("a", {"etc/ld.so.cache": "1"}))
        b = self.iso("b", self.tree("b", {"etc/ld.so.cache": ""}))
        self.assertTrue(any("image content etc/ld.so.cache" in ln for ln in self.files(a, b)))

    # ---- the parts of a USB stick -------------------------------------------------------------------------

    def stick(self, name: str, mbr: bytes | None = b"\x11" * 446, efi: bytes | None = b"\x22" * 4096) -> Path:
        args = []
        if mbr is not None:
            write(self.dir, f"{name}.mbr", mbr)
            args += ["-G", str(self.dir / f"{name}.mbr"), "-partition_offset", "16"]
        if efi is not None:
            write(self.dir, f"{name}.efi", efi)
            args += ["-append_partition", "2", "0xef", str(self.dir / f"{name}.efi")]
        return self.iso(name, self.tree(name), args=args)

    def test_the_system_area_and_the_efi_partition_are_compared(self) -> None:
        full = self.stick("full")
        same = self.stick("same")
        self.assertEqual(self.files(full, same), [NONE])
        for name, kwargs, fragment in (("nombr", {"mbr": None, "efi": None}, "medium - mbr-code"),
                                       ("noefi", {"efi": None}, "medium - efi-partition"),
                                       ("zero", {"mbr": b"\0" * 446, "efi": b"\0" * 4096}, "medium content efi-partition"),
                                       ("zmbr", {"mbr": b"\0" * 446}, "medium content mbr-code")):
            with self.subTest(name):
                text = "\n".join(self.files(full, self.stick(name, **kwargs)))
                self.assertIn(fragment, text)
        lines = self.files(full, self.stick("nombr2", None, None))
        self.assertTrue(any("medium content system-area: 'System area summary: MBR" in ln for ln in lines), lines)
        self.assertTrue(any("efi-partition" in ln for ln in self.files(full, self.stick("efi2", efi=b"\x33" * 4096))))
        rows = "".join(f"cinnamon\tmedium\t{kind}\t{path}\tthe test\n" for kind, path in (
            ("-", "mbr-code"), ("-", "efi-partition"), ("content", "system-area")))
        self.assertEqual(self.files(full, self.stick("nombr3", None, None), rows), [NONE])

    def test_the_size_of_the_iso_does_not_change_the_system_area(self) -> None:
        """xorriso's `cyl-align-*` and its options follow from the size alone: a row for them would hide a lost MBR."""
        real = iso_image._run

        def xorriso(summary: str, options: str) -> list[str]:
            def run(command: list[str]) -> str:
                if "-report_system_area" not in command:
                    return real(command)
                return (f"System area options: {options}\nSystem area summary: {summary}\n"
                        "MBR partition      :   1   0x80  0x00            0           64\n")
            with mock.patch.object(iso_image, "_run", run):
                return iso_image.Medium(self.dir / "full.iso").system_area

        self.stick("full")
        grown = xorriso("MBR isohybrid cyl-align-on", "0x00000102")
        self.assertEqual(grown, xorriso("MBR isohybrid cyl-align-off", "0x00000202"))
        self.assertNotEqual(grown, xorriso("MBR cyl-align-on", "0x00000102"))


class Misc(unittest.TestCase):
    def test_help_and_bad_arguments(self) -> None:
        self.assertEqual(run_cli("--help")[0], 0)
        self.assertEqual(run_cli("manifest")[0], 2)
        self.assertEqual(run_cli("nothing")[0], 2)


if __name__ == "__main__":
    unittest.main()
