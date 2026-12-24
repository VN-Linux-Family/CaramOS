"""The field "Scale" of xfce4-display-settings as a person in Vietnamese types into it.

The dialog's interface is compiled into the program; this reads the field's properties from there, makes the same
GtkSpinButton and types "1.25" and "1,25" into it. Exit status 0 when both give 1.25 and the field cannot go above 3."""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402


def interface(program: str) -> ET.Element:
    data = open(program, "rb").read()
    for match in re.finditer(rb"<\?xml.*?</interface>", data, re.S):
        if b'id="spin-scale"' in match.group():
            return ET.fromstring(match.group())
    sys.exit("no dialog with a field spin-scale in " + program)


def properties(node: ET.Element) -> dict[str, str]:
    return {item.get("name"): item.text or "" for item in node.findall("property")}


def main() -> int:
    root = interface(sys.argv[1])
    spin = properties(root.find(".//object[@id='spin-scale']"))
    adjustment = properties(root.find(f".//object[@id='{spin['adjustment']}']"))
    print(f"numeric={spin.get('numeric')} lower={adjustment['lower']} upper={adjustment['upper']}")
    wrong = []
    for typed in ("1.25", "1,25"):
        field = Gtk.SpinButton(adjustment=Gtk.Adjustment(value=1, lower=float(adjustment["lower"]),
                                                         upper=float(adjustment["upper"]), step_increment=0.25),
                               digits=int(spin.get("digits", "0")))
        field.set_numeric(spin.get("numeric") == "True")
        field.set_text("")
        field.insert_text(typed, 0)  # as typing does: a numeric field drops what it does not take
        field.update()
        value = field.get_value()
        print(f"typed {typed}: {value:g}")
        if abs(value - 1.25) > 1e-9:
            wrong.append(typed)
    if float(adjustment["upper"]) > 3:
        wrong.append(f"upper end {adjustment['upper']}")
    if wrong:
        print("wrong: " + ", ".join(wrong))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
