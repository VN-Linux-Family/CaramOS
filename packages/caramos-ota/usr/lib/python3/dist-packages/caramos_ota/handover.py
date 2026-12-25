"""What a CaramOS 1.x computer needs for the handover to the packages, and whether it may go now (design 4.5).

The handover step (a timestamp migration whose id ends with STEP, added with the release HANDOVER_RELEASE) moves a
computer from the migrations to the caramos-desktop packages. Before anything changes, check() answers, in this order:
 1. the edition, Cinnamon or Xfce on the series of CaramOS 1.x (series.migrations); anything else is a HandoverError;
 2. the CaramOS PPA's source: switched off or gone → Wait("ppa-disabled");
 3. the rollout row of HANDOVER_RELEASE, never of the release that carries the step; a handover that has begun
    (begun()) is finished whatever the row says (H13);
 4. the versions on the PPA: not there yet, older than HANDOVER_RELEASE or newer than this caramos-ota lists →
    Wait("not-published", <package>);
 5. the set (choose_set): every package of it by name (set_names), without `caramos-desktop-<edition>` when the
    metapackage would bring back an app somebody removed or cannot go in at all (H4); a held package that the set has
    to bring in or change → Wait("held", "<names>");
 6. a read-only /boot → Wait("disk", "/boot read-only") (H18); one on which dpkg can replace no file
    (boot_without_links()) → Wait("boot-fat", "/boot has no hard links");
 7. room on the disks → Wait("disk", "<mount> <MiB>") (diskspace.detail).
A Wait carries a code of auto_update.REASONS; its detail never leaves the computer. Every apt-get call here simulates,
with --no-install-recommends: nothing is installed in this module, and nothing has changed when it raises.

It also keeps the record that the installation has begun (BEGUN), which the start-up path and the step read.

Nothing that caramos_ota.cli loads at its start imports this module: the step and the automatic update import it
inside the call, so a broken one never stops the self-update that brings its fix.
"""

from __future__ import annotations

import ast
import errno
import json
import os
import re
import tempfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from caramos_ota_update import seed
from caramos_ota_update.ledger import fsync_directory, replace_file

from . import auto_update, diskspace, own_apps, release_packages, rollout, series, trial
from .apt import candidate_version, english_environment, run_command
from .constants import PPA_PATTERN, RELEASE_FILE, STATE_DIR
from .logging_utils import log_info, log_warn
from .notices import version_key
from .ppa_source import READ_BY_APT

# The end of the handover migration's id; its migration.py holds HANDOVER_RELEASE.
STEP = "_hand_over_to_packages"
RELEASE_NAME = "HANDOVER_RELEASE"

EDITIONS = ("cinnamon", "xfce")
INFO = Path("etc/linuxmint/info")
OS_RELEASE = (Path("etc/os-release"), Path("usr/lib/os-release"))
SOURCES_LIST = Path("etc/apt/sources.list")
SOURCES_DIR = Path("etc/apt/sources.list.d")
# The address of the PPA as a whole: PPA_PATTERN is also the beginning of the test PPA's (caram-os-test).
ADDRESS = re.compile(re.escape(PPA_PATTERN) + r"(?=/|\s|$)")
# A trial version takes its updates from the test PPA (caramos_ota.trial, series/README.md): there that is the
# CaramOS source, and the PPA too, for the last test build that brings the release back to it.
TRIAL_ADDRESS = re.compile(re.escape(PPA_PATTERN) + r"(?:-test)?(?=/|\s|$)")
# What apt reads as "no" in a deb822 field (apt-pkg's StringToBool).
NO = frozenset({"no", "false", "without", "off", "disable", "0"})
ON, OFF, MISSING = "on", "off", "missing"

