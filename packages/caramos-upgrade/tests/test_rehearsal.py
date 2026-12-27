"""rehearse.py: the whole upgrade with the real apt and dpkg on a copy of a computer in a folder, and what is found in it. The
copy is a plain one here; the overlays and namespaces are those of caramos-convert, whose tests (test_trial.py) try them, and
test_rehearsal_whole.py goes through all of it."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import cuts as killing
from aptrepo import workshop
from caramos17 import FOREIGN, UBUNTU, Caramos17, Repository
from fakepkg import make_deb
from test_rehearse import FolderCopy

from caramos_convert import trial
from caramos_upgrade import cuts, rehearse, stages, texts

# Whoever runs the tests. fakeroot shows the real owners of what it has not seen (-u).
LAN = max(os.getuid(), 1000)
PEOPLE = f"root:x:0:0::/root:/bin/sh\nlan:x:{LAN}:{LAN}::/home/lan:/bin/bash\n"


class LookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        killing.quiet(cls.addClassCleanup)
        cls.first = Caramos17(workshop() / "rehearsal").whole()
        cls.first.write("/home/lan/Documents/thesis.odt", "years")
        cls.first.write("/etc/passwd", PEOPLE)
        cls.first.write("/etc/mine.conf", "mine")
        if os.getuid() == 0:
            for path in (cls.first.root / "home/lan", *(cls.first.root / "home/lan").rglob("*")):
                os.chown(path, LAN, LAN)

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-rehearse-")))
        self.machine = self.first.twin(self.tmp / "one")
        self.accounts = [{"settings": {}, "there": {}}] * 2
        self.told: list[dict] = []

    def scripted(self, postinst: str, files: dict[str, str] | None = None) -> None:
        deb = make_deb(self.tmp, "app", files, version="2", postinst=f"#!/bin/sh\n{postinst}\n")
        self.machine.installed("app")
        self.machine.new[UBUNTU].add("app", "2", deb=deb)
        self.machine.publish()

    def look(self, **variables: str) -> list[str]:
        """Without the measures, which test_numbers looks at."""
        task = self.machine.task()
        before = self.machine.snapshot()
        other = self.machine.twin(self.tmp / "two")
        # The settings that keep apt in its folder name that folder.
        self.enterContext(mock.patch.object(rehearse, "USUAL", re.compile(f"{rehearse.USUAL.pattern}|/etc/apt/apt.conf.d/99test")))
        copy = FolderCopy(self.machine.root, other.root, other.environment() | variables, ("fakeroot", "-u"))
        copy.layers = []
        spec = {"folder": str(self.tmp), "names": task.names, "off": task.off, "before": task.before.words()}
        said = iter(self.accounts)
        with mock.patch.object(rehearse, "_account", lambda *_: next(said)):
            found = rehearse.look(copy, spec, rehearse.convert_rehearse.people(self.machine.root), lambda **message: self.told.append(message))
        self.assertEqual(self.machine.snapshot(), before, "the computer itself")
        for line in found:
            self.assertIn(line.split()[0], (*rehearse.STOPS, *rehearse.NOTES, "measure"))
        self.measures = [line for line in found if line.startswith("measure ")]
        return [line for line in found if line not in self.measures]

    def test_well(self) -> None:
        self.assertEqual(self.look(), [])
        self.assertEqual([line.split()[1] for line in self.measures],
                         ["before", "upgrade", "finish", "accounts", "written", "used", "least"])
        # apt's percent and the count of the packages come from two threads, so only each of them is in order. The one bar of the
        # window takes the highest of all (engine._progress).
        for counted in (False, True):
            done = [message["done"] for message in self.told if "done" in message and ("packages" in message) == counted]
            self.assertEqual(done, sorted(done))
        self.assertEqual(self.told[-1].get("done"), 100)

    def test_the_bar_follows_dpkg(self) -> None:
        """apt's percent stood still for a quarter of an hour on an old hard disk while hundreds of packages were unpacked."""
        self.assertEqual(self.look(), [])
        counts = [message["packages"] for message in self.told if message.get("packages")]
        self.assertGreater(counts[-1][2], 1)
        self.assertEqual(len(set(counts[-1])), 1, counts)
        self.assertEqual(self.told[-1].get("packages", []), [])

    def test_the_count_of_the_packages(self) -> None:
        """Only what comes counts, once each, and nothing that dpkg wrote down before."""
        log, told = self.tmp / "var/log/dpkg.log", []
        log.parent.mkdir(parents=True)
        log.write_text("2026-12-01 10:00:00 status installed a:amd64 2\n", encoding="utf-8")

        def note(*lines: str) -> None:
            seen = len(told)
            with log.open("a", encoding="utf-8") as file:
                file.writelines(f"2026-12-26 10:00:00 {line}\n" for line in lines)
            end = time.monotonic() + 5
            while len(told) == seen and time.monotonic() < end:
                time.sleep(0.01)

        with mock.patch.object(rehearse, "FOLLOW_SECONDS", 0.02), \
                rehearse._followed(self.tmp, {("a", "2"), ("b", "1:3"), ("c", "1")}, lambda **message: told.append(message)):
            note("status half-installed a:amd64 1", "status unpacked a:amd64 1", "status unpacked a:amd64 2", "status unpacked a:amd64 2")
            note("status unpacked b:all 1:3", "status installed other:amd64 1")
            note("status installed a:amd64 2")
        self.assertEqual([message["packages"] for message in told], [[1, 0, 3], [2, 0, 3], [2, 1, 3], []])
        done = [message["done"] for message in told[:-1]]
        self.assertEqual(done, [20, 40, 50])

    def test_a_package_that_fails(self) -> None:
        self.scripted("echo it says no >&2; exit 3")
        self.assertEqual(self.look(), ["package app"])
        self.assertTrue(any("it says no" in message.get("log", "") for message in self.told))

    def test_an_app_of_another_maker_that_fails(self) -> None:
        """Proton VPN's script starts its service itself, which no copy can do. The page says to take it away and to bring it
        back afterwards, instead of asking for help."""
        self.machine.source("mine.list", f"deb [trusted=yes] {FOREIGN} noble main\n")
        self.machine.repository(FOREIGN, "noble").add("vpn")
        new = self.machine.repositories["foreign new"] = Repository(self.machine.net, FOREIGN, "resolute")
        new.add("vpn", "2", deb=make_deb(self.tmp, "vpn", version="2", postinst="#!/bin/sh\nexit 1\n"))
        self.machine.installed("vpn")
        self.machine.publish()
        self.machine.read_own_lists()
        self.assertEqual(self.look(), ["clash vpn"])

    def test_two_packages_with_the_same_file(self) -> None:
        """Ubuntu's libopenmpi40 of 26.04 has a file of libopenmpi3t64 of 24.04 and does not say that it replaces it: dpkg stops.
        The page names the program that the person installed, which brought the old library, and says nothing of dpkg."""
        lib = "/usr/lib/x86_64-linux-gnu/libmpi.so.40"
        self.machine.write(lib, "4.1")
        self.machine.installed("libold")
        self.machine.write("/var/lib/dpkg/info/libold.list", f"/.\n{lib}\n")
        self.machine.installed("prog", depends="libold (>= 1)")
        self.machine.installed("other")
        self.machine.installed("tool", depends="libold")
        self.machine.write("/var/lib/dpkg/info/prog.list", "/.\n/usr/share/applications/prog.desktop\n")
        self.machine.write("/var/lib/apt/extended_states", "Package: libold\nArchitecture: all\nAuto-Installed: 1\n")
        ubuntu = self.machine.new[UBUNTU]
        ubuntu.add("libnew", "1", deb=make_deb(self.tmp, "libnew", {lib: "5.0"}))
        ubuntu.add("prog", "2", depends="libnew")
        self.machine.publish()
        self.assertEqual(self.look(), ["clash prog"])
        page = texts.found("vi", "clash", [rehearse.Finding("clash", "prog")], window=True)
        self.assertEqual(page[1], [])
        self.assertNotIn("dpkg", page[0])

    def test_a_file_that_dpkg_took_as_it_was_told(self) -> None:
        """It has not stopped the upgrade, so the page does not name the program over it."""
        said = {"code": "apt", "detail": "dpkg: warning: trying to overwrite '/usr/lib/a.so', which is also in package tool 1\nE: it says no"}
        view = self.machine.view()
        self.assertEqual([str(one) for one in rehearse._failed(view, said, view)], ["apt E: it says no"])

    def test_the_disk_is_full(self) -> None:
        self.scripted("echo 'No space left on device' >&2; exit 3")
        self.assertEqual(self.look(), ["room"])

    def test_the_boot(self) -> None:
        self.assertEqual(self.look(BOOT_FAILS="update-grub"), ["grub update-grub says no"])

    def test_the_checks_of_finish_count(self) -> None:
        self.scripted("rm $DPKG_ROOT/usr/sbin/lightdm")
        self.assertEqual(self.look(), ["login /usr/sbin/lightdm"])

    def test_files_of_nobody(self) -> None:
        """One that goes and one with new content are put aside before the upgrade, and the person hears of them. They hear of a
        settings file that stays as well."""
        self.scripted("rm $DPKG_ROOT/etc/mine.conf")
        self.assertEqual(self.look(), ["saved /etc/mine.conf"])
        shutil.rmtree(self.tmp / "two")
        self.scripted("echo new > $DPKG_ROOT/etc/mine.conf; : > $DPKG_ROOT/etc/app.conf.dpkg-dist")
        found = self.look()
        self.assertEqual(found, ["saved /etc/mine.conf", "kept /etc/app.conf"])
        self.assertEqual(rehearse.Result(found).stops, [])

    def test_files_that_cannot_be_put_aside(self) -> None:
        """Outside the folders of the system, too many, or too large: then the upgrade does not begin."""
        self.machine.write("/srv/family/photos.txt", "mine")
        self.scripted("rm $DPKG_ROOT/etc/mine.conf; echo new > $DPKG_ROOT/srv/family/photos.txt")
        found = self.look()
        self.assertEqual(found, ["system /etc/mine.conf", "rewritten /srv/family/photos.txt"])
        self.assertEqual(rehearse.Result(found).stops, found)
        for name, value in (("MOST_FILES", 0), ("MOST_BYTES", 3)):
            with self.subTest(name), mock.patch.object(rehearse.aside, name, value):
                shutil.rmtree(self.tmp / "two")
                self.scripted("rm $DPKG_ROOT/etc/mine.conf")
                self.assertEqual(self.look(), ["system /etc/mine.conf"])

    def test_what_the_script_of_a_package_has_made(self) -> None:
        """Ubuntu's libwine makes zlib1.dll in its script, which has the name with a wildcard only. Every computer with Wine was
        refused over it. A file beside it that no script names may be somebody's."""
        made, mine = "/usr/lib/x86_64-linux-gnu/wine/x86_64-windows/zlib1.dll", "/usr/lib/x86_64-linux-gnu/wine/x86_64-windows/mine.dll"
        for path in (made, mine, "/usr/local/lib/zlib1.dll", "/etc/zlib1.dll"):
            self.machine.write(path, "old")
        self.machine.write("/usr/x86_64-w64-mingw32/lib/zlib1.dll", "new")
        self.scripted("in=$DPKG_ROOT/usr/x86_64-w64-mingw32/lib/zlib*.dll\n"
                      "out=$DPKG_ROOT/usr/lib/x86_64-linux-gnu/wine/x86_64-windows/$(basename $in)\nhead -c 64 $in > $out\n"
                      "for f in ${out%/*}/m*.dll $DPKG_ROOT/usr/local/lib/z*.dll $DPKG_ROOT/etc/z*.dll; do echo new > $f; done")
        self.assertEqual(self.look(), ["saved /etc/zlib1.dll", f"saved {mine}", "saved /usr/local/lib/zlib1.dll"])

    def test_a_new_package_with_a_file_in_the_same_place(self) -> None:
        """dpkg writes over a file that no package has, and says nothing. A link of ldconfig's and the same content are nobody's
        work. Too many of them never stop the upgrade: they went without a word before."""
        lib = "/usr/lib/x86_64-linux-gnu"
        self.machine.write("/usr/share/fonts/truetype/mine/Mine.ttf", "of the person")
        self.machine.write("/usr/share/same.txt", "same")
        self.machine.write("/usr/lib/caramos-app.so", "of a package")
        self.machine.installed("lib")
        self.machine.write("/var/lib/dpkg/info/lib.list", "/.\n/usr/lib/caramos-app.so\n")
        (self.machine.root / f"{lib}/libapp.so.1".lstrip("/")).parent.mkdir(parents=True, exist_ok=True)
        (self.machine.root / f"{lib}/libapp.so.1".lstrip("/")).symlink_to("/usr/lib/caramos-app.so")
        files = {"/usr/share/fonts/truetype/mine/Mine.ttf": "of the package", "/usr/share/same.txt": "same", f"{lib}/libapp.so.1": "new"}
        self.scripted("exit 0", files)
        self.assertEqual(self.look(), ["saved /usr/share/fonts/truetype/mine/Mine.ttf"])
        shutil.rmtree(self.tmp / "two")
        with mock.patch.object(rehearse.aside, "MOST_FILES", 0):
            self.assertEqual(self.look(), [])

    def test_a_new_package_whose_script_names_its_own_file(self) -> None:
        """python3.14-minimal has /usr/bin/python3.14, and its scripts name that path. A person's own program there was taken for one that a
        script had made: written over, and not named."""
        self.machine.write("/usr/bin/tool3", "of the person")
        self.scripted("[ -x $DPKG_ROOT/usr/bin/tool3 ] || exit 0", {"/usr/bin/tool3": "of the package"})
        self.assertEqual(self.look(), ["saved /usr/bin/tool3"])

    def test_a_link_that_a_tool_of_a_package_has_made(self) -> None:
        """phpenmod makes one in /etc/php/8.3 for each module, 40 with Apache: more than can be put aside, so every such computer
        was refused. Nobody's work is in a link to a file of a package. One to somebody's own file is named, and so is a link
        that became something else."""
        links = {"20-app.conf": "/etc/app.conf", "21-app.conf": "../app.conf", "mine": "../mine.conf", "other": "../app.conf"}
        self.machine.write("/etc/app.conf", "of the package")
        self.machine.write("/var/lib/ucf/hashfile", f"{'0' * 32}  /etc/app.conf\n")
        (self.machine.root / "etc/app.d").mkdir()
        for name, target in links.items():
            (self.machine.root / "etc/app.d" / name).symlink_to(target)
        self.scripted("cd $DPKG_ROOT/etc/app.d; rm *; echo new > other")
        with mock.patch.object(rehearse.aside, "MOST_FILES", 2):
            self.assertEqual(self.look(), ["saved /etc/app.d/mine", "saved /etc/app.d/other"])

    def a_server(self, name: str) -> None:
        """A database server with one database of a person. Its script makes the folder, as the ones of Ubuntu do."""
        for path in ("ibdata1", "debian-10.11.flag", "hocsinh/lop.ibd", "performance_schema/accounts_145.sdi"):
            self.machine.write(f"/var/lib/mysql/{path}", "old")
        self.machine.write("/etc/mysql/debian.cnf", "old")
        self.machine.installed(name, "8.0")
        self.machine.write(f"/var/lib/dpkg/info/{name}.list", "/.\n")

    def test_a_database_server_that_writes_its_data_anew(self) -> None:
        """MySQL 8.4 writes nearly every file of its folder anew, and MariaDB 11.8 renames one: no computer with a server could go up."""
        real = rehearse.changes.owners
        for server in ("mysql-server-8.0", "mariadb-server"):
            with self.subTest(server=server), mock.patch.object(
                    rehearse.changes, "owners", lambda lower, copy, came, name=server: real(lower, copy, [*came, name] if came else came)):
                self.a_server(server)
                here = "$DPKG_ROOT/var/lib/mysql"
                self.scripted(f"echo new > {here}/ibdata1; rm {here}/debian-10.11.flag; mv {here}/performance_schema/accounts_145.sdi "
                              f"{here}/performance_schema/accounts_480.sdi; echo new > $DPKG_ROOT/etc/mysql/debian.cnf")
                for most in (0, rehearse.aside.MOST_FILES):
                    with mock.patch.object(rehearse.aside, "MOST_FILES", most):
                        self.assertEqual(self.look(), [])
                    shutil.rmtree(self.tmp / "two")
                self.scripted(f"rm -r {here}/hocsinh")
                name = "MariaDB" if server == "mariadb-server" else "MySQL"
                self.assertEqual(self.look(), [f"data {name}"])
                shutil.rmtree(self.tmp / "two")

    def test_the_data_of_mariadb_in_a_folder_of_the_person(self) -> None:
        """The package of 11.8 writes a file of settings that is read last and says /var/lib/mysql: the server ran with the old copy there."""
        self.machine.write("/etc/mysql/my.cnf", "[client-server]\n!includedir /etc/mysql/mariadb.conf.d/\n")
        own = self.machine.write("/etc/mysql/mariadb.conf.d/50-server.cnf", "")
        real = rehearse._system
        for text, server, said in (("[mysqld]\n#datadir = /srv/sql\n", "mariadb-server", []), ("[mariadb]\ndatadir=/var/lib/mysql/\n", "mariadb-server", []),
                                   ("[mysqldump]\ndatadir=/srv/sql\n", "mariadb-server", []), ("[mysqld]\ndatadir = /srv/sql  # new\n", "app", []),
                                   ("[mysqld]\ndatadir = /srv/sql  # new\n", "mariadb-server", ["data MariaDB"]),
                                   ("[mariadbd-10.11]\ndatadir='/srv/sql'\n", "mariadb-server", ["data MariaDB"])):
            own.write_text(text, encoding="utf-8")
            self.scripted("exit 0")
            with self.subTest(text=text, server=server), mock.patch.object(
                    rehearse, "_system", lambda copy, people, came, name=server: real(copy, people, [*came, name])):
                self.assertEqual(self.look(), said)
            shutil.rmtree(self.tmp / "two")

    def test_nobody_moves_the_files_of_a_program(self) -> None:
        """Whoever did as the page said, and moved files out of /var/lib/mysql, would have broken the databases."""
        for path in ("/var/lib/grafana/grafana.db", "/srv/sql/ibdata1", "/srv/family/photos.txt"):
            self.machine.write(path, "old")
        self.scripted("for f in var/lib/grafana/grafana.db srv/sql/ibdata1 srv/family/photos.txt; do echo new > $DPKG_ROOT/$f; done")
        services = {(self.machine.root / "srv/sql/ibdata1").stat().st_uid: "mysql"}
        real = rehearse._program
        with mock.patch.object(rehearse, "_services", lambda _root: services), \
                mock.patch.object(rehearse, "_program", lambda root, path: "" if "family" in str(path) else real(root, path)):
            found = self.look()
        self.assertEqual(found, ["data MySQL", "data grafana", "rewritten /srv/family/photos.txt"])
        for lang, wrong, right in (("vi", "sang thư mục khác", "đừng chuyển hay xóa"), ("en", "to another folder", "Do not move or delete")):
            sentence, below = texts.found(lang, "data", [rehearse.Finding.read(line) for line in found[:2]], window=True)
            self.assertIn("MySQL, grafana", sentence)
            self.assertIn(right, sentence)
            self.assertNotIn(wrong, sentence)
            self.assertEqual(below, [])

    def test_the_accounts_of_services(self) -> None:
        self.machine.write("/etc/passwd", "root:x:0:0::/root:/bin/bash\nmysql:x:111:115::/nonexistent:/bin/false\nlan:x:1000:1000::/home/lan:/bin/bash\n")
        self.assertEqual(rehearse._services(self.machine.root), {111: "mysql"})

    def test_many_small_files_of_a_script(self) -> None:
        """Mono's script writes 230 certificates anew that no package owns. They are put aside like one, and do not stop."""
        for number in range(230):
            self.machine.write(f"/etc/mono/certstore/{number:03}.cer", "old")
        self.scripted("for f in $DPKG_ROOT/etc/mono/certstore/*; do echo new > $f; done")
        found = self.look()
        self.assertEqual(found, [f"saved /etc/mono/certstore/{number:03}.cer" for number in range(230)])
        for lang, last in (("vi", "và 210 file khác"), ("en", "and 210 more")):
            words = texts.found(lang, "saved", [rehearse.Finding.read(line) for line in found])[1]
            self.assertEqual((len(words), words[0], words[-1]), (21, "/etc/mono/certstore/000.cer", last))

    def test_what_emacs_has_compiled(self) -> None:
        compiled = "/usr/share/emacs/site-lisp/debian-startup.elc"
        self.machine.write(compiled, "old")
        self.scripted("for f in $DPKG_ROOT/usr/share/emacs/site-lisp/*.elc; do echo new > $f; done")
        self.assertEqual(self.look(), [])

    def test_what_the_installer_wrote_for_the_login(self) -> None:
        """Whoever chose to log in without a password got this file from the installer. Nobody has changed anything in it."""
        login = "/etc/lightdm/lightdm.conf"
        self.scripted(f": > $DPKG_ROOT{login}.dpkg-dist")
        self.machine.write(login, "[Seat:*]\nautologin-guest=false\nautologin-user=lan\nautologin-user-timeout=0\n")
        self.assertEqual(self.look(), [])
        shutil.rmtree(self.tmp / "two")
        self.machine.write(login, "[Seat:*]\nautologin-user=lan\ngreeter-setup-script=/root/x\n")
        self.assertEqual(self.look(), [f"kept {login}"])

    def test_the_list_of_printers(self) -> None:
        """cups-bsd takes the link to cups' list away with each of its versions, and cups-daemon makes it only while cups runs. A
        list that somebody wrote is another thing."""
        self.scripted("rm $DPKG_ROOT/etc/printcap")
        (self.machine.root / "etc/printcap").symlink_to("/run/cups/printcap")
        self.assertEqual(self.look(), [])
        shutil.rmtree(self.tmp / "two")
        (self.machine.root / "etc/printcap").unlink()
        self.machine.write("/etc/printcap", "office|laser:\n")
        self.assertEqual(self.look(), ["saved /etc/printcap"])

    def test_the_tile_of_the_calendar(self) -> None:
        """The Start menu of Xfce shows it to everybody. Once that menu knows the new calendar, nobody loses anything."""
        person = rehearse.Person(LAN, "lan", Path("/home/lan"), "/home/lan")
        before = {"settings": {}, "there": {"app org.gnome.Calendar.desktop": True, "app a.desktop": True}}
        after = {"settings": {}, "there": {}}
        lost = ["lost-app lan a.desktop", "lost-app lan org.gnome.Calendar.desktop"]
        self.assertEqual(list(map(str, rehearse._compared(person, before, after, self.tmp))), lost)
        plugin = self.tmp / "usr/lib/x86_64-linux-gnu/xfce4/panel/plugins/libcaramos-launcher.so"
        plugin.parent.mkdir(parents=True)
        plugin.write_bytes(b"\0org.gnome.Calendar.desktop,\0")
        self.assertEqual(list(map(str, rehearse._compared(person, before, after, self.tmp))), lost)
        plugin.write_bytes(b"\0org.gnome.Calendar.desktop|org.x.clockenstein.Calendar.desktop,\0")
        self.assertEqual(list(map(str, rehearse._compared(person, before, after, self.tmp))), lost[:1])

    def test_a_file_that_goes_meanwhile(self) -> None:
        """From the computer itself, while the rehearsal looks at the copy."""
        self.assertTrue(rehearse._as_it_came(self.tmp, Path("/etc/gone"), {"/etc/gone": "0"}))

    def test_files_that_packages_see_to(self) -> None:
        """Seen on a fresh CaramOS 1.7: two files that go on every computer, and settings that nobody had changed."""
        text = "as it came"
        came = ("/etc/samba/smb.conf", "/etc/profile", "/usr/lib/cups/backend/lpd")
        for path in (*came, "/etc/ssh/sshd_config", "/etc/timezone", "/usr/share/applications/mint-meta-codecs.desktop"):
            self.machine.write(path, text)
        total = hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()
        self.machine.write("/var/lib/ucf/hashfile", f"{total}  /etc/samba/smb.conf\n{'0' * 32}  /etc/ssh/sshd_config\n")
        names = " ".join(f"$DPKG_ROOT{path}" for path in (*came, "/etc/ssh/sshd_config"))
        self.scripted(f"for f in {names}; do echo new > $f; done; "
                      "rm $DPKG_ROOT/etc/timezone $DPKG_ROOT/usr/share/applications/mint-meta-codecs.desktop")
        self.assertEqual(self.look(), ["saved /etc/ssh/sshd_config"])
        shutil.rmtree(self.tmp / "two")
        self.scripted("rm $DPKG_ROOT/usr/lib/cups/backend/lpd $DPKG_ROOT/etc/samba/smb.conf")
        self.assertEqual(self.look(), ["saved /etc/samba/smb.conf"])

    def test_the_scripts_of_the_console(self) -> None:
        """setupcon makes them, in an update another way than at the installation: every computer that had an update of
        console-setup was refused over one. A line that somebody has put there is seen."""
        path, head = "/etc/console-setup/cached_setup_keyboard.sh", "#!/bin/sh\n\nif [ -f /run/console-setup/keymap_loaded ]; then\n    exit 0\nfi\n"
        load = "loadkeys '/etc/console-setup/cached_UTF-8_del.kmap.gz' > '/dev/null' \n"
        self.machine.write(path, head + "".join(f"kbd_mode '-u' < '/dev/tty{number}' \n" for number in range(1, 7)) + load)
        self.machine.write("/etc/new", f"{head}kbd_mode '-u' \n{load}")
        self.scripted(f"cp $DPKG_ROOT/etc/new $DPKG_ROOT{path}")
        self.assertEqual(self.look(), [])
        for mine in ("setleds +num\n", "loadkeys '/home/lan/mine.kmap' > '/dev/null' \n", "kbd_mode '-u'; setleds +num\n"):
            with self.subTest(mine=mine):
                shutil.rmtree(self.tmp / "two")
                self.machine.write(path, f"{head}kbd_mode '-u' \n{load}{mine}")
                self.assertEqual(self.look(), [f"saved {path}"])

    def test_what_scripts_write_with_the_same_values(self) -> None:
        """The settings of the keyboard get their quotes, and those of the language go to another file with a link at the old
        place."""
        keyboard, language = "/etc/default/keyboard", "/etc/default/locale"
        self.machine.write(keyboard, "# mine\nXKBMODEL=pc105\nXKBLAYOUT=us\n")
        self.machine.write(language, "LANG=vi_VN\nLC_TIME=vi_VN.UTF-8\n")
        script = (f"printf 'XKBLAYOUT=\"us\"\\nXKBMODEL=\"pc105\"\\nBACKSPACE=\"guess\"\\n' > $DPKG_ROOT{keyboard}; "
                  f"printf 'LANG=vi_VN.UTF-8\\nLC_TIME=vi_VN.UTF-8\\n' > $DPKG_ROOT/etc/locale.conf; ln -sf ../locale.conf $DPKG_ROOT{language}")
        self.scripted(script)
        self.assertEqual(self.look(), [])
        # The programs of the system write the file of the language (changes.WRITTEN_BY_PROGRAMS): another language stops the upgrade.
        for path, mine, code in ((keyboard, "XKBLAYOUT=vn\n", "saved"), (keyboard, "XKBLAYOUT=us\nsetleds +num\n", "saved"),
                                 (language, "LANG=en_US.UTF-8\n", "setting")):
            with self.subTest(path=path, mine=mine):
                shutil.rmtree(self.tmp / "two")
                before = self.machine.root.joinpath(path[1:]).read_text(encoding="utf-8")
                self.machine.write(path, mine)
                self.assertIn(f"{code} {path}", self.look())
                self.machine.write(path, before)

    def test_the_same_content(self) -> None:
        """Written once more, or with other rights: nobody has lost a word of it."""
        self.scripted("cp $DPKG_ROOT/etc/mine.conf $DPKG_ROOT/etc/x; mv $DPKG_ROOT/etc/x $DPKG_ROOT/etc/mine.conf; chmod 600 $DPKG_ROOT/etc/mine.conf")
        self.assertEqual(self.look(), [])

    def test_what_is_made_anew(self) -> None:
        for path in ("/etc/console-setup/cached_ISO-8859-1.acm.gz", "/etc/console-setup/ISO-8859-1.acm", "/etc/ca-certificates.conf.dpkg-old",
                     "/etc/modules", "/root/.cache/fontconfig/x", "/usr/share/fonts/X11/misc/fonts.alias"):
            self.assertTrue(rehearse.MADE_ANEW.fullmatch(path), path)
        for path in ("/etc/console-setup/mine.sh", "/etc/console-setup/cached_setup_keyboard.sh", "/root/.ssh/config", "/etc/modules-load.d/mine.conf",
                     "/usr/share/fonts/mine/fonts.alias"):
            self.assertFalse(rehearse.MADE_ANEW.fullmatch(path), path)

    def test_a_home(self) -> None:
        self.scripted("rm $DPKG_ROOT/home/lan/Documents/thesis.odt")
        self.assertEqual(self.look(), ["place lan /home/lan/Documents/thesis.odt"])

    def test_accounts(self) -> None:
        settings = {"/a": "1", "/b": "2"}
        self.accounts = [{"settings": settings, "there": {"app firefox.desktop": True, "app old.desktop": False}},
                         {"settings": settings, "there": {"app firefox.desktop": False, "app old.desktop": False}}]
        self.assertEqual(self.look(), ["lost-app lan firefox.desktop"])
        shutil.rmtree(self.tmp / "two")
        self.accounts = [self.accounts[0], {"settings": {"/a": "1"}, "there": {"app firefox.desktop": True}}]
        self.assertEqual(self.look(), ["account lan 1 settings are not what they were"])
        shutil.rmtree(self.tmp / "two")
        self.accounts = [self.accounts[0], {"why": "dconf: the database is damaged"}]
        self.assertEqual(self.look(), ["account lan dconf: the database is damaged"])

    def test_a_closed_home(self) -> None:
        self.machine.write("/home/lan/Access-Your-Private-Data.desktop", "x")
        (self.machine.root / "home/lan/.ecryptfs").symlink_to("/home/.ecryptfs/lan/.ecryptfs")
        self.assertEqual(self.look(), ["closed lan"])

    def test_a_home_on_a_drive_that_the_copy_does_not_have(self) -> None:
        """Nothing about it is encrypted."""
        self.enterContext(mock.patch.object(FolderCopy, "out_of_reach", (Path("/home/lan"),)))
        self.assertEqual(self.look(), ["away lan"])

    def test_a_session_that_goes(self) -> None:
        self.machine.write("/usr/share/xsessions/gnome.desktop", "x")
        self.machine.write("/var/lib/AccountsService/users/lan", "[User]\nSession=gnome\n")
        self.scripted("rm $DPKG_ROOT/usr/share/xsessions/gnome.desktop")
        self.assertIn("lost-session lan gnome", self.look())


