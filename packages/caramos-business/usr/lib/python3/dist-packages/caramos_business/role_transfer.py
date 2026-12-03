"""Handing the admin role over to another machine (PROTOCOL.md part 4; not handover.py, which fills the asset
handover document): the old admin's window, its SPAKE2 sessions
and the copy it sends, what it does once the new admin has taken over, and the new machine's side.

The old admin shows a random 6-digit code; the new machine proves it knows the code (SPAKE2, as pairing does), then
downloads the admin's keys and state, encrypted with a key only the two machines share. The new machine writes them,
tells the old admin it is done, and only then takes the role; the old admin then stops answering and deletes its keys
and state. The employee machines find the new admin by discovery: its key is the same."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import backup, pairing, protocol
from .i18n import _
from .store import read_json, write_json

NONCE_SIZE = 12
GRACE_SECONDS = 15        # the old admin answers /handover/done again for this long, then deletes its keys
DONE_TRIES = 3
CHUNK = 1024 * 1024


class TransferError(Exception):
    """A handover that did not work, with a sentence for the window."""


# -- the old admin ------------------------------------------------------------------------------------------------------

def open_window(path: Path, seconds: int = protocol.HANDOVER_SECONDS, now: float | None = None) -> dict[str, Any]:
    """A new handover window with a new random code: {"code", "until"} (the pairing window's format)."""

    return pairing.open_pairing(path, seconds, now)


def read_window(path: Path, now: float | None = None) -> dict[str, Any] | None:
    return pairing.read_pairing(path, now)


def close_window(path: Path) -> None:
    path.unlink(missing_ok=True)


def read_handed_over(path: Path) -> dict[str, Any] | None:
    """{"to", "ip", "time"} once this machine handed its role over, else None."""

    record = read_json(path)
    return record if isinstance(record, dict) and isinstance(record.get("to"), str) else None


def make_payload(etc: Path, state: Path, k_data: bytes, transcript: bytes, target: Path) -> tuple[int, str]:
    """Writes the encrypted copy of the keys and state (backup.make_tar) to target (0600): (size, sha256 hex).
    AES-256-GCM under k_data, with the transcript as associated data; the file is the nonce, then the ciphertext."""

    if not (etc / "admin-key.pem").is_file():
        raise TransferError(_("This machine has no admin key to hand over."))
    nonce = os.urandom(NONCE_SIZE)
    blob = nonce + AESGCM(k_data).encrypt(nonce, backup.make_tar(etc, state), transcript)
    staging = target.with_name(f".{target.name}.new")
    with open(os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
        out.write(blob)
    os.replace(staging, target)
    return len(blob), hashlib.sha256(blob).hexdigest()


def finish_old(etc: Path, state: Path, *, extra: tuple[Path, ...] = ()) -> None:
    """What the old admin removes once the new one took over: the role, the keys and the admin state (the new admin
    has them now), the handover copy and the open windows. handed-over.json stays, for the window."""

    for name in ("role", *backup.KEY_FILES):
        (etc / name).unlink(missing_ok=True)
    shutil.rmtree(state, ignore_errors=True)
    for path in extra:
        path.unlink(missing_ok=True)


class Handover:
    """The old admin server's side: SPAKE2 sessions of the open window, the session whose copy was made, and the
    state once handed over."""

    def __init__(self, window: Path, handed_over: Path, payload: Path) -> None:
        self.window = window
        self.handed_over_path = handed_over
        self.payload = payload
        self.sessions = pairing.Sessions()
        self.lock = threading.Lock()
        self.window_code: str | None = None
        self.ready: dict[str, Any] | None = None   # the session whose copy was made: keys, transcript, name, digest
        self.done: dict[str, Any] | None = None    # the session that took over

    def code(self, now: float | None = None) -> str | None:
        """The open window's code; a new window forgets the sessions and failures of the last one."""

        if self.handed_over():
            return None
        window = read_window(self.window, now)
        code = window["code"] if window else None
        with self.lock:
            if code != self.window_code:
                self.window_code = code
                self.sessions.reset()
        return code

    def handed_over(self) -> dict[str, Any] | None:
        return read_handed_over(self.handed_over_path)

    def start(self, msg_a: bytes, ip: str) -> tuple[str, bytes]:
        code = self.code()
        if code is None:
            raise TransferError("closed")
        session, msg_b, _key = self.sessions.start(code, msg_a, ip, ids=(protocol.HANDOVER_ID_NEW,
                                                                         protocol.PAIR_ID_ADMIN))
        return session, msg_b

    def finish(self, request: dict[str, Any], admin_name: str, admin_fingerprint: str, ip: str,
               make: Callable[[bytes, bytes], tuple[int, str]]) -> tuple[str, dict[str, Any]]:
        """("ok", answer) or ("session" | "wrong code" | "closed", {}): checks the new machine's confirmation, then
        has make(k_data, transcript) write the copy."""

        if self.code() is None:
            return "closed", {}
        session = self.sessions.take(request["session"])
        if session is None:
            return "session", {}
        k_new, k_admin, k_data = protocol.handover_keys(session["key"])
        transcript = protocol.handover_transcript(request["session"], session["msg_a"], session["msg_b"], admin_name,
                                                  admin_fingerprint, request["name"])
        if not protocol.same_mac(k_new, transcript, request["confirm"]):
            if self.sessions.failed() >= pairing.MAX_FAILURES:
                close_window(self.window)
            return "wrong code", {}
        size, digest = make(k_data, transcript)
        with self.lock:
            self.ready = {"session": request["session"], "k_new": k_new, "k_admin": k_admin,
                          "transcript": transcript, "name": request["name"], "ip": ip, "sha256": digest}
        return "ok", {"size": size, "sha256": digest,
                      "confirm": protocol.hmac_b64(k_admin, protocol.handover_message(transcript, "ready", digest))}

    def check(self, request: dict[str, Any], step: str) -> dict[str, Any] | None:
        """The ready (or, for "done", the finished) session when the proof for step is right, else None."""

        with self.lock:
            for record in (self.ready, self.done if step == "done" else None):
                if record and record["session"] == request["session"] and protocol.same_mac(
                        record["k_new"], protocol.handover_message(record["transcript"], step), request["proof"]):
                    return record
        return None

    def mark_done(self, record: dict[str, Any], now: datetime.datetime | None = None) -> dict[str, Any]:
        """Records that record's machine took over (handed-over.json, 0644); the confirmation to answer."""

        with self.lock:
            if self.done is None:
                self.done, self.ready = record, None
                when = (now or datetime.datetime.now().astimezone()).isoformat(timespec="seconds")
                write_json(self.handed_over_path, {"to": record["name"], "ip": record["ip"], "time": when},
                           mode=0o644)
                self.payload.unlink(missing_ok=True)
                close_window(self.window)
        return {"confirm": protocol.hmac_b64(record["k_admin"],
                                             protocol.handover_message(record["transcript"], "done"))}


# -- the new machine ----------------------------------------------------------------------------------------------------

Post = Callable[[str, dict[str, Any]], tuple[int, Any]]
Download = Callable[[str, dict[str, Any], Path, int], None]


def download(url: str, body: dict[str, Any], target: Path, size: int, timeout: float = 60.0) -> None:
    """POSTs body and writes the answer's bytes to target (0600); at most size bytes."""

    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - http on the LAN, by design
            written = 0
            with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
                while written <= size:
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    written += len(chunk)
    except urllib.error.HTTPError as exc:
        raise TransferError(_("The old admin machine refused to send its data.")) from exc
    except OSError as exc:
        raise TransferError(_("The copy from the old admin machine broke off: try again.")) from exc


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def take_over(url: str, code: str, new_name: str, etc: Path, state: Path, staging: Path,
              post: Post = pairing.post_json, fetch: Download = download,
              entropy: Callable[[int], bytes] | None = None, pause: Callable[[float], None] = time.sleep,
              before_done: Callable[[], None] | None = None) -> dict[str, Any]:
    """The new machine's side: {"admin_name", "fingerprint", "files"} once the old admin confirmed it handed the
    role over. Writes the keys and state (etc, state) before saying done; if the old admin does not confirm, removes
    them again. Taking the role (the role file, the server) is the caller's."""

    spake2 = pairing.spake2_module()
    extra = {"entropy_f": entropy} if entropy else {}
    side = spake2.SPAKE2_A(code.encode("ascii"), idA=protocol.HANDOVER_ID_NEW, idB=protocol.PAIR_ID_ADMIN, **extra)
    msg_a = protocol.b64(side.start())
    try:
        status, answer = post(f"{url}{protocol.PREFIX}/handover/start", {"msg": msg_a})
    except pairing.Unreachable as exc:
        raise TransferError(_("The old admin machine does not answer. Is it on, and on the same network?")) from exc
    if status == 403:
        raise TransferError(_("The old admin machine is not handing over now: on it, open Backup and press Hand "
                              "over to another machine."))
    if status == 429:
        raise TransferError(_("The old admin machine is busy: try again in a minute."))
    if status != 200 or not isinstance(answer, dict):
        raise TransferError(_("The old admin machine did not answer as expected."))
    try:
        session, admin_name, fingerprint = answer["session"], answer["admin_name"], answer["fingerprint"]
        if not (isinstance(session, str) and protocol.UUID.match(session) and isinstance(admin_name, str)
                and isinstance(fingerprint, str)):
            raise protocol.ProtocolError("bad answer")
        key = side.finish(protocol.unb64(answer["msg"], protocol.SPAKE2_MESSAGE))
    except Exception as exc:  # noqa: BLE001 - KeyError, ProtocolError and spake2's own errors
        raise TransferError(_("The old admin machine did not answer as expected.")) from exc
    k_new, k_admin, k_data = protocol.handover_keys(key)
    transcript = protocol.handover_transcript(session, msg_a, answer["msg"], admin_name, fingerprint, new_name)
    try:
        status, ready = post(f"{url}{protocol.PREFIX}/handover/finish",
                             {"session": session, "name": new_name, "confirm": protocol.hmac_b64(k_new, transcript)})
    except pairing.Unreachable as exc:
        raise TransferError(_("The old admin machine stopped answering: try again.")) from exc
    if status == 403 and isinstance(ready, dict) and ready.get("error") == "wrong code":
        raise TransferError(_("The code is not right."))
    if status != 200 or not isinstance(ready, dict):
        raise TransferError(_("The handover took too long: try again."))
    size, digest = ready.get("size"), ready.get("sha256")
    if not (isinstance(size, int) and NONCE_SIZE + 16 <= size <= backup.MAX_BACKUP and isinstance(digest, str)
            and len(digest) == 64 and protocol.same_mac(
                k_admin, protocol.handover_message(transcript, "ready", digest), ready.get("confirm"))):
        raise TransferError(_("The old admin machine's answer does not match the code. Check the machine and the "
                              "code."))
    proof = {"session": session, "proof": protocol.hmac_b64(k_new, protocol.handover_message(transcript, "data"))}
    staging.parent.mkdir(parents=True, exist_ok=True)
    try:
        fetch(f"{url}{protocol.PREFIX}/handover/data", proof, staging, size)
        if staging.stat().st_size != size or _digest(staging) != digest:
            raise TransferError(_("The copy from the old admin machine is incomplete: try again."))
        blob = staging.read_bytes()
    finally:
        staging.unlink(missing_ok=True)
    try:
        data = AESGCM(k_data).decrypt(blob[:NONCE_SIZE], blob[NONCE_SIZE:], transcript)
    except InvalidTag as exc:
        raise TransferError(_("The copy from the old admin machine is damaged: try again.")) from exc
    del blob
    had_state = state.is_dir() and any(state.iterdir())
    try:
        written = backup.restore_tar(data, etc, state)
    except backup.BackupError as exc:
        raise TransferError(str(exc)) from exc
    if before_done:
        before_done()
    done_proof = {"session": session,
                  "proof": protocol.hmac_b64(k_new, protocol.handover_message(transcript, "done"))}
    expected = protocol.handover_message(transcript, "done")
    for attempt in range(DONE_TRIES):
        try:
            status, finished = post(f"{url}{protocol.PREFIX}/handover/done", done_proof)
        except pairing.Unreachable:
            status, finished = 0, None
        if status == 200 and isinstance(finished, dict) and protocol.same_mac(k_admin, expected,
                                                                                finished.get("confirm")):
            return {"admin_name": admin_name, "fingerprint": fingerprint, "files": len(written)}
        if status in (401, 403):
            break
        if attempt + 1 < DONE_TRIES:
            pause(2.0)
    # The old admin did not confirm: it still has the role, so this machine must not.
    for name in backup.KEY_FILES:
        (etc / name).unlink(missing_ok=True)
    if not had_state:
        shutil.rmtree(state, ignore_errors=True)
    raise TransferError(_("The old admin machine did not confirm the handover, so nothing changed: try again."))
