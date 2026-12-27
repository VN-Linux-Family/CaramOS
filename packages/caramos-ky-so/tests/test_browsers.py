"""USB tokens in Firefox and Chrome (lab-20, fault 12): Firefox through its policies of the computer, set by the package;
Chrome through the person's own NSS database, on their click only."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "usr/lib/python3/dist-packages"))

from caramos_ky_so import browsers  # noqa: E402

MODULE = browsers.proxy_module()


class FirefoxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        proxy = self.root / MODULE.lstrip("/")
        proxy.parent.mkdir(parents=True)
        proxy.write_bytes(b"")
        self.policies = self.root / browsers.POLICIES

    def tearDown(self):
        self.temp.cleanup()

    def read(self) -> dict:
        return json.loads(self.policies.read_text(encoding="utf-8"))

    def test_a_computer_without_policies_starts_from_mint_s(self):
        mint = self.root / browsers.DISTRIBUTION
        mint.parent.mkdir(parents=True)
        mint.write_text(json.dumps({"policies": {"DisableAppUpdate": True}}), encoding="utf-8")
        browsers.firefox_add(self.root)
        self.assertEqual(self.read(), {"policies": {"DisableAppUpdate": True,
                                                    "SecurityDevices": {"Add": {browsers.NAME: MODULE}}}})
        self.assertEqual(stat.S_IMODE(self.policies.stat().st_mode), 0o644)

    def test_what_others_wrote_stays(self):
        self.policies.parent.mkdir(parents=True)
        theirs = {"policies": {"AutoLaunchProtocolsFromOrigins": [{"protocol": "zoommtg", "allowed_origins": ["x"]}],
                               "SecurityDevices": {"Add": {"Their token": "/opt/their/lib.so"}}}}
        self.policies.write_text(json.dumps(theirs), encoding="utf-8")
        browsers.firefox_add(self.root)
        document = self.read()
        self.assertEqual(document["policies"]["SecurityDevices"]["Add"],
                         {"Their token": "/opt/their/lib.so", browsers.NAME: MODULE})
        browsers.firefox_remove(self.root)
        self.assertEqual(self.read(), theirs)

    def test_the_owner_and_the_mode_stay(self):
        """A school's file that a group may write: it became root's alone, and the next change of theirs failed."""
        self.policies.parent.mkdir(parents=True)
        self.policies.write_text(json.dumps({"policies": {}}), encoding="utf-8")
        self.policies.chmod(0o664)
        with mock.patch.object(browsers.os, "chown") as chown:
            browsers.firefox_add(self.root)
            browsers.firefox_remove(self.root)
        self.assertEqual(stat.S_IMODE(self.policies.stat().st_mode), 0o664)
        self.assertEqual({(os.getuid(), os.getgid())}, {call.args[1:] for call in chown.call_args_list})

    def test_the_older_form_is_kept(self):
        self.policies.parent.mkdir(parents=True)
        self.policies.write_text(json.dumps({"policies": {"SecurityDevices": {"Old": "/old.so"}}}), encoding="utf-8")
        browsers.firefox_add(self.root)
        self.assertEqual(self.read()["policies"]["SecurityDevices"], {"Old": "/old.so", browsers.NAME: MODULE})

    def test_added_once_an_administrator_s_removal_stays(self):
        browsers.firefox_add(self.root)
        self.policies.write_text(json.dumps({"policies": {}}), encoding="utf-8")
        browsers.firefox_add(self.root)
        self.assertEqual(self.read(), {"policies": {}})

    def test_removal_takes_out_the_file_the_package_made(self):
        mint = self.root / browsers.DISTRIBUTION
        mint.parent.mkdir(parents=True)
        mint.write_text(json.dumps({"policies": {"DisableAppUpdate": True}}), encoding="utf-8")
        browsers.firefox_add(self.root)
        browsers.firefox_remove(self.root)
        self.assertFalse(self.policies.exists())
        self.assertFalse((self.root / browsers.STATE).exists())
        browsers.firefox_add(self.root)  # installed again: added again
        self.assertIn("SecurityDevices", self.read()["policies"])

    def test_files_firefox_would_not_read_are_left(self):
        self.policies.parent.mkdir(parents=True)
        for text in ("not json", "[]", '{"policies": []}'):
            self.policies.write_text(text, encoding="utf-8")
            browsers.firefox_add(self.root)
            self.assertEqual(self.policies.read_text(encoding="utf-8"), text)
        self.policies.unlink()
        target = self.root / "elsewhere.json"
        target.write_text("{}", encoding="utf-8")
        self.policies.symlink_to(target)
        browsers.firefox_add(self.root)
        self.assertEqual(target.read_text(encoding="utf-8"), "{}")

    def test_nothing_without_p11_kit(self):
        (self.root / MODULE.lstrip("/")).unlink()
        browsers.firefox_add(self.root)
        self.assertFalse(self.policies.exists())

    def test_the_package_runs_it(self):
        postinst = (ROOT / "debian/postinst").read_text(encoding="utf-8")
        prerm = (ROOT / "debian/prerm").read_text(encoding="utf-8")
        self.assertIn("caramos_ky_so.browsers firefox-add || true", postinst)
        self.assertIn('"$1" = configure', postinst)
        self.assertIn("caramos_ky_so.browsers firefox-remove || true", prerm)
        self.assertIn('"$1" = remove', prerm)
        for script in (postinst, prerm):
            self.assertIn("#DEBHELPER#", script)
        result = subprocess.run([sys.executable, "-B", "-m", "caramos_ky_so.browsers", "firefox-add", "--root",
                                 str(self.root)], capture_output=True, text=True, check=False,
                                env={**os.environ, "PYTHONPATH": str(ROOT / "usr/lib/python3/dist-packages")})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SecurityDevices", self.read()["policies"])


class ChromeTests(unittest.TestCase):
    def test_a_person_s_database_changes_on_their_click_only(self):
        source = (ROOT / "usr/lib/python3/dist-packages/caramos_ky_so/ui/sign_window.py").read_text(encoding="utf-8")
        self.assertEqual(source.count("browsers.chrome_add("), 1)
        clicked = source[source.index("def clicked("):]
        self.assertIn("browsers.chrome_add(", clicked[:clicked.index("button.connect")])

    def test_modutil_adds_the_module(self):
        with tempfile.TemporaryDirectory() as temp:
            home, bin_dir = Path(temp) / "home", Path(temp) / "bin"
            bin_dir.mkdir()
            log = Path(temp) / "log"
            modutil = bin_dir / "modutil"
            modutil.write_text(f"""#!/bin/sh
echo "$@" >> {log}
case "$1" in
  -create) touch {home}/.pki/nssdb/cert9.db ;;
  -add) echo "library=$4 name=\\"$2\\"" >> {home}/.pki/nssdb/pkcs11.txt ;;
esac
""", encoding="utf-8")
            modutil.chmod(0o755)
            with mock.patch.dict(os.environ, {"PATH": f"{bin_dir}:{os.environ['PATH']}"}):
                self.assertFalse(browsers.chrome_has(home))
                self.assertEqual(browsers.chrome_add(home), (True, ""))
            self.assertTrue(browsers.chrome_has(home))
            calls = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(calls[0], f"-create -force -dbdir sql:{home}/.pki/nssdb")
            self.assertEqual(calls[1], f"-add {browsers.NAME} -libfile {MODULE} -force -dbdir sql:{home}/.pki/nssdb")
            self.assertEqual(stat.S_IMODE((home / ".pki/nssdb").stat().st_mode), 0o700)


if __name__ == "__main__":
    unittest.main()
