"""releases, observe, replay_inside and replay: every released caramos-ota over the seed of an ISO, and what CaramOS had
written after each (docs/caramos-1.7-packages/plan-phase-2b.md, Task 7).

Most tests run without Docker: the releases are small fakes with an engine of a few lines, and the machine is a folder.
DockerTests run the container with the real engine of this checkout and fake migrations. They need Docker, and the
network once for the image; without Docker they are skipped, and with CARAMOS_REPLAY_TEST=1 (the workflow
adoption-tables.yml) they fail instead.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from collections.abc import Collection
from pathlib import Path
from typing import Any
from unittest import mock

from adoption import iso_seed, observe, releases, replay, replay_inside, seed_pack

from .support import require_tools

PACKAGE = "packages/caramos-ota"
MODULES = "usr/lib/python3/dist-packages"
MIGRATIONS = f"{MODULES}/caramos_ota_update/migrations"
# A MigrationRunner as every release has one, as far as the replay touches it. Its migrations write below the folder
# FAKE_ROOT, in place of /.
ENGINE = {
    f"{MODULES}/caramos_ota/__init__.py": "",
    f"{MODULES}/caramos_ota_update/__init__.py": "",
    f"{MODULES}/caramos_ota_update/context.py": """
        class MigrationContext:
            def log(self, message):
                print(message)
    """,
    f"{MODULES}/caramos_ota_update/runner.py": """
        import importlib.util, json, os
        from pathlib import Path

        ROOT = Path(os.environ["FAKE_ROOT"])
        LEDGER = ROOT / "var/lib/caramos-ota/migrations.json"

        class Migration:
            def __init__(self, folder):
                self.migration_id = folder.name
                spec = importlib.util.spec_from_file_location(folder.name, folder / "migration.py")
                self.module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(self.module)

        class MigrationRunner:
            def __init__(self, *, context):
                self.context = context

            def run(self, *, current_version, target_version):
                ledger = json.loads(LEDGER.read_text())
                done = {entry["id"] for entry in ledger["applied_migrations"]}
                for file in sorted((Path(__file__).parent / "migrations").glob("*/migration.py")):
                    if file.parent.name not in done:
                        migration = Migration(file.parent)
                        self._run_one(migration)
                        ledger["applied_migrations"].append({"id": migration.migration_id})
                        LEDGER.write_text(json.dumps(ledger))
                (ROOT / "etc/caramos-release").write_text(f'VERSION="{target_version}"\\n')

            def _run_one(self, migration):
                try:
                    migration.module.run(self.context)
                except Exception as error:
                    raise RuntimeError(f"migration {migration.migration_id} failed: {error}") from error
    """,
}
WRITE = """
    import os
    from pathlib import Path
    def run(context):
        path = Path(os.environ.get("FAKE_ROOT", "/"), {path!r})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text({text!r})
        context.log("wrote it")
