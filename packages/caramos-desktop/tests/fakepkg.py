"""Fake packages for the tests: make_deb (files and scripts as given), composed_deb (scripts made by the real
tools/maintscripts.py with the real lib/) and failpoints (a copy that fails or is killed where a test says). Also
whole_source and buildpackage: a small source package that dpkg-buildpackage builds; and what can follow a real package:
repacked and recomposed (its next version) and usurper (another package that takes all of its files).

Paths in `files` are those of the installed system, with or without the first /. A content is text or bytes;
("target",) is a symlink, and (content, 0o755) a file with that mode instead of 0644.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
LIB = PACKAGE_DIR / "lib"
TOOL = PACKAGE_DIR / "tools/maintscripts.py"
sys.path.insert(0, str(TOOL.parent))

import maintscripts  # noqa: E402 (tools/ is on no path by itself)
import series  # noqa: E402

# Of the packages under test: noble or resolute. `make test-debs` builds them for this machine's series (series.here),
# and `make test` says so in $CARAMOS_SERIES; a workflow that runs a test file itself gets the same.
SERIES = os.environ.get(series.VARIABLE) or series.here(PACKAGE_DIR)
Content = str | bytes | tuple[str] | tuple[str | bytes, int]
# The commands that QA_KILL_AT counts, apart from dpkg-divert --add and --remove, and deb-systemd-helper (not its
# questions, which all start with --quiet).
COUNTED = ("mv", "cp", "rm", "ln", "patch")
COUNT_FILE = "caramos-qa-count"
SCRIPTS = maintscripts.SCRIPTS
DIVERTING = (".hide", ".replace", ".patches")  # the areas whose lines divert a file
# In every script with failure points, and in every script that tools/maintscripts.py composed.
FAILPOINT = "caramos_qa_point"
COMPOSED = "caramos_event="

# What failpoints() puts at the start of each script. Nothing here acts unless a variable says so.
#   caramos_qa_point: the n-th call kills dpkg, the script and the process that would run the command, with every
#   subshell between them: in a subshell $$ is the script's number, so that killing $$ alone would let it run on.
#   An alias, because a function of sh cannot be called dpkg-divert or deb-systemd-helper; sh replaces it only where a
#   command stands.
#   $QA_POINTS: a file that gets a line for each point, its number, the package and the script (QA_KILL_AT=0 kills
#   nothing and counts them all).
FAILPOINTS = (
    """\
caramos_qa_point() {
    [ -n "${QA_KILL_AT:-}" ] || return 0
    qa_count=0
    if [ -e "$TMPDIR/COUNT_FILE" ]; then read -r qa_count < "$TMPDIR/COUNT_FILE"; fi
    qa_count=$((qa_count + 1))
    echo "$qa_count" > "$TMPDIR/COUNT_FILE"
    if [ -n "${QA_POINTS:-}" ]; then
        echo "$qa_count ${DPKG_MAINTSCRIPT_PACKAGE:-} ${DPKG_MAINTSCRIPT_NAME:-}" >> "$QA_POINTS"
    fi
    [ "$qa_count" = "$QA_KILL_AT" ] || return 0
    qa_inner=
    read -r qa_pid _ < /proc/self/stat
    while [ "$qa_pid" != "$$" ]; do
        qa_inner="$qa_pid $qa_inner"
        read -r _ _ _ qa_pid _ < "/proc/$qa_pid/stat"
    done
    kill -9 "$PPID" "$$" $qa_inner
}
caramos_qa_divert() {
    case " $* " in *" --add "* | *" --remove "*) caramos_qa_point ;; esac
    command dpkg-divert "$@"
}
alias dpkg-divert=caramos_qa_divert
caramos_qa_systemd() {
    case "$1" in --quiet) ;; *) caramos_qa_point ;; esac
    command deb-systemd-helper "$@"
}
alias deb-systemd-helper=caramos_qa_systemd
""".replace("COUNT_FILE", COUNT_FILE)
    + "".join(f'{name}() {{ caramos_qa_point; command {name} "$@"; }}\n' for name in COUNTED)
)
# As the last thing the script does, whatever way it ends.
PREINST_POINTS = """\
case "${QA_FAIL_AT:-}" in
    preinst) trap 'exit 1' EXIT ;;
    kill) trap 'kill -9 "$PPID"' EXIT ;;
