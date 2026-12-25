#!/usr/bin/python3 -I
"""Do CaramOS's reference copies still match the files Mint and Ubuntu ship today? (TC-ID-08, design 4.1.1 and 7)

caramos-branding, caramos-settings-common and caramos-settings-xfce put the original of other packages' files back
(/etc/issue, os-release, Mint's GRUB file, ...). They look for a copy whose md5 is the one dpkg has recorded, in
/usr/share/caramos/originals/<Mint release>/<path>, and without one they only write a log line. So each new content of
such a file needs a new copy. This check reads the newest packages of Mint and Ubuntu and names every file that has no
copy yet (COPIES). It also looks at six files that have no copy, but that CaramOS counts on (EXAMINED).

    python3 -I tools/qa/original_copies_check.py [--add] [--packages DIR]
        [--mirror http://packages.linuxmint.com] [--dist zena]
        [--ubuntu-mirror http://archive.ubuntu.com/ubuntu]

--dist is the codename of a Mint that CaramOS is built for (caramos_ota/series.py). Its Ubuntu series says which
copies count: those of payload/ and of series/<codename>/payload/ (packages/caramos-desktop/series/README.md).
--add writes each file without a copy to its place, originals/<release>/<path> of the CaramOS package that needs it
(below series/<codename>/ for a later series than the first), from the packages it has just checked. <release> is the number in Mint's os-release, 22.3; where that folder has an
older copy of the file, the next free one of 22.3.1, 22.3.2, ... An old copy stays: a machine without the update needs
it.
--packages DIR reads the .deb files of DIR instead of the two archives.

Everything comes from signed indexes. Mint: mint_archive.py (gpgv with keys/linuxmint-archive.gpg on Release, each
Packages.gz against Release), then each .deb against the SHA256 in Packages. Ubuntu: apt-get itself, with lists and
settings of its own in an empty temporary folder, so neither the lists nor the settings of the machine it runs on count
(ubuntu_debs()). The packages are never unpacked or run: their files are read from the archive in memory.

The report starts with one "Index: ..." line per index read, with its date. Exit 0: every file has a copy, or is as
expected. Exit 1: one line per file that is not, "<package> <version> <path>: md5 <md5>, no reference copy" or another
reason, then where --add would write the copies. Exit 2, with one "error: ..." line: a package could not be fetched or
read (a failed download, a bad signature, a wrong checksum, an index of Mint, or of Ubuntu's -updates or -security, that
is too old). Any other error is a bug, and it exits 2 as well, with its traceback. Exit 2 turns the daily run red and
opens no issue.
"""

from __future__ import annotations

import argparse
import datetime
import email.utils
import hashlib
import io
import itertools
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import traceback
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple, TypeVar


def _exit_red(kind: type[BaseException], value: BaseException, tb: object) -> None:
    """sys.excepthook when run as a script: a crash turns the daily run red (exit 2), never into an issue (exit 1)."""

    traceback.print_exception(kind, value, tb)  # type: ignore[arg-type]
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(2)


if __name__ == "__main__":
    sys.excepthook = _exit_red  # set before the imports below, so that a crash while importing exits 2 too

HERE = Path(__file__).resolve().parent
OTA = HERE.parents[1] / "packages/caramos-ota/usr/lib/python3/dist-packages"
for _folder in (OTA, HERE):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))  # python3 -I leaves the script's own directory out of sys.path

import mint_archive  # noqa: E402
from caramos_ota import series as series_table  # noqa: E402

