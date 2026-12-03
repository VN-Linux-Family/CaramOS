"""Handing the admin role over to another machine (PROTOCOL.md part 4), both sides through the real admin server on
this machine: the copy goes only to the machine that knows the code, wrong codes are counted, a takeover that the old
admin does not confirm changes nothing, and the old admin stops answering and deletes its keys once the new one took
over."""

from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

from caramos_business import admin, backup, protocol, role_transfer, server, summaries

try:
    from caramos_business import pairing
    import spake2  # noqa: F401 - a Build-Depends
except ImportError:  # pragma: no cover - only on a bare host
    pairing = None


@unittest.skipIf(pairing is None, "python3-spake2 is not installed")
class HandoverFixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # The old admin.
        self.etc = self.root / "old/etc"
        self.etc.mkdir(parents=True)
        self.state = self.root / "old/state/admin"
        admin.prepare_state(self.state)
        (self.etc / "role").write_text("admin\n", encoding="ascii")
        self.key = admin.ensure_key(self.etc / "admin-key.pem", self.state)
        self.box = admin.ensure_box_key(self.etc / "admin-box.key")
        admin.save_policy(admin.empty_draft(), self.key, "quan-ly", self.state, box_private=self.box)
        admin.audit("options", "a line from before", "ke-toan", self.state)
        self.window = self.root / "old/run/role_transfer.json"
        self.window.parent.mkdir(parents=True)
        self.pairing_file = self.root / "old/run/pairing.json"
        self.handed = self.root / "old/state/handed-over.json"
        self.payload = self.root / "old/state/handover-payload"
        self.admin = server.Admin(self.key, "quan-ly", self.state, self.pairing_file, self.etc / "admin-box.key",
                                  etc=self.etc, handover_file=self.window, handed_over=self.handed,
                                  payload=self.payload)
        self.admin.grace = 0.2
        self.stopped = threading.Event()
        self.admin.on_handed_over = self.stopped.set
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(self.admin))
        self.http.daemon_threads = True
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        # The new machine.
        self.new_etc = self.root / "new/etc"
        self.new_etc.mkdir(parents=True)
        self.new_state = self.root / "new/state/admin"
        self.staging = self.root / "new/state/.takeover-payload"

    def open_window(self) -> str:
        return role_transfer.open_window(self.window)["code"]

    def take_over(self, code: str, **kwargs: Any) -> dict[str, Any]:
        return role_transfer.take_over(self.url, code, "may-moi", self.new_etc, self.new_state, self.staging,
                                  pause=lambda _seconds: None, **kwargs)

    def post(self, path: str, body: object) -> tuple[int, object]:
        return pairing.post_json(f"{self.url}{protocol.PREFIX}{path}", body)


