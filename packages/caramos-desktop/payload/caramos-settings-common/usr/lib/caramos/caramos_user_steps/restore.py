"""Linux Mint's look back for one account (design 4.3): the command `caramos-restore-mint-look`, and what the next login
does for it.

The command only writes a request, ~/.local/state/caramos/restore-mint-look: the id of the copy that the conversion
made (~/.local/share/caramos/before-caramos), an id of its own, and the number of tries. A running desktop would write
its own values over what is loaded, so everything else happens at the next login, before the desktop starts, in two
runs:

1. 69caramos-restore-input-method starts input_method_first: im-config, right after it, decides with ~/.xinputrc.
2. 97caramos-user-steps starts restore: all of it. The input method is done again there, for the first run may have been
   cut.

What the account has at this moment is saved first, into before-mint-look/ next to the other copy, with the id of the
request. Then dconf, Xfce's channels, the applet settings, the panel items and the input method are those of the copy
again, and what the copy does not have goes. The packages of CaramOS stay installed, with their defaults: a dconf key
that the person never changed on Mint gets Mint's default as a value of its own, and the file
~/.config/caramos/mint-look keeps CaramOS's folders out of XDG_CONFIG_DIRS (62caramos-xfce-defaults).

Files that CaramOS Looks put into the home would show on Mint's desktop: its copies of Cinnamon's applets run instead of
Mint's, and its gtk.css counts for every program. They move into before-mint-look/look. Not when the copy itself shows
such a look, for its settings need them.

Every step can be repeated. A run that was cut is done again at the next login (main.py counts the tries).
"""

from __future__ import annotations

import json
import os
import pwd
import re
import shutil
import signal
import sys
import sysconfig
import tempfile
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import convert, input_method
from .old_defaults import OldDefaults
from .session import XFCONF_FOLDER, Session, _xfconf_from_file
from .stamp import ID_RE, NUMBER_RE, REQUEST, read_regular, remove, swap, sync_folder, write_file

SAVED = Path(*convert.SAVED_IN) / convert.SAVED
NOW = "before-mint-look"
# The first run ends itself before the 20 seconds of its snippet do.
FIRST_UNTIL = 12.0
XFCONFD_WAIT = 3.0

COMPILER = Path("usr/lib") / (sysconfig.get_config_var("MULTIARCH") or "") / "glib-2.0/glib-compile-schemas"
CURRENT_DESKTOP = {"cinnamon": "X-Cinnamon", "xfce": "XFCE"}

# Of CaramOS Looks, below ~/.config. What says that the look for every account and the level of the animations were
# picked already stays: without these Looks would do it again at the next login.
LOOKS = Path("caramos/look")
LOOKS_STAYS = frozenset(("system", "motion.json", "motion-machine"))
LOOKS_FILES = ("menus/applications-merged/caramos-looks-order.menu", "systemd/user/caramos-look-*",
               "systemd/user/timers.target.wants/caramos-look-*")
GTK_FILES = (Path("gtk-3.0/gtk.css"), Path("gtk-4.0/gtk.css"))
GTK_MARK = b"/* caramos-look-preview */"
# Its copies of applets: the code of each one names CaramOS.
APPLETS = Path(".local/share/cinnamon/applets")
APPLET_CODE = (".js", ".json")

MINT_LOOK_TEXT = b"""\
This account has the look of Linux Mint (caramos-restore-mint-look). Without this file Xfce shows CaramOS's defaults.
"""


class RestoreError(RuntimeError):
    """The restore stops here; the next login tries it again."""


# --- the request ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Request:
    copy: str
    ident: str
    tries: int = 0


def read_request(home: Path) -> Request | None:
    """None when there is none, or none that can be read."""
    try:
        words = read_regular(home / REQUEST, 1024).decode("ascii").split()
    except (OSError, UnicodeDecodeError):
        return None
    if len(words) != 3 or not all(ID_RE.match(word) for word in words[:2]) or not NUMBER_RE.match(words[2]):
        return None
    return Request(words[0], words[1], int(words[2]))


def write_request(home: Path, request: Request) -> None:
    (home / REQUEST).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_file(home / REQUEST, f"{request.copy} {request.ident} {request.tries}\n".encode("ascii"))


def remove_request(home: Path) -> None:
    (home / REQUEST).unlink(missing_ok=True)
    sync_folder((home / REQUEST).parent)