FIRST = series_table.ALL[0].ubuntu  # its files are those outside series/
PACKAGE_DIR = HERE.parents[1] / "packages/caramos-desktop"
ORIGINALS = "usr/share/caramos/originals"  # below payload/<CaramOS package>/
USER_AGENT = "original-copies-check/1"
UBUNTU_KEYRING = Path("/usr/share/keyrings/ubuntu-archive-keyring.gpg")  # of the package ubuntu-keyring
# Neither archive writes an expiry date into its indexes. Older ones than these are refused, or a mirror that stands
# still would say "nothing changed" for ever. Ubuntu signs -updates and -security again almost every day.
UPDATES_MAX_AGE_DAYS = 30
# Mint signed the indexes of all its supported releases again in one run on both runs we could see (20/06/2026 and
# 18/12/2026). From 2019 to 22/12/2026 the days on which its pool got a new .deb (8,395 files) are at most 61 days apart
# (11/02 to 13/04/2026). For zena's own packages alone the longest gap is 128 days, counted too long: files that Mint has
# replaced since are not in the index any more.
MINT_MAX_AGE_DAYS = 180


class Copy(NamedTuple):
    """A file whose original CaramOS puts back."""

    package: str  # whose file it is
    path: str
    binary: str  # the CaramOS package that ships the copies
    edition: str = ""  # ending of the release folder, for a path with another content on each edition


BRANDING, COMMON, XFCE = "caramos-branding", "caramos-settings-common", "caramos-settings-xfce"
RING_LOGO = "/usr/share/icons/hicolor/scalable/apps/linuxmint-logo-ring-symbolic.svg"
COPIES: tuple[Copy, ...] = (
    Copy("base-files", "/usr/lib/os-release", BRANDING),
    Copy("base-files", "/etc/lsb-release", BRANDING),
    Copy("base-files", "/etc/issue", BRANDING),
    Copy("base-files", "/etc/issue.net", BRANDING),
    Copy("mint-info-cinnamon", "/etc/linuxmint/info", BRANDING, "-cinnamon"),
    Copy("mint-info-xfce", "/etc/linuxmint/info", BRANDING, "-xfce"),
    Copy("ubuntu-system-adjustments", "/etc/default/grub.d/50_linuxmint.cfg", BRANDING),
    Copy("mint-artwork", "/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf", BRANDING),
    Copy("mint-artwork", RING_LOGO, BRANDING),
    Copy("systemd-zram-generator", "/etc/systemd/zram-generator.conf", COMMON),
    Copy("nemo-data", "/usr/share/nemo/actions/change-background.nemo_action", XFCE),
)

# The line caramos-branding writes back into /etc/default/grub (debian/caramos-branding.d/20-boot.line-back).
GRUB_LINE = "GRUB_DISTRIBUTOR=`( . /etc/os-release; echo ${NAME:-Ubuntu} ) 2>/dev/null || echo Ubuntu`"
GRUB_LINES = {"noble": GRUB_LINE, "resolute": "GRUB_DISTRIBUTOR=`( . /etc/os-release && echo ${NAME} )`"}
# Where Mint's tool puts Mint's logo. caramos-branding's 20-caramos.overwrite repeats these destinations character by
# character, so that CaramOS's logo wins; one it does not know gets Mint's.
_PNG_NAMES = ("distributor-logo", "gnome-main-menu", "start-here")
LOGO_DESTINATIONS: tuple[str, ...] = (
    *(f"/usr/share/icons/*/{n}x{n}/places/{name}.png" for n in (16, 22, 24, 32, 48) for name in _PNG_NAMES),
    "/usr/share/icons/*/scalable/places/distributor-logo.svg",
    "/usr/share/icons/*/scalable/places/start-here.svg",
)


def _skel_reasons(text: str) -> list[str]:
    # CaramOS leaves these two files alone, because Ubuntu's do not name Mint.
    return ["has the word mint"] if re.search(r"\bmint\b", text, re.IGNORECASE) else []


def _grub_reasons(text: str, series: str = FIRST) -> list[str]:
    lines = [line for line in text.splitlines() if line.startswith("GRUB_DISTRIBUTOR=")]
    if lines == [GRUB_LINES[series]]:
        return []
    return [f"the GRUB_DISTRIBUTOR line is now: {' | '.join(lines)}" if lines else "no GRUB_DISTRIBUTOR line any more"]


