#!/usr/bin/python3
"""Icon sets, window themes, cursors, fonts and the looks' wallpapers from the caramos-looks releases.

The modules name their sets (icons, cursor, windows). Those called caramos-* are built from the forks in catalog/
and are not on the machine until a look needs them; the wallpapers (wallpapers/caramos-wallpapers) come the first
time a look uses one of them. They come from the newest GitHub release of caramos-looks
(tools/release.py). Its manifest.json is signed with the CaramOS Looks release key and checked here with gpgv against
the copy of the key that ships with the look; each archive is checked against its size and SHA-256 in the manifest
before anything is unpacked. Nothing downloaded runs. A set is unpacked next to its final place and renamed into
~/.local/share/icons, ~/.local/share/themes or ~/.local/share/caramos/look only once it is complete, so a lost
connection leaves no half set.

On a computer lab, `engine.py system set` (as root) puts the sets where every account finds them (SYSTEM_FOLDERS), so
no account downloads them again.

    python3 download.py icons/caramos-mactahoe-light ...
"""
import hashlib
import io
import json
import os
import pathlib
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # run by itself with python3 -I, its folder is not on the path
from words import tr  # noqa: E402
HOME = pathlib.Path.home()
KEY = HERE / "caramos-looks-release.gpg"
# Where the release is does not matter for safety: what comes from there is used only when its signature checks out
# against KEY. The variable is for tests and for trying a release before it is published.
URL = os.environ.get("CARAMOS_LOOKS_RELEASE",
                     "https://github.com/VN-Linux-Family/caramos-looks/releases/latest/download/")
FOLDERS = {"icons": HOME / ".local/share/icons", "themes": HOME / ".local/share/themes",
           "wallpapers": HOME / ".local/share/caramos/look",  # apply.WALLPAPERS is the set in there
           "fonts": HOME / ".local/share/fonts"}  # no sudo: fontconfig reads it for the account
# For every account (design 7.18). /usr/share and not /usr/local/share: cursors are looked for in ~/.icons and
# /usr/share/icons only (libXcursor; reach_cursor for an account's own). apply.SYSTEM_WALLPAPERS is the set in the last one.
SYSTEM_FOLDERS = {"icons": pathlib.Path("/usr/share/icons"), "themes": pathlib.Path("/usr/share/themes"),
                  "wallpapers": pathlib.Path("/usr/share/caramos/look"), "fonts": pathlib.Path("/usr/local/share/fonts")}
CACHE = HOME / ".cache/caramos/look"  # the newest manifest so far, for the sizes CaramOS Looks shows offline
NEWEST = HOME / ".local/state/caramos/look-release"  # the same, where no one empties it: an older one is not used after it
PREFIX = "caramos-"
SET = re.compile(r"^(icons|themes|wallpapers|fonts)/(caramos-[a-z0-9-]+)$")
WALLS = "Hình nền giao diện"  # as apply.WALLS: the look holds a small copy of each wallpaper there
FILE = re.compile(r"^[a-z]+-caramos-[a-z0-9-]+\.tar\.xz$")
MARK = ".caramos-set"  # in each unpacked set: the SHA-256 of the archive it came from
# A set a CaramOS package puts in the system folders (the new look's caramos-light/dark, so it works offline on a
# fresh install) has this in its MARK: the package keeps it up to date, never the release.
PACKAGED = "packaged"
MANIFEST_MAX = 1 << 20
SIG_MAX = 64 << 10
ARCHIVE_MAX = 64 << 20
UNPACKED_MAX = 1 << 30
MEMBERS_MAX = 200_000  # the biggest set (icons/caramos-mactahoe, v0.3.0) has 27 497
TIMEOUT = 60
CHUNK = 64 << 10

OFFLINE = tr("Không tải được phần còn thiếu của kiểu này. Kiểm tra kết nối mạng rồi bấm Áp dụng lại.")
BAD_SIGNATURE = tr("Phần tải về không có chữ ký đúng của CaramOS, nên CaramOS Looks không cài.")
BROKEN = tr("Tệp tải về bị hỏng nên chưa cài. Bấm Áp dụng để tải lại.")


class DownloadError(Exception):
    """What went wrong, in Vietnamese, for the person who picked the look."""


def wanted(mods, sel):
    """folder/name of every caramos-* set the chosen modules use, for both the light and the dark variant: the
    Control Center's Dark mode tile switches variant without the network."""
    return sorted({k for keys in wanted_by_part(mods, sel).values() for k in keys})


