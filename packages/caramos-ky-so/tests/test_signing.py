"""Signing and checking end to end with test certificates: incremental signatures, timestamps, the token signer,
the visible stamp, tampering, and the worker's single PIN try."""

from __future__ import annotations

import base64
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers
from helpers import NOW, dummy_timestamper, issue, make_ca, minimal_pdf, simple_signer

from caramos_ky_so import sign, verify, wording, worker
from caramos_ky_so.signer import TokenSigner, build_chain
from caramos_ky_so.verify import Changes


class SigningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ca = make_ca()
        cls.alice = issue(cls.ca, "Nguyễn Văn An")
        cls.bich = issue(cls.ca, "Trần Thị Bích", key_usage="digital_signature")
        cls.tsa = issue(cls.ca, "Máy chủ dấu thời gian thử", tsa=True)

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.source = self.folder / "cong-van.pdf"
        self.source.write_bytes(minimal_pdf())

    def check(self, path, roots=None):
        return verify.check_file(path, trust_roots=[self.ca.asn1] if roots is None else roots, other_certs=[])

    def test_two_signers_both_stay_valid(self):
        first = sign.sign_file(simple_signer(self.alice, self.ca), self.source,
                               sign.SignOptions(visible=True, signer_name="Nguyễn Văn An"))
        second = sign.sign_file(simple_signer(self.bich, self.ca), first,
                                sign.SignOptions(visible=False, signer_name="Trần Thị Bích", reason="Đồng ý"),
                                timestamper=dummy_timestamper(self.tsa, self.ca))
        self.assertEqual(first.name, "cong-van-da-ky.pdf")
        self.assertEqual(second.name, "cong-van-da-ky-da-ky.pdf")
        self.assertEqual(self.source.read_bytes(), minimal_pdf(), "the original is never touched")
        report = self.check(second)
        self.assertEqual(report.error, "")
        self.assertEqual(len(report.signatures), 2)
        one, two = report.signatures
        self.assertEqual(one.signer_name, "Nguyễn Văn An")
        self.assertEqual(one.issuer_name, "CA thử nghiệm")
        self.assertTrue(one.intact and one.trusted, one.details)
        self.assertFalse(one.covers_whole_file)
        self.assertEqual(one.changes, Changes.SIGNATURES)
        self.assertIsNone(one.timestamp_time)
        self.assertTrue(two.intact and two.trusted, two.details)
        self.assertTrue(two.covers_whole_file)
        self.assertEqual(two.changes, Changes.NONE)
        self.assertIsNotNone(two.timestamp_time)
        self.assertTrue(two.timestamp_ok)
        self.assertEqual(two.timestamp_authority, "Máy chủ dấu thời gian thử")
        self.assertTrue(two.cert_valid_at_signing)

    def test_a_second_stamp_does_not_cover_the_first(self):
        from pyhanko.pdf_utils.reader import PdfFileReader

        first = sign.sign_file(simple_signer(self.alice, self.ca), self.source,
                               sign.SignOptions(visible=True, signer_name="Nguyễn Văn An"))
        second = sign.sign_file(simple_signer(self.bich, self.ca), first,
                                sign.SignOptions(visible=True, signer_name="Trần Thị Bích"))
        with second.open("rb") as handle:
            page = PdfFileReader(handle, strict=False).root["/Pages"]["/Kids"][0]
            rects = [tuple(float(v) for v in page["/Annots"][i]["/Rect"]) for i in range(len(page["/Annots"]))]
        self.assertEqual(len(rects), 2)
        (a, b) = rects
        self.assertFalse(sign._overlaps(a, b), rects)
        self.assertEqual(a[1], b[1], "the same row, the second one to the left")
        self.assertLess(b[2], a[0])
        self.assertTrue(all(sig.intact and sig.trusted for sig in self.check(second).signatures))

    def test_the_online_check_never_lowers_trust(self):
        # Found in the VM with a real Ban Cơ yếu file: the old online check required revocation data for trust, so
        # every signature turned "not trusted" when the issuer gave no usable answer. Now it only sets revocation.
        signed = sign.sign_file(simple_signer(self.alice, self.ca), self.source, sign.SignOptions(visible=False))
        with mock.patch.object(verify, "_revocation", return_value=verify.Revocation.UNKNOWN) as asked:
            report = verify.check_file(signed, online=True, trust_roots=[self.ca.asn1], other_certs=[])
        asked.assert_called_once()
        (only,) = report.signatures
        self.assertTrue(only.trusted and only.intact)
        self.assertEqual(only.revocation, verify.Revocation.UNKNOWN)
        # The test CA publishes no OCSP or CRL address: a real fetch has nothing to ask either.
        self.assertEqual(verify.check_file(signed, online=True, trust_roots=[self.ca.asn1],
                                           other_certs=[]).signatures[0].revocation, verify.Revocation.UNKNOWN)

    def test_the_online_check_never_fetches_for_timestamps(self):
        # Found in the VM with a real Ban Cơ yếu file: with fetching on, a stale CRL for the TSA made 6 of 7 timestamps
        # "could not be checked". Timestamps, like trust, come from the offline check.
        signed = sign.sign_file(simple_signer(self.alice, self.ca), self.source, sign.SignOptions(visible=False))
        real = verify._context
        calls = []

        def spy(trust_roots, other_certs, moment, online):
            calls.append(online)
            return real(trust_roots, other_certs, moment, online)

        with mock.patch.object(verify, "_context", side_effect=spy), \
                mock.patch.object(verify, "_revocation", return_value=verify.Revocation.UNKNOWN):
            verify.check_file(signed, online=True, trust_roots=[self.ca.asn1], other_certs=[])
        self.assertTrue(calls)
        self.assertEqual(calls[0], False)  # the timestamp context, built first

    def without_form(self, signed, drop_widget=False):
        """signed, then an incremental update that drops the /AcroForm (and the page's widget): files from some
        generators look like this (rootca.gov.vn's PDF of Luật Giao dịch điện tử 2023 has no /AcroForm)."""
        from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter

        out = signed.with_name(signed.stem + "-khong-form.pdf")
        with signed.open("rb") as fh:
            w = IncrementalPdfFileWriter(fh)
            del w.root["/AcroForm"]
            w.update_root()
            if drop_widget:
                page = w.find_page_for_modification(0)[0].get_object()
                del page["/Annots"]
                w.update_container(page)
            with out.open("wb") as handle:
                w.write(handle)
        return out

    def test_a_signature_outside_the_form_is_found(self):
        # Seen in the VM: pdfsig listed a signature that the checker missed, and the window said "no signatures".
        signed = sign.sign_file(simple_signer(self.alice, self.ca), self.source, sign.SignOptions(visible=True))
        report = self.check(self.without_form(signed))
        (only,) = report.signatures
        self.assertFalse(only.error)
        self.assertTrue(only.intact)
        self.assertEqual(only.signer_name, "Nguyễn Văn An")

    def test_a_signature_dictionary_is_never_reported_as_unsigned(self):
        signed = sign.sign_file(simple_signer(self.alice, self.ca), self.source, sign.SignOptions(visible=True))
        report = self.check(self.without_form(signed, drop_widget=True))
        (only,) = report.signatures
        self.assertEqual(only.error, verify.UNREADABLE_OUTSIDE_FORM)
        self.assertNotEqual(only.error, (wording_problem := __import__("caramos_ky_so.wording", fromlist=["rows"])
                                         .rows(only)[0][1]))
        self.assertEqual(self.check(self.source).signatures, [])

    def test_encrypted_input_is_refused_before_writing(self):
        from pyhanko.pdf_utils.crypt import StandardSecurityHandler
        from pyhanko.pdf_utils.reader import PdfFileReader
        from pyhanko.pdf_utils.writer import copy_into_new_writer

        encrypted = self.source.with_name("ma-hoa.pdf")
        with self.source.open("rb") as fh:
            w = copy_into_new_writer(PdfFileReader(fh))
            w._assign_security_handler(StandardSecurityHandler.build_from_pw("chu-so-huu", ""))
            with encrypted.open("wb") as out:
                w.write(out)
        with self.assertRaises(sign.EncryptedPdf):
            sign.sign_file(simple_signer(self.alice, self.ca), encrypted, sign.SignOptions(visible=False))
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["cong-van.pdf", "ma-hoa.pdf"])

    def test_unknown_issuer_is_not_trusted(self):
        signed = sign.sign_file(simple_signer(self.alice, self.ca), self.source, sign.SignOptions(visible=False))
        report = self.check(signed, roots=[make_ca("CA khác").asn1])
        self.assertTrue(report.signatures[0].intact)
        self.assertFalse(report.signatures[0].trusted)

    def test_tampering_is_detected(self):
        signed = sign.sign_file(simple_signer(self.alice, self.ca), self.source, sign.SignOptions(visible=False))
        data = signed.read_bytes()
        tampered = self.folder / "sua.pdf"
        tampered.write_bytes(data.replace(b"Xin chao", b"Xin chau", 1))
        report = self.check(tampered)
        self.assertEqual(len(report.signatures), 1)
        self.assertFalse(report.signatures[0].intact)
        # A change inside the signed range keeps the ordinary wording, not "saved again after signing".
        self.assertFalse(report.signatures[0].rewritten)
        self.assertEqual(wording.verdict(report.signatures[0]), "The signed content was changed after signing.")

    def test_a_copy_saved_again_after_signing_is_called_rewritten(self):
        # rootca.gov.vn re-saved its signed PDF of Luật Giao dịch điện tử 2023: the old /ByteRange runs past the end.
        from pyhanko.pdf_utils.reader import PdfFileReader
        from pyhanko.pdf_utils.writer import copy_into_new_writer

        signed = sign.sign_file(simple_signer(self.alice, self.ca), self.source, sign.SignOptions(visible=False))
        resaved = self.folder / "luu-lai.pdf"
        with signed.open("rb") as fh:
            w = copy_into_new_writer(PdfFileReader(fh))
            with resaved.open("wb") as out:
                w.write(out)
        (only,) = self.check(resaved).signatures
        self.assertFalse(only.intact)
        self.assertTrue(only.rewritten)
        self.assertIn("saved again after signing", wording.verdict(only))
        self.assertIn("rewritten after signing", dict((n, t) for n, t, _p in wording.rows(only))["Content"])
        (fine,) = self.check(signed).signatures
        self.assertFalse(fine.rewritten)

    def test_not_a_pdf(self):
        broken = self.folder / "hong.pdf"
        broken.write_bytes(b"not a pdf")
        self.assertNotEqual(self.check(broken).error, "")

    def test_unsigned_pdf_has_no_signatures(self):
        report = self.check(self.source)
        self.assertEqual((report.error, report.signatures), ("", []))

    def test_output_name_never_overwrites(self):
        (self.folder / "cong-van-da-ky.pdf").write_bytes(b"x")
        self.assertEqual(sign.output_path(self.source).name, "cong-van-da-ky-2.pdf")

    def test_stamp_lines(self):
        options = sign.SignOptions(signer_name="Nguyễn Văn An", signer_org="Trường THCS", reason="Duyệt",
                                   location="Hà Nội")
        lines = sign.stamp_lines(options, NOW)
        self.assertEqual(len(lines), 5)
        self.assertIn("Nguyễn Văn An", lines[0])

    def token_signer(self, token, module):
        session = module.PyKCS11Lib().openSession(0)
        session.login(token.pin)
        cert = self.alice.asn1
        return TokenSigner(session, "key", cert, build_chain(cert, [self.ca.asn1]), module), session

    def test_token_signer(self):
        token = helpers.FakeToken(self.alice)
        module = helpers.fake_pykcs11(token)
        signer, session = self.token_signer(token, module)
        signed = sign.sign_file(signer, self.source, sign.SignOptions(visible=True, signer_name="Nguyễn Văn An"))
        self.assertEqual(session.signed, ["CKM_SHA256_RSA_PKCS"])
        report = self.check(signed)
        self.assertTrue(report.signatures[0].intact and report.signatures[0].trusted, report.signatures[0].details)

    def test_token_signer_falls_back_to_raw_rsa(self):
        token = helpers.FakeToken(self.alice, refuse={"CKM_SHA256_RSA_PKCS"})
        module = helpers.fake_pykcs11(token)
        signer, session = self.token_signer(token, module)
        signed = sign.sign_file(signer, self.source, sign.SignOptions(visible=False))
        self.assertEqual(session.signed, ["CKM_RSA_PKCS"])
        self.assertTrue(self.check(signed).signatures[0].trusted)

    def test_chain_follows_issuers(self):
        self.assertEqual([c.dump() for c in build_chain(self.alice.asn1, [self.bich.asn1, self.ca.asn1])],
                         [self.ca.asn1.dump()])