ENGINE = "caramos-ota"
ARTWORK = "caramos-artwork"
COMMON = "caramos-settings-common"
BRANDING = "caramos-branding"
# caramos-settings-xfce breaks an old one, so the handover upgrades it; no package needs it.
PLUGIN = "xfce4-caramos-plugin"
# GTK 3 programs give back the memory they freed. The ISO of 1.7.0 installs it by name on Xfce, the edition for 2 GB
# computers; 1.x did not have it, and no package needs it.
TRIM = "caramos-gtk-trim"
NEW_ON_THE_ISO = {"xfce": (TRIM,)}
NO_RECOMMENDS = ("--no-install-recommends",)
ALLOW_HELD = ("--allow-change-held-packages",)
BOOT_READ_ONLY = "/boot read-only"
BOOT_NO_LINKS = "/boot has no hard links"

# Written before apt starts and deleted after the done marker (Tasks 4, 5, 11). World-readable: the Update Center
# runs as the person.
BEGUN = STATE_DIR / "handover-begun"
BEGUN_SCHEMA = 1

# The second letter of ${db:Status-Abbrev} of a package dpkg did not finish (half-installed, unpacked,
# half-configured, triggers awaited or pending); a third letter R: it wants a reinstall.
UNFINISHED = frozenset("HUFWt")
# The second letter of a package that is not on the computer: not installed, or only its configuration files.
ABSENT = frozenset("nc")


class HandoverError(Exception):
    """A real error, in words for the log. Nothing has changed when this module raises it."""


@dataclass(frozen=True)
class Wait:
    """The handover waits; reason is a code of auto_update.REASONS. detail stays on the computer."""

    reason: str
    detail: str = ""


@dataclass(frozen=True)
class Set:
    """What the handover installs. asked: name=version for apt-get, of every package of set_names(), and of those that
    are new on the edition's ISO (NEW_ON_THE_ISO); installs: what apt would put in or change, by name, only what is
    still missing; without_meta: the set without caramos-desktop-<edition>."""

    edition: str
    asked: tuple[str, ...]
    installs: Mapping[str, str]
    without_meta: bool


# The step -------------------------------------------------------------------------------------------------------


def step_in(plan: Any) -> Any:
    """The handover's MigrationDescriptor in a migration plan, None when the plan has none."""

    for item in plan.migrations:
        if item.migration_id.endswith(STEP):
            return item
    return None


def release_of_step(step: Any) -> str:
    """HANDOVER_RELEASE of the step, read from its migration.py with ast, never by running it."""

    path = Path(step.module_path)
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, ValueError) as error:
        raise HandoverError(f"cannot read {RELEASE_NAME} of {step.migration_id}: {error}") from error
    value: object = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names = [node.target.id]
        else:
            continue
        if RELEASE_NAME in names:
            value = node.value.value if isinstance(node.value, ast.Constant) else None
    if not isinstance(value, str) or not rollout.RELEASE.fullmatch(value):
        raise HandoverError(f"{step.migration_id}: {RELEASE_NAME} is not a CaramOS release ({value!r})")
    return value


# The computer ---------------------------------------------------------------------------------------------------


def _inside(root: Path, relative: Path) -> Path:
    """root/relative, its own symlink followed inside root (/etc/os-release → /usr/lib/os-release)."""

    path = root / relative
    for _ in range(16):
        if not path.is_symlink():
            return path
        target = os.readlink(path)
        path = root / target.lstrip("/") if target.startswith("/") else path.parent / target
    raise OSError(f"too many links at {root / relative}")


def _values(root: Path, relative: Path, key: str) -> list[str]:
    """The values of every `key=` line of a KEY=VALUE file, read as leniently as caramos_edition_guard
    (packages/caramos-desktop/lib/edition.sh): a byte order mark, CRLF, spaces around `=`, double, single or no
    quotes. Empty values are left out; a file that is not there or cannot be read has none."""

    try:
        text = _inside(root, relative).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    line_re = re.compile(rf"^[ \t]*{key}[ \t]*=[ \t]*(.*?)[ \t]*$")
    found = []
    for line in text.removeprefix("\ufeff").splitlines():
        match = line_re.match(line.rstrip("\r"))
        if not match:
            continue
        value = match[1]
        if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
            value = value[1:-1].strip(" \t")
        if value:
            found.append(value)
    return found