class SessionTests(unittest.TestCase):
    def test_what_is_no_file_of_settings(self) -> None:
        """An account can put anything into its home, and root reads it on the computer itself."""
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-session-")))
        (root / "home/lan").mkdir(parents=True)
        copy, person = mock.Mock(real=root, root=root), rehearse.Person(LAN, "lan", Path("/home/lan"), "/home/lan")
        os.mkfifo(root / "home/lan/.dmrc")
        self.assertEqual(rehearse._session(copy, person), [])
        (root / "home/lan/.dmrc").unlink()
        (root / "home/lan/.dmrc").symlink_to("/dev/zero")
        self.assertEqual(rehearse._session(copy, person), [])


class ProcessTests(unittest.TestCase):
    """What becomes of the two processes in the copy that look: one that dies or hangs has not said that all is well."""

    def setUp(self) -> None:
        self.person = rehearse.Person(LAN, "lan", Path("/home/lan"), "/home/lan")

    def copy(self, script: str) -> mock.Mock:
        return mock.Mock(command=lambda *_: ["sh", "-c", script], environment=dict(os.environ), inside=Path("/"))

    def test_the_checks_die(self) -> None:
        self.assertEqual(rehearse._finished(self.copy("exit 3"), {}), ["dpkg the checks ended with 3"])

    def test_the_checks_hang(self) -> None:
        with mock.patch.object(rehearse, "FINISH_SECONDS", 0.2):
            self.assertEqual(rehearse._finished(self.copy("exec sleep 5"), {}), ["dpkg the checks took longer than 0.2 seconds"])

    def test_the_reader_of_an_account_dies(self) -> None:
        said = rehearse._account(self.copy("echo no >&2; exit 3"), self.person, "cinnamon")
        self.assertEqual([*map(str, rehearse._compared(self.person, said, said, Path("/")))], ["account lan no"])

    def test_the_reader_of_an_account_hangs(self) -> None:
        with mock.patch.object(rehearse, "LOGIN_SECONDS", 0.2):
            said = rehearse._account(self.copy("exec sleep 5"), self.person, "cinnamon")
        self.assertEqual([*map(str, rehearse._compared(self.person, said, said, Path("/")))], ["account lan it took longer than 0.2 seconds"])

    def test_a_home_is_not_as_it_was(self) -> None:
        locked = mock.Mock(user="lan", code=rehearse.HOMES[0])
        with mock.patch.object(rehearse.finish, "look", return_value=[]), mock.patch.object(rehearse.homes, "look", return_value=[locked]):
            found = rehearse.checked(Path("/nowhere"), {"before": rehearse.finish.Before("cinnamon").words()})
        self.assertEqual(found, [f"account lan {rehearse.HOMES[0]}"])


