"""iso_seed and seed_pack: the small part of a released ISO that migrations touch, and the pack that holds the seeds
(docs/caramos-1.7-packages/plan-phase-2b.md, Task 6).

The images are small ISOs made here with mksquashfs and xorriso, laid out as a live ISO is. The tests that read one
skip without these tools, and fail in CI. The remote test needs Docker and the network (for its container's packages),
so it runs only with CARAMOS_RANGE_TEST=1; it reads the ISO from a server on 127.0.0.1.
"""

from __future__ import annotations

import contextlib
import hashlib
import http.server
import io
import json
import lzma
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

from adoption import iso_seed, seed_pack

from .support import require_tools

DPKG = "var/lib/dpkg"
OLD = "202001010000"  # touch -t: the time of every file that both images hold
SECRETS = (
    "etc/passwd", "etc/passwd-", "etc/group", "etc/shadow", "etc/shadow-", "etc/gshadow", "etc/machine-id",
    "etc/ssh/ssh_host_ed25519_key", "etc/NetworkManager/system-connections/home.nmconnection",
    "etc/veyon/keys/x", "etc/veyon/keys/private/lab/key",
)
STATUS = """\
Package: good
Status: install ok installed
Architecture: all
Multi-Arch: same
Version: 1.2-3
Conffiles:
 /etc/default/good {conffile}
 /etc/default/new newconffile
Description: a package
 with a second line

Package: gone
Status: deinstall ok config-files
Version: 9
"""


def md5(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def write(root: Path, files: dict[str, str | bytes]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode() if isinstance(content, str) else content)


def make_iso(tree: Path, iso: Path) -> Path:
    """An ISO that holds the tree at /casper/filesystem.squashfs, every entry of the tree with the same old time."""
    layout = iso.with_suffix(".layout")
    (layout / "casper").mkdir(parents=True)
    subprocess.run(["find", str(tree), "-exec", "touch", "-h", "-t", OLD, "{}", "+"], check=True)
    subprocess.run(
        ["mksquashfs", str(tree), str(layout / "casper/filesystem.squashfs"), "-quiet", "-no-progress", "-all-root"],
        check=True, stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        ["xorriso", "-no_rc", "-as", "mkisofs", "-quiet", "-R", "-V", "CaramOS", "-o", str(iso), str(layout)],
        check=True, capture_output=True,
    )
    shutil.rmtree(layout)
    return iso


def names(tree: Path) -> set[str]:
    """Every file and link of a tree, as absolute paths."""
    return {f"/{path.relative_to(tree)}" for path in tree.rglob("*") if path.is_symlink() or not path.is_dir()}


def snapshot(tree: Path) -> dict[str, tuple[str, int, str]]:
    """Kind, mode and content (or target) of every entry of a tree."""
    out = {}
    for path in sorted(tree.rglob("*")):
        info = path.lstat()
        kind = stat.S_IFMT(info.st_mode)
        content = (
            os.readlink(path) if path.is_symlink()
            else "" if path.is_dir()
            else hashlib.sha256(path.read_bytes()).hexdigest()
        )
        out[str(path.relative_to(tree))] = (oct(kind), stat.S_IMODE(info.st_mode), content)
    return out


def allow_every_content(case: TempDirTestCase, rows: str = "/*\tGPL-3+\tthese tests\n") -> None:
    """Give the pack a licences.tsv of the test's own; by default one row that allows every content."""
    file = case.work / "licences.tsv"
    file.write_text(rows + "good\tGPL-3+\n")
    patch = mock.patch.object(seed_pack, "LICENCES", file)
    patch.start()
    case.addCleanup(patch.stop)


class TempDirTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="iso-seed-test-"))
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)


class ImageTestCase(TempDirTestCase):
    """A CaramOS image: a package `good`, files CaramOS wrote, and every secret an ISO could hold."""

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("mksquashfs", "unsquashfs", "xorriso")

    def setUp(self) -> None:
        super().setUp()
        self.tree = self.work / "image"
        write(self.tree, {
            "etc/default/good": "edited\n",
            "etc/default/name with spaces": "spaces\n",
            "etc/default/[wght].conf": "brackets\n",
            "etc/issue": "not a seed folder\n",
            "usr/lib/good/tool": "tool\n",
            "usr/share/x/y.conf": "literal\n",
            "usr/share/x/other.conf": "not named\n",
            "usr/share/icons/Big/a.svg": "bulk\n",
            "usr/share/icons/Big/named.svg": "bulk, named by a migration\n",
            "usr/share/shipped/whole/deep/file": "whole\n",
            f"{DPKG}/status": STATUS.format(conffile=md5("as shipped\n")),
            f"{DPKG}/diversions": "",
            f"{DPKG}/info/good:amd64.list":
                "/.\n/etc\n/etc/default\n/etc/default/good\n/lib\n/lib/good\n/lib/good/tool\n",
            f"{DPKG}/info/good:amd64.md5sums": f"{md5('tool as shipped')}  lib/good/tool\n",
            f"{DPKG}/info/good:amd64.postinst": "#!/bin/sh\n",
            **{name: f"secret of {name}\n" for name in SECRETS},
        })
        (self.tree / "etc/firefox/empty").mkdir(parents=True)
        (self.tree / "usr/share/nemo/actions").mkdir(parents=True)
        (self.tree / "usr/lib/good/tool").chmod(0o755)
        (self.tree / "lib").symlink_to("usr/lib")
        (self.tree / "etc/default/link").symlink_to("../issue")
        self.out = self.work / "out"
        allow_every_content(self)

    def image(self, name: str = "caramos.iso", tree: Path | None = None) -> Path:
        return make_iso(tree or self.tree, self.work / name)

    def seed(self, tree: Path, paths: list[str]) -> seed_pack.Seed:
        return iso_seed.make_seed(tree, paths, release="1.0", edition="cinnamon", iso_bytes=1, source="local")

    def extract(self, paths: list[str]) -> seed_pack.Seed:
        iso_seed.extract(self.image(), self.out, paths)
        return self.seed(self.out, paths)


