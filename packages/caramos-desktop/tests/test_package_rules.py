"""Package rules checked in CI: TC-PKG-07, TC-PKG-10, TC-PKG-11, TC-PKG-12 and TC-MS-14 (qa.md 5.1, 5.2).

Each rule is a function that returns its violations as a list of strings (empty = the rule holds). Every rule has
negative tests first: a small fake tree or a fake .deb (dpkg-deb -b in a temp folder) that breaks it, which the check
must report. Then one test per rule runs the check on the real tree: the source folders and, from `make test`, the
built .deb files ($CARAMOS_DESKTOP_DEBS and $CARAMOS_OTA_DEB; the test skips when they are unset, fails in CI).
A real-tree failure is a finding about the package: fix the package, not the check.
"""

from __future__ import annotations

import ast
import fnmatch
import os
import posixpath
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from fakepkg import make_deb
from harness import debs, ota_deb, require_tools

PACKAGE_DIR = Path(__file__).resolve().parents[1]
OTA_DIR = PACKAGE_DIR.parent / "caramos-ota"

# PKG-12: paths that may name a Ubuntu release, as path prefixes inside a .deb (no leading slash): the per-Mint-release
# reference copies of 2c. Empty today; 2c adds its folders here and nothing else.
ALLOWED_RELEASE_PATHS: tuple[str, ...] = ()
# PKG-12: the new caramos-ota code that must not read the Ubuntu codename (only version_metadata.ubuntu_codename and
# MINT_BASES may). Older modules (release.py, repo.py) still name noble and are out of scope.
OTA_NEW_CODE = (
    "usr/lib/python3/dist-packages/caramos_ota_update/seed.py",
    "usr/lib/python3/dist-packages/caramos_ota_update/identity.py",
    "usr/lib/python3/dist-packages/caramos_ota/own_apps.py",
    "usr/lib/caramos-ota/caramos-package-helper",
)
# PKG-12: this folder's own tests name the strings on purpose (fixtures, these checks), and dist/ holds build output.
CODE_SCAN_SKIP_DIRS = ("tests", "dist", "__pycache__")
# PKG-12: the reference copies are other packages' own files (Mint's os-release has UBUNTU_CODENAME=), not code.
REFERENCE_COPIES = ("payload/*/usr/share/caramos/originals/*", "series/*/payload/*/usr/share/caramos/originals/*")
# Asks for the series of the machine that runs the tests; nothing of it is in a package.
TESTS_OWN_SERIES = "tools/series.py"
# PKG-12: the code of others, as they published it: the Start menu's emoji.js has the word noble, and the drawings of
# Weather's icons have the number 24.04. CaramOS's own files and patches next to it are read.
OTHERS_CODE = ("vendor", "spices", "upstream")

NETWORK_RE = re.compile(r"\b(?:curl|wget)\b|\bgit\s+clone\b")
BUILD_TARGETS = ("build", "lp-build", "test")
VENDORED_DIRS = ("boot/grub/themes/", "usr/share/backgrounds/", "usr/share/fonts/", "usr/share/icons/",
                 "usr/share/pixmaps/", "usr/share/plymouth/themes/", "usr/share/themes/")
DESKTOP_NAME_RE = re.compile(r"^(?:caramos-desktop(?:-[\w.+-]+)?|caramos-settings-[\w.+-]+|caramos-branding)$")
RELATION_FIELDS = ("Depends", "Pre-Depends", "Recommends", "Suggests")
RELEASE_RE = re.compile(r"noble|24\.04", re.IGNORECASE)
CODENAME_READ_RE = re.compile(
    r"UBUNTU_CODENAME|VERSION_CODENAME|lsb_release\b[^\n]*?\s(?:-[A-Za-z]*c[A-Za-z]*|--codename)\b"
)
# MS-14: the word apt, apt-get or apt-mark, also as the command of an absolute path (/usr/bin/apt-get), but not a
# folder of a path (/etc/apt/..., /var/lib/apt).
APT_RE = re.compile(r"(?:(?<![\w/.-])|(?<=bin/))(?:apt-get|apt-mark|apt)(?![\w/.])")
OTA_VERSION_METADATA = "usr/lib/python3/dist-packages/caramos_ota_update/version_metadata.py"
# A codename written into the identity files (UBUNTU_CODENAME=...) is not a read of it.
CODENAME_WRITE_RE = re.compile(r"\b(?:UBUNTU|VERSION)_CODENAME=")
SCRIPT_NAMES = ("preinst", "postinst", "prerm", "postrm", "triggers")


# --- reading a .deb --------------------------------------------------------------------------------------------------


def deb_entries(deb: Path) -> list[tuple[str, str, str]]:
    """(type letter, path without ./ and without a trailing /, link target) of every entry of `dpkg-deb -c`."""
    result = subprocess.run(["dpkg-deb", "-c", str(deb)], capture_output=True, text=True, check=True)
    entries = []
    for line in result.stdout.splitlines():
        fields = line.split(None, 5)
        if len(fields) < 6:
            continue
        path, target = fields[5], ""
        for arrow in (" -> ", " link to "):
            if arrow in path:
                path, target = path.split(arrow, 1)
                break
        entries.append((fields[0][0], path.removeprefix("./").rstrip("/"), target))
    return [entry for entry in entries if entry[1]]


