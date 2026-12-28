"""The certificates of the signing services (usr/share/caramos-ky-so/certs/intermediates): each is proved by a packaged
root, the project hears 60 days before the newest one of a service ends, and what a person sees once one has ended."""

from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import NOW, issue, make_ca, minimal_pdf
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import padding

from caramos_ky_so import certs, sign, verify, wording
from caramos_ky_so.signer import build_chain

WARN_DAYS = 60
# Each service of a licensed provider, with the names (CN) its certificates have had. A new certificate goes into its
# service's line: the newest of a line is the one that has to be renewed.
SERVICES = {
    "Bkav, USB token": ("BkavCA", "BkavCA SHA256"),
    "Bkav, remote signing": ("BkavCA RS",),
    "CA2, USB token": ("CA2",),
    "CA2, remote signing": ("CA2 RS",),
    "CA2, timestamps": ("Time Stamp CA2",),
    "CMC, USB token": ("CMC Certification Authority", "CMC-CA"),
    "CMC, remote signing": ("CMC-CA RS",),
    "E-CA": ("E-CA",),
    "EasyCA, USB token": ("EASYCA",),
    "EasyCA, remote signing": ("EASYCA REMOTE SIGNING",),
    "EFY-CA": ("EFY-CA", "EFY-CA SHA256 R1"),
    "FastCA": ("FastCA SHA-256", "FastCA SHA-256 R1"),
    "FPT, USB token": ("FPT Certification Authority", "FPT Certification Authority SHA256"),
    "FPT, remote signing": ("FPT Certification Authority RS", "FPT Certification Authority RS 2026"),
    "FPT, timestamps": ("FPT Certification Authority Timestamping",),
    "HILO": ("HILO-CA SHA-256", "T-VAN HILO"),
    "I-CA": ("I-CA", "I-CA SHA-256"),
    "Intrust, remote signing": ("IntrustCA Remote Signing",),
    "Intrust, timestamps": ("Intrust Time-Stamping Authority",),
    "LCS-CA": ("LCS-CA G1", "LCS-CA G2"),
    "Mắt Bão, USB token": ("MATBAO-CA",),
    "Mắt Bão, remote signing": ("MATBAO-CA RSS",),
    "MISA, USB token": ("MISA-CA", "MISA-CA SHA256"),
    "MISA, remote signing": ("MISA-CA RS",),
    "MK, USB token": ("MK CA - OneCA",),
    "MK, remote signing": ("MK CA - SmartCA",),
    "MobiFone": ("MOBIFONE CA",),
    "MobiFone, SIM": ("MOBIFONE CA SIMPKI",),
    "NC-CA": ("NC-CA SHA-256", "NC-CA SHA256"),
    "Newtel": ("NEWTEL-CA v2", "Newtel Certification Authority", "NEWTEL-CA SHA-256 v2"),
    "ONE-CA": ("ONE-CA SHA-256", "ONE-CA SHA-256 V2"),
    "SAFE-CA": ("SAFE-CA", "SAFE-CA SHA-256 2020", "SAFE-CA SHA-256 2024"),
    "SAVIS TrustCA, USB token": ("TrustCA G1", "TrustCA - SHA256", "TrustCA-G2 SHA256"),
    "SAVIS TrustCA, remote signing": ("SAVIS TrustCA RS", "Savis TrustCA QTSP 2.0"),
    "SAVIS TrustCA, timestamps": ("TrustCA Qualified Timestamping CA",),
    "SmartSign": ("SmartSign",),
    "Viettel, USB token": ("Viettel-CA", "Viettel-CA SHA-256", "Viettel-CA SHA2"),
    "Viettel, remote signing": ("Viettel-CA RS", "Viettel-CA RS 2026"),
    "Viettel, timestamps": ("Viettel-CA Timestamping",),
    "VNPAY, USB token": ("VNPAY-CA TOKEN",),
    "VNPAY, remote signing": ("VNPAY-CA RS",),
    "VNPAY, timestamps": ("VNPAY-CA TSA",),
    "VNPT, USB token": ("VNPT Certification Authority", "VNPT-CA SHA-256", "VNPT-CA SHA2"),
    "VNPT, remote signing": ("VNPT SmartCA RS", "VNPT SmartCA RS 2026"),
    "VNPT, timestamps": ("VNPT Certification Timestamping Authority",),
    "WINCA": ("WINCA",),
    "National CA, ERD": ("VIETNAM NATIONAL CA - ERD",),
    "National CA, LTA": ("VIETNAM NATIONAL CA - LTA",),
}
# Services whose last certificate ended without a new one at rootca.gov.vn, and that last day: no warning for these.
NO_NEW_ONE = {"SAVIS TrustCA, timestamps": dt.date(2026, 3, 3)}   # looked on 27/12/2026