class RewrittenTests(unittest.TestCase):
    def test_a_range_past_the_end_or_off_the_contents_means_rewritten(self):
        data = b"%PDF-1.7\n" + b"A" * 91 + b"<" + b"3082ab00" * 4 + b">" + b"B" * 50   # 184 bytes, gap 100..134
        self.assertFalse(verify._rewritten_after_signing([0, 100, 134, 50], data))
        self.assertTrue(verify._rewritten_after_signing([0, 100, 134, 184], data))        # past the end of the file
        self.assertTrue(verify._rewritten_after_signing([0, 10, 30, 154], data))          # the gap is not the hex
        # The real case: /ByteRange [0 3605230 3630000 39439] in a 514 663-byte file.
        self.assertTrue(verify._rewritten_after_signing([0, 3605230, 3630000, 39439], b"x" * 514663))
        self.assertFalse(verify._rewritten_after_signing(None, data))


class FailureTests(unittest.TestCase):
    def test_each_failure_gets_a_code_the_window_explains(self):
        import errno

        self.assertEqual(worker.failure(sign.EncryptedPdf("a.pdf"), Path("a.pdf"))["code"], "encrypted")
        self.assertEqual(worker.failure(PermissionError(errno.EACCES, "denied"), Path("a.pdf"))["code"], "not_writable")
        self.assertEqual(worker.failure(OSError(errno.EROFS, "read-only"), Path("a.pdf"))["code"], "not_writable")
        event = worker.failure(ValueError("hỏng"), Path("/x/b.pdf"))
        self.assertEqual((event["code"], event["file"]), ("sign", "/x/b.pdf"))
        self.assertEqual(event["message"], "ValueError: hỏng")  # the detail, shown under "Chi tiết"