def deb_files(deb: Path) -> set[str]:
    """The paths of the .deb, directories excluded."""
    return {path for kind, path, _ in deb_entries(deb) if kind != "d"}


def deb_field(deb: Path, field: str) -> str:
    result = subprocess.run(["dpkg-deb", "-f", str(deb), field], capture_output=True, text=True, check=True)
    return " ".join(result.stdout.split())


def commands(paths: set[str]) -> set[str]:
    return {path.rsplit("/", 1)[1] for path in paths if re.fullmatch(r"usr/s?bin/[^/]+", path)}


# --- PKG-07: no network while building -------------------------------------------------------------------------------


def makefile_recipes(makefile: str, targets: tuple[str, ...]) -> str:
    """The recipe lines of the given targets of a Makefile."""
    lines, current = [], False
    for line in makefile.splitlines():
        if line.startswith("\t"):
            if current:
                lines.append(line)
        elif re.match(r"^[^\s#.][^=]*:(?!=)", line):
            current = any(name in targets for name in line.split(":", 1)[0].split())
    return "\n".join(lines)


def named_scripts(package_dir: Path, text: str) -> dict[str, Path]:
    """The files of the package that a script names. /bin/bash is the machine's, not the package's: joined to the
    folder, a path with a / in front leads there."""
    names = sorted(name for name in set(re.findall(r"[\w./+-]+", text)) if not name.startswith("/"))
    return {name: file for name in names if (file := package_dir / name).is_file() and not file.is_symlink()}


def pkg07_network(package_dir: Path) -> list[str]:
    """curl, wget or git clone in debian/rules, the build targets of the Makefile, or a script debian/rules uses."""
    texts: dict[str, str] = {}
    rules = package_dir / "debian" / "rules"
    if rules.is_file():
        rules_text = rules.read_text(encoding="utf-8")
        texts["debian/rules"] = rules_text
        for name, script in named_scripts(package_dir, rules_text).items():
            if name != "debian/rules":
                texts[name] = script.read_text(encoding="utf-8", errors="replace")
    # The build steps of every area: debian/rules runs them all, whatever the loop names. Like the scripts that
    # debian/rules uses, the scripts of this package that a step calls (tools/spices.py) are read too.
    steps = package_dir / "debian" / "build.d"
    if steps.is_dir():
        for step in sorted(steps.iterdir()):
            if step.is_file() and not step.is_symlink():
                step_text = step.read_text(encoding="utf-8", errors="replace")
                texts[f"debian/build.d/{step.name}"] = step_text
                if step.name == "README":
                    continue
                for name, script in named_scripts(package_dir, step_text).items():
                    if script.parent != steps:
                        texts[name] = script.read_text(encoding="utf-8", errors="replace")
    makefile = package_dir / "Makefile"
    if makefile.is_file():
        texts["Makefile (build, lp-build, test)"] = makefile_recipes(makefile.read_text(encoding="utf-8"), BUILD_TARGETS)
    found = []
    for name, text in texts.items():
        for number, line in enumerate(text.splitlines(), 1):
            if NETWORK_RE.search(line):
                found.append(f"{name}:{number}: {line.strip()}")
    return found


def copyright_patterns(copyright_text: str) -> list[str]:
    patterns: list[str] = []
    stanza_files: str | None = None
    for line in copyright_text.splitlines() + [""]:
        if line.startswith("Files:"):
            stanza_files = line.split(":", 1)[1]
        elif stanza_files is not None and line.startswith((" ", "\t")):
            stanza_files += " " + line
        elif stanza_files is not None:
            patterns.extend(stanza_files.split())
            stanza_files = None
    return patterns


def deb_copyright(deb: Path) -> str:
    """The copyright file inside the .deb: debian/copyright and the stanzas of debian/copyright.d/."""
    path = f"./usr/share/doc/{deb_field(deb, 'Package')}/copyright"
    tar = subprocess.run(["dpkg-deb", "--fsys-tarfile", str(deb)], capture_output=True, check=True).stdout
    result = subprocess.run(["tar", "-xO", path], input=tar, capture_output=True, check=True)
    return result.stdout.decode("utf-8")


