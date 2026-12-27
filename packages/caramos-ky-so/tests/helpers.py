"""Test material made on the fly: a test CA, signer and timestamp certificates, small PDF files, and a fake PyKCS11
module whose "token" signs with a software key. Nothing here touches a real token or the network."""

from __future__ import annotations

import datetime as dt
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "usr/lib/python3/dist-packages"))

import caramos_ky_so  # noqa: E402

caramos_ky_so.use_vendored()

from asn1crypto import keys as asn1_keys  # noqa: E402
from asn1crypto import x509 as asn1_x509  # noqa: E402
from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import padding, rsa  # noqa: E402
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID  # noqa: E402

NOW = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def _name(cn: str, org: str = "Phòng thử nghiệm") -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, "VN"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, org),
                      x509.NameAttribute(NameOID.COMMON_NAME, cn)])


class Issued:
    def __init__(self, key, cert):
        self.key = key
        self.cert = cert

    @property
    def asn1(self) -> asn1_x509.Certificate:
        return asn1_x509.Certificate.load(self.cert.public_bytes(serialization.Encoding.DER))

    @property
    def asn1_key(self) -> asn1_keys.PrivateKeyInfo:
        return asn1_keys.PrivateKeyInfo.load(self.key.private_bytes(
            serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    @property
    def der(self) -> bytes:
        return self.cert.public_bytes(serialization.Encoding.DER)


def make_ca(cn: str = "CA thử nghiệm", parent: Issued | None = None, not_before: dt.datetime | None = None,
            not_after: dt.datetime | None = None) -> Issued:
    """A root, or with a parent the CA of a signing service below that root."""

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = _name(cn)
    above = parent.key if parent else key
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(parent.cert.subject if parent else name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(not_before or NOW - dt.timedelta(days=30))
            .not_valid_after(not_after or NOW + dt.timedelta(days=3650))
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(above.public_key()), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                         crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(above, hashes.SHA256()))
    return Issued(key, cert)


def issue(ca: Issued, cn: str, org: str = "Công ty thử nghiệm", tsa: bool = False,
          not_before: dt.datetime | None = None, not_after: dt.datetime | None = None,
          key_usage: str = "both") -> Issued:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    builder = (x509.CertificateBuilder().subject_name(_name(cn, org)).issuer_name(ca.cert.subject)
               .public_key(key.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(not_before or NOW - dt.timedelta(days=10))
               .not_valid_after(not_after or NOW + dt.timedelta(days=365))
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.key.public_key()),
                              critical=False)
               .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False))
    if tsa:
        builder = builder.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.TIME_STAMPING]), critical=True)
        usage = dict(digital_signature=True, content_commitment=False)
    else:
        usage = {"both": dict(digital_signature=True, content_commitment=True),
                 "digital_signature": dict(digital_signature=True, content_commitment=False)}[key_usage]
    builder = builder.add_extension(x509.KeyUsage(key_encipherment=False, data_encipherment=False,
                                                  key_agreement=False, key_cert_sign=False, crl_sign=False,
                                                  encipher_only=False, decipher_only=False, **usage), critical=True)
    return Issued(key, builder.sign(ca.key, hashes.SHA256()))


def minimal_pdf(text: str = "Xin chao") -> bytes:
    content = f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(out)


def simple_signer(issued: Issued, ca: Issued):
    from pyhanko.sign.signers import SimpleSigner
    from pyhanko_certvalidator.registry import SimpleCertificateStore

    return SimpleSigner(signing_cert=issued.asn1, signing_key=issued.asn1_key,
                        cert_registry=SimpleCertificateStore.from_certs([ca.asn1]))


def dummy_timestamper(tsa: Issued, ca: Issued):
    from pyhanko.sign.timestamps import DummyTimeStamper
    from pyhanko_certvalidator.registry import SimpleCertificateStore

    return DummyTimeStamper(tsa_cert=tsa.asn1, tsa_key=tsa.asn1_key,
                            certs_to_embed=SimpleCertificateStore.from_certs([ca.asn1]))


# A fake PyKCS11: one token whose private key is a software RSA key.
CKR_PIN_INCORRECT = 0xA0
CKR_MECHANISM_INVALID = 0x70


class FakeError(Exception):
    def __init__(self, value):
        super().__init__(f"CKR {value:#x}")
        self.value = value