esac
"""
POSTINST_POINT = """\
if [ "${QA_FAIL_AT:-}" = postinst ] && [ "$1" = configure ]; then exit 1; fi
"""


def write_files(tree: Path, files: dict[str, Content] | None) -> None:
    for path, content in (files or {}).items():
        target = tree / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, tuple) and len(content) == 1:
            target.symlink_to(content[0])
            continue
        text, mode = content if isinstance(content, tuple) else (content, 0o644)
        target.write_bytes(text if isinstance(text, bytes) else text.encode())
        target.chmod(mode)


def _build(tree: Path, deb: Path, version: str, depends: str = "", recommends: str = "") -> Path:
    """Pack the tree, with a control file, and conffiles and md5sums as debhelper writes them."""
    name = deb.name.partition("_")[0]
    control = tree / "DEBIAN"
    control.mkdir(parents=True, exist_ok=True)
    fields = [f"Package: {name}", f"Version: {version}", "Architecture: all", "Installed-Size: 1",
              "Maintainer: test <test@example.org>"]
    fields += [f"{field}: {value}" for field, value in (("Depends", depends), ("Recommends", recommends)) if value]
    (control / "control").write_text("\n".join([*fields, "Description: fake"]) + "\n", encoding="utf-8")
    # dpkg removes a package whose only files another package also has.
    copyright_file = tree / "usr/share/doc" / name / "copyright"
    if not copyright_file.exists():
        write_files(copyright_file.parent, {"copyright": "fake\n"})
    regular = sorted(path for path in tree.rglob("*") if path.is_file() and not path.is_symlink())
    paths = {path.relative_to(tree).as_posix(): path for path in regular if control not in path.parents}
    conffiles = [path for path in paths if path.startswith("etc/")]
    if conffiles and not (control / "conffiles").exists():
        (control / "conffiles").write_text("".join(f"/{path}\n" for path in conffiles), encoding="utf-8")
    sums = {path: hashlib.md5(file.read_bytes()).hexdigest() for path, file in paths.items() if path not in conffiles}
    (control / "md5sums").write_text("".join(f"{md5}  {path}\n" for path, md5 in sums.items()), encoding="utf-8")
    for path in control.iterdir():
        path.chmod(0o755 if path.name in SCRIPTS else 0o644)
    command = ["dpkg-deb", "--root-owner-group", "-b", str(tree), str(deb)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise AssertionError(f"dpkg-deb -b {deb.name} failed:\n{result.stdout}{result.stderr}")
    return deb


def make_deb(
    folder: Path,
    name: str,
    files: dict[str, Content] | None = None,
    *,
    version: str = "1",
    depends: str = "",
    **scripts: str,
) -> Path:
    """<name>_<version>.deb in `folder`. `scripts` maps a control file (postinst, triggers...) to its whole text, the
    #! line of a script included."""
    tree = folder / f"{name}_{version}-tree"
    write_files(tree, files)
    write_files(tree / "DEBIAN", scripts)
    return _build(tree, folder / f"{name}_{version}.deb", version, depends)


def write_source(
    folder: Path,
    binary: str,
    *,
    areas: dict[str, str] | None = None,
    patch_files: dict[str, str] | None = None,
    checksums: dict[str, list[str]] | None = None,
) -> None:
    """The part of a source folder that tools/maintscripts.py reads: debian/<binary>.d/, patches/, data/ and lib/. The
    table of the own files gets its row for every .replace line."""
    (folder / "debian" / binary).mkdir(parents=True)
    write_files(folder / "debian" / f"{binary}.d", areas)
    write_files(folder / "patches", patch_files)
    rows = sorted((path, sha256) for path, known in (checksums or {}).items() for sha256 in known)
    table = "# test\n" + "".join(f"{path}\t{sha256}\tota:test\n" for path, sha256 in rows)
    own_files = "# test\n"
    for name, text in (areas or {}).items():
        for line in text.splitlines() if name.endswith(".replace") else ():
            columns = line.split()
            if len(columns) > 2 and not line.startswith("#"):
                own_files += "\t".join((binary, columns[0], columns[2], "-")) + "\n"
    write_files(folder, {maintscripts.CHECKSUMS: table, maintscripts.OWN_FILES: own_files})
    (folder / "lib").symlink_to(LIB)


