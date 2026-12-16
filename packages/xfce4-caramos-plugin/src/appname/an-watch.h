/*
 * CaramOS app name for the Xfce panel: the active window's app, followed with libwnck (appname-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef AN_WATCH_H
#define AN_WATCH_H

#define WNCK_I_KNOW_THIS_IS_UNSTABLE
#include <libwnck/libwnck.h>

#include "an-name.h"

G_BEGIN_DECLS

typedef struct _AnWatch AnWatch;

typedef void (*AnWatchChanged) (const char *text, gpointer data);

/* Follows SCREEN's active window (WnckScreen::active-window-changed, the window's class and its app's name) and
 * calls FUNC with the text to show (an_text) each time it changes; never by polling. The apps' names are read again
 * when apps are installed or removed (GAppInfoMonitor). */
AnWatch *an_watch_new (WnckScreen *screen, AnWatchChanged func, gpointer data);
void an_watch_free (AnWatch *watch);

/* The text shown now. */
const char *an_watch_get_text (AnWatch *watch);

/* The window the text is for: the active one, the one before a panel or a menu took the focus; NULL on the desktop
 * (appname-2: its buttons act on it). */
WnckWindow *an_watch_get_window (AnWatch *watch);

/* FUNC is called with that window each time it is another one, or its state changed (maximised, minimised...). */
typedef void (*AnWatchWindowChanged) (WnckWindow *window, gpointer data);
void an_watch_on_window (AnWatch *watch, AnWatchWindowChanged func, gpointer data);

G_END_DECLS

#endif
