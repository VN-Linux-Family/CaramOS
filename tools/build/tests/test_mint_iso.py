"""What goes into an ISO build and what the result is called (TC-ISO-01): scripts/{config,utils,repack}.sh and build.yml.

The scripts run in bash as build.sh sources them, without root and without network: a small file plays Mint's ISO, a
small dpkg status file the image, and shell functions play wget, mksquashfs and xorriso.
"""

from __future__ import annotations

import hashlib
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from .support import require_tools

REPO = Path(__file__).resolve().parents[3]
BUILD = REPO / ".github/workflows/build.yml"
# sha256sum.txt of Linux Mint 27 and, the one that is built without a word, 22.3.
MINT_27_HASHES = {
    "cinnamon": "ec7a7bf20016d2fcc571f3ab677a153086d190c2a956fd15d85e822f48aabbec",
    "xfce": "fe25a1fd43be35ca11634d9c4f351900d5dabc31599d89924eada674b9b8ff25",
}
MINT_HASHES = {
    "cinnamon": "a081ab202cfda17f6924128dbd2de8b63518ac0531bcfe3f1a1b88097c459bd4",
    "xfce": "45a835b5dddaf40e84d776549e0b19b3fbd49673b6cc6434ebddbfcd217df776",
}
ISO = b"Mint's ISO\n" * 100
OTHER = b"another file\n" * 10
# The name of the downloaded ISO in config.sh, and the file that wget writes.
NAME = "linuxmint-22.3-cinnamon-64bit.iso"
PART = f"{NAME}.part"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="caramos-mint-iso-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def bash(self, script: str, *args: str, edition: str = "cinnamon", **env: str) -> subprocess.CompletedProcess[str]:
        """SCRIPT in the test's folder, with `set -e` and the sources of build.sh; stderr goes into stdout."""
        sources = re.findall(r'^source "\$SCRIPT_DIR/(scripts/\w+\.sh)"$', (REPO / "build.sh").read_text("utf-8"), re.M)
        head = "\n".join(["set -e", f"SCRIPT_DIR={shlex.quote(str(self.folder))}",
                          *(f"source {shlex.quote(str(REPO / name))}" for name in sources), "HAS_GUM=false", ""])
        return subprocess.run(["bash", "-c", head + script, "bash", *args], cwd=self.folder, text=True, check=False,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                              env={"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8", "MINT_EDITION": edition, **env})


