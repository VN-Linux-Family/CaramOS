"""What a rehearsal has changed, and whether a conversion may change it (design 4.6).

trial.py puts an overlay over each file system of the computer. All that was written on the copy is in the upper layer of
one of them, and reading that layer takes a moment also where a home has a million files. A path that was only opened for
writing is there too, with the content that it had: that is no change.

In a home only the places are allowed that the runner names (convert.places of caramos_user_steps): everything else in
there is the person's. Of the system every change is counted for the log. One is not allowed: a file that no package owns,
and that neither the conversion nor a program of the system writes by itself, is gone or has other content.
"""

from __future__ import annotations

import collections
import errno
import os
import re
import stat
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from .journal import STATE
from .view import LEFTOVERS, MINT_LISTS, OUR_FILES

ADDED, CHANGED, REMOVED, REPLACED = "added", "changed", "removed", "replaced"
# The kernel keeps its notes for root under the first name, and in a namespace of a user under the second.
NOTES = ("trusted.overlay.", "user.overlay.")
# The parts of a system that are folders of /usr by now. dpkg has both names in its lists.
MERGED = re.compile(r"^/(?:bin|sbin|lib|lib32|lib64|libx32)(?=/|$)")

# The data of a database server, which its script makes: no package lists the folder. The new version writes nearly all of it anew
# (MySQL 8.0 to 8.4) or renames its own mark in there (MariaDB 10.11 to 11.8), seen with the packages of 24.04 and 26.04. The
# folder of PostgreSQL is in the list of postgresql-common. The settings file has the password that the script itself uses.
SERVERS = re.compile(r"(?:mysql|mariadb)-server(?:-\d[\d.]*)?")
DATA_OF_SERVERS = ("/var/lib/mysql", "/var/lib/mysql-files", "/var/lib/mysql-keyring")
FILES_OF_SERVERS = ("/etc/mysql/debian.cnf",)

