/*
 * CaramOS Control Center for the Xfce panel: tray icons in the colours of the theme.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * After the Dark mode tile (or Appearance) changed the theme or the icon theme, some icons of the tray kept the
 * colours of the old one until the next login (ticket H-1211): Update Manager's shield, CopyQ's scissors. This
 * watches the theme and the icon theme the session's programs get (XSETTINGS), and once a change has settled runs
 * caramos-tray-refresh with the text colour of the island, the colour of the button's own icons, which the tray also
 * uses for symbolic icons.
 *
 * Customize (caramos-looks) turns a look light or dark and starts the panel again, so the theme last seen is kept
 * for the session (in XDG_RUNTIME_DIR, gone once the user's last session ends), and an object that starts in another
 * theme than the one kept draws the icons again.
 */

#ifndef CC_TRAY_ICONS_H
#define CC_TRAY_ICONS_H

#include <glib-object.h>
#include <gtk/gtk.h>

#define CC_TRAY_REFRESH "/usr/share/caramos-ota/control-center/caramos-tray-refresh"
/* The tile writes the theme, the icon theme and the cursor one after the other, and GTK restyles at the next frame. */
#define CC_TRAY_SETTLE_MS 1500

#define CC_TYPE_TRAY_ICONS (cc_tray_icons_get_type ())
G_DECLARE_FINAL_TYPE (CcTrayIcons, cc_tray_icons, CC, TRAY_ICONS, GObject)

/* The colour as "#rrggbb" (free with g_free), or NULL when there is none. */
typedef char *(*CcTrayColourFunc) (gpointer user_data);

/* Watches the themes of the default GtkSettings. COLOUR is asked when a change has settled. */
CcTrayIcons *cc_tray_icons_new (CcTrayColourFunc colour, gpointer user_data);

/* "#rrggbb" of the channels of a colour (0 to 1). Free with g_free. */
char *cc_tray_to_hex (double red, double green, double blue);

/* caramos-tray-refresh's arguments (NULL-terminated, free with g_strfreev) for a change of the theme and icon theme
 * from BEFORE to AFTER, or NULL when nothing changed. COLOUR may be NULL. */
char **cc_tray_refresh_args (const char *theme_before, const char *icons_before, const char *theme_after,
                             const char *icons_after, const char *colour);

/* The text colour of a widget as its theme draws it normally (not pointed at), "#rrggbb"; NULL for no widget. Free
 * with g_free. */
char *cc_tray_widget_colour (GtkWidget *widget);

#endif
