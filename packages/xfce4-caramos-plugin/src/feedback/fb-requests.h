/*
 * CaramOS Feedback & Help for the Xfce panel (feedback-1): the requests VNLF accepted, as the Cinnamon applet
 * (caramos-ota's applets/caramos-help@caramos/applet.js) reads and words them.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef FB_REQUESTS_H
#define FB_REQUESTS_H

#include <glib.h>

/* The texts are the applet's, in caramos-ota's catalogue. */
#define FB_GETTEXT_DOMAIN "caramos-ota"
#define FB_REQUESTS_SHOWN 5
#define FB_MESSAGE_CHARS 48
#define FB_KEEP_FINISHED_DAYS 30  /* as helpdesk.KEEP_FINISHED_DAYS: then only the window lists it */
#define FB_REFRESH_FIRST_SECONDS 60
#define FB_REFRESH_EVERY_SECONDS (30 * 60)

typedef struct
{
  gchar   *id;
  gchar   *type;
  gchar   *sent;
  gchar   *message;
  gchar   *url;
  gchar   *status;
  gchar   *finished;
  gboolean replied;
  gint     answers;
  gboolean shared;  /* "public" */
} FbRequest;

const gchar *fb_text (const gchar *msgid);
const gchar *fb_ntext (const gchar *singular, const gchar *plural, gulong count);

/* ~/.local/state/caramos-help/requests.json, or under $XDG_STATE_HOME. */
gchar *fb_requests_file (void);

/* Newest first, as caramos-help writes them; only entries with a https page. Never NULL. */
GPtrArray *fb_requests_parse (const gchar *text, gssize length);

gboolean fb_request_finished (const FbRequest *request);
/* A request VNLF finished more than FB_KEEP_FINISHED_DAYS ago leaves the menu. now: microseconds, as g_get_real_time. */
gboolean fb_request_listed (const FbRequest *request, gint64 now);
const gchar *fb_kind_name (const gchar *kind);
/* "d/m" in local time, "" for a date that does not read. */
gchar *fb_short_date (const gchar *iso);
/* One line of at most FB_MESSAGE_CHARS characters, "…" at the end when cut. */
gchar *fb_shorten (const gchar *text);
/* "H-1250 · Bug report · 3/12": the parts that are there. */
gchar *fb_request_title (const FbRequest *request);
/* What VNLF says about it, in the words of the window's list; FALSE while it is open and not answered. */
gboolean fb_request_status (const FbRequest *request, const gchar **icon, const gchar **text);

#endif
