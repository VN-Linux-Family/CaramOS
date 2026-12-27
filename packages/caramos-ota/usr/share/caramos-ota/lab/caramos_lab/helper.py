"""What the lab tool does as root (caramos-lab-helper, run through pkexec).

    caramos-lab-helper teacher --backend veyon|epoptes --room ROOM
    caramos-lab-helper student --backend veyon|epoptes --room ROOM --teacher-host IP --teacher-name NAME --key FILE
    caramos-lab-helper add-computers --room ROOM        JSON lines {"name","ip","mac"} on stdin (Veyon rooms)
    caramos-lab-helper leave

Each step is reported on stdout as a JSON line ({"event": "step"|"log"|"added"|"done"|"error", …}) for the window.
Veyon comes from the CaramOS PPA (4.11.5 with Qt 6, packages/veyon/4.11; Ubuntu 24.04 has 4.7.5), Epoptes from
Ubuntu (23.08; 26.04 has none, and the error then has "reason": "epoptes-gone"). Ubuntu's Veyon 4.7.5 needs the Qt 5 QCA RSA plugin, which is only a Recommends there: without it every
key command fails with "RSA not supported". 4.11.5 depends on the Qt 6 one itself; the Qt 5 plugin stays in the list
for a computer that gets Ubuntu's Veyon. Veyon's service is not enabled by its package.

A lab computer also gets a few defaults for every user (70_caramos-lab.gschema.override): the folder tree in the
left pane of Files, for the "cây thư mục" lessons.

With Veyon, caramos-lab-veyon-check.timer starts Veyon Server again when it is gone (watchdog.py): Veyon 4.7.5 did not,
and Veyon Master showed such computers as an orange screen until they restarted. 4.11.5 does by itself; the timer stays
as a backstop. A student's account also stops its
desktop from locking or sleeping by itself (awake.py, run as the user by the window and at each login).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from caramos_ota.constants import APT_NONINTERACTIVE_OPTIONS, NONINTERACTIVE_ENV

from . import BACKENDS, EPOPTES, STATE_DIR, STUDENT, TEACHER, VEYON
from . import addresses, system
from .pairing import MAX_KEY, PairingError, Student, key_number, parse_registration, valid_hostname, valid_ip, valid_room

KEY_NAME = "giaovien"
PRIVATE_KEY = Path(f"/etc/veyon/keys/private/{KEY_NAME}/key")
PACKAGES = {
    (VEYON, TEACHER): ["veyon-master", "veyon-service", "veyon-configurator", "libqca-qt5-2-plugins"],
    (VEYON, STUDENT): ["veyon-service", "libqca-qt5-2-plugins"],
    # Epoptes 23.08's window imports distutils, which Python 3.12 dropped; setuptools brings it back (checked on
    # CaramOS 1.3.10: "No module named 'distutils'" without it).
    (EPOPTES, TEACHER): ["epoptes", "python3-setuptools"],
    # epoptes-client only recommends these two, and apt_install() takes no recommends: without x11vnc the teacher sees
    # small pictures, but a click on one opens nothing; without a VNC viewer the teacher's screen does not reach the class.
    (EPOPTES, STUDENT): ["epoptes-client", "x11vnc", "tigervnc-viewer"],
}
# Opened also while ufw is off, as it is by default: it keeps the rules for the day somebody turns it on (open_firewall).
PORTS = {
    (VEYON, TEACHER): ["11400/tcp", "47011/udp", "47012/tcp"],
    (VEYON, STUDENT): ["11100/tcp"],
    (EPOPTES, TEACHER): ["789/tcp", "5499:5599/tcp", "47011/udp", "47012/tcp"],
    (EPOPTES, STUDENT): [],
}
ALL_PORTS = {port for ports in PORTS.values() for port in ports}
LAB_OVERRIDE = Path("/usr/share/glib-2.0/schemas/70_caramos-lab.gschema.override")
LAB_DEFAULTS = """# CaramOS Phòng máy: defaults of a lab computer, written by caramos-lab-helper (removed when it leaves the lab).
# Files shows the folder tree in its left pane, like Windows Explorer, for the "cây thư mục" lessons.
[org.nemo.window-state]
side-pane-view='tree'
"""
EPOPTES_DEFAULT = Path("/etc/default/epoptes-client")
EPOPTES_MARK = "# CaramOS Phòng máy (caramos-lab-helper)"
# What epoptes-client runs in each account's session besides its service, from /etc/xdg/autostart: the shell that takes the
# teacher's commands, the connection, the screen while the teacher watches it, the lock that only the teacher opens, and the
# teacher's screen. The shell goes first: it starts itself again when its connection ends, but not at SIGQUIT (Epoptes' own
# way, client-functions). What it started in the background ignores SIGQUIT (seen with the lock on a lab machine).
EPOPTES_SESSION = (("-QUIT", "^epoptes-client$"), ("-TERM", "^socat .*cafile=/etc/epoptes/server.crt"),
                   ("-TERM", "^x11vnc .*-connect_or_exit "), ("-TERM", r"python3 \./lock_screen\.py"),
                   ("-TERM", "viewer -shared -viewonly .*-passwd /dev/stdin"))
VEYON_CHECK_TIMER = "caramos-lab-veyon-check.timer"
STATE_FILE = Path(STATE_DIR) / "state.json"
KEY_COPY_DIR = "/run"


class HelperError(Exception):
    pass


class EpoptesGone(HelperError):
    """The archive has no Epoptes (system.epoptes_gone). The window says what the room can do instead."""


def emit(event: str, **fields) -> None:
    try:
        print(json.dumps({"event": event, **fields}, ensure_ascii=False), flush=True)
    except (BrokenPipeError, OSError):
        pass  # the window closed: carry on, an interrupted apt or dpkg would be worse


def run(command: list[str], check: bool = True, quiet: bool = False, env: dict | None = None,
        stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, env=env, input=stdin, check=False)
    except FileNotFoundError:
        result = subprocess.CompletedProcess(command, 127, "", f"{command[0]}: not installed")
    output = (result.stdout + result.stderr).strip()
    if output and not quiet:
        for line in output.splitlines()[-20:]:
            emit("log", text=line)
    failed = result.returncode != 0 or (command[0] == "veyon-cli" and "[ERROR]" in output)
    if check and failed:
        raise HelperError(f"{' '.join(command[:4])} failed: {output.splitlines()[-1] if output else result.returncode}")
    return result


def installed(package: str) -> bool:
    result = subprocess.run(["dpkg-query", "-W", "-f=${Status}", package], capture_output=True, text=True,
                            check=False)
    return result.stdout.strip() == "install ok installed"


def apt_install(packages: list[str]) -> None:
    missing = [package for package in packages if not installed(package)]
    if not missing:
        emit("log", text="already installed: " + " ".join(packages))
        return
    # Nobody can answer dpkg here: it asks nothing about configuration files (ticket H-1207).
    env = {**os.environ, **NONINTERACTIVE_ENV}
    command = ["apt-get", "-o", "DPkg::Lock::Timeout=300", *APT_NONINTERACTIVE_OPTIONS, "install", "-y",
               "--no-install-recommends", *missing]
    for attempt in range(2):
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        for line in process.stdout:
            emit("log", text=line.rstrip())
        if process.wait() == 0:
            return
        if attempt == 0:
            emit("step", text="apt-update")
            run(["apt-get", "-o", "DPkg::Lock::Timeout=300", "update"], check=False, env=env)
    raise HelperError("apt-get install " + " ".join(missing) + " failed")


def install_software(backend: str, role: str) -> None:
    """Asked again after a failure: a new computer has no lists of packages, and apt_install() has read them by then."""

    if backend == EPOPTES and system.epoptes_gone():
        raise EpoptesGone("the archive has no Epoptes")
    try:
        apt_install(PACKAGES[(backend, role)])
    except HelperError as error:
        if backend == EPOPTES and system.epoptes_gone():
            raise EpoptesGone(str(error)) from error
        raise


def open_firewall(ports: list[str]) -> list[str]:
    """The ports of the room in ufw's rules, which it keeps while it is off: turned on later, as Mint's Welcome screen
    suggests, it closed the room and nobody was told. Returns those that the lab has opened, now or before, for the state:
    leaving the lab closes these, and no port that somebody opened. The ones of another role go."""

    ours = [port for port in system.read_state(STATE_FILE).get("ports", []) if port in ALL_PORTS]
    if shutil.which("ufw") is None:
        return []
    for port in ours:
        if port not in ports:
            run(["ufw", "delete", "allow", port], check=False, quiet=True)
    # A rule with a comment is somebody's own.
    there = [line.partition(" comment ")[0] for line in run(["ufw", "show", "added"], check=False, quiet=True).stdout.splitlines()]
    opened = []
    for port in ports:
        if f"ufw allow {port}" in there:
            if port in ours:
                opened.append(port)
        elif run(["ufw", "allow", port], check=False).returncode == 0:
            opened.append(port)
    return opened


def names_port(rule: str, port: str) -> bool:
    """Whether a line of `ufw show added` is about this port ("11100/tcp") of the computer: it alone, in a list or a range."""

    words = rule.split()[1:]
    if words[:1] == ["route"] or "out" in words[1:2]:
        return False
    number, protocol = port.split("/")
    first, last = int(number.split(":")[0]), int(number.split(":")[-1])
    of_rule = words[words.index("proto") + 1:][:1] if "proto" in words else []
    for word in words[1:]:
        match = re.fullmatch(r"(\d+(?::\d+)?(?:,\d+(?::\d+)?)*)(?:/(tcp|udp))?", word)
        if match is None or protocol not in (match[2] or "".join(of_rule) or protocol):
            continue
        if any(int(part.split(":")[0]) <= last and first <= int(part.split(":")[-1]) for part in match[1].split(",")):
            return True
    return False


def open_firewall_late() -> None:
    """The room was set up by a CaramOS that opened the ports only while ufw was on (watchdog.py asks, once). Nobody is
    asked, so a port that somebody has made a rule for stays as it is: closed, or open for some computers only."""

    state = system.read_state(STATE_FILE)
    ports = PORTS.get((state.get("backend"), state.get("role")))
    if ports is None or "ports" in state:
        return
    rules = [] if shutil.which("ufw") is None else run(["ufw", "show", "added"], check=False, quiet=True).stdout.splitlines()
    free = [port for port in ports if not any(names_port(rule, port) for rule in rules if rule.startswith("ufw "))]
    write_state({**state, "ports": open_firewall(free)})


def write_lab_defaults() -> None:
    LAB_OVERRIDE.write_text(LAB_DEFAULTS, encoding="utf-8")
    os.chmod(LAB_OVERRIDE, 0o644)
    run(["glib-compile-schemas", str(LAB_OVERRIDE.parent)], check=False, quiet=True)


def remove_lab_defaults() -> None:
    if LAB_OVERRIDE.exists():
        LAB_OVERRIDE.unlink()
        run(["glib-compile-schemas", str(LAB_OVERRIDE.parent)], check=False, quiet=True)


def write_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps({**state, "updated": int(time.time())}, ensure_ascii=False, indent=1) + "\n",
                         encoding="utf-8")
    os.chmod(temporary, 0o644)
    os.replace(temporary, STATE_FILE)


# ---- Veyon ----------------------------------------------------------------------------------------------------


def veyon(*args: str, check: bool = True, quiet: bool = True) -> subprocess.CompletedProcess[str]:
    return run(["veyon-cli", *args], check=check, quiet=quiet)


def network_objects() -> list[dict]:
    """The rooms and computers of Veyon's builtin directory; a fresh configuration has no such key yet."""

    result = veyon("config", "get", "BuiltinDirectory/NetworkObjects", check=False)
    if result.returncode != 0 or "[ERROR]" in result.stdout + result.stderr:
        return []
    text = result.stdout.strip()
    start = text.find("[")
    try:
        objects = json.loads(text[start:]) if start >= 0 else []
    except json.JSONDecodeError:
        return []
    return [item for item in objects if isinstance(item, dict)]


