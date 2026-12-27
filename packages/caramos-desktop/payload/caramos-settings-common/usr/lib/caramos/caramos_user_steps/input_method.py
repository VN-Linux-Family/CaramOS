"""The input method of a converted account (design 4.3): Lotus takes over, and what the person had is in the copy.

Linux Mint has no Vietnamese input method of its own, so most people added one: IBus (ibus-unikey, ibus-bamboo) or
Fcitx, chosen in Mint's "Input Method" window (im-config, which writes ~/.xinputrc), in lines like `export
GTK_IM_MODULE=ibus` in ~/.profile, and with a login entry like `ibus-daemon -drx`. Any of these keeps Lotus from
working. The conversion saves them (save) and then takes them away (take_over).

Who types another language keeps their own input method: Lotus types Vietnamese only. Fcitx 5 holds several methods side
by side, so there the Vietnamese ones become Lotus and every other stays. IBus and the like cannot run beside Fcitx, so
an account whose IBus has an engine for another language, or that uses an input method made for one, goes on as before
(keep_own). So does an account that is not converted and types with IBus, whatever the language: nothing else of it
changed. When that cannot be, it types with Lotus (not_converted).

An account that gets Linux Mint's look back (restore.py) gets the files of the copy back too, and keeps that input
method from then on (give_back).

~/.config/caramos/input-method holds one word. `caramos`: Lotus took over, or had to; at login
98caramos-input-method repeats CaramOS's variables after the lines of ~/.profile and ~/.xprofile, two files that are
only read here. `own`: the person's own input method; /etc/profile.d/caramos-fcitx5.sh sets nothing then. No file: an
account that CaramOS made, or one that was never asked.

Every change is worked out from what is there now (_plan), and the word is written last: a run that was cut is repeated
and does only what is left.
"""

from __future__ import annotations

import os
import re
import shlex
import stat
from collections.abc import Callable
from pathlib import Path

from .session import Session
from .stamp import TEMPORARY_RE, locked, make_folder, read_regular, swap, sync_folder, write_file, write_new

SAVED = "input-method"
WORD = Path(".config/caramos/input-method")
TAKEN_OVER, OWN = "caramos", "own"
SKEL = Path("etc/skel")
# The shell reads WORD, and im-config ~/.xinputrc, from the home folder, whatever XDG_CONFIG_HOME says.
XINPUTRC = Path(".xinputrc")
PROFILES = (Path(".profile"), Path(".xprofile"))
FCITX5 = Path("fcitx5")
PROFILE = "profile"
AUTOSTART = Path("autostart")
# systemd's environment of the account, as caramos-fcitx5-lotus-enable copies it there.
ENVIRONMENT = Path("environment.d/90-fcitx5-lotus.conf")
MAX_FILE_BYTES = 64 * 1024 * 1024

# The login entries that start Fcitx (/etc/xdg/autostart); an entry of the same name in the home folder replaces them.
FCITX = ("fcitx", "fcitx5")
FCITX5_ENTRIES = ("caramos-fcitx5-lotus-enable.desktop", "org.fcitx.Fcitx5.desktop")
HIDDEN = b"""[Desktop Entry]
# CaramOS: this account types with its own input method (~/.config/caramos/input-method), so this entry does nothing.
Type=Application
Name=Fcitx 5
Hidden=true
"""

