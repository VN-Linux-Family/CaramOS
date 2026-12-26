"""Pairing a student's computer with the teacher's over the school LAN.

While the teacher's pairing page is open, the teacher's computer answers UDP broadcasts on port 47011 and serves
JSON on TCP 47012:
    POST /caramos-lab/v2/start     {"x", "nonce"} of a student's computer -> {"session", "y", "nonce"}
    POST /caramos-lab/v2/finish    {"session", "proof"} -> {"key", "proof"}: the Veyon public key (PEM) or the Epoptes
                                   server certificate
    POST /caramos-lab/v2/register  {"session", "student": {"name", "ip", "mac"}, "proof"} of a paired student
A student's computer broadcasts a discovery request (or asks each neighbour address, or the address typed on it,
when a firewall drops the answers to broadcasts: discover()), lists the teachers that answer, and pairs with the one
picked by the 6-digit code typed on it: pair().

The pairing code is made by chance each time the page opens, and never travels. Both computers turn it into the base
of a Diffie-Hellman exchange (CPace, on the 3072-bit group of RFC 3526), so they come to the same secret only when
both have the same code; each then proves that secret with an HMAC over everything that was said: the names, the room,
the address of the teacher's computer, both random numbers. The student's own address is not in it: a router between
the two may put its own in place. The student's computer proves first: a wrong code is counted on the teacher's
computer. After FAILURES_PER_ADDRESS that student's computer is refused, and after MAX_FAILURES of all of them the page
stops; a page opened again has a new code and counts anew. The key comes with the teacher's proof, and
the registration with the student's. caramos-business does the same with python3-spake2, which a computer of a lab does
not have; pow() and hashlib are enough for this.

Computers with an older CaramOS (up to 1.7.0.3) pair in another way. The two ways do not mix, and neither
computer goes back to the older one: the student's window names an older teacher's computer (Teacher.pairing), and an
older student's computer, which asks without "pairing", is shown older_room as the room and on the teacher's page.
Rooms that are paired already need nothing: the key stays the same.

Everything here is plain Python (no GTK, no root) and validated strictly: the teacher's computer passes what
students send to veyon-cli through the root helper.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from . import BACKENDS

MAGIC = "CARAMOS-LAB/1"
UDP_PORT = 47011
HTTP_PORT = 47012
PAIRING = 2  # the way of pairing: 1 up to CaramOS 1.7.0.3
START_PATH = "/caramos-lab/v2/start"
FINISH_PATH = "/caramos-lab/v2/finish"
REGISTER_PATH = "/caramos-lab/v2/register"
OLDER_ROOM = "Update CaramOS on this computer first"  # what an older student's computer lists; at most 40 letters
MAX_DATAGRAM = 2048
MAX_BODY = 2048
MAX_KEY = 64 * 1024
SWEEP_MAX_HOSTS = 254  # a /24: the neighbours the search asks one by one
NEIGHBOURS_PER_SOCKET = 100
MAX_FAILURES = 30  # wrong codes until the pairing page stops: more than a class mistypes
# One address is one computer, or a whole class behind a router: there is room for both.
MAX_STARTED = 512  # exchanges that have started and are not finished, on the teacher's computer
STARTED_PER_ADDRESS = 64
FAILURES_PER_ADDRESS = 6  # wrong codes until one computer is refused, so that it does not use up the tries of the class
STARTED_SECONDS = 30
CONNECTIONS_PER_ADDRESS = 96  # at once; a student's computer has one after the other. A program has room for 1024 files
REGISTERED_PER_ADDRESS = 6  # while the page is open: a computer registers once, and again when it pairs again

# The 3072-bit group of RFC 3526 (number 15): PRIME and (PRIME - 1) / 2 are both prime.
PRIME = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B139B22514A08798E3404DD"
    "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3DC2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
    "83655D23DCA3AD961C62F356208552BB9ED529077096966D670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
    "15728E5A8AAAC42DAD33170D04507A33A85521ABDF1CBA64ECFB850458DBEF0A8AEA71575D060C7DB3970F85A6E1E4C7"
    "ABF5AE8CDB0933D71E8C94E04A25619DCEE3D2261AD2EE6BF12FFA06D98A0864D87602733EC86A64521F2B18177B200C"
    "BBE117577A615D6C770988C0BAD946E208E24FA074E5AB3143DB5BFCE0FD108E4B82D120A93AD2CAFFFFFFFFFFFFFFFF", 16)

HOSTNAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*")
MAC = re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}")
ROOM = re.compile(r"[\w][\w \-]{0,39}")
HEX = re.compile(r"[0-9a-f]{1,768}")
TOKEN = re.compile(r"[0-9a-f]{32}")


class PairingError(Exception):
    """reason: "code" (the two computers do not have the same code), "closed" (too many wrong codes, the page stopped),
    "computer" (too many wrong codes from this computer),
    "older" (the teacher's computer has an older CaramOS), "" (it did not answer, or not as it should)."""

    def __init__(self, text: str, reason: str = "") -> None:
        super().__init__(text)
        self.reason = reason


def new_code() -> str:
    """The six digits on the teacher's pairing page, shown as "123 456"."""

    return f"{secrets.randbelow(1_000_000):06d}"


def key_number(key: bytes) -> str:
    """Six digits of the key or certificate, the same on every computer of a room. Only the daily count uses it (state.json,
    stats.lab_group): it proves nothing, and nobody types it."""

    return f"{int(hashlib.sha256(key).hexdigest()[:15], 16) % 1_000_000:06d}"


def spaced(code: str) -> str:
    return f"{code[:3]} {code[3:]}"


def clean_code(text: str) -> str:
    return "".join(ch for ch in text if ch.isdigit())


def valid_hostname(name: str) -> bool:
    return len(name) <= 253 and bool(HOSTNAME.fullmatch(name))


def valid_ip(text: str) -> bool:
    try:
        address = ipaddress.IPv4Address(text)
    except ValueError:
        return False
    return address.is_private or address.is_link_local


def valid_mac(text: str) -> bool:
    return bool(MAC.fullmatch(text)) and text != "00:00:00:00:00:00"


def valid_room(text: str) -> bool:
    return bool(ROOM.fullmatch(text)) and text == text.strip()


@dataclass(frozen=True)
class Teacher:
    """A teacher's computer that answered the discovery broadcast."""

    host: str
    name: str
    room: str
    backend: str
    port: int = HTTP_PORT
    pairing: int = PAIRING
    page: str = ""  # of one opening of the pairing page: a computer with a cable and Wi-Fi answers from two addresses


@dataclass(frozen=True)
class Paired:
    """What a student's computer has once both sides have proved the code."""

    key: bytes
    session: str
    secret: bytes


@dataclass(frozen=True)
class Student:
    """A student's computer that registered with the teacher's."""

    name: str
    ip: str
    mac: str

    def as_json(self) -> dict[str, str]:
        return {"name": self.name, "ip": self.ip, "mac": self.mac}


def discovery_request() -> bytes:
    return json.dumps({"magic": MAGIC, "type": "discover", "pairing": PAIRING}).encode("utf-8")


def announcement(name: str, room: str, backend: str, port: int = HTTP_PORT, page: str = "") -> bytes:
    return json.dumps({"magic": MAGIC, "type": "teacher", "name": name, "room": room, "backend": backend,
                       "port": port, "pairing": PAIRING, "page": page}, ensure_ascii=False).encode("utf-8")


def parse_announcement(data: bytes, host: str) -> Teacher | None:
    try:
        message = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(message, dict) or message.get("magic") != MAGIC or message.get("type") != "teacher":
        return None
    name, room, backend, port = message.get("name"), message.get("room"), message.get("backend"), message.get("port")
    if not (isinstance(name, str) and valid_hostname(name) and isinstance(room, str) and valid_room(room)
            and backend in BACKENDS and isinstance(port, int) and 1024 < port < 65536 and valid_ip(host)):
        return None
    way, page = message.get("pairing", 1), message.get("page", "")
    if not (type(way) is int and isinstance(page, str) and len(page) <= 32):
        return None
    return Teacher(host=host, name=name, room=room, backend=backend, port=port, pairing=way, page=page)


def same_named(teacher: Teacher, teachers: list[Teacher]) -> Teacher | None:
    """Another computer that calls its room by the same name: nobody can tell which is meant. The same name of the computer
    alone is no trouble: those of a school are often copies of one image, and people choose by the room."""

    return next((other for other in teachers if (other.host, other.port) != (teacher.host, teacher.port)
                 and other.room == teacher.room
                 and not (teacher.page and other.page == teacher.page)), None)


def parse_object(data: bytes) -> dict:
    try:
        message = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError) as error:
        raise PairingError("not JSON") from error
    if not isinstance(message, dict):
        raise PairingError("not an object")
    return message