def room_uid(room: str, objects: list[dict]) -> str | None:
    for item in objects:
        if item.get("Type") == 2 and item.get("Name") == room:
            return item.get("Uid")
    return None


def ensure_room(room: str) -> None:
    if room_uid(room, network_objects()) is None:
        veyon("networkobjects", "add", "location", room)


def add_computer(room: str, student: Student, host: str | None = None) -> None:
    """Add a computer to the room; an older entry with the same network card goes first (its IP changed).

    Not by its host name: computers cloned from one image may all be called the same, and each must stay in the room.
    A student's computer goes in by the name of its network card (addresses.alias), which /etc/hosts points at its
    IP now and caramos-lab-veyon-check keeps pointing at it when the router gives it another one. host replaces that
    as the address Veyon uses (the teacher's own computer goes in by its name).
    """

    if host is None and addresses.valid_mac(student.mac):
        host = addresses.alias(student.mac)
        try:
            known = addresses.hosts_block(addresses.HOSTS.read_text(encoding="utf-8"))
        except OSError:
            known = {}
        addresses.write_hosts({**known, host: student.ip})

    objects = network_objects()
    parent = room_uid(room, objects)
    if parent is None:
        veyon("networkobjects", "add", "location", room)
        parent = room_uid(room, network_objects())
    for item in objects:
        if item.get("Type") == 3 and item.get("ParentUid") == parent and (
                (item.get("MacAddress") or "").lower() == student.mac):
            veyon("networkobjects", "remove", item["Uid"].strip("{}"))
    veyon("networkobjects", "add", "computer", student.name, host or student.ip, student.mac, room)


