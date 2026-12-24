#!/usr/bin/env python3
"""m.py: one machine of the ubiquity trial, driven inside the lab (remote/lab.sh --in m27-ubiquity 'python3 .../m.py ...').
  create NAME bios|uefi ISO|- DISK[:SIZEG|:base=FILE] [DISK2...]   a machine caramconv-NAME, started (uefi: Secure Boot, Microsoft's keys)
  sh NAME [SECONDS]      stdin is a script, run as root through the guest agent; prints output, exit status is the script's
  bg NAME                the same, but goes on by itself; output in /tmp/bg.log of the machine
  put NAME FILE PATH     a small file into the machine
  do NAME 'CMD; CMD'     shot X | key a-b | type TEXT | click X Y [right|double] | drag X Y X2 Y2 | sleep S
  wait NAME SECONDS      until the guest agent answers
  state|start|off|kill|eject NAME      off: a clean shutdown
"""
import base64, json, os, struct, subprocess, sys, time
V = ["virsh", "-c", "qemu:///system"]; D = os.environ["CARAMCONV_DIR"] + "/disks/"; OUT = os.environ["LAB_OUT"]
SYMS = {" ": "spc", "\n": "ret", "-": "minus", "=": "equal", "[": "bracket_left", "]": "bracket_right", "\\": "backslash", ";": "semicolon",
        "'": "apostrophe", "`": "grave_accent", ",": "comma", ".": "dot", "/": "slash"}
SHIFTED = {"_": "minus", "+": "equal", "|": "backslash", ":": "semicolon", '"': "apostrophe", "~": "grave_accent", "<": "comma", ">": "dot",
           "?": "slash", "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9", ")": "0"}


def virsh(*a, check=True, quiet=False):
    r = subprocess.run([*V, *a], capture_output=True, text=True)
    if r.returncode and check: sys.exit(f"virsh {a[0]}: {r.stderr.strip()}" if not quiet else 1)
    return r


def agent(n, command, timeout=20, check=True, **args):
    r = virsh("qemu-agent-command", n, json.dumps({"execute": command, "arguments": args}), "--timeout", str(timeout), check=check)
    return json.loads(r.stdout)["return"] if r.returncode == 0 else None


def execute(n, path, argv, stdin=b"", limit=60):
    pid = agent(n, "guest-exec", path=path, arg=argv, **{"input-data": base64.b64encode(stdin).decode(), "capture-output": True})["pid"]
    end = time.time() + limit
    while time.time() < end:
        s = agent(n, "guest-exec-status", pid=pid)
        if s["exited"]:
            for k in ("out-data", "err-data"): sys.stdout.write(base64.b64decode(s.get(k, "")).decode("utf-8", "replace"))
            sys.stdout.flush(); return s.get("exitcode", 1)
        time.sleep(0.5)
    print(f"m.py: still runs after {limit} s"); return 124


def qmp(n, command, **args):
    r = json.loads(virsh("qemu-monitor-command", n, json.dumps({"execute": command, "arguments": args})).stdout)
    if "error" in r: sys.exit(str(r["error"]))
    return r


def keys(n, combo):
    qmp(n, "send-key", keys=[{"type": "qcode", "data": k} for k in combo.split("-")], **{"hold-time": 40}); time.sleep(0.09)


def char(c):
    if c.isalpha() and c.isascii(): return ("shift-" if c.isupper() else "") + c.lower()
    return c if c.isdigit() else SYMS[c] if c in SYMS else "shift-" + SHIFTED[c]


def shot(n, name):
    p = f"{OUT}/{name}.png"; os.makedirs(os.path.dirname(p), exist_ok=True); virsh("screenshot", n, p); return p


def pointer(n, x, y):
    with open(shot(n, ".size"), "rb") as f: w, h = struct.unpack(">II", f.read(24)[16:24])
    qmp(n, "input-send-event", events=[{"type": "abs", "data": {"axis": a, "value": int(v * 32767 / (m - 1))}} for a, v, m in (("x", x, w), ("y", y, h))]); time.sleep(0.12)