def saved_id(home: Path) -> str | None:
    """The id of the copy that the conversion made; None without a finished one."""
    return convert._saved_id(home / SAVED)


def _typed_with(saved: Path) -> str:
    """The word for the input method in info.json."""
    try:
        return str(json.loads(read_regular(saved / convert.INFO, 1 << 16)).get("input_method", "none"))
    except (OSError, ValueError, AttributeError):
        return "none"


# --- at the login --------------------------------------------------------------------------------------------------


def _check_time(deadline: float | None) -> Callable[[], None]:
    def check_time() -> None:
        if deadline is not None and time.monotonic() >= deadline:
            raise RestoreError("no time left, the rest follows at the next login")

    return check_time


def _check(session: Session, saved: Path) -> None:
    """Whether all of it can be done. Nothing is changed before."""
    convert._check_places(session)
    channels = [path.stem for path in (session.config_home / XFCONF_FOLDER).glob("*.xml")]
    convert._check_removable(session, channels, input_method.FCITX5, LOOKS)
    input_method.check_back(session, saved, _typed_with(saved))


def input_method_first(session: Session, saved: Path, *, ident: str, root: Path = Path("/"),
                       deadline: float | None = None) -> None:
    """Before im-config. In a later try this also saves what the person set since the one before."""
    _check(session, saved)
    convert._save(session, ident, root, _check_time(deadline), name=NOW)
    input_method.give_back(session, saved, _typed_with(saved))


def restore(session: Session, saved: Path, *, ident: str, again: bool = False, root: Path = Path("/"),
            deadline: float | None = None) -> None:
    """The account as in the copy `saved`. `ident`: the id of the request. `again`: an earlier try was cut or failed,
    and the person may have set something since, which is saved too; the first run of this login may not have done it.
    After `deadline` (time.monotonic) nothing new is started."""
    check_time = _check_time(deadline)
    now = saved.with_name(NOW)
    _check(session, saved)
    if again or convert._saved_id(now) != ident:
        convert._save(session, ident, root, check_time, name=NOW)
    text = convert._content(saved / convert.DUMP, follow=False).decode("utf-8", "surrogateescape")
    values = {convert._path(group, key): value for group, key, value in convert._entries(text)}
    # Worked out before anything is changed: it is the step that needs most from the system.
    mints = _mints_values(session, set(values), root, check_time)
    if not _shows_a_look(saved, values):
        _put_looks_aside(session, now / "look")
    _load(session, text, set(values), mints, root, check_time)
    _bring_channels(session, saved / "xfconf", check_time)
    for name, place in (("spices", convert.SPICES), ("panel", convert.PANEL)):
        swap(saved / name, session.config_home / place,
             lambda old, new: convert._copy(old, new, check_time, private=False))
    input_method.give_back(session, saved, _typed_with(saved))
    input_method.write(session.home / convert.MINT_LOOK, MINT_LOOK_TEXT)


def _mints_values(session: Session, held: set[str], root: Path, check_time: Callable[[], None]) -> dict[str, str]:
    """Mint's default for every key that CaramOS has one for and the person had no value of. As GSettings gives it with
    all schemas and overrides but CaramOS's. A key without a schema is part of a list that is the person's again."""
    wanted = set(convert.default_keys(root, run=session.run).dconf) - held
    paths = {}
    for line in convert._output(session.run, ["gsettings", "list-schemas", "--print-paths"]).splitlines():
        schema, _, path = line.partition(" ")
        paths[schema] = path.strip()
    folders = {path.rpartition("/")[0] + "/" for path in wanted}
    values: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="caramos-mint-") as schemas:
        for file in (root / convert.SCHEMAS).iterdir():
            if not file.name.startswith("zz_caramos") and file.name != "gschemas.compiled":
                os.symlink(file, os.path.join(schemas, file.name))
        convert._output(session.run, [str(root / COMPILER), schemas])
        # The login may not have the name of the desktop yet, and an override can be for one desktop only.
        environ = {"XDG_CURRENT_DESKTOP": CURRENT_DESKTOP[session.desktop], **session.environ,
                   "GSETTINGS_SCHEMA_DIR": schemas, "GSETTINGS_BACKEND": "memory"}
        for schema in sorted(schema for schema, path in paths.items() if path in folders):
            check_time()
            listed = convert._output(session.run, ["gsettings", "list-recursively", schema], env=environ)
            for line in listed.splitlines():
                # It lists the schemas below this one too, each line with its own name.
                name, key, value = line.split(" ", 2)
                path = paths.get(name, "") + key
                if path in wanted:
                    values[path] = value
    return values


