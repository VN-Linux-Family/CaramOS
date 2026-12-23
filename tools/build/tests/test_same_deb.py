"""same_deb: are two builds of a package the same (docs/code-organisation, plan A1).

Every package here is a real .deb, built by dpkg-deb from a small tree.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import same_deb

from .support import require_tools

FILES = {"usr/bin/hello": "#!/bin/sh\necho hello\n", "usr/share/hello/words": "one\n", "etc/hello.conf": "a=1\n"}
SCRIPTS = {"conffiles": "/etc/hello.conf\n", "postinst": "#!/bin/sh\nexit 0\n", "triggers": "interest hello\n"}


class SameDebTests(unittest.TestCase):
    def setUp(self) -> None:
        require_tools("dpkg-deb")
        self.where = Path(tempfile.mkdtemp(prefix="same-deb-"))
        self.addCleanup(shutil.rmtree, self.where)
        self.count = 0

    def deb(self, files=FILES, control=SCRIPTS, *, package="hello", fields="", modes=None, links=None,
            root_owned=True) -> Path:
        """Build a package. `files` and `control` are name -> text, `modes` path -> mode, `links` path -> target."""
        self.count += 1
        tree = self.where / f"tree{self.count}"
        meta = {
            "control": f"Package: {package}\nVersion: 1.0\nArchitecture: all\n"
            "Maintainer: Vietnam Linux Family <developer@vietnamlinuxfamily.net>\n"
            f"{fields}Description: a test\n of two lines\n",
            **control,
        }
        for name, text in {**files, **{f"DEBIAN/{name}": text for name, text in meta.items()}}.items():
            path = tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            path.chmod(0o755 if text.startswith("#!") else 0o644)
        for name, target in (links or {}).items():
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            (tree / name).symlink_to(target)
        for path in tree.rglob("*"):
            if path.is_dir():
                path.chmod(0o755)
        tree.chmod(0o755)
        for name, mode in (modes or {}).items():
            (tree / name).chmod(mode)
        deb = self.where / f"{package}-{self.count}.deb"
        owner = ["--root-owner-group"] if root_owned else []
        subprocess.run(["dpkg-deb", *owner, "-b", str(tree), str(deb)], check=True, capture_output=True)
        return deb

    def only(self, lines: list[str], *words: str) -> None:
        self.assertEqual(len(lines), 1, lines)
        for word in words:
            self.assertIn(word, lines[0])

    def run_main(self, *args) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                status = same_deb.main([str(arg) for arg in args])
            except SystemExit as stop:
                status = stop.code
        return status, out.getvalue(), err.getvalue()

    # One package against one package

    def test_two_builds_of_one_tree_are_the_same(self) -> None:
        links = {"usr/bin/hi": "hello"}
        self.assertEqual(same_deb.compare([self.deb(links=links)], [self.deb(links=links)]), [])

    def test_one_byte_differs(self) -> None:
        new = self.deb({**FILES, "usr/share/hello/words": "onf\n"})
        self.only(same_deb.compare([self.deb()], [new]), "usr/share/hello/words", "content")

    def test_mode_differs(self) -> None:
        new = self.deb(modes={"usr/bin/hello": 0o644})
        self.only(same_deb.compare([self.deb()], [new]), "usr/bin/hello", "mode", "0755", "0644")

    def test_mode_of_a_folder_differs(self) -> None:
        new = self.deb(modes={"usr/share/hello": 0o775})
        self.only(same_deb.compare([self.deb()], [new]), "usr/share/hello:", "mode")

    @unittest.skipIf(os.getuid() == 0, "root's own files are root's either way")
    def test_owner_differs(self) -> None:
        lines = same_deb.compare([self.deb()], [self.deb(root_owned=False)])
        self.assertTrue(lines)
        self.assertTrue(all("owner" in line for line in lines), lines)

    def test_link_target_differs(self) -> None:
        old, new = self.deb(links={"usr/bin/hi": "hello"}), self.deb(links={"usr/bin/hi": "/usr/bin/hello"})
        self.only(same_deb.compare([old], [new]), "usr/bin/hi", "link target")

    def test_a_link_in_place_of_a_file(self) -> None:
        files = {name: text for name, text in FILES.items() if name != "usr/share/hello/words"}
        new = self.deb(files, links={"usr/share/hello/words": "/etc/hello.conf"})
        self.only(same_deb.compare([self.deb()], [new]), "usr/share/hello/words", "type")

    def test_a_lost_file_and_a_new_one(self) -> None:
        old, more = self.deb(), self.deb({**FILES, "usr/share/hello/more": "x\n"})
        self.only(same_deb.compare([old], [more]), "usr/share/hello/more", "only in the new")
        self.only(same_deb.compare([more], [old]), "usr/share/hello/more", "only in the old")

    def test_a_script_differs(self) -> None:
        new = self.deb(control={**SCRIPTS, "postinst": "#!/bin/sh\nexit 1\n"})
        self.only(same_deb.compare([self.deb()], [new]), "postinst")

    def test_a_script_is_lost(self) -> None:
        control = {name: text for name, text in SCRIPTS.items() if name != "postinst"}
        self.only(same_deb.compare([self.deb()], [self.deb(control=control)]), "postinst", "only in the old")

    def test_conffiles_and_triggers_differ(self) -> None:
        new = self.deb(control={**SCRIPTS, "triggers": "interest-noawait hello\n", "conffiles": ""})
        lines = same_deb.compare([self.deb()], [new])
        self.assertTrue(any("conffiles" in line and "/etc/hello.conf" in line for line in lines), lines)
        self.assertTrue(any("triggers" in line and "interest-noawait hello" in line for line in lines), lines)

    def test_a_control_field_differs(self) -> None:
        new = self.deb(fields="Depends: bash\n")
        self.only(same_deb.compare([self.deb()], [new]), "Depends", "bash")

    def test_the_version_differs(self) -> None:
        old, new = (self.deb(control={**SCRIPTS, "control": f"Package: hello\nVersion: {version}\nArchitecture: all\n"
                                      "Maintainer: Nobody <nobody@example.org>\nDescription: a test\n"})
                    for version in ("1.0", "1.1"))
        self.only(same_deb.compare([old], [new]), "field Version", "1.0", "1.1")

    # --allow

    def test_allow_hides_exactly_one_path(self) -> None:
        new = self.deb({**FILES, "usr/share/hello/words": "two\n", "usr/bin/hello": "#!/bin/sh\necho hallo\n"})
        for given in ("usr/share/hello/words", "/usr/share/hello/words", "./usr/share/hello/words"):
            with self.subTest(given=given):
                self.only(same_deb.compare([self.deb()], [new], frozenset({given})), "usr/bin/hello")

    def test_allow_of_a_folder_hides_nothing_below_it(self) -> None:
        new = self.deb({**FILES, "usr/share/hello/words": "two\n"})
        self.only(same_deb.compare([self.deb()], [new], frozenset({"usr/share/hello"})), "usr/share/hello/words")

    def test_an_allowed_file_must_not_come_or_go(self) -> None:
        words = frozenset({"usr/share/hello/words"})
        less = self.deb({name: text for name, text in FILES.items() if name != "usr/share/hello/words"},
                        links={"usr/share/hello/other": "words"})
        whole = self.deb(links={"usr/share/hello/other": "words"})
        self.only(same_deb.compare([whole], [less], words), "usr/share/hello/words", "only in the old")
        self.only(same_deb.compare([less], [whole], words), "usr/share/hello/words", "only in the new")

    def test_an_allowed_file_keeps_its_mode(self) -> None:
        new = self.deb({**FILES, "usr/share/hello/words": "two\n"}, modes={"usr/share/hello/words": 0o600})
        lines = same_deb.compare([self.deb()], [new], frozenset({"usr/share/hello/words"}))
        self.only(lines, "usr/share/hello/words", "mode 0644 -> 0600")
        self.assertNotIn("content", lines[0])

    @unittest.skipIf(os.getuid() == 0, "root's own files are root's either way")
    def test_an_allowed_file_keeps_its_owner(self) -> None:
        old, new = self.deb(), self.deb({**FILES, "usr/share/hello/words": "two\n"}, root_owned=False)
        lines = same_deb.compare([old], [new], frozenset({"usr/share/hello/words"}))
        self.only([line for line in lines if line.startswith("usr/share/hello/words:")], "owner")

    def test_an_allowed_file_keeps_its_type_and_a_link_its_target(self) -> None:
        words = frozenset({"usr/share/hello/words"})
        files = {name: text for name, text in FILES.items() if name != "usr/share/hello/words"}
        one, two = (self.deb(files, links={"usr/share/hello/words": target}) for target in ("one", "two"))
        self.only(same_deb.compare([self.deb()], [one], words), "usr/share/hello/words", "type file -> link")
        self.only(same_deb.compare([one], [two], words), "usr/share/hello/words", "link target")

    def test_the_checksums_and_the_size_follow_an_allowed_file(self) -> None:
        """md5sums and Installed-Size are made from the files: they say nothing that the files do not."""
        old = self.deb(control={**SCRIPTS, "md5sums": "1  usr/share/hello/words\n"}, fields="Installed-Size: 8\n")
        new = self.deb({**FILES, "usr/share/hello/words": "two\n"},
                       {**SCRIPTS, "md5sums": "2  usr/share/hello/words\n"}, fields="Installed-Size: 9\n")
        self.assertEqual(same_deb.compare([old], [new], frozenset({"usr/share/hello/words"})), [])
        # Without a changed file behind it, another size is a difference.
        same = self.deb(control={**SCRIPTS, "md5sums": "1  usr/share/hello/words\n"}, fields="Installed-Size: 9\n")
        self.only(same_deb.compare([old], [same], frozenset({"usr/share/hello/words"})), "Installed-Size")

    def test_an_allowed_path_must_exist(self) -> None:
        with self.assertRaisesRegex(ValueError, "usr/share/helo/words"):
            same_deb.compare([self.deb()], [self.deb()], frozenset({"usr/share/helo/words"}))

    # --added

    def test_added_excuses_a_path_that_only_the_new_package_has(self) -> None:
        old, more = self.deb(), self.deb({**FILES, "usr/share/hello/more": "x\n"})
        added = frozenset({"/usr/share/hello/more"})
        self.assertEqual(same_deb.compare([old], [more], added=added), [])
        for before, after in ((more, old), (more, more), (old, old)):  # lost, there before, nowhere
            with self.subTest(before=before.name, after=after.name), self.assertRaisesRegex(ValueError, "hello/more"):
                same_deb.compare([before], [after], added=added)

    # Several packages together

    def two(self, second: dict[str, str], control: dict[str, str] | None = None) -> list[Path]:
        first = {name: text for name, text in FILES.items() if name != "etc/hello.conf"}
        return [self.deb(first, {"triggers": SCRIPTS["triggers"]}),
                self.deb(second, {"conffiles": SCRIPTS["conffiles"]} if control is None else control,
                         package="hello-conf", fields="Depends: hello\n")]

    def test_two_packages_together_equal_one(self) -> None:
        self.assertEqual(same_deb.compare([self.deb()], self.two({"etc/hello.conf": "a=1\n"})), [])

    def test_a_file_in_two_packages(self) -> None:
        both = {"etc/hello.conf": "a=1\n", "usr/bin/hello": FILES["usr/bin/hello"]}
        self.only(same_deb.compare([self.deb()], self.two(both)), "usr/bin/hello", "hello-conf")

    def test_the_documents_of_a_new_package(self) -> None:
        documents = ["usr/share/doc", "usr/share/doc/hello-conf", "usr/share/doc/hello-conf/copyright"]
        old, new = self.deb(), self.two({"etc/hello.conf": "a=1\n", documents[-1]: "free\n"})
        self.assertEqual(len(same_deb.compare([old], new)), 3)
        self.assertEqual(same_deb.compare([old], new, added=frozenset(documents)), [])
        self.assertEqual(self.run_main("--union", old, *new, *(f"--added={name}" for name in documents))[0], 0)

    def test_a_folder_in_two_packages_must_agree(self) -> None:
        new = self.two({"etc/hello.conf": "a=1\n", "usr/share/hello/more": "x\n"})
        old = self.deb({**FILES, "usr/share/hello/more": "x\n"})
        self.assertEqual(same_deb.compare([old], new), [])
        new[1] = self.deb({"etc/hello.conf": "a=1\n", "usr/share/hello/more": "x\n"},
                          {"conffiles": SCRIPTS["conffiles"]}, package="hello-conf",
                          modes={"usr/share/hello": 0o775})
        self.only(same_deb.compare([old], new), "usr/share/hello:", "mode")

    def test_a_lost_file_and_a_lost_conffile_of_a_union(self) -> None:
        lines = same_deb.compare([self.deb()], self.two({"etc/other.conf": "a=1\n"}, {}))
        text = "\n".join(lines)
        self.assertIn("etc/hello.conf: only in the old", text)
        self.assertIn("etc/other.conf: only in the new", text)
        self.assertIn("conffiles", text)
        self.assertEqual(len(lines), 3, lines)

    # The command

    def test_exit_statuses(self) -> None:
        old, other = self.deb(), self.deb({**FILES, "usr/share/hello/words": "two\n"})
        broken, cut = self.where / "broken.deb", self.where / "cut.deb"
        broken.write_text("not a package\n", encoding="utf-8")
        cut.write_bytes(old.read_bytes()[:-60])
        self.assertEqual(self.run_main(old, self.deb())[0], 0)
        status, out, _ = self.run_main(old, other)
        self.assertEqual(status, 1)
        self.assertIn("usr/share/hello/words", out)
        self.assertEqual(self.run_main(old, other, "--allow", "usr/share/hello/words")[0], 0)
        for bad in (broken, cut, self.where / "missing.deb"):
            with self.subTest(bad=bad.name):
                status, _, err = self.run_main(old, bad)
                self.assertEqual(status, 2)
                self.assertIn(bad.name, err)
        self.assertEqual(self.run_main(old, other, "--allow", "no/such/file")[0], 2)

    def test_union_prints_what_does_not_count(self) -> None:
        old, new = self.deb(), self.two({"etc/hello.conf": "a=1\n"})
        status, out, _ = self.run_main("--union", old, *new)
        self.assertEqual(status, 0)
        self.assertIn("hello-conf", out)
        self.assertIn("Depends: hello", out)
        self.assertIn("postinst", out)
        self.assertEqual(self.run_main("--union", old, new[0])[0], 2)
        self.assertEqual(self.run_main(old, *new)[0], 2)


if __name__ == "__main__":
    unittest.main()