# A unit that a small source package ships.
UNIT = "[Unit]\nDescription=x\n[Service]\nExecStart=/bin/true\n[Install]\nWantedBy=multi-user.target\n"
SOURCE_FILES = {
    "control": """\
Source: caramos-qa
Section: misc
Priority: optional
Maintainer: Test <test@example.org>
Standards-Version: 4.6.2
Build-Depends: debhelper-compat (= 13)
Rules-Requires-Root: no

Package: BINARY
Architecture: all
Depends: ${misc:Depends}, ${caramos:Depends}
Recommends: ${caramos:Recommends}
Description: fake
""",
    "changelog": """\
caramos-qa (1) UNRELEASED; urgency=medium

  * Test.

 -- Test <test@example.org>  Sun, 20 Dec 2026 10:00:00 +0700
""",
    "copyright": "Files: *\nCopyright: C\nLicense: GPL-3+\n",
    "source/format": "3.0 (native)\n",
}


def whole_source(
    folder: Path,
    binary: str,
    *,
    areas: dict[str, str],
    patch_files: dict[str, str] | None = None,
    payload: dict[str, Content] | None = None,
) -> None:
    """A source package of one binary, version 1, with the real lib/, tools/ and debian/rules."""
    write_source(folder, binary, areas=areas, patch_files=patch_files)
    (folder / "lib").unlink()
    for name in ("lib", "tools"):
        shutil.copytree(PACKAGE_DIR / name, folder / name)
    write_files(folder / "payload" / binary, payload)
    write_files(folder / "debian", {name: text.replace("BINARY", binary) for name, text in SOURCE_FILES.items()})
    shutil.copy(PACKAGE_DIR / "debian/rules", folder / "debian/rules")
    (folder / "debian/rules").chmod(0o755)


def buildpackage(folder: Path) -> subprocess.CompletedProcess[str]:
    """dpkg-buildpackage as on Launchpad's builder, which has no home folder; the .deb files come next to `folder`."""
    env = {"PATH": os.environ["PATH"], "HOME": "/sbuild-nonexistent", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
    command = ["dpkg-buildpackage", "-us", "-uc", "-b"]
    return subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, check=False)


def composed_deb(
    folder: Path,
    name: str,
    files: dict[str, Content] | None = None,
    *,
    version: str = "1",
    checksums: dict[str, list[str]] | None = None,
    areas: dict[str, str] | None = None,
    patch_files: dict[str, str] | None = None,
    editions: str = "Cinnamon Xfce",
) -> Path:
    """<name>_<version>.deb whose scripts tools/maintscripts.py composed from the real lib/.

    `checksums` is its known-checksums.tsv (target path -> sha256 values); `areas` maps `20-x.patches`,
    `20-x.postinst`... to their text; `patch_files` maps `<name>/<series>/<file name>.patch` to its text.
    """
    source = folder / f"{name}_{version}-source"
    write_source(source, name, areas=areas, patch_files=patch_files, checksums=checksums)
    tree = source / "debian" / name
    write_files(tree, files)
    maintscripts.install(source, name, tree, editions=editions)
    substvars = (source / f"debian/{name}.substvars").read_text(encoding="utf-8")
    relations = dict(re.findall(r"^caramos:(\w+)=(.*)$", substvars, re.MULTILINE))
    return _build(tree, folder / f"{name}_{version}.deb", version, relations["Depends"], relations["Recommends"])


def repacked(deb: Path, folder: Path, later: str, change: Callable[[Path], None] = lambda tree: None) -> Path:
    """The same package in `folder`, `later` behind its version, after `change` was at work in its unpacked tree."""
    tree = folder / f"{deb.stem}-tree"
    subprocess.run(["dpkg-deb", "-R", str(deb), str(tree)], check=True)
    change(tree)
    control = tree / "DEBIAN/control"
    text = control.read_text(encoding="utf-8")
    control.write_text(re.sub(r"^(Version: .*)$", rf"\g<1>{later}", text, flags=re.MULTILINE), encoding="utf-8")
    target = folder / deb.name
    command = ["dpkg-deb", "--root-owner-group", "-Znone", "-b", str(tree), str(target)]
    subprocess.run(command, check=True, capture_output=True)
    shutil.rmtree(tree)
    return target


def add_points(tree: Path, points: str) -> None:
    """`points` at the top of each script of an unpacked package."""
    for name in SCRIPTS:
        script = tree / "DEBIAN" / name
        first, _, rest = script.read_text(encoding="utf-8").partition("\n")
        script.write_text(f"{first}\n{points}{rest}", encoding="utf-8")