class MintIsoTests(ScriptTests):
    # Every call of wget adds its file name to `calls` and, like wget -c, goes on after what is there already.
    WGET = """
    sleep() { :; }
    wget() {
      echo wget >> calls
      local part="${!#}" have
      have=$(stat -c %s "$part" 2>/dev/null || echo 0)
      tail -c "+$((have + 1))" served >> "$part"
    }
    """

    def resolve(self, *args: str, expected: str = sha256(ISO), before: str = "", **env: str):
        script = f'MINT_ISO_SHA256={expected}\n{before}\nresolve_iso "$1"\necho "MINT_ISO=$MINT_ISO"'
        return self.bash(script, *(args or ("",)), **env)

    def files(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in self.folder.iterdir() if path.name not in ("calls", "served")}

    def calls(self) -> int:
        calls = self.folder / "calls"
        return len(calls.read_text().splitlines()) if calls.exists() else 0

    def test_both_editions_have_a_hash(self) -> None:
        for edition, value in MINT_HASHES.items():
            with self.subTest(edition=edition):
                self.assertEqual(self.bash('echo "$MINT_ISO_SHA256"', edition=edition).stdout, value + "\n")

        for edition, value in MINT_27_HASHES.items():
            with self.subTest(edition=edition, mint="27"):
                result = self.bash('echo "$MINT_ISO_NAME $MINT_ISO_SHA256"', edition=edition, MINT_VERSION="27")
                self.assertEqual(result.stdout, f"linuxmint-27-{edition}-64bit.iso {value}\n")

    def test_the_series_of_each_mint(self) -> None:
        # What config.sh says is what the table of the series says.
        table = REPO / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/series.py"
        for version in ("22.3", "27"):
            with self.subTest(mint=version):
                result = self.bash(f'python3 -IB {shlex.quote(str(table))} mint_name "$UBUNTU_SERIES"', MINT_VERSION=version)
                self.assertEqual(result.stdout, f"Linux Mint {version}\n")
        self.assertEqual(self.bash('echo "$MINT_VERSION $UBUNTU_SERIES"').stdout, "22.3 noble\n")

    def test_without_the_table_nothing_is_guessed(self) -> None:
        """scripts/config.sh alone, or no python3: not one step may take that for noble."""

        shutil.copytree(REPO / "scripts", self.folder / "scripts")
        done = subprocess.run(["bash", "-c", '. scripts/config.sh; echo "$UBUNTU_SERIES"'], cwd=self.folder, text=True,
                              capture_output=True, check=False, env={"PATH": os.environ["PATH"], "MINT_VERSION": "27"})
        self.assertEqual("unknown\n", done.stdout)
        self.assertIn("series.py", done.stderr)

    def test_a_release_only_on_its_own_mint(self) -> None:
        for number, mint, right in (("1.7.0.4", "22.3", None), ("2.0.0", "27", None), ("2.0.0", "22.3", "27"),
                                    ("1.7.0.4", "27", "22.3"), ("3.0.0", "27", "")):
            with self.subTest(number=number, mint=mint):
                result = self.bash(f"CARAMOS_VERSION={number}\ncheck_release_series\necho went on", MINT_VERSION=mint)
                self.assertEqual(right is None, "went on" in result.stdout, result.stdout)
                self.assertIn(f"MINT_VERSION={right}" if right else "", result.stdout)
        script = (REPO / "build.sh").read_text(encoding="utf-8")
        self.assertRegex(script, r'(?s)\n        --release\).*?\n            RELEASE=true\n.*?\n            ;;')
        self.assertIn('\n[ "$RELEASE" = false ] || check_release_series\ncheck_build_ppa\ncheck_root\n', script)

    def test_the_packages_of_a_release_that_the_main_ppa_has_not_yet(self) -> None:
        """The pair of 2.x is built before the tag, and the main PPA takes nothing before it: its suite may not even be there.
        CARAMOS_BUILD_PPA=test reads the test PPA, for the time of the build alone."""

        script = f"SCRIPT_DIR={shlex.quote(str(REPO))}" + r"""
        mkdir -p "$WORK_DIR/debs" "$WORK_DIR/squashfs/etc/apt/sources.list.d" "$WORK_DIR/squashfs/var/lib/apt/lists"
        touch "$WORK_DIR/debs/Packages"
        image_files_of() { printf 'FILES %s\n' "$*"; }
        chroot_apt() { :; }
        lists="$WORK_DIR/squashfs/etc/apt/sources.list.d"
        check_build_ppa
        add_apt_sources
        cat "$lists"/*test-ppa.list 2>/dev/null || echo no test PPA
        touch "$WORK_DIR/squashfs/var/lib/apt/lists/x_caram-os-test_ubuntu_InRelease"
        remove_build_sources
        find "$WORK_DIR/squashfs" -name '*test*'
        echo end
        """
        main = "FILES caramos-ota etc/apt/sources.list.d/caramos-ppa.sources usr/share/keyrings/caramos-archive-keyring.gpg\n"
        line = ("deb [signed-by=/usr/share/keyrings/caramos-archive-keyring.gpg] "
                "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu resolute main\nend\n")
        for mint in ("22.3", "27"):
            result = self.bash(script, MINT_VERSION=mint)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertIn(main, result.stdout)
            self.assertTrue(result.stdout.endswith("no test PPA\nend\n"), result.stdout)
        result = self.bash(script, MINT_VERSION="27", CARAMOS_BUILD_PPA="test")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("caramos-ppa.sources", result.stdout)
        self.assertTrue(result.stdout.endswith(line), result.stdout)
        for mint, value in (("22.3", "test"), ("27", "main")):
            result = self.bash(script, MINT_VERSION=mint, CARAMOS_BUILD_PPA=value)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("FILES", result.stdout)

    def test_edition_without_a_hash_stops(self) -> None:
        (self.folder / "mate.iso").write_bytes(ISO)
        result = self.bash('resolve_iso mate.iso; echo "MINT_ISO=$MINT_ISO"', edition="mate")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("MINT_ISO=", result.stdout)
        self.assertIn("scripts/config.sh", result.stdout)  # where the hash is missing

    def test_nothing_is_downloaded_without_a_hash(self) -> None:
        # An edition that config.sh does not know, and a new MINT_VERSION whose hashes nobody has entered yet.
        (self.folder / "served").write_bytes(ISO)
        script = f'{self.WGET}\nresolve_iso ""\necho "MINT_ISO=$MINT_ISO"'
        for case in ({"edition": "mate"}, {"MINT_VERSION": "22.9"}):
            with self.subTest(**case):
                result = self.bash(script, **case)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("MINT_ISO_SHA256", result.stdout)
                self.assertEqual(self.calls(), 0)
                result = self.bash(script, CARAMOS_ISO_ANY="1", **case)
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertEqual(self.calls(), 1)
                (self.folder / "calls").unlink()

    def test_right_iso_passes(self) -> None:
        for args, name in ((("mine.iso",), "mine.iso"), ((), NAME)):
            with self.subTest(given=args):
                (self.folder / name).write_bytes(ISO)
                result = self.resolve(*args)
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertIn(f"\nMINT_ISO={name}\n", result.stdout)
                (self.folder / name).unlink()

    def test_wrong_iso_stops(self) -> None:
        for args, name in ((("mine.iso",), "mine.iso"), ((), NAME)):
            with self.subTest(given=args):
                (self.folder / name).write_bytes(OTHER)
                result = self.resolve(*args, before=self.WGET)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertNotIn("MINT_ISO=", result.stdout)
                self.assertIn(sha256(ISO), result.stdout)
                self.assertIn(sha256(OTHER), result.stdout)
                self.assertEqual(self.files(), {name: OTHER})  # a person's file is theirs
                self.assertEqual(self.calls(), 0)
                (self.folder / name).unlink()

    def test_another_mint_on_request(self) -> None:
        for args, name in ((("mine.iso",), "mine.iso"), ((), NAME)):
            with self.subTest(given=args):
                (self.folder / name).write_bytes(OTHER)
                result = self.resolve(*args, CARAMOS_ISO_ANY="1")
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertRegex(result.stdout, r"WARN.*CARAMOS_ISO_ANY")
                self.assertIn(f"\nMINT_ISO={name}\n", result.stdout)
                self.assertNotEqual(self.resolve(*args, CARAMOS_ISO_ANY="0").returncode, 0)
                (self.folder / name).unlink()

    def test_download_is_checked(self) -> None:
        (self.folder / "served").write_bytes(ISO)
        result = self.resolve(before=self.WGET)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn(f"\nMINT_ISO={NAME}\n", result.stdout)
        self.assertEqual(self.files(), {NAME: ISO})
        self.assertEqual(self.calls(), 1)

    def test_download_goes_on_where_it_was_cut(self) -> None:
        (self.folder / "served").write_bytes(ISO)
        (self.folder / PART).write_bytes(ISO[:500])
        result = self.resolve(before=self.WGET)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.files(), {NAME: ISO})
        self.assertEqual(self.calls(), 1)

    def test_wrong_download_is_deleted_before_the_next_try(self) -> None:
        (self.folder / "served").write_bytes(ISO)
        (self.folder / PART).write_bytes(OTHER)  # wget -c continues a foreign file
        result = self.resolve(before=self.WGET)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.files(), {NAME: ISO})
        self.assertEqual(self.calls(), 2)

    def test_mirror_with_another_file_stops(self) -> None:
        (self.folder / "served").write_bytes(OTHER)
        result = self.resolve(before=self.WGET)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("MINT_ISO=", result.stdout)
        self.assertIn(sha256(ISO), result.stdout)
        self.assertIn(sha256(OTHER), result.stdout)
        self.assertEqual(self.files(), {})
        self.assertEqual(self.calls(), 2)  # 3 GB each: a second whole download of the same wrong file is enough

    def test_download_that_fails_is_tried_five_times(self) -> None:
        wget = 'sleep() { :; }\nwget() { echo wget >> calls; printf half > "${!#}"; [ "$(wc -l < calls)" = "$GOOD" ]; }'
        result = self.resolve(before=wget, GOOD="never")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("MINT_ISO=", result.stdout)
        self.assertEqual(self.calls(), 5)
        self.assertEqual(self.files(), {PART: b"half"})  # the next build goes on from here
        # Only the last try ends, with a wrong file: the message is the one about the file.
        (self.folder / "calls").unlink()
        result = self.resolve(before=wget, GOOD="5")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("MINT_ISO=", result.stdout)
        self.assertIn(sha256(ISO), result.stdout)
        self.assertEqual(self.files(), {})