def pkg07_vendored(deb_paths: list[Path]) -> list[str]:
    """A payload file under usr/share/{backgrounds,fonts,icons,pixmaps,themes}, or of the boot menu or the boot screen,
    needs a Files: stanza of its own in the package's copyright file (the catch-all `Files: *` does not count), matched
    against the payload path or any tail of it, because a Files: line names the source tree. A link holds no content of
    its own: it needs no stanza when it points to a file of the same package that this rule looks at."""
    found = []
    for deb in deb_paths:
        patterns = [p for p in copyright_patterns(deb_copyright(deb)) if p.strip("*/") != ""]
        entries = deb_entries(deb)
        checked = {path for kind, path, _ in entries if kind in "-h" and path.startswith(VENDORED_DIRS)}
        links = {path for kind, path, target in entries if kind == "l" and path.startswith(VENDORED_DIRS)
                 and posixpath.normpath(posixpath.join("/", posixpath.dirname(path), target))[1:] not in checked}
        for path in sorted(checked | links):
            parts = path.split("/")
            tails = ["/".join(parts[index:]) for index in range(len(parts))]
            if not any(fnmatch.fnmatchcase(tail, pattern) for tail in tails for pattern in patterns):
                found.append(f"{deb.name}: {path} has no Files: stanza in its copyright file (debian/copyright.d/)")
    return found


# --- PKG-10: caramos-ota stands alone --------------------------------------------------------------------------------


def relation_names(value: str) -> list[str]:
    names = []
    for part in re.split(r"[,|]", value):
        match = re.match(r"\s*([a-z0-9][a-z0-9.+-]*)", part)
        if match:
            names.append(match.group(1))
    return names


def control_stanzas(control_text: str) -> list[dict[str, str]]:
    stanzas = []
    for block in re.split(r"\n\s*\n", control_text.strip()):
        fields: dict[str, str] = {}
        last = None
        for line in block.splitlines():
            if line.startswith((" ", "\t")) and last:
                fields[last] += " " + line.strip()
            elif ":" in line and not line.startswith("#"):
                last, value = line.split(":", 1)
                fields[last] = value.strip()
        stanzas.append(fields)
    return stanzas


def pkg10_dependencies(stanzas: list[dict[str, str]], where: str) -> list[str]:
    found = []
    for stanza in stanzas:
        for field in RELATION_FIELDS:
            for name in relation_names(stanza.get(field, "")):
                if DESKTOP_NAME_RE.match(name):
                    found.append(f"{where}: {stanza.get('Package', '?')} {field} names {name}")
    return found


# --- PKG-11: nothing shared with caramos-ota -------------------------------------------------------------------------


def ota_keyring_paths(install_text: str) -> list[str]:
    """The PPA keyring caramos-ota installs: its debian/install line under usr/share/keyrings/ (the first word is
    the source, the last the destination folder)."""
    paths = []
    for line in install_text.splitlines():
        words = line.split()
        if len(words) == 2 and words[1].startswith("usr/share/keyrings/") and "caramos" in words[0]:
            paths.append(words[1].rstrip("/") + "/" + words[0].rsplit("/", 1)[1])
    return paths


def pkg11_shared(ota: Path, desktop: list[Path], keyring_paths: list[str]) -> list[str]:
    ota_paths = deb_files(ota)
    found = []
    for deb in desktop:
        paths = deb_files(deb)
        found.extend(f"{deb.name}: {path} is also in {ota.name}" for path in sorted(paths & ota_paths))
        found.extend(
            f"{deb.name}: command {name} is also in {ota.name}" for name in sorted(commands(paths) & commands(ota_paths))
        )
        for path in ["etc/apt/sources.list.d/caramos-ppa.sources", *keyring_paths]:
            if path in paths:
                found.append(f"{deb.name}: {path} belongs to caramos-ota only")
        if "usr/bin/caramos-restore-look" in paths or "caramos-restore-look" in commands(paths):
            found.append(f"{deb.name}: caramos-restore-look belongs to caramos-ota only")
    for package in [ota, *desktop]:
        for kind, path, _ in deb_entries(package):
            if kind == "l" and path == "etc/xdg/caramos-xfce":
                found.append(f"{package.name}: {path} is a symlink")
    return found


# --- PKG-12: not tied to noble ---------------------------------------------------------------------------------------


def pkg12_names(deb_paths: list[Path]) -> list[str]:
    found = []
    for deb in deb_paths:
        package = deb_field(deb, "Package")
        if RELEASE_RE.search(package):
            found.append(f"{deb.name}: package name {package}")
        for _, path, _ in deb_entries(deb):
            if RELEASE_RE.search(path) and not path.startswith(ALLOWED_RELEASE_PATHS):
                found.append(f"{deb.name}: path {path}")
    return found


def pkg12_codename_reads(files: list[Path], base: Path) -> list[str]:
    found = []
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), 1):
            if CODENAME_READ_RE.search(line):
                found.append(f"{path.relative_to(base)}:{number}: {line.strip()}")
    return found


def pkg12_release_literals(files: list[Path], base: Path) -> list[str]:
    """noble or 24.04 written in the new code: only version_metadata names the release."""
    found = []
    for path in files:
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if RELEASE_RE.search(line):
                found.append(f"{path.relative_to(base)}:{number}: {line.strip()}")
    return found


