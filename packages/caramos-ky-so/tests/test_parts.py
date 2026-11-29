"""The small parts: PIN flags, which PKCS#11 libraries are tried and which one wins for a token, certificate facts,
timestamp servers, the stamp picture, the bundled roots and the settings file."""

from __future__ import annotations

import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers
from helpers import NOW, issue, make_ca

from caramos_ky_so import certs, pkcs11, settings, stamp, tsa


class PinTests(unittest.TestCase):
    def test_pin_dialog_hint(self):
        # A flag the token sets is shown as a problem; without one (plenty of tries, or a token that does not say,
        # like ePass2003 under OpenSC 0.25) the dialog shows the neutral reminder.
        from caramos_ky_so import pinhints

        text, problem = pinhints.dialog_hint(pkcs11.CKF_LOGIN_REQUIRED)
        self.assertFalse(problem)
        self.assertEqual(text, pinhints.no_state_text())
        self.assertIn("Not every token warns you", text)
        text, problem = pinhints.dialog_hint(pkcs11.CKF_USER_PIN_COUNT_LOW | pkcs11.CKF_USER_PIN_FINAL_TRY)
        self.assertTrue(problem)
        self.assertEqual(text, pinhints.PIN_STATE["final_try"]())
        po = (Path(__file__).resolve().parents[1] / "po" / "vi.po").read_text(encoding="utf-8")
        po = po.replace('"\n"', "")    # join the wrapped lines msgmerge writes
        entry = po.split('msgid "Too many wrong PINs lock the token. Not every token warns you before the last try."', 1)
        self.assertEqual(len(entry), 2)
        self.assertIn("Không phải token nào cũng báo trước", entry[1].split("msgid", 1)[0])

    def test_states(self):
        self.assertIsNone(pkcs11.pin_state(pkcs11.CKF_LOGIN_REQUIRED))
        self.assertEqual(pkcs11.pin_state(pkcs11.CKF_USER_PIN_COUNT_LOW), "count_low")
        self.assertEqual(pkcs11.pin_state(pkcs11.CKF_USER_PIN_COUNT_LOW | pkcs11.CKF_USER_PIN_FINAL_TRY),
                         "final_try")
        self.assertEqual(pkcs11.pin_state(pkcs11.CKF_USER_PIN_FINAL_TRY | pkcs11.CKF_USER_PIN_LOCKED), "locked")

    def test_pin_pad(self):
        self.assertTrue(pkcs11.has_pin_pad(pkcs11.CKF_PROTECTED_AUTHENTICATION_PATH))
        self.assertFalse(pkcs11.has_pin_pad(0))


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.p11kit = self.folder / "modules"
        self.p11kit.mkdir()
        self.softhsm = self.folder / "libsofthsm2.so"
        self.softhsm.write_bytes(b"")
        (self.p11kit / "softhsm2.module").write_text(f"module: {self.softhsm}\n")
        (self.p11kit / "p11-kit-trust.module").write_text("module: p11-kit-trust.so\ntrust-policy: yes\n")
        (self.p11kit / "off.module").write_text(f"module: {self.folder / 'other.so'}\ndisable-in: caramos-ky-so\n")
        (self.folder / "other.so").write_bytes(b"")

    def test_order_and_exclusions(self):
        present = {pkcs11.OPENSC[0], pkcs11.VENDOR[0], str(self.softhsm), str(self.folder / "other.so"),
                   "/opt/chosen.so"}
        found = pkcs11.candidate_modules("/opt/chosen.so", exists=lambda p: p in present,
                                         p11kit_dirs=[str(self.p11kit)])
        self.assertEqual(found, ["/opt/chosen.so", pkcs11.VENDOR[0], str(self.softhsm), pkcs11.OPENSC[0]])

    def test_never_a_wildcard(self):
        found = pkcs11.candidate_modules(None, exists=lambda p: p.endswith("random-pkcs11.so"),
                                         p11kit_dirs=[str(self.p11kit)])
        self.assertEqual(found, [])

    def probe(self, module, serial="S1", certs=1):
        cert = {"der_b64": "", "key_id": "01", "label": "c"}
        return {"module": module, "slots": [{"slot": 0, "label": "Token", "serial": serial, "manufacturer": "Bit4id",
                                             "model": "x", "flags": 4, "certs": [cert] * certs}]}

    def test_vendor_library_wins(self):
        tokens = pkcs11.merge_tokens([self.probe(pkcs11.OPENSC[0]), self.probe("/usr/lib/libbit4xpki.so")])
        self.assertEqual([t.module for t in tokens], ["/usr/lib/libbit4xpki.so"])

    def test_library_that_lists_certificates_wins(self):
        tokens = pkcs11.merge_tokens([self.probe(pkcs11.OPENSC[0]), self.probe("/usr/lib/libbit4xpki.so", certs=0)])
        self.assertEqual([t.module for t in tokens], [pkcs11.OPENSC[0]])

    def test_two_tokens(self):
        tokens = pkcs11.merge_tokens([self.probe(pkcs11.OPENSC[0], "S1"), self.probe(pkcs11.OPENSC[0], "S2")])
        self.assertEqual(len(tokens), 2)