class IsoNameTests(ScriptTests):
    # What is not there on a developer's machine or needs root. The stand-in for xorriso writes down its arguments, one
    # a line, as mksquashfs does.
    TOOLS = """
    umount_chroot() { :; }
    mksquashfs() { printf '%s\\n' "$@" > "$SCRIPT_DIR/mksquashfs.args"; printf 'hsqs\\0\\0\\0\\0\\0\\0\\0\\0\\0\\0\\2\\0' > "$2"; }
    xorriso() { printf '%s\\n' "$@" > "$SCRIPT_DIR/xorriso.args"; }
    ISOHYBRID_MBR="$SCRIPT_DIR/isohdpfx.bin"
    ISO_SHA256=its-hash
    """

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg-query")

    def setUp(self) -> None:
        super().setUp()
        (self.folder / "isohdpfx.bin").write_bytes(b"MBR")
        (self.folder / "tools").symlink_to(REPO / "tools")
        for name in ("squashfs/boot/initrd.img-6.14", "custom/casper/initrd.lz", "custom/isolinux/isolinux.bin",
                     "customized"):
            path = self.folder / "build" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n", encoding="utf-8")
        # Mint's image has its own device files, of which these are three.
        (self.folder / "build/squashfs/dev").mkdir()
        for name in ("null", "random", "urandom"):
            (self.folder / "build/squashfs/dev" / name).symlink_to(f"/dev/{name}")
        (self.folder / "build/edition").write_text("cinnamon\n", encoding="utf-8")
        (self.folder / "build/source-iso").write_text("its-hash\n", encoding="utf-8")
        (self.folder / "build/custom/casper/filesystem.manifest-remove").write_text("ubiquity\n", encoding="utf-8")
        self.image("1.7.0~test0-0caramos1")

    def image(self, version: str | None) -> None:
        """The dpkg state of an image with caramos-ota VERSION, or without caramos-ota."""
        status = self.folder / "build/squashfs/var/lib/dpkg/status"
        status.parent.mkdir(parents=True, exist_ok=True)
        status.write_text("" if version is None else textwrap.dedent(f"""\
            Package: caramos-ota
            Status: install ok installed
            Maintainer: Nobody <nobody@example.org>
            Architecture: all
            Version: {version}
            Description: a test
            """), encoding="utf-8")

    def arguments(self, tool: str) -> list[str]:
        return (self.folder / f"{tool}.args").read_text(encoding="utf-8").splitlines()

    def test_test_iso_has_its_own_name(self) -> None:
        for version, part in (("1.7.0~test0-0caramos1", "-test0"), ("1.7.0~test12-0caramos1", "-test12"),
                              ("1.7.0-0caramos1", "")):
            for edition in MINT_HASHES:
                with self.subTest(version=version, edition=edition):
                    self.image(version)
                    result = self.bash('CARAMOS_VERSION=1.7.0\nname_output_iso\necho "$OUTPUT_ISO"', edition=edition)
                    self.assertEqual(result.returncode, 0, result.stdout)
                    self.assertEqual(result.stdout, f"CaramOS-1.7.0{part}-{edition}-amd64.iso\n")

    def test_every_way_to_an_iso_names_it(self) -> None:
        # make build, make quick and make repack end in step_repack; make iso-only is step_repack_iso alone.
        self.image("1.7.0~test3-0caramos1")
        for step in ("step_repack", "step_repack_iso"):  # the second packs what the first one left
            with self.subTest(step=step):
                result = self.bash(f'{self.TOOLS}\nCARAMOS_VERSION=1.7.0\n{step}\necho "OUTPUT_ISO=$OUTPUT_ISO"')
                self.assertEqual(result.returncode, 0, result.stdout)
                name = "CaramOS-1.7.0-test3-cinnamon-amd64.iso"
                self.assertIn(f"\nOUTPUT_ISO={name}\n", result.stdout)
                arguments = self.arguments("xorriso")
                self.assertEqual(arguments[arguments.index("-output") + 1], str(self.folder / name))
                self.assertEqual(arguments[arguments.index("-volid") + 1], "CaramOS 1.7.0 Cinnamon")
                self.assertEqual(arguments[arguments.index("-isohybrid-mbr") + 1], str(self.folder / "isohdpfx.bin"))
                (self.folder / "xorriso.args").unlink()

    def test_the_device_files_of_mint_stay_in_the_image(self) -> None:
        """Without /dev/random in the new system the installer stood still for ever when the home folder was to be encrypted,
        with the disk erased already (seen on the public 1.7.0 ISO, 25 December 2026)."""
        root = self.folder / "build/squashfs"
        for name in ("proc", "sys", "run"):
            (root / name).mkdir()
            (root / name / "left").touch()
        self.assertEqual(self.bash(f"{self.TOOLS}\nstep_repack").returncode, 0)
        self.assertEqual(sorted(path.name for path in (root / "dev").iterdir()), ["null", "random", "urandom"])
        for name in ("proc", "sys", "run"):
            self.assertEqual(list((root / name).iterdir()), [], name)
        # A work tree that an older repack.sh emptied, and one where a program wrote a file in its place.
        for change in ("gone", "a file"):
            with self.subTest(change=change):
                (root / "dev/random").unlink(missing_ok=True)
                if change == "a file":
                    (root / "dev/random").touch()
                (self.folder / "mksquashfs.args").unlink(missing_ok=True)
                result = self.bash(f"{self.TOOLS}\nstep_repack")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("make clean-work", result.stdout)
                self.assertFalse((self.folder / "mksquashfs.args").exists())

    def test_image_without_caramos_ota_stops(self) -> None:
        # What `make boot-only` leaves of a fresh tree. `make quick` customises it and packs the ISO.
        self.image(None)
        for step in ("step_repack", "step_repack_iso"):
            with self.subTest(step=step):
                result = self.bash(f"{self.TOOLS}\n{step}\necho went on")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertNotIn("went on", result.stdout)
                self.assertIn("caramos-ota", result.stdout)
                self.assertIn("make quick", result.stdout)
                self.assertEqual(sorted(self.folder.glob("*.args")), [])

    def test_no_iso_without_the_system(self) -> None:
        # extract.sh leaves Mint's squashfs out of build/custom, so there is none after `make customize-only`.
        result = self.bash(f"{self.TOOLS}\nstep_repack_iso\necho went on")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("went on", result.stdout)
        self.assertIn("filesystem.squashfs", result.stdout)
        self.assertIn("make repack", result.stdout)
        self.assertFalse((self.folder / "xorriso.args").exists())
        result = self.bash(f"{self.TOOLS}\nstep_repack")  # which is `make repack`
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue((self.folder / "xorriso.args").exists())

    def test_no_iso_that_a_usb_stick_cannot_boot(self) -> None:
        # Without the MBR code of package isolinux, a BIOS computer does not start from a USB stick with this ISO.
        (self.folder / "isohdpfx.bin").unlink()
        (self.folder / "build/custom/casper/filesystem.squashfs").touch()
        for step in ("step_repack", "step_repack_iso"):
            with self.subTest(step=step):
                result = self.bash(f"{self.TOOLS}\n{step}\necho went on")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertNotIn("went on", result.stdout)
                self.assertIn(str(self.folder / "isohdpfx.bin"), result.stdout)
                self.assertIn("isolinux", result.stdout)
                self.assertEqual(sorted(self.folder.glob("*.args")), [])  # not after minutes of mksquashfs either

    def test_missing_mbr_code_is_installed(self) -> None:
        # isolinux has no command of its own, so install_deps would not miss it.
        script = """
        preseed_noninteractive_packages() { :; }
        command() { return 0; }
        python3() { return 0; }
        APT_GET=(echo apt-get)
        ISOHYBRID_MBR="$SCRIPT_DIR/isohdpfx.bin"
        install_deps
        """
        self.assertNotIn("apt-get", self.bash(script).stdout)
        (self.folder / "isohdpfx.bin").unlink()
        self.assertRegex(self.bash(script).stdout, r"(?m)^apt-get install .*\bisolinux\b")
        # Without a network apt fails: the last line says what to install, not only apt's own errors.
        for fails in ("update", "install"):
            with self.subTest(fails=fails):
                offline = f'apt() {{ echo "E: apt $1"; [ "$1" != {fails} ]; }}\n' + script.replace("(echo apt-get)", "(apt)")
                result = self.bash(offline + "\necho went on")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertNotIn("went on", result.stdout)
                self.assertRegex(result.stdout.splitlines()[-1], r"ERROR.*apt install .*\bisolinux\b")

    def test_unfinished_image_stops(self) -> None:
        # What step_customize leaves when one of its steps fails (test_image_files.py).
        (self.folder / "build/customized").unlink()
        for step in ("step_repack", "step_repack_squashfs", "step_repack_iso"):
            with self.subTest(step=step):
                result = self.bash(f"{self.TOOLS}\n{step}\necho went on")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertNotIn("went on", result.stdout)
                self.assertIn("make customize-only", result.stdout)
                self.assertEqual(sorted(self.folder.glob("*.args")), [])

    def test_medium_is_checked_before_the_iso(self) -> None:
        self.assertEqual(self.bash(f"{self.TOOLS}\nstep_repack").returncode, 0)
        medium = self.folder / "build/custom"
        self.assertEqual((medium / "casper/filesystem.manifest").read_text("utf-8"), "caramos-ota\t1.7.0~test0-0caramos1\n")
        # `make iso-only` after the image got another package: the manifest is the one of the image before.
        (self.folder / "xorriso.args").unlink()
        self.image("1.7.0~test1-0caramos1")
        result = self.bash(f"{self.TOOLS}\nstep_repack_iso\necho went on")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("went on", result.stdout)
        self.assertRegex(result.stdout, r"FAIL medium: .*filesystem\.manifest(.|\n)*make repack")
        self.assertFalse((self.folder / "xorriso.args").exists())

    def test_the_release_notes_of_the_installer_are_ours(self) -> None:
        # The first page of the installer has a link to them: on Mint's medium it leads to linuxmint.com.
        notes = self.folder / "build/custom/.disk/release_notes_url"
        notes.parent.mkdir(exist_ok=True)
        notes.write_text("https://www.linuxmint.com/rel_adrien.php\n", encoding="utf-8")
        result = self.bash(f"{self.TOOLS}\nstep_repack")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(notes.read_text(encoding="utf-8"), "https://caramos.vietnamlinuxfamily.net/\n")
        self.assertIn(f"{hashlib.md5(notes.read_bytes()).hexdigest()}  ./.disk/release_notes_url\n",
                      (self.folder / "build/custom/md5sum.txt").read_text(encoding="utf-8"))

    def build_record(self) -> dict[str, str]:
        text = (self.folder / "build/custom/.disk/caramos-build").read_text(encoding="utf-8")
        return dict(line.split("=", 1) for line in text.splitlines())

    def test_the_iso_says_which_commit_it_is_of(self) -> None:
        def git(*args: str) -> str:
            return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", *args], cwd=self.folder,
                                  check=True, capture_output=True, text=True, env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"}
                                  ).stdout.strip()

        def repack() -> dict[str, str]:
            result = self.bash(f"{self.TOOLS}\nCARAMOS_VERSION=2.0.0\nstep_repack", MINT_VERSION="27")
            self.assertEqual(result.returncode, 0, result.stdout)
            return self.build_record()

        def customize() -> None:   # the line of step_customize
            self.assertEqual(0, self.bash('source_state > "$WORK_DIR/source-state"').returncode)
        rest = {"VERSION": "2.0.0", "MINT_VERSION": "27", "EDITION": "cinnamon"}
        self.assertEqual({"COMMIT": "unknown", "LOCAL_CHANGES": "unknown", **rest}, repack(), "a folder without .git")
        (self.folder / ".gitignore").write_text("build/\n*.args\n*.iso\n", encoding="utf-8")
        (self.folder / "source").write_text("x\n", encoding="utf-8")
        git("init", "-q")
        git("add", ".")
        git("commit", "-q", "-m", "x")
        commit = git("rev-parse", "HEAD")
        customize()
        self.assertEqual({"COMMIT": commit, "LOCAL_CHANGES": "0", **rest}, repack())
        self.assertIn("  ./.disk/caramos-build\n", (self.folder / "build/custom/md5sum.txt").read_text(encoding="utf-8"))
        (self.folder / "source").write_text("y\n", encoding="utf-8")
        self.assertEqual("unknown", repack()["COMMIT"], "changed between the packages and the ISO")
        (self.folder / "new").mkdir()
        for name in ("one", "two"):
            (self.folder / "new" / name).touch()
        customize()
        self.assertEqual({"COMMIT": commit, "LOCAL_CHANGES": "3", **rest}, repack())
        script = (REPO / "scripts/customize.sh").read_text(encoding="utf-8")
        self.assertLess(script.index('source_state > "$WORK_DIR/source-state"'), script.index("\n    step_install_packages\n"))

    def test_block_size_is_128k(self) -> None:
        result = self.bash(f"{self.TOOLS}\nstep_repack")
        self.assertEqual(result.returncode, 0, result.stdout)
        arguments = self.arguments("mksquashfs")
        self.assertEqual(arguments[arguments.index("-b") + 1], "128K")
        self.assertIn("-noappend", arguments)

    def test_header_does_not_promise_a_name(self) -> None:
        result = self.bash("MINT_ISO=mint.iso\nprint_header")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("mint.iso", result.stdout)
        self.assertNotIn("Output", result.stdout)


