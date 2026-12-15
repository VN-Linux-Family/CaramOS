/*
 * CaramOS Control Center for the Xfce panel: the Control Center on the session bus.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The same D-Bus surface as the Python Control Center (a GApplication): the name
 * net.vietnamlinuxfamily.caramos.ControlCenter and, at /net/vietnamlinuxfamily/caramos/ControlCenter, org.gtk.Actions
 * with "osd" (parameter "output" or "input"), which caramos-volume activates for the sound keys, and "toggle", which
 * opens or closes the popup (it replaces `caramos-control-center --toggle`).
 */

#ifndef CC_DBUS_H
#define CC_DBUS_H

#include <gio/gio.h>

#define CC_DBUS_NAME "net.vietnamlinuxfamily.caramos.ControlCenter"
#define CC_DBUS_PATH "/net/vietnamlinuxfamily/caramos/ControlCenter"

/* Asks for the name, without waiting, and exports ACTIONS while it is ours. When someone else has the name (the Python
 * Control Center of the old plugin until the panel restarts, or a second instance of the plugin) it is left to them
 * and not queued for: the clock and the indicator work all the same. Returns the owner id for cc_dbus_unown. */
guint cc_dbus_own (GActionGroup *actions);

/* Takes the actions off the bus and gives the name back. GLib releases the name with a synchronous call to the bus
 * daemon: this happens once, when the plugin goes. */
void cc_dbus_unown (guint owner_id);

#endif