def _load(session: Session, text: str, values: set[str], mints: dict[str, str], root: Path,
          check_time: Callable[[], None]) -> None:
    """The copy's values and Mint's defaults in one load, then what is in neither goes. In this order a copy that dconf
    refuses changes nothing."""
    for path, value in sorted(mints.items()):
        folder, _, key = path.rpartition("/")
        text += f"\n[{folder.strip('/') or '/'}]\n{key}={value}\n"
    environ = dict(session.environ, DCONF_PROFILE=str(root / convert.USER_ONLY_PROFILE))
    convert._output(session.run, ["dconf", "load", "/"], env=environ, encoding="utf-8", errors="surrogateescape",
                    input=text)
    held = {convert._path(group, key) for group, key, _ in convert._entries(convert._dump(session, root))}
    for path in convert._resets(held, held - values - mints.keys()):
        check_time()
        convert._dconf(session, root, "reset", *(["-f", path] if path.endswith("/") else [path]))
    session.log(f"restore: {len(values)} dconf values are back, {len(mints)} have Linux Mint's default")


def _bring_channels(session: Session, source: Path, check_time: Callable[[], None]) -> None:
    folder = session.config_home / XFCONF_FOLDER
    old = {path.name for path in folder.glob("*.xml")}
    new = {path.name for path in source.glob("*.xml")}
    if not old and not new:
        return
    _stop_xfconfd(session)
    for name in sorted(old | new):
        check_time()
        swap(source / name, folder / name, lambda file, place: convert._copy(file, place, check_time, private=False))


def _stop_xfconfd(session: Session) -> None:
    """One that is left from the session before holds the values of then, and saves them again. The next program that
    asks for a value starts another."""
    call = ["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus", "--object-path", "/org/freedesktop/DBus",
            "--method", "org.freedesktop.DBus.GetConnectionUnixProcessID", "org.xfce.Xfconf"]
    try:
        match = re.fullmatch(r"\(uint32 ([0-9]+),\)\s*", session.run(call).stdout)
    except FileNotFoundError:
        return
    if match is None:
        return
    for number in (signal.SIGTERM, signal.SIGKILL):
        until = time.monotonic() + XFCONFD_WAIT
        try:
            os.kill(int(match[1]), number)
            while time.monotonic() < until:
                time.sleep(0.02)
                os.kill(int(match[1]), 0)
        except ProcessLookupError:
            return


# --- CaramOS Looks -------------------------------------------------------------------------------------------------


def _shows_a_look(saved: Path, values: dict[str, str]) -> bool:
    """As convert.shows_a_look, for the settings in the copy."""
    theme = _xfconf_from_file(saved / "xfconf/xsettings.xml", "/Net/ThemeName")
    return (theme in [["string", name] for name in convert.LOOK_THEMES]
            or f"'{convert.LOOK_EXTENSION}'" in values.get("/org/cinnamon/enabled-extensions", ""))


def _looks_files(session: Session) -> tuple[list[Path], list[Path]]:
    """What CaramOS Looks has put into the config home, and its applets."""
    config = session.config_home
    files = [path for path in sorted((config / LOOKS).glob("*")) if path.name not in LOOKS_STAYS]
    files += [config / path for path in GTK_FILES if _starts_with_mark(config / path)]
    files += [path for pattern in LOOKS_FILES for path in sorted(config.glob(pattern))]
    return files, [path for path in sorted((session.home / APPLETS).glob("*")) if _names_caramos(path)]


def places(session: Session) -> list[Path]:
    """Every place that the restore can write in, as convert.places names those of the conversion. caramos-convert tries
    the way back on a copy of the computer too, and what changes there outside of these keeps it from converting."""
    files, applets = _looks_files(session)
    others = [*files, *applets, *input_method.places_back(session, session.home / SAVED)]
    return [*convert.places(session), *(Path(os.path.realpath(path.parent), path.name) for path in others)]


