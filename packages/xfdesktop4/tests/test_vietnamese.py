#!/usr/bin/env python3
"""A Vietnamese session shows no English word on the desktop, in its menu, its messages and its settings window.

    test_vietnamese.py SOURCE_TREE      (`make test`: the tree with our patches applied)

Every message the source shows has to have a translation in po/vi.po. A "fuzzy" one does not count: msgfmt leaves it out
of the catalog, and "Trash" stood on the desktop that way. Only the words of the command line may stay English."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

COMMAND_LINE = re.compile(  # `xfdesktop --help`, `xfdesktop-settings --help` and what they print in a terminal
    r"^(Reload all settings|Advance to the next wallpaper on the current workspace|"
    r"Automatically arrange all the icons on the desktop|(Enable|Disable) debug messages|"
    r"Do not wait for a window manager on startup|Settings manager socket|SOCKET ID|Type '%s --help' for usage\.|"
    r"The Xfce development team\. All rights reserved\.|Please report bugs to <%s>\.|(Display version|Version) information|"
    r"Pop up the (menu|window list) \(at the current mouse position\)|Cause xfdesktop to quit|"
    r"Failed to parse arguments: %s\\n|Unable to contact settings server)$"
)


def run(*command: str) -> str:
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def messages(po: str) -> set[str]:
    entries = re.findall(r'^msgid ((?:".*"\n)+)', po, re.M)
    return {"".join(re.findall(r'"(.*)"', entry)) for entry in entries} - {""}


def untranslated(tree: Path) -> set[str]:
    with tempfile.TemporaryDirectory() as made:
        code, windows, wanted, merged = (f"{made}/{name}" for name in ("code.pot", "windows.pot", "all.pot", "vi.po"))
        sources = sorted(str(path) for folder in ("src", "common", "settings") for path in (tree / folder).glob("*.c"))
        run("xgettext", "--from-code=UTF-8", "-L", "C", "-k_", "-kN_", "-o", code, *sources)
        run("xgettext", "--from-code=UTF-8", "-L", "Glade", "-o", windows,
            *sorted(str(path) for path in (tree / "settings").glob("*.glade")))
        run("msgcat", code, windows, "-o", wanted)
        run("msgmerge", "-N", "-q", str(tree / "po/vi.po"), wanted, "-o", merged)
        shown = messages(run("msgcat", "--no-wrap", merged))
        assert len(shown) > 200, "xgettext found the messages"
        left = messages(run("msgattrib", "--no-wrap", "--no-obsolete", "--untranslated", merged))
        left |= messages(run("msgattrib", "--no-wrap", "--no-obsolete", "--only-fuzzy", merged))
    # The entry in the settings: "_Name=" of intltool in 4.18, "Name=" of gettext in 4.20.
    entry = next((tree / "settings").glob("xfce-backdrop-settings.desktop.in*")).read_text(encoding="utf-8")
    done = messages(run("msgattrib", "--no-wrap", "--no-obsolete", "--translated", "--no-fuzzy", str(tree / "po/vi.po")))
    left |= {text for text in re.findall(r"^(?:_\w+|Name|Comment|Keywords)=(.+)$", entry, re.M) if text not in done}
    return {text for text in left if not COMMAND_LINE.match(text)}


if __name__ == "__main__":
    source = Path(sys.argv[1])
    run("msgfmt", "-c", "-o", "/dev/null", str(source / "po/vi.po"))
    english = sorted(untranslated(source))
    for text in english:
        print("still English in a Vietnamese session:", text)
    sys.exit(f"{len(english)} messages without Vietnamese" if english else 0)
