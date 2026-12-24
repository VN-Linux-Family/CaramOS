#!/usr/bin/env python3
"""drive.py: what a person does with the mouse in a caramconv-* machine, done through AT-SPI (plan-phase-3.md Task 10).

In the machine's desktop session (make-vm.sh drive NAME ...):

    drive.py open-deb URL|FILE --out DIR [--test-password] [--timeout SECONDS]
        Downloads the .deb into ~/Downloads (a URL of serve.py's page), opens it with the program the machine opens
        a .deb with (Captain on Mint 22.1 and later, gdebi on 22), clicks the install button, types the test
        account's password into the password window (--test-password; only on a machine with
        /etc/caramconv-machine), and takes a picture of every page it sees until the program shows its end or a
        refusal. It never opens "details" (Chi tiết, Terminal): the pictures show what a person sees without them.
        DIR gets NN-<what>.png and pages.json (the program, the texts and buttons of each page, what dpkg said about
        the package before and after). A refusal and a success both end with "end"; dpkg_after tells them apart.
    drive.py fcitx5-add-unikey --out DIR
        Adds Unikey in Fcitx 5's own settings window, as a person does (seed-person.sh --input-method, gounikey).
    drive.py handler
        The program that opens a .deb here.

On the host (make-vm.sh depends NAME):

    drive.py depends CONTROL LISTING
        The Pre-Depends of caramos-convert (CONTROL) that the machine's package list (LISTING, guest.sh packages)
        does not satisfy. Exit 1 when one is missing: it goes to Task 1's owner before Task 11 starts.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

DEB_TYPE = "application/vnd.debian.binary-package"

# Button labels, English and Vietnamese, as Captain and gdebi-gtk show them. A page with none of them is recorded
# and left alone: its picture says which label to add.
INSTALL_LABELS = ("install", "install package", "reinstall", "reinstall package", "cài đặt", "cài đặt gói", "cài đặt lại",
                  "cài lại gói")
DETAILS_LABELS = ("details", "show details", "terminal", "chi tiết", "xem chi tiết", "thiết bị đầu cuối")
# Beside one of these, a "Close" is the title bar's own and says nothing about the page.
TITLE_BAR_LABELS = ("minimize", "maximize", "restore", "thu nhỏ", "phóng to", "phục hồi")
END_LABELS = ("close", "đóng", "quit", "thoát", "launch", "chạy", "mở")

PASSWORD_ROLE = "password text"
# The account of make-vm.sh's machines (preseed.cfg). It exists only there.
TEST_PASSWORD = "caram123"
MARK = Path("/etc/caramconv-machine")
BUTTON_ROLES = ("push button", "toggle button")
# The windows of the program that opens a .deb, as AT-SPI names the applications (_app_name).
WINDOWS_OF = {"gdebi": ("gdebi", "gdebi-gtk")}
# The password window is the desktop's own polkit agent: Cinnamon draws it itself, Xfce and MATE run a program.
PASSWORD_APPS = (
    "cinnamon", "polkit-gnome-authentication-agent-1", "polkit-mate-authentication-agent-1", "xfce-polkit",
)


@dataclass(frozen=True)
class Element:
    """What drive.py needs of one accessible: its role name, its name, and whether a person can see and press it."""

    role: str
    name: str
    showing: bool = True
    sensitive: bool = True
    window_button: bool = False
    description: str = ""
    ref: object = field(default=None, compare=False, repr=False)


@dataclass
class State:
    clicked_install: bool = False
    typed_password: bool = False
    clicked_label: str = ""
    worked: bool = False  # a progress bar was seen after the click


def _label(element: Element) -> str:
    return re.sub(r"[_….]", "", element.name).strip().lower()


def in_title_bar(name: str, siblings: list[str]) -> bool:
    """Whether the button NAME among SIBLINGS (their names) is one of a window's title bar."""

    names = {n.strip().lower() for n in siblings}
    return name.strip().lower() in (*TITLE_BAR_LABELS, "close", "đóng") and bool(names.intersection(TITLE_BAR_LABELS))


def is_details(element: Element) -> bool:
    return _label(element) in DETAILS_LABELS