class CleanTests(ScriptTests):
    def test_clean_takes_a_download_that_was_cut(self) -> None:
        # `make clean`, without root, in the test's folder: build.sh works in the folder it is started from.
        tools = self.folder / "bin"
        tools.mkdir()
        for name in ("sync", "umount", "gum"):  # sync waits for the whole computer; umount and gum have nothing to do
            (tools / name).write_text('#!/bin/sh\n[ "${0##*/}" != gum ] || echo "$@"\n', encoding="utf-8")
            (tools / name).chmod(0o755)
        for name in (NAME, PART, "CaramOS-1.7.0-test0-cinnamon-amd64.iso", "mine.iso"):
            (self.folder / name).write_bytes(ISO)
        result = subprocess.run(["bash", str(REPO / "build.sh"), "--clean"], cwd=self.folder, text=True, check=False,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                env={"PATH": f"{tools}:{os.environ['PATH']}", "LC_ALL": "C.UTF-8"})
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(sorted(path.name for path in self.folder.glob("*.iso*")), [NAME, "mine.iso"])


class WorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = BUILD.read_text(encoding="utf-8")

    def step(self, name: str) -> str:
        """The shell script of the step NAME."""
        match = re.search(rf"\n      - name: {re.escape(name)}\n(?P<step>(?:(?:        .*)?\n)+)", self.text)
        self.assertIsNotNone(match, f"no step {name!r} in build.yml")
        run = re.search(r"\n?        run: \|\n(?P<run>(?:(?:          .*)?\n)+)", match["step"])
        self.assertIsNotNone(run, f"step {name!r} has no script")
        return textwrap.dedent(run["run"])

    def run_step(self, name: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", "-e", "-c", self.step(name)], cwd=REPO, capture_output=True, text=True,
                              check=False, env={"PATH": os.environ["PATH"], **env})

    def test_inputs_have_a_fallback(self) -> None:
        # A push has no inputs and gets no defaults either: they are empty there, and in a release tag's build.
        for name, default in (("test_n", "0"), ("compression", "lz4")):
            with self.subTest(input=name):
                uses = re.findall(rf"inputs\.{name}\b.{{0,20}}", self.text)
                self.assertTrue(uses)
                for use in uses:
                    self.assertTrue(use.startswith(f"inputs.{name} || '{default}' }}}}"), use)

    def test_only_known_inputs_build(self) -> None:
        name = "Test number and compression are valid"
        for number, compression in (("0", "lz4"), ("12", "xz")):
            with self.subTest(number=number, compression=compression):
                result = self.run_step(name, CARAMOS_TEST_N=number, COMPRESSION=compression)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for number, compression in (("", "lz4"), ("01", "lz4"), ("-1", "lz4"), ("1\n2", "lz4"), ("1 ", "lz4"),
                                    ("x", "lz4"), ("0", ""), ("0", "XZ"), ("0", "gzip")):
            with self.subTest(number=number, compression=compression):
                result = self.run_step(name, CARAMOS_TEST_N=number, COMPRESSION=compression)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("::error::", result.stdout)

    def test_cached_iso_goes_with_its_hash(self) -> None:
        for edition, value in MINT_HASHES.items():
            with self.subTest(edition=edition), tempfile.NamedTemporaryFile() as output:
                result = self.run_step("Name and hash of Mint's ISO", MINT_EDITION=edition, GITHUB_OUTPUT=output.name)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(Path(output.name).read_text(), f"file=linuxmint-22.3-{edition}-64bit.iso\n"
                                                                f"key=mint-iso-22.3-{edition}\nsha256={value[:12]}\n")
        self.assertIn("\n          key: ${{ steps.mint.outputs.key }}-${{ steps.mint.outputs.sha256 }}\n", self.text)

    def test_wrong_iso_from_the_cache_is_downloaded_instead(self) -> None:
        # build.sh takes a file that lies there for a person's own, stops on a wrong one and keeps it.
        config = (REPO / "scripts/config.sh").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="caramos-cached-iso-") as temporary:
            folder = Path(temporary)
            (folder / "scripts").mkdir()
            (folder / "scripts/config.sh").write_text(config.replace(MINT_HASHES["cinnamon"], sha256(ISO)), encoding="utf-8")
            for cached, kept in ((ISO, "yes"), (OTHER, "no"), (None, "no")):
                with self.subTest(cached=cached and cached[:12]):
                    (folder / NAME).unlink(missing_ok=True)
                    (folder / "output").write_text("", encoding="utf-8")
                    if cached is not None:
                        (folder / NAME).write_bytes(cached)
                    result = subprocess.run(["bash", "-e", "-c", self.step("Drop a wrong ISO from the cache")], cwd=folder,
                                            capture_output=True, text=True, check=False,
                                            env={"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(folder / "output")})
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual((folder / NAME).exists(), kept == "yes")
                    self.assertEqual((folder / "output").read_text(), f"kept={kept}\n")
                    self.assertEqual("::warning::" in result.stdout, cached == OTHER)
        # Restored, looked at, built, and only a downloaded one saved.
        names = re.findall(r"\n      - name: (.*)", self.text)
        order = [names.index(name) for name in ("Restore Mint's ISO", "Drop a wrong ISO from the cache",
                                                "Build CaramOS ISO", "Save Mint's ISO")]
        self.assertEqual(order, sorted(order))
        self.assertIn("\n      - name: Save Mint's ISO\n        if: steps.mint-iso-check.outputs.kept == 'no'\n", self.text)

    def build_step(self, ref: str, compression: str = "lz4", iso: str = "") -> subprocess.CompletedProcess[str]:
        """The build step, with a stand-in for sudo that says what it was told and makes the file ISO."""
        temporary = tempfile.TemporaryDirectory(prefix="caramos-build-step-")
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        for name in ("caramos-artwork_1.0_all.deb", "inputs.txt"):
            (folder / name).touch()
        script = 'sudo() { echo "deb=${CARAMOS_ARTWORK_DEB##*/} $*"; printenv CARAMOS_ARTWORK_DEB; touch "$ISO"; }\n'
        return subprocess.run(["bash", "-e", "-c", script + self.step("Build CaramOS ISO")], cwd=folder,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
                              env={"PATH": os.environ["PATH"], "GITHUB_REF": ref, "COMPRESSION": compression,
                                   "GITHUB_REF_NAME": ref.rpartition("/")[2], "ARTWORK": str(folder),
                                   "MINT_EDITION": "xfce", "ISO": iso or "CaramOS-1.7.0-xfce-amd64.iso"})

    def test_what_build_sh_is_told(self) -> None:
        cases = (("refs/heads/main", "lz4", ""), ("refs/heads/caramos-1.7-packages", "xz", " --release"),
                 ("refs/tags/v1.7.0", "lz4", " --release"), ("refs/tags/v1.7.0", "xz", " --release"))
        for ref, compression, option in cases:
            with self.subTest(ref=ref, compression=compression):
                result = self.build_step(ref, compression)
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertIn(f"\ndeb=caramos-artwork_1.0_all.deb -E ./build.sh{option}\n", result.stdout)
                self.assertRegex(result.stdout, r"\n/\S+/caramos-artwork_1\.0_all\.deb\n")  # exported, a whole path

    def test_no_test_iso_from_a_release_tag(self) -> None:
        iso = "CaramOS-1.7.0-test0-xfce-amd64.iso"
        self.assertEqual(self.build_step("refs/heads/caramos-1.7-packages", iso=iso).returncode, 0)
        result = self.build_step("refs/tags/v1.7.0", iso=iso)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("::error::", result.stdout)


if __name__ == "__main__":
    unittest.main()