def pkg12_version_metadata(source: str) -> list[str]:
    """Inside version_metadata.py, a release literal (noble, 24.04) only in MINT_BASES or ubuntu_codename(), and a
    read of the os-release or lsb codename only in ubuntu_codename(). Writing UBUNTU_CODENAME= or VERSION_CODENAME=
    into the content it builds is allowed."""
    tree = ast.parse(source)
    mint_bases: list[tuple[int, int]] = []
    reader: list[tuple[int, int]] = []
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "ubuntu_codename":
            reader.append((node.lineno, node.end_lineno or node.lineno))
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        if any(isinstance(target, ast.Name) and target.id == "MINT_BASES" for target in targets):
            mint_bases.append((node.lineno, node.end_lineno or node.lineno))
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))

    def inside(line: int, spans: list[tuple[int, int]]) -> bool:
        return any(start <= line <= end for start, end in spans)

    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)) or id(node) in docstrings:
            continue
        if RELEASE_RE.search(node.value) and not inside(node.lineno, mint_bases + reader):
            found.append(f"line {node.lineno}: release name {node.value!r} outside MINT_BASES and ubuntu_codename()")
        if CODENAME_READ_RE.search(CODENAME_WRITE_RE.sub("", node.value)) and not inside(node.lineno, reader):
            found.append(f"line {node.lineno}: codename read {node.value!r} outside ubuntu_codename()")
    return found


def desktop_source_files(package_dir: Path) -> list[Path]:
    found = []
    for path in sorted(package_dir.rglob("*")):
        relative = path.relative_to(package_dir)
        if (
            relative.parts[0] in CODE_SCAN_SKIP_DIRS or "__pycache__" in relative.parts
            or any(fnmatch.fnmatchcase(relative.as_posix(), pattern) for pattern in REFERENCE_COPIES)
            or relative.as_posix() == TESTS_OWN_SERIES
            or relative.parts[:3] == OTHERS_CODE
        ):
            continue
        if path.is_file() and not path.is_symlink():
            found.append(path)
    return found


# --- MS-14: no apt in a package script -------------------------------------------------------------------------------


# Lines that only tell a person what to type (lib/boot.sh): the whole line, so that nothing can run beside the words,
# and not one that goes on with the line before it, which can run them (`eval \` and the advice).
MS14_ADVICE = ('next="sudo apt --fix-broken install, and $next"',)


