"""The name of the boot entry, whatever order GRUB reads its settings in (TC-ID-06), and what dpkg does with Linux Mint's
50_linuxmint.cfg, a configuration file of ubuntu-system-adjustments, while caramos-branding keeps it out of GRUB's sight.

update-grub reads /etc/default/grub.d/*.cfg in the order of their names. grub-install, which names the entry in the
firmware and the folder on the EFI partition, does not: it sorts the list, but by where the names are in its memory
(GRUB 2.12 of Ubuntu 24.04, default-grub-d.patch: qsort() with strcmp() on pointers to pointers). So only one file may
set the name.
"""

from __future__ import annotations

import hashlib
import itertools
import os
import re
import subprocess
import unittest
from pathlib import Path

from fakepkg import make_deb
from harness import FakeRoot, require_tools
from test_boot import GRUB, HIDDEN_CFG, MINT_CFG, MINT_CFG_COPY, NAME_CFG, PAYLOAD, DebCase
from test_originals import GRUB_BACK, grub_file

OWNER = "ubuntu-system-adjustments"
MINTS = MINT_CFG_COPY.read_text(encoding="utf-8")
NEXT = MINTS + "# Since Mint 23\n"
MINE = MINTS.replace('"Ubuntu"', '"Lan"').replace("PROBER=false", "PROBER=true")
HIDDEN = Path(HIDDEN_CFG).name

# grub-install with a folder /etc/default/grub.d of our own: the names of $GRUB_D, in that order.
FOLDER = r"""
#define _GNU_SOURCE
#include <dirent.h>
#include <dlfcn.h>
#include <stdlib.h>
#include <string.h>

static DIR *settings;
static char *names;
static struct dirent64 entry;

DIR *opendir(const char *path) {
    DIR *(*real)(const char *) = (DIR *(*)(const char *)) dlsym(RTLD_NEXT, "opendir");
    if (strcmp(path, "/etc/default/grub.d") != 0)
        return real(path);
    names = strdup(getenv("GRUB_D"));
    return settings = real("/");
}

struct dirent64 *readdir64(DIR *folder) {
    struct dirent64 *(*real)(DIR *) = (struct dirent64 *(*)(DIR *)) dlsym(RTLD_NEXT, "readdir64");
    if (folder != settings)
        return real(folder);
    char *name = strsep(&names, "/");
    if (name == NULL)
        return NULL;
    strncpy(entry.d_name, name, sizeof entry.d_name - 1);
    return &entry;
}
"""
# grub-install gives the settings to the first `sh` of PATH. This one reads them below $ROOT, and keeps what it was
# asked to read, and its answer.
SHELL = r"""#!/bin/sh
printf '%s\n' "$2" > "$OUT.asked"
script=$(printf '%s\n' "$2" | sed "s|'/etc/default/|'$ROOT/etc/default/|g")
/bin/sh -c "$script" | tee "$OUT.answer"
"""


class GrubInstallTests(DebCase):
    """The real grub-install, as far as it goes without a disk: it reads its settings first."""

    def setUp(self) -> None:
        require_tools("grub-install", "cc")
        self.tools = self.folder("grub-install")
        source, shell = self.tools / "folder.c", self.tools / "sh"
        source.write_text(FOLDER, encoding="utf-8")
        shell.write_text(SHELL, encoding="utf-8")
        shell.chmod(0o755)
        subprocess.run(["cc", "-shared", "-fPIC", "-o", str(self.tools / "folder.so"), str(source), "-ldl"], check=True)

    def grub_install(self, root: FakeRoot, folder: tuple[str, ...]) -> tuple[list[str], str]:
        """The files it read, in its order, and the name it found. It ends at the missing folder of its modules, before
        it looks for a disk."""
        env = {"PATH": f"{self.tools}:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "ROOT": str(root.base),
               "LD_PRELOAD": str(self.tools / "folder.so"), "GRUB_D": "/".join(folder), "OUT": str(self.tools / "sh")}
        nowhere = str(self.tools / "nowhere")
        result = subprocess.run(
            ["grub-install", "--target=x86_64-efi", "--no-nvram", f"--directory={nowhere}",
             f"--efi-directory={nowhere}", f"--boot-directory={nowhere}"],
            env=env, capture_output=True, text=True, check=False)
        self.assertIn(f"{nowhere}/modinfo.sh doesn't exist", result.stderr)
        asked = re.findall(r"\. '/etc/default/grub\.d/([^']*)'", (self.tools / "sh.asked").read_text(encoding="utf-8"))
        answer = (self.tools / "sh.answer").read_text(encoding="utf-8")
        return asked, re.search("^GRUB_DISTRIBUTOR=(.*)$", answer, re.MULTILINE)[1]

    def in_every_order(self, root: FakeRoot) -> dict[tuple[str, ...], str]:
        """What it read -> the name, for every order in which the folder can give its files."""
        root.write(GRUB, grub_file(GRUB_BACK))  # it is asked for on a machine that has one, such as the one of this test
        files = sorted(path.name for path in (root.base / "etc/default/grub.d").iterdir())
        found = {}
        for folder in itertools.permutations(files):
            asked, name = self.grub_install(root, folder)
            self.assertEqual(sorted(asked), [file for file in files if file.endswith(".cfg")])
            found[tuple(asked)] = name
        return found

    def test_the_name_in_every_order(self) -> None:
        for machine, root in (("1.x", self.caramos_1x()), ("Mint", self.mint_root())):
            with self.subTest(machine=machine):
                self.call(root, "--install", self.branding)
                self.assertEqual(set(self.in_every_order(root).values()), {"CaramOS"})

    def test_two_files_with_a_name_are_a_toss_up(self) -> None:
        # Why Mint's file may not stay: were GRUB to sort by name one day, this test would say so.
        root = self.mint_root()
        self.call(root, "--install", self.branding)
        root.write(MINT_CFG, MINTS)
        found = self.in_every_order(root)
        self.assertEqual(set(found.values()), {"Ubuntu", "CaramOS"})
        self.assertGreater(len(found), 1, "one order, whatever the folder gives")


