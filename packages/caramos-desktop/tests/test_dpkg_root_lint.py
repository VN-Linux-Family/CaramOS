"""Every path in a maintainer script goes through $DPKG_ROOT (MS-19, design 4.2)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from dpkg_root_lint import TARGET_PATH_FUNCTIONS, find_unrooted_paths

TESTS = Path(__file__).resolve().parent
LINT = TESTS / "dpkg_root_lint.py"
DEBIAN = TESTS.parent / "debian"


class FindUnrootedPathsTests(unittest.TestCase):
    def test_plain_paths_are_found(self) -> None:
        self.assertEqual(find_unrooted_paths("cp /etc/a /etc/b\n"), [(1, "/etc/a"), (1, "/etc/b")])

    def test_rooted_paths_pass(self) -> None:
        self.assertEqual(find_unrooted_paths('cp "$DPKG_ROOT/etc/a" "${DPKG_ROOT}/etc/b"\n'), [])

    def test_comments_are_ignored(self) -> None:
        self.assertEqual(find_unrooted_paths("# see /etc/a\n"), [])

    def test_dpkg_divert_arguments_are_ignored(self) -> None:
        script = (
            "dpkg-divert --package caramos-branding --rename --divert /usr/lib/os-release.distrib "
            "--add /usr/lib/os-release\n"
        )
        self.assertEqual(find_unrooted_paths(script), [])

    def test_single_quoted_dpkg_root_is_reported(self) -> None:
        # The shell does not expand $DPKG_ROOT inside single quotes.
        self.assertEqual(find_unrooted_paths("echo x > '$DPKG_ROOT/etc/y'\n"), [(1, "/etc/y")])
        self.assertEqual(find_unrooted_paths("echo x > '${DPKG_ROOT}/etc/y'\n"), [(1, "/etc/y")])

    def test_double_quotes_inside_single_quotes_pass(self) -> None:
        # The inner shell of a trap or `sh -c` expands them.
        self.assertEqual(find_unrooted_paths("trap 'rm -f \"$DPKG_ROOT/etc/y.tmp\"' EXIT\n"), [])

    def test_tool_name_in_string_does_not_hide(self) -> None:
        script = 'echo "run dpkg-divert later"; cp x /etc/y\n'
        self.assertEqual(find_unrooted_paths(script), [(1, "/etc/y")])
        # In the same command too: the string is an argument of echo, not a dpkg-divert call.
        self.assertEqual(find_unrooted_paths('echo "dpkg-divert failed" > /etc/y\n'), [(1, "/etc/y")])
        self.assertEqual(find_unrooted_paths("echo 'see dpkg-divert' >> /var/log/x\n"), [(1, "/var/log/x")])

    def test_tool_in_command_substitution_still_counts(self) -> None:
        script = 'real="$(dpkg-divert --truename /usr/lib/os-release)"\n'
        self.assertEqual(find_unrooted_paths(script), [])
        self.assertEqual(find_unrooted_paths("real=`dpkg-divert --truename /usr/lib/os-release`\n"), [])

    def test_library_function_arguments_are_ignored(self) -> None:
        # Like the dpkg tools: they take target paths, and add $DPKG_ROOT themselves (lib/*.sh).
        script = "caramos_put_back /etc/a owner - abc\nif x; then caramos_hide /usr/b owner ''; cp a /etc/c; fi\n"
        self.assertEqual(find_unrooted_paths(script), [(2, "/etc/c")])
        # These take paths on disk, which a script writes with $DPKG_ROOT.
        for name in ("caramos_copy", "caramos_settle"):
            script = f'{name} "$DPKG_ROOT/etc/a" /etc/b\n'
            self.assertEqual(find_unrooted_paths(script), [(1, "/etc/b")])
        for name in ("caramos_md5", "caramos_sha256"):
            self.assertEqual(find_unrooted_paths(f"x=$({name} /etc/a)\n"), [(1, "/etc/a")])

    def test_path_in_a_message(self) -> None:
        # What a person reads names the file as it is called on the machine.
        guard = 'echo "$p: /etc/linuxmint/info says EDITION=\\"$e\\". Nothing was changed." >&2\n'
        self.assertEqual(find_unrooted_paths(guard), [])
        self.assertEqual(find_unrooted_paths("if x; then printf '%s: /etc/x is gone\\n' \"$p\"; fi\n"), [])
        # A message written to a file, or made by reading one, is still a use of that file.
        for script, path in (
            ('echo "a" > "/etc/x"\n', "/etc/x"),
            ("echo 'a' >> '/etc/x'\n", "/etc/x"),
            ('echo "a" >/etc/x\n', "/etc/x"),
            ('echo "$(cat /etc/x)"\n', "/etc/x"),
            ('echo "a"; rm "/etc/x"\n', "/etc/x"),
            ('cp "/etc/x" b\n', "/etc/x"),
            ("echo /etc/x\n", "/etc/x"),
        ):
            with self.subTest(script=script):
                self.assertEqual(find_unrooted_paths(script), [(1, path)])

    def test_case_pattern(self) -> None:
        # A target path compared with a pattern: nothing is opened.
        script = 'case "$1" in\n    /etc/dconf/db/*) : ;;\n    /etc/a|/etc/b) : ;;\nesac\n'
        self.assertEqual(find_unrooted_paths(script), [])
        self.assertEqual(find_unrooted_paths('case "$1" in /etc/dconf/db/*) rm /etc/x ;; esac\n'), [(1, "/etc/x")])
        self.assertEqual(find_unrooted_paths('case "$1" in (/etc/a | /etc/b) : ;; x) : ;; /etc/c) : ;; esac\n'), [])
        # A ) that closes a ( or a $( ends a command, not a pattern.
        self.assertEqual(find_unrooted_paths("(rm /etc/x)\nx=$(cat /etc/y)\n"), [(1, "/etc/x"), (2, "/etc/y")])

    def test_end_of_an_earlier_line_is_no_case_pattern(self) -> None:
        # A read of the host's file: strace looks at writes only, so nothing else finds it.
        for script, found in (
            ('x=$(sed p "$DPKG_ROOT/etc/a" |\n    grep -vf /etc/passwd)\n', [(2, "/etc/passwd")]),
            ('(\n    cd "$DPKG_ROOT/" && rm -f /etc/caramos-x)\n', [(2, "/etc/caramos-x")]),
            ("x=$(\n    /usr/bin/foo)\n", [(2, "/usr/bin/foo")]),
            ("case x in\n    /etc/a) : ;;\nesac\n(\n    /etc/b)\n", [(5, "/etc/b")]),
            ("case x in\n    y) z=$(cat a |\n        grep -f /etc/a) ;;\nesac\n", [(3, "/etc/a")]),
        ):
            with self.subTest(script=script):
                self.assertEqual(find_unrooted_paths(script), found)

    def test_only_the_library_functions_that_take_target_paths(self) -> None:
        own = 'caramos_boot() { rm -f "$1"; }\ncaramos_boot /boot/grub/x\n'
        self.assertEqual(find_unrooted_paths(own), [(2, "/boot/grub/x")])
        lib = "".join(path.read_text(encoding="utf-8") for path in sorted((TESTS.parent / "lib").glob("*.sh")))
        for name in TARGET_PATH_FUNCTIONS:
            self.assertRegex(lib, rf"(?m)^{name}\(\)")

    def test_file_of_a_redirection_is_no_argument(self) -> None:
        for script, path in (
            ("caramos_recorded_md5 a /etc/b > /etc/c\n", "/etc/c"),
            ('caramos_recorded_md5 a /etc/b >> "/etc/c"\n', "/etc/c"),
            ("caramos_log x 2>/etc/c\n", "/etc/c"),
            ("dpkg-divert --list < /etc/c\n", "/etc/c"),
        ):
            with self.subTest(script=script):
                self.assertEqual(find_unrooted_paths(script), [(1, path)])
        self.assertEqual(find_unrooted_paths("caramos_put_back /etc/a owner - >/dev/null 2>&1\n"), [])
        self.assertEqual(find_unrooted_paths("caramos_patches_release clock /usr/a.js /usr/b.js\n"), [])
        self.assertEqual(find_unrooted_paths("caramos_patched_changed /usr/a.js /usr/b.js\n"), [])

    def test_list_of_paths(self) -> None:
        # The way the README names for a fragment that walks over target paths.
        script = 'for t in etc/issue usr/lib/os-release; do\n    f=$(caramos_real "/$t")\ndone\n'
        self.assertEqual(find_unrooted_paths(script), [])

    def test_separator_in_a_quoted_argument(self) -> None:
        # The line caramos_line_back writes into /etc/default/grub: a command for update-grub, not for this script.
        script = "caramos_line_back /etc/default/grub 'A=\"x\"' 'A=`( . /etc/os-release; echo ${N:-U} ) || echo U`'\n"
        self.assertEqual(find_unrooted_paths(script), [])
        self.assertEqual(find_unrooted_paths(script.replace("\n", "; cp x /etc/y\n")), [(1, "/etc/y")])

    def test_lib64_run_tmp_checked(self) -> None:
        script = "rm /run/x\nls /lib64/x\n: > /tmp/x\n"
        self.assertEqual(find_unrooted_paths(script), [(1, "/run/x"), (2, "/lib64/x"), (3, "/tmp/x")])


class PackageScriptsTests(unittest.TestCase):
    def test_package_scripts_are_clean(self) -> None:
        result = subprocess.run(
            [sys.executable, str(LINT), str(DEBIAN)], capture_output=True, text=True, check=False
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_fragments_are_read(self) -> None:
        with tempfile.TemporaryDirectory(prefix="caramos-desktop-lint-") as tmp:
            fragment = Path(tmp, "p.d/20-a.postinst")
            fragment.parent.mkdir()
            fragment.write_text("true\ncp x /etc/y\n", encoding="utf-8")
            Path(tmp, "p.d/20-a.hide").write_text("/usr/x owner\n", encoding="utf-8")
            result = subprocess.run([sys.executable, str(LINT), tmp], capture_output=True, text=True, check=False)
        self.assertEqual((result.returncode, result.stdout), (1, f"{fragment}:2: /etc/y\n"))


if __name__ == "__main__":
    unittest.main()