# What programs of the system write anew after an install, and no package lists. A folder ends with /, and counts with all
# that is below it. Everything else that no package owns is somebody's own.
WRITTEN_BY_PROGRAMS = tuple(re.compile(pattern) for pattern in (
    # Logs, caches and the state of apt, dpkg, debconf, ucf and systemd themselves.
    r"/var/(?:cache|log|backups|tmp)/", r"/var/lib/(?:apt|dpkg|ucf|systemd|pam|dbus|command-not-found|shells\.state)(?:/|$)",
    r"/var/lib/(?:PackageKit|app-info|swcatalog|snapd|update-notifier|ubuntu-release-upgrader)/",
    r"/var/lib/(?:mintsystem|linuxmint)/",
    # Modules that dkms builds for each kernel, and builds anew.
    r"/var/lib/dkms/",
    # What the conversion and caramos-ota keep.
    rf"/{STATE}/", r"/var/lib/caramos-ota/",
    # The menu of the boot, and what the kernel starts with.
    r"/boot/(?:initrd\.img|vmlinuz|grub/)", r"/(?:initrd\.img|vmlinuz)(?:\.old)?$",
    # The links and the lists that dpkg's helpers keep: update-alternatives, systemctl, update-rc.d, adduser and the like.
    r"/etc/alternatives/", r"/etc/systemd/(?:system|user)/", r"/etc/rc[0-6S]\.d/",
    r"/etc/(?:passwd|group|shadow|gshadow|subuid|subgid)-?$", r"/etc/\.pwd\.lock$", r"/etc/shells$", r"/etc/mailcap$",
    r"/etc/ld\.so\.cache$", r"/etc/nsswitch\.conf$", r"/etc/pam\.d/common-[a-z-]+$", r"/etc/ca-certificates\.conf$",
    r"/etc/ssl/certs/", r"/etc/(?:xml|sgml)/", r"/etc/fonts/conf\.d/", r"/etc/dconf/db/[^/]+$",
    r"/etc/apparmor\.d/(?:local|cache|cache\.d)/", r"/etc/python3(?:\.\d+)?/", r"/etc/udev/hwdb\.bin$",
    r"/etc/dictionaries-common/",
    # The language of the system, which the installer and Mint's own settings write: caramos-settings-common turns vi_VN into
    # vi_VN.UTF-8 in both and leaves every other line as it is (55-locale.postinst).
    r"/etc/(?:default/locale|locale\.conf)$",
    # caramos-settings-common puts its own lines into these two and keeps the others (its README).
    r"/etc/(?:firefox|chromium|opt/chrome)/policies/",
    # Indexes of everything in a folder.
    r"/usr/(?:local/)?share/mime/", r"/usr/(?:local/)?share/applications/mimeinfo\.cache$",
    # Mint's own adjustments copy the first one there; the postinst of plymouth-theme-ubuntu-text makes the second.
    r"/usr/share/applications/mimeapps\.list$", r"/usr/share/plymouth/themes/ubuntu-text/ubuntu-text\.plymouth$",
    r"/usr/share/icons/[^/]+/(?:icon-theme\.cache|index\.theme)$",
    # Mint's tool (mintsystem) copies the logo over these in every icon theme, ours with 20-caramos.overwrite: also in one
    # that somebody copied there by hand.
    r"/usr/share/icons/[^/]+/(?:\d+x\d+|scalable)/places/(?:distributor-logo|gnome-main-menu|start-here)\.(?:png|svg)$",
    r"/usr/share/glib-2\.0/schemas/gschemas\.compiled$", r"/usr/share/info/dir(?:\.old)?$", r"/usr/share/fonts/(?:.*/)?(?:\.uuid|fonts\.(?:dir|scale))$",
    r"/usr/share/dictionaries-common/", r"/usr/share/(?:hunspell|myspell|dict)/", r"/usr/share/python3/",
    r"/usr/lib(?:exec)?/(?:.*/)?__pycache__/", r"/usr/share/(?:.*/)?__pycache__/", r"/usr/lib/locale/locale-archive$",
    r"/usr/lib/modules/[^/]+/(?:modules\.|updates/)", r"/usr/lib/udev/hwdb\.bin$", r"/usr/lib/systemd/catalog/",
    r"/usr/lib/[^/]+/(?:gtk-[234]\.0|gdk-pixbuf-2\.0)/(?:.*/)?(?:loaders|immodules|giomodule)\.cache$", r"/usr/lib/[^/]+/gio/modules/giomodule\.cache$",
    r"/usr/lib/[^/]+/(?:gconv/gconv-modules\.cache|vlc/plugins/plugins\.dat)$", r"/usr/lib/gcc/", r"/usr/lib/firefox/",
))


@dataclass(frozen=True)
class Layer:
    """One file system of the copy. `place` is where it is on the computer, `lower` its files there, `upper` what was
    written on the copy. `hidden` is the folder that the copy does not have because it is in there itself."""

    place: Path
    lower: Path
    upper: Path
    hidden: Path | None = None


@dataclass(frozen=True)
class Change:
    """A path of the computer. `old` is what the computer has there and `new` what the copy has, where one of them is.
    `folder` says that the copy has a folder there, or had one."""

    path: Path
    kind: str
    folder: bool
    old: Path | None = None
    new: Path | None = None

    def is_one(self) -> bool:
        """Whether something is different at all. The content is compared only here: that takes time, and most of what an
        install writes is allowed whatever it says."""
        if self.kind != CHANGED:
            return True
        try:
            return not _same(self.old, self.new)
        except (FileNotFoundError, NotADirectoryError):
            if os.path.lexists(self.old):
                raise
            # The person's programs go on, and this one has gone from the computer itself meanwhile.
            return False


def read(layer: Layer, below: Path | None = None) -> Iterator[Change]:
    """Every path in the layer, or those on the way to `below` and in it. What was in a folder that is gone comes one by
    one."""
    def wanted(path: Path) -> bool:
        return path != layer.hidden and (below is None or path.is_relative_to(below) or below.is_relative_to(path))

    yield from _folder(layer.upper, layer.lower, layer.place, wanted)