def ms14_apt(deb_paths: list[Path]) -> list[str]:
    found = []
    for deb in deb_paths:
        with tempfile.TemporaryDirectory(prefix="caramos-ms14-") as tmp:
            control = Path(tmp) / "DEBIAN"
            subprocess.run(["dpkg-deb", "-e", str(deb), str(control)], check=True)
            for script in sorted(control.iterdir()):
                if script.name not in SCRIPT_NAMES:
                    continue
                before = ""
                for number, line in enumerate(script.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if APT_RE.search(line) and (line.strip() not in MS14_ADVICE or before.endswith("\\")):
                        found.append(f"{deb.name}: {script.name}:{number}: {line.strip()}")
                    before = line
    return found


# --- fixtures --------------------------------------------------------------------------------------------------------


class TempFolderCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-rules-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def write(self, relative: str, text: str) -> Path:
        path = self.tmp / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


# --- PKG-07 ----------------------------------------------------------------------------------------------------------


class Pkg07NegativeTests(TempFolderCase):
    def test_pkg07_catches_curl(self) -> None:
        self.write("debian/rules", "%:\n\tdh $@\noverride_dh_auto_build:\n\tcurl -O https://example.org/font.ttf\n")
        self.assertEqual(len(pkg07_network(self.tmp)), 1)

    def test_pkg07_catches_wget_and_git_clone_in_a_build_target(self) -> None:
        self.write("Makefile", "build:\n\twget https://example.org/x\ntest:\n\tgit clone https://example.org/y z\n")
        self.assertEqual(len(pkg07_network(self.tmp)), 2)

    def test_pkg07_ignores_other_makefile_targets(self) -> None:
        self.write("Makefile", "upload-test:\n\tcurl https://example.org\nbuild:\n\tdpkg-buildpackage -us -uc -b\n")
        self.assertEqual(pkg07_network(self.tmp), [])

    def test_pkg07_catches_a_script_that_rules_runs(self) -> None:
        self.write("debian/rules", "%:\n\tdh $@\noverride_dh_auto_build:\n\ttools/fetch-fonts.sh\n")
        self.write("tools/fetch-fonts.sh", "#!/bin/sh\nwget https://example.org/font.ttf\n")
        self.assertEqual(len(pkg07_network(self.tmp)), 1)

    def test_pkg07_catches_curl_in_a_build_step(self) -> None:
        self.write("debian/rules", "%:\n\tdh $@\nexecute_before_dh_install:\n\tfor s in debian/build.d/*; do $$s; done\n")
        self.write("debian/build.d/20-fonts", "#!/bin/sh\ncurl -O https://example.org/font.ttf\n")
        self.write("debian/build.d/README", "wget is how not to do it\n")
        found = pkg07_network(self.tmp)
        self.assertEqual(len(found), 2)
        self.assertTrue(found[0].startswith("debian/build.d/20-fonts:2"), found)

    def test_pkg07_catches_curl_in_a_script_that_a_step_calls(self) -> None:
        self.write("debian/rules", "%:\n\tdh $@\n")
        self.write("debian/build.d/20-spices", "#!/bin/sh\nexec python3 -I tools/spices.py build x\n")
        self.write("tools/spices.py", "import subprocess\nsubprocess.run(['curl', 'https://example.org'])\n")
        found = pkg07_network(self.tmp)
        self.assertEqual(len(found), 1, found)
        self.assertTrue(found[0].startswith("tools/spices.py:2"), found)

    def test_pkg07_never_reads_the_machines_programs(self) -> None:
        with tempfile.TemporaryDirectory(prefix="caramos-machine-") as machine:
            shell = Path(machine) / "bash"
            shell.write_text("curl\n", encoding="utf-8")
            self.write("debian/rules", f"SHELL := {shell}\n%:\n\tdh $@\n")
            self.write("debian/build.d/20-fonts", f"#!{shell}\ntrue\n")
            self.assertEqual(pkg07_network(self.tmp), [])

    def test_pkg07_catches_a_vendored_file_without_a_stanza(self) -> None:
        require_tools("dpkg-deb")
        text = "Files: *\nCopyright: 2026 VNLF\nLicense: GPL-3+\n"
        files = {"usr/share/fonts/truetype/x/X.ttf": "font", "usr/share/doc/fake/copyright": text}
        self.assertEqual(len(pkg07_vendored([make_deb(self.tmp, "fake", files)])), 1)

    def test_pkg07_accepts_a_vendored_file_with_a_stanza(self) -> None:
        require_tools("dpkg-deb")
        text = (
            "Files: *\nCopyright: 2026 VNLF\nLicense: GPL-3+\n\n"
            "Files: fonts/truetype/x/*\nCopyright: X authors\nLicense: OFL-1.1\n"
        )
        files = {"usr/share/fonts/truetype/x/X.ttf": "font", "usr/share/doc/fake/copyright": text}
        self.assertEqual(pkg07_vendored([make_deb(self.tmp, "fake", files)]), [])

    def test_pkg07_catches_a_picture_without_a_stanza(self) -> None:
        # caramos-branding's wallpapers and logos (plan-phase-2c.md, Task 4): `Files: *` would call them CaramOS's own.
        require_tools("dpkg-deb")
        text = "Files: *\nCopyright: 2026 VNLF\nLicense: GPL-3+\n"
        files = {"usr/share/backgrounds/x/a.jpg": "picture", "usr/share/pixmaps/b.png": "picture",
                 "usr/share/doc/fake/copyright": text}
        self.assertEqual(len(pkg07_vendored([make_deb(self.tmp, "fake", files)])), 2)

    def test_pkg07_leaves_links_alone(self) -> None:
        # A link holds no picture of its own; the file it points to is checked.
        require_tools("dpkg-deb")
        text = ("Files: *\nCopyright: 2026 VNLF\nLicense: GPL-3+\n\n"
                "Files: usr/share/backgrounds/x/a.jpg\nCopyright: X\nLicense: CC0-1.0\n")
        files = {"usr/share/backgrounds/x/a.jpg": "picture", "usr/share/backgrounds/y/a.jpg": ("../x/a.jpg",),
                 "usr/share/doc/fake/copyright": text}
        self.assertEqual(pkg07_vendored([make_deb(self.tmp, "fake", files)]), [])

    def test_pkg07_catches_a_hard_link(self) -> None:
        # The second name of a file in a folder of no interest: the archive has it as a link, the machine as a picture.
        require_tools("dpkg-deb")
        text = "Files: *\nCopyright: 2026 VNLF\nLicense: GPL-3+\n"
        deb = make_deb(self.tmp, "fake", {"usr/share/aaa/a.jpg": "picture", "usr/share/doc/fake/copyright": text})
        tree = self.tmp / "tree"
        subprocess.run(["dpkg-deb", "-R", str(deb), str(tree)], check=True)
        (tree / "usr/share/backgrounds").mkdir()
        os.link(tree / "usr/share/aaa/a.jpg", tree / "usr/share/backgrounds/a.jpg")
        subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(tree), str(deb)], check=True, capture_output=True)
        self.assertIn(("h", "usr/share/backgrounds/a.jpg"), [entry[:2] for entry in deb_entries(deb)])
        self.assertEqual(len(pkg07_vendored([deb])), 1)

    def test_pkg07_catches_a_link_to_a_picture_nobody_checks(self) -> None:
        # The picture lies in a folder of no interest, or in another package.
        require_tools("dpkg-deb")
        text = "Files: *\nCopyright: 2026 VNLF\nLicense: GPL-3+\n"
        files = {"usr/share/caramos/a.jpg": "picture", "usr/share/backgrounds/x/a.jpg": ("../../caramos/a.jpg",),
                 "usr/share/backgrounds/x/b.jpg": ("/usr/share/caramos/a.jpg",),
                 "usr/share/icons/x/c.png": ("../y/c.png",), "usr/share/doc/fake/copyright": text}
        found = pkg07_vendored([make_deb(self.tmp, "fake", files)])
        self.assertEqual([line.split()[1] for line in found],
                         ["usr/share/backgrounds/x/a.jpg", "usr/share/backgrounds/x/b.jpg", "usr/share/icons/x/c.png"])