def button(n, b, down): qmp(n, "input-send-event", events=[{"type": "btn", "data": {"down": down, "button": b}}]); time.sleep(0.08)


def do(n, text):
    for c in filter(None, (c.strip() for c in text.split(";"))):
        w, _, rest = c.partition(" ")
        if w == "shot": print(shot(n, rest))
        elif w == "key": [keys(n, k) for k in rest.split()]
        elif w == "type": [keys(n, char(k)) for k in rest]
        elif w == "sleep": time.sleep(float(rest))
        elif w == "click":
            x, y, *how = rest.split(); pointer(n, float(x), float(y)); b = "right" if how[:1] == ["right"] else "left"
            for _ in range(2 if how[:1] == ["double"] else 1): button(n, b, True); button(n, b, False)
        elif w == "drag":
            x, y, x2, y2 = map(float, rest.split()); pointer(n, x, y); button(n, "left", True)
            for i in range(1, 9): pointer(n, x + (x2 - x) * i / 8, y + (y2 - y) * i / 8)
            button(n, "left", False)
        else: sys.exit(f"unknown: {w}")


def create(n, firmware, iso, *disks):
    a = ["virt-install", "--connect", "qemu:///system", "--name", n, "--memory", "4096", "--vcpus", "4", "--cpu", "host-passthrough", "--os-variant", "ubuntu24.04",
         "--network", "network=default,model=virtio", "--graphics", "spice", "--video", "virtio", "--channel", "unix,target.type=virtio,target.name=org.qemu.guest_agent.0",
         "--noautoconsole", "--serial", f"file,path={OUT}/{n}.serial"]
    if firmware == "uefi": a += ["--boot", "firmware=efi,firmware.feature0.name=secure-boot,firmware.feature0.enabled=yes,firmware.feature1.name=enrolled-keys,firmware.feature1.enabled=yes"]
    for i, d in enumerate(disks):
        name, _, how = d.partition(":"); path = f"{D}caramconv-{name}.qcow2"
        if not os.path.exists(path):
            c = ["qemu-img", "create", "-q", "-f", "qcow2"]
            c += ["-F", "qcow2", "-b", D + how[5:], path] if how.startswith("base=") else [path, how]
            subprocess.run(c, check=True)
        a += ["--disk", f"path={path},format=qcow2,bus=virtio,discard=unmap,boot.order={i + 1 if i == 0 else i + 2}"]
    if iso != "-": a += ["--disk", f"path={iso},device=cdrom,boot.order=2"]
    sys.exit(subprocess.run([*a, "--import"]).returncode)


cmd, n, *rest = sys.argv[1:]; n = "caramconv-" + n
if cmd == "create": create(n, *rest)
elif cmd == "sh": sys.exit(execute(n, "/bin/bash", ["-s"], sys.stdin.buffer.read(), float(rest[0]) if rest else 60))
elif cmd == "bg": execute(n, "/bin/bash", ["-c", "cat > /tmp/bg.sh; setsid bash /tmp/bg.sh > /tmp/bg.log 2>&1 < /dev/null & "], sys.stdin.buffer.read()); print("started")
elif cmd == "put":
    data = open(rest[0], "rb").read(); h = agent(n, "guest-file-open", path=rest[1], mode="w")
    for i in range(0, len(data), 40000): agent(n, "guest-file-write", handle=h, **{"buf-b64": base64.b64encode(data[i:i + 40000]).decode()})
    agent(n, "guest-file-close", handle=h); print(len(data), "bytes")
elif cmd == "do": do(n, rest[0])
elif cmd == "wait":
    end = time.time() + float(rest[0])
    while time.time() < end:
        if agent(n, "guest-ping", timeout=3, check=False) is not None: print("answers"); sys.exit(0)
        time.sleep(2)
    sys.exit(print("no answer yet") or 1)
elif cmd == "state": print(virsh("domstate", n).stdout.strip())
elif cmd == "start": virsh("start", n)
elif cmd == "off": virsh("shutdown", n)
elif cmd == "kill": virsh("destroy", n)
elif cmd == "eject": virsh("change-media", n, "sda", "--eject", "--force", check=False)
else: sys.exit(__doc__)