RUN_IM_RE = re.compile(r"""^\s*run_im\s+["']?([A-Za-z0-9_-]+)""")
VARIABLE_RE = re.compile(r"""(?:^|[\s;])GTK_IM_MODULE=["']?([A-Za-z0-9_-]+)""")
# The program behind each name that im-config has for one of these.
PROGRAMS = {"ibus": "ibus-daemon", "fcitx": "fcitx", "fcitx5": "fcitx5"}
# These let im-config choose, or say that there is none: no answer.
NO_ANSWER = frozenset(("auto", "cjkv", "default", "none"))
STARTS_ANOTHER = frozenset(("ibus-daemon", "ibus", "fcitx"))
# Input methods that im-config knows besides IBus and Fcitx: made for Japanese, Chinese, Korean or Thai.
OTHER_LANGUAGES = frozenset(("uim", "hime", "gcin", "scim", "thai", "kinput2", "xsunpinyin"))
# IBus: what the person picked in its own window, and in Cinnamon's list of keyboard layouts.
IBUS_ENGINES = "/desktop/ibus/general/preload-engines"
CINNAMON_SOURCES = "/org/cinnamon/desktop/input-sources/sources"
# A keyboard layout, or an engine for Vietnamese (ibus-unikey, ibus-bamboo, ibus-m17n, ibus-table and others).
LAYOUT_OR_VIETNAMESE_RE = re.compile(r"(?i)^xkb:|^m17n:vi:|unikey|bamboo|telex|viqr|\bvni\b|teni|lotus")
# Whom im-config takes for a language when it chooses by itself: `zh_CN,fcitx5:zh_TW,fcitx5`.
IM_CONFIG = Path("etc/default/im-config")
PREFERRED_RE = re.compile(r"""^\s*IM_CONFIG_PREFERRED_RULE=["']?([^"'\s]*)""")
# Fcitx 5's own names for its two Vietnamese input methods that Lotus replaces.
VIETNAMESE = frozenset(("unikey", "bamboo"))
LOTUS = "lotus"
SECTION_RE = re.compile(r"^\[(.+)\]\s*$")
GROUP_RE = re.compile(r"^Groups/[0-9]+$")
ITEM_RE = re.compile(r"^(Groups/[0-9]+)/Items/([0-9]+)$")

Plan = list[tuple[Path, "bytes | None"]]


# --- what the account types with -------------------------------------------------------------------------------------


def _bytes(path: Path) -> bytes | None:
    """The content of a file; None when there is none that can be read."""
    try:
        return read_regular(path, MAX_FILE_BYTES)
    except OSError:
        return None


def _lines(path: Path) -> list[str]:
    """The lines of a file, without those that are comments."""
    text = (_bytes(path) or b"").decode("utf-8", "surrogateescape")
    return [line for line in text.splitlines() if not line.lstrip().startswith("#")]


# ~/.xinputrc of a new account up to 2.0.0~test4, without im-config's signature line: still CaramOS's (lab-20, fault 4;
# caramos-fcitx5-lotus-enable gives the account the signed one).
UNSIGNED_XINPUTRC = b"run_im fcitx5\n"


def _is_skels(session: Session, path: Path, relative: Path) -> bool:
    """Whether a file has the bytes of the one CaramOS gives a new account, or gave it before."""
    content = _bytes(path)
    if content is not None and relative == XINPUTRC and content == UNSIGNED_XINPUTRC:
        return True
    return content is not None and content == _bytes(session.root / SKEL / relative)


def _has_ours(session: Session) -> bool:
    """Whether ~/.xinputrc is CaramOS's: Lotus takes over, whatever else is there. So a run that was cut after it had
    replaced that file is finished as it began."""
    return _is_skels(session, session.home / XINPUTRC, XINPUTRC)


def places(session: Session) -> list[Path]:
    """Every file that take_over, keep_own and not_converted can write or remove (convert.places)."""
    config = session.config_home
    return [session.home / WORD, session.home / XINPUTRC, config / FCITX5 / PROFILE, config / ENVIRONMENT,
            *(config / AUTOSTART / name for name in FCITX5_ENTRIES), *_login_entries(session)]


def _named(session: Session, xinputrc: Path | None = None, fcitx5: Path | None = None) -> str:
    """The input method that the account's files name, in im-config's words; "" when they name none. With the two paths:
    what they named when these were saved."""
    xinputrc, fcitx5 = xinputrc or session.home / XINPUTRC, fcitx5 or session.config_home / FCITX5
    if not _is_skels(session, xinputrc, XINPUTRC):
        names = [match[1] for line in _lines(xinputrc) if (match := RUN_IM_RE.match(line))]
        if names and names[-1] not in NO_ANSWER:
            return _fcitx(names[-1], fcitx5)
    variable = _variable(session)
    if variable and variable not in NO_ANSWER:
        return _fcitx(variable, fcitx5)
    lines = _lines(fcitx5 / PROFILE)
    if any(not name.startswith("keyboard-") for _, name in _items(_sections(lines))):
        return "fcitx5"
    return ""


def _variable(session: Session) -> str:
    """What the account's own lines set GTK_IM_MODULE to; "" without one. It wins over what im-config was told."""
    names = [name for profile in PROFILES for line in _lines(session.home / profile)
             for name in VARIABLE_RE.findall(line)]
    return names[-1] if names else ""