def _logo_reasons(text: str) -> list[str]:
    # As mint-adjust.py reads the file: lines of two words; a line counts by its destination, whatever its place.
    found = [words[1] for words in map(str.split, text.splitlines()) if len(words) == 2]
    new = [f"new destination {path}" for path in dict.fromkeys(found) if path not in LOGO_DESTINATIONS]
    return new + [f"destination {path} is gone" for path in LOGO_DESTINATIONS if path not in found]


# caramos-settings-common puts its check in front of the first (50-menu.replace). Cinnamon's menus run the second.
UNINSTALL, MENU_UNINSTALL = "/usr/bin/mint-remove-application", "/usr/bin/cinnamon-remove-application"


def _menu_uninstall_reasons(target: str) -> list[str]:
    if os.path.join("/usr/bin", target) == UNINSTALL:
        return []
    return [f"no link to {UNINSTALL} any more, so \"Uninstall\" in the Start menu goes past CaramOS's check"]


# (package, path, what is wrong with its text, or with the target of MENU_UNINSTALL, a link): files without a copy that CaramOS counts on.
EXAMINED: tuple[tuple[str, str, Callable[[str], list[str]]], ...] = (
    ("bash", "/etc/skel/.bashrc", _skel_reasons),
    ("bash", "/etc/skel/.profile", _skel_reasons),
    ("grub2-common", "/usr/share/grub/default/grub", _grub_reasons),
    ("mint-artwork", "/usr/share/linuxmint/adjustments/15-mint-logos.overwrite", _logo_reasons),
    ("mint-common", UNINSTALL, lambda text: []),  # it is there, and a file
    ("mint-common", MENU_UNINSTALL, _menu_uninstall_reasons),
)
UBUNTU = ("systemd-zram-generator", "bash", "grub2-common")  # the others are Mint's
# Ubuntu 26.04's systemd-zram-generator has no file in /etc, so there is nothing to put back.
NOT_IN = {"noble": (), "resolute": ("/etc/systemd/zram-generator.conf",)}


def copies_for(series: str) -> tuple[Copy, ...]:
    """The rows of COPIES that a series has."""

    return tuple(copy for copy in COPIES if copy.path not in NOT_IN[series])


def packages_of(series: str) -> tuple[str, ...]:
    """Whose files are read for a series."""

    return tuple(dict.fromkeys([copy.package for copy in copies_for(series)] + [row[0] for row in EXAMINED]))


class CheckError(Exception):
    """A package that could not be fetched or read."""


class Finding(NamedTuple):
    line: str
    copy: Copy | None = None  # set when a new copy, with content, is what is missing
    content: bytes = b""


def _run(command: list[str], **options) -> bytes:
    """stdout of command; when it fails, a CheckError with its name and its error lines, on one line."""

    result = subprocess.run(command, capture_output=True, check=False, **options)
    if result.returncode:
        lines = result.stderr.decode("utf-8", "replace").splitlines()
        errors = [line for line in lines if line.startswith("E: ")] or lines[-1:]
        raise CheckError(f"{' '.join(command[:2])}: {' '.join(errors) or f'exit status {result.returncode}'}")
    return result.stdout


Item = TypeVar("Item")


def _newer(left: str, right: str) -> bool:
    result = subprocess.run(["dpkg", "--compare-versions", left, "gt", right], capture_output=True, check=False)
    if result.returncode not in (0, 1):
        raise CheckError(f"dpkg cannot compare the versions {left} and {right}")
    return result.returncode == 0


def _newest(items: Iterable[tuple[str, Item]]) -> tuple[str, Item] | None:
    """The (version, item) with the highest version, as dpkg orders them."""

    best = None
    for item in items:
        if best is None or _newer(item[0], best[0]):
            best = item
    return best


def _print_index(archive: str, suite: str, date: str, more: str = "") -> None:
    """One line of the report on the index of suite. The workflow leaves these lines out when it asks whether a report
    is new, by their first word, because the dates change almost every day."""

    print(f"Index: {archive} {suite}, {date}{more}", flush=True)


