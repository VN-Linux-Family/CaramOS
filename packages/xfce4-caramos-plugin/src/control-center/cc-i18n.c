/*
 * CaramOS Control Center for the Xfce panel: translations.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 */

#include <libintl.h>
#include <stdlib.h>

#include "cc-i18n.h"

void
cc_i18n_init (void)
{
  const char *dir = g_getenv ("CARAMOS_CC_LOCALEDIR");

  bindtextdomain (CC_GETTEXT_DOMAIN, (dir != NULL && *dir != '\0') ? dir : "/usr/share/locale");
  bind_textdomain_codeset (CC_GETTEXT_DOMAIN, "UTF-8");
  bindtextdomain (CC_OWN_GETTEXT_DOMAIN, (dir != NULL && *dir != '\0') ? dir : "/usr/share/locale");
  bind_textdomain_codeset (CC_OWN_GETTEXT_DOMAIN, "UTF-8");
}

const char *
cc_gettext (const char *msgid)
{
  return dgettext (CC_GETTEXT_DOMAIN, msgid);
}

const char *
cc_ngettext (const char *one, const char *many, gulong n)
{
  return dngettext (CC_GETTEXT_DOMAIN, one, many, n);
}

const char *
cc_own_gettext (const char *msgid)
{
  return dgettext (CC_OWN_GETTEXT_DOMAIN, msgid);
}
