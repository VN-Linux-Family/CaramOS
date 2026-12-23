"""Tests of tools/qa/convert: the Mint machines of the conversion runs (plan-phase-3.md Task 10).

No machine is started and nothing reaches the network: virsh, virt-install, qemu-img, curl and vm-dev.sh are stubs
that write down how they were called, and serve.py builds its page with sockets switched off.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import textwrap
import unittest
import unittest.mock
from pathlib import Path

CONVERT = Path(__file__).resolve().parents[1] / "convert"
QA = CONVERT.parent
REPO = QA.parents[1]
MAKE_VM = CONVERT / "make-vm.sh"
SEED = CONVERT / "seed-person.sh"
ISO_KEY = QA / "keys/linuxmint-iso.gpg"
# Mint's ISO signing key, as Mint's installation guide publishes it (keys/README.md).
ISO_KEY_FINGERPRINT = "27DEB15644C6B3CF3BD7D291300F846BA25BAE09"
PREFIX = "caramconv-"
# virsh commands whose first argument after the options is a domain.
VIRSH_DOMAIN_COMMANDS = {
    "start", "shutdown", "destroy", "undefine", "dominfo", "domstate", "domifaddr", "snapshot-create-as",
    "snapshot-revert", "snapshot-delete", "snapshot-list", "change-media", "screenshot", "send-key", "reboot",
}


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"convert_{name}", CONVERT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up there
    spec.loader.exec_module(module)
    return module


serve = _load("serve")
drive = _load("drive")

STUB = r"""#!/bin/bash
# Writes down its name and arguments, one call per line (shell-quoted), and answers what make-vm.sh asks.
{ printf '%s' "$(basename "$0")"; printf ' %q' "$@"; printf '\n'; } >> "$STUB_LOG"
name="$(basename "$0")"
if [ "$name" = virsh ]; then
  for a in "$@"; do
    case "$a" in
      list) [ -z "${STUB_LIST_RC:-}" ] || exit "$STUB_LIST_RC"
        # Without --all, virsh lists the active domains: running and paused ones.
        if [[ " $* " == *" --all "* ]]; then printf '%b' "${STUB_ALL:-}"; else printf '%b' "${STUB_ACTIVE:-}"; fi; exit 0 ;;
      domstate) printf '%s\n' "${STUB_STATE:-shut off}"; exit 0 ;;
      dominfo) exit "${STUB_DOMINFO_RC:-1}" ;;
    esac
  done
