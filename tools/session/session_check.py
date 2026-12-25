#!/usr/bin/env python3
"""Does a CaramOS desktop come up? Installs the built packages on a Linux Mint and starts the session on a virtual screen.

  session_check.py cinnamon|xfce --out DIR [--debs DIR]... [--replace FILE=PATH]...

Run as root in a throwaway container or chroot whose root file system is that of a Linux Mint ISO of the same edition:
it installs packages, makes a user and starts a system bus. No graphics card, no systemd and no login screen is needed.
README.md says how.

--debs      a folder of .deb files to install from (repeatable; of a package that is in two folders, the last one's
            counts). Without it the root file system has CaramOS already, as an ISO's work tree has.
--replace   puts FILE in the place of PATH after the installation, to see that the check finds a fault.
--out       gets facts.json, session.log, install.log and pictures of the screen.

Exit 0: the panel, the Start menu and the taskbar are on the screen and work. 1: one line for each that is not. A line
"note, ..." is an error of the log that every container gives. 2: the
check itself could not run (packages that do not install, no answer at all).
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import pwd
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOP = HERE.parents[1]
sys.path.insert(0, str(HERE))
USER = "session-check"
TOOLS = ("xvfb", "xauth", "xterm", "imagemagick", "x11-utils", "x11-xserver-utils", "dbus-x11", "procps")
# Packages that the metapackage only recommends, or that Mint has in a build without CaramOS's changes.
MORE = {"cinnamon": (), "xfce": ("xfdesktop4", "xfdesktop4-data", "xfce4-docklike-plugin", "xfce4-caramos-plugin")}
SCREEN = "-screen 0 1366x768x24 +extension GLX"
LANGUAGE = "vi_VN.UTF-8"  # as CaramOS is installed
LONGEST = 240  # seconds for the whole session


class CheckError(Exception):
    """The check could not run."""


def run(command: list[str], log: Path, **options) -> None:
    """command, with its output at the end of log; CheckError with the last lines when it fails."""
    environment = dict(os.environ, DEBIAN_FRONTEND="noninteractive", LC_ALL="C.UTF-8")
    with log.open("ab") as out:
        done = subprocess.run(command, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, check=False,
                              env=environment, **options)
    if done.returncode:
        end = "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-15:])
        raise CheckError(f"{' '.join(command[:4])}: exit {done.returncode}\n{end}")


def chosen(folders: list[Path]) -> list[Path]:
    """One .deb for each package name: the one of the last folder that has it."""
    found = {}
    for folder in folders:
        debs = sorted(folder.glob("*.deb"))
        if not debs:
            raise CheckError(f"{folder}: no .deb")
        found |= {deb.name.split("_")[0]: deb for deb in debs}
    return list(found.values())


def install(edition: str, folders: list[Path], log: Path) -> None:
    """The packages from a local repository, as scripts/packages.sh does for an ISO; Fcitx's typing engine Lotus comes from
    the source that caramos-settings-common brings."""
    debs = chosen(folders)
    tool, repository = [sys.executable, "-I", str(TOP / "tools/build/local_repo.py")], Path("/tmp/session-check-debs")
    run([*tool, "write", str(repository), *map(str, debs)], log)
    run(["chmod", "-R", "a+rX", str(repository)], log)
    apt = Path("/etc/apt")
    for name, arguments in (("sources.list.d/zz-session-check.list", ["sources", str(repository)]),
                            ("preferences.d/zz-session-check.pref", ["pin"])):
        text = subprocess.run([*tool, *arguments], capture_output=True, text=True, check=True).stdout
        (apt / name).write_text(text, encoding="utf-8")
    common = next(deb for deb in debs if deb.name.startswith("caramos-settings-common_"))
    files = Path("/tmp/session-check-common")
    run(["dpkg-deb", "-x", str(common), str(files)], log)
    for name in ("sources.list.d/fcitx5-lotus.list", "keyrings/fcitx5-lotus.gpg"):
        (apt / name).parent.mkdir(exist_ok=True)
        shutil.copy(files / "etc/apt" / name, apt / name)
    run(["apt-get", "update"], log)
    names = {deb.name.split("_")[0] for deb in debs}
    run(["apt-get", "install", "-y", "--no-install-recommends", "--allow-downgrades", f"caramos-desktop-{edition}",
         *(name for name in MORE[edition] if name in names)], log)
    # The two things that wait for the first start of a computer (scripts/packages.sh, step_image_finish).
    run(["dconf", "compile", "/etc/dconf/db/local", "/etc/dconf/db/local.d"], log)


def tools(log: Path) -> None:
    """What the check itself needs. It goes first: caramos-ota brings the update source of CaramOS, which has nothing for
    a series before its first upload, and apt-get update fails for that."""
    missing = [name for name in TOOLS if subprocess.run(["dpkg", "-s", name], capture_output=True).returncode]
    if missing:
        run(["apt-get", "update"], log)
        run(["apt-get", "install", "-y", "--no-install-recommends", *missing], log)


def session(edition: str, out: Path) -> None:
    """The session of a new user, begun as the login screen begins it: the bus is there first, then /etc/X11/Xsession,
    which gives it the variables of the desktop. Without the bus the look of a first login
    (Xsession.d/97caramos-look-first-login) cannot be set on Xfce, and the session shows the classic desktop."""
    subprocess.run(["pkill", "-KILL", "-u", USER], capture_output=True, check=False)  # of a session before this one
    subprocess.run(["userdel", "-rf", USER], capture_output=True, check=False)
    subprocess.run(["useradd", "-m", "-s", "/bin/bash", USER], check=True)
    user = pwd.getpwnam(USER)
    runtime = Path(f"/tmp/session-check-run-{user.pw_uid}")
    shutil.rmtree(runtime, ignore_errors=True)
    runtime.mkdir(mode=0o700)
    os.chown(runtime, user.pw_uid, user.pw_gid)
    os.chown(out, user.pw_uid, user.pw_gid)
    # The file is empty on an ISO: systemd writes it at the first start. Without it no program gets a session bus.
    if not Path("/etc/machine-id").is_file() or not Path("/etc/machine-id").stat().st_size:
        Path("/etc/machine-id").unlink(missing_ok=True)
        subprocess.run(["dbus-uuidgen", "--ensure=/etc/machine-id"], check=True)
    subprocess.run(["localedef", "-i", LANGUAGE.split(".")[0], "-f", "UTF-8", LANGUAGE], check=True)
    Path("/tmp/.X11-unix").mkdir(mode=0o1777, exist_ok=True)
    Path("/tmp/.X11-unix").chmod(0o1777)
    if not Path("/run/dbus/system_bus_socket").exists():
        Path("/run/dbus").mkdir(exist_ok=True)
        subprocess.run(["dbus-daemon", "--system", "--fork"], check=True)
    for program in ("bwrap", "systemd-cat"):  # neither works in a container; each file says what for
        shutil.copy(HERE / f"{program}-stand-in.sh", f"/usr/bin/{program}")  # who calls it may say the whole path
        Path(f"/usr/bin/{program}").chmod(0o755)
    name = {"cinnamon": "cinnamon", "xfce": "xfce"}[edition]
    environment = {
        "HOME": user.pw_dir, "USER": USER, "LOGNAME": USER, "SHELL": "/bin/bash", "LANG": LANGUAGE,
        "PATH": "/usr/local/bin:/usr/bin:/bin", "XDG_RUNTIME_DIR": str(runtime), "XDG_SESSION_TYPE": "x11",
        "XDG_CURRENT_DESKTOP": {"cinnamon": "X-Cinnamon", "xfce": "XFCE"}[edition], "DESKTOP_SESSION": name,
        "XDG_SESSION_DESKTOP": name, "LIBGL_ALWAYS_SOFTWARE": "1", "XMODIFIERS": "@im=fcitx",
        "XDG_CONFIG_DIRS": "/etc/xdg/xdg-xfce:/etc/xdg" if edition == "xfce" else "/etc/xdg/xdg-cinnamon:/etc/xdg",
        "XDG_DATA_DIRS": f"/usr/share/{'xfce4' if edition == 'xfce' else 'cinnamon'}:/usr/local/share:/usr/share",
    }
    # Readable by the user, wherever the checkout lies.
    programs = Path("/tmp/session-check-programs")
    shutil.rmtree(programs, ignore_errors=True)
    shutil.copytree(HERE, programs, ignore=shutil.ignore_patterns("tests", "__pycache__"))
    with (out / "xsession.log").open("wb") as log:
        subprocess.run(
            ["timeout", "-k", "5", str(LONGEST), "setpriv", f"--reuid={user.pw_uid}", f"--regid={user.pw_gid}",
             "--init-groups", "env", "-i", *(f"{key}={value}" for key, value in environment.items()), "xvfb-run", "-a",
             "-s", SCREEN, "dbus-run-session", "--", "/etc/X11/Xsession",
             f"python3 -B {programs}/inside.py {edition} {out}"],
            stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd="/", check=False)
    errors = Path(user.pw_dir, ".xsession-errors")
    if errors.is_file():
        shutil.copy(errors, out / "xsession-errors.log")


def verdict(edition: str, facts: dict, log: str) -> list[str]:
    """One line for each thing that is wrong with the session that facts and log are of."""
    found = [] if facts.get("running") else ["the desktop ended by itself"]
    if not facts.get("ready"):
        found.append("the panel was not ready in time")
    if not facts.get("first_look"):
        found.append("the first login did not set CaramOS's look (xsession-errors.log says why)")
    if "error" in facts:
        return [*found, f"the session could not be looked at: {facts['error']}"]
    return found + importlib.import_module(edition).problems(facts, log)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("edition", choices=("cinnamon", "xfce"))
    parser.add_argument("--debs", type=Path, action="append", default=[])
    parser.add_argument("--replace", action="append", default=[], metavar="FILE=PATH")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    try:
        if os.geteuid() != 0:
            raise CheckError("run this as root in a throwaway container")
        out.mkdir(parents=True, exist_ok=True)
        for old in ("facts.json", "session.log"):
            (out / old).unlink(missing_ok=True)
        log = out / "install.log"
        tools(log)
        if args.debs:
            install(args.edition, args.debs, log)
        for pair in args.replace:
            file, path = pair.split("=", 1)
            shutil.copyfile(file, path)  # through a diversion's link, to the file that is used
        session(args.edition, out)
        if not (out / "facts.json").is_file():
            end = (out / "xsession.log").read_text(encoding="utf-8", errors="replace")[-1500:]
            raise CheckError(f"the session gave no answer (the longest it may take is {LONGEST} s)\n{end}")
    except (CheckError, OSError, subprocess.CalledProcessError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    facts = json.loads((out / "facts.json").read_text(encoding="utf-8"))
    log_text = (out / "session.log").read_text(encoding="utf-8", errors="replace")
    found = verdict(args.edition, facts, log_text)
    for line in importlib.import_module(args.edition).expected(log_text):
        print(f"note, no fault in a container: {line[:300]}")
    for line in found:
        print(f"FAIL {line}")
    if not found:
        print(f"{args.edition}: the panel, the Start menu and the taskbar are on the screen and work")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