def wanted_by_part(mods, sel):
    """{part: the sets of wanted() it needs}, for the parts that need some (icons, cursor, windows, wallpaper), and
    "fonts": the fonts picked in Phông chữ that are downloaded (font_sets)."""
    out = {slot: module_sets(slot, mods[slot][sel[slot]["use"]]) for slot in ("icons", "cursor", "windows")}
    out["fonts"] = sorted(font_sets(mods, sel).values())
    pics = [sel.get("wallpaper", {}).get(k) for k in ("file", "dark_file")]
    if any(isinstance(wp, str) and wp and "/" not in wp and (HERE / WALLS / wp).is_file() for wp in pics):
        # not the user's own picture
        out["wallpaper"] = ["wallpapers/caramos-wallpapers"]
    return {slot: keys for slot, keys in out.items() if keys}


def font_sets(mods, sel):
    """{option key: its set} for the options of Phông chữ whose pick is a font CaramOS Looks downloads (a choice with
    "set", "fonts/caramos-…")."""
    w = sel.get("fonts", {})
    m = mods["fonts"].get(w.get("use"), {})
    return {o["key"]: c["set"] for o in m.get("options", []) for c in o.get("choices", [])
            if c.get("set") and w.get(o["key"]) == c["value"]}


def module_sets(slot, m):
    """The caramos-* sets of a module of icons, cursor or windows, for both variants."""
    if slot == "windows":
        names, folder = [v.get("theme") for v in m.get("set", {}).values()], "themes"
    else:
        s = m.get("set")
        names, folder = (s.values() if isinstance(s, dict) else [s]), "icons"
    return sorted({f"{folder}/{n}" for n in names if isinstance(n, str) and n.startswith(PREFIX)})


def place(key, system=False):
    m = SET.match(key)
    if not m:
        raise ValueError(f"{key!r}: not icons/caramos-…, themes/caramos-…, wallpapers/caramos-… or fonts/caramos-…")
    return (SYSTEM_FOLDERS if system else FOLDERS)[m.group(1)], m.group(2)


def here(key, system=False):
    """Whether the set is on the computer, in the account's folder or in the one for every account (system: only
    there)."""
    return any((folder / name).is_dir() for folder, name in (place(key, s) for s in ((True,) if system else (False, True))))


def get(name, limit, progress=None):
    """The file name of the release, at most limit bytes."""
    req = urllib.request.Request(URL + name, headers={"User-Agent": "caramos-looks"})
    buf = bytearray()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            while chunk := r.read(CHUNK):
                buf += chunk
                if len(buf) > limit:
                    raise DownloadError(BROKEN)
                if progress:
                    progress(len(buf))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise DownloadError(OFFLINE) from e
    return bytes(buf)


def manifest():
    """The release's manifest.json, once its signature checks out; copies go to CACHE and NEWEST. When it is older than the
    newest one that was here, that one counts: a set that both releases have is still installed, and one that is only in
    the older release is not. By the version alone, so a computer whose clock is wrong gets the same answer. A release
    that was taken back needs a new one with a higher version."""
    data = get("manifest.json", MANIFEST_MAX)
    sig = get("manifest.json.sig", SIG_MAX)
    m = checked(data, sig)
    newest = cached_manifest()
    if newest and version(m) < version(newest):
        return newest
    for folder in (CACHE, NEWEST):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            for name, content in (("manifest.json", data), ("manifest.json.sig", sig)):
                tmp = folder / f".{name}.new"
                tmp.write_bytes(content)
                tmp.replace(folder / name)
        except OSError:
            pass
    return m


def version(m):
    """(0, 4, 0) of a manifest of the release 0.4.0; one without a version is older than all."""
    v = str(m.get("version"))
    return tuple(map(int, v.split("."))) if re.fullmatch(r"\d{1,9}(\.\d{1,9}){2}", v, re.ASCII) else ()


def cached_manifest():
    """The newest manifest that CACHE and NEWEST hold, checked again against KEY; None when neither has one that checks
    out."""
    found = []
    for folder in (CACHE, NEWEST):
        try:
            data = (folder / "manifest.json").read_bytes()[:MANIFEST_MAX + 1]
            sig = (folder / "manifest.json.sig").read_bytes()[:SIG_MAX + 1]
            if len(data) <= MANIFEST_MAX and len(sig) <= SIG_MAX:
                found.append(checked(data, sig))
        except (OSError, ValueError, DownloadError):
            pass
    return max(found, key=version, default=None)


