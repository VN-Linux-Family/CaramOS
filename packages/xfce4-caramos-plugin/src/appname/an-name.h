/*
 * CaramOS app name for the Xfce panel: which name a window's app has (appname-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef AN_NAME_H
#define AN_NAME_H

#include <gio/gio.h>

G_BEGIN_DECLS

/* The longest name shown; a longer one ends in "…" (the label's ellipsis). */
#define AN_MAX_CHARS 32

/* The apps' names by window class, read from every .desktop file of the system and the account (GAppInfo), as
 * caramos-appname@caramos does on Cinnamon. */
typedef struct _AnIndex AnIndex;

AnIndex *an_index_new (void);
void an_index_free (AnIndex *index);

/* The name to show for a window of WM_CLASS (RES_CLASS, RES_NAME: "Firefox", "Navigator"; either may be NULL):
 *  - the app whose StartupWMClass is either of them (case aside);
 *  - else the app whose .desktop file is called after either of them (Thunar: thunar.desktop), or whose
 *    reverse-DNS id ends with it (Mousepad: org.xfce.mousepad.desktop);
 *  - else the app whose program is called so (gnome-calculator: org.gnome.Calculator.desktop);
 *  - else FALLBACK (wnck_application_get_name), when it is not empty;
 *  - else RES_CLASS.
 * The name is the one the launcher shows (its Vietnamese names of ln-names.c included). Apps shown in menus win over
 * hidden ones (NoDisplay). The window's title is never used: it changes with the open
 * document. A new string, or NULL when there is nothing to show. */
char *an_index_name (AnIndex *index, const char *res_class, const char *res_name, const char *fallback);

/* What the top bar shows: "Desktop" ("Màn hình nền") on the desktop (DESKTOP) or with no window, else
 * an_index_name. A new string. */
char *an_text (AnIndex *index, gboolean desktop, const char *res_class, const char *res_name, const char *fallback);

G_END_DECLS

#endif
