/*
 * CaramOS Control Center for the Xfce panel: translations.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The strings are the ones of the Python Control Center and of CaramOS Cinnamon: one gettext domain,
 * caramos-control-center, whose catalogue (caramos-ota's po/caramos-control-center) stays the only source of
 * translations. The plugin lives in the panel's process, so it must not call textdomain() or bind_textdomain_codeset()
 * for the process: it uses dgettext() with its own domain only.
 */

#ifndef CC_I18N_H
#define CC_I18N_H

#include <glib.h>

#define CC_GETTEXT_DOMAIN "caramos-control-center"

/* Binds the domain to /usr/share/locale (or $CARAMOS_CC_LOCALEDIR, which the tests set). Safe to call twice. */
void cc_i18n_init (void);

const char *cc_gettext (const char *msgid);
const char *cc_ngettext (const char *one, const char *many, gulong n);

#define _(s) cc_gettext (s)
/* Marks a msgid that is translated later, with _() on the variable. */
#define N_(s) (s)

#endif