class Pkg07Tests(unittest.TestCase):
    def test_no_network_in_the_build(self) -> None:
        self.assertEqual(pkg07_network(PACKAGE_DIR), [])

    def test_vendored_files_have_a_copyright_stanza(self) -> None:
        self.assertEqual(pkg07_vendored(debs()), [])


# --- PKG-10 ----------------------------------------------------------------------------------------------------------


class Pkg10NegativeTests(unittest.TestCase):
    def test_pkg10_catches_depends_on_the_meta(self) -> None:
        stanzas = control_stanzas("Package: caramos-ota\nDepends: apt,\n caramos-desktop-cinnamon (>= 1)\n")
        self.assertEqual(len(pkg10_dependencies(stanzas, "fake")), 1)

    def test_pkg10_catches_recommends_settings_and_suggests_branding(self) -> None:
        stanzas = control_stanzas(
            "Package: caramos-ota\nRecommends: foo | caramos-settings-common\nSuggests: caramos-branding\n"
        )
        self.assertEqual(len(pkg10_dependencies(stanzas, "fake")), 2)

    def test_pkg10_leaves_other_names_alone(self) -> None:
        stanzas = control_stanzas("Package: caramos-ota\nDepends: apt, caramos-app-center\nSuggests: hw-probe\n")
        self.assertEqual(pkg10_dependencies(stanzas, "fake"), [])


class Pkg10Tests(unittest.TestCase):
    def test_caramos_ota_control_names_no_desktop_package(self) -> None:
        text = (OTA_DIR / "debian" / "control").read_text(encoding="utf-8")
        self.assertEqual(pkg10_dependencies(control_stanzas(text), "caramos-ota debian/control"), [])

    def test_built_caramos_ota_names_no_desktop_package(self) -> None:
        deb = ota_deb()
        stanza = {field: deb_field(deb, field) for field in (*RELATION_FIELDS, "Package")}
        self.assertEqual(pkg10_dependencies([stanza], deb.name), [])


# --- PKG-11 ----------------------------------------------------------------------------------------------------------


class Pkg11NegativeTests(TempFolderCase):
    def setUp(self) -> None:
        super().setUp()
        require_tools("dpkg-deb")
        self.ota = make_deb(self.tmp, "ota", {"usr/share/ota/only": "a", "usr/bin/ota-tool": "x"})

    def test_pkg11_catches_shared_path(self) -> None:
        desktop = make_deb(self.tmp, "desk", {"usr/share/ota/only": "a"})
        self.assertEqual(len(pkg11_shared(self.ota, [desktop], [])), 1)

    def test_pkg11_ignores_a_shared_directory(self) -> None:
        desktop = make_deb(self.tmp, "desk", {"usr/share/ota/other": "a"})
        self.assertEqual(pkg11_shared(self.ota, [desktop], []), [])

    def test_pkg11_catches_shared_command(self) -> None:
        ota = make_deb(self.tmp, "ota2", {"usr/bin/same": "x"})
        desktop = make_deb(self.tmp, "desk", {"usr/sbin/same": "x"})
        self.assertEqual(len(pkg11_shared(ota, [desktop], [])), 1)

    def test_pkg11_catches_the_ppa_source_and_keyring(self) -> None:
        desktop = make_deb(
            self.tmp,
            "desk",
            {"etc/apt/sources.list.d/caramos-ppa.sources": "a", "usr/share/keyrings/caramos-k.gpg": "b"},
        )
        found = pkg11_shared(self.ota, [desktop], ["usr/share/keyrings/caramos-k.gpg"])
        self.assertEqual(len(found), 2)

    def test_pkg11_catches_restore_look(self) -> None:
        desktop = make_deb(self.tmp, "desk", {"usr/bin/caramos-restore-look": "x"})
        self.assertTrue(pkg11_shared(self.ota, [desktop], []))

    def test_pkg11_catches_the_xfce_symlink(self) -> None:
        desktop = make_deb(self.tmp, "desk", {"etc/xdg/caramos-xfce": ("/usr/share/caramos-xfce",)})
        self.assertEqual(len(pkg11_shared(self.ota, [desktop], [])), 1)

    def test_pkg11_accepts_the_xfce_folder(self) -> None:
        desktop = make_deb(self.tmp, "desk", {"etc/xdg/caramos-xfce/x.conf": "x"})
        self.assertEqual(pkg11_shared(self.ota, [desktop], []), [])

    def test_keyring_path_is_read_from_debian_install(self) -> None:
        install = "usr/bin/x usr/bin/\nusr/share/keyrings/caramos-archive-keyring.gpg usr/share/keyrings/\n"
        self.assertEqual(ota_keyring_paths(install), ["usr/share/keyrings/caramos-archive-keyring.gpg"])