def mint_debs(
    folder: Path,
    mirror: str,
    name: str,
    fetch: Callable[[str], bytes],
    verify: Callable[[bytes, bytes, Path], str],
    packages: tuple[str, ...],
) -> list[str]:
    """Write the newest .deb of each of the packages that Mint's signed dist name carries to folder. Returns the packages
    Mint does not carry. Prints the date of the index, and refuses one that is older than MINT_MAX_AGE_DAYS.

    A package of UBUNTU is taken from Mint when Mint has one: Mint only builds an Ubuntu package again to replace it."""

    signed = mint_archive.dist(mirror, name, fetch, verify=verify)
    date = signed.fields.get("Date", "")
    try:
        age = datetime.datetime.now(datetime.timezone.utc) - email.utils.parsedate_to_datetime(date)
    except (TypeError, ValueError) as exc:  # no date, or one without a time zone
        raise CheckError(f"Mint's {name} index has no date that can be read: {date!r}") from exc
    _print_index("Mint", name, date, f", signed by {signed.signer}")
    if age > datetime.timedelta(days=MINT_MAX_AGE_DAYS):
        raise CheckError(f"Mint's {name} index is of {date}, more than {MINT_MAX_AGE_DAYS} days ago")
    stanzas = [stanza for text in signed.packages.values() for stanza in mint_archive.stanzas(text)]
    missing = []
    for package in packages:
        newest = _newest((stanza["Version"], stanza) for stanza in stanzas if stanza.get("Package") == package)
        if newest is None:
            missing.append(package)
            continue
        filename = newest[1]["Filename"]
        data = fetch(f"{mirror}/{filename}")
        digest = hashlib.sha256(data).hexdigest()
        if digest != newest[1].get("SHA256", "").lower():
            raise CheckError(f"{filename}: SHA256 {digest} is not the one in Packages")
        (folder / f"{package}.deb").write_bytes(data)
    lost = [package for package in missing if package not in UBUNTU]
    if lost:
        raise CheckError(f"{', '.join(lost)} is in none of Mint's Packages files")
    return missing


def ubuntu_debs(folder: Path, packages: list[str], mirror: str, series: str, keyring: Path) -> None:
    """apt-get download of packages into folder, the newest of series, -updates and -security.

    apt checks the whole chain: InRelease against keyring, each Packages against InRelease, each .deb against Packages.
    It works in an empty folder of its own (APT_CONFIG), where it first fetches the lists. So it needs no root, and the
    machine's own lists (none, or old ones), sources, pins and installed packages change nothing. An archive that is
    unsigned, signed by another key, damaged or out of reach is an error, not a warning, and so is an index of -updates
    or -security older than UPDATES_MAX_AGE_DAYS. The dates of the indexes are printed."""

    with tempfile.TemporaryDirectory(prefix="original-copies-apt-") as temp:
        root = Path(temp)
        for name in ("apt.conf.d", "preferences.d", "sources.list.d"):
            (root / "etc/apt" / name).mkdir(parents=True)
        for name in ("var/lib/apt/lists/partial", "var/cache/apt/archives/partial"):
            (root / name).mkdir(parents=True)
        (root / "status").touch()
        (root / "apt.conf").write_text(
            f'Dir "{root}";\n'
            f'Dir::State::status "{root}/status";\n'
            'APT::Architecture "amd64";\n'
            'APT::Architectures { "amd64"; };\n'
            'APT::Sandbox::User "root";\n'  # run as root, apt would drop to a user who cannot enter this folder
            'APT::Update::Error-Mode "any";\n'
            'Acquire::AllowInsecureRepositories "false";\n'
            'Acquire::Languages "none";\n'
            'Acquire::Retries "3";\n',
            encoding="utf-8",
        )
        source = f"Types: deb\nURIs: {mirror}\nComponents: main universe\nSigned-By: {keyring}\n"
        (root / "etc/apt/sources.list.d/ubuntu.sources").write_text(
            f"{source}Suites: {series}\n\n"
            f"{source}Suites: {series}-updates {series}-security\n"
            f"Valid-Until-Max: {UPDATES_MAX_AGE_DAYS * 86400}\n",
            encoding="utf-8",
        )
        env = dict(os.environ, APT_CONFIG=str(root / "apt.conf"), LC_ALL="C")
        _run(["apt-get", "update"], cwd=folder, env=env)
        indexes = [path.read_text(encoding="utf-8") for path in (root / "var/lib/apt/lists").glob("*_InRelease")]
        fields = [dict(re.findall(r"^(Suite|Date): (.*)$", index, re.MULTILINE)) for index in indexes]
        for index in sorted(fields, key=lambda index: index["Suite"]):
            _print_index("Ubuntu", index["Suite"], index["Date"])
        _run(["apt-get", "download", *packages], cwd=folder, env=env)