def _put_looks_aside(session: Session, aside: Path) -> None:
    config = session.config_home
    files, applets = _looks_files(session)
    moves = [(path, aside / ".config" / path.relative_to(config)) for path in files]
    moves += [(path, aside / path.relative_to(session.home)) for path in applets]
    for path, target in moves:
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        free, number = target, 0
        while os.path.lexists(free):
            number += 1
            free = target.with_name(f"{target.name}.{number}")
        shutil.move(path, free)
        sync_folder(free.parent)
        sync_folder(path.parent)
    if moves:
        session.log(f"restore: {len(moves)} files and folders of CaramOS Looks are in {aside.parent.name}/{aside.name}")


def _starts_with_mark(path: Path) -> bool:
    try:
        return read_regular(path, len(GTK_MARK)) == GTK_MARK
    except OSError:
        return False


def _names_caramos(applet: Path) -> bool:
    if applet.is_symlink():
        return False
    for folder, _, names in os.walk(applet):
        for name in names:
            try:
                if name.endswith(APPLET_CODE) and b"caramos" in read_regular(
                        Path(folder, name), convert.MAX_FILE_BYTES, follow=False).lower():
                    return True
            except OSError:
                continue
    return False


# --- the command ---------------------------------------------------------------------------------------------------

TEXTS = {
    "vi": {
        "usage": "Cách dùng: caramos-restore-mint-look [--yes | --cancel]\n"
                 "Đưa tài khoản này về giao diện Linux Mint, như trước khi chuyển sang CaramOS.\n\n"
                 "  --yes     không hỏi lại\n"
                 "  --cancel  hủy yêu cầu khi chưa đăng xuất\n"
                 "  --help    hiện hướng dẫn này",
        "root": "Lệnh này chỉ đổi giao diện của tài khoản đang chạy nó.\n"
                "Bạn chạy lại bằng tài khoản của mình, không dùng sudo.",
        "no_copy": "Tài khoản này không có cài đặt Mint nào được cất lại.",
        "ask": "Trả lại giao diện Linux Mint cho tài khoản này?\n\n"
               "Hình nền, thanh tác vụ và cài đặt ứng dụng sẽ về như hồi dùng Linux Mint.\n"
               "Tài liệu của bạn không đổi. Các tài khoản khác trên máy cũng không đổi.\n"
               "Cài đặt bạn đang dùng được cất trong ~/.local/share/caramos/before-mint-look.",
        "ask_back": "Bộ gõ cũ cũng trở lại, và Lotus không tự chạy nữa.",
        "ask_auto": "Bộ gõ trở lại như hồi dùng Linux Mint, và Lotus không tự chạy nữa.",
        "ask_none": "Hồi đó tài khoản này chưa có bộ gõ, nên bạn vẫn gõ bằng Lotus.",
        "ask_gone": "Bộ gõ cũ không còn trên máy, nên bạn vẫn gõ bằng Lotus.",
        "prompt": "Gõ c rồi nhấn Enter để đồng ý, chỉ nhấn Enter để thôi: ",
        "declined": "Chưa có gì thay đổi.",
        "both_back": "Bạn đăng xuất rồi đăng nhập lại, giao diện Mint và bộ gõ cũ sẽ trở lại.",
        "look_back": "Bạn đăng xuất rồi đăng nhập lại, giao diện Mint sẽ trở lại.",
        "undo": "Nếu đổi ý trước khi đăng xuất, bạn chạy: caramos-restore-mint-look --cancel",
        "cancelled": "Đã hủy. Bạn vẫn dùng giao diện CaramOS.",
        "cancelled_late": "Đã hủy. Máy đã thử trả lại giao diện Mint nhưng chưa xong,\n"
                          "nên một phần cài đặt có thể đã đổi.\n"
                          "Cài đặt trước lần thử đó nằm trong ~/.local/share/caramos/before-mint-look.",
        "nothing": "Không có yêu cầu nào đang chờ.",
        "failed": "Chưa ghi lại được yêu cầu: {}",
    },
    "en": {
        "usage": "Usage: caramos-restore-mint-look [--yes | --cancel]\n"
                 "Give this account the Linux Mint desktop it had before CaramOS.\n\n"
                 "  --yes     do not ask\n"
                 "  --cancel  take the request back before you log out\n"
                 "  --help    show this text",
        "root": "This command changes the look of the account that runs it.\n"
                "Run it as yourself, without sudo.",
        "no_copy": "No Linux Mint settings were kept for this account.",
        "ask": "Bring back the Linux Mint look for this account?\n\n"
               "Wallpaper, taskbar and app settings go back to how they were on Linux Mint.\n"
               "Your documents and the other accounts on this computer stay as they are.\n"
               "The settings you use now are kept in ~/.local/share/caramos/before-mint-look.",
        "ask_back": "Your old input method comes back too, and Lotus no longer starts automatically.",
        "ask_auto": "You type as you did on Linux Mint, and Lotus no longer starts automatically.",
        "ask_none": "This account had no input method then, so you keep typing with Lotus.",
        "ask_gone": "Your old input method is no longer installed, so you keep typing with Lotus.",
        "prompt": "Type y and press Enter to continue, or just press Enter to stop: ",
        "declined": "Nothing was changed.",
        "both_back": "Log out and log in again to get the Mint look and your old input method back.",
        "look_back": "Log out and log in again to get the Mint look back.",
        "undo": "Changed your mind? Before you log out, run: caramos-restore-mint-look --cancel",
        "cancelled": "Cancelled. You keep the CaramOS look.",
        "cancelled_late": "Cancelled. A login has already tried to bring the Mint look back, but did not\n"
                          "finish, so some settings may have changed.\n"
                          "The settings from before that are in ~/.local/share/caramos/before-mint-look.",
        "nothing": "There is no request to cancel.",
        "failed": "The request could not be saved: {}",
    },
}
YES = frozenset(("c", "có", "co", "y", "yes"))