def _fcitx(name: str, fcitx5: Path) -> str:
    """Programs know Fcitx 4 and Fcitx 5 by the same name."""
    return "fcitx5" if name == "fcitx" and fcitx5.is_dir() else name


def _ibus_engines(read: Callable[[str], str]) -> list[str]:
    """What the account picked in IBus, keyboard layouts too. `read` gives the value of a dconf path, "" without one."""
    engines = re.findall(r"'([^']*)'", read(IBUS_ENGINES))
    engines += re.findall(r"\('ibus', '([^']*)'\)", read(CINNAMON_SOURCES))
    return [engine for engine in engines if engine]


def _ibus_types_another_language(session: Session) -> bool:
    return any(not LAYOUT_OR_VIETNAMESE_RE.search(engine) for engine in _ibus_engines(session.dconf_read))


def _types_another_language(session: Session, name: str) -> bool:
    """Whether the account types another language with something that cannot run beside Fcitx 5. Without a name in the
    files im-config takes IBus when it is installed, and Cinnamon starts it for the layouts of its own list. Programs
    also reach IBus by another way, such as xim."""
    return name in OTHER_LANGUAGES or (name not in FCITX and _ibus_types_another_language(session))


def _login_entries(session: Session) -> list[Path]:
    """The person's login entries that start another input method."""
    folder = session.config_home / AUTOSTART
    try:
        names = sorted(name for name in os.listdir(folder) if name.endswith(".desktop"))
    except (FileNotFoundError, NotADirectoryError):
        return []
    return [folder / name for name in names if _starts_another(_lines(folder / name))]


def _starts_another(lines: list[str]) -> bool:
    # From the last line to the first: of two lines for one key, that of [Desktop Entry], the first group, counts.
    values = {key.strip(): value.strip() for key, _, value in (line.partition("=") for line in reversed(lines))}
    return values.get("Hidden") != "true" and not STARTS_ANOTHER.isdisjoint(_programs(values.get("Exec", "")))


