"""home_iso.py: two ISOs that were built on our own machine, from the check to R2; and `release.py tag` with them.

The discs are made up, but for one test that packs and reads a small one. R2 is a table; no key is a real one."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import home_iso
import home_pair
import ppa
import release
import upload

from tests import test_release, test_upload as base
from tests.test_two_series import MAKEFILE, SERIES_MK, OnMainForResolute

setUpModule, tearDownModule = base.setUpModule, base.tearDownModule
RESOLUTE = ppa.BY_UBUNTU["resolute"]
PROGRAM = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/__init__.py"
SLIDE = "config/includes.chroot/usr/share/slides/one [1].html"
FILES = {PROGRAM: "# the engine\n", SLIDE: "a slide\n"}


class MadeUp:
    """What home_iso.Disc says, out of `disc.json` in the place of the ISO."""

    def __init__(self, path: Path):
        self.said = json.loads(path.read_text(encoding="utf-8"))

    def read(self, name: str) -> str | None:
        return self.said["medium"].get(name)

    def compression(self) -> str:
        return self.said["packed"]

    def files(self, names: list[str], folder: Path) -> None:
        for name, text in self.said["image"].items():
            if name in names:
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_text(text, encoding="utf-8")


def record(commit: str, edition: str, **other: str) -> str:
    said = {"COMMIT": commit, "LOCAL_CHANGES": "0", "VERSION": "2.0.0", "MINT_VERSION": "27", "EDITION": edition, **other}
    return "".join(f"{key}={value}\n" for key, value in said.items() if value)


def disc(commit: str, edition: str) -> dict:
    ours = {name: "2.0.0-0caramos1" for name in ("caramos-ota", "caramos-branding", f"caramos-desktop-{edition}")}
    return {"packed": "xz",
            "medium": {home_iso.RECORD: record(commit, edition), home_iso.MANIFEST: "".join(
                f"{name}\t{version}\n" for name, version in {**ours, "caramos-ky-so": "0.1.1+26.04.1", "libc6:amd64": "2.43",
                                                             "caramos-app-center": "1.4.5"}.items())},
            "image": {"etc/caramos-release": 'NAME="CaramOS"\nVERSION="2.0.0"\nUBUNTU_CODENAME="resolute"\n',
                      "usr/lib/python3/dist-packages/caramos_ota/__init__.py": FILES[PROGRAM],
                      "usr/share/slides/one [1].html": FILES[SLIDE]}}


def write_pair(folder: Path, discs: dict[str, dict]) -> None:
    folder.mkdir(exist_ok=True)
    for edition, said in discs.items():
        (folder / home_pair.iso_name("2.0.0", edition)).write_text(json.dumps(said), encoding="utf-8")


class TagOfTwo(OnMainForResolute, test_release.Tag):
    """caramos-2.0 is ready for 2.0.0: its first release, with v1.6.0 of main in its history."""

    def prepare(self, number: str, files: dict[str, str] | None = None) -> None:
        super().prepare("2.0.0", {
            "packages/series.mk": SERIES_MK, **FILES,
            **{f"packages/{source}/Makefile": MAKEFILE.replace("caramos-ky-so", source)
               for source in ("caramos-ky-so", "caramos-artwork")},
            **{f"packages/{name}/debian/changelog": base.changelog(name, "2.0.0-0caramos1", "resolute")
               for name in ("caramos-ota", "caramos-desktop")},
            base.LIST: json.dumps({**json.loads((self.repo / base.LIST).read_text()), "release": "2.0.0",
                                   "packages": {"caramos-ky-so": "0.1.1+26.04.1"}})})
        library = self.repo / "packages/caramos-ota"
        self.discs = {edition: disc(self.head, edition) for edition in home_pair.EDITIONS}
        for said in self.discs.values():
            said["image"].update({str(path.relative_to(library)): path.read_text(encoding="utf-8")
                                  for path in (library / "usr/lib/python3/dist-packages").rglob("*") if path.is_file()})

    def fresh_tag_world(self) -> None:
        super().fresh_tag_world()
        self.names_a_pair("2.0.0")
        self.github.answers["git/ref/tags/v2.0.0"] = None
        self.github.answers["git/ref/heads/caramos-2.0"] = {"object": {"type": "commit", "sha": self.head}}
        self.github.answers["git/ref/heads/main"] = {"object": {"type": "commit", "sha": "9" * 40}}
        for source, version in (("caramos-ky-so", "0.1.1+26.04.1"), ("caramos-artwork", "0.1+26.04.1"),
                                ("caramos-desktop", "2.0.0~test3-0caramos1"), ("caramos-ota", "2.0.0~test3-0caramos1")):
            self.launchpad.entries[(ppa.TEST, source)] = []
            self.launchpad.put(ppa.TEST, source, version, series="resolute", commit=self.head)

    def tag_with(self, *words: str, folder: bool = True) -> tuple[int, str]:
        pair = self.tmp / "isos"
        write_pair(pair, self.discs)
        with mock.patch.object(home_iso, "Disc", MadeUp):
            return self.run_release("tag", "2.0.0", "--main-takes", "resolute",
                                    *(("--home-iso", str(pair)) if folder else ()), *words)

    def assert_no(self, *words: str, changes: str = "0") -> str:
        code, out = self.tag_with("--home-changes", changes)
        self.assertEqual((1, [], []), (code, self.pushed, self.questions), out)
        self.assertEqual(1, out.count("\n- "), out)
        for word in words:
            self.assertIn(word, out)
        return out

    def test_the_tag_names_the_pair(self) -> None:
        code, out = self.tag_with()
        self.assertEqual((0, [("push", "origin", "refs/tags/v2.0.0")]), (code, self.pushed), out)
        message = base.git(self.repo, "tag", "-l", "--format=%(contents)", "v2.0.0")
        self.assertEqual({edition: home_iso.sha256(self.tmp / "isos" / home_pair.iso_name("2.0.0", edition))
                          for edition in home_pair.EDITIONS}, home_pair.read(message, "2.0.0"))
        self.assertIn("caramos-2.0's newest", out)
        self.assertIn("home_iso.py r2", out)
        self.assertNotIn("two ISOs go public (GitHub", out)

    def test_no_release_of_2_without_a_pair(self) -> None:
        code, out = self.tag_with(folder=False)
        self.assertEqual((1, []), (code, self.pushed), out)
        self.assertEqual(1, out.count("\n- "), out)
        self.assertIn("GitHub builds no ISO of CaramOS 2.x", out)
        self.assertIn("HOME_ISO=", out)

    def test_main_is_not_its_branch(self) -> None:
        for branch in ("main", "caramos-2.0"):   # each at the other's commit
            sha = self.head if branch == "main" else "9" * 40
            self.github.answers[f"git/ref/heads/{branch}"] = {"object": {"type": "commit", "sha": sha}}
        self.assert_no(f"HEAD {self.head} is not caramos-2.0 on GitHub", "origin/caramos-2.0")

    def test_the_iso_of_another_commit(self) -> None:
        self.discs["xfce"]["medium"][home_iso.RECORD] = record("7" * 40, "xfce")
        out = self.assert_no(f"COMMIT={'7' * 40}, not {self.head}")
        self.assertIn("CaramOS-2.0.0-xfce-amd64.iso", out)

    def test_what_else_does_not_fit(self) -> None:
        def said(**other: str) -> tuple[str, str, str]:
            return "medium", home_iso.RECORD, record(self.head, "cinnamon", **other)
        manifest = self.discs["cinnamon"]["medium"][home_iso.MANIFEST]
        cases = {
            "MINT_VERSION=22.3, not 27": said(MINT_VERSION="22.3"),
            "VERSION=1.7.0, not 2.0.0": said(VERSION="1.7.0"),
            "EDITION=xfce, not cinnamon": said(EDITION="xfce"),
            "LOCAL_CHANGES=unknown": said(LOCAL_CHANGES="unknown"),
            "2 file(s) of the clone were not those of the commit when it was built, and you said 0": said(LOCAL_CHANGES="2"),
            "caramos-ota 2.0.0~test3-0caramos1, and this commit builds 2.0.0-0caramos1":
                ("medium", home_iso.MANIFEST, manifest.replace("caramos-ota\t2.0.0", "caramos-ota\t2.0.0~test3")),
            "caramos-ky-so 0.1.1, and this commit builds 0.1.1+26.04.1":
                ("medium", home_iso.MANIFEST, manifest.replace("0.1.1+26.04.1", "0.1.1")),
            "the image has no caramos-branding": ("medium", home_iso.MANIFEST, manifest.replace("caramos-branding", "other")),
            "somebody 1~test2, a test build": ("medium", home_iso.MANIFEST, manifest + "somebody\t1~test2\n"),
            "UBUNTU_CODENAME=noble, not resolute": ("image", "etc/caramos-release", "VERSION=2.0.0\nUBUNTU_CODENAME=noble\n"),
            "1 file(s) of the image are not those of the commit:\n    usr/share/slides/one [1].html":
                ("image", "usr/share/slides/one [1].html", "another slide\n"),
        }
        good = json.dumps(self.discs)
        for words, (part, name, text) in cases.items():
            with self.subTest(words):
                self.discs = json.loads(good)
                self.discs["cinnamon"][part][name] = text
                self.assert_no(words)
        self.discs = json.loads(good)
        self.discs["cinnamon"]["packed"] = "lz4"
        self.assert_no("packed with lz4, not with xz")
        self.discs = json.loads(good)
        del self.discs["cinnamon"]["medium"][home_iso.RECORD]
        self.assert_no("it has no .disk/caramos-build")

    def test_a_clone_with_a_file_of_its_own(self) -> None:
        """The person says how many, and the image may differ in no more files than that."""

        for edition, said in self.discs.items():
            said["medium"][home_iso.RECORD] = record(self.head, edition, LOCAL_CHANGES="1")
            said["image"]["usr/share/slides/one [1].html"] = "another slide\n"
        code, out = self.tag_with("--home-changes", "1")
        self.assertEqual(0, code, out)
        self.assertIn("usr/share/slides/one [1].html", out)
        self.assertIn("1 file(s) of the clone changed", out)

    def test_more_files_than_were_said(self) -> None:
        said = self.discs["xfce"]
        said["medium"][home_iso.RECORD] = record(self.head, "xfce", LOCAL_CHANGES="1")
        self.discs["cinnamon"]["medium"][home_iso.RECORD] = record(self.head, "cinnamon", LOCAL_CHANGES="1")
        for name in list(said["image"])[1:3]:
            said["image"][name] = "another\n"
        self.assert_no("2 file(s) of the image are not those of the commit", changes="1")

    def test_a_folder_without_one_of_them(self) -> None:
        del self.discs["xfce"]
        self.assert_no("has no CaramOS-2.0.0-xfce-amd64.iso")
        for word in ("x", "-1", ""):
            code, out = self.tag_with(f"--home-changes={word}")
            self.assertEqual((1, []), (code, self.pushed), out)

    def test_a_package_changed_since_the_last_release_of_1(self) -> None:
        """v1.7.0 has caramos-ky-so 0.1.1 too, and no computer of 2.x ever got that: nothing of it needs a new number."""

        for tag, wrong in (("v1.7.0", False), ("v2.0.0.1", True)):
            with self.subTest(tag=tag):
                self.setUp()
                base.git(self.repo, "tag", tag)
                self.prepare("2.0.0")
                self.commit_index({"packages/caramos-ky-so/payload/new": "a change\n"})
                self.fresh_tag_world()
                for edition, said in self.discs.items():
                    said["medium"][home_iso.RECORD] = record(self.head, edition)
                code, out = self.tag_with()
                self.assertEqual(wrong, f"changed since {tag}, but {tag} has caramos-ky-so 0.1.1+26.04.1 already" in out, out)
                self.assertEqual(1 if wrong else 0, code, out)

    def test_a_tag_of_2_in_its_history_counts(self) -> None:
        git = upload._git_in(self.repo)
        self.assertEqual("v1.6.0", release.last_release_tag(git))
        self.assertIsNone(release.last_release_tag(git, RESOLUTE))
        base.git(self.repo, "tag", "v2.0.0")
        base.git(self.repo, "commit", "-q", "--allow-empty", "-m", "later")
        self.assertEqual("v2.0.0", release.last_release_tag(git, RESOLUTE))


for _name in dir(test_release.Tag):   # those are about 1.x, and test_release.py runs them
    if _name.startswith("test_") and _name not in vars(TagOfTwo):
        setattr(TagOfTwo, _name, None)


class OneSmallDisc(unittest.TestCase):
    """xorriso and unsquashfs themselves, on a disc of a few files."""

    def test_what_is_read(self) -> None:
        for tool in ("xorriso", "mksquashfs", "unsquashfs"):
            if shutil.which(tool) is None:
                self.skipTest(f"no {tool} here")
        # xorriso writes no image below /dev, where the tests may have their folder.
        with tempfile.TemporaryDirectory(prefix="caramos-home-iso-test-", dir="/var/tmp") as name:
            folder = Path(name)
            for path, text in {**disc("c" * 40, "xfce")["image"], "etc/other": "x"}.items():
                (folder / "root" / path).parent.mkdir(parents=True, exist_ok=True)
                (folder / "root" / path).write_text(text, encoding="utf-8")
            for path, text in disc("c" * 40, "xfce")["medium"].items():
                (folder / "medium" / path).parent.mkdir(parents=True, exist_ok=True)
                (folder / "medium" / path).write_text(text, encoding="utf-8")
            for command in (["mksquashfs", folder / "root", folder / "medium/casper/filesystem.squashfs", "-comp", "xz", "-quiet",
                             "-no-progress"], ["xorriso", "-as", "mkisofs", "-r", "-J", "-joliet-long", "-o", folder / "x.iso",
                                               folder / "medium"]):
                done = subprocess.run(command, capture_output=True, text=True, check=False)
                self.assertEqual(0, done.returncode, done.stderr)
            read = home_iso.Disc(folder / "x.iso")
            self.assertEqual(record("c" * 40, "xfce"), read.read(home_iso.RECORD))
            self.assertIsNone(read.read(".disk/other"))
            self.assertEqual("xz", read.compression())
            wanted = ["etc/caramos-release", "usr/share/slides/one [1].html", "not/there"]
            read.files(wanted, folder / "out")
            self.assertEqual(wanted[:2], sorted(str(path.relative_to(folder / "out")) for path in (folder / "out").rglob("*")
                                                if path.is_file()))
            (folder / "y.iso").write_text("no disc")
            with self.assertRaisesRegex(home_iso.Refused, "y.iso cannot be read as an ISO"):
                home_iso.Disc(folder / "y.iso")


class R2(unittest.TestCase):
    SECRET = "not-a-real-key"

    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-home-iso-r2-test-")))
        self.sums = {}
        for edition in home_pair.EDITIONS:
            path = self.folder / home_pair.iso_name("2.0.0", edition)
            path.write_text(f"the {edition} ISO")
            self.sums[edition] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.there: dict[str, tuple[int, str]] = {}
        self.commands: list[list[str]] = []
        self.cut: set[str] = set()
        self.asked = 0
        self.keys = self.folder / "keys.env"
        self.keys.write_text(f"AWS_ACCESS_KEY_ID=id\nAWS_SECRET_ACCESS_KEY={self.SECRET}\n"
                             f"R2=https://{'0a' * 16}.r2.cloudflarestorage.com\n")
        self.keys.chmod(0o600)

    def run_aws(self, command: list[str], env: dict[str, str], **_: object) -> subprocess.CompletedProcess:
        self.commands.append(command)
        self.assertNotIn(self.SECRET, " ".join(command))
        self.assertEqual(self.SECRET, env["AWS_SECRET_ACCESS_KEY"])
        words = command[command.index("s3api" if "s3api" in command else "s3"):]
        if words[0] == "s3api":
            name = words[words.index("--key") + 1]
            if name not in self.there:
                return subprocess.CompletedProcess(command, 254, "", "An error occurred (404) when calling HeadObject: Not Found")
            size, value = self.there[name]
            return subprocess.CompletedProcess(command, 0, json.dumps({"ContentLength": size, "Metadata": {"sha256": value}}), "")
        source, name = Path(words[2]), words[3].removeprefix("s3://caramos-iso/")
        if name in self.cut:
            self.cut.remove(name)
            return subprocess.CompletedProcess(command, 1)
        self.there[name] = (source.stat().st_size, words[words.index("--metadata") + 1].removeprefix("sha256="))
        return subprocess.CompletedProcess(command, 0)

    def send(self, answer: str = "2.0.0", which: tuple[str, ...] = ("aws",)) -> str:
        def ask(_: str) -> str:
            self.asked += 1
            return answer
        keys, address = home_iso.read_keys(self.keys)
        with contextlib.redirect_stdout(io.StringIO()) as said:
            home_iso.to_r2(self.folder, "2.0.0", self.sums, lambda folder: home_iso.Bucket(
                keys, address, folder, self.run_aws, lambda name: name if name in which else None), ask)
        self.assertNotIn(self.SECRET, said.getvalue())
        return said.getvalue()

    def test_the_pair_and_its_checksums(self) -> None:
        self.assertIn("gh run rerun", self.send())
        isos = [home_pair.iso_name("2.0.0", edition) for edition in home_pair.EDITIONS]
        self.assertEqual({*isos, *(f"{name}.sha256" for name in isos)}, set(self.there))
        self.assertEqual(1, self.asked)
        self.assertFalse([name for name in self.there if name.startswith("SHA256SUMS")], "those are of CaramOS 1.x")

    def test_again_after_a_cut(self) -> None:
        self.cut = {home_pair.iso_name("2.0.0", "xfce")}
        with self.assertRaisesRegex(OSError, "Start the same command again"):
            self.send()
        self.commands.clear()
        self.assertIn("CaramOS-2.0.0-cinnamon-amd64.iso: on R2 already", self.send())
        sent = [command for command in self.commands if "cp" in command and "application/x-iso9660-image" in command]
        self.assertEqual(1, len(sent))
        self.assertIn("CaramOS-2.0.0-xfce-amd64.iso", " ".join(sent[0]))
        self.asked = 0
        self.send()
        self.assertEqual(0, self.asked, "nothing is left to send")

    def test_what_stops_it(self) -> None:
        with self.assertRaisesRegex(home_iso.Refused, "nothing was sent"):
            self.send(answer="2.0")
        self.there[home_pair.iso_name("2.0.0", "xfce")] = (5, "another")
        with self.assertRaisesRegex(home_iso.Refused, "another file with the name CaramOS-2.0.0-xfce"):
            self.send()
        self.there.clear()
        (self.folder / home_pair.iso_name("2.0.0", "xfce")).write_text("built once more")
        with self.assertRaisesRegex(home_iso.Refused, "and the tag of 2.0.0 names"):
            self.send()
        self.assertEqual({}, self.there)

    def test_docker_in_the_place_of_aws(self) -> None:
        bucket = home_iso.Bucket({"AWS_SECRET_ACCESS_KEY": self.SECRET}, "https://x", self.folder, self.run_aws,
                                 lambda name: name if name == "docker" else None)
        self.assertIsNone(bucket.head("x"))
        self.assertEqual(["docker", "run", "--rm", "-e", "AWS_SECRET_ACCESS_KEY", "-v", f"{self.folder.resolve()}:/iso:ro",
                          home_iso.AWS_IMAGE], self.commands[0][:8])
        self.assertEqual("/iso", bucket.place)
        with self.assertRaisesRegex(home_iso.Refused, "neither aws nor docker"):
            home_iso.Bucket({}, "", self.folder, self.run_aws, lambda name: None)

    def test_the_file_of_the_keys(self) -> None:
        good = self.keys.read_text()
        self.assertEqual("auto", home_iso.read_keys(self.keys)[0]["AWS_DEFAULT_REGION"])
        self.keys.chmod(0o640)
        with self.assertRaisesRegex(home_iso.Refused, "chmod 600"):
            home_iso.read_keys(self.keys)
        self.keys.chmod(0o600)
        with self.assertRaisesRegex(home_iso.Refused, "lies in the repository"):
            home_iso.read_keys(self.keys, top=self.folder)
        for text in (good.replace("AWS_SECRET", "SECRET"), good.replace("cloudflarestorage.com", "example.com"), "", "x"):
            self.keys.write_text(text)
            with self.assertRaises(home_iso.Refused) as caught:
                home_iso.read_keys(self.keys)
            self.assertNotIn(self.SECRET, str(caught.exception))
        self.keys.unlink()
        with self.assertRaisesRegex(home_iso.Refused, "cannot be read"):
            home_iso.read_keys(self.keys)


if __name__ == "__main__":
    unittest.main()
