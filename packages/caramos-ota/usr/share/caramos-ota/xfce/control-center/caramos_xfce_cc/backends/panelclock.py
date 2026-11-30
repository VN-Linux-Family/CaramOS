"""Whether Xfce's own clock is on the taskbar. On CaramOS Xfce the clock is the Control Center's, beside its button,
with the lunar calendar (ticket H-1178). It shows only where no panel holds Xfce's clock plugin, so that there are
never two clocks: not before migration 20261120100400 took Xfce's clock out of the right island, and not when
someone adds it again.

A panel reads which plugins it holds when it starts, and then only follows what is added or removed in it. So the
Control Center hides its clock as soon as Xfce's is added, and shows it again as soon as the panel removes Xfce's
clock: the panel then deletes that clock's settings (/plugins/plugin-N). Up to CaramOS 1.5.2.5 it waited for the next
login, so someone who added Xfce's clock and took it out again had no clock at all until then (ticket H-1230).

A clock taken out of the list of a panel's plugins only (/panels/panel-N/plugin-ids), as the migration does while the
panel runs, is still on the taskbar until the panel starts again, so the Control Center's waits for that."""

from __future__ import annotations

import logging
import re

from gi.repository import GLib, GObject

LOG = logging.getLogger("caramos-control-center")

CHANNEL = "xfce4-panel"
CLOCK = "clock"
WATCHED = re.compile(r"/panels|/panels/panel-\d+/plugin-ids|/plugins/plugin-\d+")
PLUGIN = re.compile(r"/plugins/plugin-(\d+)")


def xfce_clocks(panels: list[int], plugin_ids: dict[int, list[int]], names: dict[int, str]) -> set[int]:
    """The Xfce clock plugins of the panels in use, by number."""

    return {plugin for panel in panels for plugin in plugin_ids.get(panel, []) if names.get(plugin) == CLOCK}


def xfce_clock_shown(panels: list[int], plugin_ids: dict[int, list[int]], names: dict[int, str]) -> bool:
    """True when one of the panels in use holds Xfce's clock plugin."""

    return bool(xfce_clocks(panels, plugin_ids, names))


class PanelClock(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, channel: object | None = None) -> None:
        super().__init__()
        self.channel = channel if channel is not None else self._open()
        if self.channel is not None:
            self.channel.connect("property-changed", self._on_property_changed)
        # The Xfce clocks on the taskbar now, as far as the settings tell: the panel shows those it held when it
        # started and those added since, until it removes them.
        self.clocks = self._read()
        self.xfce_clock = bool(self.clocks)

    @staticmethod
    def _open() -> object | None:
        try:
            import gi

            gi.require_version("Xfconf", "0")
            from gi.repository import Xfconf

            Xfconf.init()
            return Xfconf.Channel.get(CHANNEL)
        except (GLib.Error, ImportError, ValueError) as exc:
            LOG.warning("xfconf %s: %s", CHANNEL, exc)
            return None

    def _ints(self, prop: str) -> list[int]:
        values = self.channel.get_arrayv(prop) if self.channel is not None else None
        return [int(value) for value in values or [] if isinstance(value, int)]

    def _read(self) -> set[int]:
        if self.channel is None:
            return set()
        panels = self._ints("/panels")
        plugin_ids = {panel: self._ints(f"/panels/panel-{panel}/plugin-ids") for panel in panels}
        names = {plugin: self.channel.get_string(f"/plugins/plugin-{plugin}", "")
                 for ids in plugin_ids.values() for plugin in ids}
        return xfce_clocks(panels, plugin_ids, names)

    def _on_property_changed(self, _channel: object, prop: str, _value: object) -> None:
        if not WATCHED.fullmatch(prop):
            return
        clocks = self.clocks | self._read()
        plugin = PLUGIN.fullmatch(prop)
        if plugin and self.channel.get_string(prop, "") != CLOCK:
            # The panel removed this plugin: it deleted its settings. A clock only left out of plugin-ids stays.
            clocks.discard(int(plugin.group(1)))
        self.clocks = clocks
        if self.xfce_clock != bool(clocks):
            self.xfce_clock = bool(clocks)
            self.emit("changed")