def parse_registration(data: bytes) -> Student:
    message = parse_object(data)
    name, ip, mac = message.get("name"), message.get("ip"), message.get("mac")
    if not (isinstance(name, str) and valid_hostname(name)):
        raise PairingError("bad name")
    if not (isinstance(ip, str) and valid_ip(ip)):
        raise PairingError("bad ip")
    if not (isinstance(mac, str) and valid_mac(mac.lower())):
        raise PairingError("bad mac")
    return Student(name=name, ip=ip, mac=mac.lower())


# ---- the exchange ---------------------------------------------------------------------------------------------


def _packed(*parts: str) -> bytes:
    return json.dumps(parts, ensure_ascii=True).encode("ascii")


def _base(code: str, about: tuple[str, ...]) -> int:
    """The base of the exchange: a square of the group that only somebody with the code can work out."""

    wide = hashlib.shake_256(b"caramos-lab/2 base" + _packed(code, *about)).digest(400)
    return pow(int.from_bytes(wide, "big") % PRIME, 2, PRIME)


def _power(text: str, exponent: int) -> int | None:
    """The shared number, from the other side's one; None for a number that would give the same to everybody."""

    value = int(text, 16) if HEX.fullmatch(text) else 0
    if not 1 < value < PRIME - 1:
        return None
    return pow(value, 2 * exponent, PRIME)