def to_download(keys, sets, system=False):
    """Bytes to download for keys and what they need that are not here yet; None when the manifest lacks one."""
    try:
        # A set already here needs nothing from the release (CaramOS's own PACKAGED ones are never in it).
        return sum(sets[k]["size"] for k in closure(sets, [k for k in keys if not here(k, system)]) if not here(k, system))
    except DownloadError:
        return None


def checked(data, sig):
    """A manifest and its signature -> the manifest, if the signature checks out against KEY and it is well formed."""
    with tempfile.TemporaryDirectory(prefix="caramos-looks-") as d:
        d = pathlib.Path(d)
        (d / "manifest.json").write_bytes(data)
        (d / "manifest.json.sig").write_bytes(sig)
        # Its own home: gpgv reads no keyring but KEY and never touches ~/.gnupg.
        r = subprocess.run(["gpgv", "--homedir", str(d), "--keyring", str(KEY), str(d / "manifest.json.sig"),
                            str(d / "manifest.json")], capture_output=True)
    if r.returncode != 0:
        raise DownloadError(BAD_SIGNATURE)
    m = json.loads(data)
    if m.get("schema") != 1 or not isinstance(m.get("sets"), dict):
        raise DownloadError(BAD_SIGNATURE)
    for key, s in m["sets"].items():
        ok = (SET.match(key) and FILE.match(str(s.get("file", ""))) and re.fullmatch(r"[0-9a-f]{64}", s.get("sha256", ""))
              and isinstance(s.get("size"), int) and 0 < s["size"] <= ARCHIVE_MAX
              and all(isinstance(n, str) and SET.match(n) for n in s.get("needs", [])))
        if not ok:
            raise DownloadError(BAD_SIGNATURE)
    return m


def closure(sets, keys):
    """keys and every set they need, each once, the needed ones first."""
    out = []

    def visit(k, path=()):
        if k in out:
            return
        if k not in sets:
            raise DownloadError(tr("Bản phát hành mới nhất chưa có bộ {name}. Chọn kiểu khác rồi thử lại.").format(
                name=k.split('/', 1)[1]))
        if k in path:
            return
        for n in sets[k].get("needs", []):
            visit(n, path + (k,))
        out.append(k)
    for k in keys:
        visit(k)
    return out


def unpack(data, root, name, allowed):
    """Unpack the archive of set name into root, after checking every member: inside name/, a folder, a file or a
    relative link that stays in name/ or in a set of allowed."""
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as t:
            members = t.getmembers()
            if len(members) > MEMBERS_MAX:
                raise DownloadError(BROKEN)
            total = 0
            for m in members:
                p = posixpath.normpath(m.name)
                if p != m.name.rstrip("/") or not (p == name or p.startswith(name + "/")):
                    raise DownloadError(BROKEN)
                if m.issym():
                    target = posixpath.normpath(posixpath.join(posixpath.dirname(p), m.linkname))
                    if m.linkname.startswith("/") or target.startswith("..") or target.split("/")[0] not in allowed:
                        raise DownloadError(BROKEN)
                elif not (m.isdir() or m.isfile()):
                    raise DownloadError(BROKEN)
                total += m.size
            if total > UNPACKED_MAX:
                raise DownloadError(BROKEN)
            t.extractall(root, members=members, filter="data")
    except (tarfile.TarError, EOFError, OSError) as e:
        raise DownloadError(BROKEN) from e


def readable(root):
    """Every account may read a set installed for all of them (the archive's modes, without anyone's write bits)."""
    root.chmod(0o755)
    for d, dirs, files in os.walk(root):
        for n in dirs:
            os.chmod(os.path.join(d, n), 0o755)
        for n in files:
            p = os.path.join(d, n)
            if not os.path.islink(p):
                os.chmod(p, 0o644)


def install(key, s, progress=None, system=False):
    folder, name = place(key, system)
    data = get(s["file"], s["size"], progress)
    if len(data) != s["size"] or hashlib.sha256(data).hexdigest() != s["sha256"]:
        raise DownloadError(BROKEN)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix=".caramos-download-", dir=folder))
    try:
        unpack(data, tmp, name, {name} | {place(n)[1] for n in s.get("needs", [])})
        (tmp / name / MARK).write_text(s["sha256"] + "\n")
        if system:
            folder.chmod(0o755)
            readable(tmp / name)
        final = folder / name
        if final.is_symlink() or final.exists():
            final.rename(tmp / ".old")
        (tmp / name).rename(final)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if key.startswith("icons/") and shutil.which("gtk-update-icon-cache"):
        subprocess.run(["gtk-update-icon-cache", "-q", "-f", "-t", str(folder / name)], capture_output=True)
    if key.startswith("fonts/") and shutil.which("fc-cache"):  # the apps started next find the font at once
        subprocess.run(["fc-cache", "-f", str(folder / name)], capture_output=True)


