"""What a system holds, for the replay (docs/caramos-1.7-packages/plan-phase-2b.md, Task 7): the checksums of the files
that the 1.7 packages take over, and the settings of its accounts and of the system.

Every function takes the root of the system: / in the container of the replay, a folder in the tests. It needs `dconf`
and `gsettings` for the settings, and nothing for the files.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

from adoption import seed_pack
from adoption.iso_seed import BULK, BYTE_CODE, is_below, denied

# Written by the installer, for one computer: nobody takes them over by their content.
INSTALLER = ("/etc/default/locale", "/etc/hostname", "/etc/hosts", "/etc/localtime", "/etc/timezone",
             "/etc/locale.gen", "/etc/locale.conf")
SCHEMAS = "usr/share/glib-2.0/schemas"
DCONF_DATABASES = "etc/dconf/db"
SPICES = "usr/share/cinnamon"
SPICE_KINDS = ("applets", "desklets", "extensions")
CHANNELS = "xfce4/xfconf/xfce-perchannel-xml"
# An Xfce session's XDG_CONFIG_DIRS, the first one first: Xsession.d's 61caramos-xfce puts its folder before Mint's.
XFCE_CONFIG = ("etc/xdg/caramos-xfce", "etc/xdg/xdg-xfce", "etc/xdg")
DESKTOPS = ("X-Cinnamon", "XFCE")
# In a home folder: databases and settings that have a part of their own below, and what programs leave behind.
NOT_A_FILE = (".config/dconf", f".config/{CHANNELS}", ".config/cinnamon/spices", ".cache", ".dbus")

STAND_IN_LINE = re.compile(re.escape(seed_pack.STAND_IN).encode() + rb"([0-9a-f]{64})\n")
KEYFILE_SECTION = re.compile(r"^\[(.*)\]$")
VERSION_FOLDER = re.compile(r"^[1-9]\d*\.\d+(?:\.\d+)?$")


# --- files --------------------------------------------------------------------------------------------------------


def checksum(path: Path) -> str:
    """The sha256 of a content, the only way one gets into a state. A link: of its target text (S3). A stand-in: its
    original's, as the seed's index has it, also where a migration copied it to."""
    if path.is_symlink():
        return hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()
    content = path.read_bytes()
    stand_in = STAND_IN_LINE.fullmatch(content)
    return stand_in[1].decode() if stand_in else hashlib.sha256(content).hexdigest()


def is_stand_in(path: Path) -> bool:
    return not path.is_symlink() and STAND_IN_LINE.fullmatch(path.read_bytes()) is not None


def made_from_a_stand_in(path: Path) -> bool:
    """Whether a file holds a stand-in's line and is none: something changed what stood in the place of a content that
    the pack does not have, so nobody knows what it would be on a machine."""
    return not path.is_symlink() and seed_pack.STAND_IN.encode() in path.read_bytes() and not is_stand_in(path)


def system_state(takeover: Iterable[str], leftovers: Iterable[str], *, root: Path = Path("/"),
                 kept: Mapping[str, str] | None = None) -> dict[str, str]:
    """Path -> checksum for every file and link of the lists that is there; a folder stands for what is in it. Of
    `takeover` only what lies outside BULK, of `leftovers` everything it names. `kept`: the programs that are the
    container's own, not the seed's, with their checksums; they count only once they changed. What was made from a
    stand-in is left out: its checksum would be nobody's."""
    named = {path.rstrip("/") for path in leftovers}
    wanted = named | {path.rstrip("/") for path in takeover if not is_below(path.rstrip("/"), BULK)}
    state = {}
    for name in wanted:
        found = [name]
        path = root / name[1:]
        if path.is_dir() and not path.is_symlink():
            above = f"{root}".rstrip("/")  # not Path's join: it drops the "." of a relative root
            found = [f"{folder}/{file}"[len(above):] for folder, below, files in os.walk(f"{above}{name}")
                     for file in (*files, *below)]
            found = [each for each in found if not is_below(each, BULK) and BYTE_CODE not in f"{each}/"]
        for each in found:
            path = root / each[1:]
            if each in INSTALLER or denied(each) or not (path.is_symlink() or path.is_file()) \
                    or made_from_a_stand_in(path):
                continue
            content = checksum(path)
            if (kept or {}).get(each) != content:
                state[each] = content
    return dict(sorted(state.items()))