STAND_IN = """\
import json, os, sys, time
spec = json.loads(sys.stdin.readline())
print(json.dumps({"done": 1}), flush=True)
open(os.path.join(spec["folder"], "upper"), "w").write("much")
for done in (30, 60):
    print(json.dumps({"done": done, "packages": [done, 2, 90]} if done == 30 else {"done": done}), flush=True)
    time.sleep(0.05)
print(json.dumps({"found": json.loads(os.environ.get("FOUND", "[]"))}), flush=True)
"""


class RunTests(unittest.TestCase):
    """Around the copy: a stand-in says what was found in it."""

    def setUp(self) -> None:
        killing.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-run-")))
        self.machine = Caramos17(self.tmp / "one")
        self.view = self.machine.view()
        self.view.work.mkdir(parents=True)
        self.enterContext(mock.patch.object(rehearse, "command", lambda: [sys.executable, "-c", STAND_IN]))
        self.enterContext(mock.patch.object(rehearse, "UNTRIED", ()))
        self.before = self.snapshot()

    def snapshot(self) -> dict:
        return {name: entry for name, entry in self.machine.snapshot("var/cache").items()
                if not name.startswith("var/cache/caramos-upgrade")}

    def run_it(self, found: list[str], say: Callable[..., None] = lambda *_, **__: None) -> rehearse.Result:
        task = rehearse.Task(["a"], [], rehearse.finish.Before("cinnamon"))
        with mock.patch.dict(trial.ENVIRONMENT, {"FOUND": json.dumps(found)}):
            try:
                return rehearse.run(self.view, task, say=say)
            finally:
                self.assertEqual(self.snapshot(), self.before, "the computer itself")

    @property
    def folder(self) -> Path:
        return self.machine.root / rehearse.FOLDER

    def test_a_file_with_two_names(self) -> None:
        (self.tmp / "upper").mkdir()
        (self.tmp / "upper/one").write_bytes(b"x" * 8192)
        os.link(self.tmp / "upper/one", self.tmp / "upper/two")
        copy = mock.Mock(layers=[mock.Mock(upper=self.tmp / "upper")])
        lstat = Path.lstat

        def sixteen_blocks(path: Path) -> mock.Mock:
            """The real ones change some time after the writing, so two looks at the same file may differ."""
            found = lstat(path)
            return mock.Mock(st_dev=found.st_dev, st_ino=found.st_ino, st_blocks=16)

        with mock.patch.object(Path, "lstat", sixteen_blocks):
            self.assertEqual(rehearse._written(copy), 8192)

    def test_what_comes_back(self) -> None:
        said = []
        result = self.run_it(["kept /etc/a", "measure upgrade 12", "measure written 34"], lambda *how, **more: said.append((*how, more)))
        self.assertEqual((result.lines, result.stops), (["kept /etc/a"], []))
        self.assertEqual(result.numbers, {"upgrade": 12, "written": 34})
        self.assertEqual([done for done, *_ in said], [1, 30, 60])
        self.assertEqual([more.get("packages") for *_, more in said if more], [[30, 2, 90]] * 2)
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.run_it(["package vlc"]).stops, ["package vlc"])

    def test_an_edition_that_nobody_has_tried(self) -> None:
        """All is well there, and still nothing is ready."""
        with mock.patch.object(rehearse, "UNTRIED", ("cinnamon",)):
            result = self.run_it(["kept /etc/a"])
        self.assertEqual((result.lines, result.stops), (["kept /etc/a", "untried Cinnamon"], ["untried Cinnamon"]))

    def test_it_ends_without_a_word(self) -> None:
        with mock.patch.object(rehearse, "command", lambda: [sys.executable, "-c", "raise SystemExit('unshare: no')"]):
            self.assertEqual(self.run_it([]).lines, ["copy unshare: no"])
        self.assertFalse(self.folder.exists())

    def test_nearly_full(self) -> None:
        with mock.patch.object(rehearse.convert_rehearse, "_free", return_value=1):
            self.assertEqual(self.run_it([]).lines, ["room"])

    def test_silence(self) -> None:
        with mock.patch.object(rehearse, "command", lambda: ["sleep", "60"]), mock.patch.object(rehearse.convert_rehearse, "SILENT_SECONDS", 0):
            [line] = self.run_it([]).lines
        self.assertRegex(line, "^apt nothing has happened")

    def test_the_person_stops_it(self) -> None:
        def stop(*_: object) -> None:
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.run_it([], stop)
        self.assertFalse(self.folder.exists())

    def test_no_place(self) -> None:
        with mock.patch.object(trial, "make_folder", side_effect=OSError(errno.EROFS, "read-only")):
            self.assertRegex(self.run_it([]).lines[0], "^copy .*read-only")

    def test_cuts(self) -> None:
        """The power goes at every point: nothing but the folder of the view has changed, and the next one works."""
        number = 0
        while True:
            number += 1
            with mock.patch.dict(trial.ENVIRONMENT, {"FOUND": "[]"}):
                task = rehearse.Task(["a"], [], rehearse.finish.Before("cinnamon"))
                if not killing.killed(f"rehearsal:{number}", lambda: rehearse.run(self.view, task, say=lambda *_, **__: None)):
                    break
            self.assertEqual(self.snapshot(), self.before)
            self.assertEqual(self.run_it(["kept x"]).lines, ["kept x"])
            self.assertFalse(self.folder.exists())
        self.assertGreater(number, 4)