def _folder(upper: Path, lower: Path | None, place: Path, wanted: Callable[[Path], bool]) -> Iterator[Change]:
    with os.scandir(upper) as listed:
        entries = sorted(listed, key=lambda entry: entry.name)
    for entry in entries:
        new, old, path = Path(entry.path), lower / entry.name if lower else None, place / entry.name
        if not wanted(path):
            continue
        before = _lstat(old)
        after = entry.stat(follow_symlinks=False)
        if stat.S_ISCHR(after.st_mode) and after.st_rdev == 0:
            if before is not None:
                yield from _gone(old, path, wanted)
            continue
        folder = stat.S_ISDIR(after.st_mode)
        if before is None:
            yield Change(path, ADDED, folder, new=new)
        elif not folder:
            if stat.S_ISDIR(before.st_mode):
                yield from _gone(old, path, wanted)
            else:
                yield Change(path, CHANGED, False, old, new)
        elif not stat.S_ISDIR(before.st_mode):
            yield Change(path, REPLACED, True, old, new)
            before = None
        elif _rights(before) != _rights(after):
            yield Change(path, CHANGED, True, old, new)
        if folder:
            here = old if before is not None else None
            # A folder that was made anew, or came here from another place, hides the one of the computer.
            if here is not None and (_note(new, "opaque") in (b"y", b"x") or _note(new, "redirect")):
                left = set(os.listdir(new))
                for name in _names(here):
                    if name not in left:
                        yield from _gone(here / name, path / name, wanted)
            yield from _folder(new, here, path, wanted)


def _gone(old: Path, path: Path, wanted: Callable[[Path], bool]) -> Iterator[Change]:
    # The purge takes the cache away, and the copy stands in it: without this the whole computer is walked through.
    if not wanted(path):
        return
    before = _lstat(old)
    # Gone from the computer too: nobody loses it by the conversion.
    if before is None:
        return
    folder = stat.S_ISDIR(before.st_mode)
    yield Change(path, REMOVED, folder, old=old)
    if folder:
        for name in _names(old):
            yield from _gone(old / name, path / name, wanted)


def _names(folder: Path) -> list[str]:
    """Of a folder of the computer, which somebody can delete at this moment."""
    try:
        return sorted(os.listdir(folder))
    except (FileNotFoundError, NotADirectoryError):
        return []


def _lstat(path: Path | None) -> os.stat_result | None:
    try:
        return path.lstat() if path is not None else None
    except (FileNotFoundError, NotADirectoryError):
        return None


def _note(path: Path, name: str) -> bytes:
    for prefix in NOTES:
        try:
            return os.getxattr(path, prefix + name, follow_symlinks=False)
        except OSError as error:
            if error.errno not in (errno.ENODATA, errno.ENOTSUP, errno.EPERM):
                raise
    return b""


def _rights(state: os.stat_result) -> tuple[int, int, int]:
    return state.st_mode, state.st_uid, state.st_gid


def _same(old: Path, new: Path) -> bool:
    before, after = old.lstat(), new.lstat()
    if _rights(before) != _rights(after):
        return False
    if stat.S_ISDIR(after.st_mode):
        return True
    if stat.S_ISLNK(after.st_mode):
        return os.readlink(old) == os.readlink(new)
    if not stat.S_ISREG(after.st_mode):
        return before.st_rdev == after.st_rdev
    if before.st_size != after.st_size:
        return False
    with open(old, "rb") as one, open(new, "rb") as other:
        while True:
            block = one.read(1 << 20)
            if block != other.read(1 << 20):
                return False
            if not block:
                return True


# -- a home ------------------------------------------------------------------------------------------------------------
def of_a_home(changes: Iterable[Change], places: Iterable[str]) -> list[Path]:
    """The paths in a home that a conversion may not touch. `places` are what the runner named before it began."""
    allowed = {Path(place) for place in places}
    above = {parent for place in allowed for parent in place.parents}
    found = []
    for change in changes:
        if change.path in allowed or not allowed.isdisjoint(change.path.parents):
            continue
        # A place needs the folders that lead to it.
        if change.kind == ADDED and change.folder and change.path in above:
            continue
        if change.is_one():
            found.append(change.path)
    return found


