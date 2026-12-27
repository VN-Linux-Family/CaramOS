"""USB tokens in the web browsers: p11-kit's module, which loads every token program that is registered with p11-kit
(OpenSC, which this package installs, and the programs of the providers that register themselves).

Firefox and Chrome did not know a token by themselves, so signing in to a website with it failed (lab-20, fault 12).

- Firefox reads its policies from /etc/firefox/policies/policies.json, a place of the computer, not of a person. The
  package adds "SecurityDevices" there when it is set up (`firefox-add`, postinst) and takes it out when it is removed
  (`firefox-remove`, prerm). Everything else in that file stays: an administrator, CaramOS (firefox-policies) and
  CaramOS Doanh nghiệp write it too. A missing file starts as a copy of Linux Mint's distribution/policies.json, which
  Firefox no longer reads once the file in /etc is there; at removal a file that is again that copy goes. The device
  is added once: one that an administrator took out stays out (/var/lib/caramos-ky-so/firefox-security-device).
- Chrome and the browsers made from Chromium have no such place: they read the person's own ~/.pki/nssdb. That is only
  changed when the person clicks "Thiết lập" by "Dùng USB token trong Chrome" in Ký PDF (Nâng cao) (`chrome_add`).

    python3 -m caramos_ky_so.browsers firefox-add|firefox-remove [--root DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

NAME = "USB token (p11-kit)"
POLICIES = "etc/firefox/policies/policies.json"
DISTRIBUTION = "usr/lib/firefox/distribution/policies.json"
STATE = "var/lib/caramos-ky-so/firefox-security-device"
KEY = "SecurityDevices"
CHROMIUM_FAMILY = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge",
                   "brave-browser", "coccoc")


def proxy_module(root: Path = Path("/")) -> str:
    """p11-kit's proxy module (package libp11-kit0), with the path of this computer's architecture."""
    multiarch = sysconfig.get_config_var("MULTIARCH") or "x86_64-linux-gnu"
    return str(Path("/usr/lib") / multiarch / "p11-kit-proxy.so")


# --- Firefox --------------------------------------------------------------------------------------------------------


def _read(path: Path) -> dict | None:
    """The policies document; None when the file is no regular JSON object of policies (Firefox would not read it either:
    it is left as it is)."""
    if path.is_symlink() or (path.exists() and not path.is_file()):
        return None
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    if not isinstance(document, dict) or not isinstance(document.get("policies", {}), dict):
        return None
    return document


def _write(path: Path, document: dict) -> None:
    """In one step; an administrator's file keeps its owner and mode, as CaramOS and CaramOS Doanh nghiệp keep them."""
    before = path.stat() if path.exists() else None
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".caramos-ky-so-", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(document, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if before is not None:
            os.chown(name, before.st_uid, before.st_gid)
        os.chmod(name, stat.S_IMODE(before.st_mode) if before is not None else 0o644)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def firefox_add(root: Path = Path("/")) -> str:
    """Add the device to Firefox's policies once. Returns what was done, for the log."""
    module = proxy_module(root)
    if not (root / module.lstrip("/")).exists():
        return "p11-kit's module is not there: nothing to add"
    state = root / STATE
    if state.exists():
        return "added before: left as it is"
    path = root / POLICIES
    start = path if path.exists() or path.is_symlink() else root / DISTRIBUTION
    document = _read(start)
    if document is None:
        return f"{start} is no file of policies: left as it is"
    devices = document.setdefault("policies", {}).setdefault(KEY, {})
    if not isinstance(devices, dict):
        return f"{KEY} of another kind: left as it is"
    # Firefox knows two forms: {"Add": {name: path}, "Delete": [...]}, and the older {name: path}.
    if not devices or "Add" in devices or "Delete" in devices:
        added = devices.setdefault("Add", {})
        if not isinstance(added, dict):
            return f"{KEY}.Add of another kind: left as it is"
        added[NAME] = module
    else:
        devices[NAME] = module
    created = not (path.exists() or path.is_symlink())
    _write(path, document)
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(module + ("\ncreated\n" if created else "\n"), encoding="utf-8")
    return f"added {module} to {path}"


def _created(state: Path) -> bool:
    try:
        return "created" in state.read_text(encoding="utf-8").split()
    except OSError:
        return False


def firefox_remove(root: Path = Path("/")) -> str:
    path, state = root / POLICIES, root / STATE
    document = _read(path) if path.exists() else None
    done = "nothing to take out"
    if document is not None:
        policies = document.get("policies", {})
        devices = policies.get(KEY)
        if isinstance(devices, dict):
            changed = devices.pop(NAME, None) is not None
            added = devices.get("Add")
            if isinstance(added, dict) and added.pop(NAME, None) is not None:
                changed = True
                if not added:
                    devices.pop("Add")
            if changed:
                if not devices:
                    policies.pop(KEY)
                if _created(state) and document in ({"policies": {}}, _read(root / DISTRIBUTION)):
                    path.unlink()
                else:
                    _write(path, document)
                done = f"took it out of {path}"
    state.unlink(missing_ok=True)
    try:
        state.parent.rmdir()
    except OSError:
        pass
    return done


# --- Chrome ---------------------------------------------------------------------------------------------------------


def chromium_installed() -> bool:
    return any(shutil.which(name) for name in CHROMIUM_FAMILY)


def nssdb(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".pki/nssdb"


def chrome_has(home: Path | None = None) -> bool:
    """Whether the person's NSS database (Chrome's) has the device already."""
    text = ""
    try:
        text = (nssdb(home) / "pkcs11.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    return "p11-kit-proxy.so" in text


def chrome_add(home: Path | None = None) -> tuple[bool, str]:
    """After the person's click only: the device in ~/.pki/nssdb. (done, what modutil said when it failed)."""
    folder = nssdb(home)
    database = f"sql:{folder}"
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not (folder / "cert9.db").exists():
            made = subprocess.run(["modutil", "-create", "-force", "-dbdir", database], capture_output=True,
                                  text=True, timeout=60, check=False, stdin=subprocess.DEVNULL)
            if made.returncode != 0:
                return False, (made.stdout + made.stderr).strip()
        added = subprocess.run(["modutil", "-add", NAME, "-libfile", proxy_module(), "-force", "-dbdir", database],
                               capture_output=True, text=True, timeout=60, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as error:
        return False, str(error)
    if added.returncode != 0 and not chrome_has(home):
        return False, (added.stdout + added.stderr).strip()
    return True, ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="caramos_ky_so.browsers")
    parser.add_argument("command", choices=("firefox-add", "firefox-remove"))
    parser.add_argument("--root", type=Path, default=Path("/"))
    args = parser.parse_args(argv)
    try:
        said = firefox_add(args.root) if args.command == "firefox-add" else firefox_remove(args.root)
    except OSError as error:
        print(f"caramos-ky-so: Firefox: {error}", file=sys.stderr)
        return 0  # never stops the installation: Firefox goes on without the token
    print(f"caramos-ky-so: Firefox: {said}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