def newest_debs(folder: Path, packages: tuple[str, ...]) -> dict[str, tuple[str, Path]]:
    """package -> (version, .deb) of the newest .deb of each of the packages in folder."""

    found: dict[str, list[tuple[str, Path]]] = {}
    for deb in sorted(folder.glob("*.deb")):
        text = _run(["dpkg-deb", "-f", str(deb), "Package", "Version"]).decode("utf-8")
        fields = dict(line.split(": ", 1) for line in text.splitlines())
        found.setdefault(fields["Package"], []).append((fields["Version"], deb))
    missing = [package for package in packages if package not in found]
    if missing:
        raise CheckError(f"no .deb of {', '.join(missing)}")
    return {package: _newest(found[package]) for package in packages}  # type: ignore[misc]


def read_files(deb: Path) -> dict[str, bytes]:
    """path -> content of the regular files of deb that COPIES or EXAMINED name, and the target of the link
    MENU_UNINSTALL. Nothing is unpacked."""

    wanted = {copy.path for copy in COPIES} | {path for _, path, _ in EXAMINED}
    found = {}
    with tarfile.open(fileobj=io.BytesIO(_run(["dpkg-deb", "--fsys-tarfile", str(deb)]))) as archive:
        for member in archive:
            path = "/" + member.name.removeprefix("./")
            if path in wanted and member.isreg():
                found[path] = archive.extractfile(member).read()  # type: ignore[union-attr]
            elif path == MENU_UNINSTALL and member.issym():
                found[path] = member.linkname.encode()
    return found


def _own(series: str) -> str:
    """Where in the source a series has the files that are only its own: series/<codename>/, but for the first."""

    return "" if series == FIRST else f"series/{series}/"


def copies_of(copy: Copy, package_dir: Path, release: str = "*", series: str = FIRST) -> list[Path]:
    """The reference copies of copy in the packages of a series, of one release folder or of all."""

    return sorted(path for own in dict.fromkeys(("", _own(series)))
                  for path in (package_dir / own / "payload" / copy.binary / ORIGINALS).glob(f"{release}{copy.path}"))


def check(versions: dict[str, str], files: dict[str, dict[str, bytes]], package_dir: Path,
          series: str = FIRST) -> list[Finding]:
    """A Finding per file (package -> path -> content) that has no reference copy, or is not what CaramOS counts on."""

    findings = []
    for package, path, copy, reasons in [
        *((copy.package, copy.path, copy, None) for copy in copies_for(series)),
        *((package, path, None, reasons) for package, path, reasons in EXAMINED),
    ]:
        where = f"{package} {versions[package]} {path}"
        content = files[package].get(path)
        if content is None:
            findings.append(Finding(f"{where}: not a file of this package any more"))
        elif copy is not None:
            md5 = hashlib.md5(content).hexdigest()
            if md5 not in (hashlib.md5(known.read_bytes()).hexdigest() for known in copies_of(copy, package_dir, series=series)):
                findings.append(Finding(f"{where}: md5 {md5}, no reference copy", copy, content))
        else:
            more = (series,) if reasons is _grub_reasons else ()
            findings += [Finding(f"{where}: {reason}") for reason in reasons(content.decode("utf-8", "replace"), *more)]
    return findings


