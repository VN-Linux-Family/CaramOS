#!/usr/bin/python3 -I
"""Rebuild usr/share/caramos-ky-so/certs from the official sources (maintainers only; needs the internet).

  python3 -I tools/fetch-certs.py [--out usr/share/caramos-ky-so/certs]

Roots come only from the two issuers' own sites:
- NEAC, the national root of public signatures: https://rootca.gov.vn/templates/rootca.html lists them;
- Ban Cơ yếu Chính phủ, the root of official-duty signatures: https://dichvucong.ca.gov.vn, "Chứng thư số và CRL".

Intermediates (the CA certificates of the licensed providers and Ban Cơ yếu's sub-CAs) only help to build a path
offline; they are never trusted on their own. They come from NEAC's page of each public CA, Ban Cơ yếu's list, and
the CA certificates embedded in Ban Cơ yếu's own installer CACertUtil (read as bytes, never run), which also serves
as a second source for the roots it contains.

Nothing here goes into the system's TLS trust store: the files are read only by caramos_ky_so.certs."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, pkcs7

NEAC = "https://rootca.gov.vn"
VGCA_LIST = "https://dichvucong.ca.gov.vn/api/tainguyen/findbymanhom/CRL"
VGCA_FILE = "https://dichvucong.ca.gov.vn/api/tainguyen/download/{}"
VGCA_CACERTUTIL = VGCA_FILE.format("bndpde72eed47ecd4760bb821f40ab501131")

# file name, source URL (NEAC's .p7b/.crt or a Ban Cơ yếu file id), Vietnamese and English names for the window.
ROOTS = [
    ("neac-mic-sha1.pem", f"{NEAC}/crt/micnrca.crt",
     "Chứng thư gốc quốc gia (MIC, SHA-1)", "Vietnam national root (MIC, SHA-1)"),
    ("neac-sha256.pem", f"{NEAC}/crt/vnrca256.p7b",
     "Chứng thư gốc quốc gia (SHA-256)", "Vietnam national root (SHA-256)"),
    ("neac-g3.pem", f"{NEAC}/crt/vnrca-g3.p7b",
     "Chứng thư gốc quốc gia G3", "Vietnam national root G3"),
    ("neac-usbtoken.pem", f"{NEAC}/crt/vnrca-usbtoken.p7b",
     "Chứng thư gốc quốc gia cho USB token", "Vietnam national root for USB tokens"),
    ("neac-remote-signing.pem", f"{NEAC}/crt/vnrca-rs.p7b",
     "Chứng thư gốc quốc gia cho ký số từ xa", "Vietnam national root for remote signing"),
    ("neac-mobile-pki.pem", f"{NEAC}/crt/vnrca-mobilepki.p7b",
     "Chứng thư gốc quốc gia cho SIM ký số", "Vietnam national root for signing SIMs"),
    ("neac-tsa.pem", f"{NEAC}/crt/vnrca-tsa.p7b",
     "Chứng thư gốc quốc gia cho dấu thời gian", "Vietnam national root for timestamps"),
    ("neac-ema.pem", f"{NEAC}/crt/vnrca-ema.p7b",
     "Chứng thư gốc quốc gia EMA", "Vietnam national root EMA"),
    ("vgca-g1.pem", VGCA_FILE.format("bndp344ea56bba2d4bb09ba001ae90339de1"),
     "Ban Cơ yếu Chính phủ (G1)", "Government Cipher Committee (G1)"),
    ("vgca-g2.pem", VGCA_FILE.format("bndpcaeb9903b59f404facd03035d2c0d8c3"),
     "Ban Cơ yếu Chính phủ (G2)", "Government Cipher Committee (G2)"),
]
NEAC_EXTRA_INTERMEDIATES = [f"{NEAC}/crt/vnca-erd.p7b", f"{NEAC}/crt/vnca-lta.p7b"]
NEAC_CA_PAGES = [
    "bkavca", "fptca", "viettelca", "vnptca", "ca2", "safeca", "smartsign", "newtelca", "efyca", "trustca",
    "misa-ca", "nc-ca", "lcs-ca", "cmc-ca", "easyca", "FastCA", "I-CA", "Hilo-CA", "ONE-CA", "WINCA", "MATBAO-CA",
    "E-CA", "Mobifone_CA", "VNPAY-CA", "IntrustCA", "MKCA",
]


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url.replace(" ", "%20"), headers={"User-Agent": "caramos-ky-so fetch-certs"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def certificates(raw: bytes) -> list[x509.Certificate]:
    for loader in (pkcs7.load_der_pkcs7_certificates, pkcs7.load_pem_pkcs7_certificates):
        try:
            return list(loader(raw))
        except Exception:
            pass
    for loader in (x509.load_der_x509_certificate, x509.load_pem_x509_certificate):
        try:
            return [loader(raw)]
        except Exception:
            pass
    raise ValueError("no certificate in the file")


def embedded_certificates(blob: bytes) -> list[x509.Certificate]:
    """DER certificates found anywhere in a binary, without running it."""

    found, at = {}, 0
    while (at := blob.find(b"\x30\x82", at)) >= 0:
        size = int.from_bytes(blob[at + 2:at + 4], "big") + 4
        if blob[at + 4:at + 6] == b"\x30\x82":
            try:
                cert = x509.load_der_x509_certificate(blob[at:at + size])
                found[sha256(cert)] = cert
            except Exception:
                pass
        at += 2
    return list(found.values())


def sha256(cert: x509.Certificate) -> str:
    return hashlib.sha256(cert.public_bytes(Encoding.DER)).hexdigest().upper()


def is_ca(cert: x509.Certificate) -> bool:
    try:
        return cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    except x509.ExtensionNotFound:
        return False


def common_name(name: x509.Name) -> str:
    values = name.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
    return str(values[0].value) if values else name.rfc4514_string()


def pem(certs: list[x509.Certificate]) -> str:
    return "".join(c.public_bytes(Encoding.PEM).decode() for c in sorted(certs, key=sha256))


# Timestamp-only anchors: the roots of the international timestamp servers the app uses (tsa.py). Never signer trust.
TSA_ROOTS = [
    ("digicert-trusted-root-g4.pem", "http://cacerts.digicert.com/DigiCertTrustedRootG4.crt"),
    ("sectigo-time-stamping-root-r46.pem", "http://crt.sectigo.com/SectigoPublicTimeStampingRootR46.p7c"),
    ("usertrust-rsa.pem", "http://crt.sectigo.com/USERTrustRSACertificationAuthority.crt"),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "usr/share/caramos-ky-so/certs"))
    out = Path(parser.parse_args().out)
    today = datetime.date.today().isoformat()
    (out / "roots").mkdir(parents=True, exist_ok=True)
    (out / "intermediates").mkdir(parents=True, exist_ok=True)

    installer = zipfile.ZipFile(io.BytesIO(fetch(VGCA_CACERTUTIL)))
    exe = next(n for n in installer.namelist() if n.lower().endswith(".exe"))
    second_source = {sha256(c): c for c in embedded_certificates(installer.read(exe))}

    sources: dict = {"fetched": today, "roots": [], "intermediates": []}
    roots: dict[str, x509.Certificate] = {}
    for file_name, url, name_vi, name_en in ROOTS:
        self_signed = [c for c in certificates(fetch(url)) if c.issuer == c.subject]
        if len(self_signed) != 1:
            raise SystemExit(f"{url}: expected one self-signed certificate, found {len(self_signed)}")
        cert = self_signed[0]
        (out / "roots" / file_name).write_text(pem([cert]))
        roots[sha256(cert)] = cert
        sources["roots"].append({
            "file": file_name, "name_vi": name_vi, "name_en": name_en, "subject": cert.subject.rfc4514_string(),
            "sha256": sha256(cert), "not_after": cert.not_valid_after.date().isoformat(), "url": url,
            "fetched": today,
            "second_source": f"{VGCA_CACERTUTIL} ({exe}, same SHA-256)" if sha256(cert) in second_source else None,
        })
        print(f"root  {file_name:24} {sha256(cert)[:16]}  {common_name(cert.subject)}")

    def keep(certs: list[x509.Certificate]) -> list[x509.Certificate]:
        return [c for c in certs if c.issuer != c.subject and sha256(c) not in roots]

    neac: dict[str, x509.Certificate] = {}
    urls = list(NEAC_EXTRA_INTERMEDIATES)
    for page in NEAC_CA_PAGES:
        html = fetch(f"{NEAC}/templates/{page}.html").decode("utf-8", "replace")
        urls += re.findall(r'href="([^"]+\.(?:p7b|crt|cer))"', html, re.I)
    for url in sorted(set(urls)):
        for cert in keep(certificates(fetch(url))):
            neac[sha256(cert)] = cert
    vgca: dict[str, x509.Certificate] = {}
    for row in json.loads(fetch(VGCA_LIST))["rows"]:
        for cert in keep(certificates(fetch(VGCA_FILE.format(row["_id"])))):
            vgca[sha256(cert)] = cert
    # The installer's CA certificates (never its other certificates, such as a person's code-signing one).
    installer_cas = {fp: c for fp, c in second_source.items() if is_ca(c) and c.issuer != c.subject
                     and fp not in neac and fp not in vgca}

    for file_name, bundle, origin in [
        ("neac-public-cas.pem", neac, f"{NEAC}/templates/<CA>.html (.p7b links) and {', '.join(NEAC_EXTRA_INTERMEDIATES)}"),
        ("vgca-sub-cas.pem", vgca, f"{VGCA_LIST} (download/<id>)"),
        ("vgca-cacertutil-cas.pem", installer_cas, f"{VGCA_CACERTUTIL} ({exe}, CA certificates read as bytes)"),
    ]:
        (out / "intermediates" / file_name).write_text(pem(list(bundle.values())))
        sources["intermediates"].append({"file": file_name, "count": len(bundle), "source": origin, "fetched": today})
        print(f"inter {file_name:24} {len(bundle)} certificates")
    (out / "tsa-roots").mkdir(parents=True, exist_ok=True)
    sources["tsa_roots"] = []
    for file_name, url in TSA_ROOTS:
        cert = next(c for c in certificates(fetch(url)) if c.issuer == c.subject)
        (out / "tsa-roots" / file_name).write_text(pem([cert]))
        sources["tsa_roots"].append({
            "file": file_name, "name": common_name(cert.subject), "subject": cert.subject.rfc4514_string(),
            "sha256": sha256(cert), "not_after": cert.not_valid_after.date().isoformat(), "url": url,
            "fetched": today, "use": "timestamps only, never a signer's trust"})
        print(f"tsa   {file_name:24} {sha256(cert)[:16]}  {common_name(cert.subject)}")
    (out / "sources.json").write_text(json.dumps(sources, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