def _programs(command: str) -> set[str]:
    """The names of the programs that an Exec line starts, also behind `env`, variables, `sleep 5 &&` and in `sh -c`."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ""
    try:
        words = list(lexer)
    except ValueError:
        return set()
    programs: set[str] = set()
    current = ""
    for number, word in enumerate(words):
        if not word.strip("();<>|&"):
            current = ""
        elif current in ("sh", "bash") and word == "-c":
            programs |= _programs("".join(words[number + 1:number + 2]))
        elif not current and word not in ("env", "exec", "nohup") and "=" not in word and not word.startswith("-"):
            current = os.path.basename(word)
            programs.add(current)
    return programs


# --- the profile of Fcitx 5 ------------------------------------------------------------------------------------------


def _sections(lines: list[str]) -> list[list[str]]:
    """The lines of a profile, one list for each section, which starts with its `[name]` (the first one may not)."""
    sections: list[list[str]] = [[]]
    for line in lines:
        if SECTION_RE.match(line):
            sections.append([])
        sections[-1].append(line)
    return sections


def _name(section: list[str]) -> str:
    match = SECTION_RE.match(section[0]) if section else None
    return match[1] if match else ""


def _value(section: list[str], key: str) -> str:
    return next((line.partition("=")[2].strip() for line in section if line.partition("=")[0].strip() == key), "")


def _items(sections: list[list[str]], group: str | None = None) -> list[tuple[int, str]]:
    """(index of the section, input method) of each item of a group, or of all groups, in the order of the items."""
    found = []
    for index, section in enumerate(sections):
        match = ITEM_RE.match(_name(section))
        if match and group in (None, match[1]):
            found.append((int(match[2]), index, _value(section, "Name")))
    return [(index, name) for _, index, name in sorted(found)]


def with_lotus(text: str) -> str:
    """A profile of Fcitx 5 with Lotus in the place of Unikey and Bamboo, or added to the group in use when it has
    neither; every other input method stays where it is. As it is when it lists Lotus; "" when it has no group."""
    sections = _sections(text.split("\n"))
    groups = [index for index, section in enumerate(sections) if GROUP_RE.match(_name(section))]
    if not groups or any(name == LOTUS for _, name in _items(sections)):
        return text if groups else ""
    changed = [index for index in groups
               if any(name in VIETNAMESE for _, name in _items(sections, _name(sections[index])))]
    if not changed:
        order = next((section for section in sections if _name(section) == "GroupOrder"), [])
        in_use = [index for index in groups if _value(sections[index], "Name") == _value(order, "0")]
        changed = [*in_use, *groups][:1]
    dropped = set()
    added: dict[int, list[str]] = {}
    for index in changed:
        group = _name(sections[index])
        items = _items(sections, group)
        lotus = [item for item, name in items if name in VIETNAMESE]
        for item in lotus[:1]:
            sections[item] = _with(sections[item], "Name", LOTUS)
        dropped.update(lotus[1:])
        left = [item for item, _ in items if item not in dropped]
        for number, item in enumerate(left):
            sections[item] = [f"[{group}/Items/{number}]", *sections[item][1:]]
        if not lotus:
            added[left[-1] if left else index] = [f"[{group}/Items/{len(left)}]", "Name=lotus", "Layout=", ""]
        # The method that Ctrl+Space switches to. Who types Chinese goes on doing so with the same key.
        default = _value(sections[index], "DefaultIM")
        others = {name for _, name in items if name not in VIETNAMESE and not name.startswith("keyboard-")}
        if default not in others:
            sections[index] = _with(sections[index], "DefaultIM", LOTUS)
    result = [line for index, section in enumerate(sections) if index not in dropped
              for line in (*section, *added.get(index, ()))]
    return "\n".join(result)


def _taken_over(profile: bytes) -> bytes:
    return with_lotus(profile.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")


def is_taken_over(old: bytes, new: bytes) -> bool:
    """Whether the profile `new` is what take_over made of `old`."""
    return new == _taken_over(old)


def _with(section: list[str], key: str, value: str) -> list[str]:
    """The section with this value for the key, in the place of the old one."""
    keys = [line.partition("=")[0].strip() for line in section]
    at, after = (keys.index(key), keys.index(key) + 1) if key in keys else (1, 1)
    return [*section[:at], f"{key}={value}", *section[after:]]


# --- save ------------------------------------------------------------------------------------------------------------


def has_settings(session: Session) -> bool:
    """Whether there is something of the person's here, also in an account that never saw a desktop."""
    return (os.path.lexists(session.home / XINPUTRC) or os.path.lexists(session.config_home / FCITX5)
            or bool(_login_entries(session)))


def save(session: Session, folder: Path, check_time: Callable[[], None] = lambda: None) -> str:
    """Copy the account's files into `folder`/input-method/: `xinputrc`, `fcitx5/` and `autostart/` (its login entries
    for another input method). What has the bytes of /etc/skel is CaramOS's and is left out; without anything else there
    is no such folder. The caller syncs what is new. Returns the word for info.json: `ibus`, `fcitx5`, `other` or `none`."""
    target = folder / SAVED
    skel = session.root / SKEL
    os.mkdir(target, 0o700)
    if os.path.lexists(session.home / XINPUTRC):
        _copy(session.home / XINPUTRC, target / "xinputrc", skel / XINPUTRC, check_time)
    fcitx5 = session.config_home / FCITX5
    if fcitx5.is_dir():
        _copy(Path(os.path.realpath(fcitx5)), target / FCITX5, skel / ".config" / FCITX5, check_time)
    entries = _login_entries(session)
    if entries:
        os.mkdir(target / AUTOSTART, 0o700)
        for entry in entries:
            _copy(entry, target / AUTOSTART / entry.name, None, check_time)
    if not os.listdir(target):
        os.rmdir(target)
    name = _named(session)
    return {"": "none", "ibus": "ibus", "fcitx5": "fcitx5"}.get(name, "other")