def veyon_teacher(room: str, user: str) -> bytes:
    if PRIVATE_KEY.exists() and not system.VEYON_PUBLIC_KEY.exists():
        veyon("authkeys", "delete", f"{KEY_NAME}/private", check=False)  # half a pair: students get the other half
        PRIVATE_KEY.unlink(missing_ok=True)
    if not PRIVATE_KEY.exists():
        veyon("authkeys", "create", KEY_NAME)
    # Veyon Master runs as the teacher: only their group may read the private key.
    veyon("authkeys", "setaccessgroup", f"{KEY_NAME}/private", system.primary_group(user))
    # ConfirmUnsafeActions: Veyon Master asks "really power down / reboot / log off ALL computers?" first. Without it
    # one click on Power down for the whole room also turned off a teacher's computer that sat in the room (a lab,
    # 2026-11-30).
    for key, value in (("Authentication/Method", "1"), ("Master/AutoSelectCurrentLocation", "true"),
                       ("Master/HideLocalComputer", "true"), ("Master/ConfirmUnsafeActions", "true")):
        veyon("config", "set", key, value)
    ensure_room(room)
    ip = system.local_ip()
    mac = system.mac_of(ip) if ip else None
    if ip and mac and valid_hostname(system.hostname()):
        # The teacher's own computer in the room, by its name: Veyon Master then knows it is this computer, opens
        # on this room by itself and leaves the teacher's own screen out (checked in a VM: by IP it does neither).
        add_computer(room, Student(name=system.hostname(), ip=ip, mac=mac), host=system.hostname())
    run(["systemctl", "enable", "--now", "veyon.service"])
    run(["systemctl", "restart", "veyon.service"], check=False, quiet=True)
    run(["systemctl", "enable", "--now", VEYON_CHECK_TIMER], check=False, quiet=True)
    return system.VEYON_PUBLIC_KEY.read_bytes()


