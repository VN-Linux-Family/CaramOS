"""The identity writer: CaramOS's name and release in os-release, lsb-release, issue, issue.net, /etc/linuxmint/info
and /etc/caramos-release (design 4.1.1).

It has two modes, chosen by whether caramos-branding has diverted those files (dpkg-divert --rename) and shipped
symlinks at their paths to /etc/caramos/identity/<name>:
- "direct" (a 1.x machine before the handover): as caramos-ota always wrote them. /etc/os-release is base-files'
  symlink to ../usr/lib/os-release; it is written through, into /usr/lib/os-release, and never replaced by a file.
  The other four are written in place. One that a person made unchangeable (chattr +i, a read-only mount) keeps its
  text, with a line in the log; the others are written.
- "diverted" (built from packages, converted, handed over): the five files in /etc/caramos/identity, each a
  temporary file renamed over the old one. No write follows a symlink, and neither the symlinks nor the diverted
  originals (*.distrib) are opened, but for os-release's: it tells the series that the computer is of, and whether
  Mint's own tool moved the computer to a newer one (release.moved_by_mint), where nothing is written.
/etc/caramos-release is replaced atomically in both modes. Mint's names come from caramos-ota's own table
(caramos_ota.series), never from the diverted originals.

Every path is taken under `root` (/, or $DPKG_ROOT for caramos-package-helper), and nothing is written outside it: a
symlink is resolved inside the root, and one that leaves it (or a folder that does) is refused before anything is
written.
"""

from __future__ import annotations

import errno
import os
import stat
from pathlib import Path

from caramos_ota import series, trial
from caramos_ota.logging_utils import log_warn
from caramos_ota.release import moved_by_mint

from .desktop import current_desktop
from .ledger import replace_file
from .version_metadata import (
    caramos_release_content,
    edition_name,
    issue_content,
    issue_net_content,
    linuxmint_info_content,
    lsb_release_content,
    os_release_content,
    validate_version,
)

BRANDING = "caramos-branding"
# Relative to the root.
IDENTITY_DIR = Path("etc/caramos/identity")
# Identity name → the path caramos-branding diverts (and replaces by a symlink to IDENTITY_DIR/<name>).
IDENTITY_FILES = {
    "os-release": "usr/lib/os-release",
    "lsb-release": "etc/lsb-release",
    "issue": "etc/issue",
    "issue.net": "etc/issue.net",
    "info": "etc/linuxmint/info",
}
RELEASE_PATH = "etc/caramos-release"
# The direct mode writes /etc/os-release (through base-files' symlink), in the order caramos-ota always used.
DIRECT_FILES = (
    ("os-release", "etc/os-release"),
    ("lsb-release", "etc/lsb-release"),
    ("info", "etc/linuxmint/info"),
    ("issue", "etc/issue"),
    ("issue.net", "etc/issue.net"),
)
DIVERSIONS = Path("var/lib/dpkg/diversions")
DIRECT = "direct"
DIVERTED = "diverted"
MODES = (DIRECT, DIVERTED)
# More symlinks than this on the way to a direct-mode file is a loop.
MAX_LINKS = 8
TEMP_SUFFIX = ".caramos-ota"
# What a write to a file with the attribute i, or on a read-only file system, ends with.
UNCHANGEABLE = (errno.EPERM, errno.EROFS)


class IdentityPathError(RuntimeError):
    """Raised, before anything is written, when an identity path would lead out of the root or through a symlink."""


def diverted_by(root: Path, path: str) -> str | None:
    """The package that diverts `path` (absolute, as dpkg names it) under `root`, ":" for a local diversion, or None.

    Reads dpkg's diversions file directly (records of three lines: the path, where it is diverted to, the package),
    so it works in a fake root and needs no dpkg.
    """

    try:
        text = (root / DIVERSIONS).read_text(encoding="utf-8", errors="surrogateescape")
    except FileNotFoundError:
        return None
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()  # the newline that ends the last record
    for index in range(0, len(lines) - 2, 3):
        if lines[index] == path:
            return lines[index + 2]
    return None


def identity_mode(root: Path = Path("/")) -> str:
    """"diverted" once caramos-branding diverts /usr/lib/os-release under `root`, "direct" otherwise."""

    return DIVERTED if diverted_by(root, "/usr/lib/os-release") == BRANDING else DIRECT


def identity_paths(root: Path = Path("/"), mode: str | None = None) -> list[Path]:
    """Every path write_identity writes in this mode, as it names them (what a dry run reports): /etc/caramos-release,
    then /etc/os-release and the rest in the direct mode, /etc/caramos/identity/<name> in the diverted one."""

    mode = identity_mode(root) if mode is None else mode
    if mode not in MODES:
        raise ValueError(f"unknown identity mode: {mode!r}")
    if mode == DIRECT:
        names = [relative for _name, relative in DIRECT_FILES]
    else:
        names = [str(IDENTITY_DIR / name) for name in IDENTITY_FILES]
    return [root / RELEASE_PATH, *(root / name for name in names)]


def identity_contents(version: str, edition: str, on: series.Series, on_trial: bool = False) -> dict[str, str]:
    """The content of each identity file (by identity name) for this release, edition and series; on_trial: caramos_ota.trial."""

    return {
        "os-release": os_release_content(version, edition, on, on_trial),
        "lsb-release": lsb_release_content(version, edition, on, on_trial),
        "issue": issue_content(version),
        "issue.net": issue_net_content(version),
        "info": linuxmint_info_content(version, edition, on, on_trial),
    }