class ProbeTests(unittest.TestCase):
    def test_a_slot_that_cannot_be_read_does_not_hide_the_others(self):
        # Found in the VM: SoftHSM always offers one more, uninitialised slot, and opening it fails with
        # CKR_TOKEN_NOT_RECOGNIZED. Before, that failed the whole library and no token was listed.
        from caramos_ky_so import probe

        token = helpers.FakeToken(issue(make_ca(), "Nguyễn Văn An"))
        token.unreadable_slots = (2,)
        with mock.patch.dict("sys.modules", {"PyKCS11": helpers.fake_pykcs11(token)}):
            result = probe.probe("/usr/lib/x86_64-linux-gnu/softhsm/libsofthsm2.so")
        self.assertEqual([slot["slot"] for slot in result["slots"]], [0])
        self.assertEqual(result["slots"][0]["certs"][0]["subject_cn"], "Nguyễn Văn An")
        self.assertEqual([entry["slot"] for entry in result["skipped"]], [2])
        self.assertEqual(len(pkcs11.merge_tokens([result])), 1)


    def test_a_token_opensc_hides_from_the_present_list_is_counted(self):
        # Found in the VM (test14): OpenSC 0.25 returns the unreadable ESPK token only from getSlotList(False), with
        # slot flags 0x7 and CKR_TOKEN_NOT_RECOGNIZED from getTokenInfo. A reader with no card must not count.
        from caramos_ky_so import probe

        token = helpers.FakeToken(issue(make_ca(), "Nguyễn Văn An"))
        token.hidden_present_slots = (3,)
        token.empty_slots = (4,)
        with mock.patch.dict("sys.modules", {"PyKCS11": helpers.fake_pykcs11(token)}):
            result = probe.probe("/usr/lib/x86_64-linux-gnu/opensc-pkcs11.so")
        self.assertEqual([slot["slot"] for slot in result["slots"]], [0])
        self.assertEqual([entry["slot"] for entry in result["skipped"]], [3])
        self.assertEqual(pkcs11.unreadable_slots([result]), 1)

    def test_a_token_that_cannot_be_read_is_not_reported_as_missing(self):
        # Found with the emulated ePass2003 in Feitian's own layout (ENTERSAFE-ESPK): OpenSC 0.25 sees the card but
        # answers CKR_TOKEN_NOT_RECOGNIZED, and the window said "No USB token found" while the token was plugged in.
        from caramos_ky_so import pinhints

        results = [{"module": "a", "slots": [], "skipped": [{"slot": 1, "error": "CKR_TOKEN_NOT_RECOGNIZED (0x000000E1)"}]},
                   {"module": "b", "slots": []}]
        self.assertEqual(pkcs11.unreadable_slots(results), 1)
        self.assertEqual(pkcs11.unreadable_slots([{"module": "b", "slots": []}]), 0)
        title, subtitle = pinhints.empty_list_text(1)
        self.assertEqual(title, "A token is plugged in but cannot be read")
        self.assertIn("lien-he", subtitle)
        self.assertEqual(pinhints.empty_list_text(0)[0], "No USB token found")
        po = (Path(__file__).resolve().parents[1] / "po" / "vi.po").read_text(encoding="utf-8").replace('"\n"', "")
        entry = po.split('msgid "A token is plugged in but cannot be read"', 1)
        self.assertEqual(len(entry), 2)
        self.assertIn("Có token đang cắm nhưng chưa đọc được", entry[1].split("msgid", 1)[0])