def next_action(elements: list[Element], state: State, have_password: bool) -> tuple[str, Element | None]:
    """What a person does next on this page: ("click", button), ("password", field), ("done", None) or ("wait", None).

    A "details" expander or button is never chosen, whatever the page holds. The password goes off with Return, so no
    button is looked for: Cinnamon's password window never says that its button can be pressed.
    """

    visible = [e for e in elements if e.showing and e.sensitive and not is_details(e)]
    buttons = [e for e in visible if e.role in BUTTON_ROLES and not e.window_button]
    if have_password and not state.typed_password:
        for e in visible:
            if e.role == PASSWORD_ROLE:
                return "password", e
    if not state.clicked_install:
        for e in buttons:
            if _label(e) in INSTALL_LABELS:
                return "click", e
        return "wait", None
    shown = [e for e in elements if e.showing]
    # Whatever else can be pressed (a notification has buttons too): while something works or asks, it is not the end.
    if any(e.role in ("progress bar", PASSWORD_ROLE) for e in shown):
        return "wait", None
    # gdebi has no last page: its button can be pressed again, and says "Reinstall Package" when it did not before.
    again = [_label(e) for e in buttons if _label(e) in INSTALL_LABELS]
    if again and (state.worked or again[0] != state.clicked_label) and state.clicked_label:
        return "done", None
    if any(_label(e) in END_LABELS for e in buttons) and not any(_label(e) in INSTALL_LABELS for e in buttons):
        return "done", None
    # Captain's page after a successful install has no button at all. While it works, its first page stays there, grey,
    # with the install button, under a window with a progress bar.
    grey = any(e.role in BUTTON_ROLES and _label(e) in INSTALL_LABELS for e in shown)
    if not grey and any(e.role == "frame" for e in visible):
        return "done", None
    return "wait", None


def program_of(desktop_id: str) -> str:
    """captain, gdebi or the desktop id itself, from xdg-mime's answer."""

    name = desktop_id.strip().removesuffix(".desktop").lower()
    if "captain" in name:
        return "captain"
    if "gdebi" in name:
        return "gdebi"
    return name or "none"


# --- depends: caramos-convert's Pre-Depends against a machine's package list -------------------------------------


def pre_depends(control_text: str) -> list[list[str]]:
    """The Pre-Depends of the binary package as groups of alternatives, without versions and substitution variables."""

    fields: dict[str, str] = {}
    current = None
    in_binary = False
    for line in control_text.splitlines():
        if line.startswith("#"):
            continue
        if line.startswith("Package:"):
            in_binary = True
        if not in_binary:
            continue
        if line[:1] in (" ", "\t") and current:
            fields[current] += " " + line.strip()
        elif ":" in line:
            current, value = line.split(":", 1)
            fields[current] = value.strip()
    groups = []
    for item in fields.get("Pre-Depends", "").split(","):
        item = item.strip()
        if not item or item.startswith("${"):
            continue
        groups.append([re.sub(r"\s*[\(\[].*$", "", alt).strip() for alt in item.split("|")])
    return groups


def installed(listing: str) -> set[str]:
    """Names installed in guest.sh packages' listing, with what they provide. Status "ii" only."""

    names = set()
    for line in listing.splitlines():
        parts = line.split("\t")
        if len(parts) < 3 or not parts[2].startswith("ii"):
            continue
        names.add(parts[0].split(":")[0])
        if len(parts) > 3:
            for provided in parts[3].split(","):
                provided = re.sub(r"\s*\(.*$", "", provided).strip()
                if provided:
                    names.add(provided)
    return names


def missing(groups: list[list[str]], have: set[str]) -> list[str]:
    return [" | ".join(group) for group in groups if not any(name in have for name in group)]


# --- AT-SPI, only in a machine -------------------------------------------------------------------------------------


def _atspi():
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi

    return Atspi


def _role_and_name(node) -> tuple[object, str, str]:
    """One that goes away while it is read has neither; the page around it stays readable."""

    try:
        return node, node.get_role_name(), node.get_name() or ""
    except Exception:
        return node, "", ""


def _elements(Atspi, root, limit: int = 4000) -> list[Element]:
    out: list[Element] = []
    stack = [root]
    title_bar: set[int] = set()  # ids of nodes that the stack or `out` keeps alive
    while stack and len(out) < limit:
        node = stack.pop()
        try:
            states = node.get_state_set()
            children = [c for c in (node.get_child_at_index(i) for i in range(node.get_child_count())) if c is not None]
            buttons = [(c, name) for c, role, name in map(_role_and_name, children) if role in BUTTON_ROLES]
            names = [name for _, name in buttons]
            title_bar.update(id(c) for c, name in buttons if in_title_bar(name, names))
            out.append(
                Element(
                    role=node.get_role_name(),
                    name=node.get_name() or "",
                    showing=states.contains(Atspi.StateType.SHOWING),
                    sensitive=states.contains(Atspi.StateType.SENSITIVE),
                    window_button=id(node) in title_bar,
                    description=node.get_description() or "",
                    ref=node,
                )
            )
            stack.extend(reversed(children))
        except Exception:  # an accessible that went away while it was read
            continue
    return out


def _app_name(name: str) -> str:
    """AT-SPI's name of an application without the ending of a script: Captain is a Python program, captain.py."""

    return name.strip().lower().removesuffix(".py")