# --- settings -----------------------------------------------------------------------------------------------------
# In the form of S4 (data/old-defaults.json): nested objects whose leaves are lists of the values that were found.


class Account(NamedTuple):
    """Whose files are read. `user`: whom to run dconf as; None for the user that runs this."""

    home: Path
    user: str | None = None


class Settings(NamedTuple):
    account: dict[str, Any]  # what is stored in the accounts' own files
    system: dict[str, Any]  # what is in force without them


def merged(*values: Mapping[str, Any]) -> dict[str, Any]:
    """Several parts of this form in one: sorted, every value once."""
    result: dict[str, Any] = {}
    for name in sorted({name for value in values for name in value}):
        parts = [value[name] for value in values if name in value]
        if isinstance(parts[0], Mapping):
            result[name] = merged(*parts)
        else:
            unique = {json.dumps(each): each for part in parts for each in part}
            result[name] = [unique[text] for text in sorted(unique)]
    return result


def _output(command: list[str], environment: Mapping[str, str], user: str | None = None) -> str:
    """The stdout of a command that starts with a clean environment; an error when it fails."""
    clean = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", **environment}
    if user is not None:
        command = ["runuser", "-u", user, "--", *command]
    result = subprocess.run(command, env=clean, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{' '.join(command)}: exit {result.returncode}: {result.stderr.strip()}")
    return result.stdout


def keyfile_values(text: str) -> dict[str, str]:
    """dconf path -> value, as text, from a keyfile or from `dconf dump /`."""
    values, folder = {}, "/"
    for line in text.splitlines():
        if section := KEYFILE_SECTION.match(line.strip()):
            inside = section[1].strip("/")
            folder = f"/{inside}/" if inside else "/"
        elif "=" in line and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            values[folder + key.strip()] = value.strip()
    return values


def _dump(databases: Iterable[str], environment: Mapping[str, str], user: str | None = None) -> dict[str, str]:
    """What these dconf databases hold, the first one first."""
    with tempfile.NamedTemporaryFile("w", prefix="profile-") as profile:
        profile.write("".join(f"{database}\n" for database in databases))
        profile.flush()
        os.chmod(profile.name, 0o644)
        return keyfile_values(_output(["dconf", "dump", "/"], {**environment, "DCONF_PROFILE": profile.name}, user))


def _property_value(node: ElementTree.Element) -> list[Any]:
    if node.get("type") == "array":
        return ["array", [_property_value(value) for value in node.findall("value")]]
    return [node.get("type"), node.get("value")]


def channel_values(file: Path) -> dict[str, list[Any]]:
    """Property -> [type, value] of an xfconf channel file. One of the type "empty" only holds others."""
    values = {}

    def walk(node: ElementTree.Element, path: str) -> None:
        for child in node.findall("property"):
            name = f"{path}/{child.get('name')}"
            if child.get("type") != "empty":
                values[name] = _property_value(child)
            walk(child, name)

    walk(ElementTree.parse(file).getroot(), "")
    return values


def ini_values(file: Path) -> dict[str, dict[str, list[str]]] | None:
    """Section -> key -> values of a file that holds nothing but sections, key=value lines and comments."""
    try:
        lines = file.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        return None
    sections: dict[str, dict[str, list[str]]] = {}
    section = ""
    for line in lines:
        text = line.strip()
        if not text or text.startswith(("#", ";")):
            continue
        if header := KEYFILE_SECTION.match(text):
            section = header[1]
        elif re.match(r"^[A-Za-z0-9][^=\s(]*\s*=", text):
            key, _, value = text.partition("=")
            sections.setdefault(section, {}).setdefault(key.strip(), []).append(value.strip())
        else:
            return None
    return merged(sections) or None


def setting_text(value: Any) -> str:
    """A setting of an applet as the JSON text that S4 has."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def spice_values(file: Path) -> dict[str, list[str]]:
    """Key -> value, as JSON text, of an applet's settings in an account."""
    settings = json.loads(file.read_text(encoding="utf-8"))
    return {key: [setting_text(entry["value"])] for key, entry in settings.items()
            if isinstance(entry, dict) and "value" in entry}


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(number) for number in re.findall(r"\d+", version.split("+")[0].split("-")[0]))