def packaged(name: str) -> list[x509.Certificate]:
    return x509.load_pem_x509_certificates((certs.data_dir() / "certs/intermediates" / name).read_bytes())


def common_name(cert: x509.Certificate) -> str:
    return str(cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)[0].value).strip()


def ending(newest: dict[str, dt.date], today: dt.date) -> list[str]:
    """One line for each service whose newest certificate ends within WARN_DAYS, or has ended."""

    return [f"{service}: the newest certificate in the package ends on {last:%d/%m/%Y}. Look for a new one: make certs"
            for service, last in sorted(newest.items(), key=lambda item: item[1])
            if (last - today).days <= WARN_DAYS and NO_NEW_ONE.get(service) != last]


class PackagedCertificates(unittest.TestCase):
    def test_each_is_proved_by_a_packaged_root(self):
        roots = [x509.load_der_x509_certificate(root.certificate.dump()) for root in certs.roots()]
        for path in sorted((certs.data_dir() / "certs/intermediates").glob("*.pem")):
            for cert in packaged(path.name):
                with self.subTest(file=path.name, name=common_name(cert), serial=f"{cert.serial_number:X}"):
                    (root,) = [r for r in roots if r.subject == cert.issuer]
                    root.public_key().verify(cert.signature, cert.tbs_certificate_bytes, padding.PKCS1v15(),
                                             cert.signature_hash_algorithm)
                    self.assertTrue(cert.extensions.get_extension_for_class(x509.KeyUsage).value.key_cert_sign)

    def test_each_belongs_to_one_service(self):
        names = [name for service in SERVICES.values() for name in service]
        self.assertEqual(sorted(set(names)), sorted(names), "a name in two services")
        self.assertEqual({common_name(cert) for cert in packaged("neac-public-cas.pem")}, set(names))

    def test_the_warning_comes_60_days_before(self):
        last = dt.date(2027, 6, 15)
        self.assertEqual([], ending({"WINCA": last}, last - dt.timedelta(days=61)))
        for days in (60, 0, -1):
            (line,) = ending({"WINCA": last}, last - dt.timedelta(days=days))
            self.assertIn("WINCA: the newest certificate in the package ends on 15/06/2027", line)
        service, ended = next(iter(NO_NEW_ONE.items()))
        self.assertEqual([], ending({service: ended}, ended))
        self.assertEqual(1, len(ending({service: last}, last)), "a new one of that service is watched again")

    def test_warn_the_project(self):
        """Prints, never fails: this suite also runs while Launchpad builds the package, on any day."""

        ends = {}
        for cert in packaged("neac-public-cas.pem"):
            ends.setdefault(common_name(cert), []).append(cert.not_valid_after.date())
        newest = {service: max(day for name in names for day in ends.get(name, [dt.date.min]))
                  for service, names in SERVICES.items()}
        for line in ending(newest, dt.date.today()):
            print(f"\n::warning file=packages/caramos-ky-so/README.md::caramos-ky-so: {line}", flush=True)