class ExtractTests(ImageTestCase):
    def test_extract_listed_paths_only(self) -> None:
        seed = self.extract(["/etc/default/", "/usr/share/x/y.conf", "/usr/share/shipped/whole/", "/usr/share/missing"])
        self.assertEqual(set(seed.files), {
            "/etc/default/good", "/etc/default/name with spaces", "/etc/default/[wght].conf", "/usr/share/x/y.conf",
            "/usr/share/shipped/whole/deep/file",
        })
        # Next to them the tree holds only what the index is made from: dpkg's records, without the scripts.
        self.assertEqual(names(self.out) - set(seed.files) - set(seed.links), {
            f"/{DPKG}/status", f"/{DPKG}/diversions", f"/{DPKG}/info/good:amd64.list",
            f"/{DPKG}/info/good:amd64.md5sums",
        })
        self.assertEqual((self.out / "usr/share/x/y.conf").read_text(), "literal\n")

    def test_denied_paths_never_extracted(self) -> None:
        asked = [*(f"/{name}" for name in SECRETS), "/etc/", "/", "/etc/veyon/", "/etc/veyon/keys/", "/etc/ssh/"]
        calls = []
        run = subprocess.run

        def spy(cmd: list[str], **options: object) -> object:
            if "-extract-file" in cmd:
                calls.append(Path(cmd[cmd.index("-extract-file") + 1]).read_text().splitlines())
            return run(cmd, **options)

        with mock.patch.object(iso_seed.subprocess, "run", spy):
            iso_seed.extract(self.image(), self.out, asked)
        seed = self.seed(self.out, asked)
        # Not filtered afterwards: unsquashfs was never asked for one of them, nor for a folder that holds one.
        self.assertTrue(calls)
        asked_of_unsquashfs = {name for call in calls for name in call}
        self.assertIn("etc/default/good", asked_of_unsquashfs)
        self.assertEqual(asked_of_unsquashfs & set(SECRETS), set())
        self.assertEqual({name for name in asked_of_unsquashfs if (self.tree / name).is_dir() and name != "lib"}, set())
        self.assertNotIn("secret", "".join(p.read_text() for p in self.out.rglob("*") if p.is_file()))
        index = json.dumps(seed_pack.as_json(seed))
        for name in SECRETS:
            self.assertFalse((self.out / name).exists(), name)
            self.assertNotIn(name, index)
        self.assertNotIn("/etc/veyon/keys", index)

    def test_a_denied_name_cannot_reach_unsquashfs(self) -> None:
        image = self.image()
        for name in ("/etc/shadow", "/etc/veyon/keys/x", "/etc/ssh/ssh_host_ed25519_key"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "denied"):
                iso_seed._unpack(image, self.out, iso_seed.read_listing(image), ["/etc/issue", name])
        self.assertFalse(self.out.exists())

    def test_every_secret_of_the_plan_is_denied(self) -> None:
        for path in ("/etc/shadow", "/etc/gshadow", "/etc/machine-id", "/etc/ssh/ssh_host_rsa_key", "/etc/passwd",
                     "/etc/group", "/etc/NetworkManager/system-connections", "/etc/veyon/keys",
                     "/etc/NetworkManager/system-connections/a", "/etc/veyon/keys/public/x", "/etc/shadow-"):
            self.assertTrue(iso_seed.denied(path), path)
        for path in ("/etc/default/grub", "/etc/groups.conf", "/etc/veyon", "/etc/ssh-client", "/etc"):
            self.assertFalse(iso_seed.denied(path), path)

    def test_a_folder_never_brings_bulk(self) -> None:
        write(self.tree, {"usr/share/x/__pycache__/m.cpython-312.pyc": "byte code\n"})
        seed = self.extract(["/usr/share/", "/usr/share/icons/Big/named.svg"])
        self.assertIn("/usr/share/x/y.conf", seed.files)
        self.assertEqual([path for path in seed.files if "/icons/" in path], ["/usr/share/icons/Big/named.svg"])
        self.assertEqual([path for path in [*seed.files, *seed.dirs] if "__pycache__" in path], [])

    def test_a_leftover_is_read_in_a_bulk_folder_too(self) -> None:
        # What the handover may delete needs its checksum, a picture's as well (plan-phase-2d.md, B-LEFT).
        write(self.tree, {f"usr/share/backgrounds/caramos/{name}.png": f"picture {name}\n" for name in ("a", "b")})
        (self.tree / "usr/share/backgrounds/caramos/default.png").symlink_to("a.png")
        leftovers, takeover = self.work / "leftovers", self.work / "takeover-paths.txt"
        takeover.write_text("/usr/share/backgrounds/caramos/b.png  # overlay\n")
        write(leftovers, {"20-boot.txt": "".join(f"/usr/share/backgrounds/caramos/{name}  # moved\n"
                                                 for name in ("a.png", "default.png", ""))})
        with mock.patch.multiple(iso_seed, LEFTOVERS=leftovers, TAKEOVER=takeover):
            seed = self.extract(iso_seed.seed_paths([]))
        pictures = {path: entry["sha256"] for path, entry in seed.files.items() if "backgrounds" in path}
        self.assertEqual(pictures, {"/usr/share/backgrounds/caramos/a.png": sha256("picture a\n")})
        self.assertEqual(seed.links["/usr/share/backgrounds/caramos/default.png"], "a.png")
        self.assertIn("/usr/share/backgrounds/caramos", seed.dirs)
        seed_pack.add(self.work / "seeds.tar.xz", seed, self.out)
        self.assertIn("/usr/share/backgrounds/caramos/a.png",
                      seed_pack.unpack(self.work / "seeds.tar.xz", seed.key, self.work / "unpacked"))

    def test_links_and_dirs_recorded(self) -> None:
        seed = self.extract(["/etc/default/", "/etc/firefox/", "/usr/share/nemo/actions", "/usr/share/x",
                             "/lib/good/tool"])
        self.assertEqual(seed.links, {"/etc/default/link": "../issue"})
        # A folder named without a final slash is there, its content is not; an empty folder is kept.
        self.assertEqual(seed.dirs, ["/etc/default", "/etc/firefox", "/etc/firefox/empty", "/usr/share/nemo/actions",
                                     "/usr/share/x"])
        self.assertNotIn("/usr/share/x/y.conf", seed.files)
        # A path through a linked folder is taken where the link leads. /lib itself is left out: every system has it.
        self.assertIn("/usr/lib/good/tool", seed.files)

    def test_a_named_link_brings_its_target(self) -> None:
        (self.tree / "usr/share/icons/Light").mkdir()
        (self.tree / "usr/share/icons/Light/symbolic").symlink_to("../Big")
        (self.tree / "usr/share/loop").symlink_to("loop")
        seed = self.extract(["/etc/default/link", "/usr/share/icons/Light/symbolic/named.svg", "/usr/share/loop"])
        self.assertEqual(set(seed.files), {"/etc/issue", "/usr/share/icons/Big/named.svg"})
        self.assertEqual(seed.links, {
            "/etc/default/link": "../issue", "/usr/share/icons/Light/symbolic": "../Big", "/usr/share/loop": "loop",
        })

    def test_recorded_md5(self) -> None:
        (self.tree / "etc/default/good").chmod(0o640)
        seed = self.extract(["/etc/default/", "/usr/lib/good/tool"])
        self.assertEqual(seed.files["/etc/default/good"], {
            "sha256": sha256("edited\n"), "mode": "0640",
            "owner": "good", "recorded_md5": md5("as shipped\n"), "text": True,
        })
        # From md5sums, where dpkg still says /lib for what lies in /usr/lib.
        self.assertEqual(seed.files["/usr/lib/good/tool"], {
            "sha256": sha256("tool\n"), "mode": "0755", "owner": "good", "recorded_md5": md5("tool as shipped"),
            "text": True,
        })
        self.assertEqual(seed.files["/etc/default/name with spaces"]["owner"], None)
        self.assertEqual(seed.files["/etc/default/name with spaces"]["recorded_md5"], None)
        self.assertEqual(seed.packages, {"good": "1.2-3"})

    def test_a_diverted_file_keeps_its_owner(self) -> None:
        # dpkg writes good's file to the .distrib name; what lies at the old name is not good's.
        write(self.tree, {
            "etc/default/good.distrib": "as shipped\n",
            f"{DPKG}/diversions": "/etc/default/good\n/etc/default/good.distrib\n:\n",
        })
        seed = self.extract(["/etc/default/"])
        self.assertEqual(seed.files["/etc/default/good"]["owner"], None)
        self.assertEqual(seed.files["/etc/default/good.distrib"]["owner"], "good")
        self.assertEqual(seed.files["/etc/default/good.distrib"]["recorded_md5"], md5("as shipped\n"))

    def test_folders_do_not_depend_on_the_umask(self) -> None:
        # `shipped` is named by nobody: it is only on the way to a folder that is.
        self.addCleanup(os.umask, os.umask(0o002))
        self.extract(["/usr/share/shipped/whole", "/etc/default/"])
        modes = {str(path.relative_to(self.out)): stat.S_IMODE(path.stat().st_mode)
                 for path in self.out.rglob("*") if path.is_dir() and not path.is_symlink()}
        self.assertIn("usr/share/shipped", modes)
        self.assertEqual(set(modes.values()), {0o755}, modes)

    def test_only_into_an_empty_folder(self) -> None:
        write(self.out, {"left-over": "from another image\n"})
        with self.assertRaisesRegex(iso_seed.SeedError, "not empty"):
            iso_seed.extract(self.image(), self.out, ["/etc/default/"])

    def test_what_is_no_file_is_refused(self) -> None:
        # A listing can lie: names with a newline write lines of their own. A pipe would be read for ever.
        os.mkfifo(self.tree / "etc/default/pipe")
        image, names = self.image(), ["/etc/default/good", "/etc/default/pipe"]
        honest = iso_seed.read_listing(image)
        for listing in (honest, honest | {names[1]: iso_seed.Entry("f", "5", "2020-01-01 00:00:00", None)}):
            with self.assertRaisesRegex(iso_seed.SeedError, "neither a file nor a link: /etc/default/pipe"):
                iso_seed._unpack(image, self.out, listing, names)

    def test_a_file_that_is_too_large_is_refused(self) -> None:
        with mock.patch.object(iso_seed, "MAX_FILE", 8):
            with self.assertRaisesRegex(iso_seed.SeedError, "/etc/default/\\[wght\\].conf has 9 bytes"):
                self.extract(["/etc/default/"])
        # Known from the listing, so nothing is written first: a disk can be full before a check comes after.
        self.assertEqual(names(self.out), set())

    def test_not_a_live_image(self) -> None:
        text = self.work / "text.iso"
        text.write_text("not an ISO\n")
        with self.assertRaisesRegex(iso_seed.SeedError, "text.iso"):
            iso_seed.extract(text, self.out, ["/etc/default/"])
        subprocess.run(["xorriso", "-no_rc", "-as", "mkisofs", "-quiet", "-o", str(self.work / "empty.iso"),
                        str(self.tree / "etc/firefox")], check=True, capture_output=True)
        with self.assertRaisesRegex(iso_seed.SeedError, "filesystem.squashfs"):
            iso_seed.extract(self.work / "empty.iso", self.out, ["/etc/default/"])

    def test_a_cut_image_is_an_error(self) -> None:
        image = self.image()
        with image.open("r+b") as file:
            file.truncate(iso_seed.squashfs_offset(image) + 200)
        with self.assertRaises(iso_seed.SeedError):
            iso_seed.extract(image, self.out, ["/etc/default/"])