def _copy(source: Path, target: Path, default: Path | None, check_time: Callable[[], None]) -> None:
    """Copy a file, a link (as a link) or a folder without what is the same at `default`."""
    check_time()
    mode = os.lstat(source).st_mode
    if stat.S_ISLNK(mode):
        os.symlink(os.readlink(source), target)
    elif stat.S_ISDIR(mode):
        os.mkdir(target, 0o700)
        for name in sorted(os.listdir(source)):
            # Not what a take_over that was cut left behind.
            if not TEMPORARY_RE.match(name):
                _copy(source / name, target / name, default / name if default is not None else None, check_time)
        if not os.listdir(target):
            os.rmdir(target)
    elif stat.S_ISREG(mode):
        content = read_regular(source, MAX_FILE_BYTES + 1, follow=False)
        if len(content) > MAX_FILE_BYTES:
            raise RuntimeError(f"{source} is too big to save")
        if default is None or content != _bytes(default):
            write_new(target, content, sync=False)


# --- take over, or keep ----------------------------------------------------------------------------------------------


def take_over(session: Session) -> None:
    """The last step of the conversion: Lotus, or the person's own input method when they type another language."""
    if _keeps_own(session):
        keep_own(session)
        session.log("convert: the account types another language, its own input method stays")
        return
    _carry_out(_plan(session))
    _write_word(session, TAKEN_OVER)
    session.log("convert: the account types with Lotus")


def not_converted(session: Session) -> None:
    """The account stays as Linux Mint made it, so its IBus stays too. One without an input method of its own, or with
    Fcitx, types with Lotus and with what its Fcitx 5 has, as every other account does.

    Unless keep_own hides it, CaramOS's login entry stops IBus and starts Fcitx. So an account that cannot keep its own
    gets the word `caramos` when programs would ask for another one: because of a line in ~/.profile or ~/.xprofile, or
    because an earlier try wrote `own` and a later one was cut after it had replaced ~/.xinputrc."""
    variable = _variable(session)
    if variable not in FCITX:
        try:
            # The files first: dconf can hang on a computer where the conversion had no time left.
            if (_named(session) == "ibus" and not _has_ours(session)) or _keeps_own(session):
                _check(session, _own_plan(session))
                keep_own(session)
                return
        except Exception as error:  # noqa: BLE001 - whatever it was, the account needs an input method that works
            session.log(f"convert: the account's own input method cannot stay: {type(error).__name__}: {error}")
    if variable in ("", *FCITX) and _lines(session.home / WORD) != [OWN]:
        return
    plan = _hidden(session)
    _check(session, plan)
    _carry_out(plan)
    _write_word(session, TAKEN_OVER)


def _keeps_own(session: Session) -> bool:
    return not _has_ours(session) and _types_another_language(session, _named(session))


def keep_own(session: Session) -> None:
    """The word `own`, and no login entry that starts Fcitx beside the person's own input method."""
    _carry_out(_own_plan(session))
    _write_word(session, OWN)


def had(session: Session, saved: Path) -> str:
    """The input method that the account had in the copy `saved`, in im-config's words; "" when it had none. When no
    file names one, im-config takes IBus by itself. Linux Mint Cinnamon has IBus on every computer, with keyboard layouts
    and nothing else, so it counts only with an engine that the person picked.

    A Vietnamese engine in IBus's own list is no such choice where Cinnamon has a list too (Cinnamon 6.6): IBus writes
    ibus-bamboo there by itself, in every account of a computer that has it, and Cinnamon switches by its own list only.
    An engine for another language counts in both: such an account kept its IBus at the conversion."""
    from .convert import DUMP, _content, _entries, _path

    name = _named(session, saved / SAVED / "xinputrc", saved / SAVED / FCITX5)
    if name:
        return name
    text = _content(saved / DUMP, follow=False).decode("utf-8", "surrogateescape")
    values = {_path(group, key): value for group, key, value in _entries(text)}
    engines = _ibus_engines(lambda path: values.get(path, ""))
    if values.get(CINNAMON_SOURCES):
        picked = _ibus_engines(lambda path: values.get(path, "") if path == CINNAMON_SOURCES else "")
        engines = picked + [engine for engine in engines if not LAYOUT_OR_VIETNAMESE_RE.search(engine)]
    return "ibus" if any(not engine.startswith("xkb:") for engine in engines) else ""


def is_installed(session: Session, name: str) -> bool:
    """Whether the input method `name`, the answer of had, can still start. Fcitx 4 cannot: it does not go together with
    the packages of Fcitx 5. None cannot either."""
    program = PROGRAMS.get(name)
    return bool(name) and (program is None or (session.root / "usr/bin" / program).exists())