class TakeOverTests(HandoverFixture):
    def test_the_new_machine_gets_the_keys_and_the_state(self) -> None:
        key_pem = (self.etc / "admin-key.pem").read_bytes()
        box = (self.etc / "admin-box.key").read_bytes()
        signed = (self.state / admin.SIGNED).read_bytes()
        result = self.take_over(self.open_window())
        self.assertEqual(("quan-ly", protocol.fingerprint(protocol.public_bytes(self.key))),
                         (result["admin_name"], result["fingerprint"]))
        self.assertEqual(key_pem, (self.new_etc / "admin-key.pem").read_bytes())
        self.assertEqual(box, (self.new_etc / "admin-box.key").read_bytes())
        self.assertEqual(0o600, (self.new_etc / "admin-key.pem").stat().st_mode & 0o777)
        self.assertEqual(signed, (self.new_state / admin.SIGNED).read_bytes())
        self.assertFalse((self.new_etc / "role").exists(), "the role is the helper's, once the old admin confirmed")
        self.assertFalse(self.staging.exists())
        # The copy's log already says where it went.
        lines = admin.read_audit(self.new_state)
        self.assertEqual("handover", lines[0]["action"])
        self.assertEqual("may-moi", lines[0]["details"]["to"])
        self.assertIn("a line from before", [line["summary"] for line in lines])

    def test_the_old_admin_stops_and_deletes_its_keys(self) -> None:
        self.take_over(self.open_window())
        record = role_transfer.read_handed_over(self.handed)
        self.assertEqual(("may-moi", "127.0.0.1"), (record["to"], record["ip"]))
        self.assertFalse(self.window.exists())
        self.assertFalse(self.payload.exists())
        # Within the grace time it says it handed over and answers nothing else.
        hello = self.admin.hello()
        self.assertEqual(("may-moi", False, False), (hello["handed_over"]["to"], hello["pairing"], hello["handover"]))
        status, _answer = pairing.post_json(f"{self.url}{protocol.PREFIX}/pair/start", {"msg": "x"})
        self.assertEqual(503, status)
        self.assertTrue(self.stopped.wait(5))
        for name in ("role", "admin-key.pem", "admin-box.key"):
            self.assertFalse((self.etc / name).exists(), name)
        self.assertFalse(self.state.exists())
        self.assertTrue(self.handed.exists(), "the window shows where the role went")

    def test_a_wrong_code_writes_nothing_and_twenty_close_the_window(self) -> None:
        code = self.open_window()
        wrong = f"{(int(code) + 1) % 1_000_000:06d}"
        with self.assertRaisesRegex(role_transfer.TransferError, "code is not right"):
            self.take_over(wrong)
        self.assertEqual([], list(self.new_etc.iterdir()))
        self.assertFalse(self.new_state.exists())
        self.assertIsNone(role_transfer.read_handed_over(self.handed))
        for _attempt in range(pairing.MAX_FAILURES - 1):
            with self.assertRaises(role_transfer.TransferError):
                self.take_over(wrong)
        self.assertIsNone(role_transfer.read_window(self.window), "20 wrong codes close the window")
        self.assertEqual("closed", admin.read_audit(self.state)[0]["details"]["handover"])
        with self.assertRaisesRegex(role_transfer.TransferError, "not handing over"):
            self.take_over(code)
        self.assertTrue((self.etc / "admin-key.pem").exists())

    def test_no_window_no_handover(self) -> None:
        with self.assertRaisesRegex(role_transfer.TransferError, "not handing over"):
            self.take_over("123456")
        self.assertFalse(self.admin.hello()["handover"])
        self.open_window()
        self.assertTrue(self.admin.hello()["handover"])

    def test_the_copy_needs_the_proof(self) -> None:
        sessions: list[str] = []

        def spy(url: str, body: dict) -> tuple[int, object]:
            status, answer = pairing.post_json(url, body)
            if url.endswith("/handover/start") and status == 200:
                sessions.append(answer["session"])
            return status, answer

        def fail(*_args: object) -> None:
            raise role_transfer.TransferError("stop before the copy")

        with self.assertRaisesRegex(role_transfer.TransferError, "stop before the copy"):
            self.take_over(self.open_window(), post=spy, fetch=fail)
        forged = {"session": sessions[0], "proof": protocol.b64(bytes(32))}
        self.assertEqual(403, self.post("/handover/data", forged)[0])
        self.assertEqual(403, self.post("/handover/done", forged)[0])
        self.assertIsNone(role_transfer.read_handed_over(self.handed))

    def test_an_unconfirmed_takeover_is_undone(self) -> None:
        def no_done(url: str, body: dict) -> tuple[int, object]:
            if url.endswith("/handover/done"):
                return 500, None
            return pairing.post_json(url, body)

        with self.assertRaisesRegex(role_transfer.TransferError, "did not confirm"):
            self.take_over(self.open_window(), post=no_done)
        self.assertFalse((self.new_etc / "admin-key.pem").exists())
        self.assertFalse(self.new_state.exists())
        self.assertIsNone(role_transfer.read_handed_over(self.handed))
        self.assertTrue((self.etc / "admin-key.pem").exists())

    def test_done_said_again_is_answered_again(self) -> None:
        answers: list[tuple[int, object]] = []

        def twice(url: str, body: dict) -> tuple[int, object]:
            answer = pairing.post_json(url, body)
            if url.endswith("/handover/done"):
                answers.append(answer)
                answers.append(pairing.post_json(url, body))
            return answer

        self.take_over(self.open_window(), post=twice)
        self.assertEqual([200, 200], [status for status, _body in answers])
        self.assertEqual(answers[0][1], answers[1][1])

    def test_a_lost_done_answer_is_tried_again(self) -> None:
        calls: list[str] = []

        def lossy(url: str, body: dict) -> tuple[int, object]:
            answer = pairing.post_json(url, body)
            if url.endswith("/handover/done"):
                calls.append(url)
                if len(calls) == 1:
                    raise pairing.Unreachable("the answer got lost")
            return answer

        self.take_over(self.open_window(), post=lossy)
        self.assertEqual(2, len(calls))
        self.assertTrue((self.new_etc / "admin-key.pem").exists())

    def test_the_copy_is_encrypted(self) -> None:
        copies: list[bytes] = []

        def keep(url: str, body: dict, target: Path, size: int) -> None:
            role_transfer.download(url, body, target, size)
            copies.append(target.read_bytes())

        self.take_over(self.open_window(), fetch=keep)
        self.assertNotIn(b"PRIVATE KEY", copies[0])
        self.assertNotIn(b"a line from before", copies[0])


