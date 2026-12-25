#!/usr/bin/python3
"""A kept picture is read by programs that end in the middle of it (a program that is closed, or that stops waiting):
does xfsettingsd live on, still have the picture, and let go of the memory? A request to a window that is gone is an X
error, and GTK ends a program at the first one that nobody expected; with xfsettingsd the session loses its theme, its
fonts and its keyboard shortcuts until the session manager has started it again. Run by in-container.sh below xvfb-run,
with xfsettingsd as the clipboard manager. Exit 1 when it ended, lost the
picture or holds the old ones."""

import hashlib
import os
import subprocess
import sys
import time

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402
from Xlib import X, display  # noqa: E402

READERS = 300
MOST = 400  # MB after eleven pictures; Ubuntu's 4.20.1 had 1284, this package 94
SIDE = (1920, 1080)


def copy_and_end() -> None:
    # Noise, so that the PNG is some MB and goes over in pieces (INCR), as a picture of a real screen does.
    noise = GLib.Bytes.new(os.urandom(SIDE[0] * SIDE[1] * 3))
    picture = GdkPixbuf.Pixbuf.new_from_bytes(noise, GdkPixbuf.Colorspace.RGB, False, 8, *SIDE, SIDE[0] * 3)
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    clipboard.set_image(picture)
    clipboard.set_can_store([Gtk.TargetEntry.new("image/png", 0, 0)])
    clipboard.store()


def read() -> None:
    contents = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_contents(Gdk.Atom.intern("image/png", False))
    if contents is not None and contents.get_length() > 0:
        print(contents.get_length(), hashlib.sha256(contents.get_data()).hexdigest())


def part(name: str) -> str:
    return subprocess.run([sys.executable, "-B", __file__, name], check=True, timeout=60, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True).stdout.strip()


def vanish(number: int) -> None:
    """Ask for the list of kinds or for the picture and go: at once, or after the first pieces."""

    connection = display.Display()
    window = connection.screen().root.create_window(0, 0, 1, 1, 0, X.CopyFromParent, event_mask=X.PropertyChangeMask)
    pieces = number % 4
    clipboard, kind, place = (connection.intern_atom(name) for name in (
        "CLIPBOARD", "TARGETS" if pieces == 3 else "image/png", "PLACE"))
    window.convert_selection(clipboard, kind, place, X.CurrentTime)
    connection.flush()
    pieces %= 3
    end = time.monotonic() + 2
    while pieces and time.monotonic() < end:
        if not connection.pending_events():
            time.sleep(0.0005)
            continue
        event = connection.next_event()
        if event.type == X.PropertyNotify and event.state == X.PropertyNewValue and event.atom == place:
            window.delete_property(place)
            connection.flush()
            pieces -= 1
    connection.close()


def daemon() -> str:
    return subprocess.run(["pgrep", "-x", "xfsettingsd"], check=False, stdout=subprocess.PIPE, text=True).stdout.strip()


def memory(pid: str) -> int:
    with open(f"/proc/{pid}/status", encoding="ascii") as status:
        return next(int(line.split()[1]) for line in status if line.startswith("VmRSS:")) // 1024


def main() -> int:
    pid = daemon()
    part("copy")
    before = part("read")
    if not before or not pid:
        print(f"no kept picture to read (xfsettingsd: {pid or 'not there'})")
        return 2
    start = memory(pid)
    for number in range(READERS):
        vanish(number)
        if daemon() != pid:
            print(f"xfsettingsd ended at reader {number + 1} of {READERS}: WRONG")
            return 1
    same = part("read") == before
    print(f"{READERS} readers that vanished: xfsettingsd is there, the picture is {'the same' if same else 'GONE'}")
    for _ in range(10):
        part("copy")
    time.sleep(1)
    if daemon() != pid:
        print("xfsettingsd ended when the next pictures came: WRONG")
        return 1
    held = memory(pid)
    print(f"xfsettingsd has {start} MB with one picture of {int(before.split()[0]) >> 20} MB, {held} MB after ten more")
    return 0 if same and held < MOST else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["copy"]:
        copy_and_end()
    elif sys.argv[1:] == ["read"]:
        read()
    else:
        sys.exit(main())
