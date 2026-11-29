"""A pyHanko signer whose private key stays on the token: pyHanko builds the PDF signature (CMS), and the token
signs the hash through python3-pykcs11.

Only the raw signature happens on the token. RSA keys use CKM_SHA256_RSA_PKCS (or the SHA-384/512 variant), with a
fallback to CKM_RSA_PKCS on a DigestInfo for tokens that only know the raw mechanism; EC keys use CKM_ECDSA on the
digest."""

from __future__ import annotations

import hashlib
from typing import Iterable

from . import use_vendored

use_vendored()
from asn1crypto import algos, x509  # noqa: E402
from pyhanko.sign.signers.pdf_cms import Signer  # noqa: E402
from pyhanko_certvalidator.registry import SimpleCertificateStore  # noqa: E402

RSA_MECHANISMS = {"sha256": "CKM_SHA256_RSA_PKCS", "sha384": "CKM_SHA384_RSA_PKCS", "sha512": "CKM_SHA512_RSA_PKCS"}
# CKR codes after which the raw mechanism is worth a try.
MECHANISM_UNSUPPORTED = {0x70, 0x71, 0x54}  # CKR_MECHANISM_INVALID, CKR_MECHANISM_PARAM_INVALID, CKR_FUNCTION_NOT_SUPPORTED


def build_chain(cert: x509.Certificate, pool: Iterable[x509.Certificate]) -> list[x509.Certificate]:
    """The CA certificates above cert, found by name in pool (token certificates and the bundled ones). The PDF
    then carries the whole chain, so checkers that do not fetch can still build it."""

    by_subject: dict[bytes, list[x509.Certificate]] = {}
    for candidate in pool:
        by_subject.setdefault(candidate.subject.dump(), []).append(candidate)
    chain, current, seen = [], cert, {cert.dump()}
    while current.issuer.dump() != current.subject.dump():
        issuers = [c for c in by_subject.get(current.issuer.dump(), []) if c.dump() not in seen]
        if not issuers:
            break
        # Prefer the issuer whose key identifier matches the authority key identifier.
        aki = current.authority_key_identifier
        issuer = next((c for c in issuers if aki and c.key_identifier == aki), issuers[0])
        chain.append(issuer)
        seen.add(issuer.dump())
        current = issuer
    return chain


class TokenSigner(Signer):
    def __init__(self, session, key_handle, signing_cert: x509.Certificate, chain: Iterable[x509.Certificate],
                 pkcs11_module):
        self._session = session
        self._key = key_handle
        self._p11 = pkcs11_module
        public_key = signing_cert.public_key
        self._key_type = public_key.algorithm  # 'rsa' or 'ec'
        if self._key_type == "rsa":
            self._placeholder = public_key.bit_size // 8
            mechanism = algos.SignedDigestAlgorithm({"algorithm": "sha256_rsa"})
        elif self._key_type == "ec":
            self._placeholder = 2 * ((public_key.bit_size + 7) // 8) + 9
            mechanism = algos.SignedDigestAlgorithm({"algorithm": "sha256_ecdsa"})
        else:
            raise ValueError(f"unsupported key type {self._key_type}")
        registry = SimpleCertificateStore.from_certs([signing_cert, *chain])
        super().__init__(signing_cert=signing_cert, cert_registry=registry, signature_mechanism=mechanism,
                         embed_roots=True)

    def _mechanism(self, name: str):
        return self._p11.Mechanism(getattr(self._p11, name), None)

    def sign_digest_input(self, data: bytes, digest_algorithm: str) -> bytes:
        p11 = self._p11
        if self._key_type == "rsa":
            try:
                return bytes(self._session.sign(self._key, data, self._mechanism(RSA_MECHANISMS[digest_algorithm])))
            except p11.PyKCS11Error as error:
                if error.value not in MECHANISM_UNSUPPORTED:
                    raise
            digest = hashlib.new(digest_algorithm, data).digest()
            info = algos.DigestInfo({"digest_algorithm": {"algorithm": digest_algorithm}, "digest": digest}).dump()
            return bytes(self._session.sign(self._key, info, self._mechanism("CKM_RSA_PKCS")))
        digest = hashlib.new(digest_algorithm, data).digest()
        raw = bytes(self._session.sign(self._key, digest, self._mechanism("CKM_ECDSA")))
        return algos.DSASignature.from_p1363(raw).dump()

    async def async_sign_raw(self, data: bytes, digest_algorithm: str, dry_run=False) -> bytes:
        if dry_run:
            return bytes(self._placeholder)
        return self.sign_digest_input(data, digest_algorithm)
