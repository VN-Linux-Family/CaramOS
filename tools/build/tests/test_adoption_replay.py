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
import signal
import subprocess
import sys
import tarfile
import tempfile
import textwrap
import threading
import time
import unittest
from collections.abc import Collection, Iterator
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

        def log_info(message):
            pass  # into a file, with the real one

        ROOT = Path(os.environ["FAKE_ROOT"])
        LEDGER = ROOT / "var/lib/caramos-ota/migrations.json"

        class Migration:
            def __init__(self, folder):
                self.migration_id = folder.name
                spec = importlib.util.spec_from_file_location(folder.name, folder / "migration.py")
                self.module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(self.module)
                self.desktops = getattr(self.module, "DESKTOPS", ())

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
                desktop = os.environ.get("FAKE_DESKTOP", "cinnamon")
                if migration.desktops and desktop not in migration.desktops:
                    log_info(f"Skipping migration {migration.migration_id}: only for {', '.join(migration.desktops)} "
                             f"(this computer: {desktop})")
                    return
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
        context.log(f"write file: {{path}}")
"""
SAYS = """
    def run(context):
        for line in {lines!r}:
            context.log(line)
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


def says(*lines: str) -> str:
    """A migration that only talks."""
    return textwrap.dedent(SAYS).format(lines=lines)


def runs(statement: str) -> str:
    """A migration of one statement; ROOT is the machine's /."""
    return ("import os, shutil, subprocess, sys\nfrom pathlib import Path\nROOT = os.environ.get('FAKE_ROOT', '')\n"
            f"def run(context):\n    {statement}\n")


