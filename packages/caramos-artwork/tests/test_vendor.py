"""tools/tree_sum.py and tools/vendor.py on small trees: no network, no Docker, no real system path.

vendor.py's downloads are tried with file:// addresses, and its container with a stand-in called `docker`. What only the
network and Docker can show is in README.md, "Prove the pinned commits".
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PACKAGE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_DIR / "tools"))

import tree_sum  # noqa: E402
import vendor  # noqa: E402

GIT = ("git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=m")


def write(path: Path, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def link(path: Path, target: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(target)


class TempDirTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="caramos-artwork-")
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)


class TreeSumTest(TempDirTest):
    def tree(self, name: str, target: str) -> Path:
        root = self.dir / name
        write(root / "usr/share/icons/A/a.svg", b"a")
        link(root / "usr/share/icons/B/b.svg", target)
        return root

    def test_tree_sum(self) -> None:
        relative = self.tree("relative", "../A/a.svg")
        absolute = self.tree("absolute", "/usr/share/icons/A/a.svg")
        elsewhere = self.tree("elsewhere", "../A/other.svg")
        folder = "usr/share/icons"
        self.assertEqual(tree_sum.tree_sum(relative, folder), tree_sum.tree_sum(absolute, folder))
        self.assertNotEqual(tree_sum.tree_sum(relative, folder), tree_sum.tree_sum(elsewhere, folder))

    def test_the_lines(self) -> None:
        root = self.tree("root", "../A/a.svg")
        write(root / "usr/share/icons/A.b", b"")  # "A.b" sorts before "A/a.svg": bytes of the whole path
        expected = (
            f"f {hashlib.sha256(b'').hexdigest()} usr/share/icons/A.b\n"
            f"f {hashlib.sha256(b'a').hexdigest()} usr/share/icons/A/a.svg\n"
            "l /usr/share/icons/A/a.svg usr/share/icons/B/b.svg\n"
        ).encode()
        self.assertEqual(tree_sum.tree_sum(root, "usr/share/icons"), hashlib.sha256(expected).hexdigest())

    def test_what_is_left_out(self) -> None:
        root = self.tree("root", "../A/a.svg")
        folder = "usr/share/icons"
        before, before_all = tree_sum.tree_sum(root, folder), tree_sum.tree_sum(root, folder, everything=True)
        self.assertEqual(before, before_all)
        write(root / folder / "A/icon-theme.cache")
        self.assertEqual(tree_sum.tree_sum(root, folder, everything=True), before_all)
        link(root / folder / "Tela-circle/symbolic/status/fcitx-lotus-default.svg", "/usr/share/icons/x.svg")
        self.assertEqual(tree_sum.tree_sum(root, folder), before)
        self.assertNotEqual(tree_sum.tree_sum(root, folder, everything=True), before_all)
        write(root / folder / "A/fcitx-lotus-default.svg")  # not in a Tela folder
        self.assertNotEqual(tree_sum.tree_sum(root, folder), before)

    def test_a_missing_folder_is_an_error(self) -> None:
        with self.assertRaises(FileNotFoundError):
            tree_sum.tree_sum(self.dir, "usr/share/icons")


class PackTest(TempDirTest):
    def test_same_input_same_tarball(self) -> None:
        names = ("usr/share/b/2.svg", "usr/share/b/1.svg", "usr/share/a.svg")
        digests = set()
        for number, order in enumerate((names, names[::-1])):
            tree = self.dir / str(number)
            for name in order:
                os.utime(write(tree / name, name.encode()), (number, number))
            link(tree / "usr/share/link.svg", "b/1.svg")
            for path in tree.rglob("*"):  # another umask
                if not path.is_symlink():
                    path.chmod((0o755 if path.is_dir() else 0o644) & ~(0o022 if number else 0o077))
            out = self.dir / f"{number}.tar.xz"
            vendor.pack(tree, out)
            digests.add(vendor.sha256(out))
        self.assertEqual(len(digests), 1)
        with tarfile.open(out) as tar:
            members = {member.name: member for member in tar}
        self.assertEqual(sorted(members), ["usr", "usr/share", "usr/share/a.svg", "usr/share/b", "usr/share/b/1.svg",
                                           "usr/share/b/2.svg", "usr/share/link.svg"])
        self.assertEqual({(member.uid, member.gid, member.mtime) for member in members.values()}, {(0, 0, 0)})
        self.assertEqual({member.mode for member in members.values() if member.isreg()}, {0o644})
        self.assertEqual({member.mode for member in members.values() if member.isdir()}, {0o755})


class FetchTest(TempDirTest):
    def test_wrong_download_refused(self) -> None:
        served = write(self.dir / "served", b"not what was pinned")
        kept = self.dir / "kept.tar.xz"
        with self.assertRaisesRegex(vendor.VendorError, "sha256"):
            vendor.download(served.as_uri(), hashlib.sha256(b"pinned").hexdigest(), kept)
        self.assertFalse(kept.exists())
        vendor.download(served.as_uri(), hashlib.sha256(b"not what was pinned").hexdigest(), kept)
        self.assertEqual(kept.read_bytes(), b"not what was pinned")

    def test_a_commit_is_fetched_by_its_id(self) -> None:
        upstream = self.dir / "upstream"
        write(upstream / "README.md", b"one")
        for args in (("init", "-q", "."), ("add", "."), ("commit", "-q", "-m", "one")):
            subprocess.run([*GIT, *args], cwd=upstream, check=True)
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=upstream, check=True, capture_output=True,
                                text=True).stdout.strip()
        write(upstream / "README.md", b"two")
        subprocess.run([*GIT, "commit", "-q", "-a", "-m", "two"], cwd=upstream, check=True)
        vendor.checkout(upstream.as_uri(), commit, self.dir / "checkout")
        self.assertEqual((self.dir / "checkout/README.md").read_bytes(), b"one")
        with self.assertRaisesRegex(vendor.VendorError, "not our ref"):
            vendor.checkout(upstream.as_uri(), "0" * 40, self.dir / "unknown")

    def test_fetch_reads_the_pins_of_sources_tsv(self) -> None:
        with mock.patch.object(vendor, "checkout") as checkout, mock.patch.object(vendor, "download") as download:
            vendor.fetch(self.dir / "new")
        self.assertEqual({call.args[:2] for call in checkout.call_args_list}, {
            ("https://github.com/vinceliuice/Tela-circle-icon-theme", "ee3cf47bcb05c3d99a0860b54254d2ff3d1d2c69"),
            ("https://github.com/bettergui/BeVietnamPro", "804e62d81abbbcdcce5686069c69b41b8c245192"),
            ("https://github.com/DrMcC0y/Cinnamon-Delight", "85f5d21e53662213f2dc83d1a86672883ae50aa5"),
        })
        url, digest, _ = download.call_args.args
        self.assertEqual(url, "https://github.com/ful1e5/Bibata_Cursor/releases/download/v2.0.6/"
                              "Bibata-Modern-Classic.tar.xz")
        self.assertTrue(digest.startswith("4cfe5256"))

    def test_fetch_wants_a_new_folder(self) -> None:
        write(self.dir / "something")
        with self.assertRaisesRegex(vendor.VendorError, "not empty"):
            vendor.fetch(self.dir)


# Stands in for docker: `run` leaves in the folder mounted at /out what Tela's install.sh leaves there.
FAKE_DOCKER = r"""#!/bin/bash
set -euo pipefail
printf '%s\n' "$*" >> "$FAKE_LOG"
[ "$1" = run ] || { cat >/dev/null; exit 0; }
for word; do case $word in *:/out) out=${word%:/out} ;; esac; done
for v in '' -light -dark; do
  mkdir -p "$out/usr/share/icons/Tela-circle$v/16"; echo "tela$v" > "$out/usr/share/icons/Tela-circle$v/16/a.svg"