class SeedPathsTests(TempDirTestCase):
    def migration(self, source: str, release: str = "1.0") -> Path:
        tree = self.work / release
        write(tree, {"lib/caramos_ota_update/migrations/2026_x/migration.py": source})
        return tree

    def test_literals_become_seed_paths(self) -> None:
        first = self.migration('from pathlib import Path\nTARGET = Path("/usr/share/x/y.conf")\n', "1.0")
        second = self.migration(
            'def f(root):\n    open("/usr/share/x/only-in-1.1.conf")\n    print("a /usr/share/z")\n', "1.1"
        )
        paths = iso_seed.seed_paths([first, second])
        self.assertIn("/usr/share/x/y.conf", paths)
        self.assertIn("/usr/share/x/only-in-1.1.conf", paths)
        self.assertNotIn("/usr/share/z", paths)
        self.assertEqual(paths, sorted(set(paths)))

    def test_joined_paths_become_seed_paths(self) -> None:
        # SHARE / NAME / "z" is as much a path the migration looks at as one written in one piece.
        tree = self.migration(
            'from pathlib import Path\nSHARE = Path("/usr/share")\nNAME = "x@y"\nBOTH = SHARE / NAME\n'
            'def f(other):\n    return (BOTH / "applet.js").exists() or SHARE / other / "no"\n'
        )
        paths = iso_seed.seed_paths([tree])
        self.assertIn("/usr/share/x@y", paths)
        self.assertIn("/usr/share/x@y/applet.js", paths)
        self.assertFalse([path for path in paths if path.endswith("/no")])

    def test_what_is_no_path_is_left_out(self) -> None:
        tree = self.migration('A = "/"\nB = "/etc/x\\nsecond line"\nC = "/../etc/shadow"\nD = "//usr//share/./q/"\n')
        paths = iso_seed.seed_paths([tree])
        self.assertIn("/usr/share/q", paths)
        self.assertFalse([path for path in paths if path in ("", "/", "//") or "\n" in path or ".." in path])

    def test_the_folders_and_the_state_files(self) -> None:
        paths = iso_seed.seed_paths([])
        for path in ("/etc/dconf/", "/etc/skel/", "/usr/local/share/dbus-1/", "/usr/share/xfce4/panel/plugins/",
                     "/var/lib/lightdm/.config/", "/usr/bin/caramos-theme-apply",
                     "/var/lib/caramos-ota/migrations.json", "/var/lib/caramos-ota/state.json"):
            self.assertIn(path, paths)

    def test_lists_outside_bulk_folders_whole(self) -> None:
        takeover, leftovers = self.work / "takeover-paths.txt", self.work / "leftovers"
        takeover.write_text("/usr/share/caramos  # overlay: directory\n/usr/share/icons/Tela-circle  # fetched\n")
        write(leftovers, {
            "20-a.txt": "# comment\n/usr/share/themes/Old/index.theme  # reason\n/usr/share/themes/Old/  # reason\n"
                        "/usr/lib/old  # reason\n",
            "README": "/not/a/list\n",
        })
        with mock.patch.multiple(iso_seed, TAKEOVER=takeover, LEFTOVERS=leftovers):
            paths = iso_seed.seed_paths([])
        self.assertLess({"/usr/share/caramos", "/usr/share/caramos/"}, set(paths))
        self.assertIn("/usr/lib/old/", paths)
        # dpkg overwrites what lies in these folders: only a leftover that somebody named is needed, never a theme.
        self.assertIn("/usr/share/themes/Old/index.theme", paths)
        self.assertIn("/usr/share/themes/Old", paths)
        self.assertFalse([path for path in paths if "Tela-circle" in path])
        self.assertFalse({"/not/a/list", "/usr/share/themes/Old/"} & set(paths))

    def test_no_denied_path(self) -> None:
        tree = self.migration('A = "/etc/shadow"\nB = "/etc/veyon/keys/private"\nC = "/etc/veyon"\n')
        paths = iso_seed.seed_paths([tree])
        self.assertIn("/etc/veyon", paths)
        self.assertEqual([path for path in paths if iso_seed.denied(path.rstrip("/"))], [])

    def test_history_tree_has_every_version(self) -> None:
        require_tools("git")
        repo = self.work / "repo"
        name = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/migrations/v1/migration.py"

        def git(*args: str) -> None:
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-C", str(repo), *args],
                           check=True, capture_output=True)

        repo.mkdir()
        git("init", "-q")
        for text in ('A = "/etc/first"\n', 'A = "/etc/second"\n'):
            write(repo, {name: text, "other/x.py": 'A = "/etc/not-a-migration"\n'})
            git("add", "-A")
            git("commit", "-q", "-m", "x")
        git("rm", "-q", "-r", "packages")
        git("commit", "-q", "-m", "gone")
        paths = iso_seed.seed_paths([iso_seed.history_tree(repo, self.work / "history")])
        self.assertIn("/etc/first", paths)
        self.assertIn("/etc/second", paths)
        self.assertNotIn("/etc/not-a-migration", paths)
        # A shallow clone would give a shorter list without a word.
        git("clone", "-q", "--depth", "1", f"file://{repo}", str(self.work / "shallow"))
        with self.assertRaisesRegex(iso_seed.SeedError, "shallow"):
            iso_seed.history_tree(self.work / "shallow", self.work / "short")


