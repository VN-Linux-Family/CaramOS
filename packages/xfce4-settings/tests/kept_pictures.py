#!/usr/bin/python3
"""Three programs copy a picture, ask xfsettingsd to keep it, and end: is each picture still there, and how long did the
program wait? What caramos-print-screen does for the Print key. Run by in-container.sh below xvfb-run, with xfsettingsd
as the clipboard manager. Exit 1 when a picture is gone or a program waited longer than 5 s."""

import subprocess
import sys
import time

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gtk  # noqa: E402

LONGEST = 5.0


def copy_and_end(shade: str) -> None:
    picture = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 1920, 1080)
    picture.fill(int(shade, 16))
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    clipboard.set_image(picture)
    clipboard.set_can_store([Gtk.TargetEntry.new("image/png", 0, 0)])
    clipboard.store()


def main() -> int:
    wrong = 0
    for number, shade in enumerate(("204080ff", "802040ff", "408020ff"), 1):
        start = time.monotonic()
        subprocess.run([sys.executable, "-B", __file__, shade], check=True, timeout=30, stderr=subprocess.DEVNULL)
        waited = time.monotonic() - start
        # A program of its own reads, as CopyQ does: the first one's clipboard is gone with it.
        kept = subprocess.run([sys.executable, "-B", __file__, "read"], check=False, timeout=30, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True).stdout.strip()
        good = kept == shade[:6] and waited < LONGEST
        wrong += not good
        print(f"picture {number}: the program waited {waited:.1f} s, kept: {kept or 'nothing'}: {'good' if good else 'WRONG'}")
    return 1 if wrong else 0


def read() -> None:
    contents = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_contents(Gdk.Atom.intern("image/png", False))
    loader = GdkPixbuf.PixbufLoader()
    if contents is not None and contents.get_length() > 0:
        loader.write(contents.get_data())
        loader.close()
        print(bytes(loader.get_pixbuf().get_pixels()[:3]).hex())


if __name__ == "__main__":
    if sys.argv[1:] == ["read"]:
        read()
    elif sys.argv[1:]:
        copy_and_end(sys.argv[1])
    else:
        sys.exit(main())