class SuperviseTests(unittest.TestCase):
    def test_what_keeps_it_from_a_verdict(self) -> None:
        killing.quiet(self.addCleanup)
        for error, line in ((trial.TrialError("no overlay"), "copy no overlay"), (OSError(errno.ENOSPC, "full"), "room"),
                            (RuntimeError("x"), "copy RuntimeError: x")):
            with (self.subTest(line=line), mock.patch.object(rehearse.convert_rehearse, "people", return_value=[]),
                  mock.patch.object(trial, "build", side_effect=error), self.assertLogs("caramos_upgrade") as _):
                rehearse.log.info("begin")
                self.assertEqual(rehearse.supervise({"folder": "/x"}, lambda **_: None), [line])


class StageTests(unittest.TestCase):
    """Look, download and rehearse, one after the other."""

    def setUp(self) -> None:
        killing.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-stages-")))
        self.enterContext(mock.patch.object(rehearse, "UNTRIED", ()))
        self.machine = Caramos17(self.tmp / "one")
        self.view = self.machine.view()
        for name, value in (("_file_system", (1, 10**12)), ("metered", False), ("_battery", None)):
            self.enterContext(mock.patch.object(stages.checks.convert_checks, name, return_value=value))
        self.results = [rehearse.Result(["kept /etc/a"], {"upgrade": 60})]
        self.tasks: list[rehearse.Task] = []
        self.meanwhile: Callable[[], object] = lambda: None
        self.enterContext(mock.patch.object(rehearse, "run", self.rehearse))
        self.before = self.snapshot()

    def snapshot(self) -> dict:
        return {name: entry for name, entry in self.machine.snapshot("var/cache").items()
                if not name.startswith("var/cache/caramos-upgrade")}

    def rehearse(self, view: object, task: rehearse.Task, *, say: Callable[[int, int], None]) -> rehearse.Result:
        say(1, 100)
        self.tasks.append(task)
        self.assertEqual(self.view.not_here(self.view.files(task.names)), [])
        self.meanwhile()
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]

    def go(self, **how: object) -> stages.Report:
        return stages.run(self.view, "cinnamon", **how)

    def test_everything(self) -> None:
        said = []
        report = self.go(say=lambda *how: said.append(how))
        self.assertEqual((report.stage, report.end, report.lines, report.failed), ("rehearse", [], ["kept /etc/a"], []))
        self.assertEqual(list(dict.fromkeys(stage for stage, _, _ in said)), ["look", "fetch", "rehearse"])
        self.assertIn("caramos-desktop-cinnamon", self.tasks[0].names)
        self.assertIn("caramos-ota", self.tasks[0].before.packages)
        self.assertEqual(self.tasks[0].before.typing, ["7.2", "fcitx5 (>= 5.1.19)"])
        order = stages.rehearsed(self.view)
        self.assertEqual(order.names, self.tasks[0].names)
        self.assertEqual(self.snapshot(), self.before, "the computer itself")
        # With another package on it, it is no longer the computer that was rehearsed.
        self.machine.installed("vlc")
        self.assertIsNone(stages.rehearsed(self.view))

    def test_what_makes_an_order_worthless(self) -> None:
        """apt would take another version, or a file of the download is gone or damaged."""
        self.go()
        for name in ("preferences.d/mine", "preferences", "apt.conf.d/99mine"):
            with self.subTest(name=name):
                path = self.machine.write(f"/etc/apt/{name}", "")
                self.assertIsNone(stages.rehearsed(self.view))
                path.unlink()
                self.assertIsNotNone(stages.rehearsed(self.view))
        file = next(self.view.archives.glob("*.deb"))
        data = file.read_bytes()
        for damaged in (b"\0" * len(data), None):
            file.write_bytes(damaged) if damaged else file.unlink()
            self.assertIsNone(stages.rehearsed(self.view))
        file.write_bytes(data)
        self.assertIsNotNone(stages.rehearsed(self.view))

    def test_a_look_leaves_the_order(self) -> None:
        """The last report still says that all is well. Only when the computer is another one the order goes."""
        self.go()
        self.go(until="look")
        self.assertIsNotNone(stages.rehearsed(self.view))
        self.machine.installed("vlc")
        self.go(until="look")
        self.assertFalse((self.view.work / stages.ORDER).exists())
        self.go()
        self.go(until="fetch")
        self.assertFalse((self.view.work / stages.ORDER).exists())

    def test_as_far_as_asked(self) -> None:
        report = self.go(until="look")
        self.assertEqual((report.stage, self.tasks, stages.has_download(self.view)), ("look", [], False))
        report = self.go(until="fetch")
        self.assertEqual((report.stage, self.tasks, stages.has_download(self.view)), ("fetch", [], True))
        self.assertIsNone(stages.rehearsed(self.view))

    def test_a_problem_stops_before_the_download(self) -> None:
        self.machine.installed("fcitx5", status="hold ok installed")
        report = self.go()
        self.assertEqual((report.stage, report.looked_well, stages.has_download(self.view)), ("look", False, False))

    def test_metered(self) -> None:
        with mock.patch.object(stages.checks.convert_checks, "metered", return_value=True):
            report = self.go()
            self.assertEqual((report.end[0], stages.has_download(self.view)), ("fetch-metered", False))
            report = self.go(metered=True)
        self.assertEqual((report.end, report.problems, report.lines), ([], [], ["kept /etc/a"]))

    def test_the_rehearsal_stops_it(self) -> None:
        self.results = [rehearse.Result(["package vlc"])]
        self.assertEqual(self.go().failed, ["package vlc"])
        self.assertIsNone(stages.rehearsed(self.view))

    def test_an_order_of_an_earlier_time_goes(self) -> None:
        self.go()
        self.results = [rehearse.Result(["room"])]
        self.go()
        self.assertIsNone(stages.rehearsed(self.view))

    def test_the_computer_changes_meanwhile(self) -> None:
        self.results = [rehearse.Result(["package vlc"]), rehearse.Result()]
        self.meanwhile = lambda: self.machine.installed("other") if len(self.tasks) == 1 else None
        self.assertEqual((self.go().lines, len(self.tasks)), ([], 2))
        self.tasks.clear()
        self.meanwhile = lambda: self.machine.installed("other", str(len(self.tasks)))
        self.assertEqual((self.go().lines, len(self.tasks)), (["changed"], stages.ROUNDS))
        self.assertIsNone(stages.rehearsed(self.view))

    def test_beginning_anew_is_told(self) -> None:
        """The computer's own update came during the trial run, and another one of twenty minutes began without a word."""
        said = []
        self.meanwhile = lambda: self.machine.installed("other") if len(self.tasks) == 1 else None
        self.go(say=lambda stage, *_, **more: said.append((stage, more.get("again", False))))
        self.assertEqual(list(dict.fromkeys(said)), [(stage, again) for again in (False, True) for stage in ("look", "fetch", "rehearse")])

    def test_a_change_is_noticed_at_once(self) -> None:
        """Before the rehearsal begins, and in the middle of it: it takes a quarter of an hour."""
        fetch = stages.fetch.run

        def changing(*args: object, **how: object) -> object:
            self.machine.installed("other", str(time.monotonic_ns()))
            return fetch(*args, **how)

        with mock.patch.object(stages.fetch, "run", changing):
            self.assertEqual((self.go().lines, self.tasks), (["changed"], []))
        reached = []

        def long(_: object, task: rehearse.Task, *, say: Callable[[int, int], None]) -> rehearse.Result:
            self.machine.installed("other", str(time.monotonic_ns()))
            say(50, 100)
            reached.append(task)
            return rehearse.Result()

        with mock.patch.object(rehearse, "run", long):
            self.assertEqual((self.go().lines, reached), (["changed"], []))

    def test_a_source_is_renewed_meanwhile(self) -> None:
        ends = [stages.fetch.End("fetch-renewed", "404"), stages.fetch.End()]
        fetch = stages.fetch.run
        with mock.patch.object(stages.fetch, "run", lambda *args, **how: ends.pop(0) if len(ends) > 1 else fetch(*args, **how)):
            self.assertEqual(self.go().end, [])

    def test_an_earlier_copy_still_stands(self) -> None:
        with mock.patch.object(rehearse, "clean", return_value=False):
            self.assertEqual(self.go().failed, ["copy an earlier one still stands"])

    def test_reports(self) -> None:
        self.assertIsNone(stages.last_report(self.view))
        report = self.go()
        stages.keep_report(self.view, report)
        self.assertEqual(stages.last_report(self.view), report)
        (self.view.work / stages.REPORT).write_text("{", encoding="utf-8")
        self.assertIsNone(stages.last_report(self.view))

    def test_cuts(self) -> None:
        """At the two files too the old one is there or the new one, whole."""
        def both() -> None:
            stages.keep_report(self.view, self.go())

        for point in ("order", "order:2", "report", "report:2"):
            with self.subTest(point=point):
                self.assertTrue(killing.killed(point, both))
                self.assertEqual(self.snapshot(), self.before)
                self.assertIsNone(stages.last_report(self.view))
        self.assertIsNotNone(stages.rehearsed(self.view))
        both()
        self.assertIsNotNone(stages.last_report(self.view))
        self.assertLessEqual({"order", "report"}, set(cuts.POINTS))


class CodeTests(unittest.TestCase):
    def test_every_code_has_its_sentence(self) -> None:
        plain = {code for code in (*rehearse.STOPS, *rehearse.NOTES) if not code.startswith("lost-") and code not in ("closed", "away")}
        self.assertEqual(plain, set(texts.FOUND["vi"]))
        self.assertEqual(set(rehearse.LOST), set(texts.LOSSES["vi"]))
        self.assertEqual(set(stages.fetch.ENDS), set(texts.ENDS["vi"]))
        self.assertFalse(set(rehearse.STOPS) & set(rehearse.NOTES))


if __name__ == "__main__":
    unittest.main()