def new_copies(findings: list[Finding], os_release: bytes, dist: str, package_dir: Path,
               series: str = FIRST) -> dict[str, bytes]:
    """place below package_dir -> content of the copies that findings miss. All go to one release: the number in Mint's
    os_release (dist when it has none), or that with .1, .2, ... when one of the files has an older copy there."""

    missing = [finding for finding in findings if finding.copy]
    number = re.search(rb'^VERSION_ID="?(\d+(?:\.\d+)*)"?$', os_release, re.MULTILINE)
    release = number[1].decode() if number else dist
    choices = (
        {f"{_own(series)}payload/{copy.binary}/{ORIGINALS}/{name}{copy.edition}{copy.path}": content
         for _, copy, content in missing}
        for name in itertools.chain([release], (f"{release}.{count}" for count in itertools.count(1)))
    )
    return next(places for places in choices if not any((package_dir / place).exists() for place in places))


def main(
    argv: list[str] | None = None,
    package_dir: Path = PACKAGE_DIR,
    fetch: Callable[[str], bytes] | None = None,
    verify: Callable[[bytes, bytes, Path], str] = mint_archive.gpgv,
    ubuntu_keyring: Path = UBUNTU_KEYRING,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--add", action="store_true", help="write the missing copies to their places")
    parser.add_argument("--packages", metavar="DIR", type=Path, help="read the .deb files of DIR, no archive")
    parser.add_argument("--mirror", default="http://packages.linuxmint.com")
    parser.add_argument("--dist", default="zena", choices=[series.mint for series in series_table.ALL])
    parser.add_argument("--ubuntu-mirror", default="http://archive.ubuntu.com/ubuntu")
    args = parser.parse_args(argv)
    series = next(series.ubuntu for series in series_table.ALL if series.mint == args.dist)
    packages = packages_of(series)
    fetch = fetch or (lambda url: mint_archive.fetch(url, USER_AGENT))

    with tempfile.TemporaryDirectory(prefix="original-copies-") as temp:
        folder = args.packages or Path(temp)
        try:
            if not args.packages:
                from_ubuntu = mint_debs(folder, args.mirror.rstrip("/"), args.dist, fetch, verify, packages)
                if from_ubuntu:
                    ubuntu_debs(folder, from_ubuntu, args.ubuntu_mirror, series, ubuntu_keyring)
            debs = newest_debs(folder, packages)
            versions = {package: version for package, (version, _) in debs.items()}
            files = {package: read_files(deb) for package, (_, deb) in debs.items()}
            findings = check(versions, files, package_dir, series)
            os_release = files["base-files"].get("/usr/lib/os-release", b"")
            missing = new_copies(findings, os_release, args.dist, package_dir, series)
        except (*mint_archive.BROKEN_DOWNLOAD, mint_archive.ReleaseError, CheckError, tarfile.TarError) as exc:
            print(f"error: {str(exc) or type(exc).__name__}", file=sys.stderr)
            return 2

    if args.add:
        for place, content in missing.items():
            target = package_dir / place
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            target.chmod(0o644)
            print(f"added packages/caramos-desktop/{place}")
        findings, missing = [finding for finding in findings if not finding.copy], {}
    for finding in findings:
        print(finding.line)
    if missing:
        print("The new copies go here (--add writes them):")
        for place in missing:
            print(f"  packages/caramos-desktop/{place}")
    if findings:
        return 1
    listed = ", ".join(f"{package} {version}" for package, version in versions.items())
    print(f"{len(copies_for(series))} files have their reference copy and {len(EXAMINED)} are as expected: {listed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())  # an exception exits 2 through _exit_red