def recomposed(deb: Path, package: str, folder: Path, later: str, *without: str, points: str = "") -> Path:
    """repacked(), with the scripts composed again from the source: without the .hide, .replace and .patches lines of
    these targets, and with `points`. For a package that debhelper adds nothing to."""
    source = folder / "source"
    (source / "debian").mkdir(parents=True)
    for name in ("data", "lib", "series", "debian/changelog", "debian/copyright.d"):
        (source / name).symlink_to(PACKAGE_DIR / name)
    shutil.copytree(PACKAGE_DIR / "patches", source / "patches")
    shutil.copytree(PACKAGE_DIR / f"debian/{package}.d", source / f"debian/{package}.d")
    areas = [file for file in (source / f"debian/{package}.d").iterdir() if file.suffix in DIVERTING]
    for path in without:
        dropped = 0
        for area in areas:
            text = area.read_text(encoding="utf-8")
            for line in re.findall(rf"^(?:\S+ )?{re.escape(path)} .*\n", text, re.MULTILINE):
                dropped += 1
                area.write_text(text.replace(line, ""), encoding="utf-8")
                if area.suffix == ".patches":
                    for file in (source / "patches" / line.split()[0]).glob(f"*/{Path(path).name}.*"):
                        file.unlink()
        if dropped != 1:
            raise ValueError(f"{package} has {dropped} lines for {path}")

    def compose_again(tree: Path) -> None:
        shutil.rmtree(tree / maintscripts.PATCHES_DIR, ignore_errors=True)  # not every package has patches
        for name in (*SCRIPTS, "triggers"):
            (tree / "DEBIAN" / name).unlink(missing_ok=True)
        maintscripts.install(source, package, tree)
        add_points(tree, points)

    return repacked(deb, folder, later, compose_again)


def usurper(deb: Path, folder: Path) -> Path:
    """qa-other, with the same files as `deb` and no scripts. When it is installed with --force-overwrite, the package
    has no file left: dpkg lets it disappear, without a prerm, and tells its postrm so."""

    def change(tree: Path) -> None:
        for name in (*SCRIPTS, "triggers", "conffiles"):
            (tree / "DEBIAN" / name).unlink(missing_ok=True)
        control = tree / "DEBIAN/control"
        text = control.read_text(encoding="utf-8")
        control.write_text(re.sub(r"^Package: .*$", "Package: qa-other", text, flags=re.MULTILINE), encoding="utf-8")

    return repacked(deb, folder, "", change)


def failpoints(deb: Path, folder: Path) -> Path:
    """The same package, as <name>_<version>-failpoints.deb in `folder`, that can fail or be killed at a chosen point.

    FakeRoot.dpkg chooses it: fail_at="preinst" (the last thing the preinst does is to fail), "kill" (it kills dpkg
    instead: a power cut), "unpack" (dpkg stops in the middle of the unpack), "postinst" (it fails before anything else
    on `configure`), or kill_at=n (dpkg and the script are killed before the n-th mv, cp, rm, ln, patch,
    deb-systemd-helper or dpkg-divert --add or --remove of all its scripts). Without them it behaves like `deb`. No released
    script has any of this.

    What kill_at does not do: only dpkg, the script and the processes between it and the command die, so the other side
    of a pipe goes on, and with it its next command; and a command that sh does not run by its bare name is not
    counted (find -exec, xargs, sh -c, /bin/mv, `command dpkg-divert`, a program that changes files itself).
    """
    tree = folder / f"{deb.stem}-failpoints-tree"
    subprocess.run(["dpkg-deb", "-R", str(deb), str(tree)], check=True)
    control = tree / "DEBIAN"
    package = re.search(r"^Package: (.*)$", (control / "control").read_text(encoding="utf-8"), re.MULTILINE)[1]
    for script in SCRIPTS:
        path = control / script
        text = path.read_text(encoding="utf-8") if path.exists() else "#!/bin/sh\nset -e\n"
        first, _, rest = text.partition("\n")
        if first != "#!/bin/sh":
            raise ValueError(f"{deb.name}: {script} starts with {first!r}: failpoints() knows only #!/bin/sh")
        points = {"preinst": PREINST_POINTS, "postinst": POSTINST_POINT}.get(script, "")
        path.write_text(f"{first}\n{points}{FAILPOINTS}{rest}", encoding="utf-8")
        path.chmod(0o755)
    # For fail_at="unpack": dpkg finds the same file in another package.
    qa_file = f"usr/share/caramos-qa/{package}"
    write_files(tree, {qa_file: "x\n"})
    with (control / "md5sums").open("a", encoding="utf-8") as md5sums:
        md5sums.write(f"{hashlib.md5((tree / qa_file).read_bytes()).hexdigest()}  {qa_file}\n")
    target = folder / f"{deb.stem}-failpoints.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(tree), str(target)], check=True, capture_output=True)
    shutil.rmtree(tree)
    return target