class MintsFileTests(DebCase):
    """dpkg and the hidden file. stdin is closed: a question would end the call with an error."""

    def owner(self, version: str, content: str = MINTS) -> Path:
        return make_deb(self.folder("owner"), OWNER, {MINT_CFG: content}, version=version)

    def installed(self) -> FakeRoot:
        root = self.mint_root()
        self.call(root, "--install", self.branding)
        self.assertHidden(root, MINTS)
        return root

    def assertHidden(self, root: FakeRoot, content: str | None, *, beside: tuple[str, ...] = ()) -> None:
        """Mint's file is where GRUB does not read it, and the name and Mint's other setting count all the same."""
        self.assertEqual(root.diversions()[MINT_CFG], (HIDDEN_CFG, "caramos-branding"))
        self.assertFalse((root.base / MINT_CFG.lstrip("/")).exists())
        self.assertEqual(self.beside(root), {HIDDEN, *beside} if content is not None else set(beside))
        if content is not None:
            self.assertEqual(root.read(HIDDEN_CFG), content)
        self.assertEqual(self.names(root), {"CaramOS"})
        self.assertEqual(self.settings(root, "GRUB_DISABLE_OS_PROBER"), "false")

    def assertBack(self, root: FakeRoot, content: str | None) -> None:
        self.assertNotIn(MINT_CFG, root.diversions())
        self.assertEqual(self.beside(root), set())
        file = root.base / MINT_CFG.lstrip("/")
        self.assertEqual(root.read(MINT_CFG) if file.exists() else None, content)

    def verify(self, root: FakeRoot) -> str:
        """Without a diversion: whether the file is as its package has it. With one dpkg compares nothing, so there the
        tests compare the content with the md5 that it recorded."""
        return root.dpkg("--verify", OWNER).stdout

    def recorded(self, root: FakeRoot) -> str:
        command = ["dpkg-query", f"--admindir={root.admindir}", "-W", "-f", "${Conffiles}", OWNER]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout.split()[1]

    def test_the_owners_next_versions(self) -> None:
        root = self.installed()
        self.assertEqual(self.verify(root), "")
        for version, content in (("2", MINTS), ("2", MINTS), ("3", NEXT)):  # the second time: a reinstall
            with self.subTest(version=version):
                self.call(root, "--install", self.owner(version, content))
                self.assertHidden(root, content)
                self.assertEqual(self.verify(root), "")
                self.assertEqual(self.recorded(root), hashlib.md5(content.encode()).hexdigest())
        self.call(root, "--purge", "caramos-branding")
        self.assertBack(root, NEXT)
        self.assertEqual(self.verify(root), "")

    def test_the_owner_goes_and_comes(self) -> None:
        root = self.installed()
        self.call(root, "--remove", OWNER)
        self.assertHidden(root, MINTS)
        # dpkg 1.22.6 purges no configuration file that is diverted at that moment, whoever diverts it.
        self.call(root, "--purge", OWNER)
        self.assertHidden(root, MINTS)
        self.call(root, "--install", self.owner("2"))
        self.assertHidden(root, MINTS)
        self.call(root, "--purge", "caramos-branding")
        self.assertBack(root, MINTS)
        self.call(root, "--purge", OWNER)
        self.assertFalse((root.base / MINT_CFG.lstrip("/")).exists())

    def test_a_persons_own_change(self) -> None:
        root = self.mint_root()
        root.write(MINT_CFG, MINE, mode=0o600)
        result = self.call(root, "--install", self.branding)
        self.assertIn(f"original: kept user file {MINT_CFG}\n", result.stdout)
        self.assertHidden(root, MINE)
        self.assertEqual(self.verify(root), "")  # dpkg 1.22.6 says nothing of a changed file that is diverted
        self.call(root, "--install", self.owner("2"))
        self.assertHidden(root, MINE)
        # Another content of Mint's: dpkg asks, as it would without us, and in the way of caramos-ota it keeps the
        # person's file. Mint's stays next to it, not under a name that GRUB reads.
        self.assertIn("conffile prompt", root.dpkg("--install", str(self.owner("3", NEXT))).stderr)
        self.call(root, *FakeRoot.UNATTENDED, "--configure", "-a")
        self.assertHidden(root, MINE, beside=(f"{HIDDEN}.dpkg-dist",))
        self.call(root, "--install", self.repacked("9"))
        self.assertHidden(root, MINE, beside=(f"{HIDDEN}.dpkg-dist",))
        self.call(root, "--purge", "caramos-branding")
        self.assertEqual((root.read(MINT_CFG), (root.base / MINT_CFG.lstrip("/")).stat().st_mode & 0o777), (MINE, 0o600))
        self.assertEqual(self.beside(root), {f"{Path(MINT_CFG).name}.dpkg-dist"})

    def test_a_file_that_somebody_deleted(self) -> None:
        for when in ("before", "after"):
            with self.subTest(deleted=when):
                root = self.mint_root() if when == "before" else self.installed()
                (root.base / (MINT_CFG if when == "before" else HIDDEN_CFG).lstrip("/")).unlink()
                self.call(root, "--install", self.branding)
                self.assertHidden(root, None)
                self.call(root, "--install", self.owner("2"))  # dpkg does not bring back what a person deleted
                self.assertHidden(root, None)
                self.call(root, *FakeRoot.UNATTENDED, "--install", self.owner("3", NEXT))
                self.assertHidden(root, None, beside=(f"{HIDDEN}.dpkg-dist",))
                self.call(root, "--purge", "caramos-branding")
                self.assertFalse((root.base / MINT_CFG.lstrip("/")).exists())
                self.assertEqual(self.beside(root), {f"{Path(MINT_CFG).name}.dpkg-dist"})

    def test_a_file_written_at_the_old_name(self) -> None:
        # Somebody puts a 50_linuxmint.cfg there again: a second name, until our next version sets it aside.
        root = self.installed()
        root.write(MINT_CFG, MINE)
        self.assertEqual(self.names(root), {"CaramOS", "Lan"})
        self.call(root, "--install", self.repacked("9"))
        old = f"{Path(MINT_CFG).name}.dpkg-old"
        self.assertHidden(root, MINTS, beside=(old,))
        self.assertEqual(root.read(f"{MINT_CFG}.dpkg-old"), MINE)

    def test_upgrade_reinstall_removal_and_purge(self) -> None:
        root = self.installed()
        for deb in (self.branding, self.repacked("9")):
            self.call(root, "--install", deb)
            self.assertHidden(root, MINTS)
        self.call(root, "--remove", "caramos-branding")
        self.assertBack(root, MINTS)
        self.assertEqual(self.verify(root), "")
        # Our settings stay until the purge, as dpkg keeps every configuration file: two names, so grub-install takes
        # either, and update-grub the later one.
        self.assertTrue(root.read(NAME_CFG))
        self.assertEqual(self.settings(root, "GRUB_DISTRIBUTOR"), "CaramOS")
        self.assertEqual(self.names(root), {"CaramOS", "Ubuntu"})
        self.call(root, "--install", self.branding)
        self.assertHidden(root, MINTS)
        self.call(root, "--purge", "caramos-branding")
        self.assertBack(root, MINTS)
        self.assertEqual(self.names(root), {"Ubuntu"})

    def test_a_1x_machine_goes_back_to_mint(self) -> None:
        # The name that 1.x wrote into Mint's file does not come back with it.
        root = self.caramos_1x()
        self.call(root, "--install", self.branding)
        self.assertHidden(root, MINTS)
        self.assertEqual(self.verify(root), "")
        self.call(root, "--install", self.owner("3", NEXT))
        self.call(root, "--purge", "caramos-branding")
        self.assertBack(root, NEXT)
        self.assertEqual(self.names(root), {"Ubuntu"})

    def test_nothing_of_mints_settings_is_lost(self) -> None:
        # Every variable that Mint's file sets, in every known version of it, is in ours; all but the name as Mint has it.
        def variables(text: str) -> dict[str, str]:
            return dict(re.findall(r"^\s*(?:export\s+)?([A-Za-z_]\w*)=(.*)$", text, re.MULTILINE))

        ours = variables((PAYLOAD / NAME_CFG.lstrip("/")).read_text(encoding="utf-8"))
        copies = list((PAYLOAD / "usr/share/caramos/originals").glob(f"*{MINT_CFG}"))
        self.assertTrue(copies)
        for copy in copies:
            with self.subTest(release=os.path.relpath(copy, PAYLOAD)):
                mints = variables(copy.read_text(encoding="utf-8"))
                self.assertEqual(mints.pop("GRUB_DISTRIBUTOR"), '"Ubuntu"')
                self.assertTrue(mints)
                self.assertEqual({name: ours.get(name) for name in mints}, mints)


if __name__ == "__main__":
    unittest.main()
