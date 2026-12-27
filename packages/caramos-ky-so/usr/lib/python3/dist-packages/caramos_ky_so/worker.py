"""Sign in a child process (python3 -m caramos_ky_so.worker), so a vendor PKCS#11 library cannot take the window down.

The window writes one JSON request on stdin, with the PIN in it (never on the command line, never in a file, never
logged), and reads one JSON event per line on stdout:

  {"event": "pin_incorrect", "state": "count_low" | "final_try" | "locked" | null}
  {"event": "pin_locked"}
  {"event": "signing", "index": 1, "total": 2, "file": "..."}
  {"event": "signed", "file": "...", "output": "..."}
  {"event": "error", "code": "...", "message": "...", "file": "..."}
  {"event": "done", "signed": [["in", "out"], ...]}

There is exactly one login: a wrong PIN stops everything at once, before a second try can bring the token closer to
locking, and the token's PIN flags are read again for the window. All files are signed in that one session; the
first error stops the batch."""

from __future__ import annotations

import base64
import errno
import json
import sys
from pathlib import Path
from typing import Callable, Optional

from . import use_vendored
from .pkcs11 import has_pin_pad, pin_state

CKR_PIN_INCORRECT = 0xA0
CKR_PIN_INVALID = 0xA1
CKR_PIN_LEN_RANGE = 0xA2
CKR_PIN_EXPIRED = 0xA3
CKR_PIN_LOCKED = 0xA4
CKR_USER_ALREADY_LOGGED_IN = 0x100
# What a token that was pulled out, or a reader that stopped answering, says: CKR_GENERAL_ERROR (OpenSC, at the PIN),
# CKR_DEVICE_ERROR, CKR_DEVICE_REMOVED, CKR_SESSION_CLOSED, CKR_SESSION_HANDLE_INVALID, CKR_TOKEN_NOT_PRESENT. The window
# said "CKR_GENERAL_ERROR" in its details (lab-20).
TOKEN_GONE = frozenset((0x05, 0x30, 0x32, 0xB0, 0xB3, 0xE0))


def emit(event: dict, out=None) -> None:
    out = out or sys.stdout
    out.write(json.dumps(event, ensure_ascii=False) + "\n")
    out.flush()


def login_once(session, pin: Optional[str], read_flags: Callable[[], int], error_type) -> Optional[dict]:
    """Log in with one try. None when logged in, else the event to report."""

    try:
        session.login(pin)
        return None
    except error_type as error:
        code = getattr(error, "value", None)
        if code == CKR_USER_ALREADY_LOGGED_IN:
            return None
        if code in (CKR_PIN_INCORRECT, CKR_PIN_INVALID, CKR_PIN_LEN_RANGE):
            try:
                state = pin_state(read_flags())
            except Exception:
                state = None
            return {"event": "pin_incorrect", "state": state}
        if code == CKR_PIN_LOCKED:
            return {"event": "pin_locked"}
        if code == CKR_PIN_EXPIRED:
            return {"event": "error", "code": "pin_expired", "message": str(error)}
        if code in TOKEN_GONE:
            return {"event": "error", "code": "token_gone", "message": ""}
        return {"event": "error", "code": "login", "message": str(error)}


def failure(error: Exception, source: Path) -> dict:
    """The event for a file that was not signed: a code the window explains in plain words, the detail kept."""

    code = "sign"
    if getattr(error, "value", None) in TOKEN_GONE or getattr(error.__cause__, "value", None) in TOKEN_GONE:
        return {"event": "error", "code": "token_gone", "message": "", "file": str(source)}
    if error.__class__.__name__ in ("EncryptedPdf", "PdfKeyNotAvailableError"):
        code = "encrypted"
    elif isinstance(error, OSError) and error.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        code = "not_writable"
    return {"event": "error", "code": code, "message": f"{error.__class__.__name__}: {error}", "file": str(source)}


def find_slot(lib, serial: str, label: str):
    for slot in lib.getSlotList(tokenPresent=True):
        info = lib.getTokenInfo(slot)
        if info.serialNumber.strip() == serial.strip() and info.label.strip() == label.strip():
            return slot, info
    return None, None


def find_key(session, p11, key_id: bytes):
    template = [(p11.CKA_CLASS, p11.CKO_PRIVATE_KEY)]
    if key_id:
        template.append((p11.CKA_ID, key_id))
    keys = session.findObjects(template)
    return keys[0] if keys else None


def token_chain_certs(session, p11) -> list[bytes]:
    found = []
    for obj in session.findObjects([(p11.CKA_CLASS, p11.CKO_CERTIFICATE)]):
        value = session.getAttributeValue(obj, [p11.CKA_VALUE])[0]
        if value:
            found.append(bytes(value))
    return found


def run(request: dict, out=None) -> int:
    use_vendored()
    import PyKCS11 as p11
    from asn1crypto import x509

    from . import certs, sign, signer

    pin = request.pop("pin", None)
    lib = p11.PyKCS11Lib()
    try:
        lib.load(request["module"])
        slot, info = find_slot(lib, request["serial"], request["label"])
        if slot is None:
            emit({"event": "error", "code": "token_gone", "message": ""}, out)
            return 1
        session = lib.openSession(slot, p11.CKF_SERIAL_SESSION)
    except p11.PyKCS11Error as error:
        if getattr(error, "value", None) in TOKEN_GONE:
            emit({"event": "error", "code": "token_gone", "message": ""}, out)
        else:
            emit({"event": "error", "code": "token", "message": str(error)}, out)
        return 1
    try:
        if has_pin_pad(int(info.flags)):
            pin = None  # the reader's own keypad asks for it
        problem = login_once(session, pin, lambda: int(lib.getTokenInfo(slot).flags), p11.PyKCS11Error)
        pin = None
        if problem is not None:
            emit(problem, out)
            return 1
        key = find_key(session, p11, bytes.fromhex(request.get("key_id", "")))
        if key is None:
            emit({"event": "error", "code": "no_key", "message": "no private key for this certificate"}, out)
            return 1
        cert = x509.Certificate.load(base64.b64decode(request["cert_der_b64"]))
        pool = [x509.Certificate.load(der) for der in token_chain_certs(session, p11)]
        pool += list(certs.intermediates()) + [root.certificate for root in certs.roots()]
        token_signer = signer.TokenSigner(session, key, cert, signer.build_chain(cert, pool), p11)
        options = sign.SignOptions(**request.get("options", {}))
        timestamper = sign.timestamper_for(options.tsa_url)
        done = []
        files = [Path(f) for f in request.get("files", [])]
        for index, source in enumerate(files, start=1):
            emit({"event": "signing", "index": index, "total": len(files), "file": str(source)}, out)
            try:
                output = sign.sign_file(token_signer, source, options, timestamper)
            except Exception as error:
                emit(failure(error, source), out)
                break
            done.append([str(source), str(output)])
            emit({"event": "signed", "file": str(source), "output": str(output)}, out)
        emit({"event": "done", "signed": done}, out)
        return 0 if len(done) == len(files) else 1
    finally:
        try:
            session.logout()
        except Exception:
            pass
        try:
            session.closeSession()
        except Exception:
            pass


def main() -> int:
    try:
        request = json.loads(sys.stdin.readline())
    except ValueError:
        emit({"event": "error", "code": "request", "message": "bad request"})
        return 2
    try:
        return run(request)
    except Exception as error:  # report it without the request (which held the PIN)
        emit({"event": "error", "code": "internal", "message": f"{error.__class__.__name__}: {error}"})
        return 1


if __name__ == "__main__":
    sys.exit(main())