def _secret(shared: int, *said: str) -> bytes:
    return hashlib.sha256(b"caramos-lab/2 secret" + _packed(f"{shared:x}", *said)).digest()


def _proof(secret: bytes, whose: str, *about: str) -> str:
    return hmac.new(secret, _packed(whose, *about), hashlib.sha256).hexdigest()


def _same(proof: object, expected: str) -> bool:
    return isinstance(proof, str) and hmac.compare_digest(proof.encode("utf-8", "replace"), expected.encode("ascii"))


def _registration_proof(secret: bytes, student: Student) -> str:
    return _proof(secret, "register", student.name, student.ip, student.mac)


# ---- teacher's side -------------------------------------------------------------------------------------------


class _Http(ThreadingHTTPServer):
    daemon_threads = True
    # A whole class presses "Pair" at one moment. With the 5 of socketserver, a slow teacher's computer turned some away.
    request_queue_size = 128

    def __init__(self, *args) -> None:
        self._lock = threading.Lock()
        self._open: dict[socket.socket, str] = {}  # connection: address
        super().__init__(*args)

    def verify_request(self, request, client_address) -> bool:
        """One computer that opens connections and says nothing does not keep the others out."""

        with self._lock:
            if sum(address == client_address[0] for address in self._open.values()) >= CONNECTIONS_PER_ADDRESS:
                return False
            self._open[request] = client_address[0]
        return True

    def shutdown_request(self, request) -> None:
        with self._lock:
            self._open.pop(request, None)
        super().shutdown_request(request)


