"""The per-user step runner (Task 10; design 4.3; unit parts of TC-RUN-01, 09, 14; Review Focus 3 and 4).

Every test has a root of its own (the steps folder, accounts.json, the handover's marker, the ledger) and a home of
its own, and calls main() in this process with that root and an environment whose PATH starts with fake `dconf` and
`xfconf-query` commands. The fakes keep their values in a JSON file (dconf: a user and a system database; xfconf: the
account's channel files, as xfconfd writes them) and log every call, so a test sees what the runner asked for.
"""

from __future__ import annotations

import hashlib
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import types
import unittest
from pathlib import Path

from harness import require_tools

PACKAGE_DIR = Path(__file__).resolve().parents[1]
COMMON = PACKAGE_DIR / "payload/caramos-settings-common"
LIBRARY = COMMON / "usr/lib/caramos"
STEPS_FOLDER = COMMON / "usr/share/caramos/user-steps"
SNIPPET = COMMON / "etc/X11/Xsession.d/97caramos-user-steps"
sys.path.insert(0, str(LIBRARY))

from caramos_user_steps import accounts as accounts_module  # noqa: E402
from caramos_user_steps.accounts import AccountsError, read_accounts  # noqa: E402
from caramos_user_steps.main import main  # noqa: E402
from caramos_user_steps.old_defaults import OldDefaults  # noqa: E402
from caramos_user_steps.session import Session  # noqa: E402
from caramos_user_steps.steps import STEP_RE, find_steps, latest  # noqa: E402

UID = os.getuid()
USER = pwd.getpwuid(UID).pw_name
ID = "0f2c1d6e-6a0b-4d5e-9a57-0d3c8f3f9b11"
OTHER_ID = "7d1b2a44-0000-4c3e-8f00-111122223333"
OLD_TIME = 86400.0  # 2 January 1970
MARKER_TIME = time.time() - 3600

FAKE_DCONF = r'''#!/usr/bin/python3 -I
import json, os, sys
state, log = os.environ["FAKE_STATE"], os.environ["FAKE_LOG"]
profile = os.environ.get("DCONF_PROFILE", "")
with open(log, "a") as stream:
    stream.write(json.dumps(["dconf"] + sys.argv[1:] + ["profile=" + os.path.basename(profile)]) + "\n")
try:
    with open(state) as stream:
        data = json.load(stream)
except FileNotFoundError:
    data = {}
user, system = data.setdefault("user", {}), data.setdefault("system", {})
command, args = sys.argv[1], sys.argv[2:]
if command == "read":
    value = user.get(args[0])
    if value is None and not profile.endswith("user-only.dconf-profile"):
        value = system.get(args[0])
    if value is not None:
        print(value)
elif command == "write":
    user[args[0]] = args[1]
elif command == "reset":
    if args[0] in os.environ.get("FAKE_LOCKED", "").split(","):
        sys.exit(1)
    user.pop(args[0], None)
else:
    sys.exit(1)
with open(state, "w") as stream:
    json.dump(data, stream)
'''

FAKE_XFCONF = r'''#!/usr/bin/python3 -I
import json, os, sys
import xml.etree.ElementTree as ET
log = os.environ["FAKE_LOG"]
with open(log, "a") as stream:
    stream.write(json.dumps(["xfconf-query"] + sys.argv[1:]) + "\n")
args = sys.argv[1:]
channel, prop = args[args.index("-c") + 1], args[args.index("-p") + 1]
folder = os.path.join(os.environ["HOME"], ".config/xfce4/xfconf/xfce-perchannel-xml")
path = os.path.join(folder, channel + ".xml")
try:
    root = ET.parse(path).getroot()
except FileNotFoundError:
    root = ET.Element("channel", name=channel, version="1.0")
names = [part for part in prop.split("/") if part]
node = root
for name in names[:-1]:
    child = next((c for c in node.findall("property") if c.get("name") == name), None)
    if child is None:
        child = ET.SubElement(node, "property", name=name, type="empty")
    node = child
leaf = next((c for c in node.findall("property") if c.get("name") == names[-1]), None)
if "-r" in args:
    if prop in os.environ.get("FAKE_LOCKED", "").split(","):
        sys.exit(1)
    if leaf is not None:
        node.remove(leaf)
elif "-s" in args:
    if leaf is None:
        leaf = ET.SubElement(node, "property", name=names[-1])
    leaf.set("type", args[args.index("-t") + 1])
    leaf.set("value", args[args.index("-s") + 1])
else:
    sys.exit(1)
os.makedirs(folder, exist_ok=True)
ET.ElementTree(root).write(path)
'''


def step_body(text: str) -> str:
    return textwrap.dedent(text).lstrip()


RECORD = """
def run(session):
    with open(session.home / "ran", "a") as stream:
        stream.write("{label}\\n")
"""