def _states(names: Iterable[str], root: Path = Path("/")) -> dict[str, tuple[str, str]]:
    """name → (${db:Status-Abbrev}, ${Version}) of the names dpkg knows, from one dpkg-query; architecture dropped."""

    names = sorted(set(names))
    if not names:
        return {}
    args = ["dpkg-query"]
    if Path(root) != Path("/"):
        args.append(f"--admindir={Path(root) / 'var/lib/dpkg'}")
    # dpkg-query exits 1 when it does not know one of the names, and still prints the others.
    result = run_command([*args, "-W", "-f=${binary:Package}|${db:Status-Abbrev}|${Version}\\n", *names],
                         capture=True, allow_fail=True)
    if result.returncode not in (0, 1):
        raise OSError(f"dpkg-query failed (exit code {result.returncode})")
    found: dict[str, tuple[str, str]] = {}
    for line in (result.stdout or "").splitlines():
        parts = line.split("|")
        if len(parts) == 3:
            found.setdefault(parts[0].split(":")[0], (parts[1].rstrip(), parts[2].strip()))
    return found


def _present(status: tuple[str, str] | None) -> bool:
    """On the computer: installed, or dpkg began to install it and did not finish."""

    return status is not None and len(status[0]) >= 2 and status[0][1] not in ABSENT


def _unfinished(status: tuple[str, str] | None) -> bool:
    return status is not None and (status[0][1:2] in UNFINISHED or status[0][2:3] == "R")


def edition(root: Path = Path("/")) -> str:
    """edition_here() of a computer that can be handed over; HandoverError for one on another base, LMDE too."""

    codenames = [value.lower() for value in _values(root, OS_RELEASE[0], "UBUNTU_CODENAME")] or \
        [value.lower() for value in _values(root, OS_RELEASE[1], "UBUNTU_CODENAME")]
    base = codenames[-1] if codenames else ""
    handed_over = [item.ubuntu for item in series.ALL if item.migrations]
    if base not in handed_over:
        raise HandoverError(f"this computer is not based on Ubuntu {' or '.join(handed_over)} "
                            f"(UBUNTU_CODENAME={base or 'none'}): CaramOS cannot hand it over")
    return edition_here(root)


def edition_here(root: Path = Path("/")) -> str:
    """"cinnamon" or "xfce" (H7), on CaramOS 2.x too: another edition named in /etc/linuxmint/info is refused; else, when
    only one of mint-info-cinnamon and mint-info-xfce is there, that one (caramos-ota's identity writer names Cinnamon on
    every computer that has it); else the file's line. HandoverError when neither says one."""

    named = _values(root, INFO, "EDITION")
    ours = [value.lower() for value in named if value.lower() in EDITIONS]
    if named and not ours:
        raise HandoverError(f'/etc/linuxmint/info says EDITION="{named[-1]}": CaramOS has packages for Cinnamon and '
                            "Xfce only")
    try:
        states = _states((f"mint-info-{name}" for name in EDITIONS), root)
    except OSError as error:
        raise HandoverError(f"cannot tell the edition: {error}") from error
    present = [name for name in EDITIONS if _present(states.get(f"mint-info-{name}"))]
    if len(present) == 1:
        return present[0]
    if ours:
        return ours[-1]
    raise HandoverError("neither /etc/linuxmint/info nor a mint-info package says Cinnamon or Xfce")


def _list_on(text: str, address: re.Pattern[str] = ADDRESS) -> bool:
    """A one-line source file: an enabled `deb` line of the PPA."""

    for line in text.split("\n"):
        words = line.split()
        if words and words[0] == "deb" and address.search(line):
            return True
    return False