class TeacherServer:
    """The discovery answer and the pairing, only while the teacher's pairing page is open. code is the page's.

    These are called from a server thread: on_register(student) for each valid registration of a paired computer (the IP
    it reports must be the address it connects from), on_older(address) when a computer with an older CaramOS asks,
    on_refused(address) after FAILURES_PER_ADDRESS wrong codes of one computer, on_stopped() after MAX_FAILURES of all of
    them. paired holds the computers that have proved the code: give the same dict
    to the next server, and those that were still installing when the page closed can register.
    """

    def __init__(self, name: str, room: str, backend: str, key: bytes,
                 on_register: Callable[[Student], None], udp_port: int = UDP_PORT, http_port: int = HTTP_PORT,
                 bind: str = "0.0.0.0", on_older: Callable[[str], None] = lambda address: None,
                 on_stopped: Callable[[], None] = lambda: None, older_room: str = OLDER_ROOM,
                 paired: dict[str, bytes] | None = None,
                 on_refused: Callable[[str], None] = lambda address: None) -> None:
        self.name, self.room, self.backend, self.key = name, room, backend, key
        self.on_register, self.on_older, self.on_stopped = on_register, on_older, on_stopped
        self.on_refused = on_refused
        self.older_room = older_room
        self.paired = {} if paired is None else paired
        self.code = new_code()
        self.failures = 0
        self._failures: dict[str, int] = {}  # address: wrong codes
        self._registered: dict[str, int] = {}  # address: registrations
        self._started: dict[str, tuple[bytes, str, float]] = {}  # session: secret, address, when
        self._lock = threading.Lock()
        self._udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._udp.bind((bind, udp_port))
        self._udp.settimeout(0.5)
        self._http = _Http((bind, http_port), self._handler())
        self.http_port = self._http.server_address[1]
        self.udp_port = self._udp.getsockname()[1]
        self._stop = threading.Event()
        self._threads = [threading.Thread(target=self._answer, daemon=True),
                         threading.Thread(target=self._http.serve_forever, daemon=True)]

    def start(self) -> "TeacherServer":
        for thread in self._threads:
            thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._http.shutdown()
        self._http.server_close()
        self._udp.close()

    def _answer(self) -> None:
        reply = announcement(self.name, self.room, self.backend, self.http_port, secrets.token_hex(8))
        older_reply = announcement(self.name, self.older_room, self.backend, self.http_port)
        while not self._stop.is_set():
            try:
                data, peer = self._udp.recvfrom(MAX_DATAGRAM)
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                message = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(message, dict) and message.get("magic") == MAGIC and message.get("type") == "discover":
                older = "pairing" not in message
                try:
                    self._udp.sendto(older_reply if older else reply, peer)
                except OSError:
                    pass
                if older:
                    self.on_older(peer[0])

    def _check_tries(self, address: str) -> None:
        if self.failures >= MAX_FAILURES:
            raise PairingError("too many wrong codes", "closed")
        if self._failures.get(address, 0) >= FAILURES_PER_ADDRESS:
            raise PairingError("too many wrong codes from this computer", "computer")

    def _begin(self, message: dict, address: str, here: str) -> dict:
        """A student's first message. Nothing in the answer says whether the code is the right one."""

        x, nonce = message.get("x"), message.get("nonce")
        if not (isinstance(x, str) and isinstance(nonce, str) and TOKEN.fullmatch(nonce)):
            raise PairingError("bad start")
        now = time.monotonic()
        session, own_nonce, exponent = secrets.token_hex(16), secrets.token_hex(16), secrets.randbits(512)
        with self._lock:
            self._check_tries(address)
            self._started = {key: value for key, value in self._started.items() if now - value[2] < STARTED_SECONDS}
            if len(self._started) >= MAX_STARTED or \
                    sum(value[1] == address for value in self._started.values()) >= STARTED_PER_ADDRESS:
                raise PairingError("too many at once")
            self._started[session] = (b"", address, now)
        about = (self.backend, self.room, self.name, here, nonce)
        shared = _power(x, exponent)
        if shared is None:
            raise PairingError("bad start")
        y = f"{pow(_base(self.code, about), exponent, PRIME):x}"
        with self._lock:
            self._started[session] = (_secret(shared, *about, session, own_nonce, x, y), address, now)
        return {"session": session, "y": y, "nonce": own_nonce}

    def _finish(self, message: dict, address: str) -> dict:
        """The student's proof, once for each start; then the key with this computer's proof."""

        with self._lock:
            secret, where, _when = self._started.pop(str(message.get("session")), (b"", "", 0.0))
            self._check_tries(address)
            if not secret or where != address:
                raise PairingError("no such session")
            right = _same(message.get("proof"), _proof(secret, "student"))
            if right:
                self.paired[str(message["session"])] = secret
            else:
                self.failures += 1
                self._failures[address] = self._failures.get(address, 0) + 1
            stopped = not right and self.failures == MAX_FAILURES
            refused = not right and self._failures[address] == FAILURES_PER_ADDRESS
        if refused:
            self.on_refused(address)
        if stopped:
            self.on_stopped()
        if not right:
            raise PairingError("wrong code", "code")
        key = base64.b64encode(self.key).decode("ascii")
        return {"key": key, "proof": _proof(secret, "teacher", key)}

    def _register(self, message: dict, address: str) -> dict:
        student = parse_registration(json.dumps(message.get("student")).encode("utf-8"))
        secret = self.paired.get(str(message.get("session")))
        if secret is None or not _same(message.get("proof"), _registration_proof(secret, student)):
            raise PairingError("not a paired computer")
        if student.ip != address:
            raise PairingError("another address")
        with self._lock:
            if self._registered.get(address, 0) >= REGISTERED_PER_ADDRESS:
                raise PairingError("too many registrations from this computer")
            self._registered[address] = self._registered.get(address, 0) + 1
        self.on_register(student)
        return {"ok": True}

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "CaramOS-Lab/2"
            timeout = 15

            def log_message(self, *_args) -> None:  # no request logs on stderr
                pass

            def _send(self, status: int, body: bytes, kind: str = "application/json") -> None:
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _refuse(self, status: int, reason: str = "") -> None:
                self._send(status, json.dumps({"ok": False, "reason": reason}).encode("utf-8"))

            def do_GET(self) -> None:  # noqa: N802
                self._refuse(404)

            def do_POST(self) -> None:  # noqa: N802
                address, here = self.client_address[0], self.connection.getsockname()[0]
                answer = {START_PATH: lambda message: server._begin(message, address, here),
                          FINISH_PATH: lambda message: server._finish(message, address),
                          REGISTER_PATH: lambda message: server._register(message, address)}.get(self.path)
                if answer is None:
                    self._refuse(404)
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = -1
                if not 0 < length <= MAX_BODY:
                    self._refuse(413)
                    return
                try:
                    body = json.dumps(answer(parse_object(self.rfile.read(length)))).encode("utf-8")
                except PairingError as error:
                    self._refuse(403 if error.reason else 400, error.reason)
                    return
                self._send(200, body)

        return Handler