def spice_folders(cinnamon: str, root: Path = Path("/")) -> dict[str, Path]:
    """Applet, desklet or extension -> the folder Cinnamon loads: of those named after a version the newest one that is
    not newer than Cinnamon, else its own."""
    folders = {}
    for kind in SPICE_KINDS:
        for folder in sorted((root / SPICES / kind).glob("*@*")):
            versions = [each for each in folder.iterdir() if each.is_dir() and VERSION_FOLDER.match(each.name)
                        and _numbers(each.name) <= _numbers(cinnamon)]
            folders[folder.name] = max(versions, key=lambda each: _numbers(each.name), default=folder)
    return folders


def spice_schema(folder: Path) -> dict[str, Any]:
    """The settings schema of a spice; {} without one, and for one that the seed has only a checksum of."""
    file = folder / "settings-schema.json"
    if not file.is_file() or is_stand_in(file):
        return {}
    return json.loads(file.read_text(encoding="utf-8"))


def account_settings(account: Account) -> dict[str, Any]:
    """What is stored in an account's own files."""
    home, xfconf, spices, ini, files = account.home, {}, {}, {}, {}
    for file in sorted((home / ".config" / CHANNELS).glob("*.xml")):
        xfconf[file.stem] = {name: [value] for name, value in channel_values(file).items()}
    for file in sorted((home / ".config/cinnamon/spices").glob("*/*.json")):
        spices[file.parent.name] = merged(spices.get(file.parent.name, {}), spice_values(file))
    for folder, below, names in os.walk(home):
        here = Path(folder).relative_to(home)
        below[:] = [name for name in below if str(here / name) not in NOT_A_FILE]
        for name in (*names, *(each for each in below if Path(folder, each).is_symlink())):
            path, relative = Path(folder, name), str(here / name)
            files[relative] = [checksum(path)]
            # A menu entry has the form too, but nobody looks at its keys one by one, and most are translations.
            if not (path.is_symlink() or name.endswith(".desktop")) and (sections := ini_values(path)):
                ini[relative] = sections
    dconf = {}
    if (home / ".config/dconf/user").is_file():
        dconf = _dump(["user-db:user"], {"HOME": str(home)}, account.user)
    return {"dconf": {path: [value] for path, value in dconf.items()}, "xfconf": xfconf, "spices": spices,
            "ini": ini, "files": files}


def _overridden(root: Path) -> set[tuple[str, str]]:
    """(settings schema, key) of every line of the gschema overrides. Not of CaramOS's alone: the ISO build edits Mint's
    too, and what is Mint's own is told apart later, by its value."""
    keys = set()
    for file in sorted((root / SCHEMAS).glob("*.gschema.override")):
        schema = ""
        for line in file.read_text(encoding="utf-8").splitlines():
            if section := KEYFILE_SECTION.match(line.strip()):
                schema = section[1].split(":")[0].strip()  # [schema:DESKTOP]
            elif "=" in line and not line.lstrip().startswith("#"):
                keys.add((schema, line.partition("=")[0].strip()))
    return keys