class FakeSession:
    def __init__(self, token):
        self.token = token
        self.logins = []
        self.signed = []

    def login(self, pin):
        self.logins.append(pin)
        if pin != self.token.pin:
            self.token.flags |= 0x00010000  # CKF_USER_PIN_COUNT_LOW
            raise FakeError(CKR_PIN_INCORRECT)

    def logout(self):
        pass

    def closeSession(self):
        pass

    def findObjects(self, template):
        kind = dict(template).get("CKA_CLASS")
        if kind == "CKO_PRIVATE_KEY":
            return ["key"]
        if kind == "CKO_CERTIFICATE":
            return ["cert"]
        return []

    def getAttributeValue(self, obj, attrs):
        values = {"CKA_VALUE": list(self.token.issued.der), "CKA_ID": [1], "CKA_LABEL": "Chứng thư"}
        return [values.get(attr) for attr in attrs]

    def sign(self, key, data, mechanism):
        if mechanism.name in self.token.refuse:
            raise FakeError(CKR_MECHANISM_INVALID)
        self.signed.append(mechanism.name)
        private = self.token.issued.key
        if mechanism.name == "CKM_SHA256_RSA_PKCS":
            return list(private.sign(data, padding.PKCS1v15(), hashes.SHA256()))
        if mechanism.name == "CKM_RSA_PKCS":  # data is a DigestInfo; sign it raw with PKCS#1 v1.5 padding
            from cryptography.hazmat.primitives.asymmetric.utils import Prehashed
            from asn1crypto import algos
            info = algos.DigestInfo.load(data)
            return list(private.sign(info["digest"].native, padding.PKCS1v15(), Prehashed(hashes.SHA256())))
        raise FakeError(CKR_MECHANISM_INVALID)


class FakeToken:
    def __init__(self, issued, pin="123456", refuse=()):
        self.issued = issued
        self.pin = pin
        self.flags = 0x00000004  # CKF_LOGIN_REQUIRED
        self.refuse = set(refuse)
        self.sessions = []
        self.unreadable_slots = ()
        # Slots OpenSC 0.25 leaves out of getSlotList(tokenPresent=True) although their flags say a token is in
        # them (a card it cannot read), and reader slots with no card at all.
        self.hidden_present_slots = ()
        self.empty_slots = ()


def fake_pykcs11(token: FakeToken) -> types.ModuleType:
    module = types.ModuleType("PyKCS11")

    class Mechanism:
        def __init__(self, name, param):
            self.name = name

    class Info:
        def __init__(self):
            self.serialNumber = "SERIAL1"
            self.label = "Token thử"
            self.manufacturerID = "SoftHSM project"
            self.model = "SoftHSM v2"
            self.flags = token.flags

    class Lib:
        def load(self, path):
            self.path = path

        def getSlotList(self, tokenPresent=True):
            listed = [0] + list(token.unreadable_slots)
            if tokenPresent:
                return listed
            return listed + list(token.hidden_present_slots) + list(token.empty_slots)

        def getSlotInfo(self, slot):
            info = types.SimpleNamespace()
            info.flags = 0x6 if slot in token.empty_slots else 0x7  # CKF_HW_SLOT | CKF_REMOVABLE_DEVICE (| TOKEN_PRESENT)
            return info

        def getTokenInfo(self, slot):
            if slot in token.hidden_present_slots:
                raise FakeError(0xE1)  # CKR_TOKEN_NOT_RECOGNIZED
            return Info()

        def openSession(self, slot, flags=0):
            if slot in token.unreadable_slots:
                raise FakeError(0xE1)  # CKR_TOKEN_NOT_RECOGNIZED: SoftHSM's free slot
            session = FakeSession(token)
            token.sessions.append(session)
            return session

    module.PyKCS11Lib = Lib
    module.PyKCS11Error = FakeError
    module.Mechanism = Mechanism
    for name in ("CKA_CLASS", "CKA_ID", "CKA_VALUE", "CKA_LABEL", "CKO_PRIVATE_KEY", "CKO_CERTIFICATE",
                 "CKM_SHA256_RSA_PKCS", "CKM_SHA384_RSA_PKCS", "CKM_SHA512_RSA_PKCS", "CKM_RSA_PKCS", "CKM_ECDSA"):
        setattr(module, name, name)
    module.CKF_SERIAL_SESSION = 4
    module.CKF_TOKEN_PRESENT = 1
    return module