class PartsTests(unittest.TestCase):
    def test_discovery_says_handover(self) -> None:
        key = protocol.new_key()
        datagram = protocol.here_datagram("quan-ly", protocol.public_bytes(key), False, True)
        self.assertTrue(protocol.parse_here(datagram)["handover"])
        old = json.dumps({"name": "quan-ly", "port": 47022, "fingerprint": "56475aa75463474c", "pairing": False})
        self.assertFalse(protocol.parse_here((protocol.HERE + old).encode())["handover"])

    def test_finish_old_keeps_the_record_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            etc, state = root / "etc", root / "state/admin"
            etc.mkdir()
            state.mkdir(parents=True)
            for name in ("role", "admin-key.pem", "admin-box.key", "agent.json"):
                (etc / name).write_text("x", encoding="ascii")
            (state / "machines.json").write_text("{}", encoding="ascii")
            record = root / "state/handed-over.json"
            record.write_text('{"to": "may-moi"}', encoding="ascii")
            role_transfer.finish_old(etc, state)
            self.assertEqual(["agent.json"], sorted(path.name for path in etc.iterdir()))
            self.assertFalse(state.exists())
            self.assertTrue(record.exists())

    def test_restore_tar_is_the_backups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            etc, state = root / "etc", root / "state"
            etc.mkdir()
            state.mkdir()
            (etc / "admin-key.pem").write_text("key", encoding="ascii")
            (state / "machines.json").write_text("{}", encoding="ascii")
            target_etc, target_state = root / "etc2", root / "state2"
            written = backup.restore_tar(backup.make_tar(etc, state), target_etc, target_state)
            self.assertIn("etc/caramos-business/admin-key.pem", written)
            self.assertEqual("{}", (target_state / "machines.json").read_text(encoding="ascii"))

    def test_audit_lines(self) -> None:
        def line(**details: Any) -> dict[str, Any]:
            return {"action": "handover", "summary": "?", "details": details}

        same = lambda key: key  # noqa: E731
        self.assertIn("may-moi", summaries.audit_text(line(to="may-moi", ip="10.0.0.2"), same, same))
        self.assertIn("quan-ly", summaries.audit_text(line(handover="took over", old="quan-ly"), same, same))
        self.assertIn("20", summaries.audit_text(line(handover="closed", reason="wrong codes"), same, same))


if __name__ == "__main__":
    unittest.main()
