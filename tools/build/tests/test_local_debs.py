"""scripts/local_debs.sh: the .deb files of an ISO, and the same build with sudo, in Docker and in the workflow.

build_local_debs runs in bash, from a small repository that has the real scripts and the real tools of tools/build.
Its packages/ are stubs, and so is dpkg-buildpackage: it makes one tiny .deb for each package of debian/control and
writes down what it was asked to build. No root, no network, no Docker.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from .support import require_tools

REPO = Path(__file__).resolve().parents[3]
DESKTOP = ("caramos-desktop-cinnamon", "caramos-desktop-xfce", "caramos-settings-common", "caramos-settings-cinnamon",
           "caramos-settings-xfce", "caramos-branding")
# What a person may set for a build. Every way into build.sh passes these on, and nothing else.
VARIABLES = {"MINT_VERSION", "MINT_EDITION", "CARAMOS_TEST_N", "CARAMOS_ARTWORK_DEB", "CARAMOS_NOCHECK", "CARAMOS_ISO_ANY",
             "CARAMOS_NO_PPA", "CARAMOS_BUILD_PPA"}
# To build the packages, and to run their tests.
BUILD_TOOLS = {"build-essential", "debhelper", "dpkg-dev", "fakeroot", "gettext", "patch", "strace", "python3-gi",
               "python3-pil", "python3-yaml"}

DPKG_BUILDPACKAGE = r"""#!/bin/bash
set -e
source=$(sed -n 's/^Source: //p' debian/control)
version=$(sed -n '1s/.*(\(.*\)).*/\1/p' debian/changelog)
echo "$source $version [${DEB_BUILD_OPTIONS-}] $*" >> "$CALLS"
if [ "$source" = "${BROKEN-}" ]; then echo "the build of $source fails" >&2; exit 2; fi
for package in $(sed -n 's/^Package: //p' debian/control); do
  root="debian/$package"
  mkdir -p "$root/DEBIAN"
  if [ -d files ]; then cp -a files/. "$root/"; fi
  printf '%s: %s\n' Package "$package" Version "$version" Architecture all \
    Maintainer 'A test <test@example.invalid>' Description 'a test' > "$root/DEBIAN/control"
  dpkg-deb --root-owner-group -Znone -b "$root" .. > /dev/null