class Pkg11Tests(unittest.TestCase):
    def test_nothing_is_shared_with_caramos_ota(self) -> None:
        require_tools("dpkg-deb")
        keyrings = ota_keyring_paths((OTA_DIR / "debian" / "install").read_text(encoding="utf-8"))
        self.assertTrue(keyrings, "debian/install of caramos-ota names no PPA keyring")
        ota = ota_deb()
        self.assertTrue(set(keyrings) <= deb_files(ota), f"{keyrings} is not in {ota.name}")
        self.assertIn("etc/apt/sources.list.d/caramos-ppa.sources", deb_files(ota))
        self.assertEqual(pkg11_shared(ota, debs(), keyrings), [])


# --- PKG-12 ----------------------------------------------------------------------------------------------------------


class Pkg12NegativeTests(TempFolderCase):
    def test_pkg12_catches_noble_path(self) -> None:
        require_tools("dpkg-deb")
        deb = make_deb(self.tmp, "fake", {"usr/share/caramos/noble/x": "a", "usr/share/caramos/ok": "b"})
        self.assertEqual(len(pkg12_names([deb])), 2)  # the folder and the file in it

    def test_pkg12_catches_24_04_file_name(self) -> None:
        require_tools("dpkg-deb")
        deb = make_deb(self.tmp, "fake", {"usr/share/caramos/list-24.04.txt": "a"})
        self.assertEqual(len(pkg12_names([deb])), 1)

    def test_pkg12_catches_noble_package_name(self) -> None:
        require_tools("dpkg-deb")
        deb = make_deb(self.tmp, "fake-noble")
        self.assertIn(f"{deb.name}: package name fake-noble", pkg12_names([deb]))

    def test_pkg12_allows_the_allowlist(self) -> None:
        require_tools("dpkg-deb")
        deb = make_deb(self.tmp, "fake", {"usr/share/caramos/reference/noble/x": "a"})
        global ALLOWED_RELEASE_PATHS
        saved = ALLOWED_RELEASE_PATHS
        ALLOWED_RELEASE_PATHS = ("usr/share/caramos/reference/",)
        try:
            self.assertEqual(pkg12_names([deb]), [])
        finally:
            ALLOWED_RELEASE_PATHS = saved

    def test_pkg12_catches_codename_reads(self) -> None:
        reads = (
            'codename = os_release["UBUNTU_CODENAME"]\n',
            "grep VERSION_CODENAME /etc/os-release\n",
            "name=$(lsb_release -c)\n",
            "name=$(lsb_release -sc)\n",
            "name=$(lsb_release --codename)\n",
        )
        for index, text in enumerate(reads):
            with self.subTest(text=text):
                path = self.write(f"f{index}", text)
                self.assertEqual(len(pkg12_codename_reads([path], self.tmp)), 1)

    def test_pkg12_reads_payload_programs_but_not_reference_copies(self) -> None:
        program = self.write("payload/caramos-branding/usr/libexec/caramos/x", "grep UBUNTU_CODENAME /etc/os-release\n")
        self.write("payload/caramos-branding/usr/share/caramos/originals/22.3/usr/lib/os-release", "UBUNTU_CODENAME=x\n")
        self.assertEqual(desktop_source_files(self.tmp), [program])

    def test_pkg12_reads_our_spice_files_but_not_upstream_code(self) -> None:
        self.write("vendor/spices/upstream/Cinnamenu@json/5.8/emoji.js", "noble\n")
        ours = [
            self.write("vendor/spices/files/Cinnamenu@json/x.js", "x\n"),
            self.write("vendor/spices/patches/Cinnamenu@json/01-x.patch", "x\n"),
            self.write("vendor/spices/upstream.txt", "x\n"),
        ]
        self.assertEqual(desktop_source_files(self.tmp), sorted(ours))

    def test_pkg12_leaves_other_lsb_release_uses_alone(self) -> None:
        path = self.write("f", 'lsb_release_content(version, edition)\nlsb_release -d\nlsb_release -r\n')
        self.assertEqual(pkg12_codename_reads([path], self.tmp), [])


class Pkg12LiteralTests(TempFolderCase):
    def test_pkg12_catches_a_release_literal_in_new_code(self) -> None:
        path = self.write("seed.py", 'SUITE = "noble"\nother = "ok"\nversion = "24.04"\n')
        self.assertEqual(len(pkg12_release_literals([path], self.tmp)), 2)

    def test_pkg12_literals_leave_clean_code_alone(self) -> None:
        path = self.write("seed.py", 'from .version_metadata import ubuntu_codename\nx = ubuntu_codename()\n')
        self.assertEqual(pkg12_release_literals([path], self.tmp), [])


METADATA_OK = (
    'MINT_BASES = {"noble": 1}\n'
    "def ubuntu_codename():\n"
    '    """The base."""\n'
    '    return "noble"\n'
    "def content():\n"
    '    return f"VERSION_CODENAME={1}\\nUBUNTU_CODENAME={2}\\n"\n'
)