def _stanzas_on(text: str, address: re.Pattern[str] = ADDRESS) -> bool:
    """A deb822 source file: a stanza of type deb with the PPA's address that is not switched off. Only an empty line
    ends a stanza, as for apt (2.8.4); a line with a space does not."""

    for stanza in re.split(r"\n\r?\n", text):
        fields: dict[str, str] = {}
        key = ""
        for line in stanza.split("\n"):
            if line.startswith("#"):
                continue
            if line[:1] in (" ", "\t") and key:
                fields[key] += " " + line.strip()
            elif ":" in line:
                key, _, value = line.partition(":")
                key = key.strip().lower()
                fields[key] = value.strip()
        if ("deb" in fields.get("types", "").split() and address.search(fields.get("uris", ""))
                and fields.get("enabled", "yes").strip().lower() not in NO):
            return True
    return False


def source_state(root: Path = Path("/")) -> str:
    """"on" when apt reads an enabled source of the CaramOS PPA; "off" when a source names it but is switched off
    (Enabled: no, a commented line, a file apt does not read such as *.sources.disabled); "missing" else. On a trial
    version the test PPA counts as well: it is where that computer's updates come from."""

    folder = root / SOURCES_DIR
    files = [root / SOURCES_LIST]
    try:
        files += sorted(folder.iterdir()) if folder.is_dir() else []
    except OSError:
        pass
    address = TRIAL_ADDRESS if trial.number(root) else ADDRESS
    found = False
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not address.search(text):
            continue
        found = True
        if path != files[0] and READ_BY_APT.fullmatch(path.name) is None:
            continue
        if _stanzas_on(text, address) if path.name.endswith(".sources") else _list_on(text, address):
            return ON
    return OFF if found else MISSING


def boot_read_only(root: Path = Path("/")) -> bool:
    """/boot is there and cannot be written: a read-only mount says no to root too. caramos-branding writes the boot
    menu's theme there and would stop in its preinst (H18)."""

    boot = root / "boot"
    return boot.is_dir() and not os.access(boot, os.W_OK)


def boot_without_links(root: Path = Path("/")) -> bool:
    """/boot is on a file system where a file has one name only: FAT, an EFI partition that somebody mounts at /boot.
    dpkg gives every file that it replaces a second name first, and caramos-branding brings the boot menu's theme of
    1.x anew: it could never be unpacked, and apt would refuse everything else until it is."""

    try:
        with tempfile.TemporaryDirectory(prefix=".caramos-", dir=root / "boot") as folder:
            file = Path(folder, "file")
            file.touch()
            try:
                os.link(file, file.with_name("link"))
            except OSError as error:
                return error.errno in (errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS)
    except OSError:      # no /boot, or a full one: that is not the question here
        pass
    return False


# Begun ----------------------------------------------------------------------------------------------------------


def _under(root: Path, path: Path) -> Path:
    return Path(root) / str(path).lstrip("/")


def begin(release: str, *, asked: Iterable[str], reinstall: Iterable[str], without_meta: bool) -> None:
    """Write BEGUN (0644, schema 1) before apt starts: a temporary file, fsync, rename, fsync of the folder."""

    record = {"schema": BEGUN_SCHEMA, "release": release, "from": _version_before(release),
              "asked": list(asked), "reinstall": list(reinstall), "without_meta": bool(without_meta)}
    BEGUN.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    replace_file(BEGUN, (json.dumps(record, sort_keys=True) + "\n").encode("utf-8"), ".tmp")


def _version_before(release: str) -> str:
    """The CaramOS version that this computer was at before its handover began, for the daily count (stats.py): from
    the middle of the install on, /etc/caramos-release says the new one. "" when nobody knows it any more."""

    record = begun_record()
    if record is not None:
        before = record.get("from")
        return before if isinstance(before, str) else ""
    version = (_values(Path("/"), RELEASE_FILE.relative_to("/"), "VERSION") or [""])[-1]
    key, new = version_key(version), version_key(release.partition("~")[0])
    return version if key is not None and new is not None and key < new else ""