fi
if [ "$name" = qemu-img ]; then : > "${@: -2:1}"; fi
if [ "$name" = curl ]; then
  while [ $# -gt 0 ]; do [ "$1" = -o ] && { printf 'not an ISO' > "$2"; }; shift; done
fi
if [ "$name" = vm-dev.sh ]; then
  printf 'VM_DOMAIN=%s\nREMOTE_USER=%s\n' "$VM_DOMAIN" "$REMOTE_USER" >> "$STUB_LOG"
  if [ "$1" = bootstrap ] && [ -n "${STUB_BOOTSTRAP_FAILS:-}" ] && [ ! -e "$STUB_LOG.failed" ]; then
    : > "$STUB_LOG.failed"; exit 1
  fi
fi
exit 0
"""


class Stubs:
    """A PATH with stub virsh, virt-install, qemu-img, curl, ssh, rsync and a stub vm-dev.sh."""

    def __init__(self, tmp: Path):
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.log = tmp / "calls.log"
        self.log.touch()
        for name in ("virsh", "virt-install", "qemu-img", "curl", "ssh", "rsync", "vm-dev.sh"):
            path = self.bin / name
            path.write_text(STUB)
            path.chmod(0o755)
        # vm-common.sh beside vm-dev.sh: make-vm.sh calls vm_push and vm_wait_ssh of it.
        (self.bin / "vm-common.sh").write_text(
            'vm_push() { printf "vm_push %s\\nVM_DOMAIN=%s\\n" "$*" "$VM_DOMAIN" >> "$STUB_LOG"; }\n'
            'vm_run() { printf "vm_run %s\\nVM_DOMAIN=%s\\n" "$*" "$VM_DOMAIN" >> "$STUB_LOG"; }\n'
            'vm_wait_ssh() { printf "vm_wait_ssh %s\\nVM_DOMAIN=%s\\n" "$*" "$VM_DOMAIN" >> "$STUB_LOG"; }\n'
        )
        self.dir = tmp / "store"
        (self.dir / "iso").mkdir(parents=True)
        (self.dir / "disks").mkdir()
        self.meminfo = tmp / "meminfo"
        self.meminfo.write_text("MemTotal: 16000000 kB\nMemAvailable: 9000000 kB\n")

    def env(self, **extra: str) -> dict[str, str]:
        env = dict(os.environ)
        env.update(
            PATH=f"{self.bin}:{env['PATH']}",
            STUB_LOG=str(self.log),
            CARAMCONV_DIR=str(self.dir),
            CARAMCONV_VM_DEV=str(self.bin / "vm-dev.sh"),
            CARAMCONV_MEMINFO=str(self.meminfo),
            CARAMCONV_BOOT_WAIT="0",
            LC_ALL="C.UTF-8",
        )
        env.pop("CARAMCONV_DRY_RUN", None)
        env.pop("CARAMCONV_MAX_RUNNING", None)
        env.update(extra)
        return env

    def calls(self) -> list[list[str]]:
        return [shlex.split(line) for line in self.log.read_text().splitlines() if line.strip()]


def make_vm(stubs: Stubs, *args: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(MAKE_VM), *args], env=stubs.env(**env), capture_output=True, text=True, timeout=60
    )


def virsh_domains(calls: list[list[str]]) -> list[str]:
    """Every domain that a virsh call named."""

    domains = []
    for call in calls:
        if call[0] != "virsh":
            continue
        words = call[1:]
        if words[:1] == ["-c"]:
            words = words[2:]
        if words and words[0] in VIRSH_DOMAIN_COMMANDS:
            rest = [w for w in words[1:] if not w.startswith("-")]
            domains.append(rest[0])
    return domains


def isos() -> list[dict[str, str]]:
    out = subprocess.run(["bash", str(MAKE_VM), "isos"], capture_output=True, text=True, check=True).stdout
    keys = ("id", "release", "edition", "folder", "file", "sha256", "method")
    return [dict(zip(keys, line.split("\t"))) for line in out.splitlines()]


class OnlyOwnDomainsTest(unittest.TestCase):
    """make-vm.sh names no domain but caramconv-*, and starts one only when no other of them runs."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.stubs = Stubs(self.tmp)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_only_own_domains(self) -> None:
        # Base disk present for create; each command as a person would type it, also with the prefix given.
        (self.stubs.dir / "disks/base-m223c.qcow2").write_text("")
        commands = [
            ("create", "m223c", "m223c"),
            ("start", "m223c"),
            ("start", "caramconv-m223c"),
            ("stop", "m223c"),
            ("destroy", "m223c"),
            ("snapshot", "m223c", "seeded"),
            ("reset", "m223c"),
            ("shot", "m223c", str(self.tmp / "a.png")),
            ("run", "m223c", "/bin/true"),
            ("seed", "m223c", "--input-method"),
            ("drive", "m223c", "handler"),
            ("push", "m223c"),
            ("delete", "m223c"),
        ]
        for command in commands:
            result = make_vm(self.stubs, *command, STUB_ALL="caram2a\\ncaramconv-m223c\\n")
            self.assertEqual(result.returncode, 0, f"{command}: {result.stderr}")
        calls = self.stubs.calls()
        domains = virsh_domains(calls) + [
            line[0].split("=", 1)[1] for line in calls if line[0].startswith("VM_DOMAIN=")
        ]
        self.assertGreater(len(domains), 12)
        self.assertEqual({d for d in domains if not d.startswith(PREFIX)}, set())
        self.assertEqual({d for d in domains}, {"caramconv-m223c"}, "the prefix is never given twice")
        virt_install = [c for c in calls if c[0] == "virt-install"]
        self.assertEqual(len(virt_install), 1)
        self.assertEqual(virt_install[0][virt_install[0].index("--name") + 1], "caramconv-m223c")

    def test_names_that_are_not_a_machine_are_refused(self) -> None:
        for name in ("", "../x", "a b", "-x", "caramconv-", "X1", "a" * 41, "m223c;reboot"):
            result = make_vm(self.stubs, "start", name)
            self.assertNotEqual(result.returncode, 0, name)
        self.assertEqual(virsh_domains(self.stubs.calls()), [])

    def test_one_at_a_time(self) -> None:
        refused = make_vm(self.stubs, "start", "m223c", STUB_ACTIVE="caram2a\\ncaramconv-m221x\\n")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("caramconv-m221x is running", refused.stderr)
        self.assertNotIn("start", [c[3] for c in self.stubs.calls() if c[0] == "virsh" and len(c) > 3])
        # Another session's VM is not ours to count.
        started = make_vm(self.stubs, "start", "m223c", STUB_ACTIVE="caram2a\\n")
        self.assertEqual(started.returncode, 0, started.stderr)
        self.assertIn(["virsh", "-c", "qemu:///system", "start", "caramconv-m223c"], self.stubs.calls())

    def test_a_host_with_room_may_say_two(self) -> None:
        one = {"STUB_ACTIVE": "caramconv-m221x\\nother-vm\\n", "CARAMCONV_MAX_RUNNING": "2"}
        allowed = make_vm(self.stubs, "start", "m223c", **one)
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        self.assertIn(["virsh", "-c", "qemu:///system", "start", "caramconv-m223c"], self.stubs.calls())
        two = dict(one, STUB_ACTIVE="caramconv-m221x\\ncaramconv-m220c\\n")
        refused = make_vm(self.stubs, "start", "m223c", **two)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("caramconv-m220c", refused.stderr)
        nonsense = make_vm(self.stubs, "start", "m223c", **dict(one, CARAMCONV_MAX_RUNNING="many"))
        self.assertNotEqual(nonsense.returncode, 0)

    def test_reset_puts_the_clock_right(self) -> None:
        """A snapshot brings its own time back; days later apt would refuse lists from "the future"."""

        result = make_vm(self.stubs, "reset", "m223c")
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.stubs.log.read_text()
        self.assertRegex(text, r"snapshot-revert caramconv-m223c(.|\n)*vm_wait_ssh(.|\n)*vm_run after-revert.sh \d{10} 1")

    def test_no_start_when_virsh_does_not_answer(self) -> None:
        result = make_vm(self.stubs, "start", "m223c", STUB_LIST_RC="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(["virsh", "-c", "qemu:///system", "start", "caramconv-m223c"], self.stubs.calls())

    def test_short_of_memory_is_refused(self) -> None:
        self.stubs.meminfo.write_text("MemAvailable: 3000000 kB\n")
        result = make_vm(self.stubs, "start", "m223c")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("memory", result.stderr)
        self.assertNotIn("start", [w for c in self.stubs.calls() if c[0] == "virsh" for w in c])

    def test_delete_never_removes_a_base_disk(self) -> None:
        base = self.stubs.dir / "disks/base-m223c.qcow2"
        base.write_text("base")
        overlay = self.stubs.dir / "disks/caramconv-base-m223c.qcow2"
        overlay.write_text("overlay")
        result = make_vm(self.stubs, "delete", "base-m223c")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(base.exists())

    def test_delete_stops_a_paused_machine_and_cleans_up_a_half_made_one(self) -> None:
        overlay = self.stubs.dir / "disks/caramconv-m223c.qcow2"
        overlay.write_text("overlay")
        result = make_vm(self.stubs, "delete", "m223c", STUB_STATE="paused", STUB_DOMINFO_RC="0")
        self.assertEqual(result.returncode, 0, result.stderr)
        words = [c[3] for c in self.stubs.calls() if c[0] == "virsh"]
        self.assertLess(words.index("destroy"), words.index("undefine"))
        self.assertFalse(overlay.exists())
        # create failed after qemu-img: there is a disk and no domain.
        overlay.write_text("overlay")
        self.stubs.log.write_text("")
        result = make_vm(self.stubs, "delete", "m223c", STUB_DOMINFO_RC="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("undefine", [c[3] for c in self.stubs.calls() if c[0] == "virsh"])
        self.assertFalse(overlay.exists())

    def vm_dev_steps(self) -> list[tuple[str, str]]:
        """(step, account) of every call of vm-dev.sh."""

        calls = self.stubs.calls()
        return [
            (call[1], calls[i + 2][0].split("=", 1)[1]) for i, call in enumerate(calls) if call[0] == "vm-dev.sh"
        ]

    def test_base_installs_and_keeps_only_the_disk(self) -> None:
        (self.stubs.dir / "iso/linuxmint-22.3-cinnamon-64bit.iso").write_text("")
        result = make_vm(self.stubs, "base", "m223c", STUB_BOOTSTRAP_FAILS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        # The first bootstrap came before the desktop was there: typed once more.
        self.assertEqual(
            self.vm_dev_steps(),
            [("bootstrap", "mint"), ("bootstrap", "mint"), ("setup", "mint"), ("install-to-disk", "mint"),
             ("bootstrap", "caram"), ("setup", "caram"), ("run", "caram"), ("down", "caram")],
        )
        self.assertIn("undefine", [c[3] for c in self.stubs.calls() if c[0] == "virsh"])
        base = self.stubs.dir / "disks/base-m223c.qcow2"
        self.assertEqual(base.stat().st_mode & 0o222, 0, "a base disk is read-only")
        again = make_vm(self.stubs, "base", "m223c")
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("made once", again.stderr)

    def test_live_machine_uses_the_live_account(self) -> None:
        (self.stubs.dir / "iso/lmde-7-cinnamon-64bit.iso").write_text("")
        result = make_vm(self.stubs, "base", "lmde7")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.vm_dev_steps(), [("bootstrap", "mint"), ("setup", "mint"), ("run", "mint")])
        calls = self.stubs.calls()
        mark = next(c for c in calls if c[:2] == ["vm-dev.sh", "run"])
        self.assertEqual(mark[3:], ["mark", "lmde7"], "drive.py looks for the mark")
        self.assertIn(
            ["virsh", "-c", "qemu:///system", "snapshot-create-as", "caramconv-base-lmde7", "clean"],
            [c[:6] for c in calls],
        )
        self.stubs.log.write_text("")
        self.assertEqual(make_vm(self.stubs, "drive", "base-lmde7", "handler").returncode, 0)
        self.assertEqual(self.vm_dev_steps(), [("run", "mint")])

    def test_drive_as_another_account(self) -> None:
        result = make_vm(self.stubs, "drive", "m223c", "--as", "gounikey", "handler")
        self.assertEqual(result.returncode, 0, result.stderr)
        call = next(c for c in self.stubs.calls() if c[0] == "vm-dev.sh")
        # Not --gui: caram, who runs it, is not the one logged in.
        self.assertEqual(call[1:], ["run", str(CONVERT / "guest.sh"), "drive", "--as", "gounikey", "handler"])

    def test_dry_run_prints_and_calls_nothing(self) -> None:
        result = make_vm(self.stubs, "--dry-run", "base", "m223c")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.stubs.calls(), [], "a dry run calls no program, not even a query")
        lines = [shlex.split(line[2:]) for line in result.stdout.splitlines() if line.startswith("+ ")]
        programs = [line[0] if line[0] != "env" else next(w for w in line[1:] if "=" not in w) for line in lines]
        self.assertIn("qemu-img", programs)
        install = next(line for line in lines if line[0] == "virt-install")
        self.assertEqual(install[install.index("--name") + 1], "caramconv-base-m223c")
        self.assertEqual(install[install.index("--memory") + 1], "4096")
        self.assertEqual(install[install.index("--vcpus") + 1], "2")
        self.assertIn(f"path={self.stubs.dir}/disks/base-m223c.qcow2,format=qcow2,bus=virtio", install)
        self.assertIn(str(self.stubs.dir / "iso/linuxmint-22.3-cinnamon-64bit.iso"), install)
        qemu = next(line for line in lines if line[0] == "qemu-img")
        self.assertEqual(qemu[-1], "30G")
        steps = [w for line in lines for w in line if w in ("bootstrap", "setup", "install-to-disk", "down")]
        self.assertEqual(steps, ["bootstrap", "setup", "install-to-disk", "bootstrap", "setup", "down"])
        domains = [w.split("=", 1)[1] for line in lines for w in line if w.startswith("VM_DOMAIN=")]
        self.assertEqual(set(domains), {"caramconv-base-m223c"})

        create = make_vm(self.stubs, "--dry-run", "create", "m223c", "m223c")
        self.assertEqual(create.returncode, 0, create.stderr)
        self.assertIn(
            f"+ qemu-img create -f qcow2 -F qcow2 -b {self.stubs.dir}/disks/base-m223c.qcow2 "
            f"{self.stubs.dir}/disks/caramconv-m223c.qcow2 30G",
            create.stdout,
        )
        self.assertIn("snapshot-create-as caramconv-m223c clean", create.stdout)
        self.assertEqual(self.stubs.calls(), [])

    def test_without_a_place_nothing_is_fetched(self) -> None:
        result = make_vm(self.stubs, "fetch", "m223c", CARAMCONV_DIR="")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("controller", result.stderr)
        self.assertEqual(self.stubs.calls(), [])


class PinnedIsosTest(unittest.TestCase):
    """Every ISO is pinned, and the pin is the line in Mint's signed sha256sum.txt for its release."""

    def test_every_iso_is_pinned(self) -> None:
        rows = isos()
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        # qa.md 2.3: every Mint machine of the conversion runs has its ISO.
        needed = {
            ("22", "cinnamon"), ("22.1", "xfce"), ("22.2", "cinnamon"), ("22.3", "cinnamon"), ("22.3", "xfce"),
            ("22.3", "mate"), ("27", "cinnamon"), ("lmde7", "cinnamon"), ("21.3", "cinnamon"),
        }
        self.assertLessEqual(needed, {(r["release"], r["edition"]) for r in rows})
        with tempfile.TemporaryDirectory() as home:
            os.chmod(home, 0o700)
            for row in rows:
                with self.subTest(iso=row["id"]):
                    self.assertRegex(row["sha256"], r"^[0-9a-f]{64}$")
                    self.assertIn(row["method"], ("preseed", "live"))
                    folder = "lmde" if row["folder"] == "debian" else row["folder"].removeprefix("stable/")
                    sums = CONVERT / "sums" / folder
                    status = subprocess.run(
                        ["gpgv", "--homedir", home, "--status-fd", "1", "--keyring", str(ISO_KEY),
                         str(sums / "sha256sum.txt.gpg"), str(sums / "sha256sum.txt")],
                        capture_output=True, text=True,
                    ).stdout
                    valid = re.findall(r"^\[GNUPG:\] VALIDSIG ([0-9A-F]{40}) ", status, re.MULTILINE)
                    self.assertEqual(valid, [ISO_KEY_FINGERPRINT], status)
                    self.assertNotRegex(status, r"(BADSIG|ERRSIG|EXPKEYSIG|REVKEYSIG|NO_PUBKEY)")
                    lines = dict(
                        (name.lstrip("*"), digest)
                        for digest, name in (l.split() for l in (sums / "sha256sum.txt").read_text().splitlines())
                    )
                    self.assertEqual(lines.get(row["file"]), row["sha256"])

    def test_iso_key_is_mints(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            os.chmod(home, 0o700)
            colons = subprocess.run(
                ["gpg", "--homedir", home, "--with-colons", "--show-keys", str(ISO_KEY)],
                capture_output=True, text=True, check=True,
            ).stdout
        fingerprints = [line.split(":")[9] for line in colons.splitlines() if line.startswith("fpr:")]
        self.assertEqual(fingerprints[0], ISO_KEY_FINGERPRINT)
        readme = (QA / "keys/README.md").read_text(encoding="utf-8")
        self.assertIn("linuxmint-iso.gpg", readme)

    def test_a_download_that_differs_is_removed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stubs = Stubs(Path(tmp))
            result = make_vm(stubs, "fetch", "m223c")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("pinned a081ab202cfda17f6924128dbd2de8b63518ac0531bcfe3f1a1b88097c459bd4", result.stderr)
            self.assertEqual(list((stubs.dir / "iso").iterdir()), [])
            curl = [c for c in stubs.calls() if c[0] == "curl"]
            self.assertEqual(
                curl[0][-1], "https://mirrors.edge.kernel.org/linuxmint/stable/22.3/linuxmint-22.3-cinnamon-64bit.iso"
            )


class ServeTest(unittest.TestCase):
    """serve.py: a page and a small repository built offline, served on the VM network only."""

    def test_no_real_server_in_serve(self) -> None:
        # Served only on an address of the VM bridge: never a wildcard, loopback or public address.
        bridge = ["192.168.122.1"]
        self.assertEqual(serve.allowed_bind("192.168.122.1", bridge), "192.168.122.1")
        for address in ("0.0.0.0", "::", "127.0.0.1", "8.8.8.8", "192.168.1.5", "", "localhost", "fe80::1"):
            with self.subTest(address=address), self.assertRaises(serve.Refused):
                serve.allowed_bind(address, bridge)
        for address in ("8.8.8.8", "0.0.0.0", "127.0.0.1"):
            with self.subTest(listed=address), self.assertRaises(serve.Refused):
                serve.allowed_bind(address, [address])
        # The only server the script names is the test PPA, as the text of test.sources.
        urls = set(re.findall(r"https?://[^\s\"'{}]+", (CONVERT / "serve.py").read_text()))
        self.assertEqual(urls, {serve.TEST_PPA})
        self.assertEqual(serve.TEST_PPA, "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu")
        # build works with every socket switched off.
        with tempfile.TemporaryDirectory() as tmp:
            out = self._build(Path(tmp), ppa_key=True)
            index = (out / "index.html").read_text()
            self.assertEqual(re.findall(r'href="([^"]+)"', index), ["caramos-convert_1.0.0_all.deb"])
            self.assertEqual(
                (out / "late-unit.sources").read_text(),
                "Types: deb\nURIs: http://192.168.122.1:8471/repo/\nSuites: ./\nTrusted: yes\n",
            )
            sources = (out / "test.sources").read_text()
            self.assertIn(f"URIs: {serve.TEST_PPA}\n", sources)
            self.assertIn("Signed-By:\n -----BEGIN PGP PUBLIC KEY BLOCK-----\n .\n", sources)
            self.assertNotIn("launchpad", sources.replace(serve.TEST_PPA, ""))

    def test_serve_refuses_without_the_bridge(self) -> None:
        result = subprocess.run(
            [sys.executable, "-I", str(CONVERT / "serve.py"), "serve", "/nonexistent", "--bind", "0.0.0.0"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("not an address of the VM network only", result.stderr)

    def test_late_unit_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = self._build(Path(tmp), ppa_key=False)
            self.assertFalse((out / "test.sources").exists())
            repo = out / "repo"
            deb = repo / "caramconv-late-unit_1.0_all.deb"
            control = subprocess.run(["dpkg-deb", "-f", str(deb)], capture_output=True, text=True, check=True).stdout
            self.assertIn("Package: caramconv-late-unit\n", control)
            work = Path(tmp) / "x"
            subprocess.run(["dpkg-deb", "-R", str(deb), str(work)], check=True)
            postinst = (work / "DEBIAN/postinst").read_text()
            self.assertIn("systemctl start caramconv-late.service", postinst)
            self.assertTrue(os.access(work / "DEBIAN/postinst", os.X_OK))
            unit = (work / "usr/lib/systemd/system/caramconv-late.service").read_text()
            self.assertIn("\nAfter=multi-user.target\n", unit)
            self.assertNotIn("[Install]", unit)
            listing = subprocess.run(["dpkg-deb", "-c", str(deb)], capture_output=True, text=True, check=True).stdout
            self.assertNotIn(os.environ.get("USER", "nobody") + "/", listing.replace("root/root", ""))
            import hashlib

            packages = (repo / "Packages").read_text()
            self.assertIn("Filename: ./caramconv-late-unit_1.0_all.deb\n", packages)
            self.assertIn(f"SHA256: {hashlib.sha256(deb.read_bytes()).hexdigest()}\n", packages)
            release = (repo / "Release").read_text()
            self.assertIn(f" {hashlib.sha256(packages.encode()).hexdigest()} {len(packages.encode())} Packages\n", release)

    def _build(self, tmp: Path, *, ppa_key: bool) -> Path:
        deb = tmp / "caramos-convert_1.0.0_all.deb"
        deb.write_bytes(b"!<arch>\n")
        args = ["build", str(tmp / "out"), "--deb", str(deb), "--host", "192.168.122.1"]
        if ppa_key:
            key = tmp / "key.asc"
            key.write_text("-----BEGIN PGP PUBLIC KEY BLOCK-----\n\nmQINBGF\n=abcd\n-----END PGP PUBLIC KEY BLOCK-----\n")
            args += ["--ppa-key", str(key)]
        # Every connection fails: build must not need one.
        guard = textwrap.dedent(
            """
            import runpy, socket, sys
            def refuse(*args, **kwargs):
                raise OSError("no network in this test")
            socket.socket.connect = refuse
            socket.create_connection = refuse
            socket.getaddrinfo = refuse
            sys.argv = sys.argv[1:]
            runpy.run_path(sys.argv[0], run_name="__main__")
            """
        )
        subprocess.run(
            [sys.executable, "-I", "-c", guard, str(CONVERT / "serve.py"), *args],
            check=True, capture_output=True, timeout=60,
        )
        return tmp / "out"


class DriveTest(unittest.TestCase):
    """drive.py's choices on a page, and the comparison with caramos-convert's Pre-Depends."""

    E = drive.Element

    def test_never_opens_details(self) -> None:
        page = [self.E("push button", "Details"), self.E("toggle button", "Chi tiết"), self.E("push button", "_Terminal")]
        for state in (drive.State(), drive.State(clicked_install=True), drive.State(typed_password=True)):
            what, element = drive.next_action(page, state, True)
            self.assertIn(what, ("wait", "done"))
            self.assertIsNone(element)
        # Not even when a label list is extended with a word that opens them.
        with unittest.mock.patch.object(drive, "INSTALL_LABELS", (*drive.INSTALL_LABELS, "details")):
            self.assertEqual(drive.next_action(page, drive.State(), True), ("wait", None))

    def test_install_then_password_then_end(self) -> None:
        state = drive.State()
        page = [self.E("label", "caramos-convert"), self.E("push button", "Chi tiết"), self.E("push button", "Cài đặt")]
        self.assertEqual(drive.next_action(page, state, True), ("click", page[2]))
        state.clicked_install = True
        dialog = [self.E("password text", ""), self.E("push button", "Hủy"), self.E("push button", "Xác thực")]
        self.assertEqual(drive.next_action(dialog, state, True), ("password", dialog[0]))
        state.typed_password = True
        # The password goes off with Return; Cinnamon never says that its button "Xác thực" can be pressed.
        self.assertEqual(drive.next_action(dialog, state, True), ("wait", None))
        refusal = [self.E("label", "Máy này chưa chuyển được"), self.E("push button", "Details"), self.E("push button", "Close")]
        self.assertEqual(drive.next_action(refusal, state, True), ("done", None))

    # Captain's window as Mint 22.3 shows it to AT-SPI (first run, 23/12/2026).
    def captain(self, *content, sensitive: bool = True) -> list:
        title = [self.E("push button", n, sensitive=sensitive, window_button=True) for n in ("Minimize", "Maximize", "Close")]
        return [self.E("frame", "caramos-convert", sensitive=sensitive), *title, *content]

    def test_captain_from_the_first_page_to_its_end(self) -> None:
        state = drive.State()
        install = self.E("push button", "Install Package")
        self.assertEqual(drive.next_action(self.captain(install), state, True), ("click", install))
        state.clicked_install = state.typed_password = True
        grey = self.E("push button", "Install Package", sensitive=False)
        # Between the click and the password window, and while it works: the title bar's Close is not the end.
        self.assertEqual(drive.next_action(self.captain(grey), state, True), ("wait", None))
        busy = [self.E("dialog", "Đang cài đặt tập tin"), self.E("progress bar", ""), self.E("push button", "Cancel")]
        self.assertEqual(drive.next_action(self.captain(grey, sensitive=False) + busy, state, True), ("wait", None))
        # Its last page has no button of its own.
        success = self.captain(self.E("label", "The installation was successful"))
        self.assertEqual(drive.next_action(success, state, True), ("done", None))
        failed = [self.E("dialog", ""), self.E("label", "Hoạt động gói thất bại"), self.E("toggle button", "Chi tiết"),
                  self.E("push button", "Close")]
        self.assertEqual(drive.next_action(self.captain(grey, sensitive=False) + failed, state, True), ("done", None))

    def test_captain_is_a_python_script_for_at_spi(self) -> None:
        for name in ("captain", "captain.py", "Captain.py"):
            self.assertTrue(drive.is_app(name, ("captain", "gdebi-gtk")), name)
        self.assertFalse(drive.is_app("mintwelcome.py", ("captain", "gdebi-gtk")))
        self.assertFalse(drive.is_app(None, ("captain",)))

    def test_title_bar_buttons_are_told_apart(self) -> None:
        self.assertTrue(drive.in_title_bar("Close", ["Minimize", "Maximize", "Close"]))
        self.assertTrue(drive.in_title_bar("Đóng", ["Thu nhỏ", "Phóng to", "Đóng"]))
        self.assertFalse(drive.in_title_bar("Close", ["Close"]))
        self.assertFalse(drive.in_title_bar("Install", ["Install", "Maximize"]))

    def test_gdebi_labels(self) -> None:
        page = [self.E("push button", "_Install Package")]
        self.assertEqual(drive.next_action(page, drive.State(), False), ("click", page[0]))
        hidden = [self.E("push button", "Install Package", showing=False)]
        self.assertEqual(drive.next_action(hidden, drive.State(), False), ("wait", None))

    def test_gdebi_ends_on_its_first_page(self) -> None:
        """Mint 22's gdebi has no last page: after the install its button says "Reinstall Package"."""

        state = drive.State(clicked_install=True, typed_password=True, clicked_label="install package")
        grey = [self.E("frame", "caramos-convert", sensitive=False), self.E("push button", "Install Package", sensitive=False)]
        self.assertEqual(drive.next_action(grey, state, True), ("wait", None))
        after = [self.E("frame", "caramos-convert"), self.E("push button", "Reinstall Package")]
        self.assertEqual(drive.next_action(after, state, True), ("done", None))
        # Opened with the package installed already, the button is the same before and after: only the work tells.
        state.clicked_label = "reinstall package"
        self.assertEqual(drive.next_action(after, state, True), ("wait", None))
        state.worked = True
        self.assertEqual(drive.next_action(after, state, True), ("done", None))

    def test_program_of(self) -> None:
        self.assertEqual(drive.program_of("captain.desktop\n"), "captain")
        self.assertEqual(drive.program_of("gdebi.desktop"), "gdebi")
        self.assertEqual(drive.program_of(""), "none")

    def test_depends_of_task_1(self) -> None:
        control = (REPO / "packages/caramos-convert/debian/control").read_text()
        groups = drive.pre_depends(control)
        self.assertIn(["pkexec", "policykit-1"], groups)
        self.assertIn(["python3-apt"], groups)
        self.assertFalse([g for g in groups if any(n.startswith("$") or "(" in n for n in g)])
        versioned = "Source: x\n\nPackage: x\nPre-Depends: ${misc:Pre-Depends},\n python3 (>= 3.12),\n a [amd64] | b (<< 2)\n"
        self.assertEqual(drive.pre_depends(versioned), [["python3"], ["a", "b"]])
        listing = "\n".join(
            f"{name}\t1.0\tii \t{provides}"
            for name, provides in (
                ("python3", ""), ("python3-gi", ""), ("gir1.2-gtk-3.0", ""), ("systemd", ""), ("policykit-1", ""),
            )
        ) + "\npython3-apt\t1.0\trc \t\n"
        have = drive.installed(listing)
        self.assertEqual(drive.missing(groups, have), ["python3-apt"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "listing"
            path.write_text(listing)
            result = subprocess.run(
                [sys.executable, "-I", str(CONVERT / "drive.py"), "depends",
                 str(REPO / "packages/caramos-convert/debian/control"), str(path)],
                capture_output=True, text=True, timeout=30,
            )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "missing: python3-apt\n")


class GuestTest(unittest.TestCase):
    def test_drive_as_takes_that_accounts_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home, stubs, share = Path(tmp) / "home", Path(tmp) / "bin", Path(tmp) / "share"
            (home / "caramconv").mkdir(parents=True)
            (home / ".caramos-vm").mkdir()
            stubs.mkdir()
            (home / "caramconv/drive.py").write_text("import os, sys\nprint(os.environ['MADE_BY'], sys.argv[1:])\n")
            (home / ".caramos-vm/lib.sh").write_text(
                "session_env() { export MADE_BY=session_env; }\nsession_runner() { SESSION_RUNNER=(env); }\n"
            )
            (stubs / "sudo").write_text('#!/bin/bash\n[ "$1" = -n ] || exit 9\nshift\nexec "$@"\n')
            (stubs / "runuser").write_text(
                '#!/bin/bash\n[ "$1 $2 $3" = "-u gounikey --" ] || exit 9\nshift 3\nexec "$@"\n'
            )
            for stub in stubs.iterdir():
                stub.chmod(0o755)
            result = subprocess.run(
                ["bash", str(CONVERT / "guest.sh"), "drive", "--as", "gounikey", "open-deb", "/a b.deb"],
                env=dict(os.environ, HOME=str(home), PATH=f"{stubs}:{os.environ['PATH']}", CARAMCONV_SHARE=str(share)),
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "session_env ['open-deb', '/a b.deb']\n")


class SeedPersonTest(unittest.TestCase):
    """seed-person.sh refuses outside our machines and writes the two input method accounts' files as people do."""

    def run_seed(self, root: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
        full = dict(os.environ, CARAMCONV_ROOT=str(root), **env)
        return subprocess.run(["bash", str(SEED), *args], env=full, capture_output=True, text=True, timeout=60)

    def test_refused_outside_a_caramconv_machine(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_seed(Path(tmp), "--dry-run")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not a caramconv-* machine", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "etc/linuxmint").mkdir(parents=True)
            (root / "etc/caramconv-machine").write_text("iso=m223c\n")
            (root / "etc/linuxmint/info").write_text('RELEASE=22.3\nEDITION="Cinnamon"\n')
            plain = self.run_seed(root, "--dry-run")
            self.assertEqual(plain.returncode, 0, plain.stderr)
            self.assertIn("gsettings set org.cinnamon.desktop.interface gtk-theme Mint-Y-Dark-Aqua", plain.stdout)
            self.assertIn("adduser --disabled-password --gecos ban2 ban2", plain.stdout)
            self.assertIn("flatpak install", plain.stdout)
            self.assertNotIn("gobamboo", plain.stdout)
            with_im = self.run_seed(root, "--dry-run", "--input-method")
            self.assertIn("+ bamboo_files /home/gobamboo\n", with_im.stdout)
            self.assertIn("+ unikey_files /home/gounikey\n", with_im.stdout)
            self.assertFalse((root / "var").exists(), "a dry run writes nothing")
            (root / "etc/linuxmint/info").write_text('EDITION="Xfce"\n')
            xfce = self.run_seed(root, "--dry-run")
            self.assertIn("xfconf-query -c xfce4-panel -p /panels/panel-1/size -s 36", xfce.stdout)
            # The running xfconfd holds the panel's list; a second one on another bus would be overwritten by it.
            clock = xfce.stdout[xfce.stdout.index("plugin-ids"):]
            self.assertNotIn("dbus-run-session", clock[: clock.index("without clock")])
            self.assertRegex(xfce.stdout, r"\+ as caram: bash -c [^\n]*plugin-ids")
            (root / "etc/linuxmint/info").write_text('EDITION="MATE"\n')
            self.assertNotEqual(self.run_seed(root, "--dry-run").returncode, 0)

    def test_never_takes_the_meta_package_away(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "apt-get"
            # Far more text after the line than a pipe holds: a reader that stops at the first match would end apt-get
            # with SIGPIPE, and pipefail would turn the match into "no".
            stub.write_text("#!/bin/bash\necho 'Remv mint-meta-cinnamon [1]'\nseq 1 200000\n")
            stub.chmod(0o755)
            result = subprocess.run(
                ["bash", "-c", 'source "$0"; takes_meta_away hypnotix', str(SEED)],
                env=dict(os.environ, SEED_PERSON_LIB="1", PATH=f"{tmp}:{os.environ['PATH']}"),
            )
            self.assertEqual(result.returncode, 0)
            stub.write_text("#!/bin/bash\necho 'Remv hypnotix [1]'\n")
            result = subprocess.run(
                ["bash", "-c", 'source "$0"; takes_meta_away hypnotix', str(SEED)],
                env=dict(os.environ, SEED_PERSON_LIB="1", PATH=f"{tmp}:{os.environ['PATH']}"),
            )
            self.assertEqual(result.returncode, 1)

    def test_input_method_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bamboo, unikey = Path(tmp) / "gobamboo", Path(tmp) / "gounikey"
            for home in (bamboo, unikey):
                home.mkdir()
                (home / ".profile").write_text("# ~/.profile\n")
            subprocess.run(
                ["bash", "-c", 'source "$0"; bamboo_files "$1"; unikey_files "$2"', str(SEED), str(bamboo), str(unikey)],
                env=dict(os.environ, SEED_PERSON_LIB="1"), check=True,
            )
            self.assertEqual((bamboo / ".xinputrc").read_text().splitlines()[-1], "run_im ibus")
            profile = (bamboo / ".profile").read_text()
            for line in ("export GTK_IM_MODULE=ibus", "export QT_IM_MODULE=ibus", "export XMODIFIERS=@im=ibus"):
                self.assertIn(f"\n{line}\n", profile)
            self.assertTrue(profile.startswith("# ~/.profile\n"))
            self.assertEqual((unikey / ".xinputrc").read_text().splitlines()[-1], "run_im fcitx5")
            self.assertEqual((unikey / ".profile").read_text(), "# ~/.profile\n")


class ScriptsTest(unittest.TestCase):
    def test_shell_syntax_and_help(self) -> None:
        for script in sorted(CONVERT.glob("*.sh")):
            with self.subTest(script=script.name):
                subprocess.run(["bash", "-n", str(script)], check=True)
        out = subprocess.run(["bash", str(MAKE_VM), "--help"], capture_output=True, text=True, check=True).stdout
        self.assertIn("caramconv-", out)

    def test_readme_names_every_command(self) -> None:
        readme = (CONVERT / "README.md").read_text(encoding="utf-8")
        for command in ("fetch", "base", "delete-iso", "create", "seed", "drive", "depends", "serve.py build"):
            self.assertIn(command, readme)


if __name__ == "__main__":
    unittest.main()