class UnlistedTests(ImageTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.mint_tree = self.work / "mint"
        shutil.copytree(self.tree, self.mint_tree, symlinks=True)
        self.takeover, self.ignored = self.work / "takeover-paths.txt", self.work / "ignored-paths.txt"
        self.takeover.write_text("/etc/listed.conf  # hook 0100\n/etc/listed-folder  # overlay: directory\n")
        self.ignored.write_text("# comment\n/var/cache/\tcaches\n/etc/one\ta reason\n")
        patch = mock.patch.multiple(iso_seed, TAKEOVER=self.takeover, IGNORED=self.ignored)
        patch.start()
        self.addCleanup(patch.stop)

    def unlisted(self) -> list[str]:
        return iso_seed.unlisted(self.image("caramos.iso"), self.image("mint.iso", self.mint_tree))

    def test_unlisted_reports_an_unowned_file(self) -> None:
        self.assertEqual(self.unlisted(), [])
        shutil.rmtree(self.work / "caramos.iso.layout", ignore_errors=True)
        write(self.tree, {
            "etc/new.conf": "nobody knows\n", "etc/listed.conf": "", "etc/one": "", "etc/two": "",
            "var/cache/deep/x": "", "usr/share/x/y.conf": "literal, changed\n", "usr/lib/good/tool": "tool, changed\n",
            "usr/lib/python3/__pycache__/m.cpython-312.pyc": "",
            # A folder in the list says nothing about what lies in it.
            "etc/listed-folder/hidden.desktop": "",
        })
        (self.tree / "etc/new-link").symlink_to("new.conf")
        (self.work / "caramos.iso").unlink()
        (self.work / "mint.iso").unlink()
        self.assertEqual(self.unlisted(), [
            "/etc/listed-folder/hidden.desktop", "/etc/new-link", "/etc/new.conf", "/etc/two", "/usr/share/x/y.conf",
        ])

    def test_a_fetched_folder_hides_no_file_of_caramos(self) -> None:
        # What a hook fetches is ignored as it comes; a file that CaramOS adds to it, or that a migration changes in a
        # replay, where nothing is fetched, is not.
        ignored = {"/usr/share/icons/Tela/": "fetched: hook 0100-c", "/usr/share/x/a.js": "fetched: hook 0170-b",
                   "/var/cache/": "caches"}
        for path, in_an_image, in_a_replay in (
            ("/usr/share/icons/Tela/16/start-here.svg", True, False),
            ("/usr/share/icons/Tela/16/caramos-logo.svg", False, False),
            ("/usr/share/icons/Tela/16/x.svg.CaramOS-backup", False, False),
            ("/usr/share/icons/Tela/symbolic/fcitx-lotus-default.svg", False, False),
            ("/usr/share/x/a.js", True, False), ("/usr/share/x/b.js", False, False),
            ("/var/cache/caramos/x", True, True),
        ):
            with self.subTest(path=path):
                self.assertEqual(iso_seed.is_ignored(path, ignored), in_an_image)
                self.assertEqual(iso_seed.is_ignored(path, ignored, replay=True), in_a_replay)

    def test_a_listed_path_counts_where_its_links_lead(self) -> None:
        for tree in (self.tree, self.mint_tree):
            write(tree, {"usr/share/Dark/keep": ""})
            (tree / "usr/share/Light").symlink_to("Dark")
        self.takeover.write_text("/usr/share/Light/lotus.svg  # migration: written through the link\n")
        write(self.tree, {"usr/share/Dark/lotus.svg": ""})
        self.assertEqual(self.unlisted(), [])

    def test_an_ignored_path_needs_a_reason(self) -> None:
        for line in ("/etc/one", "/etc/one\t", "/etc/one a reason", "etc/one\ta reason"):
            with self.subTest(line=line):
                self.ignored.write_text(f"# comment\n{line}\n")
                with self.assertRaisesRegex(ValueError, "ignored-paths.txt, line 2"):
                    iso_seed.read_ignored(self.ignored)

    def test_the_committed_lists_are_read(self) -> None:
        lines = iso_seed.read_ignored(Path(iso_seed.__file__).with_name("ignored-paths.txt"))
        self.assertTrue(lines)
        # What the 1.7 packages take over is not something to ignore.
        research = iso_seed.REPO / "docs/caramos-1.7-packages/research"
        listed = set(iso_seed.file_owners.read_paths(research / "takeover-paths.txt"))
        self.assertEqual(listed & set(lines), set())


class PackTests(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.pack = self.work / "seeds.tar.xz"
        allow_every_content(self)

    def tree(self, name: str, files: dict[str, str | bytes]) -> Path:
        tree = self.work / name
        write(tree, files)
        for path in tree.rglob("*"):
            if path.is_file():
                path.chmod(0o644)
        return tree

    def seed(self, tree: Path, edition: str = "cinnamon", **changes: object) -> seed_pack.Seed:
        write(tree, {f"{DPKG}/status": "", f"{DPKG}/diversions": ""})
        (tree / DPKG / "info").mkdir(exist_ok=True)
        fields = {"release": "1.0", "edition": edition, "iso_bytes": 5, "source": "local", **changes}
        return iso_seed.make_seed(tree, [], **fields)

    def test_pack_is_reproducible(self) -> None:
        one = self.tree("one", {"etc/a": "a\n", "etc/b": "b\n"})
        two = self.tree("two", {"etc/a": "a, changed\n", "etc/c": "c\n"})
        seeds = [(self.seed(one, "cinnamon"), one), (self.seed(two, "xfce"), two)]
        packs = [self.work / "first.tar.xz", self.work / "second.tar.xz"]
        for seed, tree in seeds:
            seed_pack.add(packs[0], seed, tree)
        for path in one.rglob("*"):
            os.utime(path, (1, 1))
        # The other order, another time, and a first version of a seed that is replaced: its content is gone again.
        old = self.tree("old", {"etc/a": "never shipped\n", "etc/logo.png": "b\n"})
        seed_pack.add(packs[1], self.seed(old, "cinnamon"), old)
        for seed, tree in reversed(seeds):
            seed_pack.add(packs[1], seed, tree)
        self.assertEqual(packs[0].read_bytes(), packs[1].read_bytes())
        with tarfile.open(packs[0]) as archive:
            members = archive.getmembers()
        self.assertEqual(members[0].name, "index.json")
        self.assertEqual([m.name for m in members[1:]], sorted(m.name for m in members[1:]))
        self.assertEqual({(m.mtime, m.uid, m.gid, m.uname, m.gname, m.mode) for m in members},
                         {(0, 0, 0, "", "", 0o644)})

    def test_pack_deduplicates(self) -> None:
        one = self.tree("one", {"etc/a": "same\n", "etc/copy": "same\n", "etc/own": "one\n"})
        two = self.tree("two", {"etc/a": "same\n"})
        seed_pack.add(self.pack, self.seed(one, "cinnamon"), one)
        seed_pack.add(self.pack, self.seed(two, "xfce"), two)
        with tarfile.open(self.pack) as archive:
            blobs = [name for name in archive.getnames() if name.startswith("blobs/")]
        self.assertEqual(blobs, sorted(f"blobs/{sha256(text)}" for text in ("same\n", "one\n")))
        self.assertEqual(sorted(seed_pack.load(self.pack)), ["1.0-cinnamon", "1.0-xfce"])

    def test_unpack_gives_the_tree_back(self) -> None:
        tree = self.tree("one", {
            "etc/a": "a\n", "etc/really-empty": "", "usr/share/x/logo.png": b"\x89PNG", "usr/bin/prog": b"\x7fELF\x02",
            "usr/share/x/big": b"0" * (seed_pack.MAX_CONTENT + 1), "usr/share/x/limit": b"0" * seed_pack.MAX_CONTENT,
        })
        (tree / "etc/a").chmod(0o600)
        (tree / "usr/bin/prog").chmod(0o755)
        (tree / "etc/link").symlink_to("a")
        (tree / "etc/empty").mkdir()
        seed = self.seed(tree)
        seed_pack.add(self.pack, seed, tree)
        self.assertEqual(seed_pack.load(self.pack)["1.0-cinnamon"], seed)

        out = self.work / "out"
        without_content = seed_pack.unpack(self.pack, "1.0-cinnamon", out)
        # Pictures, programs and large files keep their checksum only.
        self.assertEqual(without_content, ["/usr/bin/prog", "/usr/share/x/big", "/usr/share/x/logo.png"])
        self.assertEqual({str(p.relative_to(out)): p.stat().st_size for p in out.rglob("*")
                          if p.is_file() and f"/{p.relative_to(out)}" not in without_content},
                         {"etc/a": 2, "etc/link": 2, "etc/really-empty": 0, "usr/share/x/limit": seed_pack.MAX_CONTENT})
        self.assertEqual(stat.S_IMODE((out / "etc/a").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((out / "usr/bin/prog").stat().st_mode), 0o755)
        self.assertEqual(os.readlink(out / "etc/link"), "a")
        self.assertTrue((out / "etc/empty").is_dir())

    def test_stand_in_names_its_original(self) -> None:
        # Never an empty file: some real files are empty, and the replay has to tell the two apart.
        tree = self.tree("one", {
            "etc/really-empty": "", "usr/share/x/logo.png": b"\x89PNG", "usr/bin/prog": b"\x7fELF",
        })
        seed_pack.add(self.pack, self.seed(tree), tree)
        out = self.work / "out"
        write(out, {"usr/share/x/logo.png": "the container's own picture\n"})
        seed_pack.unpack(self.pack, "1.0-cinnamon", out)
        for path, content in (("usr/share/x/logo.png", b"\x89PNG"), ("usr/bin/prog", b"\x7fELF")):
            line = f"caramos-seed-stand-in {hashlib.sha256(content).hexdigest()}\n"
            self.assertEqual((out / path).read_text(), line)
        self.assertEqual((out / "etc/really-empty").read_bytes(), b"")

    def test_a_stand_in_is_no_program(self) -> None:
        # Two seeds unpacked into one place: the second one's stand-in names the second one's program.
        one = self.tree("one", {"usr/bin/prog": b"\x7fELF one"})
        two = self.tree("two", {"usr/bin/prog": b"\x7fELF two"})
        for tree, edition in ((one, "cinnamon"), (two, "xfce")):
            (tree / "usr/bin/prog").chmod(0o755)
            seed_pack.add(self.pack, self.seed(tree, edition), tree)
        out = self.work / "out"
        for edition, content in (("cinnamon", b"\x7fELF one"), ("xfce", b"\x7fELF two")):
            seed_pack.unpack(self.pack, f"1.0-{edition}", out)
            self.assertEqual((out / "usr/bin/prog").read_text(),
                             f"caramos-seed-stand-in {hashlib.sha256(content).hexdigest()}\n")

    def test_content_needs_a_licence(self) -> None:
        # The repository is public: what nobody may pass on, or nobody knows about, keeps its checksum only.
        allow_every_content(self, "/etc/private/*\t-\tsomebody's ids\n/etc/known*\tMIT\tsomebody\n")
        tree = self.tree("one", {f"etc/{name}": f"{name}\n" for name in (
            "known-a", "unknown", "private/ids", "of-good", "of-odd",
        )} | {"etc/known.svg": "<svg/>", "etc/unknown.svg": "<svg/>"})
        write(tree, {f"{DPKG}/status": "", f"{DPKG}/diversions": "",
                     f"{DPKG}/info/good.list": "/etc/of-good\n/etc/private/ids\n",
                     f"{DPKG}/info/odd.list": "/etc/of-odd\n"})
        seed = iso_seed.make_seed(tree, [], release="1.0", edition="cinnamon", iso_bytes=5, source="local")
        self.assertEqual(seed_pack.add(self.pack, seed, tree).unknown, ["/etc/unknown", "odd"])
        self.assertEqual(seed_pack.unpack(self.pack, seed.key, self.work / "out"),
                         ["/etc/known.svg", "/etc/of-odd", "/etc/private/ids", "/etc/unknown", "/etc/unknown.svg"])

    def test_what_stays_out_stays_out_everywhere(self) -> None:
        # The same bytes under a second name, which another row allows, and in another seed.
        allow_every_content(self, "/etc/private/*\t-\tsomebody's ids\n/etc/open/*\tMIT\tsomebody\n")
        one = self.tree("one", {"etc/private/ids": "ids\n", "etc/private/empty": "", "etc/open/copy": "ids\n",
                                "etc/open/empty": "", "etc/open/own": "own\n"})
        two = self.tree("two", {"etc/open/other": "ids\n"})
        for trees in ((one, two), (two, one)):
            self.pack.unlink(missing_ok=True)
            for tree in trees:
                seed_pack.add(self.pack, self.seed(tree, "xfce" if tree is two else "cinnamon"), tree)
            with tarfile.open(self.pack) as archive:
                blobs = {name for name in archive.getnames() if name.startswith("blobs/")}
            # An empty file is nobody's work.
            self.assertEqual(blobs, {f"blobs/{sha256(text)}" for text in ("own\n", "")})

    def test_a_content_known_by_its_checksum_stays_out(self) -> None:
        # Nor is its package named as one without a licence, or the seed as one to extract again.
        allow_every_content(self)
        only = self.work / "checksum-only.tsv"
        only.write_text(f"# <path> <sha256> <release> <migration> <reason>\n/etc/a\t{sha256('old')}\t1.5.0 m\twhy\n"
                        f"/etc/b\t{sha256('older')}\t-\twhy\n")
        self.assertEqual(seed_pack.read_checksum_only(only), {
            sha256("old"): ("/etc/a", sha256("old"), "1.5.0", "m"), sha256("older"): ("/etc/b", sha256("older"), "", "")})
        tree = self.tree("one", {"etc/a": "old", "etc/b": "older", "etc/c": "today's"})
        with mock.patch.object(seed_pack, "CHECKSUM_ONLY", only):
            added = seed_pack.add(self.pack, self.seed(tree), tree)
        self.assertEqual((added.unknown, added.lacking), ([], {}))
        self.assertEqual(seed_pack.unpack(self.pack, "1.0-cinnamon", self.work / "out"), ["/etc/a", "/etc/b"])
        for line in ("/etc/a\told\t-\twhy", f"/etc/a\t{sha256('old')}\t1.5.0\twhy", f"/etc/a\t{sha256('old')}\t-",
                     f"etc/a\t{sha256('old')}\t-\twhy", f"/etc/a\t{sha256('old')}\t\twhy",
                     f"/etc/a\t{sha256('old')}\t-\twhy\n/etc/b\t{sha256('old')}\t-\twhy"):
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, "checksum-only.tsv, line [12]: not <path>"):
                only.write_text(line)
                seed_pack.read_checksum_only(only)

    def test_what_only_a_pattern_let_in_is_named(self) -> None:
        # Such a row speaks for files that nobody has looked at yet: an older ISO can have others.
        allow_every_content(self, "/etc/open/*\tMIT\tsomebody\n/etc/open/known\tMIT\tsomebody\n")
        one = self.tree("one", {
            "etc/open/known": "a\n", "etc/open/a": "a\n", "etc/open/logo.png": "", "etc/closed": "x\n",
        })
        two = self.tree("two", {"etc/open/a": "a\n", "etc/open/b": "b\n", "etc/open/known": "b\n"})
        three = self.tree("three", {"etc/open/a": "changed\n"})
        self.assertEqual(seed_pack.add(self.pack, self.seed(one, "cinnamon"), one).by_pattern, {"/etc/open/a": True})
        self.assertEqual(seed_pack.add(self.pack, self.seed(two, "xfce"), two).by_pattern,
                         {"/etc/open/a": False, "/etc/open/b": True})
        # New is: no other seed has this content at this path. Adding a seed again does not make its own files old.
        self.assertEqual(seed_pack.add(self.pack, self.seed(three, "mate"), three).by_pattern, {"/etc/open/a": True})
        self.assertEqual(seed_pack.add(self.pack, self.seed(three, "mate"), three).by_pattern, {"/etc/open/a": True})

    def test_a_licence_row_says_which(self) -> None:
        for row in ("good", "good\t", "/etc/a\tMIT", "/etc/a\t\tsomebody", "good\t-"):
            with self.subTest(row=row):
                (self.work / "licences.tsv").write_text(f"# comment\n{row}\n")
                with self.assertRaisesRegex(ValueError, "licences.tsv, line 2"):
                    seed_pack.read_licences(self.work / "licences.tsv")

    def test_a_name_twice_is_an_error(self) -> None:
        # The last row would win, and "/etc/a -" with a licence further down would let the content in.
        for rows in ("/etc/a\t-\tids\n/etc/a\tMIT\tsomebody\n", "good\tMIT\ngood\tMIT\n"):
            with self.subTest(rows=rows):
                (self.work / "licences.tsv").write_text(rows)
                with self.assertRaisesRegex(ValueError, "licences.tsv, line 2: .* a second time"):
                    seed_pack.read_licences(self.work / "licences.tsv")

    def test_a_reader_beside_a_writer(self) -> None:
        # A seed added while the pack is being read: the reader has the old pack whole, or fails; it never takes the
        # new index with the old contents, where every file of the new seed would look as if the pack did not have it.
        one, two = self.tree("one", {"etc/a": "one\n"}), self.tree("two", {"etc/a": "two\n"})
        seed_pack.add(self.pack, self.seed(one, "cinnamon"), one)
        old, opened, writes = self.pack.read_bytes(), tarfile.open, []

        def open_then_write(*args: object, **options: object) -> tarfile.TarFile:
            archive = opened(*args, **options)
            if not writes:
                writes.append(1)
                seed_pack.add(self.pack, self.seed(two, "xfce"), two)
            return archive

        with mock.patch.object(seed_pack.tarfile, "open", open_then_write):
            with self.assertRaises(KeyError):
                seed_pack.unpack(self.pack, "1.0-xfce", self.work / "out")
        self.assertNotEqual(self.pack.read_bytes(), old)
        self.assertEqual(seed_pack.unpack(self.pack, "1.0-xfce", self.work / "out"), [])

    def test_a_pack_cut_short_is_an_error(self) -> None:
        # Wherever the cut falls, also between two members, where a reader could take it for the end of the archive.
        tree = self.tree("one", {f"etc/{number:03}": sha256(str(number)) * 40 for number in range(120)})
        seed_pack.add(self.pack, self.seed(tree), tree)
        whole = self.pack.read_bytes()
        cut = self.work / "cut.tar.xz"
        for length in [*range(len(whole) // 40, len(whole), len(whole) // 40), len(whole) - 1]:
            with self.subTest(length=length, of=len(whole)):
                cut.write_bytes(whole[:length])
                with self.assertRaisesRegex(seed_pack.SeedError, "cut.tar.xz"):
                    seed_pack.unpack(cut, "1.0-cinnamon", self.work / "out")
        for damaged in (whole[:40], b"", b"not xz at all", lzma.compress(b"not a tar")):  # within the index, or no pack
            cut.write_bytes(damaged)
            for read in (seed_pack.load, lambda pack: seed_pack.add(pack, self.seed(tree), tree)):
                with self.subTest(damaged=damaged[:10]), self.assertRaisesRegex(seed_pack.SeedError, "cut.tar.xz"):
                    read(cut)

    def test_a_new_licence_row_names_the_seeds_to_add_again(self) -> None:
        # The pack does not have such a content any more: only another extraction brings it back.
        opened, private, new = (f"/etc/{folder}/*\t{licence}\tsomebody\n" for folder, licence in (
            ("open", "MIT"), ("private", "-"), ("new", "MIT")))
        one = self.tree("one", {"etc/open/copy": "ids\n", "etc/private/ids": "ids\n", "etc/new/a": "a\n",
                                "etc/new/prog": b"\x7fELF", "etc/new/logo.png": "", "etc/unknown": "x\n"})
        two, same = self.tree("two", {"etc/open/b": "b\n"}), self.tree("same", {"etc/open/a": "a\n"})

        def add(tree: Path, edition: str, rows: str) -> dict[str, list[str]]:
            (self.work / "licences.tsv").write_text(rows)
            return seed_pack.add(self.pack, self.seed(tree, edition), tree).lacking

        self.assertEqual(add(one, "cinnamon", opened + private), {})
        # Not the program and the picture: no row brings those in.
        self.assertEqual(add(two, "xfce", opened + private + new), {"1.0-cinnamon": ["/etc/new/a"]})
        self.assertEqual(add(same, "mate", opened + private + new), {})  # another seed has the same bytes
        self.assertEqual(add(two, "xfce", opened + new), {"1.0-cinnamon": ["/etc/open/copy"]})
        self.assertEqual(add(one, "cinnamon", opened + new), {})

    def test_a_killed_add_leaves_nothing(self) -> None:
        # What it was writing goes with the next one, and git does not see it until then.
        tree = self.tree("one", {"etc/a": "a\n"})
        (self.work / ".seeds.tar.xz.k1ll3d").write_text("half a pack")
        (self.work / ".seeds.tar.gz.other").write_text("somebody else's")
        seed_pack.add(self.pack, self.seed(tree), tree)
        hidden = {path.name for path in self.work.iterdir() if path.name.startswith(".")}
        self.assertEqual(hidden, {".seeds.tar.gz.other"})
        require_tools("git")
        ignored = subprocess.run(["git", "-C", str(iso_seed.REPO), "check-ignore", "--no-index",
                                  "tools/build/adoption/.iso-seeds.tar.xz.k1ll3d"], capture_output=True, text=True)
        self.assertEqual(ignored.returncode, 0, ignored.stderr)

    def test_two_processes_add_at_once(self) -> None:
        # The second one waits until the first one's pack is there, and keeps its seed. Each writes slowly enough for
        # both to have read the pack, if nothing held them.
        script = """if True:
            import sys, time
            from pathlib import Path
            sys.path.insert(0, sys.argv[1])
            from adoption import iso_seed, seed_pack
            seed_pack.LICENCES, pack, tree, edition = (Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]),
                                                       sys.argv[5])
            write = seed_pack._write
            seed_pack._write = lambda *args: (time.sleep(1), write(*args))
            seed = iso_seed.make_seed(tree, [], release="1.0", edition=edition, iso_bytes=5, source="local")
            seed_pack.add(pack, seed, tree)
        """
        processes = []
        for edition in ("cinnamon", "xfce", "mate"):
            tree = self.tree(edition, {"etc/a": f"{edition}\n"})
            self.seed(tree)
            processes.append(subprocess.Popen([
                sys.executable, "-IBc", script, str(Path(iso_seed.__file__).parents[1]),
                str(self.work / "licences.tsv"), str(self.pack), str(tree), edition,
            ]))
        self.assertEqual([process.wait(timeout=120) for process in processes], [0, 0, 0])
        self.assertEqual(sorted(seed_pack.load(self.pack)), ["1.0-cinnamon", "1.0-mate", "1.0-xfce"])

    def test_unpack_over_a_system(self) -> None:
        # The replay unpacks a seed into the root of a container: its own programs stay, configuration is replaced.
        tree = self.tree("one", {"etc/a": "seed\n", "usr/bin/prog": b"\x7fELF"})
        (tree / "etc/link").symlink_to("a")
        seed_pack.add(self.pack, self.seed(tree), tree)
        out = self.work / "out"
        write(out, {"etc/elsewhere": "stays\n", "usr/bin/prog": "the container's\n", "etc/link": "a file\n"})
        (out / "usr/bin/prog").chmod(0o755)
        (out / "etc/a").symlink_to("elsewhere")
        seed_pack.unpack(self.pack, "1.0-cinnamon", out)
        self.assertEqual((out / "usr/bin/prog").read_text(), "the container's\n")
        self.assertFalse((out / "etc/a").is_symlink())
        self.assertEqual((out / "etc/a").read_text(), "seed\n")
        self.assertEqual((out / "etc/elsewhere").read_text(), "stays\n")
        self.assertEqual(os.readlink(out / "etc/link"), "a")
        # What Docker mounts into it cannot be replaced.
        write(out, {"etc/a": "mounted\n"})
        seed_pack.unpack(self.pack, "1.0-cinnamon", out, leave=["/etc/a"])
        self.assertEqual((out / "etc/a").read_text(), "mounted\n")

    def test_unpack_stays_inside(self) -> None:
        tree = self.tree("one", {"etc/a": "a\n"})
        seed = self.seed(tree)
        entry = seed.files["/etc/a"]
        for path in ("/../outside", "relative", "/etc/../../outside", "/"):
            with self.subTest(path=path):
                bad = seed_pack.Seed(**{**vars(seed), "files": {path: entry}})
                pack = self.work / "bad.tar.xz"
                pack.unlink(missing_ok=True)
                with self.assertRaisesRegex(ValueError, "path"):
                    seed_pack.add(pack, bad, tree)
                self.assertFalse(pack.exists())

    def test_the_pack_is_synced_before_it_is_renamed(self) -> None:
        tree = self.tree("one", {"etc/a": "a\n"})
        steps, fsync, replace = [], os.fsync, os.replace

        def synced(descriptor: int) -> None:
            steps.append(("fsync", os.fstat(descriptor).st_size))
            fsync(descriptor)

        def renamed(source: str, target: Path) -> None:
            steps.append(("replace", os.stat(source).st_size))
            replace(source, target)

        with mock.patch.multiple(seed_pack.os, fsync=synced, replace=renamed):
            seed_pack.add(self.pack, self.seed(tree), tree)
        size = self.pack.stat().st_size
        self.assertEqual(steps, [("fsync", size), ("replace", size)])

    def test_an_interrupted_add_keeps_the_pack(self) -> None:
        tree = self.tree("one", {"etc/a": "a\n"})
        seed_pack.add(self.pack, self.seed(tree), tree)
        before = self.pack.read_bytes()
        with mock.patch.object(seed_pack.os, "replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            seed_pack.add(self.pack, self.seed(tree, "xfce"), tree)
        self.assertEqual(self.pack.read_bytes(), before)
        self.assertEqual([p.name for p in self.work.glob("*.tar.xz*")], [self.pack.name])


class CommandTests(ImageTestCase):
    def main(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = iso_seed.main(list(args))
        return status, out.getvalue(), err.getvalue()

    def test_add(self) -> None:
        pack, image = self.work / "seeds.tar.xz", self.image()
        history = self.work / "migrations"
        write(history, {"caramos_ota_update/x.py": 'A = "/usr/share/x/y.conf"\n'})
        with mock.patch.object(iso_seed, "history_tree", return_value=history):
            status, out, err = self.main("add", "--iso", str(image), "--release", "1.0", "--edition", "xfce",
                                         "--pack", str(pack))
        self.assertEqual((status, err), (0, ""))
        self.assertIn("1.0-xfce", out)
        # The rows of this test: one pattern for everything, and the package.
        self.assertIn("only a pattern of licences.tsv names these 4 files, 4 of them in no other seed", out)
        self.assertIn("\n  new  /usr/share/x/y.conf\n", out)
        self.assertNotIn("/etc/default/good\n", out)
        seed = seed_pack.load(pack)["1.0-xfce"]
        self.assertEqual((seed.iso_bytes, seed.source, seed.fetched_bytes), (image.stat().st_size, "local", 0))
        self.assertIn("/usr/share/x/y.conf", seed.files)
        self.assertEqual([name for name in seed.files if name.startswith(f"/{DPKG}")], [])

    def test_add_names_the_seeds_a_new_row_changes(self) -> None:
        pack, image, licences = self.work / "seeds.tar.xz", self.image(), self.work / "licences.tsv"
        write(self.tree, {"etc/default/good": "another content\n"})
        other = self.image("other.iso")
        with mock.patch.object(iso_seed, "history_tree", return_value=self.work):
            for iso, edition, rows in ((image, "xfce", "/etc/x\tMIT\tsomebody\n"), (other, "cinnamon", "good\tMIT\n")):
                licences.write_text(rows)
                with mock.patch.object(seed_pack, "LICENCES", licences):
                    status, out, err = self.main("add", "--iso", str(iso), "--release", "1.0", "--edition", edition,
                                                 "--pack", str(pack))
                self.assertEqual((status, err), (0, ""))
        self.assertIn("licences.tsv allows a content now that these seeds lack; add them again:\n"
                      "  1.0-xfce: /etc/default/good", out)

    def test_fetch(self) -> None:
        # Without a server here: which address is read, and what the index says about it.
        pack, image, asked = self.work / "seeds.tar.xz", self.image(), []

        def extract_remote(url: str, out: Path, paths: list[str]) -> int:
            asked.append(url)
            iso_seed.extract(image, out, paths)
            return 123

        with mock.patch.multiple(iso_seed, history_tree=lambda repo, out: self.work, extract_remote=extract_remote,
                                 probe=lambda url: (url, 456)):
            status, _, err = self.main("fetch", "--release", "1.4.0", "--edition", "xfce", "--pack", str(pack),
                                       "--base-url", "http://127.0.0.1:1/isos")
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(asked, ["http://127.0.0.1:1/isos/v1.4.0/CaramOS-1.4.0-xfce-amd64.iso"])
        seed = seed_pack.load(pack)["1.4.0-xfce"]
        self.assertEqual((seed.source, seed.iso_bytes, seed.fetched_bytes), (asked[0], 456, 123))

    def test_a_cut_pack(self) -> None:
        pack = self.work / "seeds.tar.xz"
        pack.write_bytes(lzma.compress(b"index.json" * 999)[:60])
        with mock.patch.object(iso_seed, "history_tree", return_value=self.work):
            status, _, err = self.main("add", "--iso", str(self.image()), "--release", "1.0", "--edition", "xfce",
                                       "--pack", str(pack))
        self.assertEqual((status, err.count("\n")), (2, 1))
        self.assertIn("seeds.tar.xz", err)

    def test_bad_iso(self) -> None:
        with mock.patch.object(iso_seed, "history_tree", return_value=self.work):
            status, _, err = self.main("add", "--iso", str(self.work / "none.iso"), "--release", "1.0", "--edition",
                                       "xfce", "--pack", str(self.work / "seeds.tar.xz"))
        self.assertEqual(status, 2)
        self.assertIn("none.iso", err)

    def test_unlisted(self) -> None:
        mint = self.work / "mint"
        shutil.copytree(self.tree, mint, symlinks=True)
        write(self.tree, {"etc/new.conf": ""})
        status, out, _ = self.main("unlisted", "--iso", str(self.image()), "--mint", str(self.image("mint.iso", mint)))
        self.assertEqual((status, out), (1, "/etc/new.conf\n"))

    def test_runs_isolated(self) -> None:
        # python3 -I leaves the script's folder out of sys.path; the script finds its modules by itself.
        result = subprocess.run(["python3", "-I", iso_seed.__file__, "--help"], capture_output=True, text=True, cwd="/")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("unlisted", result.stdout)


class RangeServer(http.server.ThreadingHTTPServer):
    """Serves one file on 127.0.0.1 with Range support, behind a redirect as a mirror network does it; counts the
    bytes it sent. `busy`: the number of the request that it answers with 503."""

    daemon_threads = True

    def __init__(self, file: Path, ranges: bool = True, busy: int = 0) -> None:
        super().__init__(("127.0.0.1", 0), RangeHandler)
        self.file, self.ranges, self.busy, self.sent, self.requests = file, ranges, busy, 0, 0
        self.lock = threading.Lock()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/project/{self.file.name}"


class RangeHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: RangeServer

    def do_HEAD(self) -> None:
        self.answer(body=False)

    def do_GET(self) -> None:
        self.answer(body=True)

    def answer(self, body: bool) -> None:
        if self.path.startswith("/project/"):
            self.send_response(302)
            self.send_header("Location", f"/mirror/{self.server.file.name}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        with self.server.lock:
            self.server.requests += body
            busy = body and self.server.requests == self.server.busy
        if busy:
            self.send_error(503)
            return
        size = self.server.file.stat().st_size
        asked = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", "")) if self.server.ranges else None
        first, last = (int(asked[1]), int(asked[2] or size - 1)) if asked else (0, size - 1)
        last = min(last, size - 1)
        self.send_response(206 if asked else 200)
        if self.server.ranges:
            self.send_header("Accept-Ranges", "bytes")
        if asked:
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        self.send_header("Content-Length", str(last - first + 1))
        self.end_headers()
        if not body:
            return
        with self.server.file.open("rb") as file:
            file.seek(first)
            data = file.read(last - first + 1)
        with self.server.lock:
            self.server.sent += len(data)
        self.wfile.write(data)

    def log_message(self, *args: object) -> None:
        pass


@contextlib.contextmanager
def serve(file: Path, **options: int) -> Iterator[RangeServer]:
    with RangeServer(file, **options) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


range_test = unittest.skipUnless(
    os.environ.get("CARAMOS_RANGE_TEST") == "1", "needs Docker and the network: CARAMOS_RANGE_TEST=1"
)


class RemoteTests(ImageTestCase):
    def test_probe_follows_the_redirect(self) -> None:
        file = self.work / "file.iso"
        file.write_bytes(b"0123456789")
        with serve(file) as server:
            url, size = iso_seed.probe(server.url)
            self.assertEqual((url, size), (server.url.replace("/project/", "/mirror/"), 10))
            self.assertLessEqual(server.sent, 1)

    def test_a_server_without_ranges_is_refused(self) -> None:
        # It would send the whole ISO for every read.
        file = self.work / "file.iso"
        file.write_bytes(b"0123456789")
        with serve(file, ranges=False) as server, self.assertRaisesRegex(iso_seed.SeedError, "range"):
            iso_seed.probe(server.url)

    @range_test
    def test_remote_equals_local(self) -> None:
        require_tools("docker")
        given = os.environ.get("CARAMOS_RANGE_ISO")
        image = Path(given) if given else self.image()
        paths = ["/etc/default/", "/etc/firefox/", "/usr/lib/good/tool"]
        if given:
            paths = iso_seed.seed_paths([iso_seed.REPO])
        iso_seed.extract(image, self.out, paths)
        remote = self.work / "remote"
        with serve(image, busy=3) as server:
            fetched = iso_seed.extract_remote(server.url, remote, paths)
            sent, requests = server.sent, server.requests
        self.assertEqual(snapshot(remote), snapshot(self.out))
        self.assertEqual({path.lstat().st_uid for path in remote.rglob("*")}, {os.getuid()})
        print(f"\n{image.name}: {fetched} bytes fetched in {requests} requests, of {image.stat().st_size}")
        self.assertGreater(requests, 3)
        # nbdkit's curl plugin (1.36) asks for one byte more than it hands on, each time.
        self.assertAlmostEqual(fetched, sent, delta=requests)

    @range_test
    def test_a_failed_remote_read_is_an_error(self) -> None:
        require_tools("docker")
        file = self.work / "file.iso"
        file.write_bytes(b"not an ISO" * 1000)
        with serve(file) as server, self.assertRaisesRegex(iso_seed.SeedError, "filesystem.squashfs"):
            iso_seed.extract_remote(server.url, self.work / "remote", ["/etc/default/"])


class CommittedPackTests(unittest.TestCase):
    """The pack in the repository holds nothing secret and nothing personal."""

    PACK = Path(iso_seed.__file__).with_name("iso-seeds.tar.xz")
    # Home folders, private keys, ssh keys, saved Wi-Fi networks, password hashes. Three upstream files (hw-probe,
    # Cinnamenu, Nemo's sample action) name an example home folder.
    SECRET = re.compile(
        rb"/home/(?!ubuntu\b|USER\b|joe\b)[A-Za-z0-9_]+|BEGIN [A-Z ]*PRIVATE KEY|"
        rb"ssh-(?:rsa|ed25519|dss) AAAA|\[wifi-security\]|\bpsk=|\$(?:y|6|5|2[aby]|1)\$[./A-Za-z0-9$=,]{20,}"
    )

    @classmethod
    def setUpClass(cls) -> None:
        cls.seeds = seed_pack.load(cls.PACK)
        with tarfile.open(cls.PACK) as archive:
            cls.members = {m.name: archive.extractfile(m).read() for m in archive.getmembers()}

    def test_the_local_images_are_in(self) -> None:
        self.assertLessEqual({f"{release}-{edition}" for release in ("1.5.4", "1.6.0", "mint22.3")
                              for edition in ("cinnamon", "xfce")}, set(self.seeds))

    def test_small_enough_for_git(self) -> None:
        self.assertLess(self.PACK.stat().st_size, 10_000_000)

    def test_no_denied_path(self) -> None:
        for key, seed in self.seeds.items():
            for path in [*seed.files, *seed.links, *seed.dirs]:
                self.assertFalse(iso_seed.denied(path), f"{key}: {path}")
            private = [path for path in seed.files if path.startswith(("/home/", "/root/", "/var/lib/dpkg/"))]
            self.assertEqual(private, [], key)

    def test_no_secret_in_any_content(self) -> None:
        for name, content in self.members.items():
            found = self.SECRET.search(content)
            self.assertIsNone(found, f"{name}: {found and found[0]!r}")

    def test_no_content_without_a_licence(self) -> None:
        rows = seed_pack.read_licences(seed_pack.LICENCES)
        allowed = {entry["sha256"] for seed in self.seeds.values() for path, entry in seed.files.items()
                   if seed_pack.licence(path, entry["owner"], rows) not in (None, "-")}
        kept = {name[len("blobs/"):] for name in self.members if name != "index.json"}
        self.assertEqual(kept - allowed, set())

    def test_no_content_that_is_known_by_its_checksum(self) -> None:
        only = seed_pack.read_checksum_only(seed_pack.CHECKSUM_ONLY)
        self.assertTrue(only)
        self.assertEqual({f"blobs/{checksum}" for checksum in only} & set(self.members), set())

    def test_what_the_replay_reads_has_its_content(self) -> None:
        # A row that licences.tsv lacks must not turn a file that migrations wrote into a stand-in.
        listed = iso_seed.file_owners.read_paths(iso_seed.TAKEOVER)
        named = {path for path in listed if path.startswith(("/etc/", "/usr/local/", "/usr/share/cinnamon/"))}
        named |= {"/var/lib/caramos-ota/migrations.json", "/var/lib/caramos-ota/state.json"}
        only = seed_pack.read_checksum_only(seed_pack.CHECKSUM_ONLY)
        for key in (key for key in self.seeds if not key.startswith("mint")):
            files = self.seeds[key].files
            missing = {path for path in named & set(files) if f"blobs/{files[path]['sha256']}" not in self.members
                       and files[path]["sha256"] not in only}  # the replay makes those again
            self.assertEqual({path for path in missing if not path.endswith(".png")}, set(), key)

    def test_no_picture(self) -> None:
        kept = {name[len("blobs/"):] for name in self.members}
        pictures = {path: entry["sha256"] for seed in self.seeds.values() for path, entry in seed.files.items()
                    if path.endswith((".svg", ".png", ".jpg", ".gif", ".ico")) or "/ice/firefox/" in path}
        self.assertTrue(pictures)
        self.assertEqual({path for path, checksum in pictures.items() if checksum in kept}, set())
        # The four arrows of the weather applet, from flaticon.com, whose licence forbids passing them on.
        self.assertEqual(kept & {
            "45e3b3dcf08a527c1264cf2adb4e9ab02fe41d5d9763226c54338c70335419aa",
            "298c10b27118e152b5d5ee720faa64b79074426518a11408824c51133237543a",
            "fe47851b7a9a0145c45bcec8e27fe9e5c3d32a309037df3b37c5187e3a7a42f8",
            "ba02acb85b95a896019b1c6ddb51443f9bccc03b4be18cd42f9d5c94d66004f7",
        }, set())
        self.assertFalse([path for seed in self.seeds.values() for path in seed.files
                          if "/weather@mockturtl/icons/" in path or "/arrow-icons/" in path])

    def test_every_blob_is_what_its_name_says(self) -> None:
        for name, content in self.members.items():
            if name != "index.json":
                self.assertEqual(name, f"blobs/{hashlib.sha256(content).hexdigest()}")


if __name__ == "__main__":
    unittest.main()