class RunnerCase(unittest.TestCase):
    """A root, a home and the fakes; `login()` is one login of this account."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="user-steps-"))
        self.addCleanup(self._cleanup)
        self.root = self.tmp / "root"
        self.home = self.tmp / "home"
        self.bin = self.tmp / "bin"
        for folder in (self.root, self.home, self.bin):
            folder.mkdir()
        self.steps = self.root / "usr/share/caramos/user-steps"
        self.steps.mkdir(parents=True)
        shutil.copy2(STEPS_FOLDER / "user-only.dconf-profile", self.steps / "user-only.dconf-profile")
        self.state = self.tmp / "fake-state.json"
        self.calls = self.tmp / "fake-calls.log"
        for name, text in (("dconf", FAKE_DCONF), ("xfconf-query", FAKE_XFCONF)):
            (self.bin / name).write_text(text, encoding="utf-8")
            (self.bin / name).chmod(0o755)
        self.environ = {
            "HOME": str(self.home),
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "FAKE_STATE": str(self.state),
            "FAKE_LOG": str(self.calls),
            "LANG": "C.UTF-8",
        }

    def _cleanup(self) -> None:
        for path in self.tmp.rglob("*"):
            if path.is_dir() and not path.is_symlink():
                path.chmod(0o755)
        shutil.rmtree(self.tmp)

    def tearDown(self) -> None:
        # RUN-09: no call of any test asked dconf to update the system databases.
        self.assertNotIn("update", [call[1] for call in self.fake_calls() if call[0] == "dconf"])

    # --- the system ----------------------------------------------------------------------------------------------

    def add_step(self, number: int, scope: str = "all", name: str = "fix", body: str | None = None) -> Path:
        path = self.steps / f"{number:04d}-{scope}-{name}.py"
        path.write_text(step_body(body if body is not None else RECORD.format(label=path.name)), encoding="utf-8")
        return path

    def write_accounts(self, *, system: str = "handover", baseline: dict | None = None, listed: dict | None = None,
                       ident: str = ID, recorded_at: str = "2027-01-10T08:00:00+07:00") -> None:
        data = {
            "schema": 1,
            "id": ident,
            "system": system,
            "recorded_at": recorded_at,
            "baseline": baseline if baseline is not None else {"cinnamon": 4, "xfce": 4},
            "accounts": listed if listed is not None else {},
        }
        path = self.root / "var/lib/caramos/accounts.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")

    def handover_done(self, when: float = MARKER_TIME) -> None:
        path = self.root / "var/lib/caramos/handover-done"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
        os.utime(path, (when, when))

    def seeded(self, at: str) -> None:
        path = self.root / "var/lib/caramos-ota/migrations.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schema": 1, "applied_migrations": [],
                                    "seeded": {"at": at, "by": "test", "version": "1.7.0"}}), encoding="utf-8")

    def old_defaults(self, data: dict) -> None:
        path = self.root / "usr/share/caramos/adoption/old-defaults.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        full = {"schema": 1, "dconf": {}, "xfconf": {}, "spices": {}, "ini": {}, "files": {}}
        full.update(data)
        path.write_text(json.dumps(full), encoding="utf-8")

    # --- the home ------------------------------------------------------------------------------------------------

    def home_file(self, relative: str, content: str = "x", when: float | None = None) -> Path:
        path = self.home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        if when is not None:
            os.utime(path, (when, when))
        return path

    def dconf_values(self, user: dict | None = None, system: dict | None = None) -> None:
        self.state.write_text(json.dumps({"user": user or {}, "system": system or {}}), encoding="utf-8")

    def user_dconf(self) -> dict:
        if not self.state.exists():
            return {}
        return json.loads(self.state.read_text(encoding="utf-8")).get("user", {})

    def fake_calls(self) -> list[list[str]]:
        if not self.calls.exists():
            return []
        return [json.loads(line) for line in self.calls.read_text(encoding="utf-8").splitlines()]

    @property
    def stamp_path(self) -> Path:
        return self.home / ".local/state/caramos/user-steps"

    def stamp(self) -> str | None:
        return self.stamp_path.read_text(encoding="utf-8") if self.stamp_path.exists() else None

    def write_stamp(self, text: str) -> None:
        self.stamp_path.parent.mkdir(parents=True, exist_ok=True)
        self.stamp_path.write_text(text, encoding="utf-8")

    def ran(self) -> list[str]:
        path = self.home / "ran"
        return path.read_text(encoding="utf-8").split() if path.exists() else []

    def log_lines(self) -> list[str]:
        path = self.home / ".local/state/caramos/user-steps.log"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def login(self, desktop: str = "cinnamon") -> int:
        self.environ["XDG_CURRENT_DESKTOP"] = desktop.capitalize() if desktop == "cinnamon" else "XFCE"
        code = main([desktop], root=self.root, environ=self.environ)
        self.assertEqual(0, code)
        lines = self.log_lines()
        self.assertTrue(lines and re.fullmatch(r"user-steps: finished in \d+ ms", lines[-1]), lines[-3:])
        return code

    def login_in_child(self, desktop: str = "cinnamon", timeout: float = 60) -> None:
        """One login in a process of its own, so a run that blocks or hangs fails the test instead of hanging it."""
        code = ("import sys, json; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
                "from caramos_user_steps.main import main; "
                "sys.exit(main([sys.argv[4]], root=Path(sys.argv[2]), environ=json.loads(sys.argv[3])))")
        try:
            result = subprocess.run([sys.executable, "-IB", "-c", code, str(LIBRARY), str(self.root),
                                     json.dumps(self.environ), desktop], timeout=timeout)
        except subprocess.TimeoutExpired:
            self.fail(f"the login did not end within {timeout} s")
        self.assertEqual(0, result.returncode)

    def session(self, log: list[str] | None = None) -> Session:
        return Session(desktop="cinnamon", home=self.home, user=USER, uid=UID, environ=self.environ,
                       log=(log.append if log is not None else lambda message: None),
                       old_defaults=OldDefaults.load(self.root / "usr/share/caramos/adoption/old-defaults.json"),
                       root=self.root)


class DecisionTests(RunnerCase):
    def test_new_account_is_stamped(self) -> None:
        self.add_step(1)
        self.add_step(2, "cinnamon")
        self.write_accounts()
        self.login()
        self.assertEqual(f"cinnamon 2\naccounts {ID}\n", self.stamp())
        self.assertEqual([], self.ran())
        self.assertIn("user-steps: new account", self.log_lines())

    def test_new_account_loads_only_what_it_needs(self) -> None:
        """The first login of a new account waits for the runner, which only stamps it: the parts that change settings
        (session.py, input_method.py) and what they load of Python stay out."""
        self.add_step(1)
        self.write_accounts()
        code = ("import sys; from pathlib import Path; sys.path.append(sys.argv[1])\n"
                "from caramos_user_steps.main import main\n"
                "main(['xfce'], root=Path(sys.argv[2])); print(' '.join(sys.modules))")
        done = subprocess.run([sys.executable, "-IB", "-c", code, LIBRARY, self.root], env=self.environ,
                              capture_output=True, text=True, check=True)
        self.assertIn("user-steps: new account", self.log_lines())
        loaded = done.stdout.split()
        self.assertIn("caramos_user_steps.decide", loaded)
        for name in ("caramos_user_steps.session", "caramos_user_steps.input_method", "caramos_user_steps.old_defaults",
                     "subprocess", "xml.etree.ElementTree", "typing"):
            self.assertNotIn(name, loaded)

    def test_new_account_does_not_wait_for_the_disk(self) -> None:
        """An fsync takes seconds on a disk that others keep busy, and the desktop waits for the runner. A new account
        whose stamp a power cut took is a new account again at its next login. An account that a step changed waits."""
        self.add_step(1)
        self.write_accounts()
        code = ("import os, sys; from pathlib import Path; sys.path.append(sys.argv[1])\n"
                "from caramos_user_steps.main import main\n"
                "real, synced = os.fsync, []; os.fsync = lambda descriptor: (synced.append(1), real(descriptor))\n"
                "main(['xfce'], root=Path(sys.argv[2])); print(len(synced))")

        def synced() -> int:
            return int(subprocess.run([sys.executable, "-IB", "-c", code, LIBRARY, self.root], env=self.environ,
                                      capture_output=True, text=True, check=True).stdout.split()[-1])

        self.assertEqual(0, synced())
        self.assertEqual(f"xfce 1\naccounts {ID}\n", self.stamp())
        self.add_step(2)
        self.assertGreater(synced(), 0)
        self.assertEqual(f"xfce 2\naccounts {ID}\n", self.stamp())

    def test_new_account_after_96_wrote_dconf(self) -> None:
        # RUN-01: caramos-ota's 96 hooks ran just before and wrote dconf/user: newer than the handover → still new.
        self.add_step(1)
        self.add_step(2)
        self.handover_done()
        self.write_accounts()
        self.home_file(".config/dconf/user", when=time.time())
        self.home_file(".local/state/caramos/login-actions.json", when=time.time())
        self.login()
        self.assertEqual([], self.ran())
        self.assertEqual(f"cinnamon 2\naccounts {ID}\n", self.stamp())

    def test_listed_account_starts_at_baseline(self) -> None:
        for number in range(3, 7):
            self.add_step(number)
        self.write_accounts(baseline={"cinnamon": 4}, listed={str(UID): {"user": USER, "mode": "handover"}})
        self.login()
        self.assertEqual(["0005-all-fix.py", "0006-all-fix.py"], self.ran())
        self.assertEqual(f"cinnamon 6\nxfce 0\naccounts {ID}\n", self.stamp())

    def test_listed_without_a_baseline_starts_at_0(self) -> None:
        self.add_step(1)
        self.write_accounts(baseline={"xfce": 4}, listed={str(UID): {"user": USER, "mode": "handover"}})
        self.login()
        self.assertEqual(["0001-all-fix.py"], self.ran())

    def test_listed_uid_with_another_name(self) -> None:
        self.add_step(1)
        self.add_step(2)
        self.write_accounts(baseline={"cinnamon": 0}, listed={str(UID): {"user": USER + "x", "mode": "handover"}})
        self.login()
        self.assertEqual([], self.ran())
        self.assertEqual(f"cinnamon 2\naccounts {ID}\n", self.stamp())

    def test_old_home_not_listed(self) -> None:
        # RUN-14's unit part: an account the handover could not list (a network account) with state from before it.
        for number in (3, 4, 5):
            self.add_step(number)
        self.handover_done()
        self.write_accounts(baseline={"cinnamon": 4})
        self.home_file(".config/dconf/user", when=MARKER_TIME - 86400)
        self.login()
        self.assertEqual(["0005-all-fix.py"], self.ran())
        self.assertIn("user-steps: old home on a handover system", self.log_lines())

    def test_old_home_not_listed_after_96_wrote_dconf(self) -> None:
        # A network account of a computer without a graphics driver: caramos-ota's 96 hook turned the animations off just
        # before. The folder that Cinnamon made on the old system still tells its age; that of a new account does not.
        for number in (3, 4, 5):
            self.add_step(number)
        self.handover_done()
        self.write_accounts(baseline={"cinnamon": 4})
        self.home_file(".config/dconf/user", when=time.time())
        spices = self.home / ".config/cinnamon/spices"
        spices.mkdir(parents=True)
        self.login()
        self.assertEqual([], self.ran())
        self.stamp_path.unlink()
        os.utime(spices, (MARKER_TIME - 86400, MARKER_TIME - 86400))
        self.login()
        self.assertEqual(["0005-all-fix.py"], self.ran())
        self.assertIn("user-steps: old home on a handover system", self.log_lines())

    def test_old_home_not_listed_when_the_handover_was_cut(self) -> None:
        # accounts.json is written and the done marker is not: a network account with state from before the file is not
        # taken for a new one, whose stamp nothing looks at again. An account made in between is new.
        for number in (3, 4, 5):
            self.add_step(number)
        self.write_accounts(baseline={"cinnamon": 4})
        os.utime(self.root / "var/lib/caramos/accounts.json", (MARKER_TIME, MARKER_TIME))
        self.home_file(".config/dconf/user", when=MARKER_TIME - 86400)
        self.login()
        self.assertEqual(["0005-all-fix.py"], self.ran())
        self.assertIn("user-steps: old home on a handover system", self.log_lines())
        self.stamp_path.unlink()
        self.home_file(".config/dconf/user", when=MARKER_TIME + 60)
        self.login()
        self.assertEqual(["0005-all-fix.py"], self.ran())
        self.assertEqual(f"cinnamon 5\naccounts {ID}\n", self.stamp())

    def test_old_login_actions_count_too(self) -> None:
        self.add_step(1)
        self.handover_done()
        self.write_accounts(baseline={"cinnamon": 0})
        self.home_file(".local/state/caramos/login-actions.json", when=MARKER_TIME - 86400)
        self.login()
        self.assertEqual(["0001-all-fix.py"], self.ran())

    def test_old_home_on_a_seeded_system(self) -> None:
        self.add_step(1)
        self.add_step(2)
        self.seeded("2027-01-10T08:00:00+07:00")
        self.home_file(".config/dconf/user", when=OLD_TIME)
        self.login()
        self.assertEqual(["0001-all-fix.py", "0002-all-fix.py"], self.ran())
        self.assertEqual("cinnamon 2\nxfce 0\n", self.stamp())
        self.assertIn("user-steps: old home, no accounts.json", self.log_lines())

    def test_new_home_on_a_seeded_system(self) -> None:
        self.add_step(1)
        self.seeded("2000-01-10T08:00:00+07:00")
        self.home_file(".config/dconf/user", when=time.time())
        self.login()
        self.assertEqual([], self.ran())
        self.assertEqual("cinnamon 1\n", self.stamp())

    def test_waits_before_the_handover_is_done(self) -> None:
        self.add_step(1)
        self.home_file(".config/dconf/user", when=OLD_TIME)
        self.login()
        self.assertEqual([], self.ran())
        self.assertIsNone(self.stamp())
        self.assertIn("user-steps: waiting: the handover is not finished", self.log_lines())

    def test_broken_accounts_file_waits(self) -> None:
        self.add_step(1)
        self.add_step(2)
        path = self.root / "var/lib/caramos/accounts.json"
        for broken in (b'{"schema": 1, "id": "', b'{"schema": 1, "id": "a b", "system": "handover"}',
                       b'{"schema": 1, "id": "x1", "system": "handover", "accounts": {"me": {}}}', b"\xff", b""):
            with self.subTest(broken=broken):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(broken)
                (self.home / ".local/state/caramos/user-steps.log").unlink(missing_ok=True)
                self.login()
                self.assertEqual([], self.ran())
                self.assertIsNone(self.stamp())
                waiting = [line for line in self.log_lines() if line.startswith("user-steps: waiting")]
                self.assertEqual(1, len(waiting), self.log_lines())
                self.assertIn("accounts.json is broken", waiting[0])
        # With a stamp there, the account runs from it; the accounts line stays as it was.
        self.write_stamp(f"cinnamon 1\naccounts {OTHER_ID}\n")
        self.login()
        self.assertEqual(["0002-all-fix.py"], self.ran())
        self.assertEqual(f"cinnamon 2\naccounts {OTHER_ID}\n", self.stamp())

    def test_unreadable_accounts_file_waits(self) -> None:
        self.add_step(1)
        self.write_accounts()
        (self.root / "var/lib/caramos/accounts.json").chmod(0)
        if os.access(self.root / "var/lib/caramos/accounts.json", os.R_OK):
            self.skipTest("running as a user who reads anything")
        self.login()
        self.assertIsNone(self.stamp())

    def test_old_stamp_of_a_converted_account(self) -> None:
        self.add_step(1)
        self.write_accounts(system="converted", listed={str(UID): {"user": USER, "mode": "converted"}})
        convert = self.fake_convert()
        for stamp, converts in ((None, True), ("cinnamon 7\n", True), (f"cinnamon 7\naccounts {OTHER_ID}\n", True),
                                (f"cinnamon 0\naccounts {ID}\n", False)):
            with self.subTest(stamp=stamp):
                convert.calls.clear()
                if stamp is None:
                    self.stamp_path.unlink(missing_ok=True)
                else:
                    self.write_stamp(stamp)
                self.login()
                self.assertEqual(converts, bool(convert.calls))
                if converts:
                    # An id that the stamp has stays in it.
                    earlier = f"accounts {OTHER_ID}\n" if OTHER_ID in (stamp or "") else ""
                    self.assertEqual(f"cinnamon 1\nxfce 1\n{earlier}accounts {ID}\n", self.stamp())
                else:
                    self.assertEqual(f"cinnamon 1\naccounts {ID}\n", self.stamp())

    def test_failed_conversion_is_not_stamped(self) -> None:
        self.write_accounts(system="converted", listed={str(UID): {"user": USER, "mode": "converted"}})
        self.fake_convert(fail=True)
        self.login()
        self.assertEqual(f"convert {ID} 1\n", self.stamp())

    def test_converted_once_with_a_wrong_clock(self) -> None:
        # Review Focus 4: the clock says 1970, every file of the home is from 1970, accounts.json and the seeding
        # record are "in the future". The first login converts, later ones never again; a setting made in between
        # stays.
        for listed in (True, False):
            with self.subTest(listed=listed):
                self.stamp_path.unlink(missing_ok=True)
                self.add_step(1)
                self.seeded("2027-01-10T08:00:00+07:00")
                self.write_accounts(system="converted", recorded_at="2027-01-10T08:00:00+07:00",
                                    listed={str(UID): {"user": USER, "mode": "converted"}} if listed else {})
                self.home_file(".config/dconf/user", when=OLD_TIME)
                self.home_file(".local/state/caramos/login-actions.json", when=OLD_TIME)
                self.dconf_values(user={"/org/test/key": "'mint'"})
                convert = self.fake_convert()
                self.login()
                self.assertEqual(1, len(convert.calls))
                self.assertEqual({}, self.user_dconf())
                for path in self.home.rglob("*"):
                    os.utime(path, (OLD_TIME, OLD_TIME), follow_symlinks=False)
                self.dconf_values(user={"/org/test/key": "'mine'"})
                self.login()
                self.login()
                self.assertEqual(1, len(convert.calls))
                self.assertEqual({"/org/test/key": "'mine'"}, self.user_dconf())

    def test_old_home_on_a_converted_system_converted_once(self) -> None:
        # Rule 5 on a converted system: once the stamp holds this id, the conversion is done. A desktop without a
        # line of its own runs from the baseline and is not converted a second time.
        self.add_step(1, "xfce")
        self.handover_done()
        self.write_accounts(system="converted", baseline={"cinnamon": 0, "xfce": 0})
        self.home_file(".config/dconf/user", when=MARKER_TIME - 86400)
        convert = self.fake_convert()
        self.write_stamp(f"cinnamon 0\naccounts {ID}\n")
        self.login("xfce")
        self.assertEqual([], convert.calls)
        self.assertEqual(["0001-xfce-fix.py"], self.ran())

    def test_old_home_stamps_the_other_desktop_at_its_baseline(self) -> None:
        # Both desktops on one machine: an unlisted old home runs its Cinnamon steps, which rewrite dconf/user. Its
        # first Xfce login still runs the Xfce steps from the baseline, not as a new account.
        self.add_step(5, "cinnamon")
        self.add_step(6, "xfce")
        self.handover_done()
        self.write_accounts(baseline={"cinnamon": 4, "xfce": 3})
        self.home_file(".config/dconf/user", when=MARKER_TIME - 86400)
        self.login("cinnamon")
        self.assertEqual(f"cinnamon 5\nxfce 3\naccounts {ID}\n", self.stamp())
        self.home_file(".config/dconf/user", when=time.time())
        self.login("xfce")
        self.assertEqual(["0005-cinnamon-fix.py", "0006-xfce-fix.py"], self.ran())
        # A listed account too; and a line the stamp already has stays as it is.
        self.write_stamp("cinnamon 5\n")
        self.write_accounts(baseline={"cinnamon": 4, "xfce": 3},
                            listed={str(UID): {"user": USER, "mode": "handover"}})
        self.stamp_path.unlink()
        self.login("xfce")
        self.assertEqual(f"cinnamon 4\nxfce 6\naccounts {ID}\n", self.stamp())
        self.write_stamp("cinnamon 5\n")
        self.login("xfce")
        self.assertEqual(f"cinnamon 5\nxfce 6\naccounts {ID}\n", self.stamp())

    def test_old_state_in_the_xdg_folders(self) -> None:
        # dconf keeps its user database under XDG_CONFIG_HOME, caramos-ota its queue under XDG_STATE_HOME: old state
        # there counts as old state.
        self.add_step(1)
        self.handover_done()
        self.write_accounts(baseline={"cinnamon": 0})
        cases = (("XDG_CONFIG_HOME", self.tmp / "xdg-config", "dconf/user"),
                 ("XDG_STATE_HOME", self.tmp / "xdg-state", "caramos/login-actions.json"))
        for variable, folder, relative in cases:
            with self.subTest(variable=variable):
                self.environ.pop("XDG_CONFIG_HOME", None)
                self.environ.pop("XDG_STATE_HOME", None)
                (self.home / "ran").unlink(missing_ok=True)
                self.environ[variable] = str(folder)
                path = folder / relative
                path.parent.mkdir(parents=True)
                path.write_text("x", encoding="utf-8")
                os.utime(path, (OLD_TIME, OLD_TIME))
                self.assertEqual(0, main(["cinnamon"], root=self.root, environ=self.environ))
                self.assertEqual(["0001-all-fix.py"], self.ran())

    def fake_convert(self, *, fail: bool = False) -> types.ModuleType:
        """In place of convert.py, a module that records its calls and resets one dconf key."""
        module = types.ModuleType("caramos_user_steps.convert")
        module.calls = []

        def convert(session: Session, accounts_id: str, *, root: Path, deadline: float) -> bool:
            module.calls.append(accounts_id)
            if fail:
                raise RuntimeError("cut")
            session.dconf_reset("/org/test/key")
            return True

        module.convert = convert
        # Put the real module back afterwards: popping it would make the next import load a second copy of convert.py,
        # and a test that patches the copy it imported first (test_user_steps_convert) would patch the wrong one.
        real = sys.modules.get(module.__name__)
        sys.modules[module.__name__] = module

        def restore() -> None:
            if real is None:
                sys.modules.pop(module.__name__, None)
            else:
                sys.modules[module.__name__] = real

        self.addCleanup(restore)
        return module

    def test_root_does_nothing(self) -> None:
        self.add_step(1)
        self.write_accounts()
        from unittest import mock

        with mock.patch("os.getuid", return_value=0):
            self.assertEqual(0, main(["cinnamon"], root=self.root, environ=self.environ))
        self.assertFalse((self.home / ".local").exists())

    def test_wrong_arguments(self) -> None:
        for argv in ([], ["gnome"], ["cinnamon", "xfce"]):
            with self.subTest(argv=argv):
                from unittest import mock

                with mock.patch("sys.stderr") as stderr:
                    self.assertEqual(2, main(argv, root=self.root, environ=self.environ))
                self.assertTrue(stderr.write.called)
        self.assertFalse((self.home / ".local").exists())

    def test_any_error_ends_in_exit_0(self) -> None:
        from unittest import mock

        with mock.patch("caramos_user_steps.main._Run.go", side_effect=RuntimeError("anything")):
            self.assertEqual(0, main(["cinnamon"], root=self.root, environ=self.environ))

    def test_no_home_of_its_own(self) -> None:
        self.add_step(1)
        self.write_accounts()
        for home in ("/", "/nonexistent-caramos-home", ""):
            with self.subTest(home=home):
                self.environ["HOME"] = home
                if home == "":
                    from unittest import mock

                    with mock.patch("pwd.getpwuid", side_effect=KeyError(UID)):
                        self.assertEqual(0, main(["cinnamon"], root=self.root, environ=self.environ))
                else:
                    self.assertEqual(0, main(["cinnamon"], root=self.root, environ=self.environ))
        self.assertFalse(Path("/nonexistent-caramos-home").exists())

    def test_log_is_private_and_short(self) -> None:
        self.add_step(1)
        self.write_accounts()
        log = self.home / ".local/state/caramos/user-steps.log"
        log.parent.mkdir(parents=True)
        log.write_text("".join(f"old line {n}\n" for n in range(500)), encoding="utf-8")
        log.chmod(0o644)
        self.login()
        self.assertEqual(0o600, log.stat().st_mode & 0o777)
        self.assertLessEqual(len(self.log_lines()), 200)
        self.assertEqual("user-steps: finished", self.log_lines()[-1][:20])
        if len(USER) >= 4:
            self.assertNotIn(USER, log.read_text(encoding="utf-8"))

    def test_log_made_private(self) -> None:
        self.write_accounts()
        log = self.home / ".local/state/caramos/user-steps.log"
        log.parent.mkdir(parents=True)
        log.write_text("an older line\n", encoding="utf-8")
        log.chmod(0o644)
        self.login()
        self.assertEqual(0o600, log.stat().st_mode & 0o777)
        self.assertEqual("an older line", self.log_lines()[0])

    def test_log_never_follows_a_link(self) -> None:
        self.write_accounts()
        target = self.home_file("elsewhere", "kept\n")
        log = self.home / ".local/state/caramos/user-steps.log"
        log.parent.mkdir(parents=True)
        log.symlink_to(target)
        self.assertEqual(0, main(["cinnamon"], root=self.root, environ=self.environ))
        self.assertEqual("kept\n", target.read_text(encoding="utf-8"))
        self.assertTrue(log.is_symlink())

    def test_fifo_folder_or_device_never_blocks(self) -> None:
        # Something else than a regular file in place of the stamp, the log or a channel file: the run neither waits
        # on it nor reads it, and the login goes on at once.
        self.add_step(1, body="""
            def run(session):
                session.follow_xfconf("xfce4-panel", "/size")
                (session.home / "ran").write_text("0001\\n")
            """)
        self.write_accounts()
        state = self.home / ".local/state/caramos"
        channel = self.home / ".config/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"
        channel.parent.mkdir(parents=True)
        for case in ("stamp fifo", "log fifo", "log folder", "channel fifo", "channel device"):
            with self.subTest(case=case):
                shutil.rmtree(state, ignore_errors=True)
                state.mkdir(parents=True)
                if channel.is_dir() and not channel.is_symlink():
                    channel.rmdir()
                channel.unlink(missing_ok=True)
                (self.home / "ran").unlink(missing_ok=True)
                what, kind = case.split()
                path = {"stamp": self.stamp_path, "log": state / "user-steps.log", "channel": channel}[what]
                if what != "stamp":
                    self.write_stamp("cinnamon 0\n")
                if kind == "fifo":
                    os.mkfifo(path)
                elif kind == "folder":
                    path.mkdir()
                else:
                    path.symlink_to("/dev/zero")
                self.login_in_child(timeout=30)
                if what == "stamp":
                    self.assertEqual(f"cinnamon 1\naccounts {ID}\n", self.stamp())
                else:
                    self.assertEqual(["0001"], self.ran())

    def test_unexpected_error_is_logged(self) -> None:
        # The stamp cannot be replaced (a folder is in its place): the run stops with a log line, the login goes on.
        self.add_step(1)
        self.write_accounts()
        (self.stamp_path / "x").mkdir(parents=True)
        self.login()
        self.assertEqual([], self.ran())
        self.assertTrue(any(line.startswith("user-steps: stopped: ") for line in self.log_lines()), self.log_lines())

    def test_state_folder_made_private(self) -> None:
        self.write_accounts()
        self.login()
        self.assertEqual(0, (self.home / ".local/state/caramos").stat().st_mode & 0o077)
        self.assertEqual(0, self.stamp_path.stat().st_mode & 0o077)

    def test_xdg_state_home(self) -> None:
        self.add_step(1)
        self.write_accounts()
        state = self.tmp / "state"
        self.environ["XDG_STATE_HOME"] = str(state)
        self.assertEqual(0, main(["cinnamon"], root=self.root, environ=self.environ))
        self.assertEqual(f"cinnamon 1\naccounts {ID}\n", (state / "caramos/user-steps").read_text(encoding="utf-8"))
        self.environ["XDG_STATE_HOME"] = "relative/state"
        self.login()
        self.assertEqual(f"cinnamon 1\naccounts {ID}\n", self.stamp())


class StepTests(RunnerCase):
    def test_runs_only_newer_steps_in_order(self) -> None:
        for number in (12, 3, 10, 9, 11):
            self.add_step(number)
        self.write_accounts()
        self.write_stamp("cinnamon 9\n")
        self.login()
        self.assertEqual(["0010-all-fix.py", "0011-all-fix.py", "0012-all-fix.py"], self.ran())
        self.assertEqual(f"cinnamon 12\naccounts {ID}\n", self.stamp())
        self.login()
        self.assertEqual(3, len(self.ran()))

    def test_other_desktop_steps_not_run(self) -> None:
        self.add_step(1, "cinnamon")
        self.add_step(2, "xfce")
        self.add_step(3, "all")
        self.write_accounts()
        self.write_stamp("cinnamon 0\nxfce 0\n")
        self.login("cinnamon")
        self.assertEqual(["0001-cinnamon-fix.py", "0003-all-fix.py"], self.ran())
        self.assertEqual(f"cinnamon 3\nxfce 0\naccounts {ID}\n", self.stamp())
        self.login("xfce")
        self.assertEqual(["0001-cinnamon-fix.py", "0003-all-fix.py", "0002-xfce-fix.py", "0003-all-fix.py"],
                         self.ran())
        self.assertEqual(f"cinnamon 3\nxfce 3\naccounts {ID}\n", self.stamp())

    def test_failed_step_tried_three_times(self) -> None:
        self.add_step(1, body="def run(session):\n    raise RuntimeError('not now')\n")
        self.add_step(2)
        self.write_accounts()
        self.write_stamp("cinnamon 0\n")
        for attempt in (1, 2, 3):
            self.login()
            self.assertEqual(f"cinnamon 0 1 {attempt}\naccounts {ID}\n", self.stamp())
            self.assertEqual([], self.ran())
            self.assertIn(f"user-steps: 0001-all-fix.py failed (try {attempt} of 3): RuntimeError: not now",
                          self.log_lines())
        self.login()
        self.assertIn("user-steps: gave up 0001-all-fix.py after 3 tries", self.log_lines())
        self.assertEqual(["0002-all-fix.py"], self.ran())
        self.assertEqual(f"cinnamon 2\naccounts {ID}\n", self.stamp())

    def test_a_step_that_succeeds_on_its_second_try(self) -> None:
        self.add_step(1, body="""
            import os
            def run(session):
                flag = session.home / "flag"
                if not flag.exists():
                    flag.write_text("")
                    raise RuntimeError("first")
                (session.home / "ran").write_text("0001\\n")
            """)
        self.write_accounts()
        self.write_stamp("cinnamon 0\n")
        self.login()
        self.login()
        self.assertEqual(["0001"], self.ran())
        self.assertEqual(f"cinnamon 1\naccounts {ID}\n", self.stamp())

    def test_step_that_exits_or_prints(self) -> None:
        # sys.exit() in a step is a failure of that step, and a step's output goes nowhere.
        self.add_step(1, body="import sys\ndef run(session):\n    print('x' * 100000)\n    sys.exit(3)\n")
        self.write_accounts()
        self.write_stamp("cinnamon 0\n")
        self.login()
        self.assertEqual(f"cinnamon 0 1 1\naccounts {ID}\n", self.stamp())

    def test_hanging_step_given_up(self) -> None:
        # Review Focus 3: the step hangs; the snippet's time limit kills the runner in it, at three logins in a row.
        # The fourth login gives it up and runs the next one.
        self.add_step(1, body="""
            import time
            def run(session):
                (session.home / "started").write_text("")
                time.sleep(600)
            """)
        self.add_step(2)
        self.write_accounts()
        self.write_stamp("cinnamon 0\n")
        code = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
                "from caramos_user_steps.main import main; import json; "
                "sys.exit(main(['cinnamon'], root=Path(sys.argv[2]), environ=json.loads(sys.argv[3])))")
        for attempt in (1, 2, 3):
            started = self.home / "started"
            started.unlink(missing_ok=True)
            process = subprocess.Popen([sys.executable, "-IB", "-c", code, str(LIBRARY), str(self.root),
                                        json.dumps(self.environ)])
            try:
                deadline = time.monotonic() + 120
                while not started.exists() and time.monotonic() < deadline and process.poll() is None:
                    time.sleep(0.05)
                self.assertTrue(started.exists(), "the step never started")
            finally:
                process.kill()
                process.wait()
            self.assertEqual(f"cinnamon 0 1 {attempt}\naccounts {ID}\n", self.stamp())
        self.login_in_child(timeout=60)
        self.assertEqual(["0002-all-fix.py"], self.ran())
        self.assertIn("user-steps: gave up 0001-all-fix.py after 3 tries", self.log_lines())
        self.assertEqual(f"cinnamon 2\naccounts {ID}\n", self.stamp())

    def test_full_disk_never_fails_the_login(self) -> None:
        self.add_step(1)
        self.write_accounts()
        state = self.home / ".local/state/caramos"
        for case in ("state folder", "home"):
            with self.subTest(case=case):
                if case == "state folder":
                    self.write_stamp("cinnamon 0\n")
                    state.chmod(0o500)
                else:
                    state.chmod(0o755)
                    shutil.rmtree(self.home / ".local")
                    self.home.chmod(0o500)
                if os.access(state if case == "state folder" else self.home, os.W_OK):
                    self.skipTest("running as a user who writes anywhere")
                self.assertEqual(0, main(["cinnamon"], root=self.root, environ=self.environ))
                # A step whose try cannot be recorded does not start: it could never be given up.
                self.assertEqual([], self.ran())
        self.home.chmod(0o755)

    def test_no_step_starts_late(self) -> None:
        # The snippet stops the runner at 60 s: after START_STEPS_UNTIL no new step starts, and a step that did not
        # start keeps its count of tries. The next login carries on.
        from unittest import mock

        self.add_step(1, body="""
            import time
            def run(session):
                time.sleep(3.5)
                (session.home / "ran").write_text("0001\\n")
            """)
        self.add_step(2)
        self.write_accounts()
        self.write_stamp("cinnamon 0\n")
        with mock.patch("caramos_user_steps.main.START_STEPS_UNTIL", 3.0):
            self.login()
        self.assertEqual(["0001"], self.ran())
        self.assertEqual(f"cinnamon 1\naccounts {ID}\n", self.stamp())
        self.assertIn("user-steps: no time left for 0002-all-fix.py, it runs at the next login", self.log_lines())
        self.write_stamp(f"cinnamon 1 2 2\naccounts {ID}\n")
        with mock.patch("caramos_user_steps.main.START_STEPS_UNTIL", 0):
            self.login()
        self.assertEqual(f"cinnamon 1 2 2\naccounts {ID}\n", self.stamp())
        self.login()
        self.assertEqual(["0001", "0002-all-fix.py"], self.ran())
        self.assertEqual(f"cinnamon 2\naccounts {ID}\n", self.stamp())

    def test_stamp_above_latest(self) -> None:
        # An older package than the one that stamped the account: nothing runs, the stamp stays.
        self.add_step(1)
        self.write_accounts()
        self.write_stamp(f"cinnamon 9\naccounts {ID}\n")
        before = self.stamp_path.stat()
        self.login()
        self.assertEqual([], self.ran())
        self.assertEqual(f"cinnamon 9\naccounts {ID}\n", self.stamp())
        self.assertEqual(before.st_ino, self.stamp_path.stat().st_ino)

    def test_second_login_waits_for_the_lock(self) -> None:
        import fcntl
        import threading
        from unittest import mock

        self.add_step(1)
        self.write_accounts()
        self.write_stamp("cinnamon 0\n")
        descriptor = os.open(self.stamp_path.parent / "user-steps.lock", os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, descriptor)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        with mock.patch("caramos_user_steps.main.LOCK_WAIT", 0.3):
            self.login()
        self.assertEqual([], self.ran())
        self.assertIn("user-steps: another login of this account is running the steps", self.log_lines())
        # Held for a second: the login waits for it, then runs the step.
        release = threading.Timer(1.0, fcntl.flock, (descriptor, fcntl.LOCK_UN))
        release.start()
        self.addCleanup(release.cancel)
        self.login()
        self.assertEqual(["0001-all-fix.py"], self.ran())

    def test_unique_numbers(self) -> None:
        numbers: dict[int, str] = {}
        for folder in sorted(PACKAGE_DIR.glob("payload/*/usr/share/caramos/user-steps")):
            for path in sorted(folder.iterdir()):
                if path.name == "user-only.dconf-profile":
                    continue
                with self.subTest(step=path.name):
                    self.assertRegex(path.name, STEP_RE, "a step is <NNNN>-<all|cinnamon|xfce>-<name>.py")
                    self.assertRegex(path.name, r"^[0-9]{4}-(all|cinnamon|xfce)-[a-z0-9][a-z0-9-]*\.py$")
                    self.assertIn("caramos-settings-common", str(path), "every step ships in caramos-settings-common")
                    number = int(path.name[:4])
                    self.assertNotIn(number, numbers, f"{path.name} and {numbers.get(number)}")
                    numbers[number] = path.name

    def test_every_step_names_its_migration_or_none(self) -> None:
        # The handover of a 1.x computer (caramos_ota_update/accounts_file.py) reads this line to see which steps the
        # accounts there do not need. A step without it, or with a name that no migration has, would run again in all
        # of them, and so would every step after it.
        migrations = PACKAGE_DIR.parent / "caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/migrations"
        steps = [path for path in sorted(STEPS_FOLDER.iterdir()) if path.suffix == ".py"]
        self.assertTrue(steps)
        for path in steps:
            with self.subTest(step=path.name):
                head = path.read_text(encoding="utf-8").splitlines()[:20]
                named = [line.removeprefix("# migration: ") for line in head if line.startswith("# migration:")]
                self.assertEqual(1, len(named),
                                 "one of the first 20 lines is `# migration: <id>` or `# migration: none`")
                if named == ["none"]:
                    continue
                self.assertRegex(named[0], r"^[a-z0-9_]+$")
                manifest = migrations / named[0] / "manifest.json"
                self.assertTrue(manifest.is_file(), f"no migration {named[0]}")
                # A migration for the other desktop is recorded as done without running. A computer with both desktops
                # counts as Cinnamon: its Xfce accounts would never get the step.
                self.assertFalse(json.loads(manifest.read_text(encoding="utf-8")).get("desktops"),
                                 f"{named[0]} is for one desktop only: the step says `# migration: none`")

    def test_no_step_touches_looks(self) -> None:
        # CaramOS Looks (plan 4b, H17): the switch of its extension and the look that a person or the administrator
        # chose are nobody's old default, although old-defaults.json has a value for the first. A step that "corrects"
        # it would switch Looks off.
        listed = json.loads((PACKAGE_DIR / "data/old-defaults.json").read_text(encoding="utf-8"))["dconf"]
        self.assertIn("/org/cinnamon/enabled-extensions", listed)
        files = [path for path in sorted(STEPS_FOLDER.rglob("*")) if path.is_file()]
        self.assertTrue(files)
        for path in files:
            text = path.read_text(encoding="utf-8")
            for word in ("enabled-extensions", ".config/caramos/look", "/etc/caramos/look"):
                with self.subTest(file=path.name, word=word):
                    self.assertNotIn(word, text)

    def test_find_steps_and_latest(self) -> None:
        self.add_step(9, "all")
        self.add_step(10, "xfce")
        self.add_step(8, "cinnamon")
        (self.steps / "0011-gnome-x.py").write_text("", encoding="utf-8")
        (self.steps / "0012-all-x.txt").write_text("", encoding="utf-8")
        (self.steps / "0013-all-dir.py").mkdir()
        self.assertEqual([8, 9], [step.number for step in find_steps(self.steps, "cinnamon")])
        self.assertEqual(10, latest(self.steps, "xfce"))
        self.assertEqual(0, latest(self.tmp / "none", "xfce"))

    def test_two_logins_at_once(self) -> None:
        # Two sessions of the account start together: the second waits for the first's run, then has nothing to do.
        self.add_step(1, body="""
            import time
            def run(session):
                (session.home / "started").write_text("")
                time.sleep(2)
                with open(session.home / "ran", "a") as stream:
                    stream.write("0001\\n")
            """)
        self.write_accounts()
        self.write_stamp("cinnamon 0\n")
        code = ("import sys, json; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
                "from caramos_user_steps.main import main; "
                "sys.exit(main(['cinnamon'], root=Path(sys.argv[2]), environ=json.loads(sys.argv[3])))")
        first = subprocess.Popen([sys.executable, "-IB", "-c", code, str(LIBRARY), str(self.root),
                                  json.dumps(self.environ)])
        deadline = time.monotonic() + 120
        while not (self.home / "started").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.login()
        self.assertEqual(0, first.wait(timeout=120))
        self.assertEqual(["0001"], self.ran())
        self.assertEqual(f"cinnamon 1\naccounts {ID}\n", self.stamp())


class ValueTests(RunnerCase):
    def setUp(self) -> None:
        super().setUp()
        self.old_defaults({
            "dconf": {"/org/cinnamon/panels-height": ["['1:40']", "['1:48']"], "/org/test/key": ["'old'"]},
            "xfconf": {"xfce4-panel": {"/panels/panel-1/size": [["int", "40"]]}},
            "files": {".config/fcitx5/profile": [hashlib.sha256(b"caramos profile\n").hexdigest()]},
        })

    def test_follow_resets_an_old_default(self) -> None:
        self.dconf_values(user={"/org/cinnamon/panels-height": "['1:48']"},
                          system={"/org/cinnamon/panels-height": "['1:56']"})
        self.assertTrue(self.session().follow_dconf("/org/cinnamon/panels-height"))
        self.assertEqual({}, self.user_dconf())
        self.assertIn(["dconf", "reset", "/org/cinnamon/panels-height", "profile="], self.fake_calls())

    def test_follow_keeps_a_users_value(self) -> None:
        self.dconf_values(user={"/org/cinnamon/panels-height": "['1:30']"},
                          system={"/org/cinnamon/panels-height": "['1:48']"})
        self.assertFalse(self.session().follow_dconf("/org/cinnamon/panels-height"))
        self.assertEqual({"/org/cinnamon/panels-height": "['1:30']"}, self.user_dconf())
        # Only the system database has the value: the account has none of its own, nothing to reset.
        self.dconf_values(system={"/org/cinnamon/panels-height": "['1:48']"})
        self.assertFalse(self.session().follow_dconf("/org/cinnamon/panels-height"))
        self.assertNotIn("reset", [call[1] for call in self.fake_calls()])
        # A read goes through the profile with only the user database.
        self.assertTrue(all(call[-1] == "profile=user-only.dconf-profile"
                            for call in self.fake_calls() if call[1] == "read"))

    def test_follow_keeps_a_looks_pick(self) -> None:
        self.dconf_values(user={"/org/cinnamon/panels-height": "['1:48']"})
        self.home_file(".config/caramos/look/active.json", "{}")
        self.assertFalse(self.session().follow_dconf("/org/cinnamon/panels-height"))
        self.assertEqual([], [call for call in self.fake_calls() if call[1] in ("write", "reset")])
        self.assertEqual({"/org/cinnamon/panels-height": "['1:48']"}, self.user_dconf())
        self.assertTrue(self.session().follow_dconf("/org/cinnamon/panels-height", look=False))
        self.assertEqual({}, self.user_dconf())

    def test_a_shortcut_is_never_reset(self) -> None:
        """Xfce runs only what stands under `custom`."""
        for path in ("/commands/custom/Print", "/xfwm4/custom/<Super>d"):
            with self.assertRaises(ValueError):
                self.session().follow_xfconf("xfce4-keyboard-shortcuts", path)

    def test_follow_xfconf(self) -> None:
        session = self.session()
        channel = self.home_file(".config/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml", textwrap.dedent("""\
            <?xml version="1.0" encoding="UTF-8"?>
            <channel name="xfce4-panel" version="1.0">
              <property name="panels" type="array">
                <value type="int" value="1"/>
                <property name="panel-1" type="empty">
                  <property name="size" type="int" value="40"/>
                  <property name="length" type="uint" value="100"/>
                </property>
              </property>
            </channel>
            """))
        self.assertEqual(["int", "40"], session.xfconf_read("xfce4-panel", "/panels/panel-1/size"))
        self.assertEqual(["array", [["int", "1"]]], session.xfconf_read("xfce4-panel", "/panels"))
        self.assertIsNone(session.xfconf_read("xfce4-panel", "/panels/panel-1/nothing"))
        self.assertFalse(session.follow_xfconf("xfce4-panel", "/panels/panel-1/length"))
        self.assertTrue(session.follow_xfconf("xfce4-panel", "/panels/panel-1/size"))
        self.assertIn(["xfconf-query", "-c", "xfce4-panel", "-p", "/panels/panel-1/size", "-r"], self.fake_calls())
        self.assertIsNone(session.xfconf_read("xfce4-panel", "/panels/panel-1/size"))
        self.assertNotIn('name="size"', channel.read_text(encoding="utf-8"))
        session.xfconf_write("xfce4-panel", "/panels/panel-1/size", "int", 30)
        self.assertEqual(["int", "30"], session.xfconf_read("xfce4-panel", "/panels/panel-1/size"))
        self.assertFalse(session.follow_xfconf("xfce4-panel", "/panels/panel-1/size"))

    def test_follow_file(self) -> None:
        source = self.tmp / "new-profile"
        source.write_text("new profile\n", encoding="utf-8")
        profile = self.home_file(".config/fcitx5/profile", "caramos profile\n")
        profile.chmod(0o640)
        self.assertTrue(self.session().follow_file(".config/fcitx5/profile", source))
        self.assertEqual("new profile\n", profile.read_text(encoding="utf-8"))
        self.assertEqual(0o640, profile.stat().st_mode & 0o777)
        self.assertEqual([".config/fcitx5/profile"], [str(p.relative_to(self.home)) for p in self.home.rglob("*")
                                                       if p.is_file()])
        profile.write_text("caramos profile\n", encoding="utf-8")
        self.assertTrue(self.session().follow_file(".config/fcitx5/profile", None))
        self.assertFalse(profile.exists())
        # One changed byte: the person's own file.
        profile.write_text("caramos profilE\n", encoding="utf-8")
        self.assertFalse(self.session().follow_file(".config/fcitx5/profile", source))
        self.assertEqual("caramos profilE\n", profile.read_text(encoding="utf-8"))
        # A link, even to a listed content, stays a link, and its target stays.
        profile.unlink()
        target = self.home_file("elsewhere", "caramos profile\n")
        profile.symlink_to(target)
        self.assertFalse(self.session().follow_file(".config/fcitx5/profile", source))
        self.assertFalse(self.session().follow_file(".config/fcitx5/profile", None))
        self.assertTrue(profile.is_symlink())
        self.assertEqual("caramos profile\n", target.read_text(encoding="utf-8"))
        # A missing file, a Looks account, a path out of the home.
        profile.unlink()
        self.assertFalse(self.session().follow_file(".config/fcitx5/profile", source))
        self.home_file(".config/fcitx5/profile", "caramos profile\n")
        self.home_file(".config/caramos/look/active.json", "{}")
        self.assertFalse(self.session().follow_file(".config/fcitx5/profile", source))
        self.assertTrue(self.session().follow_file(".config/fcitx5/profile", source, look=False))
        with self.assertRaises(ValueError):
            self.session().follow_file("../x", None)

    def test_follow_file_behind_a_linked_folder(self) -> None:
        # ~/.config is a link into a dotfiles folder: the file there is not the home's to change; a log line says so.
        source = self.tmp / "new-profile"
        source.write_text("new profile\n", encoding="utf-8")
        dotfiles = self.tmp / "dotfiles/config"
        (dotfiles / "fcitx5").mkdir(parents=True)
        (dotfiles / "fcitx5/profile").write_text("caramos profile\n", encoding="utf-8")
        (self.home / ".config").symlink_to(dotfiles)
        log: list[str] = []
        self.assertFalse(self.session(log).follow_file(".config/fcitx5/profile", source))
        self.assertFalse(self.session(log).follow_file(".config/fcitx5/profile", None))
        self.assertEqual("caramos profile\n", (dotfiles / "fcitx5/profile").read_text(encoding="utf-8"))
        self.assertEqual(["follow: ~/.config/fcitx5/profile is behind a linked folder, left as it is"] * 2, log)
        # A home reached through a link of its own is still the home.
        (self.home / ".config").unlink()
        profile = self.home_file(".config/fcitx5/profile", "caramos profile\n")
        linked_home = self.tmp / "home-link"
        linked_home.symlink_to(self.home)
        session = Session(desktop="cinnamon", home=linked_home, user=USER, uid=UID, environ=self.environ,
                          log=log.append, old_defaults=self.session().old_defaults, root=self.root)
        self.assertTrue(session.follow_file(".config/fcitx5/profile", source))
        self.assertEqual("new profile\n", profile.read_text(encoding="utf-8"))

    def test_refused_reset_is_not_a_change(self) -> None:
        # A locked dconf key or a kiosk xfconf property cannot be reset: "not changed", a log line, and the step
        # goes on with its other values.
        self.add_step(1, body="""
            def run(session):
                results = [session.follow_dconf("/org/cinnamon/panels-height"), session.follow_dconf("/org/test/key"),
                           session.follow_xfconf("xfce4-panel", "/panels/panel-1/size")]
                (session.home / "results").write_text(repr(results))
            """)
        self.write_accounts()
        self.write_stamp("cinnamon 0\n")
        self.dconf_values(user={"/org/cinnamon/panels-height": "['1:48']", "/org/test/key": "'old'"})
        self.home_file(".config/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml", textwrap.dedent("""\
            <?xml version="1.0" encoding="UTF-8"?>
            <channel name="xfce4-panel" version="1.0">
              <property name="panels" type="empty">
                <property name="panel-1" type="empty">
                  <property name="size" type="int" value="40"/>
                </property>
              </property>
            </channel>
            """))
        self.environ["FAKE_LOCKED"] = "/org/cinnamon/panels-height,/panels/panel-1/size"
        self.login()
        self.assertEqual("[False, True, False]", (self.home / "results").read_text(encoding="utf-8"))
        self.assertEqual({"/org/cinnamon/panels-height": "['1:48']"}, self.user_dconf())
        self.assertIn("follow: dconf refused to reset /org/cinnamon/panels-height, left as it is", self.log_lines())
        self.assertIn("follow: xfconf refused to reset xfce4-panel /panels/panel-1/size, left as it is",
                      self.log_lines())
        self.assertEqual(f"cinnamon 1\naccounts {ID}\n", self.stamp())

    def test_leftover_temporary_files_removed(self) -> None:
        # A run killed between writing a temporary file and renaming it left that file behind; the next write of the
        # same file removes it. Other files of the folder stay.
        source = self.tmp / "new-profile"
        source.write_text("new profile\n", encoding="utf-8")
        self.write_accounts()
        state = self.home / ".local/state/caramos"
        state.mkdir(parents=True)
        (state / ".user-steps.caramos-new-99999999").write_text("half", encoding="utf-8")
        profile = self.home_file(".config/fcitx5/profile", "caramos profile\n")
        (profile.parent / ".profile.caramos-new-99999999").write_text("half", encoding="utf-8")
        self.home_file(".config/fcitx5/.profile.caramos-new-mine", "the person's")
        self.login()
        self.assertEqual(["user-steps", "user-steps.lock", "user-steps.log"], sorted(p.name for p in state.iterdir()))
        self.assertTrue(self.session().follow_file(".config/fcitx5/profile", source))
        self.assertEqual([".profile.caramos-new-mine", "profile"], sorted(p.name for p in profile.parent.iterdir()))

    def test_wrong_clock_changes_no_choice(self) -> None:
        # Review Focus 4: an old home, a clock in 1970: the account runs every step, and still no value the person
        # chose changes.
        self.add_step(1, body="""
            def run(session):
                session.follow_dconf("/org/cinnamon/panels-height")
                session.follow_dconf("/org/test/key")
                session.follow_file(".config/fcitx5/profile", None)
            """)
        self.handover_done(when=time.time() + 10 * 365 * 86400)
        self.write_accounts(baseline={"cinnamon": 0})
        for path in (".config/dconf/user", ".local/state/caramos/login-actions.json"):
            self.home_file(path, when=OLD_TIME)
        profile = self.home_file(".config/fcitx5/profile", "my own profile\n", when=OLD_TIME)
        self.dconf_values(user={"/org/cinnamon/panels-height": "['1:30']", "/org/test/key": "'old'"})
        self.login()
        self.assertIn("user-steps: ran 0001-all-fix.py", self.log_lines())
        self.assertEqual({"/org/cinnamon/panels-height": "['1:30']"}, self.user_dconf())
        self.assertEqual("my own profile\n", profile.read_text(encoding="utf-8"))

    def test_missing_or_broken_old_defaults(self) -> None:
        path = self.root / "usr/share/caramos/adoption/old-defaults.json"
        for content in (None, "{", '{"schema": 2, "dconf": {"/a": ["1"]}}', '{"schema": 1, "dconf": []}'):
            with self.subTest(content=content):
                if content is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_text(content, encoding="utf-8")
                defaults = OldDefaults.load(path)
                self.assertFalse(defaults.has_dconf("/a", "1"))
                self.assertFalse(defaults.has_xfconf("c", "/p", ["int", "1"]))
                self.assertFalse(defaults.has_spice("u", "k", 1))
                self.assertFalse(defaults.has_ini("f", "", "k", "v"))
                self.assertFalse(defaults.has_file("f", "0" * 64))

    def test_old_defaults_lookups(self) -> None:
        path = self.tmp / "od.json"
        path.write_text(json.dumps({
            "schema": 1, "dconf": {"/a": ["1"]}, "xfconf": {"c": {"/p": [["array", [["int", "1"], ["int", "2"]]]]}},
            "spices": {"menu@x": {"size": ["48", "\"big\""], "flag": ["true"], "one": ["1"], "list": ["[1]"]}},
            "ini": {".config/w.rc": {"": {"k": ["v"]}}}, "files": {"f": ["a" * 64]}}), encoding="utf-8")
        defaults = OldDefaults.load(path)
        self.assertTrue(defaults.has_dconf("/a", "1"))
        self.assertTrue(defaults.has_xfconf("c", "/p", ["array", [["int", "1"], ["int", "2"]]]))
        self.assertFalse(defaults.has_xfconf("c", "/p", ["array", [["int", "1"]]]))
        self.assertTrue(defaults.has_spice("menu@x", "size", 48))
        self.assertTrue(defaults.has_spice("menu@x", "size", "big"))
        self.assertFalse(defaults.has_spice("menu@x", "size", "48"))
        self.assertFalse(defaults.has_spice("menu@x", "size", 48.0))
        self.assertTrue(defaults.has_spice("menu@x", "flag", True))
        self.assertFalse(defaults.has_spice("menu@x", "flag", 1))
        self.assertFalse(defaults.has_spice("menu@x", "one", True))
        self.assertTrue(defaults.has_spice("menu@x", "one", 1))
        self.assertFalse(defaults.has_spice("menu@x", "list", [True]))
        self.assertTrue(defaults.has_spice("menu@x", "list", [1]))
        self.assertTrue(defaults.has_ini(".config/w.rc", "", "k", "v"))
        self.assertFalse(defaults.has_ini(".config/w.rc", "s", "k", "v"))
        self.assertTrue(defaults.has_file("f", "a" * 64))

    def test_command_time_limit(self) -> None:
        session = self.session()
        with self.assertRaises(subprocess.TimeoutExpired):
            session.run(["sleep", "5"], timeout=0.2)
        self.assertEqual("", session.run(["cat"]).stdout)

    def test_real_dconf(self) -> None:
        # With dconf itself, in a D-Bus session of its own, a system database and a user value: dconf_read gives the
        # account's own value only, and follow_dconf resets only that, as the fakes assume.
        require_tools("dconf", "dbus-run-session")
        if not Path("/usr/libexec/dconf-service").exists():
            require_tools("dconf-service")
        keyfiles = self.tmp / "keyfiles"
        keyfiles.mkdir()
        (keyfiles / "00-test").write_text("[org/test]\nsys='system'\nboth='system'\nmine='system'\n",
                                          encoding="utf-8")
        subprocess.run(["dconf", "compile", str(self.tmp / "sysdb"), str(keyfiles)], check=True)
        profile = self.tmp / "profile"
        profile.write_text(f"user-db:user\nfile-db:{self.tmp / 'sysdb'}\n", encoding="utf-8")
        self.old_defaults({"dconf": {"/org/test/both": ["'old'"], "/org/test/mine": ["'other'"],
                                     "/org/test/sys": ["'system'"]}})
        helper = self.tmp / "helper.py"
        helper.write_text(textwrap.dedent("""\
            import json, os, subprocess, sys
            from pathlib import Path
            sys.path.insert(0, sys.argv[1])
            from caramos_user_steps.old_defaults import OldDefaults
            from caramos_user_steps.session import Session
            root = Path(sys.argv[2])
            session = Session(desktop="cinnamon", home=Path(os.environ["HOME"]), user="u", uid=os.getuid(),
                              environ=os.environ, log=lambda m: None, root=root,
                              old_defaults=OldDefaults.load(root / "usr/share/caramos/adoption/old-defaults.json"))
            session.dconf_write("/org/test/both", "'old'")
            session.dconf_write("/org/test/mine", "'mine'")
            plain = lambda key: subprocess.run(["dconf", "read", key], capture_output=True, text=True).stdout.strip()
            out = {
                "sys": session.dconf_read("/org/test/sys"),
                "plain_sys": plain("/org/test/sys"),
                "both": session.dconf_read("/org/test/both"),
                "follow_sys": session.follow_dconf("/org/test/sys"),
                "follow_mine": session.follow_dconf("/org/test/mine"),
                "follow_both": session.follow_dconf("/org/test/both"),
            }
            out["both_after"] = session.dconf_read("/org/test/both")
            out["plain_both_after"] = plain("/org/test/both")
            out["mine_after"] = session.dconf_read("/org/test/mine")
            print(json.dumps(out))
            """), encoding="utf-8")
        environ = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "XDG_CONFIG_HOME": str(self.home / ".config"),
                   "XDG_RUNTIME_DIR": str(self.tmp), "DCONF_PROFILE": str(profile), "LANG": "C.UTF-8"}
        result = subprocess.run(["dbus-run-session", "--", sys.executable, "-IB", str(helper), str(LIBRARY),
                                 str(self.root)], env=environ, capture_output=True, text=True, timeout=120)
        self.assertEqual(0, result.returncode, result.stderr)
        out = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual({
            "sys": "", "plain_sys": "'system'", "both": "'old'", "follow_sys": False, "follow_mine": False,
            "follow_both": True, "both_after": "", "plain_both_after": "'system'", "mine_after": "'mine'",
        }, out)


class StaticTests(unittest.TestCase):
    def test_no_dconf_update(self) -> None:
        # RUN-09's static part: nothing of the runner, its snippet or a step asks dconf to update the databases.
        files = [SNIPPET, *sorted(LIBRARY.rglob("*")), *sorted(PACKAGE_DIR.glob("payload/*/usr/share/caramos/user-steps/*"))]
        for path in files:
            if path.is_file() and "__pycache__" not in path.parts:
                with self.subTest(path=path.name):
                    text = path.read_text(encoding="utf-8")
                    self.assertNotRegex(text, r"dconf[\"', ]+update", path)

    def test_runner_mode_and_interpreter(self) -> None:
        runner = LIBRARY / "user-steps"
        # Executable by everyone; the group bit for writing depends on the umask of the checkout (the package sets 0755).
        self.assertEqual(0o755, runner.stat().st_mode & 0o755)
        self.assertEqual("#!/usr/bin/python3 -IB", runner.read_text(encoding="utf-8").splitlines()[0])

    def test_runner_script_runs(self) -> None:
        # The installed command, as the snippet starts it: wrong arguments exit 2; uid 0 is not tested here.
        result = subprocess.run([str(LIBRARY / "user-steps")], capture_output=True, text=True, timeout=60)
        self.assertEqual(2, result.returncode)
        self.assertIn("usage", result.stderr)

    def test_read_accounts_sample(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "accounts.json"
            self.assertIsNone(read_accounts(path))
            sample = {"schema": 1, "id": ID, "system": "handover", "recorded_at": "2027-01-10T08:00:00+07:00",
                      "baseline": {"cinnamon": 4, "xfce": 4}, "accounts": {"1000": {"user": "lan", "mode": "handover"}}}
            path.write_text(json.dumps(sample, indent=1), encoding="utf-8")
            accounts = read_accounts(path)
            self.assertEqual(ID, accounts.id)
            self.assertEqual("handover", accounts.entry(1000, "lan").mode)
            self.assertIsNone(accounts.entry(1000, "minh"))
            self.assertEqual(4, accounts.baseline["xfce"])
            path.write_text("[]", encoding="utf-8")
            with self.assertRaises(AccountsError):
                read_accounts(path)

    def test_reference_date(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertIsNone(accounts_module.reference_date(root))
            self.assertFalse(accounts_module.system_ready(root))
            ledger = root / "var/lib/caramos-ota/migrations.json"
            ledger.parent.mkdir(parents=True)
            ledger.write_text('{"schema": 1, "applied_migrations": []}', encoding="utf-8")
            self.assertFalse(accounts_module.system_ready(root))
            ledger.write_text('{"seeded": {"at": "2027-01-10T08:00:00+07:00"}}', encoding="utf-8")
            self.assertTrue(accounts_module.system_ready(root))
            self.assertEqual("2027-01-10T01:00:00+00:00",
                             accounts_module.reference_date(root).astimezone(
                                 __import__("datetime").timezone.utc).isoformat())
            marker = root / "var/lib/caramos/handover-done"
            marker.parent.mkdir(parents=True)
            marker.write_text("", encoding="utf-8")
            os.utime(marker, (OLD_TIME, OLD_TIME))
            self.assertEqual(OLD_TIME, accounts_module.reference_date(root).timestamp())


if __name__ == "__main__":
    unittest.main()