def veyon_student(key: bytes) -> None:
    veyon("authkeys", "delete", f"{KEY_NAME}/public", check=False)
    # veyon-cli takes a file only: one of root's own, with what was read and checked once.
    with tempfile.TemporaryDirectory(prefix="caramos-lab-", dir=KEY_COPY_DIR) as folder:
        copy = Path(folder) / "key.pem"
        copy.write_bytes(key)
        veyon("authkeys", "import", f"{KEY_NAME}/public", str(copy))
    veyon("config", "set", "Authentication/Method", "1")
    # Veyon collects from Documents but hands files out to the home folder: a worksheet that pupils filled in and saved
    # where it lay was never collected, and Veyon Master said "100 %" (a lab on two VMs, 2026-12-25).
    veyon("config", "set", "FileTransfer/DestinationDirectory", "%DOCUMENTS%")
    run(["systemctl", "enable", "--now", "veyon.service"])
    run(["systemctl", "restart", "veyon.service"], check=False, quiet=True)
    run(["systemctl", "enable", "--now", VEYON_CHECK_TIMER], check=False, quiet=True)


# ---- Epoptes --------------------------------------------------------------------------------------------------


def epoptes_teacher(user: str) -> bytes:
    run(["gpasswd", "-a", user, "epoptes"])
    if not system.EPOPTES_CERT.exists():
        # Taken away when this computer left a room as a student's: its package makes a new pair.
        run(["dpkg-reconfigure", "--frontend=noninteractive", "epoptes"], quiet=True)
    run(["systemctl", "enable", "--now", "epoptes.service"])
    return system.EPOPTES_CERT.read_bytes()