def give_back(session: Session, saved: Path, typed_with: str) -> bool:
    """The input method of the copy `saved`, whose info.json calls it `typed_with`: its files replace those of now, what
    the copy does not have goes, and the account keeps it. Where that would leave the account with nothing that types,
    Lotus stays, or takes over when the conversion did not come that far. Returns whether the old one is back. A run
    that was cut, or was done already, is repeated."""
    name = had(session, saved)
    if not is_installed(session, name):
        why = "the account's own one is no longer installed" if name else "the account had none"
        session.log(f"restore: the input method stays Lotus: {why}")
        if _lines(session.home / WORD) != [TAKEN_OVER]:
            _carry_out(_plan(session))
            _write_word(session, TAKEN_OVER)
        return False
    try:
        for source, target in _parts(session, saved):
            swap(source, target, lambda old, new: _copy(old, new, None, lambda: None))
        _carry_out(_back_plan(session, saved, typed_with))
        _write_word(session, OWN)
    except Exception:
        # Until the word says otherwise the account types with Lotus, so nothing may keep Fcitx from starting.
        if _lines(session.home / WORD) != [OWN]:
            for entry, _ in _hidden(session):
                entry.unlink(missing_ok=True)
        raise
    return True


def places_back(session: Session, saved: Path) -> list[Path]:
    """What give_back replaces beside the files of places(): all of Fcitx 5's folder, and the login entries of the copy
    (restore.places)."""
    return [target for _, target in _parts(session, saved)]


def _parts(session: Session, saved: Path) -> list[tuple[Path, Path]]:
    """(path in the copy, place in the home) of everything that give_back replaces."""
    kept, fcitx5 = saved / SAVED, session.config_home / FCITX5
    if (kept / FCITX5).is_dir():
        # A link to another folder of the home stays, as it was when the folder was saved.
        fcitx5 = Path(os.path.realpath(fcitx5))
    return [(kept / "xinputrc", session.home / XINPUTRC), (kept / FCITX5, fcitx5),
            *((kept / AUTOSTART / name, session.config_home / AUTOSTART / name) for name in _kept_entries(saved))]


def _kept_entries(saved: Path) -> list[str]:
    try:
        return sorted(os.listdir(saved / SAVED / AUTOSTART))
    except FileNotFoundError:
        return []


def _back_plan(session: Session, saved: Path, typed_with: str) -> Plan:
    names = _kept_entries(saved)
    plan: Plan = [(entry, None) for entry in _login_entries(session) if entry.name not in names]
    plan += _own_plan(session)
    if typed_with == "fcitx5":
        # Fcitx's own entry starts it again, that of CaramOS stays hidden. Both run caramos-fcitx5-lotus-enable, which
        # reads the word `own` and then only starts Fcitx, without Lotus and its keys.
        own = session.config_home / AUTOSTART / FCITX5_ENTRIES[1]
        plan = [(path, content) for path, content in plan if path != own]
        if _bytes(own) == HIDDEN:
            plan.append((own, None))
    return plan


def check_back(session: Session, saved: Path, typed_with: str) -> None:
    """As check, for give_back."""
    plan: Plan = _plan(session)
    if is_installed(session, had(session, saved)):
        plan = [*((target, None) for _, target in _parts(session, saved)), *_back_plan(session, saved, typed_with)]
    _check(session, plan)


def check(session: Session) -> None:
    """Whether take_over can do all it has to: RuntimeError when the home is not this account's, or when a place it
    writes in is outside the home or cannot be written in, or a file of it is locked. Changes nothing."""
    if _keeps_own(session):
        _check(session, _own_plan(session))
        return
    plan = _plan(session)
    profile = session.config_home / FCITX5 / PROFILE
    if _bytes(profile) is None:
        plan.append((profile, None))  # the login program puts the one with Lotus there
    _check(session, plan)