def command(argv: list[str], *, root: Path = Path("/"), environ: Mapping[str, str] | None = None) -> int:
    """`caramos-restore-mint-look [--yes | --cancel]`. Exit 1 when nothing was asked for, 2 on wrong arguments."""
    environ = dict(os.environ if environ is None else environ)
    text = TEXTS[_language(environ)]
    if argv in (["--help"], ["-h"]):
        print(text["usage"])
        return 0
    if argv not in ([], ["--yes"], ["--cancel"]):
        print(text["usage"], file=sys.stderr)
        return 2
    if os.geteuid() == 0:
        print(text["root"], file=sys.stderr)
        return 1
    home = environ.get("HOME", "")
    home = Path(home if home.startswith("/") else pwd.getpwuid(os.getuid()).pw_dir)
    waiting = read_request(home)
    try:
        if argv == ["--cancel"]:
            if not os.path.lexists(home / REQUEST):
                print(text["nothing"])
                return 0
            remove_request(home)
            # The first run of a login counts no try. What it saved before it changed the input method has this id.
            begun = waiting is not None and (
                waiting.tries or convert._saved_id((home / SAVED).with_name(NOW)) == waiting.ident)
            print(text["cancelled_late" if begun else "cancelled"])
            return 0
        copy = saved_id(home)
        if copy is None:
            print(text["no_copy"], file=sys.stderr)
            return 1
        typed_with = _typed_with(home / SAVED)
        had, installed = _had(home, root, environ)
        if not argv:
            if installed:
                typing = "ask_auto" if typed_with == "none" else "ask_back"
            else:
                typing = "ask_gone" if had else "ask_none"
            print(text["ask"], text[typing], "", sep="\n")
            if not _agrees(text["prompt"]):
                print(text["declined"])
                return 1
        # A request that is waiting keeps its id: its first try may have saved the settings of before.
        ident = waiting.ident if waiting is not None and waiting.copy == copy else str(uuid.uuid4())
        write_request(home, Request(copy, ident))
    except OSError as error:
        print(text["failed"].format(error.strerror or error), file=sys.stderr)
        return 1
    print(text["both_back" if installed and typed_with != "none" else "look_back"])
    print(text["undo"])
    return 0


def _agrees(prompt: str) -> bool:
    try:
        return input(prompt).strip().lower() in YES
    except EOFError:
        print()
        return False


def _had(home: Path, root: Path, environ: dict[str, str]) -> tuple[str, bool]:
    """The input method that the account had on Mint, and whether it can still start."""
    session = Session(desktop="", home=home, user="", uid=os.getuid(), environ=environ, log=lambda message: None,
                      old_defaults=OldDefaults(), root=root)
    name = input_method.had(session, home / SAVED)
    return name, input_method.is_installed(session, name)


def _language(environ: Mapping[str, str]) -> str:
    """As caramos-ota tells it (caramos_ota/i18n.py): the first of these variables that names a language."""
    for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        code = re.split(r"[.@_]", environ.get(name, "").strip().split(":")[0])[0]
        if code and (code not in ("C", "POSIX") or name != "LANGUAGE"):
            return "vi" if code == "vi" else "en"
    return "en"
