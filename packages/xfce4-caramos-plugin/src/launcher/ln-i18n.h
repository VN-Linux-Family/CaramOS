/*
 * CaramOS launcher for the Xfce panel: translations.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The launcher's words are English in the code, Vietnamese in po/vi.po of this package (domain caramos-launcher):
 * they ship with the code that shows them, so a plugin newer than caramos-ota never shows an untranslated word.
 */

#ifndef LN_I18N_H
#define LN_I18N_H

#include <glib.h>
#include <libintl.h>

#define LN_GETTEXT_DOMAIN "caramos-launcher"

/* Binds the domain (CARAMOS_LN_LOCALEDIR, for the tests, or /usr/share/locale). Once per process. */
static inline void
ln_i18n_init (void)
{
  const char *dir = g_getenv ("CARAMOS_LN_LOCALEDIR");

  bindtextdomain (LN_GETTEXT_DOMAIN, (dir != NULL && *dir != '\0') ? dir : "/usr/share/locale");
  bind_textdomain_codeset (LN_GETTEXT_DOMAIN, "UTF-8");
}

#define _(s) dgettext (LN_GETTEXT_DOMAIN, s)

#endif