def _check(session: Session, plan: Plan) -> None:
    home = Path(os.path.realpath(session.home))
    if os.stat(home).st_uid != session.uid:
        raise RuntimeError(f"{session.home} does not belong to this account, the input method stays as it is")
    for folder in {path.parent for path, _ in [*plan, (session.home / WORD, None)]}:
        if not Path(os.path.realpath(folder)).is_relative_to(home):
            raise RuntimeError(f"{folder} is outside the home folder, the input method stays as it is")
        while not os.path.lexists(folder):
            folder = folder.parent
        if not os.access(folder, os.W_OK | os.X_OK):
            raise RuntimeError(f"{folder} cannot be written in, the input method stays as it is")
    for path, _ in [*plan, (session.home / WORD, None)]:
        if locked(path) or locked(path.parent):
            raise RuntimeError(f"{path} is locked (chattr), the input method stays as it is")


def _plan(session: Session) -> Plan:
    """What Lotus needs that is not so yet: (file, new content, or None to remove it), in order. ~/.xinputrc comes
    before the login entries: a run that is cut after it, and never repeated, ends with Lotus (not_converted). The other
    way round the account would count as one with IBus, which nothing starts any more."""
    plan: Plan = []
    config, skel = session.config_home, session.root / SKEL
    profile = config / FCITX5 / PROFILE
    old = _bytes(profile)
    if old is not None:
        new = _taken_over(old) or _bytes(skel / ".config" / FCITX5 / PROFILE) or old
        if new != old:
            plan.append((profile, new))
    xinputrc = _bytes(skel / XINPUTRC)
    if xinputrc is not None and _bytes(session.home / XINPUTRC) != xinputrc:
        plan.append((session.home / XINPUTRC, xinputrc))
    plan += [(entry, None) for entry in _login_entries(session)]
    return plan + _hidden(session)


def _hidden(session: Session) -> Plan:
    """The login entries that start Fcitx, no longer hidden."""
    folder = session.config_home / AUTOSTART
    return [(folder / name, None) for name in FCITX5_ENTRIES if _bytes(folder / name) == HIDDEN]


def _own_plan(session: Session) -> Plan:
    config = session.config_home
    plan: Plan = [(config / AUTOSTART / name, HIDDEN) for name in FCITX5_ENTRIES
                  if not os.path.lexists(config / AUTOSTART / name)]
    if _is_skels(session, config / ENVIRONMENT, ".config" / ENVIRONMENT):
        plan.append((config / ENVIRONMENT, None))
    if _im_config_would_change(session):
        plan.append((session.home / XINPUTRC, b"run_im ibus\n"))
    return plan


def _im_config_would_change(session: Session) -> bool:
    """Whether the account has IBus only because im-config took it by itself, and im-config takes another one now: for
    some languages (Chinese) it prefers Fcitx 5, which came with CaramOS."""
    if os.path.lexists(session.home / XINPUTRC) or _named(session):
        return False
    every, letters, language = (session.environ.get(name, "") for name in ("LC_ALL", "LC_CTYPE", "LANG"))
    # Python itself sets LC_CTYPE to this when the language of the session is not installed.
    language = every or (letters if letters != "C.UTF-8" else "") or language
    rules = [match[1] for line in _lines(session.root / IM_CONFIG) if (match := PREFERRED_RE.match(line))]
    preferred = dict(rule.partition(",")[::2] for rule in "".join(rules[-1:]).split(":"))
    return (preferred.get(re.split("[.@]", language)[0]) or "ibus") != "ibus"


def _carry_out(plan: Plan) -> None:
    for path, content in plan:
        if content is None:
            path.unlink(missing_ok=True)
            sync_folder(path.parent)
        else:
            write(path, content)


def write(path: Path, content: bytes) -> None:
    """`content` at `path`, with the rights of the file that is there; a link is replaced, never written through."""
    make_folder(path.parent)
    try:
        info = os.lstat(path)
        mode = stat.S_IMODE(info.st_mode) & 0o666 if stat.S_ISREG(info.st_mode) else 0o644
    except FileNotFoundError:
        mode = 0o644
    write_file(path, content, mode)


def _write_word(session: Session, word: str) -> None:
    """Always anew: 98caramos-input-method leaves the variables to the person's ~/.profile and ~/.xprofile when one of
    them is newer than this file. So it is never older than what they are now, also with a clock that runs behind."""
    path = session.home / WORD
    write(path, (word + "\n").encode("ascii"))
    newest = os.stat(path).st_mtime_ns
    for profile in PROFILES:
        try:
            newest = max(newest, os.stat(session.home / profile).st_mtime_ns)
        except OSError:
            continue
    os.utime(path, ns=(newest, newest))
