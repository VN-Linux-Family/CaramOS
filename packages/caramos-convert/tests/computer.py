"""A Linux Mint 22.3 in a folder whose apt-get, apt-mark and dpkg are a small stand-in, for the tests of the stage
`caramos`: they need many installs, and those that fail in one certain way. The real ones have their tests beside them.

The stand-in keeps to the rules of dpkg that the stage has to live with: a configuration file that is there stays as it
is, one that a person deleted stays away until --force-confmiss, also when the package was removed long ago and only its
configuration is left, and a package that is half there keeps `apt-get check` from being happy. For the engine's tests
(engines.py) it also answers what the offer asks: which packages would come, how much there is to download.
"""

from __future__ import annotations

import json
import os
import re
import unittest.mock
from pathlib import Path

import cuts
import machines
from harness import PATH

from caramos_convert import install, journal, locks
from caramos_convert.view import View

PACKAGE_DIR = Path(__file__).resolve().parents[1]
# The uid of the one account: the tester's own when it is that of a person, so that the home is its own.
ACCOUNT = os.getuid() if 1000 <= os.getuid() <= 59999 else 1000
NAMES = ["caramos-desktop-cinnamon", "vlc"]
OTA, COMMON = "caramos-ota", "caramos-settings-common"
# With NAMES.
BRINGS = [OTA, COMMON, "caramos-settings-cinnamon", "caramos-branding"]
PARTS = "/etc/apt/sources.list.d"
PPA_SOURCE, PPA_KEY = f"{PARTS}/caramos-ppa.sources", "/usr/share/keyrings/caramos-archive-keyring.gpg"
LOTUS_SOURCE, LOTUS_KEY = f"{PARTS}/fcitx5-lotus.list", "/etc/apt/keyrings/fcitx5-lotus.gpg"
# What each package brings of the four files.
FILES = {OTA: {PPA_SOURCE: "the PPA\n", PPA_KEY: "key of the PPA\n"},
         COMMON: {LOTUS_SOURCE: "Lotus\n", LOTUS_KEY: "key of Lotus\n"}}
# Mint's own list.
OFFICIAL = f"{PARTS}/official-package-repositories.list"
RELEASE, LEDGER = "/etc/caramos-release", "/var/lib/caramos-ota/migrations.json"
PERSONS = {
    f"{PARTS}/lotus.list": "deb [signed-by=/etc/apt/keyrings/lotus.gpg] https://fcitx5-lotus.pages.dev/apt/noble noble main\n",
    LOTUS_KEY: "an older key of Lotus\n",
    f"{PARTS}/caram-os.list": "deb http://ppa.launchpad.net/vietnamlinuxfamily/caram-os/ubuntu noble main\n",
}
LOCALE, MENU = "/etc/default/locale", "/boot/grub/grub.cfg"
INSTALLED, REMOVED = "install ok installed", "deinstall ok config-files"