class TokenGoneTests(unittest.TestCase):
    """lab-20: a token pulled out at the PIN window gave the raw text CKR_GENERAL_ERROR under "Chi tiết"."""

    class Error(Exception):
        def __init__(self, value):
            super().__init__(f"CKR_GENERAL_ERROR (0x{value:08X})")
            self.value = value

    class Session:
        def __init__(self, value):
            self.value = value

        def login(self, pin):
            raise TokenGoneTests.Error(self.value)

    def test_at_the_pin(self):
        for value in (0x05, 0x30, 0x32, 0xB0, 0xB3, 0xE0):
            with self.subTest(value=hex(value)):
                event = worker.login_once(self.Session(value), "1234", lambda: 0, self.Error)
                self.assertEqual({"event": "error", "code": "token_gone", "message": ""}, event)
        self.assertEqual("login", worker.login_once(self.Session(0x06), "1234", lambda: 0, self.Error)["code"],
                         "another fault keeps its details")

    def test_while_signing(self):
        event = worker.failure(self.Error(0x32), Path("/x/b.pdf"))
        self.assertEqual(("token_gone", "", "/x/b.pdf"), (event["code"], event["message"], event["file"]))
        wrapped = RuntimeError("signing failed")
        wrapped.__cause__ = self.Error(0x05)
        self.assertEqual("token_gone", worker.failure(wrapped, Path("b.pdf"))["code"])