def begun_record(root: Path = Path("/")) -> dict[str, Any] | None:
    """What begin() wrote; None when BEGUN is not there or cannot be read."""

    try:
        record = json.loads(_under(root, BEGUN).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(record, dict) or record.get("schema") != BEGUN_SCHEMA:
        return None
    return record


def finished() -> None:
    """Delete BEGUN, and the note of a repair at a start that never ended (auto_update.BOOT_REPAIR); called after the
    done marker is written: no later start looks at either."""

    auto_update._forget_repair()
    try:
        BEGUN.unlink()
    except FileNotFoundError:
        return
    fsync_directory(BEGUN.parent)


def begun(root: Path = Path("/")) -> bool:
    """Whether the installation of the packages has begun and not ended (H13): BEGUN is there, a package of
    with_this_release is installed or unfinished, or caramos-artwork is unfinished (an install begun with apt by hand).
    False on a computer built from packages or handed over (seed.runs_on_packages: the done marker)."""

    if seed.runs_on_packages(root=Path(root)):
        return False
    if os.path.lexists(_under(root, BEGUN)):
        return True
    try:
        names = release_packages.load().with_this_release
    except release_packages.ReleasePackagesError as error:
        log_warn(f"Handover: {error}; looking at the caramos-desktop packages by name")
        names = frozenset({COMMON, BRANDING, *(f"caramos-{kind}-{name}" for kind in ("desktop", "settings")
                                               for name in EDITIONS)})
    try:
        states = _states([*names, ARTWORK], root)
    except OSError as error:
        log_warn(f"Handover: cannot tell whether it has begun: {error}")
        return False
    return _unfinished(states.get(ARTWORK)) or any(_present(states.get(name)) for name in names)


# The set --------------------------------------------------------------------------------------------------------


def set_names(edition: str, *, without_meta: bool) -> tuple[str, ...]:
    """The packages that apt is asked for, in every simulation, download and install of the handover. Each by name, not
    the metapackage alone: what only a dependency brings in gets the mark of an automatic install before dpkg starts.
    apt unpacks caramos-artwork first and the metapackage last, so after a cut, or a script that failed, nothing would
    need the packages that are in, and any `apt autoremove` would take them away, with the icons, the pointer and the
    settings of 1.x that they took over (vm-cin1, finding 1). caramos-artwork gets its automatic mark at the end
    (handover_step._keep_the_packages)."""

    names = (COMMON, f"caramos-settings-{edition}", BRANDING, ARTWORK)
    return names if without_meta else (f"caramos-desktop-{edition}", *names)


def _release_of(version: str) -> str:
    """1.7.0.2-0caramos1 and 1.7.0.2~test3-0caramos1 are of the release 1.7.0.2."""

    return re.sub(r"~test[0-9]+$", "", version.rpartition("-")[0] or version)


def _not_published(release: str, name: str, why: str) -> Wait:
    log_info(f"Handover {release} waits: {name} {why}")
    return Wait(auto_update.NOT_PUBLISHED, name)


def _not_listed(release: str, name: str, why: str, engine: str) -> Wait:
    """The PPA has a version that this caramos-ota does not list: a newer caramos-ota does. Where somebody holds
    caramos-ota, that one never comes by itself, so the wait is theirs to end and not the next check's."""

    newer = candidate_version(ENGINE)
    if newer not in ("", "(none)") and own_apps.version_gt(newer, engine):
        try:
            on_hold = ENGINE in own_apps.held_packages() or _states([ENGINE])[ENGINE][0].startswith("h")
        except (OSError, KeyError):
            on_hold = False
        if on_hold:
            log_info(f"Handover {release} waits: {name} {why}, and {ENGINE} is on hold")
            return Wait(auto_update.HELD, ENGINE)
    return _not_published(release, name, why)


def _held_that_matter(specs: list[str]) -> list[str] | None:
    """The held packages without which the set cannot go in, sorted; None when no hold explains the refusal.

    A package of the specs that would change is one of them: apt refuses to change it, and with
    --allow-change-held-packages the specs alone let it in. Every other held package whose candidate is another
    version than the installed one (one that is not installed too) is named with --allow-change-held-packages; one
    without a candidate is left out, naming it makes apt refuse it all. When that works, each is dropped in turn and
    kept only when apt refuses without it."""

    asked = dict(spec.split("=", 1) for spec in specs)
    ours: set[str] = set()
    named: dict[str, str] = {}
    held = sorted(own_apps.held_packages())
    try:
        states = _states(held)
    except OSError as error:
        raise HandoverError(str(error)) from error
    for name in held:
        installed = states[name][1] if _present(states.get(name)) else ""
        if name in asked:
            if asked[name] != installed:
                ours.add(name)
            continue
        candidate = candidate_version(name)
        if not candidate or candidate == "(none)":
            continue
        if candidate != installed:
            named[name] = candidate
    if not ours and not named:
        return None

    def works(chosen: dict[str, str]) -> bool:
        trial = [*specs, *(f"{name}={version}" for name, version in sorted(chosen.items()))]
        return own_apps.simulate(trial, options=NO_RECOMMENDS + ALLOW_HELD).ok

    if not works(named):
        return None
    needed = dict(named)
    for name in sorted(named):
        rest = {other: version for other, version in needed.items() if other != name}
        if works(rest):
            needed = rest
    # Only together do they matter (none alone): all of them are named.
    return sorted({*ours, *needed} or named)


def choose_set(release: str, edition: str) -> Set | Wait:
    """The set this computer needs, or why it waits (not-published, held). HandoverError when apt cannot install it
    for another reason, or the transaction would do what refusal() forbids."""

    try:
        packages = release_packages.load()
    except release_packages.ReleasePackagesError as error:
        raise HandoverError(str(error)) from error
    engine = own_apps.installed_engine()
    meta = f"caramos-desktop-{edition}"
    parts = (COMMON, f"caramos-settings-{edition}", BRANDING)
    try:
        offered = own_apps.ppa_candidates([meta, *parts, ARTWORK])
    except OSError as error:
        log_warn(f"Handover {release} waits: {error}")
        full = nearly_full()
        return Wait(auto_update.DISK, full) if full else Wait(auto_update.NOT_PUBLISHED, str(error))

    for name in (meta, *parts):
        version = offered.get(name)
        limit = release_packages.listed(packages, name, engine)
        if not version:
            return _not_published(release, name, "is not on the PPA")
        if own_apps.version_gt(release, _release_of(version)):
            return _not_published(release, name, f"{version} is on the PPA, older than {release}")
        if limit is None or own_apps.version_gt(version, limit):
            return _not_listed(release, name, f"{version} is on the PPA; this caramos-ota lists {limit}", engine)
    artwork = offered.get(ARTWORK)
    artwork_limit = release_packages.listed(packages, ARTWORK, engine)
    if not artwork:
        return _not_published(release, ARTWORK, "is not on the PPA")
    if artwork_limit is None or own_apps.version_gt(artwork, artwork_limit):
        return _not_listed(release, ARTWORK, f"{artwork} is on the PPA; this caramos-ota lists {artwork_limit}", engine)

    with_meta = [f"{name}={offered[name]}" for name in set_names(edition, without_meta=False)]
    alone = [f"{name}={offered[name]}" for name in set_names(edition, without_meta=True)]
    full = own_apps.simulate(with_meta, options=NO_RECOMMENDS)
    plain = own_apps.simulate(alone, options=NO_RECOMMENDS)
    if full.ok and plain.ok:
        extra = [name for name in full.installs if name not in plain.installs and name != meta
                 and not name.startswith("mint-meta-")]
        try:
            states = _states(extra)
        except OSError as error:
            raise HandoverError(str(error)) from error
        brought_back = sorted(name for name in extra if not _present(states.get(name)))
        if brought_back:
            log_info(f"Handover {release}: without {meta}: with it apt would bring back "
                     f"{', '.join(brought_back)}, which somebody removed")
            chosen, specs, without_meta = plain, alone, True
        else:
            chosen, specs, without_meta = full, with_meta, False
    elif plain.ok:
        log_info(f"Handover {release}: without {meta}: apt cannot install it: {full.words}")
        chosen, specs, without_meta = plain, alone, True
    else:
        held = _held_that_matter(alone)
        if held:
            log_info(f"Handover {release} waits: held, {' '.join(held)}")
            return Wait(auto_update.HELD, " ".join(held))
        raise HandoverError(f"apt cannot install {' '.join(alone)}: {plain.words}")

    try:
        ppa = own_apps.ppa_candidates(chosen.installs)
    except OSError as error:
        raise HandoverError(str(error)) from error
    why = own_apps.refusal(chosen, {spec.partition("=")[0] for spec in specs}, packages, engine, ppa)
    if why:
        raise HandoverError(f"the handover may not install {' '.join(specs)}: {why}")
    for name in NEW_ON_THE_ISO.get(edition, ()):
        specs, chosen = _with_the_new_one(name, specs, chosen, packages, engine)
    return Set(edition, tuple(specs), MappingProxyType(dict(chosen.installs)), without_meta)


def _with_the_new_one(name: str, specs: list[str], chosen: own_apps.Simulation,
                      packages: release_packages.ReleasePackages, engine: str) -> tuple[list[str], own_apps.Simulation]:
    """The set and one more package, so that the computer ends as one from the ISO. The set as it was when that one is
    there already, or cannot come, whatever the reason: nothing needs it, and the handover does not wait for it."""

    try:
        if _present(_states([name]).get(name)):
            return specs, chosen
        version = own_apps.ppa_candidates([name]).get(name)
        if not version:
            why = "it is not on the PPA"
        elif name in own_apps.held_packages():
            why = "it is on hold"
        else:
            spec = f"{name}={version}"
            both = own_apps.simulate([*specs, spec], options=NO_RECOMMENDS)
            why = own_apps.refusal(both, {each.partition("=")[0] for each in (*specs, spec)}, packages, engine,
                                   own_apps.ppa_candidates(both.installs))
            if not why and dict(both.installs) != {**chosen.installs, name: version}:
                why = "it would bring in more than itself"
            if not why:
                return [*specs, spec], both
    except OSError as error:
        why = str(error)
    log_info(f"Handover: without {name}: {why}")
    return specs, chosen


# Room -----------------------------------------------------------------------------------------------------------


def _records(text: str) -> Iterable[dict[str, str]]:
    for record in text.split("\n\n"):
        fields = {}
        for line in record.splitlines():
            if line[:1] not in (" ", "\t") and ":" in line:
                key, _, value = line.partition(":")
                fields[key.strip().lower()] = value.strip()
        if fields:
            yield fields


def room(installs: Mapping[str, str], *, archives: Path = auto_update.APT_ARCHIVES,
         stat: Callable | None = None, statvfs: Callable | None = None) -> list[diskspace.Shortage]:
    """The disks short of room for these exact versions: Installed-Size and Size of `apt-cache show`, a file already
    in apt's cache not counted again; /boot needs BOOT_MARGIN (no kernel comes with the set). HandoverError when apt
    has no record of one of them."""

    wanted = {(name, version) for name, version in installs.items()}
    if not wanted:
        return []
    specs = [f"{name}={version}" for name, version in sorted(wanted)]
    result = run_command(["apt-cache", "show", *specs], capture=True, allow_fail=True, env=english_environment())
    sizes: dict[tuple[str, str], tuple[int, int]] = {}
    for fields in _records(result.stdout or ""):
        key = (fields.get("package", ""), fields.get("version", ""))
        if key not in wanted or key in sizes:
            continue
        try:
            unpacked, download = int(fields["installed-size"]) * 1024, int(fields["size"])
        except (KeyError, ValueError):
            continue
        cached = Path(archives) / (f"{key[0]}_{key[1].replace(':', '%3a')}_"
                                   f"{fields.get('architecture', 'all')}.deb")
        try:
            if cached.stat().st_size == download:
                download = 0
        except OSError:
            pass
        sizes[key] = (unpacked, download)
    if result.returncode != 0:
        sizes |= _sizes_without_apt(wanted - set(sizes), Path(archives))
    missing = [f"{name}={version}" for name, version in sorted(wanted - set(sizes))]
    if missing:
        raise HandoverError(f"apt-cache show has no size of {' '.join(missing)} (exit code {result.returncode})")
    need = diskspace.Needs(download=sum(size[1] for size in sizes.values()),
                           installed=sum(size[0] for size in sizes.values()))
    return diskspace.shortages(need, str(archives), 0, stat=stat or os.stat, statvfs=statvfs or os.statvfs)


def _sizes_without_apt(wanted: Iterable[tuple[str, str]], archives: Path) -> dict[tuple[str, str], tuple[int, int]]:
    """(name, version) → (bytes unpacked, 0 to download) as dpkg knows them, for packages of that version that are on
    this computer, finished or not, with their file in apt's folder. On a drive without any room apt answers no question
    at all, as it cannot write its cache; dpkg-query only reads."""

    sizes = {}
    for name, version in sorted(wanted):
        if not any(archives.glob(f"{name}_{version.replace(':', '%3a')}_*.deb")):
            continue
        result = run_command(["dpkg-query", "-W", "-f=${Version}|${Installed-Size}\\n", name], capture=True,
                             allow_fail=True)
        for line in (result.stdout or "").splitlines():
            known, _, size = line.partition("|")
            if known == version and size.isascii() and size.isdigit():
                sizes[name, version] = (int(size) * 1024, 0)
    return sizes


def nearly_full() -> str:
    """The detail of a wait for the disk when / has not even the reserve of every install (diskspace.ROOT_MARGIN), else
    "". For an error of apt or dpkg: a drive that is full to the end makes apt fail at everything, and then the drive is
    what the person has to hear of. What the handover takes cannot be asked there, so the number is that of
    auto_update.OTA_NEEDS: enough for it. As soon as apt answers again, room() says the exact one."""

    try:
        short = diskspace.shortages(diskspace.Needs(download=0, installed=0), str(auto_update.APT_ARCHIVES), 0)
    except OSError:
        return ""
    return diskspace.detail(auto_update.low_disk()) if any(item.path == "/" for item in short) else ""


# All of it ------------------------------------------------------------------------------------------------------


def check(step: Any, *, manual: bool) -> Set | Wait:
    """Everything above, in order (Tasks 2 and 11): the set, or why the handover waits. HandoverError is raised,
    never returned."""

    release = release_of_step(step)
    chosen_edition = edition()
    source = source_state()
    if source != ON:
        log_info(f"Handover {release} waits: the source of the CaramOS PPA is {source}")
        return Wait(auto_update.PPA_DISABLED, source)
    if begun():
        log_info(f"Handover {release}: it has begun here, so it is finished whatever its rollout row says")
    else:
        decision = rollout.decide(release, asker=rollout.HANDOVER, manual=manual)
        if not decision.go:
            return Wait(decision.reason or auto_update.ROLLOUT_UNREACHABLE, decision.why)
    chosen = choose_set(release, chosen_edition)
    if isinstance(chosen, Wait):
        return chosen
    if boot_read_only():
        log_info(f"Handover {release} waits: /boot is read-only")
        return Wait(auto_update.DISK, BOOT_READ_ONLY)
    if boot_without_links():
        log_info(f"Handover {release} waits: /boot is on a file system without hard links (FAT, as an EFI partition "
                 "that is mounted at /boot): dpkg cannot replace the files of caramos-branding there")
        return Wait(auto_update.BOOT_FAT, BOOT_NO_LINKS)
    shortages = room(chosen.installs)
    if shortages:
        log_info(f"Handover {release} waits: not enough room: {diskspace.detail(shortages)} MiB")
        return Wait(auto_update.DISK, diskspace.detail(shortages))
    return chosen