def epoptes_student(teacher_host: str, certificate: bytes) -> None:
    default = f"{EPOPTES_MARK}: the teacher's computer.\nSERVER={teacher_host}\n".encode("utf-8")
    another = (read(EPOPTES_DEFAULT), read(system.EPOPTES_CERT)) != (default, certificate)
    EPOPTES_DEFAULT.write_bytes(default)
    os.chmod(EPOPTES_DEFAULT, 0o644)
    system.EPOPTES_CERT.parent.mkdir(parents=True, exist_ok=True)
    system.EPOPTES_CERT.write_bytes(certificate)
    os.chmod(system.EPOPTES_CERT, 0o644)
    if another:  # paired again with the same teacher, the screens stay where they are
        end_epoptes_sessions()
    run(["systemctl", "enable", "epoptes-client.service"])
    run(["systemctl", "restart", "epoptes-client.service"], check=False, quiet=True)


def end_epoptes_sessions() -> None:
    for signal_name, pattern in EPOPTES_SESSION:
        run(["pkill", signal_name, "-f", pattern], check=False, quiet=True)


def read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""


def stop_veyon(role: str | None) -> None:
    """role: None when the state does not say that this computer is in a room with Veyon."""

    run(["systemctl", "disable", "--now", VEYON_CHECK_TIMER], check=False, quiet=True)
    if role is not None or not PRIVATE_KEY.exists():  # else a teacher's computer with its own key, which nobody else has
        veyon("authkeys", "delete", f"{KEY_NAME}/public", check=False)
        if role == TEACHER:
            veyon("authkeys", "delete", f"{KEY_NAME}/private", check=False)
            addresses.forget()
        veyon("config", "set", "Authentication/Method", "0", check=False)
    # Last: veyon-cli saving its configuration enables veyon.service again (Service/Autostart, checked in a VM),
    # which left Veyon Server starting at every boot of a computer that had left the lab.
    run(["systemctl", "disable", "--now", "veyon.service"], check=False, quiet=True)


def stop_epoptes(role: str | None) -> None:
    if role == TEACHER:
        run(["systemctl", "disable", "--now", "epoptes.service"], check=False, quiet=True)
        return
    run(["systemctl", "disable", "--now", "epoptes-client.service"], check=False, quiet=True)
    end_epoptes_sessions()
    # Without the teacher's certificate the client does not start at the next login either.
    system.EPOPTES_CERT.unlink(missing_ok=True)
    EPOPTES_DEFAULT.unlink(missing_ok=True)


def stop_software(keep: str | None = None) -> None:
    """The software of the room that this computer is in stops, and its teacher's key goes; so does what lies here beside
    it, from a change that a power cut ended halfway or from CaramOS up to 1.7.0.2, which left the one before running.
    keep: the software of the room that this computer changes to, once that one is set up."""

    state = system.read_state(STATE_FILE)
    backend, role = state.get("backend"), state.get("role")
    if keep != VEYON and (backend == VEYON or system.VEYON_PUBLIC_KEY.exists()):
        stop_veyon(role if backend == VEYON else None)
    if keep != EPOPTES and (backend == EPOPTES or read(EPOPTES_DEFAULT).startswith(EPOPTES_MARK.encode("utf-8"))):
        stop_epoptes(role if backend == EPOPTES else STUDENT)