def _all_apps(Atspi) -> list[tuple[str, object]]:
    """(name, accessible) of every application that AT-SPI knows now."""

    out = []
    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        try:
            app = desktop.get_child_at_index(i)
            if app is not None:
                out.append((app.get_name() or "", app))
        except Exception:  # an application that went away while it was read
            continue
    return out


def _apps(Atspi, names: tuple[str, ...]) -> list:
    return [app for name, app in _all_apps(Atspi) if _app_name(name) in names]


def _picture(path: Path) -> None:
    import gi

    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk

    window = Gdk.get_default_root_window()
    pixbuf = Gdk.pixbuf_get_from_window(window, 0, 0, window.get_width(), window.get_height())
    pixbuf.savev(str(path), "png", [], [])


def _press(Atspi, element: Element) -> None:
    action = element.ref.get_action_iface()
    if action is not None and action.get_n_actions() > 0:
        action.do_action(0)


def _type_password(Atspi, element: Element, password: str) -> None:
    element.ref.get_component_iface().grab_focus()
    time.sleep(0.3)
    Atspi.generate_keyboard_event(0, password, Atspi.KeySynthType.STRING)
    time.sleep(0.2)
    Atspi.generate_keyboard_event(0xFF0D, None, Atspi.KeySynthType.SYM)  # Return


def _download(url: str) -> Path:
    name = Path(urllib.parse.urlparse(url).path).name
    if not name.endswith(".deb"):
        raise SystemExit(f"not a .deb: {url}")
    target = Path.home() / "Downloads" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=60) as response, open(target, "wb") as out:
        out.write(response.read())
    return target


def handler() -> str:
    out = subprocess.run(["xdg-mime", "query", "default", DEB_TYPE], capture_output=True, text=True).stdout
    return out.strip()


def package_of(deb: Path) -> tuple[str, str]:
    """(name, version) of a .deb."""

    out = [
        subprocess.run(["dpkg-deb", "-f", str(deb), field_], capture_output=True, text=True).stdout.strip()
        for field_ in ("Package", "Version")
    ]
    return out[0], out[1]


def status_of(package: str) -> tuple[str, str]:
    """(status, version) of a package here, as dpkg has them: ("ii", "1.0.0"), or ("un", "") when it knows none."""

    out = subprocess.run(
        ["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\t${Version}", package], capture_output=True, text=True
    ).stdout
    status, _, version = out.partition("\t")
    return status.strip() or "un", version.strip()


def open_deb(source: str, out: Path, password: str | None, timeout: int) -> int:
    Atspi = _atspi()
    out.mkdir(parents=True, exist_ok=True)
    deb = _download(source) if "://" in source else Path(source).resolve()
    desktop_id = handler()
    program = program_of(desktop_id)
    windows = WINDOWS_OF.get(program, (program,))
    package, version = package_of(deb)
    record = {
        "deb": str(deb), "package": package, "version": version, "handler": desktop_id, "program": program,
        "dpkg_before": list(status_of(package)), "pages": [], "result": "broken off",
    }
    try:
        shots = _click_through(Atspi, deb, out, password, timeout, windows, record)
    finally:
        # Also after an error: the pages seen so far say where it was.
        record["dpkg_after"] = list(status_of(package))
        (out / "pages.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n")
    if "applications" in record:
        print(f"drive.py: AT-SPI shows these instead: {', '.join(record['applications'])}", file=sys.stderr)
    print(f"{program}: {record['result']}, {shots} pictures in {out}; "
          f"dpkg has {package}: {' '.join(record['dpkg_after'])}")
    return 0 if record["result"] == "end" else 1


