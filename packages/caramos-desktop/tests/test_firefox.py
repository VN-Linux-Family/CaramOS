"""Firefox's policies: CaramOS's three entries are merged into the machine's /etc/firefox/policies/policies.json and
taken out again at removal (plan-phase-2c Task 11; design 4.1.1).

CaramOS Doanh nghiệp writes the same file (caramos-business agent/src/sections/browser.rs), so it can be neither a
conffile nor a diversion. ProgramTests call /usr/libexec/caramos/firefox-policies by itself on a folder that stands for
the root: other people's JSON, links, a full disk, a kill at any system call, a file replaced while it runs.
PackageTests install packages whose scripts tools/maintscripts.py composed from the real fragments
(debian/caramos-settings-common.d/45-firefox.*) and payload, with kills and failures in the harness. RealPackageTests
install the built caramos-settings-common (`make test`).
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

from fakepkg import PACKAGE_DIR, composed_deb, failpoints
from harness import KILLED, FakeRoot, debs, ota_deb, require_strace, require_tools

PACKAGE = "caramos-settings-common"
PAYLOAD = PACKAGE_DIR / "payload" / PACKAGE
PROGRAM = PAYLOAD / "usr/libexec/caramos/firefox-policies"
SHIPPED = PAYLOAD / "usr/share/caramos/firefox/policies.json"
AREA = PACKAGE_DIR / "debian" / f"{PACKAGE}.d"
OTA_PACKAGES = PACKAGE_DIR.parent / "caramos-ota/usr/lib/python3/dist-packages"

POLICIES = "/etc/firefox/policies/policies.json"
DISTRIBUTION = "/usr/lib/firefox/distribution/policies.json"
STATE = "/var/lib/caramos/firefox-policies"
KEY = "AutoLaunchProtocolsFromOrigins"
# The 1.5.4 ISO's /etc/firefox/policies/policies.json, which the payload ships (the brief's checksum).
TODAY_SHA256 = "feb4ce310979a827c808aad6c9cdcc74852ff462bce4758d3828c6b3d8dc09e1"
NOT_OURS = 3
GOOGLE = "com.googleusercontent.apps.44438659992-7kgjeitenc16ssihbtdjbgguch7ju55s"
# The entry that the next version in test_changed_entries_are_merged adds.
NEW_ENTRY = {"protocol": "caramos-help", "allowed_origins": ["https://help.vietnamlinuxfamily.net"]}

# A company's file as caramos-business writes it (browser.rs firefox_policies, serde_json::to_string_pretty and a
# newline): keys sorted in byte order, two spaces, non-ASCII as it is. Without a policies file before, from {}.
COMPANY = """\
{
  "policies": {
    "DNSOverHTTPS": {
      "Enabled": false,
      "Locked": true
    },
    "DisplayBookmarksToolbar": "always",
    "Homepage": {
      "Locked": false,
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
      },
      {
        "name": "Bảo hiểm xã hội",
        "url": "https://dichvucong.baohiemxahoi.gov.vn"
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


def shipped_entries(text: str | None = None) -> list[dict]:
    return json.loads(text if text is not None else SHIPPED.read_text(encoding="utf-8"))["policies"][KEY]


def with_ours(text: str, entries: list[dict] | None = None) -> str:
    """The file after a merge into this one, as the program writes it: our key at the end of the policies."""
    document = json.loads(text)
    document["policies"][KEY] = entries if entries is not None else shipped_entries()
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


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

    def bytes(self, path: str = POLICIES) -> bytes:
        return self.on_disk(path).read_bytes()

    def text(self, path: str = POLICIES) -> str:
        return self.bytes(path).decode("utf-8")

    def run(self, action: str, *, command: tuple[str, ...] = (), **options) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*command, str(PROGRAM), action, "--root", str(self.path)],
            capture_output=True,
            text=True,
            check=False,
            **options,
        )

    def beside(self) -> list[str]:
        """What is in the policies folder apart from the file: a temporary file left behind."""
        folder = self.on_disk(POLICIES).parent
        return sorted(path.name for path in folder.iterdir() if path.name != "policies.json") if folder.is_dir() else []


class ProgramTests(unittest.TestCase):
    """firefox-policies merge|remove --root DIR, by itself."""

    def assert_ran(self, result: subprocess.CompletedProcess[str], status: int = 0) -> None:
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)

    def test_program_is_executable_python(self) -> None:
        self.assertEqual(PROGRAM.read_text(encoding="utf-8").split("\n", 1)[0], "#!/usr/bin/python3 -IB")
        self.assertEqual(PROGRAM.stat().st_mode & 0o777, 0o755)
        self.assertEqual(sha256(SHIPPED.read_bytes()), TODAY_SHA256)

    def test_new_file(self) -> None:
        root = Root(self)
        self.assert_ran(root.run("merge"))
        self.assertEqual(root.bytes(), SHIPPED.read_bytes())
        self.assertEqual(root.on_disk(POLICIES).stat().st_mode & 0o7777, 0o644)
        for folder in ("/etc/firefox", "/etc/firefox/policies"):
            self.assertEqual(root.on_disk(folder).stat().st_mode & 0o7777, 0o755)
        self.assertEqual(root.beside(), [])

    def test_starts_from_mints_distribution_file(self) -> None:
        root = Root(self)
        root.put(DISTRIBUTION, '{"policies": {"DisableAppUpdate": true}}')
        self.assert_ran(root.run("merge"))
        self.assertEqual(root.text(), with_ours('{"policies": {"DisableAppUpdate": true}}'))
        self.assertEqual(root.text(DISTRIBUTION), '{"policies": {"DisableAppUpdate": true}}')

    def test_broken_distribution_file_counts_as_none(self) -> None:
        root = Root(self)
        root.put(DISTRIBUTION, "{,")
        self.assert_ran(root.run("merge"))
        self.assertEqual(root.bytes(), SHIPPED.read_bytes())

    def test_same_rule_as_caramos_ota(self) -> None:
        documents = [
            {},
            {"policies": {}},
            {"policies": {"DisableTelemetry": True}, "version": 2},
            {"policies": {KEY: []}},
            {"policies": {KEY: [{"protocol": "zoommtg", "allowed_origins": ["https://zoom.us"]}]}},
            {"policies": {KEY: [{"protocol": "goa-oauth2", "allowed_origins": ["https://login.live.com"]}]}},
            {"policies": {KEY: [{"protocol": GOOGLE}]}},
            {"policies": {KEY: [{"protocol": "caramos-app", "allowed_origins": "https://x.example"}]}},
            json.loads(SHIPPED.read_text(encoding="utf-8")),
            {"policies": {KEY: ["text", 3, {"protocol": "caramos-app", "allowed_origins": ["https://a.example"]}]}},
        ]
        entries = shipped_entries()
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", OTA_MERGE, str(OTA_PACKAGES)],
            input=json.dumps([documents, entries]),
            capture_output=True,
            text=True,
            check=True,
        )
        expected = json.loads(result.stdout)
        for document, wanted in zip(documents, expected, strict=True):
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
        after = path.stat()
        identity = ("st_ino", "st_mtime_ns", "st_ctime_ns")
        self.assertEqual([getattr(after, name) for name in identity], [getattr(before, name) for name in identity])
        self.assertEqual(root.text(), text)

    def test_other_peoples_json(self) -> None:
        # A BOM, tabs, duplicate keys, numbers that Python writes differently, non-ASCII text and escapes.
        text = (
            '\ufeff{"policies":\t{"Preferences": {"a.b": 1.0, "c": 1e3, "d": -0, "e": 12345678901234567890,'
            ' "f": 0.10, "g": 1E-7},\n\t"Name": "Ti\\u1ebfng Vi\u1ec7t \\ud800 \\"x\\" \\/",'
            ' "Dup": 1, "Dup": 2, "Empty": {}, "List": []}, "policies2": null}'
        )
        root = Root(self)
        root.put(POLICIES, text)
        self.assert_ran(root.run("merge"))
        out = root.text()
        self.assertTrue(out.startswith("\ufeff{\n"), out)
        for form in ('"a.b": 1.0', '"c": 1e3', '"d": -0', '"e": 12345678901234567890', '"f": 0.10', '"g": 1E-7',
                     '"Dup": 1', '"Dup": 2', '"Empty": {}', '"List": []', '"policies2": null'):
            self.assertIn(form, out)
        self.assertIn('"Name": "Tiếng Việt \\ud800 \\"x\\" /"', out)
        # In meaning, everything that is not ours is the same: Python reads duplicate keys as Firefox does, the last.
        before, after = json.loads(text[1:]), json.loads(out[1:])
        self.assertEqual(after["policies"].pop(KEY), shipped_entries())
        self.assertEqual(after, before)
        # And it all goes back at removal.
        self.assert_ran(root.run("remove"))
        self.assertEqual(json.loads(root.text()[1:]), before)

    def test_not_json_left_alone(self) -> None:
        for name, content in (
            ("trailing comma", BROKEN),
            ("not an object", "[1, 2]"),
            ("NaN", '{"policies": {"X": NaN}}'),
            ("not UTF-8", b'{"policies": {"X": "\xff"}}'),
            ("empty", ""),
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
                        # Nothing of ours can be in it: nothing to do.
                        self.assert_ran(result)
                    else:
                        self.assert_ran(result, NOT_OURS)
                        self.assertEqual(
                            result.stdout, f"firefox: {POLICIES} is not a policies file, left as it is\n"
                        )
                    after = path.stat()
                    self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))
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
                    self.assertEqual(result.stdout, f"firefox: {POLICIES} is not a policies file, left as it is\n")
                    self.assertEqual(outside.read_text(encoding="utf-8"), COMPANY)
                    if name == "link inside":
                        self.assertEqual(root.text("/etc/lan-policies.json"), COMPANY)
                    self.assertEqual(sorted(p.name for p in root.outside.iterdir()), ["policies.json"])

    def test_folder_links_stay_inside_the_root(self) -> None:
        # /etc/firefox is a link. An absolute target is the root's own path, as in a chroot; a .. never leads out.
        for target in ("{outside}", "../../../../../../../../{outside}", "/srv/firefox", "../srv/firefox"):
            with self.subTest(target=target):
                root = Root(self)
                outside_policies = root.outside / "policies/policies.json"
                outside_policies.parent.mkdir()
                outside_policies.write_text(COMPANY, encoding="utf-8")
                root.on_disk("/etc").mkdir(parents=True)
                inside = target.startswith(("/srv", "../srv"))
                if inside:
                    root.put("/srv/firefox/policies/policies.json", COMPANY)
                root.on_disk("/etc/firefox").symlink_to(target.format(outside=root.outside))
                for action in ("merge", "remove"):
                    result = root.run(action)
                    if inside or action == "remove":
                        self.assert_ran(result)
                    else:
                        # A link to a place the root does not have: nothing is made through it.
                        self.assert_ran(result, NOT_OURS)
                self.assertEqual(outside_policies.read_text(encoding="utf-8"), COMPANY)
                self.assertEqual(sorted(p.name for p in root.outside.iterdir()), ["policies"])
                if inside:
                    self.assertEqual(root.text("/srv/firefox/policies/policies.json"), COMPANY)
                self.assertTrue(root.on_disk("/etc/firefox").is_symlink())

    def test_mode_and_owner_kept(self) -> None:
        require_tools("fakeroot")
        root = Root(self)
        path = root.put(POLICIES, COMPANY, mode=0o640)
        script = f'chown 4321:4322 "$1" && "$2" merge --root "$3" && stat -c %u:%g:%a "$1"'
        result = subprocess.run(
            ["fakeroot", "sh", "-c", script, "sh", str(path), str(PROGRAM), str(root.path)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assert_ran(result)
        self.assertEqual(result.stdout.splitlines()[-1], "4321:4322:640")
        self.assertEqual(root.text(), with_ours(COMPANY))

    def test_full_disk(self) -> None:
        # A file may not grow beyond 100 bytes: the write fails like on a full disk (Python ignores SIGXFSZ).
        def small_files() -> None:
            resource.setrlimit(resource.RLIMIT_FSIZE, (100, 100))

        for start in ("company", "none"):
            with self.subTest(start=start):
                root = Root(self)
                if start == "company":
                    root.put(POLICIES, COMPANY)
                result = root.run("merge", preexec_fn=small_files)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("firefox:", result.stderr)
                if start == "company":
                    self.assertEqual(root.text(), COMPANY)
                else:
                    self.assertFalse(root.on_disk(POLICIES).exists())
                self.assertEqual(root.beside(), [])
                self.assert_ran(root.run("merge"))
                self.assertEqual(root.text(), with_ours(COMPANY) if start == "company" else SHIPPED.read_text())

    def test_killed_at_any_system_call(self) -> None:
        # SIGKILL on entering the n-th call of each kind that changes something: the file is the old one or the whole
        # new one at every moment, and the next run finishes the work and leaves nothing beside it.
        require_strace()
        calls = ("mkdirat", "write", "fchown", "fchmod", "fsync", "renameat2", "renameat", "rename", "linkat",
                 "unlinkat")
        situations = (
            ("merge", COMPANY, with_ours(COMPANY)),
            ("merge", None, SHIPPED.read_text(encoding="utf-8")),
            ("remove", with_ours(COMPANY), COMPANY),
            ("remove", SHIPPED.read_text(encoding="utf-8"), None),
        )
        kills = 0
        for (action, before, after), call in itertools.product(situations, calls):
            for when in itertools.count(1):
                with self.subTest(action=action, before=before is not None, call=call, when=when):
                    root = Root(self)
                    if before is not None:
                        root.put(POLICIES, before)
                    strace = ("strace", "-f", "-qq", "-o", "/dev/null", "-e", f"trace={call}",
                              "-e", f"inject={call}:signal=SIGKILL:when={when}")
                    result = root.run(action, command=strace)
                    killed = result.returncode in (-signal.SIGKILL, KILLED)
                    path = root.on_disk(POLICIES)
                    now = path.read_text(encoding="utf-8") if path.exists() else None
                    self.assertIn(now, (before, after))
                    if not killed:
                        self.assert_ran(result)
                    self.assert_ran(root.run(action))
                    self.assertEqual(root.text() if path.exists() else None, after)
                    self.assertEqual(root.beside(), [])
                    if after is None:
                        self.assertFalse(root.on_disk("/etc/firefox").exists())
                    else:
                        self.assertEqual(path.stat().st_mode & 0o777, 0o644)
                if not killed:
                    break
                kills += 1
        self.assertGreater(kills, 10)

    def test_replaced_between_reading_and_writing(self) -> None:
        # An administrator (or caramos-business) puts a new file in place while the program works: its content is
        # merged, not overwritten with the one read before.
        program = load_program()
        root = Root(self)
        root.put(POLICIES, COMPANY)
        newer = COMPANY.replace('"Locked": false', '"Locked": true')
        real_fsync = os.fsync
        replaced = []

        def replace_once(fd: int) -> None:
            if not replaced:
                replaced.append(True)
                root.put("/etc/firefox/policies/admin.tmp", newer)
                os.rename(root.on_disk("/etc/firefox/policies/admin.tmp"), root.on_disk(POLICIES))
            real_fsync(fd)

        with mock.patch.object(program.os, "fsync", side_effect=replace_once):
            status = program.main(["merge", "--root", str(root.path)])
        self.assertEqual(status, 0)
        self.assertEqual(replaced, [True])
        self.assertEqual(root.text(), with_ours(newer))
        self.assertEqual(root.beside(), [])

    def test_leftover_temporary_link_not_followed(self) -> None:
        # A kill left the temporary name behind, and something made it a link: it is removed, never written through.
        root = Root(self)
        root.put(POLICIES, COMPANY)
        target = root.outside / "victim"
        target.write_text("victim\n", encoding="utf-8")
        root.on_disk(POLICIES + ".caramos-new").symlink_to(target)
        self.assert_ran(root.run("merge"))
        self.assertEqual(target.read_text(encoding="utf-8"), "victim\n")
        self.assertEqual(root.text(), with_ours(COMPANY))
        self.assertEqual(root.beside(), [])

    def test_remove_rules(self) -> None:
        ours = shipped_entries()
        admin_entry = {"protocol": "zoommtg", "allowed_origins": ["https://zoom.us"]}
        shared = {"protocol": "goa-oauth2", "allowed_origins": ["https://login.live.com", "https://mine.example"]}
        cases = (
            # (before, after): None means no file.
            ({"policies": {KEY: ours}}, None),
            ({"policies": {KEY: ours}, "comment": "x"}, {"policies": {}, "comment": "x"}),
            ({"policies": {KEY: [*ours, admin_entry]}}, {"policies": {KEY: [admin_entry]}}),
            ({"policies": {KEY: [ours[0], shared]}}, {"policies": {KEY: [{**shared, "allowed_origins":
                                                                          ["https://mine.example"]}]}}),
            ({"policies": {KEY: ours, "DisableTelemetry": True}}, {"policies": {"DisableTelemetry": True}}),
            ({"policies": {"DisableTelemetry": True}}, {"policies": {"DisableTelemetry": True}}),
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
        self.assert_ran(root.run("merge"))
        self.assert_ran(root.run("remove"))
        self.assertFalse(root.on_disk("/etc/firefox/policies").exists())
        self.assertEqual(root.text("/etc/firefox/syspref.js"), "// Mint\n")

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
        more = json.loads(SHIPPED.read_text(encoding="utf-8"))
        more["policies"][KEY].append(NEW_ENTRY)
        cls.v3 = cls.ours("3", json.dumps(more, indent=2) + "\n")

    @classmethod
    def ours(cls, version: str, shipped: str | None = None) -> Path:
        files = {
            "/usr/share/caramos/firefox/policies.json": shipped or SHIPPED.read_text(encoding="utf-8"),
            "/usr/libexec/caramos/firefox-policies": (PROGRAM.read_text(encoding="utf-8"), 0o755),
        }
        areas = {path.name: path.read_text(encoding="utf-8") for path in sorted(AREA.glob("45-firefox.*"))}
        return composed_deb(cls.debs, PACKAGE, files, version=version, areas=areas)

    def new_root(self, *, traced: bool = False) -> FakeRoot:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-firefox-fakeroot-")
        self.addCleanup(tmp.cleanup)
        root = FakeRoot(Path(tmp.name), traced=traced)
        self.addCleanup(root.close)
        root.mint()
        return root

    def assert_ok(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def exists(self, root: FakeRoot, path: str) -> bool:
        return os.path.lexists(root.base / path.lstrip("/"))

    def state(self, root: FakeRoot) -> str | None:
        return root.read(STATE) if self.exists(root, STATE) else None

    def assert_gone(self, root: FakeRoot) -> None:
        """Nothing of ours is left: no policies folder, no state file, no /var/lib/caramos."""
        for path in ("/etc/firefox", "/var/lib/caramos"):
            self.assertFalse(self.exists(root, path), path)

    def assert_nothing_beside(self, root: FakeRoot) -> None:
        folder = root.base / "etc/firefox/policies"
        if folder.is_dir():
            self.assertEqual(sorted(path.name for path in folder.iterdir()), ["policies.json"])
        folder = root.base / "var/lib/caramos"
        if folder.is_dir():
            self.assertEqual(sorted(path.name for path in folder.iterdir()), ["firefox-policies"])


class PackageTests(PackageCase):
    def test_company_policies_survive(self) -> None:
        root = self.new_root(traced=True)
        root.write(POLICIES, COMPANY)
        # Install: our entries at the end, every byte of the company's as it was; stdin is closed and nobody is asked.
        self.assert_ok(root.dpkg(*FakeRoot.UNATTENDED, "--install", str(self.v1)))
        merged = with_ours(COMPANY)
        self.assertEqual(root.read(POLICIES), merged)
        self.assertEqual(self.state(root), TODAY_SHA256 + "\n")
        # Not a conffile: dpkg never asks about it.
        conffiles = subprocess.run(
            ["dpkg-query", f"--admindir={root.admindir}", "-W", "-f", "${Conffiles}", PACKAGE],
            capture_output=True, text=True, check=True,
        ).stdout
        self.assertEqual(conffiles.strip(), "")
        # Upgrade with the same entries: not written at all.
        before = (root.base / POLICIES.lstrip("/")).stat()
        self.assert_ok(root.dpkg(*FakeRoot.UNATTENDED, "--install", str(self.v2)))
        after = (root.base / POLICIES.lstrip("/")).stat()
        self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))
        # Removal: the company's file byte for byte.
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(root.read(POLICIES), COMPANY)
        self.assertFalse(self.exists(root, "/var/lib/caramos"))
        self.assert_ok(root.dpkg("--purge", PACKAGE))
        self.assertEqual(root.read(POLICIES), COMPANY)

    def test_new_machine_gets_the_shipped_file(self) -> None:
        root = self.new_root(traced=True)
        result = root.install(self.v1)
        self.assertEqual(sha256((root.base / POLICIES.lstrip("/")).read_bytes()), TODAY_SHA256, result.stdout)
        self.assertEqual(self.state(root), TODAY_SHA256 + "\n")
        self.assert_nothing_beside(root)

    def test_1x_machine_changes_nothing(self) -> None:
        # A 1.x machine has the file the migrations wrote: the merge finds its entries.
        root = self.new_root()
        root.write(POLICIES, SHIPPED.read_text(encoding="utf-8"))
        before = (root.base / POLICIES.lstrip("/")).stat()
        root.install(self.v1)
        after = (root.base / POLICIES.lstrip("/")).stat()
        self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))
        self.assertEqual(self.state(root), TODAY_SHA256 + "\n")

    def test_entry_taken_out_stays_out(self) -> None:
        root = self.new_root()
        root.install(self.v1)
        document = json.loads(root.read(POLICIES))
        document["policies"][KEY] = [entry for entry in document["policies"][KEY] if entry["protocol"] != "goa-oauth2"]
        taken_out = json.dumps(document, indent=4) + "\n"
        root.write(POLICIES, taken_out)
        root.install(self.v2)
        self.assertEqual(root.read(POLICIES), taken_out)
        # Reinstalling the same version, and `--configure -a`, change nothing either.
        root.install(self.v2)
        self.assert_ok(root.dpkg("--configure", "-a"))
        self.assertEqual(root.read(POLICIES), taken_out)

    def test_changed_entries_are_merged(self) -> None:
        root = self.new_root()
        root.write(POLICIES, COMPANY)
        root.install(self.v1)
        root.install(self.v3)
        self.assertEqual(root.read(POLICIES), with_ours(COMPANY, [*shipped_entries(), NEW_ENTRY]))
        self.assertNotEqual(self.state(root), TODAY_SHA256 + "\n")
        self.assertEqual(self.state(root), sha256((root.base / "usr/share/caramos/firefox/policies.json").read_bytes())
                         + "\n")
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(root.read(POLICIES), COMPANY)

    def test_broken_file_left(self) -> None:
        root = self.new_root()
        root.write(POLICIES, BROKEN)
        result = root.install(self.v1)
        self.assertIn(f"firefox: {POLICIES} is not a policies file, left as it is", result.stdout)
        self.assertEqual(root.read(POLICIES), BROKEN)
        self.assertIsNone(self.state(root))
        self.assertEqual(root.status(PACKAGE), "ii")
        # Repaired by hand; the next version brings our entries, with the same ones as before.
        repaired = BROKEN.replace("true,", "true")
        root.write(POLICIES, repaired)
        root.install(self.v2)
        self.assertEqual(root.read(POLICIES), with_ours(repaired))
        self.assertEqual(self.state(root), TODAY_SHA256 + "\n")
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
        self.assertIn(f"firefox: {POLICIES} is not a policies file, left as it is", result.stdout)
        self.assertEqual((os.readlink(link), root.read("/etc/lan-policies.json")), ("/etc/lan-policies.json", COMPANY))
        self.assertIsNone(self.state(root))
        self.assert_ok(root.dpkg("--purge", PACKAGE))
        self.assertEqual(os.readlink(link), "/etc/lan-policies.json")

    def test_removed_leaves_no_folder(self) -> None:
        root = self.new_root(traced=True)
        root.install(self.v1)
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assert_gone(root)
        self.assert_ok(root.dpkg("--purge", PACKAGE))
        self.assert_gone(root)

    def test_others_in_var_lib_caramos_stay(self) -> None:
        root = self.new_root()
        root.write("/var/lib/caramos/boot-files", "x\n")
        root.install(self.v1)
        self.assert_ok(root.dpkg("--purge", PACKAGE))
        self.assertTrue((root.base / "var/lib/caramos").is_dir())
        self.assertEqual(sorted(p.name for p in (root.base / "var/lib/caramos").iterdir()), ["boot-files"])

    def test_removed_then_installed_again(self) -> None:
        root = self.new_root()
        root.write(POLICIES, COMPANY)
        root.install(self.v1)
        # An administrator takes an entry out; after a removal and a new install the entries are back.
        document = json.loads(root.read(POLICIES))
        del document["policies"][KEY][0]
        root.write(POLICIES, json.dumps(document, indent=2, ensure_ascii=False) + "\n")
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(root.read(POLICIES), COMPANY)
        root.install(self.v1)
        self.assertEqual(root.read(POLICIES), with_ours(COMPANY))

    def test_program_failure_fails_the_script(self) -> None:
        # Any other exit status than 0 and 3 (here: the folder cannot be written) fails the postinst; dpkg
        # --configure -a finishes once the cause is gone.
        root = self.new_root()
        folder = root.base / "etc/firefox/policies"
        folder.mkdir(parents=True)
        folder.chmod(0o555)
        self.addCleanup(folder.chmod, 0o755)
        result = root.dpkg("--install", str(self.v1))
        self.assertNotEqual(result.returncode, 0)
        self.assertIsNone(self.state(root))
        folder.chmod(0o755)
        self.assert_ok(root.dpkg("--configure", "-a"))
        self.assertEqual(sha256((root.base / POLICIES.lstrip("/")).read_bytes()), TODAY_SHA256)
        self.assertEqual(self.state(root), TODAY_SHA256 + "\n")

    def test_failed_removal_leaves_the_package_whole(self) -> None:
        # The program fails in the prerm (the folder cannot be written): dpkg calls postinst abort-remove, which finds
        # the state file gone and merges again, so the installed package has its entries and its state.
        root = self.new_root()
        root.write(POLICIES, COMPANY)
        root.install(self.v1)
        folder = root.base / "etc/firefox/policies"
        folder.chmod(0o555)
        self.addCleanup(folder.chmod, 0o755)
        result = root.dpkg("--remove", PACKAGE)
        self.assertNotEqual(result.returncode, 0)
        # Still installed ("ri": only the wish to remove it is left).
        self.assertEqual(root.status(PACKAGE), "ri")
        self.assertEqual(root.read(POLICIES), with_ours(COMPANY))
        self.assertEqual(self.state(root), TODAY_SHA256 + "\n")
        folder.chmod(0o755)
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(root.read(POLICIES), COMPANY)