"""


def sha256(content: str | bytes) -> str:
    return hashlib.sha256(content.encode() if isinstance(content, str) else content).hexdigest()


def write(root: Path, files: dict[str, str | bytes]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(textwrap.dedent(content).encode() if isinstance(content, str) else content)


def writes(path: str, text: str) -> str:
    """A migration that writes one file."""
    return textwrap.dedent(WRITE).format(path=path.lstrip("/"), text=text)


def need(*tools: str) -> None:
    """Skip without these tools; the workflow of the tables must not (CARAMOS_REPLAY_TEST=1)."""
    missing = [tool for tool in tools if shutil.which(tool) is None]
    if missing and os.environ.get("CARAMOS_REPLAY_TEST"):
        raise AssertionError(f"not installed: {', '.join(missing)}")
    if missing:
        raise unittest.SkipTest(f"not installed: {', '.join(missing)}")


class TempDirTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="replay-test-"))
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)


class Repository:
    """A small git repository with a packages/caramos-ota."""

    def __init__(self, folder: Path) -> None:
        require_tools("git")
        self.folder = folder
        self.git("init", "--quiet", "--initial-branch", "main", str(folder), here=False)
        self.commits = 0

    def git(self, *arguments: str, here: bool = True) -> str:
        environment = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
                       **{f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
                          for what, value in (("NAME", "t"), ("EMAIL", "t@t"))}}
        where = ["-C", str(self.folder)] if here else []
        return subprocess.run(["git", *where, *arguments], check=True, capture_output=True, text=True,
                              env=environment).stdout.strip()

    def tree(self, version: str, migrations: dict[str, str] | None = None, files: dict[str, str | bytes] | None = None,
             install: str = "") -> None:
        """Make the working tree a release: this version, these migrations, these other files."""
        package = self.folder / PACKAGE
        shutil.rmtree(package, ignore_errors=True)
        write(package, {
            **ENGINE, "debian/changelog": f"caramos-ota ({version}) noble; urgency=medium\n\n  * x\n",
            "debian/install": f"{MODULES}/caramos_ota {MODULES}/\n{MODULES}/caramos_ota_update {MODULES}/\n{install}",
            f"{MODULES}/caramos_ota/release_metadata.py": f'PRODUCT_VERSION = "{version.split("-")[0]}"\n',
            **{f"{MIGRATIONS}/{name}/migration.py": code for name, code in (migrations or {}).items()},
            **(files or {}),
        })

    def commit(self, *arguments: Any, tag: str = "", **options: Any) -> str:
        if arguments:
            self.tree(*arguments, **options)
        self.commits += 1
        self.git("add", "--all")
        self.git("commit", "--quiet", "--allow-empty", "--message", f"commit {self.commits}")
        if tag:
            self.git("tag", tag)
        return self.git("rev-parse", "HEAD")


class ReleasesTests(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.repository = Repository(self.work / "repo")

    def test_releases_from_git(self) -> None:
        one = {"20260101000000_one": writes("/etc/a", "1\n")}
        two = {**one, "20260102000000_two": writes("/etc/b", "2\n")}
        commit = self.repository.commit
        commit("1.0-0caramos1", one)
        tagged = commit("1.0-0caramos1", two, tag="ota-1.0")
        commit("1.0-0caramos1", {})
        first = commit("1.1-0caramos1", one)
        commit()
        last = commit("1.1-0caramos1", two)
        commit("1.2-0caramos1", two)
        self.assertEqual(releases.from_git(self.repository.folder), [
            releases.Release("1.0", tagged), releases.Release("1.1", first), releases.Release("1.1", last),
        ])

    def test_same_migrations_are_one_release(self) -> None:
        first = self.repository.commit("1.1-0caramos1", {"a": "x"})
        self.repository.commit("1.1-0caramos1", {"a": "x"}, {"README": "another file\n"})
        self.repository.commit("1.2-0caramos1")
        self.assertEqual(releases.from_git(self.repository.folder), [releases.Release("1.1", first)])

    def test_the_branch_itself_is_no_release(self) -> None:
        # What HEAD has without a tag: its commits change with every rebase, and the replay runs the checkout anyway.
        self.repository.commit("1.1-0caramos1", {"a": "x"})
        self.repository.commit("1.1-0caramos1", {"a": "y"})
        self.assertEqual(releases.from_git(self.repository.folder), [])
        tagged = self.repository.commit("1.1-0caramos1", {"a": "z"}, tag="v1.1")
        self.assertEqual(releases.from_git(self.repository.folder), [releases.Release("1.1", tagged)])

    def test_rebuilds_and_order(self) -> None:
        versions = ("1.5.10-0caramos1", "1.5.2-0caramos1", "1.5.2-0caramos10", "1.5.2-0caramos9", "1.5.2.1-0caramos1")
        for number, version in enumerate(versions):
            self.repository.commit(version, {str(number): "x"})
        self.repository.commit("9-0caramos1")
        found = [release.version for release in releases.from_git(self.repository.folder)]
        self.assertEqual(found, ["1.5.2", "1.5.2-0caramos9", "1.5.2-0caramos10", "1.5.2.1", "1.5.10"])

    def test_a_shallow_clone_is_refused(self) -> None:
        self.repository.commit("1.0-0caramos1")
        self.repository.commit("1.1-0caramos1")
        self.repository.git("clone", "--quiet", "--depth", "1", f"file://{self.repository.folder}",
                            str(self.work / "shallow"), here=False)
        with self.assertRaisesRegex(RuntimeError, "shallow"):
            releases.from_git(self.work / "shallow")

    def test_export(self) -> None:
        package = self.repository.folder / PACKAGE
        self.repository.tree("1.0-0caramos1", {"a": "x"}, {"usr/bin/tool": "#!/bin/sh\n", "usr/copy": "#!/bin/sh\n"})
        (package / "usr/bin/tool").chmod(0o755)
        (package / "usr/link").symlink_to("bin/tool")
        commit = self.repository.commit()
        (package / "usr/copy").unlink()
        write(package, {"usr/new": "not in git yet\n"})
        releases.export(self.repository.folder, commit, self.work / "one", self.work / "store")
        releases.export(self.repository.folder, commit, self.work / "two", self.work / "store")
        releases.export_working_tree(self.repository.folder, self.work / "branch")
        for name in ("one", "two"):
            self.assertEqual((self.work / name / "usr/copy").read_text(), "#!/bin/sh\n")
            self.assertEqual((self.work / name / "usr/copy").stat().st_mode & 0o777, 0o644)
        self.assertTrue((self.work / "one/usr/copy").samefile(self.work / "two/usr/copy"))  # little more than one tree
        self.assertFalse((self.work / "branch/usr/copy").exists())
        self.assertEqual((self.work / "branch/usr/new").read_text(), "not in git yet\n")
        for name in ("one", "branch"):
            self.assertEqual((self.work / name / "usr/bin/tool").stat().st_mode & 0o777, 0o755)
            self.assertEqual(os.readlink(self.work / name / "usr/link"), "bin/tool")

    def test_the_committed_list(self) -> None:
        known = releases.read()
        self.assertEqual([release.version for release in known],
                         sorted((release.version for release in known), key=releases.version_key))
        self.assertLessEqual({"1.0.10", "1.3.4", "1.5.2-0caramos4", "1.5.4", "1.5.4.12"},
                             {release.version for release in known})
        self.assertEqual(releases.RELEASES.read_text(), releases.as_text(known))


class ObserveTests(TempDirTestCase):
    def state(self, takeover: Collection[str] = (), leftovers: Collection[str] = (), **options: Any) -> dict[str, str]:
        return observe.system_state(takeover, leftovers, root=self.work, **options)

    def test_state_lists_tracked_files_only(self) -> None:
        write(self.work, {
            "etc/one.conf": "one\n", "etc/other.conf": "x\n", "etc/folder/deep/file": "deep\n",
            "usr/share/themes/CaramOS/theme.css": "x\n", "usr/share/cinnamon/applets/weather@mockturtl/icons/a": "x\n",
            "usr/share/cinnamon/applets/weather@mockturtl/po/vi.po": "po\n", "etc/hostname": "somebody\n",
            "etc/folder/__pycache__/a.pyc": "x\n", "etc/veyon/keys/private/key": "secret\n",
        })
        self.assertEqual(self.state([
            "/etc/one.conf", "/etc/missing", "/etc/folder/", "/usr/share/themes/CaramOS", "/etc/hostname",
            "/usr/share/cinnamon/applets/weather@mockturtl", "/etc/veyon/keys",
        ]), {
            "/etc/folder/deep/file": sha256("deep\n"), "/etc/one.conf": sha256("one\n"),
            "/usr/share/cinnamon/applets/weather@mockturtl/po/vi.po": sha256("po\n"),
        })

    def test_leftover_in_a_bulk_folder_is_read(self) -> None:
        # Never its content: the pack has none of a picture. The state has the checksum that the seed's index has.
        picture = "/usr/share/plymouth/themes/caramos/animation-0002.png"
        write(self.work, {picture[1:]: f"{seed_pack.STAND_IN}{sha256(b'PNG')}\n",
                          "usr/share/plymouth/themes/caramos/other.png": "x\n"})
        self.assertEqual(self.state([picture]), {})
        self.assertEqual(self.state([], [picture]), {picture: sha256(b"PNG")})

    def test_stand_in_counts_as_its_original(self) -> None:
        write(self.work, {"a.png": f"{seed_pack.STAND_IN}{sha256(b'PNG')}\n", "real": "real\n",
                          "talks-about-one": f"see {seed_pack.STAND_IN}{sha256(b'PNG')}\n"})
        shutil.copy(self.work / "a.png", self.work / "copy.png")
        self.assertEqual([observe.checksum(self.work / name) for name in ("a.png", "copy.png")], [sha256(b"PNG")] * 2)
        with (self.work / "copy.png").open("a") as file:
            file.write("changed\n")
        for name in ("copy.png", "real", "talks-about-one"):
            self.assertEqual(observe.checksum(self.work / name), sha256((self.work / name).read_bytes()))

    def test_link_checksum(self) -> None:
        write(self.work, {"etc/file": "content\n"})
        for name, target in (("link", "file"), ("dangling", "../nowhere")):
            (self.work / "etc" / name).symlink_to(target)
            self.assertEqual(self.state([f"/etc/{name}"]), {f"/etc/{name}": sha256(target)})

    def test_the_containers_own_program_is_nobodys(self) -> None:
        # unpack() leaves a program that is there; until a migration changes it, it says nothing about the machine.
        write(self.work, {"usr/bin/tool": "the container's\n"})
        kept = {"/usr/bin/tool": sha256("the container's\n")}
        self.assertEqual(self.state(["/usr/bin/tool"], kept=kept), {})
        write(self.work, {"usr/bin/tool": "a migration's\n"})
        self.assertEqual(self.state(["/usr/bin/tool"], kept=kept), {"/usr/bin/tool": sha256("a migration's\n")})

    def test_gvariant_text_kept(self) -> None:
        self.assertEqual(observe.keyfile_values(
            "[/]\ntop=1\n\n[org/x]\nnumber=uint32 5\nempty=@as []\n# a=comment\ntext='a=b [c]'\n[org/x/sub]\nb=true\n"
        ), {"/top": "1", "/org/x/number": "uint32 5", "/org/x/empty": "@as []", "/org/x/text": "'a=b [c]'",
            "/org/x/sub/b": "true"})

    def test_account_and_system_apart(self) -> None:
        need("dconf", "gsettings", "glib-compile-schemas")
        write(self.work, {
            "etc/dconf/profile/user": "user-db:user\nsystem-db:local\n",
            "etc/dconf/db/local.d/00": "[org/caramos/test]\nnumber=uint32 5\n[org/caramos/slot0]\nname='slot'\n",
            "own.d/00": "[org/caramos/test]\nmine=@as []\n",
            "usr/share/glib-2.0/schemas/org.caramos.test.gschema.xml": """\
                <schemalist><schema id="org.caramos.test" path="/org/caramos/test/">
                <key name="number" type="u"><default>1</default></key>
                <key name="mine" type="as"><default>['x']</default></key>
                <key name="face" type="s"><default>'Mint'</default></key>
                <key name="plain" type="s"><default>'upstream'</default></key>
                </schema></schemalist>""",
            "usr/share/glib-2.0/schemas/99_caramos.gschema.override":
                "[org.caramos.test]\nface='CaramOS'\n[org.caramos.test:XFCE]\nface='CaramOS on Xfce'\n",
        })
        (self.work / "home/.config/dconf").mkdir(parents=True)
        for database, folder in (("etc/dconf/db/local", "etc/dconf/db/local.d"), ("home/.config/dconf/user", "own.d")):
            subprocess.run(["dconf", "compile", str(self.work / database), str(self.work / folder)], check=True)
        subprocess.run(["glib-compile-schemas", str(self.work / observe.SCHEMAS)], check=True)
        settings = observe.settings_state([observe.Account(self.work / "home")], root=self.work)
        self.assertEqual(settings.account["dconf"], {"/org/caramos/test/mine": ["@as []"]})
        ours = {path: values for path, values in settings.system["dconf"].items() if "caramos" in path}
        self.assertEqual(ours, {
            "/org/caramos/slot0/name": ["'slot'"], "/org/caramos/test/number": ["uint32 5"],
            "/org/caramos/test/face": ["'CaramOS on Xfce'", "'CaramOS'"],
        })
        everything = observe.system_settings(root=self.work, every_key=True)["dconf"]
        self.assertEqual(everything["/org/caramos/test/plain"], ["'upstream'"])

    def test_xfconf_array_form(self) -> None:
        channel = self.work / "xfce4-panel.xml"
        channel.write_text("""<?xml version="1.0" encoding="UTF-8"?>
            <channel name="xfce4-panel" version="1.0">
              <property name="panels" type="array">
                <value type="int" value="1"/><value type="int" value="2"/>
                <property name="panel-1" type="empty">
                  <property name="size" type="uint" value="48"/>
                  <property name="&lt;Super&gt;v" type="string" value="a b"/>
                </property>
              </property>
            </channel>""")
        self.assertEqual(observe.channel_values(channel), {
            "/panels": ["array", [["int", "1"], ["int", "2"]]], "/panels/panel-1/size": ["uint", "48"],
            "/panels/panel-1/<Super>v": ["string", "a b"],
        })

    def test_xfce_defaults_come_from_the_first_folder(self) -> None:
        def channel(**values: str) -> str:
            properties = "".join(f'<property name="{name}" type="string" value="{value}"/>'
                                 for name, value in values.items())
            return f'<channel name="xfwm4" version="1.0">{properties}</channel>'

        write(self.work, {
            f"usr/share/mint-artwork/xfce/{observe.CHANNELS}/xfwm4.xml": channel(theme="Mint", other="Mint"),
            f"etc/xdg/caramos-xfce/{observe.CHANNELS}/xfwm4.xml": channel(theme="CaramOS"),
            "etc/xdg/caramos-xfce/xfce4/panel/whiskermenu-1.rc": "# a comment\nfavorites=a,b\n",
        })
        (self.work / "etc/xdg/xdg-xfce").symlink_to("../../usr/share/mint-artwork/xfce")
        settings = observe.system_settings(root=self.work)
        self.assertEqual(settings["xfconf"], {
            "xfwm4": {"/theme": [["string", "CaramOS"]], "/other": [["string", "Mint"]]}})
        self.assertEqual(settings["ini"], {".config/xfce4/panel/whiskermenu-1.rc": {"": {"favorites": ["a,b"]}}})

    def test_ini_files_and_checksums_of_a_home(self) -> None:
        write(self.work, {
            ".config/fcitx5/profile": "[Groups/0]\nName=Default\n", ".config/app/a.rc": "a=1\na=2\n",
            ".bashrc": "a=1\nif true; then\n", "Desktop/x.png": b"\xff\xfe",
            ".cache/x": "x\n", ".config/dconf/other": "x\n", "Desktop/x.desktop": "[Desktop Entry]\nName=x\n",
        })
        found = observe.account_settings(observe.Account(self.work))
        self.assertEqual(found["ini"], {".config/fcitx5/profile": {"Groups/0": {"Name": ["Default"]}},
                                        ".config/app/a.rc": {"": {"a": ["1", "2"]}}})
        self.assertEqual(set(found["files"]),
                         {".config/fcitx5/profile", ".config/app/a.rc", ".bashrc", "Desktop/x.png",
                          "Desktop/x.desktop"})
        self.assertEqual(found["files"][".bashrc"], [sha256("a=1\nif true; then\n")])

    def test_merged_keeps_every_value_once(self) -> None:
        self.assertEqual(observe.merged({"a": {"x": ["2", "1"]}}, {"a": {"x": ["1"], "y": [["int", "1"]]}, "b": {}}),
                         {"a": {"x": ["1", "2"], "y": [["int", "1"]]}, "b": {}})


class SpicesTests(TempDirTestCase):
    APPLETS = "usr/share/cinnamon/applets"

    def test_spices_from_schema(self) -> None:
        schema = {"head": {"type": "header"}, "size": {"type": "spinbutton", "default": 32},
                  "pins": {"type": "generic", "default": ["ứng dụng"]}}
        write(self.work, {
            f"{self.APPLETS}/menu@x/metadata.json": '{"max-instances": -1}',
            f"{self.APPLETS}/menu@x/4.0/settings-schema.json": '{"size": {"type": "x", "default": 1}}',
            f"{self.APPLETS}/menu@x/5.8/settings-schema.json": json.dumps(schema),
            f"{self.APPLETS}/menu@x/6.10/settings-schema.json": '{"size": {"type": "x", "default": 2}}',
            f"{self.APPLETS}/sound@x/metadata.json": "{}",
            f"{self.APPLETS}/sound@x/settings-schema.json": json.dumps(schema),
            f"{self.APPLETS}/unused@x/settings-schema.json": json.dumps(schema),
            f"{self.APPLETS}/unlicensed@x/settings-schema.json": f"{seed_pack.STAND_IN}{sha256('x')}\n",
        })
        folders = observe.spice_folders("6.6.4+zena", self.work)
        self.assertEqual(folders["menu@x"].name, "5.8")
        enabled = replay_inside.enabled_spices(
            "['panel1:left:0:menu@x:7', 'panel1:right:1:sound@x:8', 'panel1:right:2:gone@x:9', 'unlicensed@x']",
            "@as []")
        self.assertEqual(enabled[0], ("menu@x", "7"))
        home = self.work / "home"
        replay_inside.make_spices(home, folders, enabled)
        found = observe.account_settings(observe.Account(home))["spices"]
        expected = {"size": ["32"], "pins": ['["ứng dụng"]']}
        self.assertEqual(found, {"menu@x": expected, "sound@x": expected})
        # Several instances have a file each, named after the number; a spice that can be there once has its own name.
        self.assertEqual({str(path.relative_to(home / ".config/cinnamon/spices")) for path in home.rglob("*.json")},
                         {"menu@x/7.json", "sound@x/sound@x.json"})
        # In force without an account: of every spice, also one that nobody uses yet.
        self.assertEqual(set(observe.system_settings("6.6.4", root=self.work)["spices"]),
                         {"menu@x", "sound@x", "unused@x"})

    def test_a_new_schema_keeps_the_accounts_values(self) -> None:
        file = self.work / "home/.config/cinnamon/spices/menu@x/menu@x.json"
        for size, extra in ((32, {}), (40, {"new": {"type": "x", "default": True}})):
            schema = {"size": {"type": "x", "default": size}, **extra}
            write(self.work, {f"{self.APPLETS}/menu@x/settings-schema.json": json.dumps(schema)})
            replay_inside.make_spices(self.work / "home", observe.spice_folders("6.6", self.work), [("menu@x", None)])
        settings = json.loads(file.read_text())
        self.assertEqual((settings["size"]["value"], settings["size"]["default"], settings["new"]["value"]),
                         (32, 40, True))

    def test_xfce_shortcuts_become_the_accounts_own(self) -> None:
        write(self.work, {f"etc/xdg/caramos-xfce/{observe.CHANNELS}/{replay_inside.SHORTCUTS}.xml": """\
            <channel name="xfce4-keyboard-shortcuts" version="1.0"><property name="commands" type="empty">
            <property name="default" type="empty">
            <property name="&lt;Super&gt;v" type="string" value="caramos-clipboard"/>
            <property name="&lt;Alt&gt;F2" type="string" value="xfce4-appfinder">
            <property name="startup-notify" type="bool" value="true"/></property>
            </property></property></channel>"""})
        home = self.work / "home"
        replay_inside.make_shortcuts(home, self.work)
        file = home / ".config" / observe.CHANNELS / f"{replay_inside.SHORTCUTS}.xml"
        self.assertEqual({name: value for name, value in observe.channel_values(file).items() if "commands" in name}, {
            "/commands/custom/<Super>v": ["string", "caramos-clipboard"], "/commands/custom/override": ["bool", "true"],
            "/commands/custom/<Alt>F2": ["string", "xfce4-appfinder"],
            "/commands/custom/<Alt>F2/startup-notify": ["bool", "true"],
        })
        # xfconfd loses its way at a name with a slash in it.
        self.assertNotRegex(file.read_text(), r'name="[^"]*/')
        before = file.read_bytes()
        shutil.rmtree(self.work / "etc")
        replay_inside.make_shortcuts(home, self.work)
        self.assertEqual(file.read_bytes(), before)


class ReplayTests(TempDirTestCase):
    """The replay on a folder instead of a container, with releases whose engine is ENGINE."""

    TAKEOVER = ("/etc/known.conf", "/usr/share/good/patched.js", "/etc/logo.png")

    def setUp(self) -> None:
        super().setUp()
        self.repository = Repository(self.work / "repo")
        self.out, self.pack = self.work / "out", self.work / "seeds.tar.xz"
        (self.work / "licences.tsv").write_text("/*\tGPL-3+\tthese tests\ngood\tGPL-3+\n")
        (self.work / "takeover").write_text("".join(f"{path}\n" for path in self.TAKEOVER))
        (self.work / "ignored").write_text("/var/cache/\tcaches\n/etc/fetched/\tfetched: hook 0170\n"
                                           "/etc/caramos-release\tcaramos-ota's own\n")
        patches = [mock.patch.object(seed_pack, "LICENCES", self.work / "licences.tsv"),
                   mock.patch.multiple(iso_seed, TAKEOVER=self.work / "takeover", LEFTOVERS=self.work / "leftovers",
                                       IGNORED=self.work / "ignored"),
                   mock.patch.multiple(replay, build_image=lambda: None, run_container=self.run_here)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.add_seed({"etc/known.conf": "of the ISO\n", "etc/logo.png": b"\x89PNG",
                       "usr/share/good/patched.js": "original\n"})

    def add_seed(self, files: dict[str, str | bytes], release: str = "1.0") -> None:
        tree = self.work / f"image-{release}"
        write(tree, {
            "etc/caramos-release": f'VERSION="{release}"\n', "etc/skel/.config/app.rc": "a=1\n",
            "var/lib/caramos-ota/migrations.json": '{"applied_migrations": []}', **files,
            "var/lib/dpkg/status":
                f"Package: caramos-ota\nStatus: install ok installed\nVersion: {release}-0caramos1\n\n",
            "var/lib/dpkg/info/good.list": "/usr/share/good/patched.js\n/usr/share/good/other.js\n",
        })
        seed = iso_seed.make_seed(tree, [], release=release, edition="cinnamon", iso_bytes=1, source="local")
        seed_pack.add(self.pack, seed, tree)

    def run_here(self, name: str, pack: Path, trees: Path, out: Path) -> None:
        """What the container does, without its accounts and stubs, below a folder."""
        root = self.work / f"root-{name}"
        shutil.rmtree(root, ignore_errors=True)
        plan = json.loads((trees / f"{name}.json").read_text())
        seed_pack.unpack(pack, plan["seed"], root)
        shutil.copytree(root / "etc/skel", root / "home")
        errors = io.StringIO()
        with mock.patch.dict(os.environ, FAKE_ROOT=str(root)), contextlib.redirect_stderr(errors):
            result = replay_inside.replay(root, pack, plan, trees, account=observe.Account(root / "home"))
        (out / f"{name}.json").write_text(json.dumps(result, sort_keys=True))

    def replay(self, chain: str = "each") -> tuple[int, dict[str, Any], str]:
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), open(os.devnull, "w") as quiet, contextlib.redirect_stderr(quiet):
            status = replay.replay(["1.0-cinnamon"], chain, self.out, pack=self.pack, repo=self.repository.folder,
                                   known=releases.from_git(self.repository.folder))
        return status, json.loads((self.out / f"1.0-cinnamon-{chain}.json").read_text()), printed.getvalue()

    def release(self, version: str, migrations: dict[str, str], **options: Any) -> None:
        self.repository.commit(f"{version}-0caramos1", migrations, tag=f"ota-{version}", **options)

    def test_states(self) -> None:
        self.release("0.9", {"a": writes("/etc/known.conf", "before the ISO\n")})
        self.release("1.0", {})
        self.release("1.1", {"a": writes("/etc/known.conf", "one\n")})
        self.repository.tree("1.1-0caramos1", {"a": writes("/etc/known.conf", "one\n"),
                                               "b": writes("/etc/known.conf", "two\n")})
        status, result, printed = self.replay()
        self.assertEqual((status, printed), (0, ""))
        self.assertEqual([state["release"] for state in result["states"]], ["", "1.1", "branch"])
        self.assertEqual([state["system"]["/etc/known.conf"] for state in result["states"]],
                         [sha256(text) for text in ("of the ISO\n", "one\n", "two\n")])
        self.assertEqual({state["system"]["/etc/logo.png"] for state in result["states"]}, {sha256(b"\x89PNG")})
        self.assertEqual(result["states"][1]["changed"], {
            "/etc/known.conf": {"as": "takeover", "by": {"a": sha256("one\n")}},
            "/etc/caramos-release": {"as": "ignored", "by": {
                replay_inside.AFTER_THE_MIGRATIONS: sha256('VERSION="1.1"\n')}},
        })
        self.assertEqual(result["states"][2]["migrations"], {"b": "ok"})  # a machine runs a migration once
        self.assertEqual(result["states"][0]["settings"]["account"]["ini"], {".config/app.rc": {"": {"a": ["1"]}}})

    def test_unlisted_path_fails_the_run(self) -> None:
        self.release("1.1", {"a": writes("/etc/known.conf", "x\n"), "b": writes("/etc/new.conf", "x\n")})
        status, result, printed = self.replay()
        self.assertEqual(status, 1)
        self.assertEqual(printed, "1.0-cinnamon-each: 1.1: unlisted: /etc/new.conf, written by b\n")
        self.assertEqual(result["states"][1]["unlisted"], ["/etc/new.conf"])

    def test_a_file_that_goes_counts_as_changed(self) -> None:
        self.add_seed({"etc/unknown.conf": "x\n"})
        takes_away = "import os\ndef run(context): os.unlink(os.environ['FAKE_ROOT'] + '/etc/unknown.conf')\n"
        self.release("1.1", {"a": takes_away})
        status, result, _ = self.replay()
        self.assertEqual((status, result["states"][1]["changed"]["/etc/unknown.conf"]),
                         (1, {"as": "unlisted", "by": {"a": None}}))

    def test_ignored_path_needs_a_reason(self) -> None:
        self.release("1.1", {"a": writes("/etc/new.conf", "x\n")})
        ignored = self.work / "ignored"
        ignored.write_text(ignored.read_text() + "/etc/new.conf\twritten for this test\n")
        self.assertEqual(self.replay()[0], 0)
        ignored.write_text("/etc/new.conf\n")
        with self.assertRaisesRegex(ValueError, "ignored, line 1"):
            self.replay()

    def test_a_fetched_folder_hides_nothing_from_a_replay(self) -> None:
        self.release("1.1", {"a": writes("/etc/fetched/other.js", "x\n")})
        self.assertEqual(self.replay()[1]["states"][1]["unlisted"], ["/etc/fetched/other.js"])

    def test_a_listed_path_counts_where_its_links_lead(self) -> None:
        self.add_seed({"usr/share/real/a": "a\n"})
        image = self.work / "image-1.0"
        (image / "etc/linked").symlink_to("../usr/share/real")
        self.add_seed({})
        (self.work / "takeover").write_text("/etc/linked/new\n")
        self.release("1.1", {"a": writes("/usr/share/real/new", "x\n")})
        self.assertEqual(self.replay()[1]["states"][1]["changed"]["/usr/share/real/new"]["as"], "takeover")

    def test_a_file_of_another_package_is_a_form(self) -> None:
        self.add_seed({"usr/share/good/patched.js": "original\n", "usr/share/good/other.js": "other\n"})
        self.release("1.1", {"a": writes("/usr/share/good/patched.js", "patched\n"),
                             "b": writes("/usr/share/good/other.js", "other, patched\n")})
        status, result, _ = self.replay()
        changed = result["states"][1]["changed"]
        self.assertEqual(status, 0)
        self.assertEqual(changed["/usr/share/good/other.js"]["as"], "form")
        self.assertEqual(changed["/usr/share/good/patched.js"]["as"], "takeover")
        # Their texts, for Task 8 to write the diffs from; whether the path is listed or not.
        self.assertEqual(result["texts"], {
            "/usr/share/good/patched.js": {sha256("patched\n"): "patched\n"},
            "/usr/share/good/other.js": {sha256("other, patched\n"): "other, patched\n"},
        })

    def test_the_releases_own_files_are_its_own(self) -> None:
        files = {"usr/share/caramos/tool": "tool 1\n", "usr/share/caramos/gone": "x\n"}
        self.release("1.1", {}, files=files, install="usr/share/caramos/* usr/share/caramos/\n")
        self.release("1.2", {"a": writes("/usr/share/caramos/tool", "rewritten\n")},
                     files={"usr/share/caramos/tool": "tool 2\n"},
                     install="usr/share/caramos usr/share/\nusr/share/locale usr/share/\n")
        self.repository.commit("1.3-0caramos1")
        status, result, _ = self.replay()
        self.assertEqual(status, 0)
        self.assertEqual(result["states"][2]["changed"]["/usr/share/caramos/tool"],
                         {"as": "package", "by": {"a": sha256("rewritten\n")}})
        self.assertFalse((self.work / "root-1.0-cinnamon-each/usr/share/caramos/gone").exists())

    def test_a_missing_file_of_the_package_is_an_error(self) -> None:
        self.release("1.1", {}, install="usr/share/nothing usr/share/\n")
        with self.assertRaisesRegex(FileNotFoundError, "usr/share/nothing"):
            self.replay()

    def test_chain_each_and_jump_differ(self) -> None:
        self.release("1.1", {"a": writes("/etc/known.conf", "as 1.1 wrote it\n")})
        self.repository.tree("1.2-0caramos1", {"a": writes("/etc/known.conf", "as 1.2 writes it\n")})
        contents = {chain: self.replay(chain)[1]["states"][-1]["system"]["/etc/known.conf"] for chain in replay.CHAINS}
        self.assertEqual(contents, {"each": sha256("as 1.1 wrote it\n"), "jump": sha256("as 1.2 writes it\n")})

    def test_failed_migration_reported_not_hidden(self) -> None:
        fails = 'def run(context):\n    raise OSError("no such thing")\n'
        self.release("1.1", {"a": fails, "b": writes("/etc/known.conf", "after it\n")})
        self.repository.tree("1.2-0caramos1", {"a": writes("/etc/logo.png", "now it works\n"), "b": fails})
        status, result, printed = self.replay()
        self.assertEqual((status, printed), (0, "1.0-cinnamon-each: 1.1: a: failed: no such thing\n"))
        self.assertEqual(result["states"][1]["migrations"], {"a": "failed: no such thing", "b": "ok"})
        # As on a machine, the next release tries it again; what comes after it is not lost here.
        self.assertEqual(result["states"][1]["system"]["/etc/known.conf"], sha256("after it\n"))
        self.assertEqual(result["states"][2]["migrations"], {"a": "ok"})

    def test_what_a_migration_left_out_is_reported(self) -> None:
        log = 'def run(context):\n    for line in {lines!r}:\n        context.log(line)\n'
        self.release("1.1", {
            "a": log.format(lines=["run: dpkg-query missing", "copyq is not installed\nfine", "/x is missing; left"]),
            "b": log.format(lines=["run: apt-get install missing", "all done"]),
            "c": log.format(lines=["no readable /x"]), "d": log.format(lines=["/x is not as expected; left alone"]),
            "e": log.format(lines=["warning: older than wanted"]), "f": log.format(lines=["could not read /x"]),
        })
        self.assertEqual(self.replay()[1]["states"][1]["migrations"], {
            "a": "skipped: copyq is not installed | /x is missing; left", "b": "ok", "c": "skipped: no readable /x",
            "d": "skipped: /x is not as expected; left alone", "e": "skipped: warning: older than wanted",
            "f": "skipped: could not read /x"})

    def test_a_migration_that_reads_a_stand_in_is_reported(self) -> None:
        # What it made of the line in the place of the content is not what it does on a machine.
        code = "import os\ndef run(context):\n    path = os.environ['FAKE_ROOT'] + '/etc/logo.png'\n    {}\n"
        self.release("1.1", {"a": code.format("open(path).read()"), "b": code.format("os.path.getsize(path)"),
                             "c": code.format("open(path, 'w').write('new')"), "d": code.format("open(path).read()")})
        self.assertEqual(self.replay()[1]["states"][1]["migrations"], {
            "a": "skipped: read a stand-in: /etc/logo.png", "b": "ok", "c": "ok", "d": "ok"})

    def test_an_update_that_refuses_is_reported_and_the_next_one_goes_on(self) -> None:
        # 1.0.13 found no way from 1.0.12, and was replaced before anybody got it.
        runner = f"{MODULES}/caramos_ota_update/runner.py"
        refuses = textwrap.dedent(ENGINE[runner]).replace(
            "ledger = json", 'raise RuntimeError(f"no way from {current_version}")\n        ledger = json')
        self.release("1.1", {"a": writes("/etc/known.conf", "1.1\n")}, files={runner: refuses})
        self.repository.tree("1.2-0caramos1", {"a": writes("/etc/known.conf", "1.2\n")})
        states = self.replay()[1]["states"]
        self.assertEqual(states[1]["migrations"], {replay_inside.WHOLE_UPDATE: "failed: no way from 1.0"})
        self.assertEqual([state["system"]["/etc/known.conf"] for state in states[1:]],
                         [sha256("of the ISO\n"), sha256("1.2\n")])

    def test_a_release_that_cannot_run_stops_the_replay(self) -> None:
        self.release("1.1", {}, files={f"{MODULES}/caramos_ota_update/runner.py": "raise OSError\n"})
        with self.assertRaisesRegex(RuntimeError, "1.1: its update stopped"):
            self.replay()

    def test_what_another_package_had_changed_by_then(self) -> None:
        # The App Center updates itself; the migration copies the icon that its menu entry names today.
        (migration, (path, old, new)), = replay_inside.BESIDE.items()
        self.add_seed({path[1:]: f"[Desktop Entry]\n{old}\n"})
        copies = f"import os, shutil\ndef run(context):\n    root = os.environ['FAKE_ROOT']\n" \
                 f"    shutil.copy(root + {path!r}, root + '/etc/known.conf')\n"
        self.release("1.1", {"a": copies})
        self.release("1.2", {"a": copies, migration: copies})
        self.repository.commit("1.3-0caramos1", {})
        states = self.replay()[1]["states"]
        self.assertEqual([state["system"]["/etc/known.conf"] for state in states[1:3]],
                         [sha256(f"[Desktop Entry]\n{old}\n"), sha256(f"[Desktop Entry]\n{new}\n")])
        self.assertEqual(set(states[2]["changed"]), {"/etc/known.conf", "/etc/caramos-release"})

    def test_a_new_account_has_the_new_skeleton(self) -> None:
        self.release("1.1", {"a": writes("/etc/skel/.config/app.rc", "a=2\n")})
        (self.work / "takeover").write_text("/etc/skel/.config/app.rc\n")
        account = self.replay()[1]["states"][1]["settings"]["account"]
        self.assertEqual(account["ini"], {".config/app.rc": {"": {"a": ["1", "2"]}}})
        self.assertEqual(account["files"], {".config/app.rc": sorted([sha256("a=1\n"), sha256("a=2\n")])})

    def test_replay_is_deterministic(self) -> None:
        self.release("1.1", {"b": writes("/etc/known.conf", "b\n"), "a": writes("/usr/share/good/patched.js", "a\n")})
        first = self.replay()[1]
        (self.out / "1.0-cinnamon-each.json").unlink()
        self.assertEqual(json.dumps(self.replay()[1]), json.dumps(first))

    def test_which_releases_come_after_a_seed(self) -> None:
        known = [releases.Release(version, "x") for version in ("1.0", "1.0-0caramos2", "1.0.1", "1.1")]
        seed = seed_pack.load(self.pack)["1.0-cinnamon"]
        self.assertEqual([each.version for each in replay.later(seed, known)], ["1.0-0caramos2", "1.0.1", "1.1"])
        without = seed_pack.Seed(**{**vars(seed), "packages": {}})
        self.assertEqual(len(replay.later(without, known)), 4)

    def test_mints_originals_are_only_looked_at(self) -> None:
        self.add_seed({"etc/known.conf": "Mint's\n"}, release="mint22.3")
        self.release("1.1", {"a": writes("/etc/new.conf", "x\n")})
        with contextlib.redirect_stdout(io.StringIO()):
            status = replay.replay(["mint22.3-cinnamon"], None, self.out, pack=self.pack, repo=self.repository.folder,
                                   known=releases.from_git(self.repository.folder))
        self.assertEqual((status, [path.name for path in self.out.iterdir()]), (0, ["mint22.3-cinnamon-look.json"]))
        result = json.loads((self.out / "mint22.3-cinnamon-look.json").read_text())
        self.assertEqual([state["release"] for state in result["states"]], [""])

    def test_an_unknown_seed(self) -> None:
        with self.assertRaisesRegex(replay.ReplayError, "9.9-xfce"):
            replay.replay(["9.9-xfce"], None, self.out, pack=self.pack, known=[])


class DockerTests(TempDirTestCase):
    """The container, with a small machine and the real engine of this checkout."""

    # What a migration does for a desktop account, as root; and what the container has only stubs for.
    FOR_THE_ACCOUNT = """
        def run(context):
            for command in (["gsettings", "set", "org.cinnamon", "number", "7"],
                            ["dconf", "write", "/org/caramos/empty", "@as []"]):
                context.run_command(["runuser", "-u", "qa", "--", "dbus-run-session", "--", *command])
            context.apt_install(["veyon"])
            context.ensure_service_enabled("caramos.service")
    """
    FOR_THE_GREETER = """
        import pwd
        def run(context):
            context.write_file_if_changed(pwd.getpwnam("lightdm").pw_dir + "/.config/gtk-3.0/gtk.css", "label { }\\n")
    """
    MACHINE = {
        "etc/caramos-release": 'VERSION="1.5.4"\n', "etc/hosts": "127.0.0.1 caram\n", "etc/known.conf": "ISO\n",
        "etc/logo.png": b"\x89PNG", "usr/bin/cinnamon": b"\x7fELF", "usr/bin/python3.12": b"\x7fELF of the image",
        "var/lib/caramos-ota/migrations.json": '{"schema": 1, "applied_migrations": []}',
        "etc/dconf/profile/user": "user-db:user\nsystem-db:local\n",
        "etc/dconf/db/local.d/00-caramos": "[org/cinnamon]\nnumber=5\n[org/caramos/slot0]\nname='slot'\n",
        "usr/share/glib-2.0/schemas/org.cinnamon.gschema.xml": """\
            <schemalist><schema id="org.cinnamon" path="/org/cinnamon/">
            <key name="number" type="i"><default>1</default></key>
            <key name="face" type="s"><default>'Mint'</default></key>
            <key name="enabled-applets" type="as"><default>['panel1:left:0:menu@x:3']</default></key>
            <key name="enabled-desklets" type="as"><default>[]</default></key>
            <key name="enabled-extensions" type="as"><default>[]</default></key>
            </schema></schemalist>""",
        "usr/share/glib-2.0/schemas/99_caramos.gschema.override": "[org.cinnamon]\nface='CaramOS'\n",
        "usr/share/cinnamon/applets/menu@x/settings-schema.json": '{"size": {"type": "spinbutton", "default": 32}}',
        "etc/xdg/autostart/caramos-theme.desktop": "[Desktop Entry]\nOnlyShowIn=X-Cinnamon;\n",
        "usr/bin/caramos-theme-apply": "#!/bin/sh\ngsettings set org.cinnamon face 'set by the script'\n",
        "var/lib/dpkg/status": "".join(
            f"Package: {name}\nStatus: install ok installed\nVersion: {version}\n\n"
            for name, version in (("caramos-ota", "1.5.4-0caramos1"), ("cinnamon", "6.6.4+zena"))),
        "var/lib/dpkg/info/cinnamon.list": "/usr/bin/cinnamon\n",
    }

    def setUp(self) -> None:
        super().setUp()
        need("docker")
        (self.work / "licences.tsv").write_text("/*\tGPL-3+\tthese tests\n")
        for patch in (mock.patch.object(seed_pack, "LICENCES", self.work / "licences.tsv"),
                      mock.patch.multiple(iso_seed, TAKEOVER=self.work / "takeover",
                                          LEFTOVERS=self.work / "leftovers")):
            patch.start()
            self.addCleanup(patch.stop)
        (self.work / "takeover").write_text("/etc/known.conf\n/etc/hosts\n/usr/bin/python3.12\n/etc/logo.png\n"
                                            "/etc/os-release\n/usr/lib/os-release\n/etc/lsb-release\n/etc/issue\n"
                                            "/etc/issue.net\n/etc/linuxmint/info\n")
        tree = self.work / "image"
        write(tree, self.MACHINE)
        for name in ("usr/bin/cinnamon", "usr/bin/python3.12", "usr/bin/caramos-theme-apply"):
            (tree / name).chmod(0o755)
        self.pack = self.work / "seeds.tar.xz"
        seed = iso_seed.make_seed(tree, [], release="1.5.4", edition="cinnamon", iso_bytes=1, source="local")
        seed_pack.add(self.pack, seed, tree)
        self.repository = Repository(self.work / "repo")

    def release(self, version: str, migrations: dict[str, str]) -> None:
        """This checkout's caramos-ota with these migrations in the place of its own."""
        package = self.repository.folder / PACKAGE
        shutil.rmtree(package, ignore_errors=True)
        releases.export_working_tree(iso_seed.REPO, package)
        for folder in (package / MIGRATIONS).glob("2*_*"):
            shutil.rmtree(folder)
        for name, code in migrations.items():
            write(package / MIGRATIONS / name, {
                "migration.py": f'DESCRIPTION = "a fake"\n{textwrap.dedent(code)}',
                "manifest.json": json.dumps({"schema": 2, "codename": "noble", "description": "a fake"}),
            })
        metadata = package / MODULES / "caramos_ota/release_metadata.py"
        metadata.write_text(f'{metadata.read_text()}\nPRODUCT_VERSION = "{version}"\n')
        write(package, {"debian/changelog": f"caramos-ota ({version}-0caramos1) noble; urgency=medium\n"})

    def test_a_small_machine(self) -> None:
        account, greeter = "20260101000000_account", "20260102000000_greeter"
        self.release("1.5.4.1", {account: self.FOR_THE_ACCOUNT, greeter: self.FOR_THE_GREETER})
        self.repository.commit(tag="ota-1.5.4.1")
        self.release("1.5.4.2", {"20260103000000_known": writes("/etc/known.conf", "branch\n")})
        printed, results = io.StringIO(), []
        for out in (self.work / "first", self.work / "second"):
            with contextlib.redirect_stdout(printed):
                status = replay.replay([], "each", out, pack=self.pack, repo=self.repository.folder,
                                       known=releases.from_git(self.repository.folder))
            self.assertEqual(status, 1)
            results.append((out / "1.5.4-cinnamon-each.json").read_text())
        self.assertEqual(results[0], results[1])
        css = "/var/lib/lightdm/.config/gtk-3.0/gtk.css"
        self.assertEqual(printed.getvalue().splitlines(), [
            f"1.5.4-cinnamon-each: 1.5.4.1: unlisted: {css}, written by {greeter}"] * 2)

        seed, first, branch = json.loads(results[0])["states"]
        self.assertEqual(first["migrations"], {account: "ok", greeter: "ok"})
        self.assertEqual({path for path, change in first["changed"].items() if change["as"] == "unlisted"}, {css})
        self.assertEqual(seed["settings"]["account"]["dconf"], {"/org/cinnamon/face": ["'set by the script'"]})
        self.assertEqual(first["settings"]["account"]["dconf"], {
            "/org/caramos/empty": ["@as []"], "/org/cinnamon/face": ["'set by the script'"],
            "/org/cinnamon/number": ["7"]})
        for state in (seed, first, branch):
            self.assertEqual(state["settings"]["system"]["dconf"], {
                "/org/caramos/slot0/name": ["'slot'"], "/org/cinnamon/face": ["'CaramOS'"],
                "/org/cinnamon/number": ["5"]})
            self.assertEqual(state["settings"]["account"]["spices"], {"menu@x": {"size": ["32"]}})
            self.assertEqual(state["system"]["/etc/logo.png"], sha256(b"\x89PNG"))
            # The installer's own file, and a program that is the container's.
            self.assertEqual({"/etc/hosts", "/usr/bin/python3.12"} & set(state["system"]), set())
        self.assertEqual([state["system"]["/etc/known.conf"] for state in (first, branch)],
                         [sha256("ISO\n"), sha256("branch\n")])
        log = (self.work / "first/1.5.4-cinnamon-each.log").read_text()
        for line in ("stub: systemctl enable caramos.service", "stub: apt-get "):
            self.assertIn(line, log)


if __name__ == "__main__":
    unittest.main()
