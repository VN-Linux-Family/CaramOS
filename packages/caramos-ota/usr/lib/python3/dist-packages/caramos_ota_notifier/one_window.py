"""One Update Center in a session: opening it again raises the window that is open, as with other apps.

Two of them stood beside each other, and the second said that another check was at work: the first one's.
The open window answers on the session bus as other programs do (org.freedesktop.Application, Activate).
"""

from __future__ import annotations

NAME = "net.vietnamlinuxfamily.CaramOS.UpdateCenter"
PATH = "/net/vietnamlinuxfamily/CaramOS/UpdateCenter"
INTERFACE = "org.freedesktop.Application"
INTERFACES = f"""<node><interface name="{INTERFACE}">
<method name="Activate"><arg type="a{{sv}}" name="platform_data" direction="in"/></method></interface></node>"""
STARTUP_ID = "desktop-startup-id"   # its key in platform_data; the window manager raises a window only with one
ANSWER_MS = 3000   # an open window that hangs does not keep a new one from opening


def raise_open_window(startup_id: str = "") -> bool:
    """Whether an Update Center is open in this session; it comes to the front then."""

    from gi.repository import Gio, GLib

    data = {STARTUP_ID: GLib.Variant("s", startup_id)} if startup_id else {}
    try:
        Gio.bus_get_sync(Gio.BusType.SESSION, None).call_sync(
            NAME, PATH, INTERFACE, "Activate", GLib.Variant("(a{sv})", (data,)), None, Gio.DBusCallFlags.NO_AUTO_START,
            ANSWER_MS, None)
    except GLib.Error:   # nobody has the name, no answer, or no session bus
        return False
    return True


def answer_for(window, raised=lambda: None) -> None:
    """The next Update Center that is opened raises `window` for as long as this program runs; then raised() is called."""

    from gi.repository import Gio, GLib

    def on_call(_bus, _sender, _path, _interface, _method, parameters, invocation) -> None:
        startup_id = parameters.unpack()[0].get(STARTUP_ID)
        invocation.return_value(None)
        if startup_id:
            window.set_startup_id(startup_id)
        window.present()
        raised()

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.register_object(PATH, Gio.DBusNodeInfo.new_for_xml(INTERFACES).interfaces[0], on_call, None, None)
    except GLib.Error:
        return
    Gio.bus_own_name_on_connection(bus, NAME, Gio.BusNameOwnerFlags.NONE, None, None)