# -- the system --------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Owners:
    """What dpkg knows about the files of a computer and of its copy."""

    files: frozenset[str]
    # Folders below /var/lib of the packages that came or changed: what they keep in there is theirs.
    states: tuple[str, ...]


def owners(lower: Path, copy: Path, came: Iterable[str]) -> Owners:
    """`came`: the packages that the conversion installed, brought to another version or took away."""
    files: set[str] = set()
    states: set[str] = set()
    names = set(came)
    if any(SERVERS.fullmatch(name) for name in names):
        states.update(DATA_OF_SERVERS)
        files.update(FILES_OF_SERVERS)
    for root in (lower, copy):
        folder = root / "var/lib/dpkg"
        for listed in (folder / "info").glob("*.list"):
            lines = listed.read_text(encoding="utf-8", errors="surrogateescape").splitlines()
            files.update(merged(line) for line in lines)
            if listed.stem.partition(":")[0] in names:
                states.update(line for line in lines if re.fullmatch(r"/var/lib/[^/]+", line))
        # The other name of a file that is diverted: every second line of three.
        diverted = _lines(folder / "diversions")
        files.update(merged(line) for line in diverted[1::3])
        # What stands in its place is of a package as well when it is a link to a file of one (`*.replace` of caramos-desktop).
        files.update(merged(line) for line in diverted[::3] if _target(root, line) in files)
        for link in (folder / "alternatives").glob("*"):
            files.update(_links(link))
        # A configuration file that its package keeps by itself.
        files.update(merged(line.partition(" ")[2]) for line in _lines(root / "var/lib/ucf/registry"))
    return Owners(frozenset(files), tuple(sorted(states - {"/var/lib/dpkg"})))


def _target(root: Path, path: str) -> str:
    """Where this link points to, as a path of that computer; "" when it is none."""
    try:
        return merged(os.path.normpath(os.path.join(os.path.dirname(path), os.readlink(root / path.lstrip("/")))))
    except OSError:
        return ""


def _links(alternative: Path) -> list[str]:
    """The links that update-alternatives keeps for one name: the first line but one, then two lines for each that goes
    with it, up to an empty one."""
    lines = _lines(alternative)
    found = lines[1:2]
    for name, link in zip(lines[2::2], lines[3::2]):
        if not name:
            break
        found.append(link)
    return [merged(link) for link in found]


def _lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="surrogateescape").splitlines()
    except FileNotFoundError:
        return []


def merged(path: str) -> str:
    """The path with the folder of /usr that /bin, /lib and the like are links to."""
    return MERGED.sub(lambda match: f"/usr{match[0]}", path)


def of_the_system(changes: Iterable[Change], known: Owners, moved: Iterable[str],
                  written: Iterable[re.Pattern[str]] = WRITTEN_BY_PROGRAMS) -> tuple[list[Path], collections.Counter[str]]:
    """The paths that a conversion may not touch, and how many there are of each kind. `moved`: what the journal of the
    copy has moved aside. `written`: where programs write, so that a change there is nobody's loss."""
    written = tuple(written)
    ours = {merged(str(path)) for path in (*moved, *MINT_LISTS, *OUR_FILES, *LEFTOVERS)}
    found: list[Path] = []
    counted: collections.Counter[str] = collections.Counter()
    for change in changes:
        path = merged(str(change.path))
        with_owner = path in known.files or path in ours
        # What was below a folder that is gone comes by itself, and an empty one is no loss.
        if change.kind == ADDED or change.folder and change.kind != REPLACED:
            counted[change.kind] += 1
        elif with_owner or path.startswith(tuple(f"{folder}/" for folder in known.states)):
            counted[change.kind] += 1
        elif change.is_one():
            counted[change.kind] += 1
            if not any(pattern.match(path) for pattern in written):
                found.append(change.path)
    return found, counted
