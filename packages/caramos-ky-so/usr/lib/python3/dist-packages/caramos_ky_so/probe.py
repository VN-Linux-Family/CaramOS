"""List the tokens and certificates of one PKCS#11 library, in a child process (python3 -m caramos_ky_so.probe LIB).

It prints one JSON object on stdout: {"module": ..., "slots": [...]} or {"module": ..., "error": ...}. It never logs
in, so no PIN is involved and no PIN counter can move; certificates are public objects. The window runs it with a
time limit, because a vendor library can hang."""

from __future__ import annotations

import base64
import json
import sys

from .pkcs11 import describe_certificate


def probe(module: str) -> dict:
    import PyKCS11

    lib = PyKCS11.PyKCS11Lib()
    lib.load(module)
    slots, skipped = [], []
    for slot in lib.getSlotList(tokenPresent=True):
        # One slot the library cannot read (an empty SoftHSM slot, a card of another maker in a second reader) must
        # not hide the tokens in the other slots.
        try:
            info = lib.getTokenInfo(slot)
            session = lib.openSession(slot, PyKCS11.CKF_SERIAL_SESSION)
        except PyKCS11.PyKCS11Error as error:
            skipped.append({"slot": int(slot), "error": str(error)})
            continue
        entry = {
            "slot": int(slot),
            "label": info.label.strip(),
            "serial": info.serialNumber.strip(),
            "manufacturer": info.manufacturerID.strip(),
            "model": info.model.strip(),
            "flags": int(info.flags),
            "certs": [],
        }
        try:
            for obj in session.findObjects([(PyKCS11.CKA_CLASS, PyKCS11.CKO_CERTIFICATE)]):
                try:
                    value, key_id, label = session.getAttributeValue(
                        obj, [PyKCS11.CKA_VALUE, PyKCS11.CKA_ID, PyKCS11.CKA_LABEL])
                    der = bytes(value or b"")
                    facts = describe_certificate(der)
                except Exception:  # an object the library will not give, or not an X.509 certificate we can read
                    continue
                entry["certs"].append({
                    "der_b64": base64.b64encode(der).decode(),
                    "key_id": bytes(key_id or b"").hex(),
                    "label": label if isinstance(label, str) else bytes(label or b"").decode("utf-8", "replace"),
                    **facts,
                })
        except PyKCS11.PyKCS11Error as error:
            skipped.append({"slot": int(slot), "error": str(error)})
            continue
        finally:
            session.closeSession()
        slots.append(entry)
    # OpenSC 0.25 leaves a card it cannot read (a Feitian ePass2003 in Feitian's own layout) out of the "token
    # present" list altogether, while that slot's own flags still say a token is in it. Count such slots, so the
    # window can say "a token is plugged in but cannot be read" instead of "no token found".
    listed = {entry["slot"] for entry in slots} | {entry["slot"] for entry in skipped}
    try:
        every_slot = lib.getSlotList(tokenPresent=False)
    except PyKCS11.PyKCS11Error:
        every_slot = []
    for slot in every_slot:
        if int(slot) in listed:
            continue
        try:
            flags = int(lib.getSlotInfo(slot).flags)
        except PyKCS11.PyKCS11Error:
            continue
        if flags & PyKCS11.CKF_TOKEN_PRESENT:
            skipped.append({"slot": int(slot), "error": "token present but not recognized"})
    result = {"module": module, "slots": slots}
    if skipped:
        result["skipped"] = skipped
    return result


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(json.dumps({"error": "usage: python3 -m caramos_ky_so.probe LIBRARY"}))
        return 2
    module = argv[1]
    try:
        result = probe(module)
    except Exception as error:  # the library would not load, or the reader went away
        result = {"module": module, "error": f"{error.__class__.__name__}: {error}"}
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