STAND_IN = """\
#!/usr/bin/python3 -IS
import fcntl, json, os, sys, time

base = os.environ["QA_COMPUTER"]
root, status = f"{base}/root", f"{base}/root/var/lib/dpkg/status"
with open(f"{base}/plan") as file:
    plan = json.load(file)
packages, versions = {}, {}
with open(status) as file:
    for stanza in file.read().split("\\n\\n"):
        fields = dict(line.split(": ", 1) for line in stanza.splitlines())
        if fields:
            packages[fields["Package"]], versions[fields["Package"]] = fields["Status"], fields["Version"]
before, old = dict(packages), dict(versions)
program, words, names, options, view = os.path.basename(sys.argv[0]), iter(sys.argv[1:]), [], {}, ""
for word in words:
    if word in ("-c", "-o"):
        name, _, value = next(words).partition("=")
        if word == "-c":
            view = os.path.dirname(name)
        options[name] = value
    elif word.startswith("--root="):
        options["--root"] = word
    elif word.startswith("-"):
        options[word] = ""
    else:
        names.append(word)

def there(path):
    return os.path.lexists(root + path)

def held(path):
    try:
        with open(root + path) as file:
            fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return False
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True

def save():
    # In one step: another program can begin at this moment, and reads it too.
    with open(f"{base}/plan.new", "w") as file:
        json.dump(plan, file)
    os.replace(f"{base}/plan.new", f"{base}/plan")

def write(path, text):
    os.makedirs(os.path.dirname(root + path), exist_ok=True)
    with open(root + path, "w") as file:
        file.write(text)

def put(name, state):
    for path, text in plan["files"].get(name, {}).items():
        missed = name in before and options.get("DPkg::Options::") != "--force-confmiss"
        # As its older version had it, so nobody has changed it.
        if there(path) and open(root + path).read() == plan["was"].get(path):
            missed = False
            os.unlink(root + path)
        if not path.startswith("/etc/") or not (there(path) or missed):
            write(path, text)
    packages[name], versions[name] = state, plan["new"].get(name, versions.get(name, "1"))
    if name == "caramos-settings-common" and state == "install ok installed" and not there(plan["ledger"]):
        if not there(plan["release"]):
            write(plan["ledger"], plan["seeded"])
            write(plan["release"], "1.7.0")
    if name == "caramos-branding" and state == "install ok installed":
        # Its postinst calls update-grub. GRUB's 00_header has the language of the menu from LANG alone.
        lang = os.environ.get("LANG", "").split(".")[0]
        write("/boot/grub/grub.cfg", "" if lang in ("", "C", "POSIX") else f"set lang={lang}\\n")

try:
    with open(f"{root}/var/lib/caramos/converting") as file:
        stage = json.load(file).get("stage")
except (FileNotFoundError, ValueError):
    stage = None
question = program == "apt-cache" or {"check", "download"} & set(names) or any(
    word in options for word in ("-s", "--print-uris", "--print-architecture", "--verify"))
# What installing them would bring, and what would go: `gdebi-`.
goes = [name[:-1] for name in names[1:] if name.endswith("-")]
goes += plan["replaced"] if "cinnamon" in names else []
goes = [name for name in goes if packages.get(name, " config-files").split()[-1] not in ("config-files", "not-installed")]
names = [name for name in names if not name.endswith("-")]
brings = plan["brings"] if any(name.startswith("caramos-") for name in names) else []
coming = [name for name in [*names[1:], *brings] if not packages.get(name, "").endswith(" installed")]
newer = [name for name in names[1:] if name not in coming and versions[name] != plan["new"].get(name, versions[name])]
with open(f"{base}/calls", "a") as file:
    file.write(json.dumps({
        "command": [program, *sys.argv[1:]],
        "names": names,
        "options": options,
        "environment": {name: os.environ.get(name) for name in ("DEBIAN_FRONTEND", "NEEDRESTART_SUSPEND", "LC_ALL")},
        "stage": stage,
        "accounts": there("/var/lib/caramos/accounts.json"),
        "there": [path for path in plan["watched"] if there(path)],
        "question": bool(question),
        "journal": there("/var/lib/caramos/converting"),
        "mark": there("/run/caramos-convert/converted"),
        "locked": held("/var/lib/caramos-ota/lock"),
        "inhibited": any(name.startswith("inhibited") for name in os.listdir(base)),
    }) + "\\n")
code = 0
if program == "apt-cache":
    for name in names[1:]:
        print(f"Package: {name}\\nVersion: {plan['new'].get(name, 1)}\\nRecommends: {', '.join(plan['recommends'].get(name, []))}\\n")
elif "-s" in options and set(goes) & set(plan["needed"]) and brings:
    print("E: Unable to correct problems, you have held broken packages.", file=sys.stderr)
    code = 100
elif "-s" in options:
    print("".join(f"Inst {name} (1 CaramOS [all])\\n" for name in coming), end="")
    print("".join(f"Inst {name} [1] (2 Mint [all])\\n" for name in newer), end="")
    print("".join(f"Remv {name} [1]\\n" for name in [*plan["removes"], *goes]), end="")
elif "--print-uris" in options:
    for name in [*coming, *newer]:
        if not os.path.exists(f"{view}/archives/{name}.deb"):
            print(f"'http://ppa.example/{name}.deb' {name}.deb 1000 MD5Sum:0")
    print("After this operation, 10.0 MB of additional disk space will be used.")
elif "--download-only" in options:
    with open(int(options["APT::Status-Fd"]), "w") as file:
        file.write("dlstatus:1:50.0000:Retrieving\\n")
        # Without a reader at the pipe this program ends, as apt does.
        for _ in range(10 * plan["slow_fetch"]):
            time.sleep(0.1)
            print("dlstatus:1:50.0000:Retrieving", file=file, flush=True)
    if plan["fetch"]:
        plan["fetch"] -= 1
        save()
        print("E: Failed to fetch http://ppa.example/vlc.deb  Connection failed", file=sys.stderr)
        code = 100
    else:
        for name in [*coming, *newer]:
            open(f"{view}/archives/{name}.deb", "w").close()
        # What somebody else does to the computer while we download.
        packages.update(plan["meanwhile"])
elif "download" in names:
    import shutil
    shutil.copy(f"{base}/{names[1]}.deb", ".")
elif names == ["update"]:
    if not view:
        time.sleep(plan["slow_update"])
elif "--print-architecture" in options:
    print("amd64")
elif "--verify" in options:
    for name in names:
        for path, text in plan["files"].get(name, {}).items():
            kind = "c" if path.startswith("/etc/") else " "
            if not there(path):
                print(f"missing   {kind} {path}")
            elif open(root + path).read() != text:
                print(f"??5?????? {kind} {path}")
elif "--purge" in options:
    code = plan["purge"]
    if not code:
        for name in names:
            packages.pop(name, None)
        # Its postrm. The import takes as long as everything else here.
        import shutil
        shutil.rmtree(f"{root}/var/cache/caramos-convert", ignore_errors=True)
elif program == "dpkg" and "--remove" in options:
    for name in names:
        if name in plan["stays"]:
            print(f"dpkg: error processing package {name} (--remove):", file=sys.stderr)
            code = 1
        else:
            packages[name] = "deinstall ok config-files"
elif program == "dpkg" and not plan["stuck"]:
    for name, state in before.items():
        if state.split()[2] in ("unpacked", "half-configured"):
            if name in plan["bad"]:
                code = 1
            else:
                put(name, "install ok installed")
elif program == "apt-mark":
    code = plan["mark"]
elif names == ["check"]:
    whole = {state.split()[2] for state in packages.values()} <= {"installed", "config-files"}
    code = 0 if whole and not plan["unmet"] else 100
elif program == "apt-get" and "--fix-broken" not in options:
    percent = [0, 50.4, 97.6]
    time.sleep(plan["slow_install"])
    if "--no-remove" in options and goes:
        percent, code = percent[:1], 100
        print("E: Packages need to be removed but remove is disabled.", file=sys.stderr)
    elif "--reinstall" not in options and plan["fail"]:
        plan["fail"] -= 1
        save()
        percent, code = percent[:2], 100
        for name, state in plan["leaves"].items():
            put(name, state)
        print("E: Sub-process /usr/bin/dpkg returned an error code (1)", file=sys.stderr)
    elif bad := [name for name in plan["bad"] if packages.get(name) != "install ok installed"
                 and (name in names or packages.get(name, "deinstall ok config-files") != "deinstall ok config-files")]:
        # The preinst of the first one ends everything; a postinst that fails leaves the others alone. apt also tries to
        # configure what is half there already and was not asked for.
        refused = [name for name in bad if not plan["bad"][name]]
        percent, code = percent[:2], 100
        for name in [] if refused else [*names[1:], *brings]:
            if packages.get(name) != "install ok installed":
                put(name, plan["bad"].get(name) or "install ok installed")
        name = (refused or bad)[0]
        print(plan["says"].get(name) or f"dpkg: error processing package {name} (--configure):\\n {name} says no", file=sys.stderr)
        print("E: Sub-process /usr/bin/dpkg returned an error code (1)", file=sys.stderr)
    else:
        for name in names[1:] if "--reinstall" in options else [*names[1:], *brings]:
            if packages.get(name) != "install ok installed" or "--reinstall" in options or name in newer:
                put(name, "install ok installed")
        for name in goes:
            del packages[name]
        for name, state in plan["again"].items() if "--reinstall" in options else ():
            packages[name], code = state, 100
    if "APT::Status-Fd" in options:
        with open(int(options["APT::Status-Fd"]), "w") as file:
            file.writelines(f"pmstatus:vlc:{number:.4f}:Unpacking\\n" for number in percent)
if (packages, versions) != (before, old):
    with open(f"{status}.new", "w") as file:
        for name, state in packages.items():
            needs = f"Depends: {plan['depends'][name]}\\n" if name in plan["depends"] else ""
            file.write(f"Package: {name}\\nStatus: {state}\\nArchitecture: all\\nVersion: {versions.get(name, 1)}\\n{needs}\\n")
    os.replace(f"{status}.new", status)
sys.exit(code)
"""