# ---- commands -------------------------------------------------------------------------------------------------


def teacher(backend: str, room: str) -> None:
    user = system.login_user()
    emit("step", text="install")
    install_software(backend, TEACHER)
    emit("step", text="configure")
    key = veyon_teacher(room, user) if backend == VEYON else epoptes_teacher(user)
    stop_software(keep=backend)
    ports = open_firewall(PORTS[(backend, TEACHER)])
    write_lab_defaults()
    write_state({"role": TEACHER, "backend": backend, "room": room, "user": user, "code": key_number(key),
                 "ports": ports})
    emit("done")


def student(backend: str, room: str, teacher_host: str, teacher_name: str, key_file: Path) -> None:
    with open(key_file, "rb") as stream:
        key = stream.read(MAX_KEY + 1)
    if len(key) > MAX_KEY or b"-----BEGIN " not in key:
        raise HelperError("the key file is not a PEM key or certificate")
    emit("step", text="install")
    install_software(backend, STUDENT)
    emit("step", text="configure")
    if backend == VEYON:
        veyon_student(key)
    else:
        epoptes_student(teacher_host, key)
    stop_software(keep=backend)
    ports = open_firewall(PORTS[(backend, STUDENT)])
    write_lab_defaults()
    write_state({"role": STUDENT, "backend": backend, "room": room,
                 "teacher": {"host": teacher_host, "name": teacher_name}, "code": key_number(key),
                 "ports": ports})
    emit("done")


def add_computers(room: str, lines) -> None:
    """Students that registered while the pairing page is open, one JSON line each, until stdin closes."""

    # The page answers the students on 47011/47012: a firewall that closes them let no student find this computer (a school
    # lab, 2026-12-01). Whoever took the rules away since the setup gets them back with this page.
    ports = open_firewall(PORTS[(VEYON, TEACHER)])
    state = system.read_state(STATE_FILE)
    if state and state.get("ports") != ports:
        write_state({**state, "ports": ports})
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            student = parse_registration(line.encode("utf-8"))
            add_computer(room, student)
        except (PairingError, HelperError) as error:
            emit("error", text=str(error), line=line[:200])
            continue
        emit("added", **student.as_json())


def leave() -> None:
    stop_software()
    open_firewall([])
    remove_lab_defaults()
    STATE_FILE.unlink(missing_ok=True)
    emit("done")


def main(argv: list[str] | None = None) -> int:
    signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    parser = argparse.ArgumentParser(prog="caramos-lab-helper")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("teacher", "student"):
        command = commands.add_parser(name)
        command.add_argument("--backend", choices=BACKENDS, required=True)
        command.add_argument("--room", required=True)
        if name == "student":
            command.add_argument("--teacher-host", required=True)
            command.add_argument("--teacher-name", required=True)
            command.add_argument("--key", type=Path, required=True)
    commands.add_parser("add-computers").add_argument("--room", required=True)
    commands.add_parser("leave")
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        emit("error", text="must run as root (pkexec)")
        return 2
    try:
        if getattr(args, "room", None) is not None and not valid_room(args.room):
            raise HelperError("bad room name")
        if args.command == "teacher":
            teacher(args.backend, args.room)
        elif args.command == "student":
            if not (valid_ip(args.teacher_host) and valid_hostname(args.teacher_name)):
                raise HelperError("bad teacher address")
            student(args.backend, args.room, args.teacher_host, args.teacher_name, args.key)
        elif args.command == "add-computers":
            add_computers(args.room, sys.stdin)
        else:
            leave()
    except EpoptesGone as error:
        emit("error", text=str(error), reason="epoptes-gone")
        return 1
    except (HelperError, OSError, KeyError) as error:
        emit("error", text=str(error))
        return 1
    return 0
