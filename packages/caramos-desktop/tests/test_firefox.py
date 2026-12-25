"""Firefox's policies: CaramOS's three entries are merged into the machine's /etc/firefox/policies/policies.json and
taken out again at removal (plan-phase-2c Task 11; design 4.1.1).

ProgramTests call /usr/libexec/caramos/firefox-policies by itself on a folder that stands for the root. PackageTests
install packages whose scripts tools/maintscripts.py composed from the real fragments
(debian/caramos-settings-common.d/45-firefox.*) and payload. RealPackageTests install the built package (`make test`).
"""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import itertools
import json
import os
import resource
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fakepkg import PACKAGE_DIR, composed_deb, failpoints, make_deb
from harness import KILLED, FakeRoot, debs, ota_deb, require_strace, require_tools

PACKAGE = "caramos-settings-common"
PAYLOAD = PACKAGE_DIR / "payload" / PACKAGE
PROGRAM = PAYLOAD / "usr/libexec/caramos/firefox-policies"
SHIPPED = PAYLOAD / "usr/share/caramos/firefox/policies.json"
AREA = PACKAGE_DIR / "debian" / f"{PACKAGE}.d"
BUSINESS_TRIGGERS = PACKAGE_DIR.parent / "caramos-business/debian/triggers"
OTA_PACKAGES = PACKAGE_DIR.parent / "caramos-ota/usr/lib/python3/dist-packages"

POLICIES = "/etc/firefox/policies/policies.json"
DISTRIBUTION = "/usr/lib/firefox/distribution/policies.json"
STATE = "/var/lib/caramos/firefox-policies"
KEY = "AutoLaunchProtocolsFromOrigins"
# The 1.5.4 ISO's /etc/firefox/policies/policies.json, which the payload ships (the brief's checksum).
TODAY_SHA256 = "feb4ce310979a827c808aad6c9cdcc74852ff462bce4758d3828c6b3d8dc09e1"
NOT_OURS, NOT_WRITTEN = 3, 4
NOT_OURS_LINE = f"firefox: {POLICIES} is not a policies file, left as it is\n"
# The entry that the next version adds.
NEW_ENTRY = {"protocol": "caramos-help", "allowed_origins": ["https://help.vietnamlinuxfamily.net"]}

# A company's file as caramos-business writes it (serde_json::to_string_pretty and a newline): keys sorted, two
# spaces, non-ASCII as it is.
COMPANY = """\
{
  "policies": {
    "DNSOverHTTPS": {
      "Enabled": false,
      "Locked": true
    },
    "Homepage": {
      "StartPage": "homepage",
      "URL": "https://amis.misa.vn"
    },
    "ManagedBookmarks": [
      {
        "toplevel_name": "Công ty"
      },
      {
        "name": "Thuế điện tử",
        "url": "https://thuedientu.gdt.gov.vn"
      }
    ]
  }
}
"""
BROKEN = '{\n  "policies": {\n    "DisableTelemetry": true,\n  }\n}\n'

# caramos-ota's own rule, run in a process of its own: the documents on stdin, the merged ones on stdout.
OTA_MERGE = """\
import json, sys
sys.path.insert(0, sys.argv[1])
from caramos_ota_update.firefox_policies import merged
documents, entries = json.load(sys.stdin)
json.dump([merged(document, entries) for document in documents], sys.stdout)
"""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def shipped_entries() -> list[dict]:
    return json.loads(SHIPPED.read_text(encoding="utf-8"))["policies"][KEY]


def shipped_with(*more: dict) -> str:
    """The shipped file of another version: today's entries and more."""
    return json.dumps({"policies": {KEY: [*shipped_entries(), *more]}}, indent=2) + "\n"


def with_ours(text: str, entries: list[dict] | None = None) -> str:
    """The file after a merge into this one, as the program writes it: our key at the end of the policies."""
    document = json.loads(text)
    document["policies"][KEY] = shipped_entries() if entries is None else entries
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def state_of(entries: list[dict] | None = None) -> str:
    """The state file after a merge of these entries: one `protocol origin` line per pair, sorted."""
    entries = shipped_entries() if entries is None else entries
    pairs = {(entry["protocol"], origin) for entry in entries for origin in entry["allowed_origins"]}
    return "".join(f"{protocol} {origin}\n" for protocol, origin in sorted(pairs))


