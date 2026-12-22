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
        stanza(f"caramos-desktop-{edition}", Depends="caramos-settings-common"),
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
    ]
    if edition == "xfce":
        stanzas += [
            stanza("xfdesktop4", "4.18.1-1build3+caramos1"),
            stanza("xfdesktop4-data", "4.18.1-1build3+caramos1"),
            stanza("xfce4-caramos-plugin", iso_image.plugin_version()),
            stanza("xfce4-docklike-plugin"),
        ]
    write_status(root, stanzas)
    write(root, "var/lib/caramos-ota/migrations.json", '{"schema": 1, "seeded": {"by": "caramos-settings-common"}}')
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
        plugin = iso_image.plugin_version()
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

    def test_left_over_build_source_fails(self) -> None:
        root = good_root(self.dir)
        write(root, "etc/apt/sources.list.d/build.list", "deb [trusted=yes] file:///caramos-local ./\n")
        write(root, "etc/caramos-customized", "")
        write(root, "etc/foo.conf.dpkg-new", "")
        lines = only(check(root), "paths")
        self.assertEqual(len(lines), 3, lines)
        self.assertTrue(any("caramos-local" in line for line in lines))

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
        self.assertEqual(len(only(check(root), "names")), 1)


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
        # the files of ROOT changed after the size above was taken: take it again
        total = sum(os.lstat(p).st_blocks * 512 for p in [root, *root.rglob("*")])
        write(medium, "casper/filesystem.size", str(total))
        write(medium, "md5sum.txt", "".join(
            f"0  ./casper/{n}\n" for n in ("filesystem.squashfs", "filesystem.manifest", "filesystem.size",
                                          "filesystem.manifest-remove", "initrd.lz")))
        return medium, root

    def test_a_good_medium_passes(self) -> None:
        medium, root = self.medium()
        self.assertEqual(iso_image.check_medium(medium, root, "cinnamon"), [])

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

    def test_size_within_one_percent(self) -> None:
        medium, root = self.medium()
        total = int((medium / "casper/filesystem.size").read_text())
        (medium / "casper/filesystem.size").write_text(str(total + total // 200))
        self.assertEqual(iso_image.check_medium(medium, root, "cinnamon"), [])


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
            self.assertIn(kind, ("+", "-", "type", "mode", "owner", "link", "content"))
            for each in (("cinnamon", "xfce") if edition == "both" else (edition,)):
                key = (each, area, kind, path)
                self.assertNotIn(key, seen, f"{key} is in expected-files.tsv twice")
                seen.add(key)


# ------------------------------------------------------------------------------------------ whole ISOs


class IsoTests(Tmp):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools("mksquashfs", "unsquashfs", "xorriso")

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
            uid: int = 0) -> Path:
        stage = self.dir / f"stage-{name}"
        (stage / "casper").mkdir(parents=True)
        subprocess.run(["mksquashfs", str(root), str(stage / "casper/filesystem.squashfs"), "-noappend", "-quiet",
                        "-comp", "gzip", "-force-uid", str(uid), "-force-gid", str(uid)], check=True, capture_output=True)
        write(stage, "casper/filesystem.manifest", "x\t1\n")
        write(stage, "md5sum.txt", "same\n")
        write(stage, "boot/grub/grub.cfg", "set timeout=5\n")
        for rel, content in (medium or {}).items():
            write(stage, rel, content)
        out = self.dir / f"{name}.iso"
        subprocess.run(["xorriso", "-as", "mkisofs", "-quiet", "-V", label, "-o", str(out), str(stage)], check=True,
                       capture_output=True)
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
        self.assertEqual(self.files(a, b), ["explained by dpkg: 0 paths"])
        self.assertEqual(run_cli("files", str(a), str(b), "--edition", "cinnamon", "--expected", str(self.expected()))[0], 0)

    def test_extra_file_is_named(self) -> None:
        a, b = self.pair(tree={"files": {"opt/extra/leak.txt": "leak"}})
        lines = self.files(a, b)
        self.assertTrue(any("image + opt/extra/leak.txt" in line for line in lines), lines)
        self.assertTrue(any("image + opt/extra:" in line for line in lines), "the folder is a new path too")
        rows = "cinnamon\timage\t+\topt/**\tthe test adds it\n"
        self.assertEqual(self.files(a, b, rows), ["explained by dpkg: 0 paths"])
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
        self.assertEqual(lines, ["explained by dpkg: 5 paths"], lines)  # lib.so content, lib2.so, new, new/f ... see below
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
        self.assertEqual(self.files(old, new), ["explained by dpkg: 1 paths"])

    def test_a_diverted_path(self) -> None:
        # /usr/bin/tool is diverted by `diverter` to /usr/bin/tool.real: the file `real` lists for /usr/bin/tool lives
        # at the new place; `diverter`'s own file stays at the old one
        diversions = "/usr/bin/tool\n/usr/bin/tool.real\ndiverter\n"
        pkgs = [stanza("base", "1"), stanza("real", "1")]
        lists = {"base": "/usr/bin/other\n", "real": "/usr/bin/tool\n"}
        old = self.iso("a", self.tree("a", {"usr/bin/tool.real": "1"}, pkgs, lists, diversions))
        pkgs_b = [stanza("base", "1"), stanza("real", "2")]
        new = self.iso("b", self.tree("b", {"usr/bin/tool.real": "2"}, pkgs_b, lists, diversions))
        self.assertEqual(self.files(old, new), ["explained by dpkg: 1 paths"])
        # without the diversion the same difference is nobody's
        old = self.iso("c", self.tree("c", {"usr/bin/tool.real": "1"}, pkgs, lists, ""))
        new = self.iso("d", self.tree("d", {"usr/bin/tool.real": "2"}, pkgs_b, lists, ""))
        self.assertTrue(any("image content usr/bin/tool.real" in ln for ln in self.files(old, new)))

    def test_merged_usr_paths(self) -> None:
        pkgs = [stanza("base", "1"), stanza("sh", "1")]
        lists = {"base": "/usr/bin/tool\n", "sh": "/bin/ls\n"}
        old = self.iso("a", self.tree("a", {"usr/bin/ls": "1"}, pkgs, lists))
        new = self.iso("b", self.tree("b", {"usr/bin/ls": "2"}, [stanza("base", "1"), stanza("sh", "2")], lists))
        self.assertEqual(self.files(old, new), ["explained by dpkg: 1 paths"])

    def test_scratch_and_generated_files(self) -> None:
        a = self.iso("a", self.tree("a", {"var/log/x": "1", "usr/lib/p/__pycache__/m.pyc": "1", "etc/ld.so.cache": "1",
                                          "usr/share/icons/t/icon-theme.cache": "1"}))
        b = self.iso("b", self.tree("b", {"var/log/x": "2", "usr/lib/p/__pycache__/m.pyc": "2", "etc/ld.so.cache": "2",
                                          "usr/share/icons/t/icon-theme.cache": "2"}))
        self.assertEqual(self.files(a, b), ["explained by dpkg: 0 paths"])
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


class Misc(unittest.TestCase):
    def test_help_and_bad_arguments(self) -> None:
        self.assertEqual(run_cli("--help")[0], 0)
        self.assertEqual(run_cli("manifest")[0], 2)
        self.assertEqual(run_cli("nothing")[0], 2)


if __name__ == "__main__":
    unittest.main()