def write_identity(
    version: str,
    *,
    root: Path = Path("/"),
    mode: str | None = None,
    edition: str | None = None,
    dry_run: bool = False,
) -> list[Path]:
    """Write the identity files under `root` and return the changed paths (as named under the root: /etc/os-release
    in the direct mode, /etc/caramos/identity/<name> in the diverted one). A file whose content is already right is
    not touched, and neither is, in the direct mode, one that cannot be changed (UNCHANGEABLE): a failure would stop
    every later update and dpkg run, so it is a warning in the log, and the file is not among the returned paths.
    /etc/caramos-release is CaramOS's own record of the release: there it stays a failure. `mode` defaults to
    identity_mode(root); `edition` to the edition of the desktop installed under `root`, so a fake root is never
    described by the host's desktop.

    On a computer that Linux Mint's own tool moved to Mint 27 nothing is written (release.moved_by_mint): these contents
    name the base before.

    Raises VersionMetadataError for an invalid version, ValueError for an unknown mode, and IdentityPathError when a
    path would lead out of the root (or, in the diverted mode, through a symlink); all before writing anything.
    """

    version = validate_version(version)
    if moved_by_mint(root):
        log_warn("identity: Linux Mint's own tool moved this computer to Mint 27: its name stays as it is")
        return []
    mode = identity_mode(root) if mode is None else mode
    if mode not in MODES:
        raise ValueError(f"unknown identity mode: {mode!r}")
    if edition is None:
        edition = edition_name(current_desktop(root))
    on = series.here(root)
    contents = identity_contents(version, edition, on, bool(trial.number(root)))
    root_real = os.path.realpath(root)

    # Every path is checked, and every content read, before the first write: a refusal leaves the root as it was.
    # (shown path, the file written, its content, whether it is replaced atomically)
    plan: list[tuple[Path, Path, bytes, bool]] = []
    release = root / RELEASE_PATH
    _refuse_folder_outside(root, root_real, release)
    plan.append((release, release, caramos_release_content(version, on).encode("utf-8"), True))
    if mode == DIRECT:
        for name, relative in DIRECT_FILES:
            shown = root / relative
            plan.append((shown, _resolve_inside(root, root_real, relative), contents[name].encode("utf-8"), False))
    else:
        identity_dir = _identity_dir(root, root_real)
        for name in IDENTITY_FILES:
            path = identity_dir / name
            plan.append((path, path, contents[name].encode("utf-8"), True))

    changed = [shown for shown, path, data, _atomic in plan if _read_no_follow(path) != data]
    if dry_run:
        return changed
    for shown, path, data, atomic in plan:
        if shown not in changed:
            continue
        if atomic:
            path.parent.mkdir(parents=True, exist_ok=True)
            replace_file(path, data, TEMP_SUFFIX)
            continue
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_in_place(path, data)
        except OSError as exc:
            if exc.errno not in UNCHANGEABLE:
                raise
            log_warn(f"identity: {path} cannot be changed ({exc.strerror}), left as it is")
            changed.remove(shown)
    return changed


def _inside(root_real: str, path: str) -> bool:
    return os.path.commonpath([root_real, path]) == root_real


def _refuse_folder_outside(root: Path, root_real: str, path: Path) -> None:
    # realpath resolves every symlink among the folders that exist; those that do not exist yet are taken as named.
    real_parent = os.path.realpath(path.parent)
    if not _inside(root_real, real_parent):
        raise IdentityPathError(f"{path.parent} leads to {real_parent}, outside {root}: refusing to write there")


def _resolve_inside(root: Path, root_real: str, relative: str) -> Path:
    """The file a direct-mode write of root/relative lands in: symlinks are followed inside the root (base-files'
    etc/os-release → ../usr/lib/os-release), and one that leaves it is refused. An absolute target is refused, since
    under a fake root it names the host's file; only on the real root (/) is it the same file."""

    current = Path(relative)
    for _ in range(MAX_LINKS):
        path = root / current
        _refuse_folder_outside(root, root_real, path)
        if not os.path.islink(path):
            return path
        target = os.readlink(path)
        if os.path.isabs(target):
            if root_real != "/":
                raise IdentityPathError(f"{path} points to {target}, an absolute path: refusing to write through it")
            joined = os.path.normpath(target)
        else:
            joined = os.path.normpath(os.path.join(os.path.realpath(path.parent), target))
        if not _inside(root_real, joined):
            raise IdentityPathError(f"{path} points to {joined}, outside {root}: refusing to write through it")
        current = Path(os.path.relpath(joined, root_real))
    raise IdentityPathError(f"{root / relative}: too many levels of symlinks")


def _identity_dir(root: Path, root_real: str) -> Path:
    """root/etc/caramos/identity, refused when any folder on the way is a symlink."""

    path = root
    for part in IDENTITY_DIR.parts:
        path = path / part
        if os.path.islink(path):
            raise IdentityPathError(f"{path} is a symlink: refusing to write the identity files through it")
    _refuse_folder_outside(root, root_real, path / "os-release")
    return path


def _read_no_follow(path: Path) -> bytes | None:
    """The bytes of a regular file, or None when it is missing, a symlink or not a regular file."""

    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENXIO):
            return None
        raise
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            return None
        return handle.read()


def _write_in_place(path: Path, data: bytes) -> None:
    """The direct mode, as caramos-ota always wrote: the same file, truncated and rewritten (its inode and mode
    stay). `path` is already resolved, so O_NOFOLLOW only refuses a symlink planted in between."""

    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