done
"""

TESTKIT = r"""#!/bin/bash
set -e
cd "$(dirname "$0")/.."
dpkg-buildpackage -us -uc -b
mkdir -p dist-testkit
cp ../caramos-ota_*.deb dist-testkit/
"""

# In place of cp, mkdir, rm and dpkg-parsechangelog: the call that matches $FAIL fails, as on a full disk; the others are the real
# tool's.
MAY_FAIL = r"""#!/bin/bash
tool=${0##*/}
if [[ "$tool $*" == ${FAIL-} ]]; then echo "$tool: made to fail" >&2; exit 1; fi
PATH=${PATH#*:} exec "$tool" "$@"
"""

# Like the real one, it builds in its own folder and leaves its output there and beside it.
APP_CENTER_MAKEFILE = """build:
\tmkdir -p usr/share/locale dist
\tdpkg-buildpackage -us -uc -b
\tcp ../caramos-app-center_*.deb dist/
"""


class LocalDebsTests(unittest.TestCase):
    # At the start of a line, after the colour codes: not quoted in the error of a later command.
    ERROR = r"(?m)^\S*\[ERROR \].*"

    def setUp(self) -> None:
        require_tools("dpkg-deb", "dpkg-scanpackages", "dpkg-parsechangelog", "make")
        temporary = tempfile.TemporaryDirectory(prefix="caramos-local-debs-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        self.repo = self.folder / "the repo"  # a clone may lie in a folder with a space
        self.packages = self.repo / "packages"
        self.out = self.folder / "out"
        self.calls_file = self.folder / "calls"
        for name in ("elsewhere", "tmp", "bin"):
            (self.folder / name).mkdir()
        for name in ("config.sh", "utils.sh", "ota_bootstrap.sh", "local_debs.sh"):
            self.copy(f"scripts/{name}")
        for name in ("stamp_test_build.py", "local_repo.py"):
            self.copy(f"tools/build/{name}")
        self.script(self.folder / "bin/dpkg-buildpackage", DPKG_BUILDPACKAGE)
        for name in ("cp", "mkdir", "rm", "dpkg-parsechangelog"):
            self.script(self.folder / "bin" / name, MAY_FAIL)

        self.package("caramos-ota", "1.6.0-0caramos1")
        self.script(self.packages / "caramos-ota/tools/caramos-ota-testkit.sh", TESTKIT)
        # The list of the PPA's packages and the tool that raises it in the stamped copy.
        for name in ("tools/ppa-packages.py", "usr/lib/python3/dist-packages/caramos_ota/release_packages.py",
                     "usr/lib/python3/dist-packages/caramos_ota/series.py",
                     "usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"):
            self.copy(f"packages/caramos-ota/{name}")
        self.package("caramos-desktop", "1.7.0-0caramos1", *DESKTOP)
        self.package("caramos-app-center", "1.5.0")
        self.write("caramos-app-center/Makefile", APP_CENTER_MAKEFILE)
        self.package("caramos-artwork", "0.1")
        self.write("caramos-artwork/debian/content-history", "0.1 abc\n")
        self.write("caramos-artwork/files/usr/share/icon.svg", "<svg/>\n")
        (self.packages / "caramos-artwork/files/usr/share/link.svg").symlink_to("icon.svg")
        self.write("caramos-artwork/vendor/tela.tar.xz", "a tarball\n")
        self.write("caramos-artwork/vendor/SOURCES.tsv", "tela\n")
        self.package("xfce4-caramos-plugin", "2.21.0", distribution="UNRELEASED")
        self.package("caramos-gtk-trim", "1.0.0", distribution="UNRELEASED")
        self.package("xfce4-docklike-plugin", "0.4.2-0caramos2")
        self.package("xfdesktop4", "4.18.1-1build3+caramos1", "xfdesktop4", "xfdesktop4-data")
        self.package("xfce4-panel", "4.18.4-1ubuntu0.1+caramos1", "xfce4-panel", "libxfce4panel-2.0-4")

    # --- The small repository ---

    def copy(self, relative: str) -> None:
        target = self.repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / relative, target)

    def write(self, relative: str, text: str) -> Path:
        path = self.packages / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    @staticmethod
    def script(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def package(self, source: str, version: str, *binaries: str, distribution: str = "noble") -> None:
        self.write(f"{source}/debian/changelog", textwrap.dedent(f"""\
            {source} ({version}) {distribution}; urgency=medium

              * A test.

             -- A test <test@example.invalid>  Tue, 22 Dec 2026 13:00:00 +0700
            """))
        self.write(f"{source}/debian/control",
                   f"Source: {source}\n" + "".join(f"\nPackage: {name}\n" for name in binaries or (source,)))

    def deb(self, folder: Path, package: str, version: str) -> Path:
        with tempfile.TemporaryDirectory(dir=self.folder) as name:
            root = Path(name)
            (root / "DEBIAN").mkdir()
            (root / "DEBIAN/control").write_text(
                f"Package: {package}\nVersion: {version}\nArchitecture: all\n"
                "Maintainer: A test <test@example.invalid>\nDescription: a test\n", encoding="utf-8")
            root.chmod(0o755)
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{package}_{version}_all.deb"
            subprocess.run(["dpkg-deb", "--root-owner-group", "-Znone", "-b", str(root), str(path)], check=True,
                           stdout=subprocess.DEVNULL)
        return path

    @staticmethod
    def cut_off(deb: Path) -> None:
        """The end is lost, as after a power cut; name and version can still be read."""
        os.truncate(deb, deb.stat().st_size - 2048)
        subprocess.run(["dpkg-deb", "-f", str(deb), "Version"], check=True, stdout=subprocess.DEVNULL)

    def xfce_debs(self) -> None:
        for folder, package, version in (("xfce4-caramos-plugin", "xfce4-caramos-plugin", "2.21.0"),
                                         ("caramos-gtk-trim", "caramos-gtk-trim", "1.0.0"),
                                         ("xfce4-docklike-plugin", "xfce4-docklike-plugin", "0.4.2-0caramos2"),
                                         ("xfdesktop4", "xfdesktop4", "4.18.1-1build3+caramos1"),
                                         ("xfdesktop4", "xfdesktop4-data", "4.18.1-1build3+caramos1"),
                                         ("xfce4-panel", "xfce4-panel", "4.18.4-1ubuntu0.1+caramos1"),
                                         ("xfce4-panel", "libxfce4panel-2.0-4", "4.18.4-1ubuntu0.1+caramos1")):
            self.deb(self.packages / folder / "build", package, version)

    # --- Calls ---

    def bash(self, script: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        """SCRIPT in a folder outside the repository, with the scripts sourced as Docker and the workflow do it: no
        SCRIPT_DIR and no `set -e`. stderr goes into stdout."""
        head = "\n".join([*(f'. "$REPO/scripts/{name}"' for name in ("config.sh", "utils.sh", "ota_bootstrap.sh",
                                                                    "local_debs.sh")), "HAS_GUM=false", ""])
        return subprocess.run(["bash", "-c", head + script, "bash", *args], cwd=self.folder / "elsewhere", text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, check=False,
                              env={"PATH": f"{self.folder / 'bin'}:{os.environ['PATH']}", "LC_ALL": "C.UTF-8",
                                   "TMPDIR": str(self.folder / "tmp"), "HOME": str(self.folder / "elsewhere"),
                                   "REPO": str(self.repo), "CALLS": str(self.calls_file), **env})

    def build(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        """`build_local_debs ARGS`, by default for Cinnamon, into a new folder."""
        shutil.rmtree(self.out, ignore_errors=True)
        self.calls_file.write_text("", encoding="utf-8")
        result = self.bash('build_local_debs "$@"', *(args or ("cinnamon", str(self.out))), **env)
        self.assertEqual(list((self.folder / "tmp").iterdir()), [], "a temporary folder stays behind")
        return result

    def built(self, *args: str, **env: str) -> list[str]:
        """The same, which must go well: the names of the .deb files in the repository."""
        result = self.build(*args, **env)
        self.assertEqual(result.returncode, 0, result.stdout)
        return sorted(path.name for path in self.out.glob("*.deb"))

    def refused(self, *args: str, **env: str) -> str:
        """The same, which must stop, before any build and without a repository: what it says."""
        result = self.build(*args, **env)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.calls(), [], result.stdout)
        self.assertFalse(self.out.exists())
        self.assertRegex(result.stdout, self.ERROR)
        return result.stdout

    def calls(self) -> list[str]:
        return self.calls_file.read_text(encoding="utf-8").splitlines()

    def sources_built(self) -> list[str]:
        return sorted(call.split()[0] for call in self.calls())

    def tree(self) -> dict[str, tuple[int, str]]:
        """Every path below packages/, less the dist folders: its mode, and its content or link target."""
        found = {}
        for folder, folders, files in os.walk(self.packages):
            folders[:] = [name for name in folders if not name.startswith("dist")]
            for name in (*folders, *files):
                path = Path(folder, name)
                content = (os.readlink(path) if path.is_symlink() else
                           "" if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest())
                found[str(path.relative_to(self.packages))] = (path.lstat().st_mode, content)
        return found

    # --- What is in the repository ---

    COMMON = sorted(["caramos-ota_1.7.0~test0-0caramos1_all.deb", "caramos-app-center_1.5.0_all.deb",
                     "caramos-artwork_0.1_all.deb", *(f"{name}_1.7.0~test0-0caramos1_all.deb" for name in DESKTOP)])
    XFCE = ["xfce4-caramos-plugin_2.21.0_all.deb", "caramos-gtk-trim_1.0.0_all.deb",
            "xfce4-docklike-plugin_0.4.2-0caramos2_all.deb", "xfdesktop4_4.18.1-1build3+caramos1_all.deb",
            "xfdesktop4-data_4.18.1-1build3+caramos1_all.deb", "xfce4-panel_4.18.4-1ubuntu0.1+caramos1_all.deb",
            "libxfce4panel-2.0-4_4.18.4-1ubuntu0.1+caramos1_all.deb"]

    def test_repository_holds_the_edition(self) -> None:
        self.xfce_debs()
        for edition, expected in (("cinnamon", self.COMMON), ("xfce", sorted(self.COMMON + self.XFCE))):
            with self.subTest(edition=edition):
                self.assertEqual(self.built(edition, str(self.out)), expected)
                index = (self.out / "Packages").read_text(encoding="utf-8")
                self.assertEqual(sorted(re.findall(r"^Filename: \./(\S+)$", index, re.MULTILINE)), expected)
                self.assertIn("Origin: CaramOS-local\n", (self.out / "Release").read_text(encoding="utf-8"))

    def test_test_number_goes_into_both_sources(self) -> None:
        names = self.built(CARAMOS_TEST_N="12")
        self.assertEqual(len([name for name in names if name.endswith("_1.7.0~test12-0caramos1_all.deb")]),
                         1 + len(DESKTOP), names)

    def test_released_packages_are_not_stamped(self) -> None:
        self.package("caramos-ota", "1.7.0-0caramos1")
        names = self.built()
        self.assertEqual(len([name for name in names if name.endswith("_1.7.0-0caramos1_all.deb")]),
                         1 + len(DESKTOP), names)

    def test_out_is_relative_to_the_caller(self) -> None:
        # Task 8 calls it with build/debs. Every package is built in a folder of its own.
        (self.folder / "elsewhere/here").mkdir()
        self.built("cinnamon", "here")
        self.assertEqual(len(list((self.folder / "elsewhere/here").glob("*.deb"))), len(self.COMMON))

    def test_finds_its_own_root(self) -> None:
        result = self.bash('echo "$SCRIPT_DIR"')
        self.assertEqual(result.stdout, f"{self.repo}\n")
        result = self.bash('echo "$SCRIPT_DIR"', SCRIPT_DIR="/from build.sh")
        self.assertEqual(result.stdout, "/from build.sh\n")

    def test_arguments_are_checked_first(self) -> None:
        self.assertIn("mate", self.refused("mate", str(self.out)))
        self.assertIn("thiếu thư mục", self.refused("cinnamon"))
        self.assertIn("thiếu thư mục", self.refused("cinnamon", ""))
        self.assertIn("--without-appcenter", self.refused("cinnamon", str(self.out), "--without-appcenter"))
        used = self.folder / "used"
        used.mkdir()
        (used / "old.deb").write_text("an old package", encoding="utf-8")
        for path in (used, used / "old.deb"):
            with self.subTest(out=path.name):
                self.assertIn(str(path), self.refused("cinnamon", str(path)))
        self.assertEqual((used / "old.deb").read_text(encoding="utf-8"), "an old package")

    def test_working_tree_stays_clean(self) -> None:
        self.xfce_debs()
        before = self.tree()
        self.built("xfce", str(self.out))
        self.assertEqual(self.tree(), before)

    def test_nocheck_reaches_every_build(self) -> None:
        # caramos-desktop never runs its tests here: the pull request checks do.
        self.built()
        options = {call.split()[0]: re.search(r"\[(.*)\]", call)[1] for call in self.calls()}
        self.assertEqual(options, {"caramos-ota": "", "caramos-app-center": "", "caramos-artwork": "",
                                   "caramos-desktop": "nocheck"})
        for env, expected in (({}, {"nocheck"}), ({"DEB_BUILD_OPTIONS": "parallel=2"}, {"nocheck", "parallel=2"})):
            shutil.rmtree(self.packages / "caramos-artwork/dist")
            self.built(CARAMOS_NOCHECK="1", **env)
            options = {call.split()[0]: set(re.search(r"\[(.*)\]", call)[1].split()) for call in self.calls()}
            self.assertEqual(options, dict.fromkeys(options, expected))
            self.assertEqual(set(options), {"caramos-ota", "caramos-app-center", "caramos-artwork", "caramos-desktop"})

    def test_failed_build_stops(self) -> None:
        for source in ("caramos-ota", "caramos-desktop", "caramos-app-center", "caramos-artwork"):
            # In a condition bash forgets `set -e`, also inside the function.
            for script in ('set -e; build_local_debs "$@"', 'if build_local_debs "$@"; then exit 0; else exit 3; fi'):
                with self.subTest(source=source, script=script):
                    shutil.rmtree(self.out, ignore_errors=True)
                    result = self.bash(script, "cinnamon", str(self.out), BROKEN=source)
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertFalse(self.out.exists(), result.stdout)
                    self.assertRegex(result.stdout, f"{self.ERROR}{source}.* thất bại")
                    self.assertEqual(list((self.folder / "tmp").iterdir()), [])
        self.assertFalse((self.packages / "caramos-artwork/dist/inputs.sha256").exists())

    def test_every_failed_step_stops(self) -> None:
        # Without its own `|| return` such a step would leave a package out of the repository without a word.
        self.xfce_debs()
        artwork = self.packages / "caramos-artwork/dist/inputs.sha256"
        given = self.deb(self.folder / "given", "caramos-artwork", "0.1")

        def stops(call: str, edition: str = "cinnamon", **env: str) -> None:
            with self.subTest(call=call):
                result = self.build(edition, str(self.out), FAIL=call, **env)
                self.assertIn("made to fail", result.stdout)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertFalse(self.out.exists())

        stops("cp */given/*", CARAMOS_ARTWORK_DEB=str(given))
        for call in ("dpkg-parsechangelog *xfce4-docklike-plugin/* Version",
                     "dpkg-parsechangelog *xfce4-docklike-plugin/* Distribution", "cp *xfce4-docklike-plugin_*/debs/"):
            stops(call, edition="xfce")
        for call in ("mkdir -p */caramos-ota/dist-testkit", "rm -f */caramos-ota/dist-testkit/*",
                     "cp -f *caramos-ota_* */caramos-ota/dist-testkit/",
                     "cp */dist-testkit/caramos-ota_*/debs/", "dpkg-parsechangelog */desktop/packages/*",
                     "cp */caramos-branding_*/debs/", "cp -a */caramos-app-center */packages/",
                     "cp */dist/caramos-app-center_*/debs/", "cp -a */caramos-artwork/debian *",
                     "cp -a */vendor/tela.tar.xz *", "cp */caramos-artwork_*/debs/", "cp */caramos-artwork_*/dist/"):
            stops(call)
            self.assertFalse(artwork.exists())
        self.built()
        self.assertTrue(artwork.exists())
        stops("cp */dist/caramos-artwork_*/debs/")
        self.script(self.folder / "bin/dpkg-scanpackages", "#!/bin/sh\nexit 1\n")
        result = self.build()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertRegex(result.stdout, self.ERROR + re.escape(str(self.out)))
        self.assertFalse(self.out.exists())  # with .deb files and no Packages it would stop the next build

    # --- caramos-ota ---

    def test_ota_deb_of_an_earlier_build_is_not_taken(self) -> None:
        # `sudo make build` left dist-testkit/ to root: a build without root could not replace the .deb, and took it.
        if os.getuid() == 0:
            self.skipTest("root may write into every folder")
        self.write("caramos-ota/files/usr/share/marker", "old\n")
        self.built()
        self.write("caramos-ota/files/usr/share/marker", "new\n")
        dist = self.packages / "caramos-ota/dist-testkit"
        dist.chmod(0o555)
        self.addCleanup(dist.chmod, 0o755)
        result = self.build()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertRegex(result.stdout, self.ERROR + re.escape(str(dist)))
        self.assertFalse(self.out.exists())
        dist.chmod(0o755)
        self.built()
        marker = subprocess.run(["dpkg-deb", "--fsys-tarfile",
                                 str(self.out / "caramos-ota_1.7.0~test0-0caramos1_all.deb")],
                                check=True, stdout=subprocess.PIPE).stdout
        self.assertIn(b"new\n", marker)
        self.assertNotIn(b"old\n", marker)

    def test_root_gives_the_kept_debs_back(self) -> None:
        # Stand-ins: the build believes that it is root, and chown writes down what it is asked.
        self.script(self.folder / "bin/id", "#!/bin/sh\necho 0\n")
        self.script(self.folder / "bin/chown", '#!/bin/sh\nfor a; do echo "$a"; done >> "$REPO/../chowned"\n')
        self.built()
        ota = self.packages / "caramos-ota"
        artwork = self.packages / "caramos-artwork"
        self.assertEqual((self.folder / "chowned").read_text(encoding="utf-8").splitlines(), [
            f"--reference={ota}", f"{ota}/dist-testkit", f"{ota}/dist-testkit/caramos-ota_1.7.0~test0-0caramos1_all.deb",
            "-R", f"--reference={artwork}", f"{artwork}/dist"])

    def test_missing_binary_of_caramos_desktop_stops(self) -> None:
        # A package that the build did not make must not be found out by apt, or not at all, an hour later.
        stub = (self.folder / "bin/dpkg-buildpackage")
        stub.write_text(DPKG_BUILDPACKAGE.replace('  root="debian/$package"',
                                                  '  [ "$package" != caramos-branding ] || continue\n'
                                                  '  root="debian/$package"'), encoding="utf-8")
        result = self.build()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertRegex(result.stdout, self.ERROR + "caramos-branding")
        self.assertFalse(self.out.exists())

    # --- The App Center ---

    def test_app_center_left_out_only_when_asked(self) -> None:
        without = [name for name in self.COMMON if not name.startswith("caramos-app-center_")]
        self.assertEqual(self.built("cinnamon", str(self.out), "--without-app-center"), without)
        self.assertNotIn("caramos-app-center", self.sources_built())
        # A clone without its submodules has an empty folder there.
        shutil.rmtree(self.packages / "caramos-app-center")
        (self.packages / "caramos-app-center").mkdir()
        self.assertIn("git submodule update --init packages/caramos-app-center", self.refused())
        self.assertEqual(self.built("cinnamon", str(self.out), "--without-app-center"), without)

    # --- The Xfce packages ---

    def test_unreleased_package_without_deb_stops(self) -> None:
        for name, version in (("xfce4-caramos-plugin", "2.21.0"), ("caramos-gtk-trim", "1.0.0")):
            with self.subTest(package=name):
                self.assertIn(f"make -C packages/{name} deb", self.refused("xfce", str(self.out)))
                self.deb(self.packages / name / "build", name, "0.9")
                self.assertIn(f"make -C packages/{name} deb", self.refused("xfce", str(self.out)))
                self.assertEqual(self.built(), self.COMMON)  # Cinnamon does not need it
                self.deb(self.packages / name / "build", name, version)
        self.assertEqual(self.built("xfce", str(self.out)), sorted([*self.COMMON, *self.XFCE[:2]]))

    def test_the_xfce_debs_of_mint_27_are_other_ones(self) -> None:
        require_tools("make")
        self.xfce_debs()  # noble's
        mint_27 = {"MINT_VERSION": "27"}
        for name in ("xfce4-caramos-plugin", "caramos-gtk-trim", "xfce4-docklike-plugin", "xfdesktop4"):
            self.write(f"{name}/Makefile", "include ../series.mk\n"
                                           f"print-version:\n\t@echo '{name} 9.0+26.04.1'\n")
        self.write("series.mk", "")
        self.write("xfce4-panel/Makefile", "include ../series.mk\n"
                                           "print-version:\n\t@echo 'xfce4-panel 4.20.7-1caramos1'\n")
        # packages/ubuntu-source.mk puts its .deb files one folder deeper.
        self.deb(self.packages / "xfce4-panel/build/resolute/debs", "xfce4-panel", "4.20.7-1caramos1")
        self.mint_27_alone("xfce4-settings", "UNRELEASED")
        self.mint_27_alone("xfce4-taskmanager", "resolute")  # released: the PPA has it
        self.assertIn("make -C packages/xfce4-caramos-plugin deb SERIES=resolute",
                      self.refused("xfce", str(self.out), **mint_27))
        for name in ("xfce4-caramos-plugin", "caramos-gtk-trim"):
            self.deb(self.packages / name / "build/resolute", name, "9.0+26.04.1")
        self.assertIn("make -C packages/xfce4-settings deb SERIES=resolute",
                      self.refused("xfce", str(self.out), **mint_27))
        self.deb(self.packages / "xfce4-settings/build/resolute", "xfce4-settings", "4.20.1-1ubuntu2+caramos1")
        self.deb(self.packages / "xfce4-settings/build/resolute", "xfce4-helpers", "4.20.1-1ubuntu2+caramos1")
        names = [name.partition("_")[0] for name in self.built("xfce", str(self.out), **mint_27)]
        self.assertLessEqual({"caramos-gtk-trim", "xfce4-panel"}, set(names))
        self.assertNotIn("xfdesktop4", names)  # released: the PPA has it
        self.assertLessEqual({"xfce4-settings", "xfce4-helpers"}, set(names))
        versions = [name for name in self.built("xfce", str(self.out), **mint_27) if name.startswith("caramos-settings-common")]
        self.assertEqual(versions, ["caramos-settings-common_1.7.0~test0-0caramos1+26.04.1_all.deb"])

    def mint_27_alone(self, name: str, distribution: str) -> None:
        self.write(f"{name}/Makefile", "SERIES_DEFAULT := resolute\ninclude ../series.mk\n"
                                       f"print-version:\n\t@echo '{name} 4.20.1-1ubuntu2+caramos1'\n")
        self.write(f"{name}/debian/changelog",
                   f"{name} (4.20.1-1ubuntu2+caramos1) {distribution}; urgency=medium\n\n  * x\n\n"
                   " -- T <t@example.invalid>  Fri, 25 Dec 2026 01:00:00 +0700\n")
        self.write(f"{name}/debian/control", f"Source: {name}\n\nPackage: {name}\nArchitecture: any\n\n"
                                             "Package: xfce4-helpers\nArchitecture: any\n")

    def test_a_package_of_mint_27_alone_is_not_asked_for_on_22_3(self) -> None:
        """xfce4-settings: Mint 22.3 has 4.18, and a build of 4.20 that lies there does not get into its image."""
        self.xfce_debs()
        self.mint_27_alone("xfce4-settings", "UNRELEASED")
        self.deb(self.packages / "xfce4-settings/build/resolute", "xfce4-settings", "4.20.1-1ubuntu2+caramos1")
        self.assertNotIn("xfce4-settings", "".join(self.built("xfce", str(self.out))))

    def test_ready_made_deb_is_named_with_version_and_date(self) -> None:
        # Its version stays the same while its sources change: the date tells an old one.
        self.xfce_debs()
        deb = self.packages / "xfce4-caramos-plugin/build" / self.XFCE[0]
        os.utime(deb, (1_796_000_000, 1_796_000_000))
        result = self.build("xfce", str(self.out), TZ="UTC")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertRegex(result.stdout, rf"(?m)^.*{re.escape(str(deb))}.* 2\.21\.0\b.*30/11/2026")

    def test_released_package_comes_from_the_ppa(self) -> None:
        for name, version in (("xfce4-caramos-plugin", "2.21.0"), ("caramos-gtk-trim", "1.0.0")):
            self.package(name, version)
        self.assertEqual(self.built("xfce", str(self.out)), self.COMMON)

    def test_old_deb_of_a_released_package_stays_out(self) -> None:
        # The local repository wins over every PPA: an old .deb in it would take the place of the released one.
        for name, version in (("xfce4-caramos-plugin", "2.21.0"), ("caramos-gtk-trim", "1.0.0")):
            self.package(name, version)
        old = self.deb(self.packages / "xfce4-caramos-plugin/build", "xfce4-caramos-plugin", "2.20.0")
        result = self.build("xfce", str(self.out))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(sorted(path.name for path in self.out.glob("*.deb")), self.COMMON)
        self.assertRegex(result.stdout, rf"WARN.*{re.escape(old.name)}")

    # --- caramos-artwork ---

    def test_given_artwork_deb_is_used(self) -> None:
        # Relative to the repository, as Docker needs it: there it is another folder than on the host.
        given = self.deb(self.repo / "given", "caramos-artwork", "0.1")
        for value in (str(given), "given/caramos-artwork_0.1_all.deb"):
            with self.subTest(CARAMOS_ARTWORK_DEB=value):
                result = self.build(CARAMOS_ARTWORK_DEB=value)
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertEqual(sorted(path.name for path in self.out.glob("*.deb")), self.COMMON)
                # An exported variable is easy to forget.
                self.assertRegex(result.stdout, rf"→ Dùng {re.escape(str(given))}.*CARAMOS_ARTWORK_DEB")
                self.assertNotIn("caramos-artwork", self.sources_built())
                self.assertEqual((self.out / given.name).read_bytes(), given.read_bytes())
        self.assertFalse((self.packages / "caramos-artwork/dist").exists())

    def test_wrong_artwork_deb_is_refused(self) -> None:
        given = self.folder / "given"
        no_deb = given / "caramos-artwork_0.1_all.deb"
        given.mkdir()
        no_deb.write_text("no .deb", encoding="utf-8")
        cut = self.deb(given / "cut", "caramos-artwork", "0.1")
        self.cut_off(cut)
        for path in (self.deb(given, "caramos-artwork", "0.2"), self.deb(given, "caramos-ota", "0.1"), no_deb, cut,
                     given / "missing.deb"):
            with self.subTest(deb=path.name):
                self.assertRegex(self.refused(CARAMOS_ARTWORK_DEB=str(path)),
                                 rf"{self.ERROR}CARAMOS_ARTWORK_DEB.*{re.escape(path.name)}")

    def artwork_builds(self) -> int:
        """How often one call builds caramos-artwork; the package in the repository must have today's files."""
        self.assertEqual(self.built("cinnamon", str(self.out), "--without-app-center"),
                         [name for name in self.COMMON if not name.startswith("caramos-app-center_")])
        unpacked = self.folder / "unpacked"
        shutil.rmtree(unpacked, ignore_errors=True)
        subprocess.run(["dpkg-deb", "-x", str(self.out / "caramos-artwork_0.1_all.deb"), str(unpacked)], check=True)
        files = self.packages / "caramos-artwork/files/usr/share"
        for path in files.iterdir():
            got = unpacked / "usr/share" / path.name
            self.assertEqual(os.readlink(got) if got.is_symlink() else got.read_bytes(),
                             os.readlink(path) if path.is_symlink() else path.read_bytes())
            self.assertEqual(got.lstat().st_mode, path.lstat().st_mode)
        return self.sources_built().count("caramos-artwork")

    def test_artwork_is_reused_until_an_input_changes(self) -> None:
        artwork = self.packages / "caramos-artwork"
        self.assertEqual(self.artwork_builds(), 1)
        self.assertEqual(self.artwork_builds(), 0)

        def link() -> None:
            (artwork / "files/usr/share/link.svg").unlink()
            (artwork / "files/usr/share/link.svg").symlink_to("other.svg")

        for what, change in {
            "content": lambda: self.write("caramos-artwork/files/usr/share/icon.svg", "<svg></svg>\n"),
            "mode": lambda: (artwork / "files/usr/share/icon.svg").chmod(0o755),
            "link target": link,
        }.items():
            with self.subTest(changed=what):
                change()
                self.assertEqual(self.artwork_builds(), 1)
        self.assertEqual(self.artwork_builds(), 0)

    def test_artwork_inputs(self) -> None:
        def inputs() -> str:
            result = self.bash("artwork_inputs_sha256")
            self.assertRegex(result.stdout, r"\A[0-9a-f]{64}\n\Z")
            return result.stdout

        share = self.packages / "caramos-artwork/files/usr/share"
        seen = [inputs()]
        for what, change in {
            "new file": lambda: self.write("caramos-artwork/files/usr/share/new.svg", "<svg/>\n"),
            "name": lambda: (share / "new.svg").rename(share / "renamed.svg"),
            "name of a link": lambda: (share / "link.svg").rename(share / "renamed link.svg"),
            "tarball": lambda: self.write("caramos-artwork/vendor/tela.tar.xz", "another tarball\n"),
            "debian/": lambda: self.write("caramos-artwork/debian/copyright", "nobody\n"),
        }.items():
            with self.subTest(changed=what):
                change()
                seen.append(inputs())
                self.assertEqual(len(set(seen)), len(seen))
        # What only the release tools and people read does not go into the .deb.
        for name in ("debian/content-history", "vendor/SOURCES.tsv", "README.md", "dist/caramos-artwork_0.1_all.deb"):
            with self.subTest(changed=name):
                self.write(f"caramos-artwork/{name}", "something else\n")
                self.assertEqual(inputs(), seen[-1])
        shutil.rmtree(self.packages / "caramos-artwork/vendor")
        self.assertNotEqual(self.bash("artwork_inputs_sha256").returncode, 0)

    def test_artwork_of_a_cut_build_is_not_reused(self) -> None:
        dist = self.packages / "caramos-artwork/dist"
        self.assertEqual(self.artwork_builds(), 1)
        for what, damage in {
            "no hash, as a build that was cut or `make test` leaves it": lambda: (dist / "inputs.sha256").unlink(),
            "half a .deb": lambda: (dist / "caramos-artwork_0.1_all.deb").write_bytes(b"!<arch>\n"),
            "a .deb without its end": lambda: self.cut_off(dist / "caramos-artwork_0.1_all.deb"),
            "no .deb": lambda: (dist / "caramos-artwork_0.1_all.deb").unlink(),
        }.items():
            with self.subTest(what):
                damage()
                self.assertEqual(self.artwork_builds(), 1)

    # --- The builder ---

    def test_missing_build_tools_are_installed(self) -> None:
        script = """
        preseed_noninteractive_packages() { :; }
        command() { [ "$2" != "$ABSENT" ]; }
        python3() { [ "$2" = "import gi, yaml" ] && [ "$ABSENT" != modules ]; }
        APT_GET=(echo apt-get)
        ISOHYBRID_MBR="$BASH"
        install_deps
        """
        self.assertNotIn("apt-get", self.bash(script).stdout)
        for absent in ("dpkg-scanpackages", "patch", "strace", "modules"):
            with self.subTest(absent=absent):
                result = self.bash(script, ABSENT=absent)
                self.assertEqual(result.returncode, 0, result.stdout)
                installed = re.search(r"^apt-get install -y (.+)$", result.stdout, re.MULTILINE)
                self.assertIsNotNone(installed, result.stdout)
                self.assertLessEqual(BUILD_TOOLS, set(installed[1].split()))


class SameBuildEverywhereTests(unittest.TestCase):
    """`make build` and `make docker-build` get the same variables and the same tools."""

    MAKEFILE = (REPO / "Makefile").read_text(encoding="utf-8")

    def test_docker_and_sudo_pass_the_same_variables(self) -> None:
        sudo = re.search(r"^SUDO := sudo --preserve-env=(\S+)$", self.MAKEFILE, re.MULTILINE)
        self.assertIsNotNone(sudo, "Makefile has no SUDO")
        self.assertEqual(sorted(sudo[1].split(",")), sorted(VARIABLES))
        compose = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
        environment = re.search(r"^    environment:\n((?:      .*\n)+)", compose, re.MULTILINE)[1]
        # A name without a value: the container gets what the host has set, and nothing when it has not.
        self.assertEqual(sorted(re.findall(r"^      (\w+):$", environment, re.MULTILINE)), sorted(VARIABLES))
        recipes = [line for line in self.MAKEFILE.splitlines() if line.startswith("\t") and "./build.sh" in line]
        self.assertGreater(len(recipes), 10)
        for line in recipes:
            with self.subTest(recipe=line.strip()):
                # Only a release in Docker sets two of them, to nothing (test_release_refuses_what_skips_a_check).
                line = line.replace("\tCARAMOS_NOCHECK= CARAMOS_ISO_ANY= CARAMOS_NO_PPA= docker ", "\tdocker ") if "--release" in line else line
                self.assertRegex(line, r"^\t(docker compose run --rm builder )?\$\(SUDO\) \./build\.sh( |$)")

    def test_make_hands_the_variables_over(self) -> None:
        # A stand-in for sudo and docker shows what they are called with.
        require_tools("make")
        with tempfile.TemporaryDirectory(prefix="caramos-make-") as name:
            for tool in ("sudo", "docker"):
                stub = Path(name, tool)
                stub.write_text(f'#!/bin/sh\necho "{tool} $*"\necho "MINT_EDITION=$MINT_EDITION"\n', encoding="utf-8")
                stub.chmod(0o755)
            for target, tool in (("build", "sudo"), ("quick", "sudo"), ("docker-build", "docker")):
                for args, env in ((["MINT_EDITION=xfce"], {}), ([], {"MINT_EDITION": "xfce"})):
                    with self.subTest(target=target, args=args):
                        result = subprocess.run(
                            ["make", "--no-print-directory", "-C", str(REPO), target, *args], text=True, check=True,
                            capture_output=True, env={"PATH": f"{name}:{os.environ['PATH']}", **env})
                        self.assertRegex(result.stdout,
                                         rf"(?m)^{tool} .*--preserve-env=\S*\bMINT_EDITION\b.* \./build\.sh")
                        self.assertIn("\nMINT_EDITION=xfce\n", result.stdout)

    def test_release_refuses_what_skips_a_check(self) -> None:
        # Exported for a quick build in the same shell, they would go into a release without a word. --help ends
        # build.sh before it does anything; MAKE= a stand-in that notes the stamping of the release instead of doing it.
        # make refuses before it stamps: a refused release must not leave a stamped version behind in the tree.
        require_tools("make")
        with tempfile.TemporaryDirectory(prefix="caramos-release-") as name:
            stamped, given = Path(name, "stamped"), Path(name, "given")
            note = f'echo "${{CARAMOS_NOCHECK-unset}}|${{CARAMOS_ISO_ANY-unset}}|${{CARAMOS_NO_PPA-unset}}" > {given}'
            for tool, script in (("sudo", 'shift\nexec "$@"'), ("docker", f'{note}\nshift 4\nexec "$@"'),
                                 ("stamp", f'echo "$*" >> {stamped}')):
                stub = Path(name, tool)
                stub.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
                stub.chmod(0o755)
            make = ["make", "--no-print-directory", "-C", str(REPO), f"MAKE={name}/stamp", "VERSION=1.7.0", "ISO=--help"]
            build = str(REPO / "build.sh")

            def run(command: list[str], **env: str) -> subprocess.CompletedProcess[str]:
                return subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
                                      env={"PATH": f"{name}:{os.environ['PATH']}", "LC_ALL": "C.UTF-8", **env})

            for command in ([*make, "release"], [*make, "docker-release"], [build, "--release", "--help"]):
                result = run(command)
                self.assertEqual(result.returncode, 0, result.stdout)
                for variable in ("CARAMOS_NOCHECK", "CARAMOS_ISO_ANY", "CARAMOS_NO_PPA"):
                    with self.subTest(command=command[-2:], variable=variable):
                        stamped.unlink(missing_ok=True)
                        result = run(command, **{variable: "1"})
                        self.assertNotEqual(result.returncode, 0, result.stdout)
                        self.assertFalse(stamped.exists(), result.stdout)
                        said = [line for line in result.stdout.splitlines() if "unset CARAMOS_NOCHECK CARAMOS_ISO_ANY CARAMOS_NO_PPA" in line]
                        self.assertEqual(len(said), 1, result.stdout)
            # Docker Compose takes a variable that is not set from a .env file, which make does not see. One that is set,
            # also to nothing, wins over that file.
            self.assertEqual(run([*make, "docker-release"]).returncode, 0)
            self.assertEqual(given.read_text(encoding="utf-8"), "||\n")
            # A build for a test may use them.
            self.assertEqual(run([build, "--help"], CARAMOS_NOCHECK="1", CARAMOS_ISO_ANY="1").returncode, 0)

    def test_docker_image_has_the_build_tools(self) -> None:
        dockerfile = (REPO / "Dockerfile").read_text(encoding="utf-8")
        self.assertLessEqual(BUILD_TOOLS, set(re.findall(r"^ {8}([a-z0-9.+-]+) \\$", dockerfile, re.MULTILINE)))

    def test_workflow_builds_every_package_of_the_xfce_iso(self) -> None:
        # build_local_debs stops without a .deb of a package that is UNRELEASED, on GitHub as anywhere else. A released
        # one would come from the PPA, whatever number Launchpad has built so far: the public 1.7.0 ISO got
        # xfce4-docklike-plugin 0caramos2 from there instead of this commit's 0caramos3. So the workflow builds all of
        # them, released or not.
        script = (REPO / "scripts/local_debs.sh").read_text(encoding="utf-8")
        names = re.search(r"^ +local -a names=\((xfce4-caramos-plugin .*)\)$", script, re.MULTILINE)[1].split()
        workflow = (REPO / ".github/workflows/build.yml").read_text(encoding="utf-8")
        self.assertIn("xfce4-docklike-plugin", names)
        for name in names:
            with self.subTest(package=name):
                self.assertIn(f" make -C packages/{name} deb\n", workflow)

    def test_piuparts_runs_when_its_scripts_change(self) -> None:
        workflow = (REPO / ".github/workflows/desktop-piuparts.yml").read_text(encoding="utf-8")
        scripts = set(re.findall(r"\. (scripts/\w+\.sh)", workflow))
        self.assertIn("scripts/local_debs.sh", scripts)
        for script in scripts:
            with self.subTest(script=script):
                self.assertEqual(workflow.count(f"      - '{script}'\n"), 2)  # pull_request and push


if __name__ == "__main__":
    unittest.main()
