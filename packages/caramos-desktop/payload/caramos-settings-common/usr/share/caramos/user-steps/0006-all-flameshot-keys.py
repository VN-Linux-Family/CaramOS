# migration: none
"""Flameshot takes pictures with the settings that an account has made in CaramOS 1.x.

Flameshot 13.3 of Ubuntu 26.04 refuses the whole file for one key that it does not know: Super+Shift+S then opens an English
window, "You must resolve all errors before continuing", and no picture is taken. Two keys of 12.1 (Ubuntu 24.04) are gone. One
has a new name, and what the person chose there stays; the other was the shortcut of a button that is no button any more.
"""

import re

from caramos_user_steps.input_method import write

RENAMED = (b"General", b"copyAndCloseAfterUpload", b"copyURLAfterUpload")
GONE = (b"Shortcuts", b"TYPE_SELECTIONINDICATOR")


def run(session):
    path = session.config_home / "flameshot/flameshot.ini"
    try:
        before = path.read_bytes()
    except OSError:
        return
    has_new = re.search(rb"(?m)^" + RENAMED[2] + rb"\s*=", before) is not None
    section, lines = b"", []
    for line in before.splitlines(keepends=True):
        if match := re.match(rb"\[(.+?)\]", line):
            section = match[1]
        key = line.partition(b"=")[0].strip()
        if (section, key) == GONE or (section, key) == RENAMED[:2] and has_new:
            continue
        lines.append(line.replace(RENAMED[1], RENAMED[2], 1) if (section, key) == RENAMED[:2] else line)
    if (after := b"".join(lines)) != before:
        write(path, after)
        session.log("Flameshot's settings have the names of its new version")