class SweepTests(PackageCase):
    """Install, upgrade, removal and purge, killed before every counted command, and failed at every point."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.f1 = failpoints(cls.v1, cls.debs)
        cls.f3 = failpoints(cls.v3, cls.debs)

    def whole(self, root: FakeRoot, *allowed: str | None) -> None:
        """The policies file is one of the allowed contents (None: no file), and nothing lies beside it."""
        now = root.read(POLICIES) if self.exists(root, POLICIES) else None
        self.assertIn(now, allowed)

    def consistent(self, root: FakeRoot) -> None:
        """A state file says the entries are merged."""
        if self.state(root) is not None:
            document = json.loads(root.read(POLICIES))
            protocols = [entry.get("protocol") for entry in document.get("policies", {}).get(KEY, [])]
            for entry in shipped_entries():
                self.assertIn(entry["protocol"], protocols, "a state file, but not our entries")

    def sweep(self, prepare, act, finish, *allowed: str | None) -> None:
        """For kill_at = 1, 2, ...: prepare a root, act with the kill, check the file, finish, check the end. Ends at
        the first call that is not killed; at least one is."""
        kills = 0
        for kill_at in itertools.count(1):
            with self.subTest(kill_at=kill_at):
                root = prepare()
                result = act(root, kill_at)
                self.whole(root, *allowed)
                self.consistent(root)
                finish(root)
                self.assert_nothing_beside(root)
            if result.returncode != KILLED:
                self.assert_ok(result)
                break
            kills += 1
        self.assertGreater(kills, 0)

    def company_root(self) -> FakeRoot:
        root = self.new_root()
        root.write(POLICIES, COMPANY)
        return root

    def installed_root(self, deb: Path | None = None) -> FakeRoot:
        root = self.company_root()
        root.install(deb or self.f1)
        return root

    def version(self, root: FakeRoot) -> str:
        command = ["dpkg-query", f"--admindir={root.admindir}", "-W", "-f", "${Version}", PACKAGE]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout

    def finish_install(self, root: FakeRoot, deb: Path, entries: list[dict]) -> None:
        self.assert_ok(root.dpkg("--configure", "-a"))
        # Killed before the unpack was over, or an upgrade that failed and went back to the old version.
        if root.status(PACKAGE) != "ii" or self.version(root) != deb.name.split("_")[1].split("-")[0]:
            self.assert_ok(root.dpkg("--install", str(deb)))
        self.assertEqual(root.read(POLICIES), with_ours(COMPANY, entries))
        self.consistent(root)
        self.assertIsNotNone(self.state(root))

    def finish_removal(self, root: FakeRoot, action: str) -> None:
        self.assert_ok(root.dpkg(action, PACKAGE))
        self.assertEqual(root.read(POLICIES), COMPANY)
        self.assertFalse(self.exists(root, "/var/lib/caramos"))

    def test_install_killed_anywhere(self) -> None:
        self.sweep(
            self.company_root,
            lambda root, n: root.dpkg("--install", str(self.f1), kill_at=n),
            lambda root: self.finish_install(root, self.f1, shipped_entries()),
            COMPANY,
            with_ours(COMPANY),
        )

    def test_upgrade_killed_anywhere(self) -> None:
        entries = [*shipped_entries(), NEW_ENTRY]
        self.sweep(
            self.installed_root,
            lambda root, n: root.dpkg("--install", str(self.f3), kill_at=n),
            lambda root: self.finish_install(root, self.f3, entries),
            with_ours(COMPANY),
            with_ours(COMPANY, entries),
        )

    def test_removal_killed_anywhere(self) -> None:
        def finish(root: FakeRoot) -> None:
            # A twin goes on with `--configure -a` instead: the package works again, its entries there.
            twin = self.installed_root()
            self.assert_ok(twin.dpkg("--configure", "-a"))
            self.consistent(twin)
            self.finish_removal(root, "--remove")

        self.sweep(
            self.installed_root,
            lambda root, n: root.dpkg("--remove", PACKAGE, kill_at=n),
            finish,
            with_ours(COMPANY),
            COMPANY,
        )

    def test_removal_killed_then_configured(self) -> None:
        kills = 0
        for kill_at in itertools.count(1):
            with self.subTest(kill_at=kill_at):
                root = self.installed_root()
                result = root.dpkg("--remove", PACKAGE, kill_at=kill_at)
                self.assert_ok(root.dpkg("--configure", "-a"))
                # Still installed after a cut removal ("ri" or "ii"): the state file and the entries agree.
                self.consistent(root)
                if root.status(PACKAGE) == "ii":
                    self.assertEqual(root.read(POLICIES), with_ours(COMPANY))
                    self.assertIsNotNone(self.state(root))
            if result.returncode != KILLED:
                break
            kills += 1
        self.assertGreater(kills, 0)

    def test_purge_killed_anywhere(self) -> None:
        self.sweep(
            self.installed_root,
            lambda root, n: root.dpkg("--purge", PACKAGE, kill_at=n),
            lambda root: self.finish_removal(root, "--purge"),
            with_ours(COMPANY),
            COMPANY,
        )

    def test_install_and_upgrade_fail_anywhere(self) -> None:
        for fail_at in ("preinst", "kill", "unpack", "postinst"):
            with self.subTest(fail_at=fail_at, step="install"):
                root = self.company_root()
                result = root.dpkg("--install", str(self.f1), fail_at=fail_at)
                self.assertNotEqual(result.returncode, 0)
                self.whole(root, COMPANY, with_ours(COMPANY))
                self.consistent(root)
                self.finish_install(root, self.f1, shipped_entries())
            with self.subTest(fail_at=fail_at, step="upgrade"):
                entries = [*shipped_entries(), NEW_ENTRY]
                root = self.installed_root()
                result = root.dpkg("--install", str(self.f3), fail_at=fail_at)
                self.assertNotEqual(result.returncode, 0)
                self.whole(root, with_ours(COMPANY), with_ours(COMPANY, entries))
                self.consistent(root)
                self.finish_install(root, self.f3, entries)
                self.finish_removal(root, "--purge")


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
        self.assertEqual(root.read(STATE), TODAY_SHA256 + "\n")
        program = root.base / "usr/libexec/caramos/firefox-policies"
        self.assertEqual(program.stat().st_mode & 0o7777, 0o755)
        self.assert_removed(root)

    def assert_removed(self, root: FakeRoot) -> None:
        result = root.dpkg("--purge", PACKAGE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for path in ("etc/firefox", "var/lib/caramos/firefox-policies"):
            self.assertFalse(os.path.lexists(root.base / path), path)


if __name__ == "__main__":
    unittest.main()