class AfterTheEnd(unittest.TestCase):
    """A service whose old certificate ended 20 days ago and which goes on under the same name, as MISA-CA RS does."""

    @classmethod
    def setUpClass(cls):
        def day(days):
            return NOW + dt.timedelta(days=days)

        cls.root = make_ca("Gốc thử nghiệm", not_before=day(-3000))
        cls.old = make_ca("CA ký số thử nghiệm", cls.root, day(-1800), day(-20))
        cls.new = make_ca("CA ký số thử nghiệm", cls.root, day(-200), day(1600))
        cls.person_old = issue(cls.old, "Nguyễn Văn An", not_before=day(-400), not_after=day(-20))
        cls.outlives = issue(cls.old, "Lê Văn Cường", not_before=day(-400), not_after=day(300))
        cls.person_new = issue(cls.new, "Trần Thị Bích", not_before=day(-100), not_after=day(300))
        cls.tsa = issue(cls.old, "Máy chủ dấu thời gian thử", tsa=True, not_before=day(-400), not_after=day(-20))

    def report(self, person, days_ago, embed=(), known=None, timestamp=False):
        """Sign days_ago, with the certificates in embed inside the PDF; check today with known in the package."""

        from pyhanko.sign.signers import SimpleSigner, pdf_signer
        from pyhanko.sign.timestamps import DummyTimeStamper
        from pyhanko_certvalidator.registry import SimpleCertificateStore

        moment = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days_ago)

        class Then(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return moment.astimezone(tz)

        def store(issued):
            return SimpleCertificateStore.from_certs([one.asn1 for one in issued])

        source = Path(tempfile.mkdtemp()) / "hop-dong.pdf"
        source.write_bytes(minimal_pdf())
        signer = SimpleSigner(signing_cert=person.asn1, signing_key=person.asn1_key, cert_registry=store(embed))
        stamper = DummyTimeStamper(tsa_cert=self.tsa.asn1, tsa_key=self.tsa.asn1_key, certs_to_embed=store([self.old]),
                                   fixed_dt=moment) if timestamp else None
        with mock.patch.object(pdf_signer, "datetime", Then):
            signed = sign.sign_file(signer, source, sign.SignOptions(visible=False), timestamper=stamper)
        known = (self.old, self.new) if known is None else known
        (only,) = verify.check_file(signed, trust_roots=[self.root.asn1],
                                    other_certs=[one.asn1 for one in known]).signatures
        return only

    def test_signed_while_it_was_valid_stays_good(self):
        for embed in ((), (self.old,)):
            for timestamp in (False, True):
                with self.subTest(embedded=bool(embed), timestamp=timestamp):
                    only = self.report(self.person_old, 60, embed, timestamp=timestamp)
                    self.assertTrue(wording.is_good(only), only.details)
                    self.assertTrue(only.cert_valid_at_signing)
                    self.assertEqual("Intact, and the certificate leads to a Vietnamese root.", wording.verdict(only))
                    self.assertEqual([], [row for row in wording.rows(only) if row[2]], "no alarm in any line")
                    self.assertEqual(True if timestamp else None, only.timestamp_ok)

    def test_signed_after_the_end_is_not_good(self):
        for person in (self.person_old, self.outlives):   # the person's own ended too, or only the service's
            only = self.report(person, 0, (self.old,))
            self.assertTrue(only.intact)
            self.assertFalse(wording.is_good(only))
        self.assertIn(("Validity when signed", "The certificate was not valid when the document was signed.", True),
                      wording.rows(self.report(self.person_old, 0, (self.old,))))

    def test_the_new_certificate_has_to_be_known_or_in_the_file(self):
        self.assertTrue(wording.is_good(self.report(self.person_new, 0)))
        self.assertTrue(wording.is_good(self.report(self.person_new, 0, (self.new,), known=(self.old,))))
        self.assertFalse(wording.is_good(self.report(self.person_new, 0, known=(self.old,))),
                         "why a new certificate of a service goes into the package")

    def test_signing_takes_the_right_one_of_two_with_the_same_name(self):
        pool = [self.old.asn1, self.new.asn1, self.root.asn1]
        for person, above in ((self.person_new, self.new), (self.person_old, self.old)):
            self.assertEqual([above.asn1.dump(), self.root.asn1.dump()],
                             [cert.dump() for cert in build_chain(person.asn1, pool)])


if __name__ == "__main__":
    unittest.main()