# ---- student's side -------------------------------------------------------------------------------------------


def ipv4_addresses() -> list[dict]:
    """This computer's IPv4 addresses as `ip -j -4 addr` lists them: local, prefixlen, broadcast, scope."""

    try:
        import subprocess
        result = subprocess.run(["ip", "-j", "-4", "addr"], capture_output=True, text=True, check=False, timeout=5)
        interfaces = json.loads(result.stdout or "[]")
    except (OSError, ValueError, json.JSONDecodeError):
        return []
    if not isinstance(interfaces, list):
        return []
    return [info for interface in interfaces if isinstance(interface, dict)
            for info in interface.get("addr_info", []) if isinstance(info, dict)]


def broadcast_addresses(addresses: list[dict] | None = None) -> list[str]:
    """255.255.255.255 plus the broadcast address of each IPv4 network this computer is on."""

    found = ["255.255.255.255"]
    for info in ipv4_addresses() if addresses is None else addresses:
        if info.get("broadcast") and info["broadcast"] not in found:
            found.append(info["broadcast"])
    return found


def neighbour_addresses(addresses: list[dict] | None = None, limit: int = SWEEP_MAX_HOSTS) -> list[str]:
    """Every other address of each small network (a /24 or smaller) this computer is on.

    The search asks them one by one when no teacher answers the broadcast: a firewall on the student's computer
    (ufw turned on, as Mint's Welcome screen suggests) drops the answer to a broadcast, because it comes from an
    address the request was not sent to, but lets through the answer to a request sent to that very address
    (seen in a school lab and on CaramOS 1.5.2.6 VMs, 2026-12-01).
    """

    found: list[str] = []
    for info in ipv4_addresses() if addresses is None else addresses:
        if info.get("scope") != "global":  # 127.0.0.1 is "host", 169.254.x.x "link"
            continue
        try:
            interface = ipaddress.IPv4Interface(f"{info['local']}/{info['prefixlen']}")
        except (KeyError, ValueError):
            continue
        if interface.network.num_addresses > limit + 2:
            continue
        found += [str(host) for host in interface.network.hosts() if host != interface.ip and str(host) not in found]
    return found