class Pkg12VersionMetadataTests(unittest.TestCase):
    def test_pkg12_metadata_accepts_the_two_places_and_writes(self) -> None:
        self.assertEqual(pkg12_version_metadata(METADATA_OK), [])

    def test_pkg12_metadata_catches_a_literal_outside_the_places(self) -> None:
        found = pkg12_version_metadata(METADATA_OK + 'def other():\n    return "noble"\n')
        self.assertEqual(len(found), 1)

    def test_pkg12_metadata_catches_a_read_outside_ubuntu_codename(self) -> None:
        found = pkg12_version_metadata(METADATA_OK + 'def other(d):\n    return d["UBUNTU_CODENAME"]\n')
        self.assertEqual(len(found), 1)
        found = pkg12_version_metadata(METADATA_OK + 'def other():\n    return run("lsb_release -sc")\n')
        self.assertEqual(len(found), 1)

    def test_pkg12_metadata_allows_a_read_inside_ubuntu_codename(self) -> None:
        source = 'def ubuntu_codename():\n    return os_release["VERSION_CODENAME"]\n'
        self.assertEqual(pkg12_version_metadata(source), [])


class Pkg12Tests(unittest.TestCase):
    def test_no_package_name_or_path_names_a_release(self) -> None:
        self.assertEqual(pkg12_names(debs()), [])

    def test_caramos_desktop_source_reads_no_codename(self) -> None:
        self.assertEqual(pkg12_codename_reads(desktop_source_files(PACKAGE_DIR), PACKAGE_DIR), [])

    def test_new_caramos_ota_code_reads_no_codename(self) -> None:
        files = [OTA_DIR / name for name in OTA_NEW_CODE]
        for path in files:
            self.assertTrue(path.is_file(), f"{path} is gone: update OTA_NEW_CODE")
        self.assertEqual(pkg12_codename_reads(files, OTA_DIR), [])

    def test_new_caramos_ota_code_names_no_release(self) -> None:
        self.assertEqual(pkg12_release_literals([OTA_DIR / name for name in OTA_NEW_CODE], OTA_DIR), [])

    def test_version_metadata_is_the_only_place_naming_the_codename(self) -> None:
        source = (OTA_DIR / OTA_VERSION_METADATA).read_text(encoding="utf-8")
        self.assertEqual(pkg12_version_metadata(source), [])


# --- MS-14 -----------------------------------------------------------------------------------------------------------


class Ms14NegativeTests(TempFolderCase):
    def setUp(self) -> None:
        super().setUp()
        require_tools("dpkg-deb")

    def test_ms14_catches_apt_get(self) -> None:
        deb = make_deb(self.tmp, "fake", postinst="#!/bin/sh\napt-get install -y foo\n")
        self.assertEqual(len(ms14_apt([deb])), 1)

    def test_ms14_catches_apt_and_apt_mark_in_other_scripts(self) -> None:
        deb = make_deb(self.tmp, "fake", preinst="#!/bin/sh\napt update\n", prerm="#!/bin/sh\nsudo apt-mark manual x\n")
        self.assertEqual(len(ms14_apt([deb])), 2)

    def test_ms14_catches_apt_in_triggers(self) -> None:
        deb = make_deb(self.tmp, "fake", triggers="activate-noawait apt\n")
        self.assertEqual(len(ms14_apt([deb])), 1)

    def test_ms14_catches_an_absolute_path(self) -> None:
        script = (
            '#!/bin/sh\n/usr/bin/apt-get install x\n"$DPKG_ROOT"/usr/bin/apt-mark manual x\nAPT=/usr/bin/apt\n'
        )
        deb = make_deb(self.tmp, "fake", postinst=script)
        self.assertEqual(len(ms14_apt([deb])), 3)

    def test_ms14_leaves_the_advice_alone_and_nothing_beside_it(self) -> None:
        advice = MS14_ADVICE[0]
        self.assertEqual(ms14_apt([make_deb(self.tmp, "advice", postinst=f"#!/bin/sh\n    {advice}\n")]), [])
        for number, line in enumerate((f"{advice}; apt install x", "sudo apt --fix-broken install", f"eval \\\n{advice}")):
            deb = make_deb(self.tmp, f"beside{number}", postinst=f"#!/bin/sh\n{line}\n")
            with self.subTest(line=line):
                self.assertEqual(len(ms14_apt([deb])), 1)

    def test_ms14_leaves_apt_folders_and_other_words_alone(self) -> None:
        deb = make_deb(
            self.tmp, "fake", postinst="#!/bin/sh\nrm -f /etc/apt/sources.list.d/x /var/lib/apt\nadapt applets aptitude\n"
        )
        self.assertEqual(ms14_apt([deb]), [])


class Ms14Tests(unittest.TestCase):
    def test_no_package_script_calls_apt(self) -> None:
        require_tools("dpkg-deb")
        self.assertEqual(ms14_apt([*debs(), ota_deb()]), [])


if __name__ == "__main__":
    unittest.main()