done
"""


class BuildTest(TempDirTest):
    def setUp(self) -> None:
        super().setUp()
        self.sources = self.dir / "sources"
        write(self.sources / "tela-circle/install.sh")
        write(self.sources / "be-vietnam-pro/fonts/ttf/BeVietnamPro-Bold.ttf", b"bold")
        write(self.sources / "be-vietnam-pro/fonts/variable/BeVietnamPro[wght].ttf", b"variable")
        write(self.sources / "be-vietnam-pro/OFL.txt", b"OFL")
        for name in ("gtk-3.0/gtk.css", "cinnamon/cinnamon.css", "index.theme", ".git/config", ".gitignore",
                     "README.md"):
            write(self.sources / "cinnamon-delight" / name, name.encode())
        pointer = self.dir / "pointer/Bibata-Modern-Classic"
        write(pointer / "cursors/left_ptr", b"drawing")
        link(pointer / "cursors/default", "left_ptr")
        write(pointer / "index.theme", b"upstream's")
        subprocess.run(["tar", "-cJf", self.sources / "Bibata-Modern-Classic.tar.xz", "-C", pointer.parent,
                        pointer.name], check=True)
        programs = self.dir / "bin"
        write(programs / "docker", FAKE_DOCKER.encode()).chmod(0o755)
        self.log = self.dir / "docker.log"
        environment = {"PATH": f"{programs}:{os.environ['PATH']}", "FAKE_LOG": str(self.log),
                       "DESKTOP_SESSION": "xfce"}
        patcher = mock.patch.dict(os.environ, environment)
        patcher.start()
        self.addCleanup(patcher.stop)

    def members(self, name: str) -> set[str]:
        with tarfile.open(self.sources / f"{name}.tar.xz") as tar:
            return {member.name for member in tar if not member.isdir()}

    def test_build_puts_every_tree_at_its_final_path(self) -> None:
        vendor.build(self.sources)
        self.assertEqual(self.members("tela-circle"),
                         {f"usr/share/icons/Tela-circle{v}/16/a.svg" for v in ("", "-light", "-dark")})
        self.assertEqual(self.members("be-vietnam-pro"),
                         {f"usr/share/fonts/truetype/be-vietnam-pro/{name}"
                          for name in ("BeVietnamPro-Bold.ttf", "BeVietnamPro[wght].ttf")})
        self.assertEqual(self.members("cinnamon-delight"),
                         {f"usr/share/themes/Cinnamon-Delight/{name}"
                          for name in ("gtk-3.0/gtk.css", "cinnamon/cinnamon.css", "index.theme")})
        self.assertEqual(self.members("bibata"),
                         {f"usr/share/icons/Bibata-Modern-Classic-CaramOS-base/{name}"
                          for name in ("cursors/left_ptr", "cursors/default", "index.theme")})

    def test_telas_script_runs_without_network_and_without_a_session(self) -> None:
        vendor.build(self.sources)
        run = next(line for line in self.log.read_text().splitlines() if line.startswith("run "))
        self.assertIn("--network none", run)
        self.assertNotIn("DESKTOP_SESSION", run)

    def test_a_missing_download_is_named(self) -> None:
        (self.sources / "Bibata-Modern-Classic.tar.xz").unlink()
        with self.assertRaisesRegex(vendor.VendorError, "Bibata-Modern-Classic.tar.xz"):
            vendor.build(self.sources)


class CheckTest(TempDirTest):
    def test_check_wants_all_four(self) -> None:
        with self.assertRaisesRegex(vendor.VendorError, "tela-circle.tar.xz"):
            vendor.check(self.dir)

    def test_check_names_the_tree_that_differs(self) -> None:
        for name in vendor.TARBALLS:
            tree = self.dir / "trees" / name
            for folder in vendor.TREES:
                write(tree / folder / "a.svg")
            vendor.pack(tree, self.dir / name)
        differences = vendor.check(self.dir)
        for folder in vendor.TREES:
            self.assertTrue(any(line.startswith(f"{folder}: ") for line in differences), differences)
        self.assertTrue(any("content-history" in line for line in differences), differences)


if __name__ == "__main__":
    unittest.main()
