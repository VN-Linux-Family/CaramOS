"""APT/dpkg operations and migration update detection for CaramOS OTA."""

from __future__ import annotations

import contextlib
import glob
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from .constants import (APT_NONINTERACTIVE_OPTIONS, DPKG_LOCK_TIMEOUT_SECONDS, DPKG_NONINTERACTIVE_OPTIONS, EXIT_APT,
                        EXIT_APT_BUSY, NONINTERACTIVE_ENV, PPA_PATTERN)
from . import package_scripts
from .errors import OtaError
from .logging_utils import current_log_file, log_error, log_info, log_warn, now_iso, print_fail, print_ok
from .manifest import manifest_for_plan, resolve_update_plan, version_entries, version_only_update
from caramos_ota_update.desktop import applies_here
from caramos_ota_update.registry import version_lt
from .models import Manifest, ReleaseInfo, UpdatePackage
from .state import save_state


def run_command(args: list[str], *, capture: bool = False, allow_fail: bool = False,
                env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    log_info("Running: " + " ".join(args) + (f" (in {cwd})" if cwd is not None else ""))
    stdout_target: Any = subprocess.PIPE if capture else None
    active_log = None if capture else current_log_file()
    # What the command says on stderr goes into the log; without one, where this program's own errors go (the journal).
    with active_log.open("a", encoding="utf-8") if active_log else contextlib.nullcontext() as log_handle:
        stderr_target: Any = subprocess.PIPE if capture else log_handle
        result = subprocess.run(args, check=False, text=True, stdout=stdout_target, stderr=stderr_target, env=env,
                                cwd=cwd)
    if result.returncode != 0 and not allow_fail:
        raise subprocess.CalledProcessError(result.returncode, args, output=result.stdout, stderr=result.stderr)
    return result


APT_SOURCES_LIST = Path("/etc/apt/sources.list")
APT_SOURCES_DIR = Path("/etc/apt/sources.list.d")


def disable_cdrom_sources() -> None:
    source_files = [APT_SOURCES_LIST]
    if APT_SOURCES_DIR.exists():
        source_files.extend(sorted(APT_SOURCES_DIR.glob("*.list")))
    for source_file in source_files:
        try:
            if not source_file.exists() or not source_file.is_file():
                continue
            original = source_file.read_text(encoding="utf-8")
            changed = False
            updated_lines: list[str] = []
            for line in original.splitlines(keepends=True):
                stripped = line.lstrip()
                if stripped.startswith("deb cdrom:") or stripped.startswith("deb-src cdrom:"):
                    updated_lines.append("# disabled by caramos-ota: " + line)
                    changed = True
                else:
                    updated_lines.append(line)
            if not changed:
                continue
            backup = source_file.with_suffix(source_file.suffix + ".caramos-ota.bak")
            if not backup.exists():
                backup.write_text(original, encoding="utf-8")
            source_file.write_text("".join(updated_lines), encoding="utf-8")
            log_info(f"Disabled cdrom APT source entries in {source_file}")
        except OSError as exc:
            log_error(f"Failed to inspect APT source file {source_file}: {exc}")


# apt's messages in English, which failed_sources() and candidate_version() read, whatever the system language:
# on a Vietnamese system apt-cache policy says "Ứng cử:", not "Candidate:".
APT_ENV_OVERRIDES = {"LC_ALL": "C.UTF-8"}


def english_environment() -> dict[str, str]:
    environment = {name: value for name, value in os.environ.items() if name != "LANGUAGE"}
    environment.update(APT_ENV_OVERRIDES)
    return environment
FAILED_FETCH_RE = re.compile(r"^[EW]: Failed to fetch (\S+)")
# "The repository 'https://x noble Release' does not have a Release file", and "Repository 'https://x noble InRelease'
# changed its 'Label' value from 'A' to 'B'": a source whose owner renamed it on Launchpad.
REPOSITORY_RE = re.compile(r"^[EW]: (?:The repository|Repository) '(\S+)")
# The end of a fetched URL: /dists/<suite>/..., or the file of a flat repository ("https://x ./").
INDEX_PATH_RE = re.compile(r"(/dists/.*|(/\.)?/(In)?Release(\.gpg)?|(/\.)?/Packages(\.\w+)?)$")


def _source_files() -> list[Path]:
    files = [APT_SOURCES_LIST]
    if APT_SOURCES_DIR.is_dir():
        files.extend(sorted(APT_SOURCES_DIR.glob("*.list")) + sorted(APT_SOURCES_DIR.glob("*.sources")))
    return [path for path in files if path.is_file()]


def _base_uri(text: str) -> str:
    """https://github.io/./InRelease or "https://github.io ./" -> https://github.io (the URI of the source)."""

    uri = text.split()[0] if text.split() else text
    return INDEX_PATH_RE.sub("", uri).rstrip("/")


def failed_sources(output: str) -> list[str]:
    """The source URIs apt-get update could not fetch, from its E:/W: lines."""

    found: list[str] = []
    for line in output.splitlines():
        line = line.strip()
        match = REPOSITORY_RE.match(line) or FAILED_FETCH_RE.match(line)
        if match:
            uri = _base_uri(match.group(1))
            if uri and uri not in found:
                found.append(uri)
    return found


def source_files_mentioning(uri: str) -> list[str]:
    files = []
    for path in _source_files():
        try:
            if uri in path.read_text(encoding="utf-8", errors="ignore"):
                files.append(str(path))
        except OSError:
            continue
    return files


def _append_to_log(text: str) -> None:
    log_file = current_log_file()
    if log_file is not None and text.strip():
        with contextlib.suppress(OSError), log_file.open("a", encoding="utf-8") as handle:
            handle.write(text if text.endswith("\n") else text + "\n")


# apt-get update takes /var/lib/apt/lists/lock and stops at once when another program holds it: DPkg::Lock::Timeout
# covers dpkg's lock only (apt 2.7). The Update Center then said its check had failed with an error and offered to ask
# VNLF, while Linux Mint's Update Manager was installing updates (ticket H-1272: "E: Could not get lock
# /var/lib/apt/lists/lock. It is held by process 7603 (aptk)"). It now waits as long as apt waits for dpkg's lock.
LISTS_LOCK_WAIT_SECONDS = DPKG_LOCK_TIMEOUT_SECONDS
LISTS_LOCK_RETRY_SECONDS = 5
# What apt and dpkg say when they give up, at the beginning of a line of their own. While apt waits, it says "Waiting for
# cache lock: Could not get lock", which means nothing once it got the lock. dpkg 1.23 names the program that has it.
LOCK_LINE = re.compile(r"^(?:E: Could not get lock |E: Unable to lock directory |E: Unable to acquire the dpkg frontend lock"
                       r"|E: Unable to lock the administration directory .* is another process using it"
                       r"|dpkg: error: dpkg (?:frontend|database) lock was locked by )", re.MULTILINE)
PACKAGE_FAILED = re.compile(r"^dpkg: error processing ", re.MULTILINE)
LOCK_HOLDER = re.compile(r"held by process (\d+) \(([^)]*)\)")


def lock_held(output: str) -> bool:
    """apt or dpkg stopped because another program held its lock. When dpkg names a package that failed, it had the lock
    itself: the same words are then those of an apt or dpkg that the package's script ran, and come at every try."""

    return LOCK_LINE.search(output) is not None and not PACKAGE_FAILED.search(output)


def apt_busy_exit(output: str = "") -> None:
    """Stop with EXIT_APT_BUSY: another program installs or updates software, which is not an error."""

    holder = LOCK_HOLDER.search(output)
    who = f" (process {holder.group(1)}, {holder.group(2)})" if holder else ""
    print(f"Error: Another program is installing or updating software{who}.")
    print("Wait until it finishes, then try again.")
    print(f"Log: {current_log_file()}")
    log_error(f"APT or dpkg is busy: another program holds its lock{who}")
    raise SystemExit(EXIT_APT_BUSY)


# A repository whose Label changed (its owner renamed a PPA on Launchpad) failed apt-get update as a whole, and with it
# every CaramOS update, until someone answered apt's question by hand. Only the label: a change of Origin or Suite
# still stops that repository, as apt means it to.
ACCEPT_LABEL_CHANGE = ("-o", "Acquire::AllowReleaseInfoChange::Label=true")


def _apt_get_update(extra: list[str], wait_seconds: float | None = None) -> subprocess.CompletedProcess[str]:
    args = ["apt-get", "update", "-qq", *ACCEPT_LABEL_CHANGE, *extra]
    log_info("Running: " + " ".join(args))
    deadline = time.monotonic() + (LISTS_LOCK_WAIT_SECONDS if wait_seconds is None else wait_seconds)
    waiting = False
    while True:
        result = subprocess.run(args, check=False, text=True, capture_output=True, env=english_environment())
        if result.returncode == 0 or not lock_held(result.stderr or "") or time.monotonic() >= deadline:
            break
        if not waiting:
            waiting = True
            log_info("apt-get update waits: another program holds APT's lock")
            print("Waiting for another program that is installing software...", flush=True)
        time.sleep(LISTS_LOCK_RETRY_SECONDS)
    _append_to_log((result.stdout or "") + (result.stderr or ""))
    return result


def update_caramos_sources() -> bool:
    """apt-get update of the CaramOS PPA alone, leaving the other package lists as they are."""

    one_line: list[str] = []
    deb822: list[Path] = []
    for path in _source_files():
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if PPA_PATTERN not in text:
            continue
        if path.suffix == ".sources":
            deb822.append(path)
        else:
            one_line.extend(line for line in text.splitlines()
                            if PPA_PATTERN in line and not line.lstrip().startswith("#"))
    if not one_line and not deb822:
        return False
    with tempfile.TemporaryDirectory(prefix="caramos-ota-apt.") as folder:
        source_list = Path(folder) / "caramos.list"
        source_list.write_text("".join(line + "\n" for line in one_line), encoding="utf-8")
        parts = Path(folder) / "sources.list.d"
        parts.mkdir()
        for path in deb822:
            shutil.copyfile(path, parts / path.name)
        result = _apt_get_update(["-o", f"Dir::Etc::SourceList={source_list}", "-o", f"Dir::Etc::SourceParts={parts}",
                                  "-o", "APT::Get::List-Cleanup=0"])
    return result.returncode == 0


NO_SPACE = "No space left on device"
# Less room than this on a drive that an update writes to: an install that failed there failed for want of room.
FULL_BYTES = 100 * 1024 * 1024


def drive_full(statvfs=os.statvfs) -> bool:
    """A drive that apt and dpkg write to has next to no room left."""

    for path in ("/", "/var/lib/apt/lists", "/var/cache/apt/archives", "/var/lib/dpkg"):
        try:
            info = statvfs(path)
        except OSError:
            continue
        if info.f_bavail * info.f_frsize < FULL_BYTES:
            return True
    return False


def say_drive_full() -> None:
    """The Update Center knows this line (DRIVE_FULL in caramos_ota_notifier.app)."""

    print("Error: The drive is full.")
    print("Free some room, then try again.")
    log_error("The drive is full")


def unreachable_ppa() -> None:
    """The CaramOS PPA could not be fetched: stop, so the check counts as failed. systemd tries it again an hour later,
    and the Update Center says it could not check (UNREACHABLE in caramos_ota_notifier.app)."""

    print("Error: Could not reach the CaramOS update server (ppa.launchpadcontent.net).")
    print("Check the internet connection; on a company network, that address must be allowed.")
    print(f"Log: {current_log_file()}")
    log_error("apt-get update could not fetch the CaramOS PPA")
    raise SystemExit(EXIT_APT)


LISTS = Path("/var/lib/apt/lists")
_SHA256_LINE = re.compile(r"^ [0-9a-f]{64} +(\d+) (\S+)$", re.MULTILINE)


def _damaged_list(path: Path, size: int | None) -> bool:
    """The list has another size than its InRelease names (None: it names none), or zeros in place of its text."""

    with path.open("rb") as handle:
        return size not in (None, os.fstat(handle.fileno()).st_size) or handle.read(1) == b"\0"


def drop_damaged_lists(lists: Path | None = None) -> list[str]:
    """Remove the package lists that a power cut left empty or cut off; their names. apt never fetches such a list again
    while its source has nothing newer: the computer then finds no CaramOS update, and a caramos-ota that the same cut
    left half installed cannot be repaired, for as long as nothing new is on the PPA. An empty list can be right (a PPA
    without packages for this architecture), so each one is held against the size that its own InRelease names."""

    lists = lists or LISTS
    dropped = []
    for release in sorted(lists.glob("*_InRelease")):
        try:
            text = release.read_text(encoding="utf-8", errors="replace")
            prefix = release.name.removesuffix("InRelease")
            sizes = {name.replace("/", "_"): int(size) for size, name in _SHA256_LINE.findall(text)}
            # Empty or cut off itself: apt would call its source unsigned for ever. Then its lists go with it: nothing says
            # whether they are whole, and beside an empty list apt fails with "Hash Sum mismatch" at every try.
            whole = text.rstrip().endswith("-----END PGP SIGNATURE-----")
            damaged = [path for path in lists.glob(f"{glob.escape(prefix)}*_Packages")
                       if not whole or _damaged_list(path, sizes.get(path.name.removeprefix(prefix)))]
            if not whole:
                damaged.append(release)
            for path in damaged:
                path.unlink(missing_ok=True)
                dropped.append(path.name)
        except OSError as error:
            log_warn(f"Could not look at the package list {release.name}: {error}")
    if dropped:
        log_warn(f"Damaged package lists removed, they are fetched again: {', '.join(dropped)}")
    return dropped


# The PPA answered and has nothing for this series: "E: The repository '<PPA> resolute Release' does not have a Release
# file.", or a fetch of its index that the server answered with 404. That is a trial version before the first upload of
# its series, or the hours between the last test build and the release (caramos_ota/trial.py).
NO_RELEASE_RE = re.compile(r"^[EW]: The repository '\S+ \S+ Release' does not have a Release file")
NOT_FOUND_RE = re.compile(r"^[EW]: Failed to fetch \S+\s+404\b")


def nothing_for_this_series(output: str) -> bool:
    """Every line of apt-get update that names the CaramOS PPA says that it has nothing for this series, and some
    such line is there: the server was reached. The CaramOS PPA only: when other archives say the same, the network in
    between answers for all of them (a proxy, a portal), and it stays a failure."""

    ours = others = 0
    for line in output.splitlines():
        line = line.strip()
        if not (REPOSITORY_RE.match(line) or FAILED_FETCH_RE.match(line)):
            continue
        answered = NO_RELEASE_RE.match(line) or NOT_FOUND_RE.match(line)
        if PPA_PATTERN in line:
            if not answered:
                return False
            ours += 1
        elif answered:
            others += 1
    return ours > 0 and others == 0


def apt_update() -> None:
    print_ok("Updating package index...")
    disable_cdrom_sources()
    drop_damaged_lists()
    result = _apt_get_update([])
    failed = failed_sources(result.stderr or "")
    ppa_failed = any(PPA_PATTERN in uri for uri in failed)
    if result.returncode == 0 and not ppa_failed:
        log_info("apt-get update completed")
        return
    if NO_SPACE in (result.stderr or "") and (failed or result.returncode != 0):
        # apt reports it as a download that failed, the CaramOS PPA's too: the network is fine.
        say_drive_full()
        print(f"Log: {current_log_file()}")
        raise SystemExit(EXIT_APT)
    if ppa_failed and nothing_for_this_series(result.stderr or ""):
        # Not a computer without a connection: the update server answered. The check goes on, and finds nothing new.
        print("Warning: The CaramOS update server has no updates for this version yet.")
        log_warn("The CaramOS PPA has nothing for this series yet; the check goes on without it")
        for uri in failed:
            if PPA_PATTERN not in uri:
                log_warn(f"Skipped a software source that could not be updated: {uri}")
        return
    if ppa_failed:
        # apt-get update ends with 0 when a source cannot be reached at all (no network, a name that does not
        # resolve, a firewall), with only a warning; it then keeps the old CaramOS list. Up to 1.5.0 the check
        # went on with that list and found nothing new, every day.
        unreachable_ppa()
    # A source added by hand or by another program that no longer works (a moved repository, a typo, a
    # captive portal) fails apt-get update as a whole, though the other lists are fresh. The CaramOS update
    # only needs the CaramOS PPA: refresh it alone and go on.
    if failed and update_caramos_sources():
        for uri in failed:
            files = source_files_mentioning(uri)
            where = f" (in {', '.join(files)})" if files else ""
            log_warn(f"Skipped a software source that could not be updated: {uri}{where}")
        print("Warning: some software sources that are not part of CaramOS could not be updated; "
              "the CaramOS update goes on.")
        log_info("apt-get update completed for the CaramOS repository")
        return
    if lock_held(result.stderr or ""):
        apt_busy_exit(result.stderr or "")
    print("Error: Failed to update package index.")
    print("Check your network connection and repository configuration.")
    print(f"Log: {current_log_file()}")
    log_error("apt-get update failed")
    raise SystemExit(EXIT_APT)


def installed_version(package: str) -> str:
    result = run_command(["dpkg-query", "-W", "-f=${Version}", package], capture=True, allow_fail=True)
    return (result.stdout or "").strip() if result.returncode == 0 else ""


# dpkg states of a package it started to install or remove and could not finish: half-installed,
# unpacked, half-configured (the second letter of ${db:Status-Abbrev}).
UNFINISHED_STATES = frozenset("HUF")
# Packages CaramOS installs whose broken maintainer script a newer version replaces: Lotus 3.5.6's postinst
# had a syntax error, and the half-configured package failed every later apt-get install (ticket H-1100).
REPAIRABLE_BY_UPGRADE = ("fcitx5-lotus",)


def package_status(package: str) -> tuple[str, str]:
    """(${db:Status-Abbrev}, ${Version}) of an installed package, ("", "") when dpkg does not know it."""

    result = run_command(["dpkg-query", "-W", "-f=${db:Status-Abbrev}|${Version}", package], capture=True,
                         allow_fail=True)
    if result.returncode != 0 or "|" not in (result.stdout or ""):
        return "", ""
    status, version = (result.stdout or "").split("|", 1)
    return status.strip(), version.strip()


def is_installed(package: str, version: str = "") -> bool:
    status, installed = package_status(package)
    return status.startswith("ii") and (not version or installed == version)


def broken_packages() -> list[str]:
    """Packages dpkg could not finish installing, which every apt-get install tries to configure again."""

    result = run_command(["dpkg-query", "-W", "-f=${binary:Package} ${db:Status-Abbrev}\n"], capture=True,
                         allow_fail=True)
    broken = []
    for line in (result.stdout or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and len(parts[1]) >= 2 and parts[1][1] in UNFINISHED_STATES:
            broken.append(parts[0].split(":")[0])
    return broken


def repairable_packages() -> list[str]:
    """REPAIRABLE_BY_UPGRADE packages left unfinished for which APT has another version."""

    found = []
    for package in REPAIRABLE_BY_UPGRADE:
        status, installed = package_status(package)
        if len(status) >= 2 and status[1] in UNFINISHED_STATES:
            candidate = candidate_version(package)
            if candidate and candidate not in ("(none)", installed):
                found.append(package)
    return found


def candidate_version(package: str) -> str:
    result = run_command(["apt-cache", "policy", package], capture=True, allow_fail=True, env=english_environment())
    for line in (result.stdout or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("Candidate:"):
            return stripped.split(":", 1)[1].strip()
    return ""


def version_ge(left: str, right: str) -> bool:
    return run_command(["dpkg", "--compare-versions", left, "ge", right], allow_fail=True).returncode == 0


def detect_updates(
    release_info: ReleaseInfo,
    state: dict[str, Any],
    *,
    persist_ledger: bool = True,
    persist_state: bool = True,
) -> tuple[Manifest, list[UpdatePackage]]:
    """Detect pending migration IDs, including same-release migrations."""

    try:
        plan = resolve_update_plan(release_info, persist_ledger=persist_ledger)
        manifest = manifest_for_plan(plan, release_info)
    except OtaError as exc:
        print(str(exc))
        log_error("Migration registry parse failed")
        raise SystemExit(exc.exit_code)

    # Only what changes this edition is an update (Cinnamon's calendar is not one on the Xfce edition). The runner
    # records the other edition's migrations as done with the next update of this one. Up to 1.5.2-0caramos7 they
    # counted when nothing else waited: every Cinnamon computer showed Xfce's "notifications at the bottom right" as
    # an update, and with automatic updates on its users were told "CaramOS was updated" for it. The same for a change
    # only some computers have something to do with ("if_installed": Phòng máy's Veyon upgrades, desktop.applies_here).
    updates = [
        UpdatePackage(
            name=item.title,
            current_version="",
            available_version="",
            description=item.summary,
            required=False,
            name_en=item.title_en,
            description_en=item.summary_en,
        )
        for item in plan.migrations
        if applies_here(item)
    ]
    target_newer = version_lt(release_info.version, manifest.release)
    if target_newer and not updates:
        updates.append(version_only_update(release_info.version, manifest.release))
    if updates:
        state["available_update"] = {
            "detected_at": now_iso(),
            "release": manifest.release,
            "to_version": manifest.release,
            "manifest_source": manifest.source,
            "current_version": release_info.version,
            "from_version": release_info.version,
            "channel": manifest.channel,
            "severity": manifest.severity,
            "size": manifest.size,
            "size_en": manifest.size_en,
            "title": manifest.title,
            "summary": manifest.summary,
            "title_en": manifest.title_en,
            "summary_en": manifest.summary_en,
            "release_notes_vi": manifest.release_notes_vi,
            "release_notes_en": manifest.release_notes_en,
            "migration_ids": [item.migration_id for item in plan.migrations],
            "packages": [update.__dict__ for update in updates],
            # What each hotfix in between changes (release_metadata), a row each in the Update Center.
            "version_entries": version_entries(release_info.version, manifest.release),
        }
    else:
        state["available_update"] = None
    if persist_state:
        save_state(state)
    log_info(
        f"Migration update detection complete: {len(plan.migrations)} pending migration(s); "
        f"target {manifest.release}; available={bool(updates)}"
    )
    return manifest, updates


def noninteractive_environment() -> dict[str, str]:
    """This environment, with debconf and ucf asking nothing (constants.NONINTERACTIVE_ENV)."""

    return {**os.environ, **NONINTERACTIVE_ENV}


def apt_get(*arguments: str) -> list[str]:
    """An apt-get command whose dpkg asks nothing about configuration files (ticket H-1207, constants)."""

    return ["apt-get", *APT_NONINTERACTIVE_OPTIONS, *arguments]


def install_packages(packages: list[str], *, no_remove: bool = False, reinstall: bool = False,
                     downloaded_only: bool = False, fix_broken: bool = False, options: tuple[str, ...] = ()) -> bool:
    """apt-get install; with no_remove, apt-get stops instead of removing a package. reinstall: also a package whose
    version is the installed one (--reinstall); downloaded_only: only with the files apt already has (--no-download);
    fix_broken: what apt-get --fix-broken does, and then `packages` is empty. options: more of apt-get's own, which win
    over those of apt_get() (own_apps.py's daily upgrade uses both)."""

    flags = ["--yes", "--no-remove"] if no_remove else ["--yes"]
    flags += [flag for flag, wanted in (("--reinstall", reinstall), ("--no-download", downloaded_only),
                                        ("--fix-broken", fix_broken)) if wanted]
    if fix_broken and packages:
        raise ValueError("apt-get --fix-broken install is given no package")
    try:
        run_command(apt_get("install", *flags, *options, "--", *packages), env=noninteractive_environment())
        return True
    except subprocess.CalledProcessError:
        return False


# The last way in for caramos-ota (design 4.1.3): when apt refuses every install because other packages are broken,
# its next version still has to go in, or the fix for them can never come. Nothing here uses the newer modules
# (unfinished, rollout, release_packages): a mistake in them can still be corrected by an update.
#
# While dependencies are broken apt adds nothing that the command does not name, and dpkg --install of a file whose
# dependency is unpacked but not configured leaves the file unpacked too. With --force-depends it goes in, which is
# safe for what the installed version of the same package needs too: the version that runs lives with it. caramos-ota's
# Depends are frozen from 1.7.0 (packages/caramos-desktop/tests/test_apt_repair.py), so nothing is new for it.
CLAUSE_RE = re.compile(r"^(?P<name>[a-z0-9][a-z0-9+.-]*)(?::(?P<arch>[a-z0-9-]+))?"
                       r"(?:\s*\(\s*(?P<operator><<|<=|=|>=|>>|<|>)\s*(?P<version>[^\s)]+)\s*\))?$")
OPERATORS = {"<<": "lt", "<=": "le", "=": "eq", ">=": "ge", ">>": "gt", "<": "le", ">": "ge"}


def relation_clauses(text: str) -> list[str]:
    """The clauses of a Depends field, each with its spaces evened out: "a (>= 1) | b", "c"."""

    clauses = []
    for clause in text.split(","):
        words = " ".join(clause.split())
        words = words.replace("( ", "(").replace(" )", ")")
        if words:
            clauses.append(" | ".join(part.strip() for part in words.split("|")))
    return clauses


def _alternative_met(alternative: str) -> bool:
    """A package of that name is fully installed ("ii") at a version that meets the relation. A name that another
    package only provides does not count."""

    match = CLAUSE_RE.match(alternative.strip())
    if match is None:
        return False
    status, installed = package_status(match["name"])
    if not status.startswith("ii") or not installed:
        return False
    if not match["operator"]:
        return True
    return run_command(["dpkg", "--compare-versions", installed, OPERATORS[match["operator"]], match["version"]],
                       allow_fail=True).returncode == 0


def install_file(deb: Path, name: str, version: str) -> bool:
    """Install one .deb with dpkg when apt cannot; whether dpkg says it is installed ("ii") at `version` afterwards.

    Only what the file needs and the installed version of the same package does not is looked at: each such clause of
    its Pre-Depends and Depends must be met by a fully installed package, or nothing is done."""

    fields = run_command(["dpkg-deb", "--showformat=${Pre-Depends}, ${Depends}", "-W", str(deb)], capture=True,
                         allow_fail=True)
    if fields.returncode != 0:
        log_warn(f"{deb.name} cannot be read (dpkg-deb, exit code {fields.returncode})")
        return False
    has = run_command(["dpkg-query", "-W", "-f=${Pre-Depends}, ${Depends}", name], capture=True, allow_fail=True)
    known = set(relation_clauses(has.stdout or "")) if has.returncode == 0 else set()
    missing = [clause for clause in relation_clauses(fields.stdout or "")
               if clause not in known and not any(_alternative_met(part) for part in clause.split("|"))]
    if missing:
        log_warn(f"{name} {version} not installed with dpkg: it needs {', '.join(missing)}")
        return False
    log_info(f"Installing {name} {version} with dpkg alone")
    run_command(["dpkg", "--force-depends", *DPKG_NONINTERACTIVE_OPTIONS, "--install", str(deb)], allow_fail=True,
                env=noninteractive_environment())
    return is_installed(name, version)


def deb_file_name(name: str, version: str) -> str:
    """The name apt-get download gives the file: an epoch's colon is %3a."""

    return f"{name}_{version.replace(':', '%3a')}_all.deb"


def install_alone(name: str, version: str) -> bool:
    """apt-get download of exactly that version, checked by apt against the PPA's signed lists, then install_file.
    Whether it is installed afterwards."""

    try:
        with tempfile.TemporaryDirectory(prefix="caramos-ota-download.") as folder:
            where = Path(folder)
            result = run_command(["apt-get", "download", "--", f"{name}={version}"], allow_fail=True,
                                 env=english_environment(), cwd=where)
            deb = where / deb_file_name(name, version)
            if result.returncode != 0 or not deb.is_file() or deb.is_symlink():
                log_warn(f"apt-get download {name}={version} did not give {deb.name} "
                         f"(exit code {result.returncode})")
                return False
            return install_file(deb, name, version)
    except OSError as error:
        log_warn(f"{name} {version} not installed with dpkg: {error}")
        return False


def remove_package(package: str) -> bool:
    return run_command(apt_get("remove", "--yes", "--", package), allow_fail=True,
                       env=noninteractive_environment()).returncode == 0


def downgrade_package(package: str, old_version: str) -> bool:
    return run_command(apt_get("install", "--yes", "--allow-downgrades", "--", f"{package}={old_version}"),
                       allow_fail=True, env=noninteractive_environment()).returncode == 0


def repair_dpkg() -> bool:
    return run_command(["dpkg", "--configure", "-a", *DPKG_NONINTERACTIVE_OPTIONS], allow_fail=True,
                       env=noninteractive_environment()).returncode == 0


# Set once this check has run dpkg --configure -a: in the environment, because the restart after the self-update
# (cli.py) goes on with the same check.
CONFIGURED_ENV = "CARAMOS_OTA_DPKG_CONFIGURED"


def configure_once() -> None:
    """dpkg --configure -a, once in a check: it runs the script of every unconfigured package again, a driver that
    builds for minutes and then fails among them."""

    if os.environ.get(CONFIGURED_ENV):
        log_info("dpkg --configure -a has run in this check already")
        return
    os.environ[CONFIGURED_ENV] = "1"
    repair_dpkg()


DPKG_UPDATES = Path("/var/lib/dpkg/updates")
DPKG_LOCKS = (Path("/var/lib/dpkg/lock-frontend"), Path("/var/lib/dpkg/lock"))


def dpkg_interrupted(updates: Path | None = None) -> bool:
    """dpkg stopped in the middle of its work: the computer was turned off, or a shutdown stopped the program that ran
    it. dpkg's journal is then left in /var/lib/dpkg/updates as files named by number, and APT, which looks at the same
    files, refuses every install with "dpkg was interrupted, you must manually run 'dpkg --configure -a'" until someone
    does: no update, no App Center install (tickets H-1218, H-1221)."""

    try:
        return any(entry.name.isdigit() for entry in (updates or DPKG_UPDATES).iterdir())
    except OSError:
        return False


def finish_interrupted_dpkg() -> bool:
    """dpkg --configure -a when dpkg was interrupted, asking nothing, as every dpkg run of the OTA; whether dpkg is
    usable afterwards. While another dpkg runs, its journal is there too, but it holds dpkg's lock, and
    dpkg --configure -a would fail at once: nothing was interrupted then, and nothing is done."""

    from . import auto_update

    if not dpkg_interrupted():
        return True
    if auto_update.apt_busy(DPKG_LOCKS):
        log_info("Another program is installing software at this moment; dpkg has nothing to finish")
        return False
    log_warn("dpkg was interrupted (the computer was turned off or shut down while it installed): "
             "finishing its work first with dpkg --configure -a")
    print("Finishing an install that was interrupted (dpkg --configure -a)...")
    os.environ[CONFIGURED_ENV] = "1"
    if repair_dpkg() and not dpkg_interrupted():
        log_info("dpkg finished the interrupted work")
        return True
    log_warn("dpkg could not finish the interrupted work; the installs that follow may fail")
    return False


def mend_package_scripts() -> bool:
    """Repair the scripts of outside packages that fail on CaramOS, and finish a package dpkg left unfinished because
    of them (package_scripts.py): WPS Office half-configured failed every apt-get run (ticket H-1252). Whether all of
    them are installed now."""

    try:
        changed = package_scripts.repair()
    except OSError as exc:
        log_warn(f"could not repair package scripts: {exc}")
        return False
    for path in changed:
        log_info(f"repaired {path}: it failed for a user folder name with spaces")
    ok = True
    for package in package_scripts.PACKAGES:
        status, _version = package_status(package)
        if len(status) < 2 or status[1] not in UNFINISHED_STATES:
            continue
        print(f"Finishing the install of {package}...")
        log_info(f"{package} is not fully installed; finishing it with dpkg --configure")
        if run_command(["dpkg", "--configure", *DPKG_NONINTERACTIVE_OPTIONS, package], allow_fail=True,
                       env=noninteractive_environment()).returncode == 0:
            log_info(f"{package} is installed")
        else:
            log_warn(f"dpkg could not finish {package}")
            ok = False
    return ok

def repair_apt(*, download: bool = True) -> bool:
    """download=False: apt finishes what it can with the files that are here, and brings no package."""

    return run_command(apt_get(*([] if download else ["--no-download"]), "--fix-broken", "install", "--yes"),
                       allow_fail=True, env=noninteractive_environment()).returncode == 0


def print_repair_result(ok: bool, success_message: str, failure_message: str) -> None:
    if ok:
        print_ok(success_message)
        log_info(success_message)
    else:
        print_fail(failure_message)
        log_error(failure_message)