class Computer:
    """`fail`: how many of the next installs fail. `leaves`: the packages that each of them leaves, with their status.
    `again`: the same for a --reinstall, which fails then. `stuck`: dpkg cannot configure them. `mark`: the exit status of
    apt-mark.

    In the plan: `bad` are packages that can never be installed, each with the status that a try leaves, or "" for one whose
    preinst refuses, which ends the whole install; `says` has what is said then, when it is something else than "no".
    `stays`: those that dpkg cannot remove. `needed`: those without which CaramOS cannot be."""

    def __init__(self, base: Path, *, person: bool = True, installed: dict[str, str] | None = None, fail: int = 0,
                 leaves: dict[str, str] | None = None, again: dict[str, str] | None = None, stuck: bool = False,
                 mark: int = 0) -> None:
        self.base, self.root = base, base / "root"
        self.view = View(self.root, self.root / "var/cache/caramos-convert")
        self.progress: list[tuple[int, int]] = []
        self.root.mkdir(parents=True)
        machines.mint(self.root)
        # The account is the one who runs the tests, so that its home belongs to it (homes.py looks).
        self.write("/etc/passwd", f"root:x:0:0::/root:/bin/sh\nlan:x:{ACCOUNT}:{ACCOUNT}:Lan:/home/lan:/bin/bash\n")
        (self.root / "home/lan").mkdir(parents=True)
        self.write(OFFICIAL, "deb http://packages.linuxmint.com zena main\n")
        for name in ("etc/apt/keyrings", "usr/share/keyrings", "var/cache", "var/lib/dpkg"):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        (self.root / locks.DPKG_LOCK).touch(mode=0o640)
        for file in (*(PACKAGE_DIR / "apt").iterdir(), *(PACKAGE_DIR / "apt-resolute").iterdir()):
            self.write(f"/usr/share/caramos-convert/{file.parent.name}/{file.name}", file.read_bytes())
        for path, text in PERSONS.items() if person else ():
            self.write(path, text)
        self.packages({"mint-info-cinnamon": INSTALLED, "cinnamon": INSTALLED} | (installed or {}))
        self.watched = [*PERSONS, PPA_SOURCE, PPA_KEY, LOTUS_SOURCE, RELEASE, LEDGER]
        self.plan(fail=fail, leaves=leaves or {}, again=again or {}, stuck=stuck, mark=mark, files=FILES, brings=BRINGS,
                  unmet=False, release=RELEASE, ledger=LEDGER, watched=self.watched, seeded="seeded", depends={},
                  recommends={}, removes=[], new={}, was={}, replaced=[], meanwhile={}, fetch=0, purge=0, slow_install=0,
                  slow_update=0, slow_fetch=0, bad={}, says={}, stays=[], needed=["fcitx5", *BRINGS])
        (base / "bin").mkdir()
        for name in ("apt-get", "apt-mark", "apt-cache", "dpkg"):
            program = base / "bin" / name
            program.write_text(STAND_IN, encoding="utf-8")
            program.chmod(0o755)
        self.environment = {"PATH": f"{base}/bin:{PATH}", "QA_COMPUTER": str(base)}

    def write(self, path: str, content: str | bytes) -> None:
        target = self.root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode())

    def read(self, path: str) -> str | None:
        target = self.root / path.lstrip("/")
        return target.read_text(encoding="utf-8") if target.exists() else None

    def plan(self, **changes: object) -> None:
        path = self.base / "plan"
        plan = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        path.write_text(json.dumps(plan | changes), encoding="utf-8")

    def packages(self, states: dict[str, str], depends: dict[str, str] | None = None,
                 provides: dict[str, str] | None = None, versions: dict[str, str] | None = None) -> None:
        """dpkg's status, instead of the one that is there."""
        text = ""
        for name, state in states.items():
            text += f"Package: {name}\nStatus: {state}\nArchitecture: all\nVersion: {(versions or {}).get(name, 1)}\n"
            for field, values in (("Depends", depends or {}), ("Provides", provides or {})):
                text += f"{field}: {values[name]}\n" if name in values else ""
            text += "\n"
        self.write("/var/lib/dpkg/status", text)

    def states(self) -> dict[str, str]:
        text = self.read("/var/lib/dpkg/status")
        return dict(re.findall(r"^Package: (.*)\nStatus: \S+ \S+ (.*)$", text, re.MULTILINE))

    def versions(self) -> dict[str, str]:
        text = self.read("/var/lib/dpkg/status")
        return dict(re.findall(r"^Package: (.*)\nStatus: .*\nArchitecture: .*\nVersion: (.*)$", text, re.MULTILINE))

    def convert(self, edition: str = "cinnamon") -> str:
        """The stage as the engine calls it: with a new journal, or with the one that is there."""
        with unittest.mock.patch.dict(os.environ, self.environment):
            found = journal.read(self.root) or install.begin(self.view, NAMES, edition, self.root)
            return install.stage_caramos(self.view, found, self.root, self.bar)

    def bar(self, done: int, whole: int) -> None:
        self.progress.append((done, whole))

    def calls(self) -> list[dict]:
        """What apt and dpkg were called for since the last time, apart from questions."""
        path = self.base / "calls"
        found = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
        path.unlink(missing_ok=True)
        return [call for call in found if not call["question"]]

    def tree(self) -> dict[str, tuple[str, int, bytes | str]]:
        """Every path of the computer apart from our cache."""
        return cuts.tree(self.root, "var/cache/")

    def outcome(self) -> dict[str, tuple[str, bytes | str]]:
        """The same without what is another one in every run: the times."""
        return {name: (mode, re.sub(rb'"recorded_at": ".*"', b"", content) if isinstance(content, bytes) else content)
                for name, (mode, _, content) in self.tree().items()}