def load_program():
    """The program as a module, for the tests that change what it calls."""
    loader = importlib.machinery.SourceFileLoader("firefox_policies_program", str(PROGRAM))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Root:
    """A folder that stands for the root: the shipped file, and what a test puts there."""

    def __init__(self, case: unittest.TestCase, shipped: str | None = None) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-firefox-root-")
        case.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "root"
        self.outside = Path(tmp.name) / "outside"
        self.outside.mkdir()
        self.put("/usr/share/caramos/firefox/policies.json", shipped or SHIPPED.read_text(encoding="utf-8"))

    def on_disk(self, path: str) -> Path:
        return self.path / path.lstrip("/")

    def put(self, path: str, content: str | bytes, mode: int = 0o644) -> Path:
        target = self.on_disk(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        target.chmod(mode)
        return target

    def text(self, path: str = POLICIES) -> str | None:
        target = self.on_disk(path)
        return target.read_bytes().decode("utf-8") if target.exists() else None

    def run(self, action: str, *, command: tuple[str, ...] = (), **options) -> subprocess.CompletedProcess[str]:
        argv = [*command, str(PROGRAM), action, "--root", str(self.path)]
        return subprocess.run(argv, capture_output=True, text=True, check=False, **options)

    def beside(self) -> list[str]:
        """What lies beside the policies file and the state file: a temporary file left behind."""
        names = []
        for path, name in ((POLICIES, "policies.json"), (STATE, "firefox-policies")):
            folder = self.on_disk(path).parent
            names += [p.name for p in folder.iterdir() if p.name != name] if folder.is_dir() else []
        return sorted(names)


class ProgramTests(unittest.TestCase):
    """firefox-policies merge|remove --root DIR, by itself."""

    def assert_ran(self, result: subprocess.CompletedProcess[str], status: int = 0) -> None:
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)

    def test_program_is_executable_python(self) -> None:
        self.assertEqual(PROGRAM.read_text(encoding="utf-8").split("\n", 1)[0], "#!/usr/bin/python3 -IB")
        self.assertEqual(PROGRAM.stat().st_mode & 0o755, 0o755)  # git keeps no more: a checkout may have 0775
        self.assertEqual(sha256(SHIPPED.read_bytes()), TODAY_SHA256)

    def test_new_file(self) -> None:
        root = Root(self)
        self.assert_ran(root.run("merge"))
        self.assertEqual(root.on_disk(POLICIES).read_bytes(), SHIPPED.read_bytes())
        self.assertEqual(root.text(STATE), state_of())
        for path in ("/etc/firefox", "/etc/firefox/policies", "/var/lib/caramos"):
            self.assertEqual(root.on_disk(path).stat().st_mode & 0o7777, 0o755, path)
        for path in (POLICIES, STATE):
            self.assertEqual(root.on_disk(path).stat().st_mode & 0o7777, 0o644, path)
        self.assertEqual(root.beside(), [])

    def test_folder_of_someone_else_keeps_its_mode(self) -> None:
        root = Root(self)
        root.on_disk("/etc/firefox").mkdir(parents=True, mode=0o700)
        root.on_disk("/etc/firefox").chmod(0o700)
        self.assert_ran(root.run("merge"))
        self.assertEqual(root.on_disk("/etc/firefox").stat().st_mode & 0o7777, 0o700)
        self.assertEqual(root.on_disk("/etc/firefox/policies").stat().st_mode & 0o7777, 0o755)

    def test_starts_from_mints_distribution_file(self) -> None:
        mint = '{"policies": {"DisableAppUpdate": true}}'
        for distribution, expected in ((mint, with_ours(mint)), ("{,", SHIPPED.read_text(encoding="utf-8"))):
            with self.subTest(distribution=distribution):
                root = Root(self)
                root.put(DISTRIBUTION, distribution)
                self.assert_ran(root.run("merge"))
                self.assertEqual(root.text(), expected)
                self.assertEqual(root.text(DISTRIBUTION), distribution)

    def test_same_rule_as_caramos_ota(self) -> None:
        documents = [
            {},
            {"policies": {}},
            {"policies": {"DisableTelemetry": True}, "version": 2},
            {"policies": {KEY: []}},
            {"policies": {KEY: [{"protocol": "zoommtg", "allowed_origins": ["https://zoom.us"]}]}},
            {"policies": {KEY: [{"protocol": "goa-oauth2", "allowed_origins": ["https://login.live.com"]}]}},
            {"policies": {KEY: [{"protocol": shipped_entries()[0]["protocol"]}]}},
            {"policies": {KEY: [{"protocol": "caramos-app", "allowed_origins": "https://x.example"}]}},
            json.loads(SHIPPED.read_text(encoding="utf-8")),
            {"policies": {KEY: ["text", 3, {"protocol": "caramos-app", "allowed_origins": ["https://a.example"]}]}},
        ]
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", OTA_MERGE, str(OTA_PACKAGES)],
            input=json.dumps([documents, shipped_entries()]),
            capture_output=True,
            text=True,
            check=True,
        )
        for document, wanted in zip(documents, json.loads(result.stdout), strict=True):
            with self.subTest(document=document):
                root = Root(self)
                root.put(POLICIES, json.dumps(document))
                self.assert_ran(root.run("merge"))
                self.assertEqual(json.loads(root.text()), wanted)

    def test_nothing_to_change_writes_nothing(self) -> None:
        root = Root(self)
        # Tabs and one line: a form of its own, which stays because nothing in it changes.
        text = json.dumps(json.loads(SHIPPED.read_text(encoding="utf-8")), indent="\t")
        path = root.put(POLICIES, text, mode=0o640)
        before = path.stat()
        self.assert_ran(root.run("merge"))
        self.assert_ran(root.run("merge"))
        after = path.stat()
        identity = ("st_ino", "st_mtime_ns", "st_ctime_ns")
        self.assertEqual([getattr(after, name) for name in identity], [getattr(before, name) for name in identity])
        self.assertEqual(root.text(), text)

    def test_other_peoples_json(self) -> None:
        # A BOM, duplicate keys, numbers that Python writes differently, non-ASCII text, a lone surrogate.
        text = (
            '\ufeff{"policies":\t{"Preferences": {"a": 1.0, "b": 1e3, "c": 12345678901234567890},'
            ' "Name": "Ti\\u1ebfng Vi\u1ec7t \\ud800", "Dup": 1, "Dup": 2}}'
        )
        root = Root(self)
        root.put(POLICIES, text)
        self.assert_ran(root.run("merge"))
        out = root.text()
        self.assertTrue(out.startswith("\ufeff{\n"), out)
        # Everything that is not ours keeps its meaning; Python reads duplicate keys as Firefox does, the last.
        before, after = json.loads(text[1:]), json.loads(out[1:])
        self.assertEqual(after["policies"].pop(KEY), shipped_entries())
        self.assertEqual(after, before)
        self.assert_ran(root.run("remove"))
        self.assertTrue(root.text().startswith("\ufeff{\n"))
        self.assertEqual(json.loads(root.text()[1:]), before)

    def test_not_json_left_alone(self) -> None:
        for name, content in (
            ("trailing comma", BROKEN),
            ("not an object", "[1, 2]"),
            ("NaN", '{"policies": {"X": NaN}}'),
            ("a number that would be written as Infinity", '{"policies": {"X": 1e999}}'),
            ("not UTF-8", b'{"policies": {"X": "\xff"}}'),
            ("empty", ""),
            ("deeply nested", '{"policies": {"X": ' + "[" * 100000 + "]" * 100000 + "}}"),
            ("deeper than any policy", '{"policies": {"X": ' + "[" * 200 + "]" * 200 + "}}"),
            ("policies not an object", '{"policies": []}'),
            ("our key not a list", '{"policies": {"%s": {}}}' % KEY),
        ):
            for action in ("merge", "remove"):
                with self.subTest(name=name, action=action):
                    root = Root(self)
                    path = root.put(POLICIES, content, mode=0o600)
                    before = path.stat()
                    result = root.run(action)
                    if action == "remove" and name in ("policies not an object", "our key not a list"):
                        self.assert_ran(result)  # nothing of ours can be in it: nothing to do
                    else:
                        self.assert_ran(result, NOT_OURS)
                        self.assertEqual(result.stdout, NOT_OURS_LINE)
                    after = path.stat()
                    self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))
                    self.assertIsNone(root.text(STATE))
                    self.assertEqual(root.beside(), [])

    def test_not_a_regular_file_left_alone(self) -> None:
        for name in ("link inside", "link outside", "dangling link", "folder", "fifo"):
            for action in ("merge", "remove"):
                with self.subTest(name=name, action=action):
                    root = Root(self)
                    path = root.on_disk(POLICIES)
                    path.parent.mkdir(parents=True)
                    outside = root.outside / "policies.json"
                    outside.write_text(COMPANY, encoding="utf-8")
                    if name == "link inside":
                        root.put("/etc/lan-policies.json", COMPANY)
                        path.symlink_to("../../lan-policies.json")
                    elif name == "link outside":
                        path.symlink_to(outside)
                    elif name == "dangling link":
                        path.symlink_to("/nowhere/policies.json")
                    elif name == "folder":
                        path.mkdir()
                    else:
                        os.mkfifo(path)
                    result = root.run(action, timeout=60)
                    self.assert_ran(result, NOT_OURS)
                    self.assertEqual(result.stdout, NOT_OURS_LINE)
                    self.assertEqual(outside.read_text(encoding="utf-8"), COMPANY)
                    if name == "link inside":
                        self.assertEqual(root.text("/etc/lan-policies.json"), COMPANY)
                    self.assertEqual(sorted(p.name for p in root.outside.iterdir()), ["policies.json"])

    def test_mode_and_owner_kept(self) -> None:
        require_tools("fakeroot")
        root = Root(self)
        path = root.put(POLICIES, COMPANY, mode=0o640)
        script = 'chown 4321:4322 "$1" && "$2" merge --root "$3" && stat -c %u:%g:%a "$1"'
        result = subprocess.run(
            ["fakeroot", "sh", "-c", script, "sh", str(path), str(PROGRAM), str(root.path)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assert_ran(result)
        self.assertEqual(result.stdout.splitlines()[-1], "4321:4322:640")
        self.assertEqual(root.text(), with_ours(COMPANY))

    def test_full_disk_is_tried_again(self) -> None:
        # A file may not grow beyond 100 bytes: the write fails like on a full disk (Python ignores SIGXFSZ). That is
        # exit 4 with a line, nothing changed, no state: the next run merges.
        def small_files() -> None:
            resource.setrlimit(resource.RLIMIT_FSIZE, (100, 100))

        for start in (COMPANY, None):
            with self.subTest(start=start is not None):
                root = Root(self)
                if start is not None:
                    root.put(POLICIES, start)
                result = root.run("merge", preexec_fn=small_files)
                self.assert_ran(result, NOT_WRITTEN)
                self.assertIn(f"firefox: {POLICIES} could not be written", result.stdout)
                self.assertEqual(root.text(), start)
                self.assertIsNone(root.text(STATE))
                self.assertEqual(root.beside(), [])
                self.assert_ran(root.run("merge"))
                self.assertEqual(root.text(), with_ours(start) if start else SHIPPED.read_text(encoding="utf-8"))

    def test_log_on_the_full_disk(self) -> None:
        # What the program did counts, not whether its line could be written: 1 or 120 would fail the script.
        for action, before, after, status in (
            ("merge", COMPANY, with_ours(COMPANY), 0),
            ("remove", with_ours(COMPANY), COMPANY, 0),
            ("merge", BROKEN, BROKEN, NOT_OURS),
        ):
            with self.subTest(action=action, status=status), open("/dev/full", "w", encoding="utf-8") as full:
                root = Root(self)
                root.put(POLICIES, before)
                result = subprocess.run([str(PROGRAM), action, "--root", str(root.path)], stdout=full,
                                        stderr=subprocess.PIPE, text=True, check=False)
                self.assertEqual((result.returncode, result.stderr), (status, ""))
                self.assertEqual(root.text(), after)

    def test_link_at_the_place_of_the_list(self) -> None:
        root = Root(self)
        outside = root.outside / "list"
        outside.write_text("", encoding="utf-8")
        root.on_disk(STATE).parent.mkdir(parents=True)
        root.on_disk(STATE).symlink_to(outside)
        self.assert_ran(root.run("merge"))
        self.assertEqual(root.text(STATE), state_of())
        self.assertEqual(root.on_disk(STATE).lstat().st_mode, 0o100644)
        self.assertEqual(outside.read_text(encoding="utf-8"), "")

    def test_killed_at_any_system_call(self) -> None:
        # SIGKILL on entering the n-th call of each kind that changes something: the file is the old one or the whole
        # new one at every moment. A cut merge is finished by the next merge; a cut removal by the merge of
        # `dpkg --configure -a` or abort-remove (the state file and the entries agree), then by the next removal.
        require_strace()
        calls = ("write", "rename", "link,linkat", "unlink")  # os.link is linkat with the libraries of 26.04
        situations = (
            ("merge", COMPANY, with_ours(COMPANY)),
            ("merge", None, SHIPPED.read_text(encoding="utf-8")),
            ("remove", with_ours(COMPANY), COMPANY),
            ("remove", SHIPPED.read_text(encoding="utf-8"), None),
        )
        kills = dict.fromkeys(calls, 0)
        for (action, before, after), call in itertools.product(situations, calls):
            for when in itertools.count(1):
                with self.subTest(action=action, before=before is not None, call=call, when=when):
                    root = Root(self)
                    if before is not None:
                        root.put(POLICIES, before)
                    if action == "remove":
                        root.put(STATE, state_of())
                    strace = ("strace", "-f", "-qq", "-o", "/dev/null", "-e", f"trace={call}",
                              "-e", f"inject={call}:signal=SIGKILL:when={when}")
                    result = root.run(action, command=strace)
                    killed = result.returncode in (-signal.SIGKILL, KILLED)
                    self.assertIn(root.text(), (before, after))
                    if not killed:
                        self.assert_ran(result)
                    if action == "remove":
                        self.assert_ran(root.run("merge"))
                        self.assertEqual(root.text(), before)
                        self.assertEqual(root.text(STATE), state_of())
                    self.assert_ran(root.run(action))
                    self.assertEqual(root.text(), after)
                    self.assertEqual(root.text(STATE), state_of() if action == "merge" else None)
                    self.assertEqual(root.beside(), [])
                    if after is None:
                        self.assertFalse(root.on_disk("/etc/firefox").exists())
                        self.assertFalse(root.on_disk("/var/lib/caramos").exists())
                if not killed:
                    break
                kills[call] += 1
        # No call of the list is a name that the program does not use: such a one would kill nothing.
        self.assertNotIn(0, kills.values(), kills)

    def test_replaced_between_reading_and_writing(self) -> None:
        # An administrator puts a new file in place while the program works: it is not overwritten with what was read
        # before; exit 4, and the next run merges into the new one.
        program = load_program()
        root = Root(self)
        root.put(POLICIES, COMPANY)
        newer = COMPANY.replace('"Enabled": false', '"Enabled": true')
        real_fsync = os.fsync

        def replace_once(fd: int) -> None:
            if root.text() == COMPANY:
                root.put("/etc/firefox/policies/admin.tmp", newer)
                os.rename(root.on_disk("/etc/firefox/policies/admin.tmp"), root.on_disk(POLICIES))
            real_fsync(fd)

        with mock.patch.object(program.os, "fsync", side_effect=replace_once):
            self.assertEqual(program.main(["merge", "--root", str(root.path)]), NOT_WRITTEN)
        self.assertEqual((root.text(), root.text(STATE), root.beside()), (newer, None, []))
        self.assert_ran(root.run("merge"))
        self.assertEqual(root.text(), with_ours(newer))

    def test_leftover_temporary_link_not_followed(self) -> None:
        # A kill left the temporary name behind, and something made it a link: it is removed, never written through.
        root = Root(self)
        root.put(POLICIES, COMPANY)
        target = root.outside / "victim"
        target.write_text("victim\n", encoding="utf-8")
        root.on_disk(POLICIES + ".caramos-new").symlink_to(target)
        self.assert_ran(root.run("merge"))
        self.assertEqual(target.read_text(encoding="utf-8"), "victim\n")
        self.assertEqual((root.text(), root.beside()), (with_ours(COMPANY), []))

    def test_state_holds_the_merged_entries(self) -> None:
        # The next version adds only what is new in it and takes out what it dropped; an entry an administrator took
        # out stays out, through both.
        root = Root(self)
        root.put(POLICIES, COMPANY)
        self.assert_ran(root.run("merge"))
        document = json.loads(root.text())
        document["policies"][KEY] = [e for e in document["policies"][KEY] if e["protocol"] != "goa-oauth2"]
        root.put(POLICIES, json.dumps(document, indent=2, ensure_ascii=False) + "\n")
        kept = [e for e in shipped_entries() if e["protocol"] != "goa-oauth2"]
        for shipped, entries, state in ((shipped_with(NEW_ENTRY), [*kept, NEW_ENTRY], [*shipped_entries(), NEW_ENTRY]),
                                        (shipped_with(), kept, None)):
            with self.subTest(new=NEW_ENTRY in entries):
                root.put("/usr/share/caramos/firefox/policies.json", shipped)
                self.assert_ran(root.run("merge"))
                self.assertEqual(root.text(), with_ours(COMPANY, entries))
                self.assertEqual(root.text(STATE), state_of(state))

    def test_remove_rules(self) -> None:
        ours = shipped_entries()
        admin_entry = {"protocol": "zoommtg", "allowed_origins": ["https://zoom.us"]}
        shared = {"protocol": "goa-oauth2", "allowed_origins": ["https://login.live.com", "https://mine.example"]}
        cases = (
            # (before, after): None means no file.
            ({"policies": {KEY: ours}}, None),
            ({"policies": {KEY: ours}, "comment": "x"}, {"policies": {}, "comment": "x"}),
            ({"policies": {KEY: [*ours, admin_entry]}}, {"policies": {KEY: [admin_entry]}}),
            ({"policies": {KEY: [ours[0], shared]}},
             {"policies": {KEY: [{**shared, "allowed_origins": ["https://mine.example"]}]}}),
            ({"policies": {KEY: ours, "DisableTelemetry": True}}, {"policies": {"DisableTelemetry": True}}),
            ({"policies": {}}, {"policies": {}}),
            ({"policies": {KEY: []}}, {"policies": {KEY: []}}),
        )
        for before, after in cases:
            with self.subTest(before=before):
                root = Root(self)
                root.put(POLICIES, json.dumps(before, indent=2) + "\n")
                self.assert_ran(root.run("remove"))
                if after is None:
                    self.assertFalse(root.on_disk("/etc/firefox").exists())
                else:
                    self.assertEqual(json.loads(root.text()), after)
                    if after == before:
                        self.assertEqual(root.text(), json.dumps(before, indent=2) + "\n")

    def test_remove_keeps_folders_with_other_files(self) -> None:
        root = Root(self)
        root.put("/etc/firefox/syspref.js", "// Mint\n")
        root.put("/var/lib/caramos/boot-files", "x\n")
        self.assert_ran(root.run("merge"))
        self.assert_ran(root.run("remove"))
        self.assertFalse(root.on_disk("/etc/firefox/policies").exists())
        self.assertEqual(root.text("/etc/firefox/syspref.js"), "// Mint\n")
        self.assertEqual(sorted(p.name for p in root.on_disk("/var/lib/caramos").iterdir()), ["boot-files"])

    def test_usage(self) -> None:
        root = Root(self)
        for args in ((), ("merge",), ("merge", "--root"), ("other", "--root", str(root.path))):
            with self.subTest(args=args):
                result = subprocess.run([str(PROGRAM), *args], capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("usage", result.stderr.lower())


class PackageCase(unittest.TestCase):
    """Packages made by the real tools/maintscripts.py from the real fragments and payload."""

    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-firefox-debs-")
        cls.addClassCleanup(tmp.cleanup)
        cls.debs = Path(tmp.name)
        cls.v1 = cls.ours("1")
        cls.v2 = cls.ours("2")
        cls.v3 = cls.ours("3", shipped_with(NEW_ENTRY))

    @classmethod
    def ours(cls, version: str, shipped: str | None = None, **more: str) -> Path:
        """`more`: a kind of area file -> its text, as another area of the package has it."""
        files = {
            "/usr/share/caramos/firefox/policies.json": shipped or SHIPPED.read_text(encoding="utf-8"),
            "/usr/libexec/caramos/firefox-policies": (PROGRAM.read_text(encoding="utf-8"), 0o755),
        }
        areas = {path.name: path.read_text(encoding="utf-8") for path in sorted(AREA.glob("45-firefox.*"))}
        areas |= {f"60-other.{kind}": text for kind, text in more.items()}
        return composed_deb(cls.debs, PACKAGE, files, version=version, areas=areas)

    def new_root(self, *, traced: bool = False, policies: str | None = None) -> FakeRoot:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-firefox-fakeroot-")
        self.addCleanup(tmp.cleanup)
        root = FakeRoot(Path(tmp.name), traced=traced)
        self.addCleanup(root.close)
        root.mint()
        if policies is not None:
            root.write(POLICIES, policies)
        return root

    def assert_ok(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def exists(self, root: FakeRoot, path: str) -> bool:
        return os.path.lexists(root.base / path.lstrip("/"))

    def read(self, root: FakeRoot, path: str = POLICIES) -> str | None:
        return root.read(path) if self.exists(root, path) else None

    def identity(self, root: FakeRoot) -> tuple[int, int]:
        status = (root.base / POLICIES.lstrip("/")).stat()
        return status.st_ino, status.st_mtime_ns


class PackageTests(PackageCase):
    def test_company_policies_survive(self) -> None:
        root = self.new_root(traced=True, policies=COMPANY)
        # Install: our entries at the end, the company's as they were; stdin is closed and nobody is asked.
        self.assert_ok(root.dpkg(*FakeRoot.UNATTENDED, "--install", str(self.v1)))
        self.assertEqual(root.read(POLICIES), with_ours(COMPANY))
        self.assertEqual(self.read(root, STATE), state_of())
        conffiles = subprocess.run(
            ["dpkg-query", f"--admindir={root.admindir}", "-W", "-f", "${Conffiles}", PACKAGE],
            capture_output=True, text=True, check=True,
        ).stdout
        self.assertEqual(conffiles.strip(), "")
        # Upgrade with the same entries: not written at all.
        before = self.identity(root)
        self.assert_ok(root.dpkg(*FakeRoot.UNATTENDED, "--install", str(self.v2)))
        self.assertEqual(self.identity(root), before)
        # Removal and purge: the company's file byte for byte, nothing of ours left.
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(root.read(POLICIES), COMPANY)
        self.assertFalse(self.exists(root, "/var/lib/caramos"))
        self.assert_ok(root.dpkg("--purge", PACKAGE))
        self.assertEqual(root.read(POLICIES), COMPANY)

    def test_new_machine_gets_the_shipped_file(self) -> None:
        root = self.new_root(traced=True)
        root.install(self.v1)
        self.assertEqual(sha256((root.base / POLICIES.lstrip("/")).read_bytes()), TODAY_SHA256)
        self.assertEqual(self.read(root, STATE), state_of())
        self.assert_ok(root.dpkg("--purge", PACKAGE))
        for path in ("/etc/firefox", "/var/lib/caramos"):
            self.assertFalse(self.exists(root, path), path)

    def test_1x_machine_changes_nothing(self) -> None:
        # A 1.x machine has the file the migrations wrote: the merge finds its entries.
        root = self.new_root(policies=SHIPPED.read_text(encoding="utf-8"))
        before = self.identity(root)
        root.install(self.v1)
        self.assertEqual(self.identity(root), before)
        self.assertEqual(self.read(root, STATE), state_of())

    def test_entry_taken_out_stays_out(self) -> None:
        root = self.new_root()
        root.install(self.v1)
        document = json.loads(root.read(POLICIES))
        document["policies"][KEY] = [entry for entry in document["policies"][KEY] if entry["protocol"] != "goa-oauth2"]
        taken_out = json.dumps(document, indent=4) + "\n"
        root.write(POLICIES, taken_out)
        root.install(self.v2)
        self.assert_ok(root.dpkg("--configure", "-a"))
        self.assertEqual(root.read(POLICIES), taken_out)
        # The next version brings its new entry, and only that.
        root.install(self.v3)
        document["policies"][KEY].append(NEW_ENTRY)
        self.assertEqual(json.loads(root.read(POLICIES)), document)

    def test_changed_entries_are_merged(self) -> None:
        root = self.new_root(policies=COMPANY)
        root.install(self.v1)
        root.install(self.v3)
        self.assertEqual(root.read(POLICIES), with_ours(COMPANY, [*shipped_entries(), NEW_ENTRY]))
        self.assertEqual(self.read(root, STATE), state_of([*shipped_entries(), NEW_ENTRY]))
        # A version without it (here a downgrade) takes it out again.
        root.install(self.v1)
        self.assertEqual(root.read(POLICIES), with_ours(COMPANY))
        self.assertEqual(self.read(root, STATE), state_of())
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(root.read(POLICIES), COMPANY)

    def test_broken_file_left(self) -> None:
        root = self.new_root(policies=BROKEN)
        result = root.install(self.v1)
        self.assertIn(NOT_OURS_LINE, result.stdout)
        self.assertEqual((root.read(POLICIES), self.read(root, STATE), root.status(PACKAGE)), (BROKEN, None, "ii"))
        # Repaired by hand; the next version brings our entries, with the same ones as before.
        repaired = BROKEN.replace("true,", "true")
        root.write(POLICIES, repaired)
        root.install(self.v2)
        self.assertEqual(root.read(POLICIES), with_ours(repaired))
        self.assertEqual(self.read(root, STATE), state_of())
        # Broken again at removal: left alone, the removal goes on.
        root.write(POLICIES, BROKEN)
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(root.read(POLICIES), BROKEN)
        self.assertFalse(self.exists(root, "/var/lib/caramos"))

    def test_link_left(self) -> None:
        root = self.new_root(traced=True)
        root.write("/etc/lan-policies.json", COMPANY)
        link = root.base / POLICIES.lstrip("/")
        link.parent.mkdir(parents=True)
        link.symlink_to("/etc/lan-policies.json")
        result = root.install(self.v1)
        self.assertIn(NOT_OURS_LINE, result.stdout)
        self.assertEqual((os.readlink(link), root.read("/etc/lan-policies.json")), ("/etc/lan-policies.json", COMPANY))
        self.assertIsNone(self.read(root, STATE))
        self.assert_ok(root.dpkg("--purge", PACKAGE))
        self.assertEqual(os.readlink(link), "/etc/lan-policies.json")

    def test_removed_then_installed_again(self) -> None:
        root = self.new_root(policies=COMPANY)
        root.install(self.v1)
        # An administrator takes an entry out; after a removal and a new install the entries are back.
        document = json.loads(root.read(POLICIES))
        del document["policies"][KEY][0]
        root.write(POLICIES, json.dumps(document, indent=2, ensure_ascii=False) + "\n")
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(root.read(POLICIES), COMPANY)
        root.install(self.v1)
        self.assertEqual(root.read(POLICIES), with_ours(COMPANY))

    def test_unwritable_disk_never_fails_dpkg(self) -> None:
        # A full or read-only disk (here: a folder nobody may write) is a line in the log and a new try at the next
        # configure; three Firefox entries never hold apt up, neither at the install nor at the removal.
        root = self.new_root(policies=COMPANY)
        folder = root.base / "etc/firefox/policies"
        folder.chmod(0o555)
        self.addCleanup(folder.chmod, 0o755)
        result = root.dpkg("--install", str(self.v1))
        self.assert_ok(result)
        self.assertIn(f"firefox: {POLICIES} could not be written", result.stdout)
        self.assertEqual((root.status(PACKAGE), root.read(POLICIES), self.read(root, STATE)), ("ii", COMPANY, None))
        folder.chmod(0o755)
        root.install(self.v2)
        self.assertEqual((root.read(POLICIES), self.read(root, STATE)), (with_ours(COMPANY), state_of()))
        folder.chmod(0o555)
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(root.status(PACKAGE), "rc")
        self.assertEqual(root.read(POLICIES), with_ours(COMPANY))
        self.assertFalse(self.exists(root, "/var/lib/caramos"))

    def test_caramos_business_merges_too(self) -> None:
        # caramos-business's agent after its own fix (a task in packages/caramos-business): every 5 minutes it starts
        # from the file as it is and sets only the company's keys; leaving, it puts back only what those keys held.
        # With either side going first, nothing of the other side is lost.
        company = json.loads(COMPANY)["policies"]
        held: dict[str, object] = {}

        def agent(root: FakeRoot, leave: bool = False) -> None:
            document = json.loads(self.read(root) or "{}")
            policies = document.setdefault("policies", {})
            for key, value in company.items():
                held.setdefault(key, policies.get(key))
                policies[key] = held[key] if leave else value
                if policies[key] is None:
                    del policies[key]
            root.write(POLICIES, json.dumps(document, indent=2, ensure_ascii=False) + "\n")

        def assert_both(root: FakeRoot, entries: list[dict] | None, company_there: bool = True) -> None:
            policies = json.loads(root.read(POLICIES))["policies"]
            self.assertEqual(policies.pop(KEY, None), entries)
            self.assertEqual(policies, company if company_there else {})

        root = self.new_root()
        agent(root)
        root.install(self.v1)
        assert_both(root, shipped_entries())
        agent(root)
        assert_both(root, shipped_entries())
        root.install(self.v3)
        agent(root)
        assert_both(root, [*shipped_entries(), NEW_ENTRY])
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        agent(root)
        assert_both(root, None)
        root.install(self.v1)
        agent(root, leave=True)
        assert_both(root, shipped_entries(), company_there=False)


class OldAgentTests(PackageCase):
    """caramos-business before 0.4.3: every five minutes its agent writes the policies file back as it was before the
    company's settings, without what others added since. CaramOS's entries, once merged, would be lost for good: the
    list of merged entries says that somebody took them out. So the merge waits until dpkg has configured 0.4.3, which
    starts the new agent, or the package is gone. There is no Breaks: test_apt_never_removes_the_agent."""

    # The agent that runs: its version. What the old one writes back.
    RUNNING, BEFORE = "/run/caramos-business-agent", "/var/lib/caramos-business/before.json"
    # One round of the running agent. The new one leaves the entries of others alone.
    ROUND = f"""\
#!/bin/sh
set -e
if [ "$(cat "$DPKG_ROOT{RUNNING}" 2>/dev/null)" = 0.4.2 ]; then
    cp "$DPKG_ROOT{BEFORE}" "$DPKG_ROOT{POLICIES}"
fi
"""
    WAITS = "firefox: CaramOS's entries wait for caramos-business 0.4.3\n"

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.old, cls.new = cls.business("0.4.2"), cls.business("0.4.3")

    @classmethod
    def business(cls, version: str, folder: Path | None = None, **scripts: str) -> Path:
        # The latest moment for the old agent: its last round comes when its package is configured, or removed.
        running = f'"$DPKG_ROOT{cls.RUNNING}"'
        return make_deb(
            folder or cls.debs,
            "caramos-business",
            {"/usr/lib/caramos-business/caramos-business-agent": (version, 0o755)},
            version=version,
            postinst=f'{cls.ROUND}mkdir -p "$DPKG_ROOT/run"\necho {version} > {running}\n',
            prerm=f'#!/bin/sh\n[ "$1" = remove ] || exit 0\n{cls.ROUND}rm {running}\n',
            postrm="#!/bin/sh\n",  # so that a removal leaves the package known, as the real one does
            **scripts,
        )

    def company(self) -> FakeRoot:
        """An employee machine with the old agent."""
        root = self.new_root(policies=COMPANY)
        root.write(self.BEFORE, COMPANY)
        root.install(self.old)
        return root

    def dpkg(self, root: FakeRoot, *args: Path | str) -> str:
        """A dpkg call, and the next round of the agent that runs then."""
        result = root.dpkg(*map(str, args))
        self.assert_ok(result)
        if self.read(root, self.RUNNING) == "0.4.2\n":
            root.write(POLICIES, root.read(self.BEFORE))
        return result.stdout

    def assert_merged(self, root: FakeRoot, agent: str = "ii") -> None:
        self.assertEqual((root.status("caramos-business"), root.status(PACKAGE)), (agent, "ii"))
        self.assertEqual((root.read(POLICIES), self.read(root, STATE)), (with_ours(COMPANY), state_of()))

    def assert_waits(self, root: FakeRoot, output: str) -> None:
        self.assertEqual((root.status("caramos-business"), root.status(PACKAGE)), ("ii", "ii"))
        self.assertEqual((root.read(POLICIES), self.read(root, STATE)), (COMPANY, None))
        self.assertEqual(output.count(self.WAITS), 1, output)

    def test_both_in_one_call(self) -> None:
        names = {"caramos-business": self.new, PACKAGE: self.v1}
        for first, second in itertools.permutations(names):
            unpack = ("--unpack", names[first], names[second])
            # What dpkg -i does; one that a power cut stopped after the unpack; apt, which leaves the triggers for a
            # last call of its own.
            for calls in (
                [("--install", names[first], names[second])],
                [unpack, ("--configure", "-a")],
                [unpack, ("--no-triggers", "--configure", first, second), ("--configure", "--pending")],
                [
                    ("--no-triggers", "--unpack", names[first]),
                    ("--no-triggers", "--configure", first),
                    ("--no-triggers", "--unpack", names[second]),
                    ("--no-triggers", "--configure", second),
                    ("--configure", "--pending"),
                ],
            ):
                with self.subTest(first=first, calls=len(calls)):
                    root = self.company()
                    for call in calls:
                        self.dpkg(root, *call)
                    self.assert_merged(root)

    def test_one_after_the_other(self) -> None:
        # The second: apt's unpack, which handles no triggers, then a power cut.
        for calls in ([("--install", self.new)], [("--no-triggers", "--unpack", self.new), ("--configure", "-a")]):
            with self.subTest(calls=len(calls)):
                root = self.company()
                self.assert_waits(root, self.dpkg(root, "--install", self.v1))
                # Nothing newer of the agent, held or not offered: every version of ours installs, and says so.
                self.assert_waits(root, self.dpkg(root, "--install", self.v2))
                for call in calls:
                    self.dpkg(root, *call)
                self.assert_merged(root)
        # The other way round, and an entry that an administrator takes out stays out when the agent is updated again.
        root = self.company()
        self.dpkg(root, "--install", self.new)
        self.assertNotIn(self.WAITS, self.dpkg(root, "--install", self.v1))
        self.assert_merged(root)
        root.write(POLICIES, COMPANY)
        self.dpkg(root, "--install", self.new)
        self.assertEqual(root.read(POLICIES), COMPANY)

    def test_agent_configured_later(self) -> None:
        # Unpacked with the triggers handled, configured by a later call: after a first try that failed, or after
        # `dpkg --unpack`. Our trigger on the file is over by then; debian/triggers of caramos-business fires again.
        triggers = BUSINESS_TRIGGERS.read_text(encoding="utf-8")
        for named, merged in ((triggers, True), ("", False)):
            with self.subTest(triggers=named):
                folder = self.debs / f"later-{merged}"
                folder.mkdir()
                new = self.business("0.4.3", folder, **({"triggers": named} if named else {}))
                root = self.company()
                self.assert_waits(root, self.dpkg(root, "--install", self.v1))
                self.dpkg(root, "--unpack", new)
                self.assertEqual((root.read(POLICIES), self.read(root, STATE)), (COMPANY, None))
                self.dpkg(root, "--configure", "-a")
                if merged:
                    self.assert_merged(root)
                else:
                    self.assertEqual((root.read(POLICIES), self.read(root, STATE)), (COMPANY, None))

    def test_trigger_of_another_area_does_nothing(self) -> None:
        # caramos-settings-common also waits for mintreport's files (2d), and dpkg runs one postinst for every trigger.
        ours = self.ours("1.1", triggers="interest-noawait /usr/lib/linuxmint/mintreport\n")
        root = self.company()
        self.assert_waits(root, self.dpkg(root, "--install", ours))
        # A new mintreport while the merge waits: nothing to look at again, and no second line in the log.
        reports = [make_deb(self.debs, "mintreport", {"/usr/lib/linuxmint/mintreport/app.py": f"{version}\n"},
                            version=version) for version in ("1", "2")]
        output = self.dpkg(root, "--install", reports[0])
        self.assertIn(f"Processing triggers for {PACKAGE} ", output)
        self.assertNotIn("firefox:", output)
        # Both in one call: dpkg hands both names over at once, and one of them is ours.
        self.dpkg(root, "--install", reports[1], self.new)
        self.assert_merged(root)

    def test_agent_that_cannot_be_configured_is_named(self) -> None:
        folder = self.debs / "fails"
        folder.mkdir()
        broken = make_deb(folder, "caramos-business", {"/usr/lib/caramos-business/caramos-business-agent": ("0.4.3", 0o755)},
                          version="0.4.3", postinst="#!/bin/sh\nexit 1\n")
        line = "firefox: CaramOS's entries wait until caramos-business is configured\n"
        for calls in ([(self.v1,), (broken,)], [(self.v1, broken)], [(broken, self.v1)]):
            with self.subTest(calls=[len(call) for call in calls]):
                root = self.company()
                output = ""
                for call in calls:
                    output = root.dpkg("--install", *map(str, call)).stdout
                self.assertEqual((root.status("caramos-business"), root.status(PACKAGE)), ("iF", "ii"))
                self.assertEqual((root.read(POLICIES), self.read(root, STATE)), (COMPANY, None))
                self.assertEqual(output.count(line), 1, output)

    def test_agent_removed(self) -> None:
        for action, state in (("--remove", "rc"), ("--purge", "")):
            with self.subTest(action=action):
                root = self.company()
                self.dpkg(root, "--install", self.v1)
                self.dpkg(root, action, "caramos-business")
                self.assert_merged(root, agent=state)

    def test_we_go_first(self) -> None:
        root = self.company()
        self.dpkg(root, "--install", self.v1)
        self.dpkg(root, "--purge", PACKAGE)
        self.assertEqual(root.read(POLICIES), COMPANY)
        self.assertFalse(self.exists(root, "/var/lib/caramos"))

    def test_apt_never_removes_the_agent(self) -> None:
        # With `Breaks: caramos-business (<< 0.4.3~)` apt-get install takes a caramos-business away for which no 0.4.3
        # is offered, and with --no-remove, or when it is held, CaramOS's packages stay back for ever.
        for deb in debs():
            for field in ("Breaks", "Conflicts", "Replaces"):
                with self.subTest(deb=deb.name, field=field):
                    result = subprocess.run(["dpkg-deb", "-f", deb, field], capture_output=True, text=True, check=True)
                    self.assertNotIn("caramos-business", result.stdout)


class FailureTests(PackageCase):
    """Install and upgrade failed at every point of the harness: the next run ends with the entries and the state."""

    def test_install_and_upgrade_fail_anywhere(self) -> None:
        f1, f3 = failpoints(self.v1, self.debs), failpoints(self.v3, self.debs)
        more = [*shipped_entries(), NEW_ENTRY]
        for fail_at, (step, first, deb, entries) in itertools.product(
            ("preinst", "kill", "unpack", "postinst"), (("install", None, f1, None), ("upgrade", f1, f3, more))
        ):
            with self.subTest(fail_at=fail_at, step=step):
                root = self.new_root(policies=COMPANY)
                if first is not None:
                    root.install(first)
                result = root.dpkg("--install", str(deb), fail_at=fail_at)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(root.read(POLICIES), (with_ours(COMPANY), with_ours(COMPANY, more), COMPANY))
                # A state file says the entries are there.
                if self.read(root, STATE) is not None:
                    pairs = state_of(json.loads(root.read(POLICIES))["policies"].get(KEY, []))
                    self.assertEqual(self.read(root, STATE), pairs)
                # `--configure -a`, then the install again (a failed upgrade went back to the old version).
                self.assert_ok(root.dpkg("--configure", "-a"))
                root.install(deb)
                self.assertEqual(root.read(POLICIES), with_ours(COMPANY, entries))
                self.assertEqual(self.read(root, STATE), state_of(entries))
                self.assert_ok(root.dpkg("--purge", PACKAGE))
                self.assertEqual(root.read(POLICIES), COMPANY)


class RealPackageTests(unittest.TestCase):
    """The built caramos-settings-common (`make test`)."""

    def test_new_machine_gets_todays_file(self) -> None:
        found = [deb for deb in debs() if deb.name.startswith(f"{PACKAGE}_")]
        self.assertEqual(len(found), 1, found)
        tmp = tempfile.TemporaryDirectory(prefix="caramos-firefox-real-")
        self.addCleanup(tmp.cleanup)
        root = FakeRoot(Path(tmp.name), traced=True)
        self.addCleanup(root.close)
        root.mint()
        root.extract(ota_deb())
        root.install(found[0])
        self.assertEqual(sha256((root.base / POLICIES.lstrip("/")).read_bytes()), TODAY_SHA256)
        self.assertEqual((root.base / POLICIES.lstrip("/")).stat().st_mode & 0o7777, 0o644)
        self.assertEqual(root.read(STATE), state_of())
        self.assertEqual((root.base / "usr/libexec/caramos/firefox-policies").stat().st_mode & 0o7777, 0o755)
        result = root.dpkg("--purge", PACKAGE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for path in ("etc/firefox", "var/lib/caramos/firefox-policies"):
            self.assertFalse(os.path.lexists(root.base / path), path)


if __name__ == "__main__":
    unittest.main()
