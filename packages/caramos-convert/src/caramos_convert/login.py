"""The first login of one account after the conversion, and its way back to Linux Mint's look, for the rehearsal (design
4.6). It runs in the copy, and as that account.

The conversion is the one that caramos-settings-common has just brought there: /usr/lib/caramos/user-steps, started as
97caramos-user-steps starts it, in a session bus of its own. Here is only the login around it, and what an account must
look like afterwards.

This file is a program by itself. rehearse.py passes its text to python, because by then the copy has purged this package,
as the computer will have. It prints one line of JSON: `why` is empty when all is well.
"""

from __future__ import annotations

import json
import os
import pwd
import subprocess
import sys
from pathlib import Path

LIBRARY = "/usr/lib/caramos"
RESTORE = "/usr/bin/caramos-restore-mint-look"
CURRENT_DESKTOP = {"cinnamon": "X-Cinnamon", "xfce": "XFCE"}
# 97caramos-user-steps gives the runner one minute.
SECONDS = 60
PATH = "/usr/local/bin:/usr/bin:/bin:/usr/local/games:/usr/games"


def become(uid: int) -> pwd.struct_passwd:
    """From root to the account for good, with the folder that pam_systemd makes at a login."""
    entry = pwd.getpwuid(uid)
    runtime = f"/run/user/{uid}"
    os.makedirs(runtime, mode=0o700, exist_ok=True)
    os.chown(runtime, uid, entry.pw_gid)
    os.initgroups(entry.pw_name, entry.pw_gid)
    os.setgid(entry.pw_gid)
    os.setuid(uid)
    os.umask(0o022)
    return entry


def environment(entry: pwd.struct_passwd, desktop: str, runtime: str) -> dict[str, str]:
    """What a login gives a session. Nothing of the engine's reaches it."""
    values = {"HOME": entry.pw_dir, "USER": entry.pw_name, "LOGNAME": entry.pw_name, "SHELL": entry.pw_shell or "/bin/sh",
              "PATH": PATH, "XDG_RUNTIME_DIR": runtime, "XDG_CURRENT_DESKTOP": CURRENT_DESKTOP[desktop],
              "DESKTOP_SESSION": desktop, "XDG_SESSION_TYPE": "x11"}
    try:
        for line in Path("/etc/default/locale").read_text(encoding="utf-8", errors="replace").splitlines():
            name, _, value = line.partition("=")
            if name == "LANG" or name.startswith("LC_"):
                values[name] = value.strip("\"' ")
    except OSError:
        pass
    return values


class Login:
    def __init__(self, entry: pwd.struct_passwd, desktop: str, environ: dict[str, str], root: Path = Path("/"),
                 library: str = LIBRARY) -> None:
        # After the standard library, as user-steps itself does it.
        sys.path.append(library)
        from caramos_user_steps import accounts, convert, input_method, main, old_defaults, restore, session, stamp

        self.accounts, self.convert, self.main, self.restore, self.stamp = accounts, convert, main, restore, stamp
        self.input_method = input_method
        self.root, self.desktop, self.environ, self.home = root, desktop, environ, Path(entry.pw_dir)
        self.folder = stamp.state_folder(self.home, environ)
        self.session = session.Session(desktop=desktop, home=self.home, user=entry.pw_name, uid=entry.pw_uid, environ=environ,
                                       log=lambda _: None, old_defaults=old_defaults.OldDefaults(), root=root)

    def places(self, what: str = "convert") -> list[str]:
        """Where the conversion, or the way back, writes in the home as it is now."""
        named = self.convert if what == "convert" else self.restore
        return [str(place) for place in named.places(self.session)]

    def convert_it(self) -> str:
        """Log in until the account is converted, or was given up. The words say what is wrong."""
        listed = self.accounts.read_accounts(self.root / self.accounts.ACCOUNTS)
        if listed is None:
            return "there is no accounts.json"
        config = self.session.config_home
        channels = {path.name for path in (config / self.convert.XFCONF_FOLDER).glob("*.xml")}
        parts = {name for name, place in (("spices", self.convert.SPICES), ("panel", self.convert.PANEL))
                 if os.path.lexists(config / place)}
        had = (bool(channels or parts) or os.path.lexists(config / self.convert.DCONF_DATABASE)
               or self.input_method.has_settings(self.session))
        values = self._values()
        stamp = self._stamp()
        # One more than the runner's own tries: it is given up at the login after the last one.
        for _ in range(self.main.MAX_TRIES + 1):
            self._user_steps(self.desktop)
            stamp = self._stamp()
            if listed.id in stamp.accounts:
                break
        if listed.id not in stamp.accounts or stamp.convert is not None:
            return self._last_words()
        if not had:
            return ""
        saved = self.home / self.restore.SAVED
        if self.restore.saved_id(self.home) != listed.id:
            return "its settings were not saved"
        lost = values - self.convert._dumped(saved)
        if lost:
            return f"{len(lost)} of its settings are not in the saved copy"
        missing = {name for name in parts if not os.path.lexists(saved / name)}
        missing |= {name for name in channels if not (saved / "xfconf" / name).is_file()}
        return f"not in the saved copy: {' '.join(sorted(missing))}" if missing else ""

    def go_back(self) -> str:
        """Linux Mint's look again, as the person would ask for it. Nothing to do for an account without a saved copy."""
        if self.restore.saved_id(self.home) is None:
            return ""
        asked = self._run([RESTORE, "--yes"])
        if asked.returncode:
            return asked.stderr.strip() or f"{RESTORE} exited with {asked.returncode}"
        request = self.home / self.stamp.REQUEST
        for _ in range(self.main.MAX_TRIES):
            self._user_steps(self.main.INPUT_METHOD_FIRST)
            self._user_steps(self.desktop)
            if not os.path.lexists(request):
                break
        if os.path.lexists(request) or not os.path.lexists(self.home / self.convert.MINT_LOOK):
            return self._last_words()
        lost = self.convert._dumped(self.home / self.restore.SAVED) - self._values()
        return f"{len(lost)} of the saved settings did not come back" if lost else ""

    def _values(self) -> set[tuple[str, str, str]]:
        return set(self.convert._entries(self.convert._dump(self.session, self.root)))

    def _stamp(self):
        return self.stamp.read_stamp(self.folder / self.stamp.STAMP_NAME)

    def _user_steps(self, word: str) -> None:
        self._run(["dbus-run-session", "--", "timeout", "-k", "5", str(SECONDS), f"{LIBRARY}/user-steps", word])

    def _run(self, command: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(command, env=self.environ, cwd=self.home, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              errors="replace", check=False)

    def _last_words(self) -> str:
        """The runner's last line that says what went wrong: it has no other way to tell."""
        try:
            log = (self.folder / self.stamp.LOG_NAME).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            log = []
        told = [line for line in log if not line.startswith(("user-steps: finished in", "user-steps: login at"))]
        failed = [line for line in told if " failed " in line or " not back " in line]
        return (failed or told or ["the runner did not work, and said nothing"])[-1].removeprefix("user-steps: ")


def main(argv: list[str]) -> None:
    what, uid, desktop = argv[0], int(argv[1]), argv[2]
    entry = become(uid)
    login = Login(entry, desktop, environment(entry, desktop, f"/run/user/{uid}"))
    try:
        # The places before anything changes: a login entry that the conversion takes away is one of them.
        said = {"places": login.places(what)}
        said["why"] = login.convert_it() if what == "convert" else login.go_back()
    except Exception as error:  # noqa: BLE001 - whatever it is, this account could not be tried
        said = {"places": [], "why": f"{type(error).__name__}: {error}"}
    print(json.dumps(said), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