@contextlib.contextmanager
def no_log() -> Iterator[None]:
    """Keep what the replay writes into its log, the standard error of its process, out of the tests' output."""
    sys.stderr.flush()
    kept = os.dup(2)
    with open(os.devnull, "w") as nowhere, contextlib.redirect_stderr(nowhere):
        os.dup2(nowhere.fileno(), 2)
        try:
            yield
        finally:
            os.dup2(kept, 2)
            os.close(kept)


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
             install: str = "", suite: str = "noble", older: str = "") -> None:
        """Make the working tree a release: this version, these migrations, these other files. `suite`: the Ubuntu it is
        for; `older`: the noble version below it in the changelog."""
        package = self.folder / PACKAGE
        shutil.rmtree(package, ignore_errors=True)
        write(package, {
            **ENGINE, "debian/changelog": f"caramos-ota ({version}) {suite}; urgency=medium\n\n  * x\n"
                                + (f"\ncaramos-ota ({older}) noble; urgency=medium\n\n  * y\n" if older else ""),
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

    def test_a_rebuild_of_the_set_is_no_release(self) -> None:
        """caramos-desktop alone is built again: its tag names a commit with the same caramos-ota, which is no release
        of caramos-ota. caramos-ota built again is one."""

        release = self.repository.commit("1.7.0-0caramos1", {"a": "x"}, tag="v1.7.0")
        found = [releases.Release("1.7.0", release)]
        for number in ("2", "3", "10"):
            self.repository.commit("1.7.0-0caramos1", {"a": "x"}, {"README": number}, tag=f"ota-1.7.0-{number}")
            self.assertEqual(releases.from_git(self.repository.folder), found, number)
        engine = self.repository.commit("1.7.0-0caramos2", {"a": "x"}, tag="ota-1.7.0-11")
        found.append(releases.Release("1.7.0-0caramos2", engine))
        self.assertEqual(releases.from_git(self.repository.folder), found)
        # From then on caramos-ota's own rebuild is the earlier one.
        self.repository.commit("1.7.0-0caramos2", {"a": "x"}, {"README": "12"}, tag="ota-1.7.0-12")
        self.assertEqual(releases.from_git(self.repository.folder), found)

    def test_a_rebuild_of_a_hotfix_is_no_release(self) -> None:
        release = self.repository.commit("1.7.0.1-0caramos1", {"a": "x"}, tag="ota-1.7.0.1")
        self.repository.commit("1.7.0.1-0caramos1", {"a": "x"}, {"README": "2"}, tag="ota-1.7.0.1-2")
        self.assertEqual(releases.from_git(self.repository.folder), [releases.Release("1.7.0.1", release)])

    def test_two_tags_that_are_no_rebuild_stop(self) -> None:
        """Which commit was uploaded is not known then."""

        for tag in ("v1.7.0-again", "ota-1.7.0", "ota-1.6.0-2", "ota-1.7.0.1-2", "ota-1.7.0-rc1", "v1.7.0-2"):
            with self.subTest(tag):
                repository = Repository(self.work / tag)
                first = repository.commit("1.7.0-0caramos1", tag="v1.7.0")
                second = repository.commit("1.7.0-0caramos1", tag=tag)
                with self.assertRaisesRegex(ValueError, f"1.7.0 is tagged twice, v1.7.0 at {first} and {tag} at "
                                                        f"{second}"):
                    releases.from_git(repository.folder)

    def test_a_rebuild_comes_after_its_release(self) -> None:
        """Not before it, and not beside it in another branch."""

        self.repository.commit("1.7.0-0caramos1", tag="ota-1.7.0-2")
        self.repository.commit("1.7.0-0caramos1", tag="v1.7.0")
        with self.assertRaisesRegex(ValueError, "1.7.0 is tagged twice"):
            releases.from_git(self.repository.folder)
        beside = Repository(self.work / "beside")
        beside.commit("1.6.0-0caramos1", tag="v1.6.0")
        beside.git("checkout", "--quiet", "-b", "side")
        beside.commit("1.7.0-0caramos1", tag="ota-1.7.0-2")
        beside.git("checkout", "--quiet", "main")
        beside.commit("1.7.0-0caramos1", tag="v1.7.0")
        beside.git("merge", "--quiet", "--no-edit", "side")
        with self.assertRaisesRegex(ValueError, "1.7.0 is tagged twice"):
            releases.from_git(beside.folder)

    def test_a_rebuilds_tag_alone_stops(self) -> None:
        """ota-1.7.0-2 is the first tag of its version: right for caramos-ota built again after 1.7.0, and nothing
        else. The commit of a release would be a wrong one, without a word."""

        cases = {
            "the release has no tag": [("1.7.0-0caramos1", "ota-1.7.0-2")],
            "of another release": [("1.7.0-0caramos1", "v1.7.0"), ("1.7.0.1-0caramos1", "ota-1.7.0-2")],
            "caramos-ota built again, the release has no tag": [("1.7.0-0caramos1", ""), ("1.7.0-0caramos2", "ota-1.7.0-2")],
            "caramos-ota built again, of another release": [("1.7.0-0caramos1", "v1.7.0"), ("1.7.0.1-0caramos1", "ota-1.7.0.1"),
                                                            ("1.7.0.1-0caramos2", "ota-1.7.0-2")],
        }
        for name, commits in cases.items():
            with self.subTest(name):
                repository = Repository(self.work / name.replace(" ", "-"))
                for version, tag in commits:
                    repository.commit(version, tag=tag)
                with self.assertRaisesRegex(ValueError, "ota-1.7.0-2 at [0-9a-f]{40} is the tag of a rebuild"):
                    releases.from_git(repository.folder)

    def test_a_release_that_head_does_not_have_is_named(self) -> None:
        # main's releases come into a branch by merges; without one, a release is not in the list.
        self.repository.commit("1.0-0caramos1", tag="v1.0")
        self.repository.git("checkout", "--quiet", "-b", "side")
        self.repository.commit("1.1-0caramos1", tag="ota-1.1")
        self.repository.commit("1.0-0caramos1", tag="v1.0-again")
        self.repository.git("rm", "--quiet", "-r", PACKAGE)
        self.repository.commit(tag="v2.0")  # no caramos-ota in it
        self.repository.git("tag", "another-tag")
        self.repository.git("checkout", "--quiet", "main")
        self.repository.commit("1.0.1-0caramos1", tag="ota-1.0.1")
        out, errors = io.StringIO(), io.StringIO()
        with mock.patch.object(releases, "REPO", self.repository.folder), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(errors):
            self.assertEqual(releases.main([]), 0)
        self.assertEqual([entry["version"] for entry in json.loads(out.getvalue())], ["1.0", "1.0.1"])
        self.assertEqual(errors.getvalue(),
                         "releases: not in the history of HEAD, so not in the list: 1.1 (ota-1.1)\n")

    def test_the_branch_of_2_0_beside_1_x(self) -> None:
        """2.0's caramos-ota is for resolute and never runs on a computer of 1.x: neither its stamps nor its tag are in the
        list, whoever merges whom."""

        repository = self.repository
        first = repository.commit("1.7.0-0caramos1", {"a": "x"}, tag="v1.7.0")
        repository.git("checkout", "--quiet", "-b", "caramos-2.0")
        for number, version in enumerate(("2.0.0-0caramos1", "2.0.1-0caramos1", "2.0.2-0caramos1")):
            repository.commit(version, {"a": "x"}, {"README": str(number)}, suite="resolute", older="1.7.0-0caramos1",
                              tag="v2.0.1" if number == 1 else "")
        expected = [releases.Release("1.7.0", first)]
        self.assertEqual(releases.from_git(repository.folder), expected)
        repository.git("checkout", "--quiet", "main")
        self.assertEqual(releases.not_merged(repository.folder, expected), [])  # 2.0.1 is nothing that 1.x lacks
        second = repository.commit("1.7.0.1-0caramos1", {"a": "x"}, tag="ota-1.7.0.1")
        repository.git("checkout", "--quiet", "caramos-2.0")
        repository.git("merge", "--quiet", "--strategy=ours", "--no-edit", "main")
        expected.append(releases.Release("1.7.0.1", second))
        self.assertEqual(releases.from_git(repository.folder), expected)

    def test_a_number_of_1_x_that_2_0_merged_before_its_tag(self) -> None:
        self.repository.commit("1.7.0-0caramos1", {"a": "x"}, tag="v1.7.0")
        self.repository.commit("1.7.0.1-0caramos1", {"a": "x"})
        before = releases.from_git(self.repository.folder)
        self.repository.commit("2.0.0-0caramos1", {"a": "x"}, suite="resolute", older="1.7.0.1-0caramos1")
        self.assertEqual(releases.from_git(self.repository.folder), before)

    def test_an_untagged_release_stays_what_the_list_says(self) -> None:
        """A branch that began before a release and is merged after it brings more commits with the old number."""

        repository = self.repository
        first = repository.commit("1.6-0caramos1", {"a": "x"})
        repository.git("checkout", "--quiet", "-b", "side")
        repository.commit("1.6-0caramos1", {"a": "side"})
        repository.git("checkout", "--quiet", "main")
        repository.commit("1.7-0caramos1", {"a": "x"}, tag="v1.7")
        found = releases.from_git(repository.folder)
        self.assertEqual(found[0], releases.Release("1.6", first))
        listed = repository.folder / "tools/build/adoption/releases.json"
        listed.parent.mkdir(parents=True)
        listed.write_text(releases.as_text(found), encoding="utf-8")
        repository.git("merge", "--quiet", "--strategy=ours", "--no-edit", "side")
        self.assertEqual(releases.from_git(repository.folder), found)
        # What the list says of a commit that has another number, or that is not in this history, is not believed.
        for wrong in (found[1].commit, "f" * 40):
            listed.write_text(releases.as_text([releases.Release("1.6", wrong)]), encoding="utf-8")
            self.assertEqual(releases.from_git(repository.folder)[0].commit, first)

    def test_the_tree_of_2_0_is_replayed_as_1_x(self) -> None:
        """The replay runs on the seeds of 1.x, and its results name the number: 2.0's stamp must change none of them."""

        for name, version, options in (("one", "1.7.0-0caramos1", {}),
                                       ("two", "2.0.0-0caramos1", {"suite": "resolute", "older": "1.7.0-0caramos1"})):
            constants = {f"{MODULES}/caramos_ota/constants.py": f'TOOL_VERSION = "{version}"\n'}
            self.repository.tree(version, {"a": "x"}, constants, **options)
            releases.export_working_tree(self.repository.folder, self.work / name)
        for name in ("one", "two"):
            package = self.work / name
            self.assertTrue((package / "debian/changelog").read_text().startswith("caramos-ota (1.7.0-0caramos1) noble;"))
            self.assertEqual((package / MODULES / "caramos_ota/constants.py").read_text(), 'TOOL_VERSION = "1.7.0-0caramos1"\n')
            self.assertEqual((package / MODULES / "caramos_ota/release_metadata.py").read_text(), 'PRODUCT_VERSION = "1.7.0"\n')

    def test_a_shallow_clone_is_refused(self) -> None:
        self.repository.commit("1.0-0caramos1")
        self.repository.commit("1.1-0caramos1")
        self.repository.git("clone", "--quiet", "--depth", "1", f"file://{self.repository.folder}",
                            str(self.work / "shallow"), here=False)
        with self.assertRaisesRegex(RuntimeError, "shallow"):
            releases.from_git(self.work / "shallow")

    def test_a_shallow_clone_has_no_older_release_to_export(self) -> None:
        older = self.repository.commit("1.0-0caramos1")
        self.repository.commit("1.1-0caramos1")
        self.repository.git("clone", "--quiet", "--depth", "1", f"file://{self.repository.folder}",
                            str(self.work / "shallow"), here=False)
        with self.assertRaisesRegex(RuntimeError, f"{older} is not in this clone .git fetch --unshallow --tags"):
            releases.export(self.work / "shallow", older, self.work / "out", self.work / "store")
        self.assertFalse((self.work / "out").exists())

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

    def test_a_relative_root(self) -> None:
        write(self.work, {"etc/folder/deep/file": "deep\n", "etc/one.conf": "one\n"})
        with contextlib.chdir(self.work.parent):
            for root in (Path(self.work.name), self.work):
                self.assertEqual(sorted(observe.system_state(["/etc/folder", "/etc/one.conf"], [], root=root)),
                                 ["/etc/folder/deep/file", "/etc/one.conf"], root)
        with contextlib.chdir(self.work):
            self.assertEqual(sorted(observe.system_state(["/etc/folder"], [], root=Path("."))), ["/etc/folder/deep/file"])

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
                   mock.patch.object(replay, "EXPLAINED", self.work / "explained"),
                   mock.patch.multiple(replay, build_image=lambda: "image", run_container=self.run_here)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.explain()
        self.add_seed({"etc/known.conf": "of the ISO\n", "etc/logo.png": b"\x89PNG",
                       "usr/share/good/patched.js": "original\n"})

    def explain(self, *rows: str) -> None:
        """The list of explained lines: <seeds> <who> <line> <reason>, with tabs between them."""
        (self.work / "explained").write_text("".join(f"{row}\n" for row in rows))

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

    def run_here(self, name: str, pack: Path, trees: Path, out: Path, containers: replay.Containers,
                 image: str) -> None:
        """What the container does, without its accounts and stubs, below a folder."""
        root = self.work / f"root-{name}"
        shutil.rmtree(root, ignore_errors=True)
        plan = json.loads((trees / f"{name}.json").read_text())
        seed_pack.unpack(pack, plan["seed"], root)
        shutil.copytree(root / "etc/skel", root / "home")
        replay_inside.make_again(root, pack, plan, trees)
        with mock.patch.dict(os.environ, FAKE_ROOT=str(root)), no_log():
            result = replay_inside.replay(root, pack, plan, trees, account=observe.Account(root / "home"))
        (out / f"{name}.json").write_text(json.dumps(result, sort_keys=True))

    def replay(self, chain: str = "each") -> tuple[int, dict[str, Any], str]:
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), no_log():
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
        self.release("1.1", {"a": runs("os.unlink(ROOT + '/etc/unknown.conf')")})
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

    def only_a_checksum(self, form: str) -> None:
        """A seed whose patched.js is a form that a migration of its release made out of the package's own file. The
        pack has that file in Mint's seed, and of the form only the checksum."""
        path = "/usr/share/good/patched.js"
        (self.work / "checksum-only").write_text(f"{path}\t{sha256(form)}\t1.0 a\tthese tests\n")
        patch = mock.patch.object(seed_pack, "CHECKSUM_ONLY", self.work / "checksum-only")
        patch.start()
        self.addCleanup(patch.stop)
        record = {"var/lib/dpkg/info/good.md5sums":
                  f"{hashlib.md5(b'original').hexdigest()}  usr/share/good/patched.js\n"}
        for release, text in (("1.0", form), ("mint22.3", "original")):
            self.add_seed({"usr/share/good/patched.js": text, **record}, release=release)
        with tarfile.open(self.pack) as archive:
            self.assertNotIn(f"blobs/{sha256(form)}", archive.getnames())
        self.release("1.0", {"a": """
            def patched(name, text):
                return f"{name}: {text}, patched"
        """})

    def test_a_form_known_by_its_checksum_is_made_again(self) -> None:
        old, new = "patched.js: original, patched", "original, new"
        self.only_a_checksum(old)
        self.release("1.1", {"b": f"""
            import os
            from pathlib import Path
            def run(context):
                path = Path(os.environ["FAKE_ROOT"], "usr/share/good/patched.js")
                if path.read_text() == {old!r}:
                    path.write_text({new!r})
        """})
        for chain, last in (("each", "1.1"), ("jump", "branch")):
            with self.subTest(chain):
                status, result, printed = self.replay(chain)
                self.assertEqual((status, printed), (0, ""))
                self.assertEqual([(state["release"], state["system"]["/usr/share/good/patched.js"])
                                  for state in result["states"][:2]], [("", sha256(old)), (last, sha256(new))])
                # The text is there while the tables are made, and nowhere afterwards.
                self.assertEqual(result["texts"], {"/usr/share/good/patched.js": {sha256(new): new}})

    def test_a_form_that_cannot_be_made_again_stops_the_replay(self) -> None:
        self.only_a_checksum("another content")
        self.release("1.1", {})
        with self.assertRaisesRegex(RuntimeError, "patched.js: a of 1.0 does not make"):
            self.replay()
        seed = seed_pack.load(self.pack)["1.0-cinnamon"]
        with self.assertRaisesRegex(replay.ReplayError, "patched.js: checksum-only names no release"):
            replay.plan(seed, "each", [releases.Release("1.1", "x")])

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
        fails = runs("raise OSError('no such thing')")
        self.release("1.1", {"a": fails, "b": writes("/etc/known.conf", "after it\n")})
        self.repository.tree("1.2-0caramos1", {"a": writes("/etc/logo.png", "now it works\n"), "b": fails})
        status, result, printed = self.replay()
        self.assertEqual((status, printed), (1, "1.0-cinnamon-each: 1.1: unexplained: a: failed: no such thing\n"))
        self.assertEqual(result["states"][1]["migrations"], {"a": "failed: no such thing", "b": "ok"})
        # As on a machine, the next release tries it again; what comes after it is not lost here.
        self.assertEqual(result["states"][1]["system"]["/etc/known.conf"], sha256("after it\n"))
        self.assertEqual(result["states"][2]["migrations"], {"a": "ok"})
        self.explain("*\ta\tfailed: no such thing\tfor this test")
        self.assertEqual(self.replay()[0], 0)

    def test_a_line_that_no_row_names_fails_the_run(self) -> None:
        # Whatever words a migration has for it; and one that did half of its work is not "ok" either.
        half = writes("/etc/known.conf", "x\n") + "    context.log('another Cinnamenu version')\n"
        self.release("1.1", {"a": half, "b": writes("/etc/logo.png", "x\n")})
        status, result, printed = self.replay()
        self.assertEqual((status, printed),
                         (1, "1.0-cinnamon-each: 1.1: unexplained: a: another Cinnamenu version\n"))
        self.assertEqual(result["states"][1]["lines"], {"a": {"another Cinnamenu version": None}})
        self.assertEqual(result["states"][1]["migrations"], {"a": "skipped: another Cinnamenu version", "b": "ok"})

    def test_what_a_migration_says_it_wrote_is_checked(self) -> None:
        # Such a line needs no row, because the program saw the file change; also one in a home, and through a link.
        # Each write has another length: two within one tick of the clock would look like none.
        self.add_seed({"etc/skel/link": "x\n"})
        self.release("1.1", {
            "a": runs("Path(ROOT, 'home/b c').write_text('x'); context.log(f'icon in Vietnamese: {ROOT}/home/b c')"),
            "b": runs("os.symlink('known.conf', ROOT + '/etc/link'); Path(ROOT, 'etc/known.conf').write_text('x'); "
                      "context.log(f'write {ROOT}/etc/link')"),
            "c": runs("Path(ROOT, 'etc/known.conf').write_text('longer'); context.log(f'write {ROOT}/etc/logo.png')"),
        })
        (self.work / "ignored").write_text("/etc/link\tfor this test\n/etc/caramos-release\tcaramos-ota's own\n")
        lines = self.replay()[1]["states"][1]["lines"]
        self.assertEqual(set(lines), {"c"})
        self.assertRegex(*lines["c"], "^write .*/etc/logo.png$")

    def test_a_row_says_for_which_seed_and_whom(self) -> None:
        code = writes("/etc/known.conf", "x\n") + "    context.log('no /x; left')\n"
        self.release("1.1", {"a_long_name": code})
        rows = {"*\ta_long_name\tno /x; left\twhy": 0, "1.0-*\ta_*\tno *; left\twhy": 0,
                "*-xfce\ta_long_name\tno /x; left\twhy": 1, "*\tb\tno /x; left\twhy": 1, "*\ta_*\tno /x\twhy": 1}
        for row, expected in rows.items():
            with self.subTest(row=row):
                self.explain("# a comment", "", row)
                status, result, _ = self.replay()
                self.assertEqual(status, expected)
                self.assertEqual(result["states"][1]["lines"],
                                 {"a_long_name": {"no /x; left": None if expected else "why"}})
                self.assertEqual(result["states"][1]["migrations"], {"a_long_name": "skipped: no /x; left"})

    def test_a_row_has_four_or_five_columns(self) -> None:
        self.release("1.1", {})
        for row in ("*\ta\tline", "*\ta\tline\t", "\ta\tline\twhy", "*\ta\t*\twhy", "*\ta\tline\twhy\tmore\tmore",
                    "*\ta\tline\twhy\t", "*\ta\tline\twhy\t*", "*\ta\tchanged nothing\twhy"):
            with self.subTest(row=row):
                self.explain("# a comment", row)
                with self.assertRaisesRegex(ValueError, "explained, line 2"):
                    self.replay()

    def test_a_row_holds_only_for_the_line_it_needs(self) -> None:
        # A row for "changed nothing" stops covering its migration once the line that says why is gone; a line does
        # not cite itself.
        self.release("1.1", {"a": says("no Veyon here"), "b": says("something else")})
        self.explain("*\t*\tno Veyon here\tVeyon is on no ISO", "*\t*\tsomething else\tfor this test",
                     "*\t*\tchanged nothing\tit only upgrades Veyon\tno Veyon *",
                     "*\tb\tchanged nothing\tnot itself\tchanged nothing")
        status, result, printed = self.replay()
        self.assertEqual((status, printed), (1, "1.0-cinnamon-each: 1.1: unexplained: b: changed nothing\n"))
        self.assertEqual(result["states"][1]["lines"]["a"],
                         {"no Veyon here": "Veyon is on no ISO", "changed nothing": "it only upgrades Veyon"})

    def test_a_row_may_need_a_command(self) -> None:
        # As context.run_command says it; such a line needs no row itself.
        self.release("1.1", {"a": runs("print('run: true'); subprocess.run(['true'])"), "b": runs("print('run: false')")})
        self.explain("*\t*\tchanged nothing\tit only switches a unit off\trun: true")
        status, _, printed = self.replay()
        self.assertEqual(status, 1)
        self.assertNotIn(": a: ", printed)
        self.assertIn("1.1: unexplained: b: changed nothing\n", printed)

    def test_a_row_may_need_that_nothing_was_said(self) -> None:
        # For a migration that only acts in an open session, and prints nothing without one. Once it says why it does
        # nothing, or runs a command, the row is over.
        self.release("1.1", {"a": runs("pass"), "b": says("no timer file"), "c": runs("print('run: true')")})
        self.explain("*\t*\tno timer file\tfor this test",
                     "*\t*\tchanged nothing\tit only acts in an open session\tsaid nothing")
        status, result, printed = self.replay()
        self.assertEqual((status, printed.splitlines()), (1, [
            "1.0-cinnamon-each: 1.1: unexplained: b: changed nothing",
            "1.0-cinnamon-each: 1.1: unexplained: c: changed nothing"]))
        self.assertEqual(result["states"][1]["lines"]["a"], {"changed nothing": "it only acts in an open session"})

    def test_done_needs_a_change_of_the_path_it_names(self) -> None:
        self.release("1.1", {
            "a": writes("/etc/known.conf", "x\n") + "    context.log('/etc/known.conf: out of the menu')\n",
            "b": writes("/etc/logo.png", "x\n") + "    context.log('/etc/known.conf: out of the menu')\n",
            "c": writes("/etc/known.conf", "y\n") + "    context.log('make /etc: out of the menu')\n",
        })
        self.explain("*\t*\t* out of the menu\tdone")
        status, result, printed = self.replay()
        self.assertEqual((status, printed),
                         (1, "1.0-cinnamon-each: 1.1: unexplained: b: /etc/known.conf: out of the menu\n"))
        self.assertEqual(result["states"][1]["migrations"], {"a": "ok", "b": "skipped: /etc/known.conf: out of the menu",
                                                             "c": "ok"})

    def test_done_needs_a_change(self) -> None:
        self.release("1.1", {"a": writes("/etc/known.conf", "x\n") + "    context.log('out of the menu')\n",
                             "b": says("out of the menu")})
        self.explain("*\t*\tout of the menu\tdone", "*\tb\tchanged nothing\twhy\tout of the menu")
        status, result, printed = self.replay()
        self.assertEqual((status, printed), (1, "1.0-cinnamon-each: 1.1: unexplained: b: out of the menu\n"))
        self.assertEqual(result["states"][1]["migrations"],
                         {"a": "ok", "b": "skipped: out of the menu | changed nothing"})

    def test_a_migration_that_changes_nothing_needs_a_row(self) -> None:
        # Also a silent one. A change in an account is one; writing the same content again is none.
        self.release("1.1", {"a": runs("pass"), "b": writes("/etc/known.conf", "of the ISO\n"),
                             "c": runs("Path(ROOT, 'home/.config/app.rc').write_text('a=2')"),
                             "d": runs("os.mkdir(ROOT + '/home/.cache'); Path(ROOT, 'home/.cache/x').write_text('x')")})
        self.explain("*\tb\twrite file: */etc/known.conf\tthe same content")
        status, result, printed = self.replay()
        self.assertEqual((status, printed.splitlines()), (1, [
            "1.0-cinnamon-each: 1.1: unexplained: a: changed nothing",
            "1.0-cinnamon-each: 1.1: unexplained: b: changed nothing",
            "1.0-cinnamon-each: 1.1: unexplained: d: changed nothing"]))
        self.assertEqual(result["states"][1]["migrations"]["c"], "ok")

    def test_a_file_that_the_seed_lacks_turns_the_run_red(self) -> None:
        # What the check is for: whoever takes a file out of a seed, or never put it in, hears from the migration.
        copy = """
            import os
            from pathlib import Path
            def run(context):
                source, target = (Path(os.environ["FAKE_ROOT"], "etc", name) for name in ("entry", "known.conf"))
                if not source.is_file():
                    context.log(f"no {source}; nothing to hide")
                    return
                target.write_text(source.read_text())
                context.log(f"write {target}")
        """
        silent = runs("Path(ROOT, 'etc/entry').is_file() and Path(ROOT, 'etc/logo.png').write_text('x')")
        self.release("1.1", {"a_loud": textwrap.dedent(copy), "b_silent": silent})
        self.add_seed({"etc/entry": "an entry\n"})
        (self.work / "ignored").write_text("/etc/caramos-release\tcaramos-ota's own\n")
        self.assertEqual(self.replay()[::2], (0, ""))
        (self.work / "image-1.0/etc/entry").unlink()
        self.add_seed({})
        status, _, printed = self.replay()
        self.assertEqual(status, 1)
        self.assertRegex(printed, r"1\.1: unexplained: a_loud: no .*/etc/entry; nothing to hide\n")
        self.assertIn("1.1: unexplained: a_loud: changed nothing\n", printed)
        self.assertIn("1.1: unexplained: b_silent: changed nothing\n", printed)

    def test_the_other_edition_has_a_word_of_its_own(self) -> None:
        self.release("1.1", {"a": "DESKTOPS = ('xfce',)\n" + writes("/etc/known.conf", "x\n"),
                             "b": "DESKTOPS = ('cinnamon',)\n" + writes("/etc/known.conf", "y\n")})
        status, result, _ = self.replay()
        self.assertEqual((status, result["states"][1]["migrations"], result["states"][1]["lines"]),
                         (0, {"a": "other edition", "b": "ok"}, {}))
        # A seed without its desktop, or with the wrong one, is no reason.
        with mock.patch.dict(os.environ, FAKE_DESKTOP="xfce"):
            status, result, _ = self.replay()
        self.assertEqual((status, result["states"][1]["migrations"]["b"]),
                         (1, "skipped: only for cinnamon (this computer: xfce) | changed nothing"))

    def test_two_changes_within_one_tick_of_the_clock_are_two(self) -> None:
        """The same length, and the kernel's clock for files stands still for some milliseconds."""
        file = self.work / "tree/etc/known.conf"
        write(self.work, {"tree/etc/known.conf": "0"})
        watch = replay_inside.Watch(self.work / "tree", ("etc",))
        for number in range(1, 200):
            file.write_text(f"{number % 10}")
            self.assertEqual(watch.changed(), {"/etc/known.conf": sha256(f"{number % 10}")}, number)
        self.assertEqual(watch.changed(), {})

    def test_what_a_command_says_and_its_failure_are_lines(self) -> None:
        change = "Path(ROOT, 'etc/known.conf').write_text(str(context)); "
        self.release("1.1", {
            "a": runs(change + "subprocess.run(['sh', '-c', 'echo out; echo err >&2; exit 3'])"),
            "b": runs("Path(ROOT, 'etc/logo.png').write_text('x'); subprocess.run(['true'], check=True)"),
            "c": runs("Path(ROOT, 'etc/logo.png').write_text('y'); "
                      "print('2026-12-22T17:01:02.123456+07:00 [WARN] could not', file=sys.stderr)"),
        })
        self.assertEqual({who: set(lines) for who, lines in self.replay()[1]["states"][1]["lines"].items()},
                         {"a": {"out", "err", "exit 3: sh -c 'echo out; echo err >&2; exit 3'"},
                          "c": {"[WARN] could not"}})

    def test_a_migration_that_reads_a_stand_in_is_reported(self) -> None:
        # What it made of the line in the place of the content is not what it does on a machine.
        reads = runs("Path(ROOT, 'etc/logo.png').read_text(); print('text known')")
        self.release("1.1", {"a": reads, "b": runs("os.path.getsize(ROOT + '/etc/logo.png'); print('size known')"),
                             "c": runs("Path(ROOT, 'etc/logo.png').write_text('new')"), "d": reads})
        self.explain("*\t*\t* known\tfor this test", "*\t*\tchanged nothing\tfor this test\t* known")
        status, result, printed = self.replay()
        self.assertEqual((status, printed),
                         (1, "1.0-cinnamon-each: 1.1: unexplained: a: read a stand-in: /etc/logo.png\n"))
        self.assertEqual(result["states"][1]["migrations"], {
            "a": "skipped: text known | read a stand-in: /etc/logo.png | changed nothing",
            "b": "skipped: size known | changed nothing", "c": "ok", "d": "skipped: text known | changed nothing"})

    def test_what_was_made_from_a_stand_in_is_no_content_of_caramos(self) -> None:
        # A program that edits the file in place opens it where nobody watches. And a stand-in copied over a file of
        # another package keeps its original's checksum, but it is not that file's text.
        self.add_seed({"usr/share/good/other.js": "other\n"})
        self.release("1.1", {
            "a": runs("subprocess.run(['sed', '-i', '$ a CaramOS', ROOT + '/etc/logo.png'], check=True)"),
            "b": runs("shutil.copy(ROOT + '/etc/logo.png', ROOT + '/usr/share/good/patched.js')")})
        self.repository.tree("1.2-0caramos1", {"c": writes("/etc/logo.png", "whole\n")})
        status, result, printed = self.replay()
        states = result["states"]
        self.assertEqual(status, 1)
        for who, path in (("a", "/etc/logo.png"), ("b", "/usr/share/good/patched.js")):
            self.assertIn(f"1.1: unexplained: {who}: read a stand-in: {path}\n", printed)
            self.assertEqual(states[1]["changed"][path], {"as": "takeover", "by": {who: "stand-in"}})
            self.assertNotIn(path, states[1]["system"])
        self.assertEqual(states[2]["system"]["/etc/logo.png"], sha256("whole\n"))
        self.assertEqual(result["texts"], {})

    def test_a_file_taken_away_is_null(self) -> None:
        # Not "stand-in": Task 8 reads the two apart.
        self.release("1.1", {"a": runs("os.unlink(ROOT + '/etc/known.conf')")})
        states = self.replay()[1]["states"]
        self.assertEqual(states[1]["changed"]["/etc/known.conf"], {"as": "takeover", "by": {"a": None}})
        self.assertNotIn("/etc/known.conf", states[1]["system"])

    def test_a_copied_stand_in_has_no_text(self) -> None:
        self.release("1.1", {"a": runs("shutil.copy(ROOT + '/etc/logo.png', ROOT + '/usr/share/good/patched.js')")})
        self.explain("*\ta\tread a stand-in: /etc/logo.png\tcopied as it is")
        status, result, _ = self.replay()
        self.assertEqual((status, result["texts"]), (0, {}))
        self.assertEqual(result["states"][1]["system"]["/usr/share/good/patched.js"], sha256(b"\x89PNG"))

    def test_the_postinst_is_heard(self) -> None:
        script = self.work / "postinst"
        script.write_text('#!/bin/sh\necho "for $1"\necho "warning: no Cinnamon" >&2\nexit 4\n')
        with no_log():
            self.assertEqual(replay_inside.run_postinst(script), ["for configure", "warning: no Cinnamon", "exit 4"])

    def test_a_cut_pack_is_an_error_of_its_own(self) -> None:
        # Status 1 is for a path or a line that nobody knows.
        self.pack.write_bytes(self.pack.read_bytes()[:100])
        errors = io.StringIO()
        with mock.patch.object(iso_seed, "PACK", self.pack), contextlib.redirect_stderr(errors):
            self.assertEqual(replay.main(["--out", str(self.out)]), 2)
        self.assertIn("seeds.tar.xz", errors.getvalue())

    def test_an_update_that_refuses_is_reported_and_the_next_one_goes_on(self) -> None:
        # 1.0.13 found no way from 1.0.12, and was replaced before anybody got it.
        runner = f"{MODULES}/caramos_ota_update/runner.py"
        refuses = textwrap.dedent(ENGINE[runner]).replace(
            "ledger = json", 'raise RuntimeError(f"no way from {current_version}")\n        ledger = json')
        self.release("1.1", {"a": writes("/etc/known.conf", "1.1\n")}, files={runner: refuses})
        self.repository.tree("1.2-0caramos1", {"a": writes("/etc/known.conf", "1.2\n")})
        states = self.replay()[1]["states"]
        self.assertEqual(states[1]["migrations"], {replay_inside.WHOLE_UPDATE: "failed: no way from 1.0"})
        self.assertEqual(states[1]["lines"], {replay_inside.WHOLE_UPDATE: {"failed: no way from 1.0": None}})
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

    def test_what_a_package_brings_that_apt_would_upgrade(self) -> None:
        """apt-get is a stub: the file that the migration waits for is put there, on the edition with the package."""
        (migration, (older, brought)), = replay_inside.BROUGHT.items()
        asks = f"import os\ndef run(context):\n    root = os.environ['FAKE_ROOT']\n" \
               f"    there = os.path.exists(root + {brought!r})\n" \
               f"    open(root + '/etc/known.conf', 'w').write(str(there))\n"
        self.release("1.1", {"a": asks})
        self.release("1.2", {"a": asks, migration: asks})
        self.repository.commit("1.3-0caramos1", {})
        for has_it, files in ((False, {}), (True, {older[1:]: "[Xfce Panel]\n"})):
            with self.subTest(has_it):
                self.add_seed(files)
                (self.out / "1.0-cinnamon-each.json").unlink(missing_ok=True)
                states = self.replay()[1]["states"]
                self.assertEqual([state["system"]["/etc/known.conf"] for state in states[1:3]],
                                 [sha256("False"), sha256(str(has_it))])
                self.assertEqual(set(states[2]["changed"]) - {"/etc/known.conf"}, {"/etc/caramos-release"})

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
        with contextlib.redirect_stdout(io.StringIO()), no_log():
            status = replay.replay(["mint22.3-cinnamon"], None, self.out, pack=self.pack, repo=self.repository.folder,
                                   known=releases.from_git(self.repository.folder))
        self.assertEqual((status, [path.name for path in self.out.iterdir()]), (0, ["mint22.3-cinnamon-look.json"]))
        result = json.loads((self.out / "mint22.3-cinnamon-look.json").read_text())
        self.assertEqual([state["release"] for state in result["states"]], [""])

    def test_the_failure_is_reported_not_what_it_stopped(self) -> None:
        # The container that failed ends first, but its replay reads its log afterwards: the one that it stopped is done
        # before it. Under load on 22/12/2026, the replay reported the stopped one's exit 143 instead.
        def run(name: str, pack: Path, trees: Path, out: Path, containers: replay.Containers,
                image: str) -> None:
            if name.endswith("-each"):
                time.sleep(0.3)  # the other one is at work by now
                status = containers.run(["sh", "-c", "exit 9"])
                time.sleep(1)
            else:
                status = containers.run(["sh", "-c", "trap 'exit 143' TERM; sleep 30 & wait"])
            if status:
                raise replay.ReplayError(f"{name}: exit {status}")

        self.release("1.1", {})
        with mock.patch.object(replay, "run_container", run), no_log(), \
                self.assertRaisesRegex(replay.ReplayError, "1.0-cinnamon-each: exit 9"):
            replay.replay(["1.0-cinnamon"], None, self.out, pack=self.pack, jobs=2, repo=self.repository.folder,
                          known=releases.from_git(self.repository.folder))

    def test_the_stopped_one_first_while_others_wait_in_the_queue(self) -> None:
        # As above, with replays still in the queue: those that the failure takes out of it never begin, and the replay
        # waited for them. On a busy runner (23/12/2026) StopTests.test_a_failure_does_not_wait_for_the_others hung so.
        def run(name: str, pack: Path, trees: Path, out: Path, containers: replay.Containers,
                image: str) -> None:
            if name == "1.0-cinnamon-each":
                time.sleep(0.3)  # the other one is at work by now
                status = containers.run(["sh", "-c", "exit 9"])
                time.sleep(1)    # its log is read: the one it stopped is done before it
            elif name == "1.0-cinnamon-jump":
                status = containers.run(["sh", "-c", "trap 'exit 143' TERM; sleep 30 & wait"])
            else:
                time.sleep(0.5)  # one more may begin; the last one is still in the queue
                status = containers.run(["true"])
            if status:
                raise replay.ReplayError(f"{name}: exit {status}")

        self.add_seed({"etc/known.conf": "of the ISO\n"}, release="1.1")
        self.release("1.1", {})
        raised: list[BaseException] = []

        def replays() -> None:
            try:
                replay.replay(["1.0-cinnamon", "1.1-cinnamon"], None, self.out, pack=self.pack, jobs=2,
                              repo=self.repository.folder, known=releases.from_git(self.repository.folder))
            except BaseException as error:  # noqa: BLE001 - looked at below
                raised.append(error)

        with mock.patch.object(replay, "run_container", run), no_log():
            thread = threading.Thread(target=replays, daemon=True)
            thread.start()
            thread.join(30)
        self.assertFalse(thread.is_alive(), "the replay waits for replays that never begin")
        self.assertEqual([str(error) for error in raised], ["1.0-cinnamon-each: exit 9"])
        self.assertIsInstance(raised[0], replay.ReplayError)

    def test_a_container_that_was_stopped_did_not_fail(self) -> None:
        containers = replay.Containers()
        stopper = threading.Timer(0.5, containers.stop)
        stopper.start()
        self.addCleanup(stopper.cancel)
        with self.assertRaises(replay.Stopped):
            containers.run(["sh", "-c", "trap 'exit 143' TERM; sleep 30 & wait"])

    def test_a_container_that_never_began_did_not_fail(self) -> None:
        # A replay that waits in the queue and gets its turn after another one failed: that one's failure is the news.
        containers = replay.Containers()
        containers.stop()
        with self.assertRaises(replay.Stopped):
            containers.run(["false"])

    def test_a_kill_while_the_replays_are_handed_out(self) -> None:
        # The first one is at work already, and the last one not in the queue yet. On 22/12/2026, under load, a TERM at
        # that moment stopped nothing, and the replay went on for as long as its containers did.
        at_work, ended = threading.Event(), []

        def run(name: str, pack: Path, trees: Path, out: Path, containers: replay.Containers,
                image: str) -> None:
            threading.Timer(0.3, at_work.set).start()
            try:
                ended.append(containers.run(["sleep", "3"]))
            except replay.Stopped:
                ended.append("stopped")

        class Pool(replay.ThreadPoolExecutor):
            def submit(self, *args: Any, **options: Any) -> Any:
                if at_work.wait(0 if not self._threads else 30):
                    raise SystemExit(143)
                return super().submit(*args, **options)

        self.release("1.1", {})
        with mock.patch.object(replay, "run_container", run), mock.patch.object(replay, "ThreadPoolExecutor", Pool), \
                no_log(), self.assertRaises(SystemExit):
            replay.replay(["1.0-cinnamon"], None, self.out, pack=self.pack, jobs=2, repo=self.repository.folder,
                          known=releases.from_git(self.repository.folder))
        self.assertEqual(ended, ["stopped"])

    def test_an_unknown_seed(self) -> None:
        with self.assertRaisesRegex(replay.ReplayError, "9.9-xfce"):
            replay.replay(["9.9-xfce"], None, self.out, pack=self.pack, known=[])


class StopTests(TempDirTestCase):
    """Ctrl+C, `kill` and a container that fails: nothing goes on, and nothing is left."""

    # In the place of docker: a run lasts until somebody stops it, or fails as soon as another one is at work.
    DOCKER = """\
        #!/bin/sh
        [ "$1" = run ] || exit 0
        for plan; do :; done
        # First: a signal may follow the next line at once. Once: Ctrl+C reaches the whole group, and the replay sends
        # TERM as well; a second signal while the trap runs wrote a second line on 22/12/2026.
        trap 'trap "" TERM INT; echo "stopped $plan" >> "$LOG"; exit 143' TERM INT
        echo "started $plan" >> "$LOG"
        case "$plan" in *"$FAILS"*)
            while [ "$(grep -c started "$LOG")" -lt 2 ]; do sleep 0.05; done
            exit 9 ;;
        esac
        sleep 60 & wait
    """
    SCRIPT = """if True:
        import sys
        from pathlib import Path
        sys.path[:0] = [sys.argv[1], sys.argv[1] + "/../qa"]
        from adoption import iso_seed, releases, replay, seed_pack
        work = Path(sys.argv[2])
        iso_seed.PACK = replay.iso_seed.PACK = work / "seeds.tar.xz"
        releases.export_working_tree = lambda repo, out: out.mkdir()
        releases.read = lambda: []
        sys.exit(replay.main(["--out", str(work / "out"), "--jobs", sys.argv[3]]))
    """

    def start(self, jobs: int, fails: str = "nobody") -> subprocess.Popen:
        (self.work / "tmp").mkdir()
        (self.work / "bin").mkdir()
        docker = self.work / "bin/docker"
        docker.write_text(textwrap.dedent(self.DOCKER))
        docker.chmod(0o755)
        (self.work / "log").touch()
        tree = self.work / "image"
        write(tree, {"etc/x": "x\n", "var/lib/dpkg/status": "", "var/lib/dpkg/info/x.list": ""})
        for edition in ("cinnamon", "xfce"):  # two chains each, so four containers
            seed = iso_seed.make_seed(tree, [], release="1.0", edition=edition, iso_bytes=1, source="local")
            seed_pack.add(self.work / "seeds.tar.xz", seed, tree)
        environment = {**os.environ, "PATH": f"{self.work / 'bin'}:{os.environ['PATH']}",
                       "TMPDIR": str(self.work / "tmp"),
                       "LOG": str(self.work / "log"), "FAILS": fails}
        process = subprocess.Popen(
            [sys.executable, "-IBc", self.SCRIPT, str(iso_seed.HERE.parent), str(self.work), str(jobs)],
            env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        # Killed and reaped: one still running when it is collected, during a later test, warned on that test's stderr
        # (test_adoption_seed's test_add failed so after a timeout here).
        self.addCleanup(lambda: (process.kill(), process.communicate()))
        return process

    def log(self) -> list[str]:
        return (self.work / "log").read_text().split("\n")[:-1]

    def ended(self, process: subprocess.Popen, status: int, started: int) -> str:
        output = process.communicate(timeout=60)[0]
        self.assertEqual(process.returncode, status, output)
        self.assertNotIn("Traceback", output)
        self.assertEqual(sum(line.startswith("started") for line in self.log()), started)
        self.assertEqual(list((self.work / "tmp").iterdir()), [])
        self.assertEqual([path.name for path in (self.work / "out").iterdir() if path.name.startswith(".")], [])
        return output

    def signal_stops_all(self, name: signal.Signals, *, whole_group: bool) -> None:
        process = self.start(jobs=2)
        deadline = time.monotonic() + 60
        while len(self.log()) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        os.killpg(process.pid, name) if whole_group else process.send_signal(name)
        self.ended(process, 128 + name, started=2)
        self.assertEqual(sum(line.startswith("stopped") for line in self.log()), 2)

    def test_ctrl_c_stops_the_running_and_the_waiting(self) -> None:
        self.signal_stops_all(signal.SIGINT, whole_group=True)

    def test_kill_stops_the_running_and_the_waiting(self) -> None:
        self.signal_stops_all(signal.SIGTERM, whole_group=False)

    def test_a_failure_does_not_wait_for_the_others(self) -> None:
        process = self.start(jobs=2, fails="cinnamon-each")
        output = self.ended(process, 2, started=2)
        self.assertIn("1.0-cinnamon-each: exit 9", output)
        self.assertEqual(sum(line.startswith("stopped") for line in self.log()), 1)


class ImageTests(TempDirTestCase):
    """What the Dockerfile copies, and which image runs, without Docker."""

    def test_only_the_image_of_this_checkout_runs(self) -> None:
        """On 23/12/2026 another worktree built its own under the same name in the middle of a replay. Its id is no way
        out: Docker deletes an image that loses its name."""
        docker, log = self.work / "bin/docker", self.work / "log"
        write(self.work, {"bin/docker": '#!/bin/sh\necho "$*" >> "$LOG"\n'})
        docker.chmod(0o755)
        with mock.patch.dict(os.environ, PATH=f"{docker.parent}:{os.environ['PATH']}", LOG=str(log)):
            image = replay.build_image()
            replay.run_container("x-each", self.work / "pack", self.work, self.work, replay.Containers(), image)
        build, run = log.read_text().splitlines()
        self.assertIn(f" --tag {image} ", build)
        self.assertIn(f" --label {replay.IMAGE} ", build)  # `docker image prune` in the README finds the old ones by it
        self.assertIn(f" {image} --pack ", run)

    def test_every_file_in_the_image_changes_its_name(self) -> None:
        tools, names = self.work / "tools", set()
        text = (replay.HERE / "Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
        files = ["build/adoption/Dockerfile", *(source for line in text.splitlines() if line.startswith("COPY ")
                                                for source in line.split()[1:-1])]
        self.assertGreater(len(files), 6)
        write(tools, {file: "" for file in files})
        shutil.copy(replay.HERE / "Dockerfile", tools / files[0])
        with mock.patch.object(replay, "HERE", tools / "build/adoption"):
            names.add(replay.image_name())
            self.assertEqual({replay.image_name()}, names)
            for file in files:
                with (tools / file).open("a", encoding="utf-8") as content:
                    content.write("# another\n")
                names.add(replay.image_name())
        self.assertEqual(len(names), len(files) + 1)
        for name in names:
            self.assertRegex(name, f"^{replay.IMAGE}:[0-9a-f]{{16}}$")

    def test_every_module_that_the_replay_imports_is_copied(self) -> None:
        text = (replay.HERE / "Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
        for line in text.splitlines():
            if line.startswith("COPY "):
                *sources, folder = line.split()[1:]
                there = self.work / folder.strip("/")
                there.mkdir(parents=True, exist_ok=True)
                for source in sources:
                    shutil.copy(replay.HERE.parents[1] / source, there)
        entry = json.loads(text.partition("ENTRYPOINT ")[2])
        result = subprocess.run([sys.executable, *entry[1:-1], f"{self.work}{entry[-1]}", "--help"],
                                capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual((result.returncode, result.stderr), (0, ""))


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
                                          LEFTOVERS=self.work / "leftovers"),
                      mock.patch.object(replay, "EXPLAINED", self.work / "explained")):
            patch.start()
            self.addCleanup(patch.stop)
        (self.work / "takeover").write_text("/etc/known.conf\n/etc/hosts\n/usr/bin/python3.12\n/etc/logo.png\n"
                                            "/etc/os-release\n/usr/lib/os-release\n/etc/lsb-release\n/etc/issue\n"
                                            "/etc/issue.net\n/etc/linuxmint/info\n")
        (self.work / "explained").write_text("*\tthe postinst\tfor *\tfor this test\n")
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
        write(package, {"debian/changelog": f"caramos-ota ({version}-0caramos1) noble; urgency=medium\n",
                        "debian/postinst": "echo for $1; echo 'warning: no Cinnamon' >&2; exit 3\n"})

    def test_a_small_machine(self) -> None:
        account, greeter = "20260101000000_account", "20260102000000_greeter"
        self.release("1.5.4.1", {account: self.FOR_THE_ACCOUNT, greeter: self.FOR_THE_GREETER})
        self.repository.commit(tag="ota-1.5.4.1")
        self.release("1.5.4.2", {"20260103000000_known": writes("/etc/known.conf", "branch\n")})
        printed, results = io.StringIO(), []
        for out in (self.work / "first", self.work / "second"):
            with contextlib.redirect_stdout(printed), no_log():
                status = replay.replay([], "each", out, pack=self.pack, repo=self.repository.folder,
                                       known=releases.from_git(self.repository.folder))
            self.assertEqual(status, 1)
            results.append((out / "1.5.4-cinnamon-each.json").read_text())
        self.assertEqual(results[0], results[1])
        css = "/var/lib/lightdm/.config/gtk-3.0/gtk.css"
        said = [f"1.5.4-cinnamon-each: {release}: unexplained: the postinst: {line}"
                for release in ("1.5.4.1", "branch") for line in ("exit 3", "warning: no Cinnamon")]
        self.assertEqual(printed.getvalue().splitlines(), [
            f"1.5.4-cinnamon-each: 1.5.4.1: unlisted: {css}, written by {greeter}", *said] * 2)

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
