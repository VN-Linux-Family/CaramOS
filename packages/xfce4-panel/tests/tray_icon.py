#!/usr/bin/python3
"""A tray icon of the old kind (XEmbed, freedesktop's System Tray protocol): one plain colour.

    tray_icon.py NAME RRGGBB rgba|rgb

rgba: a window with an alpha channel, as GTK, Qt and Wine make it when the tray offers one; the panel paints these
itself. rgb: a window without, which the X server puts on the screen.
"""

import sys

from Xlib import X, Xutil, display
from Xlib.protocol import event

name, colour, kind = sys.argv[1], int(sys.argv[2], 16), sys.argv[3]
d = display.Display()
screen = d.screen()
if kind == "rgba":
    depth = 32
    visual = next(v.visual_id for allowed in screen.allowed_depths if allowed.depth == 32
                  for v in allowed.visuals if v.visual_class == X.TrueColor)
    colour |= 0xFF000000
else:
    depth, visual = screen.root_depth, screen.root_visual
window = screen.root.create_window(
    0, 0, 22, 22, 0, depth, X.InputOutput, visual, background_pixel=colour, border_pixel=0,
    colormap=screen.root.create_colormap(visual, X.AllocNone), event_mask=X.StructureNotifyMask | X.ExposureMask)
window.set_wm_name(name)
window.set_wm_class(name, name)
# The tray takes a window that names no size for one that does not want to be seen.
window.set_wm_normal_hints(flags=Xutil.PMinSize, min_width=22, min_height=22)
window.change_property(d.intern_atom("_XEMBED_INFO"), d.intern_atom("_XEMBED_INFO"), 32, [0, 1])
tray = d.get_selection_owner(d.intern_atom("_NET_SYSTEM_TRAY_S0"))
if not tray:
    sys.exit("no tray")
tray.send_event(event.ClientMessage(window=tray, client_type=d.intern_atom("_NET_SYSTEM_TRAY_OPCODE"),
                                    data=(32, [X.CurrentTime, 0, window.id, 0, 0])))
d.flush()
print(window.id, flush=True)
while True:
    if d.next_event().type == X.Expose:
        window.clear_area()
        d.flush()
