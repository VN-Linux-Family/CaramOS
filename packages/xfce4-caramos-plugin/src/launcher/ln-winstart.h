/*
 * CaramOS launcher for the Xfce panel: the Windows 11 Start menu (launcher-5, layout = win11).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * CaramOS Looks' "Start kiểu Windows 11" as Cinnamon draws it (caramos-looks look/winstart.js): 640 px wide in the
 * middle of the screen, above the bar. A search box across the top; "Pinned" (6 columns, pin-rows rows) with "All >"
 * and "Recommended" (recent files, 2 columns, recommended of them) with "More >"; the user and the power button along
 * the bottom, each opening a small menu, as a right click on an app does ("Add to the desktop", "Uninstall"). "All"
 * lists every app in the menu's groups, "More" more recent files, and typing searches apps, the App Center, settings
 * and files (the recent ones, then the home folder's: ln-files.h).
 *
 * Its colours and sizes are CaramOS Looks' (start-menu/win11 xfce.css, in the theme): the plugin's own rules
 * (winstart.css) sit at the fallback priority, under the theme.
 */

#ifndef LN_WINSTART_H
#define LN_WINSTART_H

#include <gtk/gtk.h>

#include "ln-model.h"
#include "ln-settings.h"

G_BEGIN_DECLS

#define LN_WS_WIDTH 640
#define LN_WS_HEIGHT 720 /* at most */
#define LN_WS_PAD 32     /* the content's inset from the menu's sides */
#define LN_WS_COLUMNS 6
#define LN_WS_CELL_W 96  /* (640 - 2 x 32) / 6, as in Windows 11 */
#define LN_WS_CELL_H 86
#define LN_WS_GAP 12     /* from the bar */
#define LN_WS_SEARCH_APPS 10
#define LN_WS_SEARCH_OTHER 6
#define LN_WS_MORE 40    /* recent files under "More" */
/* The room round the menu for its shadow (0 8px 32px in CSS, 16px in GTK 3), with a compositor only. */
#define LN_WS_SHADOW_X 32
#define LN_WS_SHADOW_TOP 24
#define LN_WS_SHADOW_BOTTOM 40

typedef struct _LnWinStart LnWinStart;

/* ---- rules (no display needed) ---- */

/* The pinned apps' ids: PINS (pins: comma separated, each entry one id or alternatives split by '|', the first the
 * model has), or the built-in list (Windows 11's pins with the CaramOS app that does the same job) when PINS is NULL
 * or empty; missing apps are skipped, at most MAX. NULL-terminated. */
char **ln_winstart_pins (LnModel *model, const char *pins, guint max);
/* "Just now", "5 min ago", "2 h ago", "Yesterday at 15:20", "3 Dec" (Vietnamese: "3/12"), a year added when not
 * this one: how Windows 11 dates its recommendations. THEN and NOW in seconds since the epoch, local time. */
char *ln_winstart_ago (gint64 then, gint64 now);
/* The menu's height on a monitor HEIGHT tall with a bar BAR tall: 720 at most, 24 px clear; NATURAL (> 0) when fewer
 * pinned rows or recent files than Windows' 3 + 3 make it shorter (its first view's height, and 24 px under the last
 * row as above the first). */
int ln_winstart_height (int monitor_height, int bar, int natural);
/* The two lines of a pinned app's name (Windows 11 lets it take two): the most even break between words that fits
 * both lines in MAX px as WIDTH measures, else as many words as fit on the first; the rest goes to the second
 * (ellipsized). FIRST and SECOND are newly allocated; SECOND may be "". */
void ln_winstart_break (const char *name, int max, int (*width) (const char *text, gpointer data), gpointer data,
                        char **first, char **second);

/* ---- the menu ---- */

/* The icon of "Sleep": a file, or a theme's name while CaramOS Looks has not put its moon there. */
const char *ln_sleep_icon (void);

LnWinStart *ln_winstart_new (void (*launch) (const LnApp *app, gpointer data),
                             void (*open_changed) (gboolean open, gpointer data), gpointer data);
void ln_winstart_free (LnWinStart *ws);
void ln_winstart_set_model (LnWinStart *ws, LnModel *model);
void ln_winstart_set_settings (LnWinStart *ws, const LnSettings *settings);
void ln_winstart_set_look (LnWinStart *ws, gboolean dark, gboolean opaque);
/* Opens it on MONITOR over the bar SHELF (NULL: a bar 48 px tall at the bottom). */
void ln_winstart_show (LnWinStart *ws, const GdkRectangle *monitor, const GdkRectangle *shelf, gboolean at_top,
                       guint32 time);
void ln_winstart_hide (LnWinStart *ws);
gboolean ln_winstart_is_open (LnWinStart *ws);
gboolean ln_winstart_closed_just_now (LnWinStart *ws);
/* Runs the commands of the account, power and app menus through HOOK first (the tests): TRUE from it, nothing is run. */
void ln_winstart_set_command_hook (LnWinStart *ws, gboolean (*hook) (const char *const *argv, gpointer data),
                                   gpointer data);
/* Opens recent files through HOOK first (the tests): TRUE from it, nothing is opened. */
void ln_winstart_set_uri_hook (LnWinStart *ws, gboolean (*hook) (const char *uri, gpointer data), gpointer data);

/* ---- for the tests ---- */

GtkWidget *ln_winstart_get_widget (LnWinStart *ws);
GtkWidget *ln_winstart_get_card (LnWinStart *ws);
GtkWidget *ln_winstart_get_entry (LnWinStart *ws);
/* "home", "all", "more" or "search". */
const char *ln_winstart_get_view (LnWinStart *ws);
/* The items arrow keys move through, in order: the pinned tiles at home, the lines of a list. */
GPtrArray *ln_winstart_get_rows (LnWinStart *ws);
int ln_winstart_get_selected (LnWinStart *ws);
/* The home view's recommendations (buttons), in order. */
GPtrArray *ln_winstart_get_recs (LnWinStart *ws);
/* The titles of a list's groups ("Apps", "Settings"...), in order. */
GPtrArray *ln_winstart_get_titles (LnWinStart *ws);
/* The header's button: "All >" or "More >" at home (INDEX 0, 1), "< Back" in a list (0). */
GtkWidget *ln_winstart_get_header_button (LnWinStart *ws, int index);
GtkWidget *ln_winstart_get_user (LnWinStart *ws);
GtkWidget *ln_winstart_get_power (LnWinStart *ws);
/* The open account, power or app menu's items, NULL when none is open. */
GPtrArray *ln_winstart_get_flyout (LnWinStart *ws);
void ln_winstart_flush_search (LnWinStart *ws);
gboolean ln_winstart_key (LnWinStart *ws, guint keyval, GdkModifierType state);

G_END_DECLS

#endif