class CertificateFactsTests(unittest.TestCase):
    def test_facts(self):
        ca = make_ca()
        valid = pkcs11.describe_certificate(issue(ca, "Nguyễn Văn An").der)
        self.assertEqual((valid["subject_cn"], valid["issuer_cn"], valid["expired"]),
                         ("Nguyễn Văn An", "CA thử nghiệm", False))
        self.assertTrue(valid["signing"])
        self.assertEqual(valid["key_type"], "rsa")
        self.assertFalse(valid["is_ca"])
        old = issue(ca, "Cũ", not_before=NOW - dt.timedelta(days=800), not_after=NOW - dt.timedelta(days=1))
        self.assertTrue(pkcs11.describe_certificate(old.der)["expired"])

    def test_the_issuers_certificate_on_the_token_is_marked(self):
        # Many tokens carry the CA's certificate next to the user's: the window does not offer it as a choice.
        facts = pkcs11.describe_certificate(make_ca().der)
        self.assertTrue(facts["is_ca"])
        self.assertFalse(facts["signing"])
        self.assertTrue(pkcs11.CertInfo(der_b64="", key_id="", label="", **facts).is_ca)


class TimestampServerTests(unittest.TestCase):
    def test_vgca_certificates_use_vgca_server(self):
        self.assertEqual(tsa.candidates("Ban Cơ yếu Chính phủ")[0], tsa.VGCA_TSA)
        self.assertEqual(tsa.candidates("Ban Co yeu Chinh phu")[0], tsa.VGCA_TSA)
        self.assertNotIn(tsa.VGCA_TSA, tsa.candidates("VNPT Group"))
        self.assertEqual(tsa.candidates("VNPT Group", "http://tsa.example")[0], "http://tsa.example")

    def test_international_servers_are_named(self):
        # NĐ 23/2025 Điều 32 khoản 1: the window says when the timestamp came from a service not licensed in Vietnam.
        self.assertEqual(tsa.international_name("http://timestamp.digicert.com"), "DigiCert")
        self.assertEqual(tsa.international_name("http://timestamp.sectigo.com/"), "Sectigo")
        for url in (tsa.VGCA_TSA, "http://tsa.example.vn", None, ""):
            self.assertIsNone(tsa.international_name(url))

    def test_first_working(self):
        urls = ["http://a", "http://b", "http://c"]
        self.assertEqual(tsa.first_working(urls, check=lambda u: u == "http://b"), "http://b")
        self.assertIsNone(tsa.first_working(urls, check=lambda u: False))


class StampTests(unittest.TestCase):
    def test_picture(self):
        image = stamp.render(["Ký số bởi: Nguyễn Thị Hằng", "Thời gian: 28/11/2026 16:45", "Lý do: Đồng ý"])
        self.assertEqual(image.size, (stamp.WIDTH_PT * stamp.SCALE, stamp.HEIGHT_PT * stamp.SCALE))
        self.assertEqual(image.mode, "RGBA")
        self.assertGreater(sum(1 for px in image.getdata() if px[3]), 1000)


class BundledRootsTests(unittest.TestCase):
    def test_roots(self):
        sources = json.loads((Path(certs.data_dir()) / "certs/sources.json").read_text())
        roots = certs.roots()
        self.assertEqual(len(roots), len(sources["roots"]))
        self.assertEqual({r.sha256 for r in roots}, {s["sha256"] for s in sources["roots"]})
        names = {r.name_vi for r in roots}
        self.assertIn("Ban Cơ yếu Chính phủ (G2)", names)
        self.assertIn("Chứng thư gốc quốc gia (SHA-256)", names)
        self.assertGreater(len(certs.intermediates()), 80)
        for root in roots:
            self.assertEqual(certs.root_name(root.certificate), root.name_vi)

    def test_timestamp_roots_never_trust_a_signer(self):
        sources = json.loads((Path(certs.data_dir()) / "certs/sources.json").read_text())
        tsa_roots = certs.tsa_roots()
        self.assertEqual({certs.fingerprint(c) for c in tsa_roots}, {s["sha256"] for s in sources["tsa_roots"]})
        self.assertEqual(len(tsa_roots), 3)
        signer_roots = {r.sha256 for r in certs.roots()}
        self.assertFalse(signer_roots & {certs.fingerprint(c) for c in tsa_roots})


class SettingsTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": home}):
            self.assertEqual(settings.load(), settings.Settings())
            settings.save(settings.Settings(module="/x.so", reason="Duyệt"))
            self.assertEqual(settings.load().reason, "Duyệt")
            settings.path().write_text('{"visible": "no", "page": "first"}')
            loaded = settings.load()
            self.assertEqual((loaded.visible, loaded.page), (True, "first"))


if __name__ == "__main__":
    unittest.main()


class WordingTests(unittest.TestCase):
    def report(self, *sigs):
        from caramos_ky_so.verify import FileReport

        return FileReport(path=Path("x.pdf"), signatures=list(sigs))

    def sig(self, index, changes, whole=False, intact=True, trusted=True):
        from caramos_ky_so.verify import SignatureReport

        return SignatureReport(index=index, signer_name=f"Người {index}", intact=intact, trusted=trusted,
                               changes=changes, covers_whole_file=whole, cert_valid_at_signing=True,
                               trust_root="Ban Cơ yếu Chính phủ (G2)")

    def test_changes_covered_by_a_later_signature_are_not_a_problem(self):
        from caramos_ky_so import wording
        from caramos_ky_so.verify import Changes

        first, last = self.sig(1, Changes.OTHER), self.sig(2, Changes.NONE, whole=True)
        report = self.report(first, last)
        self.assertTrue(wording.settled(report, first))
        self.assertTrue(wording.is_good(first, wording.settled(report, first)))
        self.assertFalse(any(problem for _t, _x, problem in wording.rows(first, True)))
        self.assertTrue(wording.summary(report).endswith(wording._("All of them are intact and lead to Vietnamese roots.")))

    def test_changes_after_the_last_signature_are_a_problem(self):
        from caramos_ky_so import wording
        from caramos_ky_so.verify import Changes

        only = self.sig(1, Changes.OTHER)
        report = self.report(only)
        self.assertFalse(wording.settled(report, only))
        self.assertFalse(wording.is_good(only))
        self.assertTrue(any(problem for _t, _x, problem in wording.rows(only)))

    def test_the_verdict_names_the_signature_that_covers_the_changes(self):
        from caramos_ky_so import wording
        from caramos_ky_so.verify import Changes

        first, last = self.sig(1, Changes.OTHER), self.sig(2, Changes.NONE, whole=True)
        cover = wording.covered_by(self.report(first, last), first)
        self.assertIs(cover, last)
        self.assertIn("2 (Người 2)", wording.verdict(first, True, cover))

    def test_an_unchecked_timestamp_is_not_shown_as_a_trusted_time(self):
        import datetime as dt

        from caramos_ky_so import wording
        from caramos_ky_so.verify import Changes

        sig = self.sig(1, Changes.NONE, whole=True)
        sig.timestamp_time = dt.datetime(2026, 11, 28, 10, 0, tzinfo=dt.timezone.utc)
        sig.timestamp_authority = "Máy chủ lạ"
        sig.timestamp_ok = False
        rows = {title: (text, problem) for title, text, problem in wording.rows(sig)}
        self.assertTrue(rows[wording._("Signing time")][1])
        self.assertIn(wording._("could not be checked").split()[0], rows[wording._("Signing time")][0])
        sig.timestamp_ok = True
        rows = {title: (text, problem) for title, text, problem in wording.rows(sig)}
        self.assertFalse(rows[wording._("Signing time")][1])

    def test_every_result_says_it_has_no_legal_value(self):
        from caramos_ky_so import wording

        self.assertIn("legal", wording.disclaimer())

    def test_untrusted_later_signature_settles_nothing(self):
        from caramos_ky_so import wording
        from caramos_ky_so.verify import Changes

        first, last = self.sig(1, Changes.OTHER), self.sig(2, Changes.NONE, whole=True, trusted=False)
        self.assertFalse(wording.settled(self.report(first, last), first))
