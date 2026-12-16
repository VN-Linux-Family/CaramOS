/*
 * CaramOS workspaces for the Xfce panel: translations.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The launcher's domain (caramos-launcher, po/ of this package), as the app name of the top bar.
 */

#ifndef WS_I18N_H
#define WS_I18N_H

#include <glib.h>
#include <libintl.h>

#define WS_GETTEXT_DOMAIN "caramos-launcher"

/* Binds the domain (CARAMOS_LN_LOCALEDIR, for the tests, or /usr/share/locale). */
static inline void
ws_i18n_init (void)
{
  const char *dir = g_getenv ("CARAMOS_LN_LOCALEDIR");

  bindtextdomain (WS_GETTEXT_DOMAIN, (dir != NULL && *dir != '\0') ? dir : "/usr/share/locale");
  bind_textdomain_codeset (WS_GETTEXT_DOMAIN, "UTF-8");
}

#define _(s) dgettext (WS_GETTEXT_DOMAIN, s)

#endif
