"""What a step gets (S9): the account, its session's environment, and guarded ways to change a value.

Every `follow_*` function changes a value only while the account's own value is an old CaramOS default (S4), so a
value the person chose stays. With `look=True` an account that uses a CaramOS Look
(`~/.config/caramos/look/active.json`) keeps everything: a Looks pick may equal an old default (TC-RUN-04).

Reads give the account's own value, not the one a system default would supply: dconf through a profile that holds only
the user database, xfconf from the account's channel file. A reset of a value the account does not have would change
nothing.
"""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from .old_defaults import OldDefaults
from .stamp import sync_folder

USER_ONLY_PROFILE = Path("usr/share/caramos/user-steps/user-only.dconf-profile")
LOOK_ACTIVE = Path("caramos/look/active.json")
XFCONF_FOLDER = Path("xfce4/xfconf/xfce-perchannel-xml")
COMMAND_TIMEOUT = 15
MAX_FILE_BYTES = 16 * 1024 * 1024


class StepCommandError(RuntimeError):
    """A command of the session failed; the step stops and is tried again at the next login."""


class Session:
    def __init__(
        self,
        *,
        desktop: str,
        home: Path,
        user: str,
        uid: int,
        environ: Mapping[str, str],
        log: Callable[[str], None],
        old_defaults: OldDefaults,
        root: Path = Path("/"),
    ) -> None:
        self.desktop = desktop
        self.home = home
        self.user = user
        self.uid = uid
        self.environ = dict(environ)
        self.log = log
        self.old_defaults = old_defaults
        self.root = root
        # Values this run wrote or reset, by (channel, property): xfconfd saves its channel files a moment later.
        self._xfconf_changed: dict[tuple[str, str], list | None] = {}

    # --- commands ------------------------------------------------------------------------------------------------

    def run(self, args: list[str], timeout: float = COMMAND_TIMEOUT, **kwargs: Any) -> subprocess.CompletedProcess:
        """`args` with the session's environment, stdin closed, output captured; at most `timeout` seconds."""
        kwargs.setdefault("env", self.environ)
        return subprocess.run(
            args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, check=False, **kwargs
        )

    def _checked(self, args: list[str], env: Mapping[str, str] | None = None) -> str:
        result = self.run(args, env=env if env is not None else self.environ)
        if result.returncode != 0:
            raise StepCommandError(f"{args[0]} {args[1]} exited with {result.returncode}")
        return result.stdout

    @property
    def config_home(self) -> Path:
        value = self.environ.get("XDG_CONFIG_HOME", "")
        return Path(value) if value.startswith("/") else self.home / ".config"

    def uses_look(self) -> bool:
        return os.path.lexists(self.config_home / LOOK_ACTIVE)

    # --- dconf ---------------------------------------------------------------------------------------------------

    def dconf_read(self, path: str) -> str:
        """The account's own value of `path` as `dconf read` prints it; "" when it has none."""
        environ = dict(self.environ, DCONF_PROFILE=str(self.root / USER_ONLY_PROFILE))
        return self._checked(["dconf", "read", path], env=environ).strip()

    def dconf_write(self, path: str, value: str) -> None:
        self._checked(["dconf", "write", path, value])

    def dconf_reset(self, path: str) -> None:
        self._checked(["dconf", "reset", path])

    def follow_dconf(self, path: str, *, look: bool = True) -> bool:
        """Reset `path` while the account's value is an old CaramOS default; whether it changed something."""
        if look and self.uses_look():
            return False
        value = self.dconf_read(path)
        if not value or not self.old_defaults.has_dconf(path, value):
            return False
        self.dconf_reset(path)
        self.log(f"follow: reset dconf {path}")
        return True

    # --- xfconf --------------------------------------------------------------------------------------------------

    def xfconf_read(self, channel: str, property: str) -> list | None:
        """The account's own value in the form of S4 (`["int", "40"]`, `["array", [...]]`); None when it has none."""
        if (channel, property) in self._xfconf_changed:
            return self._xfconf_changed[(channel, property)]
        return _xfconf_from_file(self.config_home / XFCONF_FOLDER / f"{channel}.xml", property)

    def xfconf_write(self, channel: str, property: str, type: str, value: Any) -> None:
        args = ["xfconf-query", "-c", channel, "-p", property, "-n"]
        if type == "array":
            args.append("-a")
            for item_type, item_value in value:
                args += ["-t", item_type, "-s", str(item_value)]
            stored: list = ["array", [[item_type, str(item_value)] for item_type, item_value in value]]
        else:
            args += ["-t", type, "-s", str(value)]
            stored = [type, str(value)]
        self._checked(args)
        self._xfconf_changed[(channel, property)] = stored

    def xfconf_reset(self, channel: str, property: str) -> None:
        self._checked(["xfconf-query", "-c", channel, "-p", property, "-r"])
        self._xfconf_changed[(channel, property)] = None

    def follow_xfconf(self, channel: str, property: str, *, look: bool = True) -> bool:
        """Reset the property while the account's value is an old CaramOS default; whether it changed something."""
        if look and self.uses_look():
            return False
        value = self.xfconf_read(channel, property)
        if value is None or not self.old_defaults.has_xfconf(channel, property, value):
            return False
        self.xfconf_reset(channel, property)
        self.log(f"follow: reset xfconf {channel} {property}")
        return True

    # --- files ---------------------------------------------------------------------------------------------------

    def follow_file(self, relative: str, source: Path | None, *, look: bool = True) -> bool:
        """Replace `~/<relative>` by `source`, or remove it when `source` is None, while its content is an old CaramOS
        default. A link, or anything but a regular file, stays. Whether it changed something."""
        parts = Path(relative).parts
        if not parts or Path(relative).is_absolute() or ".." in parts:
            raise ValueError(f"not a path inside the home folder: {relative}")
        if look and self.uses_look():
            return False
        path = self.home / relative
        try:
            before = os.lstat(path)
        except FileNotFoundError:
            return False
        if not stat.S_ISREG(before.st_mode):
            return False
        try:
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        except OSError:
            return False
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode) or opened.st_ino != before.st_ino or opened.st_size > MAX_FILE_BYTES:
                return False
            digest = hashlib.sha256()
            while chunk := os.read(descriptor, 1 << 16):
                digest.update(chunk)
        finally:
            os.close(descriptor)
        if not self.old_defaults.has_file(relative, digest.hexdigest()):
            return False
        if source is None:
            os.unlink(path)
            sync_folder(path.parent)
            self.log(f"follow: removed ~/{relative}")
            return True
        data = Path(source).read_bytes()
        temporary = path.with_name(f".{path.name}.caramos-new-{os.getpid()}")
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        # Made 0600 before the first byte; the old file's mode once it is complete.
        out = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            try:
                view = memoryview(data)
                while view:
                    view = view[os.write(out, view):]
                os.fchmod(out, stat.S_IMODE(before.st_mode))
                os.fsync(out)
            finally:
                os.close(out)
            os.replace(temporary, path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
        sync_folder(path.parent)
        self.log(f"follow: replaced ~/{relative}")
        return True


def _xfconf_from_file(path: Path, prop: str) -> list | None:
    """The value of `prop` (`/a/b/c`) in an xfconf channel file, in the form of S4."""
    try:
        with open(path, "rb") as stream:
            root = ElementTree.fromstring(stream.read(MAX_FILE_BYTES))
    except (OSError, ElementTree.ParseError):
        return None
    node = root
    for name in [part for part in prop.split("/") if part]:
        node = next((child for child in node.findall("property") if child.get("name") == name), None)
        if node is None:
            return None
    kind = node.get("type")
    if kind is None or kind == "empty":
        return None
    if kind == "array":
        return ["array", [[item.get("type", ""), item.get("value", "")] for item in node.findall("value")]]
    return [kind, node.get("value", "")]