def _click_through(Atspi, deb: Path, out: Path, password: str | None, timeout: int, windows: tuple[str, ...],
                   record: dict) -> int:
    """Opens the .deb and presses what a person presses; pages and result go into record. The number of pictures."""

    subprocess.Popen(["gio", "open", str(deb)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    state = State()
    seen = None
    shot = 0
    opened = False
    deadline = time.monotonic() + timeout
    result = "timeout"
    finished = False
    while time.monotonic() < deadline:
        time.sleep(1)  # the notification of a refusal stays for a few seconds only
        opened = opened or bool(_apps(Atspi, windows))
        elements = [e for app in _apps(Atspi, (*windows, *PASSWORD_APPS)) for e in _elements(Atspi, app)]
        texts = [(e.role, e.name) for e in elements if e.showing and e.name]
        if texts != seen:
            seen = texts
            shot += 1
            picture = out / f"{shot:02d}-page.png"
            _picture(picture)
            record["pages"].append({"picture": picture.name, "texts": texts})
        state.worked |= state.clicked_install and any(e.role == "progress bar" and e.showing for e in elements)
        what, element = next_action(elements, state, password is not None)
        if what == "password":
            _type_password(Atspi, element, password)
            state.typed_password = True
        elif what == "click":
            label = _label(element)
            if label in INSTALL_LABELS:
                state.clicked_install = True
                state.clicked_label = label
            _press(Atspi, element)
        # Twice in a row: between two of its windows a program can look finished.
        if what == "done" and finished:
            result = "end"
            break
        finished = what == "done"
    shot += 1
    _picture(out / f"{shot:02d}-last.png")
    if result == "timeout" and not opened:
        # Not a page with an unknown button: the program never came, or AT-SPI has another name for it.
        result = f"no window of {record['program']}"
        record["applications"] = sorted({name for name, _ in _all_apps(Atspi)})
    record["result"] = result
    return shot


def next_unikey_step(elements: list[Element]) -> tuple[str, Element | None]:
    """The next thing to do in Fcitx 5's settings window. Two of its buttons are named "Add": the other one adds a group."""
    shown = [e for e in elements if e.showing]
    for e in shown:
        if e.role in BUTTON_ROLES and e.sensitive and _label(e) in ("apply", "áp dụng"):
            return "press", e
    for e in shown:
        if e.role in BUTTON_ROLES and e.sensitive and _label(e) == "add" and e.description == "Add":
            return "press", e
    rows = [e for e in shown if e.role == "table cell"]
    unikey = [e for e in rows if e.name.strip().lower() == "unikey"]
    search = [e for e in shown if e.role == "text" and e.description == "Search Input Method"]
    if search and (not unikey or len(rows) > 5):  # further down the list a click would hit something else
        return "search", search[0]
    return ("select", unikey[0]) if unikey else ("wait", None)


def fcitx5_add_unikey(out: Path, timeout: int) -> int:
    Atspi = _atspi()
    out.mkdir(parents=True, exist_ok=True)
    # Qt shows its widgets to AT-SPI only when it is told that somebody looks.
    env = dict(os.environ, QT_ACCESSIBILITY="1", QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1")
    subprocess.Popen(["fcitx5-configtool"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    profile = Path.home() / ".config/fcitx5/profile"
    deadline = time.monotonic() + timeout
    step = 0
    while time.monotonic() < deadline:
        time.sleep(2)
        elements = [e for app in _apps(Atspi, ("fcitx5-config-qt", "fcitx5-configtool")) for e in _elements(Atspi, app)]
        step += 1
        _picture(out / f"{step:02d}-fcitx5.png")
        what, element = next_unikey_step(elements)
        if what == "search":
            element.ref.get_editable_text_iface().set_text_contents("unikey")
        elif what == "select":
            # A mouse click: Qt's list does not take its focus or its selection from AT-SPI.
            box = element.ref.get_component_iface().get_extents(Atspi.CoordType.SCREEN)
            Atspi.generate_mouse_event(box.x + min(20, box.width // 2), box.y + box.height // 2, "b1c")
        elif what == "press":
            _press(Atspi, element)
        if profile.exists() and "unikey" in profile.read_text().lower():
            print(f"Unikey is in {profile}")
            return 0
    print(f"Unikey was not added; pictures in {out}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    o = sub.add_parser("open-deb")
    o.add_argument("source")
    o.add_argument("--out", type=Path, required=True)
    o.add_argument("--test-password", action="store_true", help="type the test account's password when asked")
    o.add_argument("--timeout", type=int, default=600)
    f = sub.add_parser("fcitx5-add-unikey")
    f.add_argument("--out", type=Path, required=True)
    f.add_argument("--timeout", type=int, default=120)
    sub.add_parser("handler")
    d = sub.add_parser("depends")
    d.add_argument("control", type=Path)
    d.add_argument("listing", type=Path)
    args = parser.parse_args(argv)

    if args.command == "depends":
        lost = missing(pre_depends(args.control.read_text()), installed(args.listing.read_text()))
        for group in lost:
            print(f"missing: {group}")
        if not lost:
            print("every Pre-Depends of caramos-convert is installed")
        return 1 if lost else 0
    if args.command == "handler":
        desktop_id = handler()
        print(f"{desktop_id}\t{program_of(desktop_id)}")
        return 0
    if args.command == "fcitx5-add-unikey":
        return fcitx5_add_unikey(args.out, args.timeout)
    password = None
    if args.test_password:
        if not MARK.exists():
            print(f"drive.py: {MARK} is missing: not a caramconv-* machine, no password typed", file=sys.stderr)
            return 2
        password = TEST_PASSWORD
    return open_deb(args.source, args.out, password, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