def _in_force(root: Path, every_key: bool) -> dict[str, list[str]]:
    """dconf path -> the values in force for an account that set none, in the sessions of each desktop: of the keys that
    a gschema override or a dconf keyfile sets, or of every key there is."""
    profile = root / "etc/dconf/profile/user"
    names = re.findall(r"^system-db:(\S+)", profile.read_text(encoding="utf-8"), re.MULTILINE) if profile.is_file() \
        else []
    files = [root / DCONF_DATABASES / name for name in names]
    databases = [f"file-db:{file}" for file in files if file.is_file()]
    found: dict[str, set[str]] = {}
    with tempfile.TemporaryDirectory(prefix="no-home-") as home:
        system = _dump(databases, {"HOME": home}) if databases else {}
        if (root / SCHEMAS / "gschemas.compiled").is_file():
            own = Path(home, "profile")
            own.write_text("".join(f"{database}\n" for database in databases))
            environment = {"HOME": home, "DCONF_PROFILE": str(own), "GSETTINGS_SCHEMA_DIR": str(root / SCHEMAS)}
            listed = _output(["gsettings", "list-schemas", "--print-paths"], environment).splitlines()
            paths = dict(line.split(" ", 1) for line in listed)
            wanted = {paths[schema] + key for schema, key in _overridden(root) if schema in paths} | set(system)
            for desktop in DESKTOPS:
                lines = _output(["gsettings", "list-recursively"], {**environment, "XDG_CURRENT_DESKTOP": desktop})
                for schema, key, value in (line.split(" ", 2) for line in lines.splitlines()):
                    if schema in paths and (every_key or paths[schema] + key in wanted):
                        found.setdefault(paths[schema] + key, set()).add(value)
    for path, value in system.items():
        found.setdefault(path, {value})  # of a schema that is used at several paths, or that is not installed
    return {path: sorted(values) for path, values in found.items()}


def channel_defaults(root: Path = Path("/")) -> dict[str, dict[str, list[Any]]]:
    """Channel -> property -> [type, value] of an Xfce session's defaults, as xfconfd puts them together: of a property
    that several folders have, the first folder's."""
    channels: dict[str, dict[str, list[Any]]] = {}
    for folder in reversed(XFCE_CONFIG):
        for file in sorted((root / folder / CHANNELS).glob("*.xml")):
            channels[file.stem] = {**channels.get(file.stem, {}), **channel_values(file)}
    return channels


def system_settings(cinnamon: str = "", *, root: Path = Path("/"), every_key: bool = False) -> dict[str, Any]:
    """What is in force without an account's own values. `ini`: the files that Xfce's programs read below the system's
    folders until the account has its own, by the name of that one."""
    ini, spices = {}, {}
    for folder in (root / each for each in reversed(XFCE_CONFIG)):
        for file in sorted((folder / "xfce4").glob("**/*.rc")):
            if sections := ini_values(file):
                ini[f".config/{file.relative_to(folder)}"] = sections
    for uuid, folder in spice_folders(cinnamon, root).items():
        defaults = {key: [setting_text(entry["default"])] for key, entry in spice_schema(folder).items()
                    if isinstance(entry, dict) and "default" in entry}
        if defaults:
            spices[uuid] = defaults
    xfconf = {channel: {name: [value] for name, value in values.items()}
              for channel, values in channel_defaults(root).items()}
    return {"dconf": _in_force(root, every_key), "xfconf": xfconf, "spices": spices, "ini": ini, "files": {}}


def settings_state(accounts: Iterable[Account], cinnamon: str = "", *, root: Path = Path("/"),
                   every_key: bool = False) -> Settings:
    """The settings of these accounts together, and those in force without them. `cinnamon`: its version, for the
    folder of an applet that it loads. `every_key`: of every settings schema, not only the keys that CaramOS sets."""
    return Settings(merged(*(account_settings(account) for account in accounts)),
                    merged(system_settings(cinnamon, root=root, every_key=every_key)))