def discover(timeout: float = 2.5, port: int = UDP_PORT, targets: list[str] | None = None) -> list[Teacher]:
    """The teachers' computers whose pairing page is open, each once.

    Without targets: broadcasts, sent again twice in case one is lost (Wi-Fi drops broadcasts more than anything
    else), and, while nobody has answered, a request to every neighbour address. With targets (an address typed on
    the student's computer, the tests): those addresses only.
    """

    import select

    if targets is None:
        addresses = ipv4_addresses()
        broadcasts, neighbours = broadcast_addresses(addresses), neighbour_addresses(addresses)
    else:
        broadcasts, neighbours = list(targets), []
    request = discovery_request()
    found: dict[tuple[str, int], Teacher] = {}
    sockets: list[socket.socket] = []

    def new_socket() -> socket.socket:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sockets.append(sock)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 20)
        except OSError:
            pass
        sock.setblocking(False)
        return sock

    def send(sock: socket.socket, addresses: list[str]) -> None:
        for address in addresses:
            try:
                sock.sendto(request, (address, port))
            except OSError:  # no room in the send buffer, or no route: never wait for it
                continue

    try:
        main = new_socket()
        # A request to an address nobody has stays in its socket's send buffer until ARP gives up (about 3 s, some
        # 1.8 kB each, measured on CaramOS 1.5.2.6): one socket for every NEIGHBOURS_PER_SOCKET neighbours.
        groups = [(new_socket(), neighbours[index:index + NEIGHBOURS_PER_SOCKET])
                  for index in range(0, len(neighbours), NEIGHBOURS_PER_SOCKET)]
        begin = time.monotonic()
        deadline = begin + timeout
        rounds = [begin, begin + timeout / 3, begin + 2 * timeout / 3]
        while (now := time.monotonic()) < deadline:
            if rounds and now >= rounds[0]:
                first = len(rounds) == 3
                rounds.pop(0)
                send(main, broadcasts)
                if not first and not found:
                    for sock, group in groups:
                        send(sock, group)
            ready, _writable, _errors = select.select(sockets, [], [], min(0.2, max(0.0, deadline - now)))
            for sock in ready:
                try:
                    data, peer = sock.recvfrom(MAX_DATAGRAM)
                except OSError:  # an error queued by a request that went nowhere
                    continue
                teacher = parse_announcement(data, peer[0])
                if teacher is not None:
                    found[(teacher.host, teacher.port)] = teacher
    finally:
        for sock in sockets:
            sock.close()
    return sorted(found.values(), key=lambda item: (item.room, item.name, item.host))


# The teacher's computer is in the same network: never through the proxy of the school, whose address is not the student's.
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _ask(teacher: Teacher, path: str, message: dict, timeout: float) -> dict:
    request = urllib.request.Request(f"http://{teacher.host}:{teacher.port}{path}",
                                     data=json.dumps(message).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
    try:
        with _DIRECT.open(request, timeout=timeout) as response:
            return parse_object(response.read(2 * MAX_KEY))
    except urllib.error.HTTPError as error:
        try:
            reason = parse_object(error.read(MAX_BODY)).get("reason")
        except (PairingError, OSError):
            reason = ""
        raise PairingError(f"{teacher.host} refused: {error}", reason if reason in ("code", "closed", "computer") else "") from error
    except (OSError, http.client.HTTPException) as error:
        raise PairingError(f"{teacher.host} does not answer: {error}") from error


def pair(teacher: Teacher, typed: str, timeout: float = 10) -> Paired:
    """Prove the typed code to the teacher's computer, and take the key once it has proved the same code."""

    if teacher.pairing != PAIRING:
        raise PairingError("the teacher's computer pairs in another way", "older")
    nonce, exponent = secrets.token_hex(16), secrets.randbits(512)
    about = (teacher.backend, teacher.room, teacher.name, teacher.host, nonce)
    x = f"{pow(_base(clean_code(typed), about), exponent, PRIME):x}"
    begun = _ask(teacher, START_PATH, {"x": x, "nonce": nonce}, timeout)
    session, y, other = begun.get("session"), begun.get("y"), begun.get("nonce")
    if not all(isinstance(text, str) for text in (session, y, other)):
        raise PairingError("the teacher's computer did not answer as it should")
    shared = _power(y, exponent)
    if shared is None:
        raise PairingError("the teacher's computer did not answer as it should")
    secret = _secret(shared, *about, session, other, x, y)
    ended = _ask(teacher, FINISH_PATH, {"session": session, "proof": _proof(secret, "student")}, timeout)
    key = ended.get("key")
    if not isinstance(key, str) or not _same(ended.get("proof"), _proof(secret, "teacher", key)):
        raise PairingError("the teacher's computer does not have this code", "code")
    try:
        data = base64.b64decode(key, validate=True)
    except ValueError as error:
        raise PairingError("the teacher's computer did not send a key") from error
    if not data or len(data) > MAX_KEY or b"-----BEGIN " not in data:
        raise PairingError("the teacher's computer did not send a key")
    return Paired(data, session, secret)


def register(teacher: Teacher, paired: Paired, student: Student, timeout: float = 10) -> None:
    _ask(teacher, REGISTER_PATH, {"session": paired.session, "student": student.as_json(),
                                  "proof": _registration_proof(paired.secret, student)}, timeout)