class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ca = make_ca()
        cls.alice = issue(cls.ca, "Nguyễn Văn An")

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.files = []
        for name in ("a", "b", "c"):
            path = self.folder / f"{name}.pdf"
            path.write_bytes(minimal_pdf())
            self.files.append(str(path))

    def request(self, pin):
        return {"module": "/fake.so", "serial": "SERIAL1", "label": "Token thử", "pin": pin,
                "key_id": "01", "cert_der_b64": base64.b64encode(self.alice.der).decode(),
                "files": self.files, "options": {"visible": False, "signer_name": "Nguyễn Văn An"}}

    def run_worker(self, token, request, sign_file=None):
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"PyKCS11": helpers.fake_pykcs11(token)}), \
                mock.patch("caramos_ky_so.certs.intermediates", return_value=()), \
                mock.patch("caramos_ky_so.certs.roots", return_value=()):
            if sign_file:
                with mock.patch("caramos_ky_so.sign.sign_file", side_effect=sign_file):
                    code = worker.run(request, out)
            else:
                code = worker.run(request, out)
        return code, [json.loads(line) for line in out.getvalue().splitlines()]

    def test_wrong_pin_stops_after_one_try(self):
        token = helpers.FakeToken(self.alice, pin="123456")
        code, events = self.run_worker(token, self.request("000000"))
        self.assertEqual(code, 1)
        self.assertEqual(events, [{"event": "pin_incorrect", "state": "count_low"}])
        self.assertEqual([s.logins for s in token.sessions], [["000000"]], "exactly one login, never retried")
        self.assertFalse(any(Path(f).with_name(Path(f).stem + "-da-ky.pdf").exists() for f in self.files))

    def test_batch_stops_at_first_error(self):
        token = helpers.FakeToken(self.alice)
        calls = []

        def fake_sign(signer, source, options, timestamper=None):
            calls.append(source.name)
            if source.name == "b.pdf":
                raise ValueError("hỏng")
            return source.with_name(source.stem + "-da-ky.pdf")

        code, events = self.run_worker(token, self.request("123456"), fake_sign)
        self.assertEqual(code, 1)
        self.assertEqual(calls, ["a.pdf", "b.pdf"], "c.pdf is never tried")
        kinds = [e["event"] for e in events]
        self.assertEqual(kinds, ["signing", "signed", "signing", "error", "done"])
        self.assertEqual(len(events[-1]["signed"]), 1)

    def test_pin_never_in_output(self):
        token = helpers.FakeToken(self.alice, pin="987654")
        _code, events = self.run_worker(token, self.request("111111"))
        self.assertNotIn("111111", json.dumps(events))

    def test_whole_batch_signed(self):
        token = helpers.FakeToken(self.alice)
        code, events = self.run_worker(token, self.request("123456"))
        self.assertEqual(code, 0, events)
        self.assertEqual(len(events[-1]["signed"]), 3)
        for _source, output in events[-1]["signed"]:
            report = verify.check_file(output, trust_roots=[self.ca.asn1], other_certs=[])
            self.assertTrue(report.signatures[0].trusted)


if __name__ == "__main__":
    unittest.main()