def installed(system=False):
    """{key: the SHA-256 its MARK holds, "" without one} of the caramos-* sets in the account's folders (system: in
    the computer's)."""
    out = {}
    for kind, folder in (SYSTEM_FOLDERS if system else FOLDERS).items():
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for d in entries:
            key = f"{kind}/{d.name}"
            if SET.match(key) and d.is_dir() and not d.is_symlink():
                try:
                    out[key] = (d / MARK).read_text(encoding="utf-8").strip()
                except OSError:
                    out[key] = ""
    return out


def outdated(sets, system=False):
    """The installed sets (installed()) whose archive is not the release's any more, the needed ones first."""
    have = installed(system)
    keys = {k for k, sha in have.items() if k in sets and sha not in (sets[k]["sha256"], PACKAGED)}
    return [k for k in closure(sets, sorted(keys)) if k in keys]


def update(keys, sets, progress=None, system=False):
    """Download keys again from the release (outdated()), each replacing the one there in one rename."""
    total = sum(sets[k]["size"] for k in keys)
    done = 0
    for k in keys:
        install(k, sets[k], (lambda n, done=done: progress(done + n, total)) if progress else None, system)
        done += sets[k]["size"]
    return list(keys)


def reach_cursor(name, home=None):
    """Links a pointer set of ~/.local/share/icons from ~/.icons: Ubuntu 24.04's libXcursor looks only there and in
    /usr/share/icons, and the screen showed X11's own rough arrow with a downloaded set (22/12/2026)."""
    home = home or HOME
    link = home / ".icons" / str(name)
    if not SET.match(f"icons/{name}") or not (home / ".local/share/icons" / name / "cursors").is_dir():
        return
    if link.exists() or (SYSTEM_FOLDERS["icons"] / name / "cursors").is_dir():
        return
    try:
        link.parent.mkdir(exist_ok=True)
        if link.is_symlink():  # to a set that is gone
            link.unlink()
        link.symlink_to(pathlib.Path("../.local/share/icons") / name)
    except OSError as e:
        print(f"{link}: {e}", file=sys.stderr)


def remove(key, system=False):
    """Delete a downloaded set: renamed out of the way first, so what is left of a failed delete is never taken for
    the set. -> whether there was one."""
    folder, name = place(key, system)
    d = folder / name
    if d.is_symlink() or not d.is_dir():
        return False
    tmp = pathlib.Path(tempfile.mkdtemp(prefix=".caramos-download-", dir=folder))
    try:
        d.rename(tmp / name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    link = HOME / ".icons" / name
    if key.startswith("icons/") and link.is_symlink() and not link.exists():  # reach_cursor's
        link.unlink(missing_ok=True)
    return True


# What going back to CaramOS's own look deletes (prune): the themes, icons and fonts a look downloaded, about 140 MB for
# the macOS look. The wallpapers stay: a picture of them may be the desktop's, picked by hand in Cài đặt.
PRUNED = ("icons", "themes", "fonts")


def prune(keep=()):
    """Delete the account's downloaded sets (in FOLDERS, of a kind in PRUNED) but those in keep. Only a folder with the
    MARK of a download: a caramos-* folder without one, a link, a package's copy and the sets for every account stay.
    -> the keys deleted."""
    gone = []
    for key, sha in installed().items():
        if key in keep or not sha or sha == PACKAGED or key.split("/", 1)[0] not in PRUNED:
            continue
        try:
            if remove(key):
                gone.append(key)
        except OSError:  # in use or not ours to delete: left for "Bộ đã tải về"
            pass
    return gone


def ensure(keys, progress=None, system=False):
    """Download and unpack the sets of keys that are not here yet, with the sets they need. system: for every account
    (as root). progress(done, total) gets the bytes downloaded so far. -> the sets installed."""
    if all(here(k, system) for k in keys):
        return []
    sets = manifest()["sets"]
    todo = [k for k in closure(sets, [k for k in keys if not here(k, system)]) if not here(k, system)]
    total = sum(sets[k]["size"] for k in todo)
    done = 0
    for k in todo:
        install(k, sets[k], (lambda n, done=done: progress(done + n, total)) if progress else None, system)
        done += sets[k]["size"]
    return todo


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    try:
        for k in ensure(argv, lambda d, t: print(f"{d / 1e6:.1f}/{t / 1e6:.1f} MB", end="\r", flush=True)):
            print(f"\n{k}")
    except DownloadError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main(sys.argv[1:])
