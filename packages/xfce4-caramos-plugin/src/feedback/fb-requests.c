/*
 * CaramOS Feedback & Help for the Xfce panel (feedback-1): the requests, as the Cinnamon applet reads them.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <glib.h>
#include <json-glib/json-glib.h>
#include <string.h>

#include "fb-requests.h"

const gchar *
fb_text (const gchar *msgid)
{
  return g_dgettext (FB_GETTEXT_DOMAIN, msgid);
}

const gchar *
fb_ntext (const gchar *singular, const gchar *plural, gulong count)
{
  return g_dngettext (FB_GETTEXT_DOMAIN, singular, plural, count);
}

gchar *
fb_requests_file (void)
{
  const gchar *state = g_getenv ("XDG_STATE_HOME");

  if (state != NULL && *state != '\0')
    return g_build_filename (state, "caramos-help", "requests.json", NULL);
  return g_build_filename (g_get_home_dir (), ".local", "state", "caramos-help", "requests.json", NULL);
}

static void
request_free (gpointer data)
{
  FbRequest *request = data;

  g_free (request->id);
  g_free (request->type);
  g_free (request->sent);
  g_free (request->message);
  g_free (request->url);
  g_free (request->status);
  g_free (request->finished);
  g_free (request);
}

/* A string member, or an integer one as text (the id); NULL otherwise. */
static gchar *
member_text (JsonObject *object, const gchar *name)
{
  JsonNode *node = json_object_get_member (object, name);

  if (node == NULL || !JSON_NODE_HOLDS_VALUE (node))
    return NULL;
  if (json_node_get_value_type (node) == G_TYPE_STRING)
    return g_strdup (json_node_get_string (node));
  if (json_node_get_value_type (node) == G_TYPE_INT64)
    return g_strdup_printf ("%" G_GINT64_FORMAT, json_node_get_int (node));
  return NULL;
}

static gboolean
member_true (JsonObject *object, const gchar *name)
{
  JsonNode *node = json_object_get_member (object, name);

  return node != NULL && JSON_NODE_HOLDS_VALUE (node) && json_node_get_value_type (node) == G_TYPE_BOOLEAN
         && json_node_get_boolean (node);
}

GPtrArray *
fb_requests_parse (const gchar *text, gssize length)
{
  GPtrArray  *requests = g_ptr_array_new_with_free_func (request_free);
  JsonParser *parser;
  JsonNode   *root, *list;
  JsonArray  *items;

  if (text == NULL)
    return requests;
  parser = json_parser_new ();
  if (!json_parser_load_from_data (parser, text, length, NULL)
      || (root = json_parser_get_root (parser)) == NULL || !JSON_NODE_HOLDS_OBJECT (root)
      || (list = json_object_get_member (json_node_get_object (root), "requests")) == NULL
      || !JSON_NODE_HOLDS_ARRAY (list))
    {
      g_object_unref (parser);
      return requests;
    }
  items = json_node_get_array (list);
  for (guint i = 0; i < json_array_get_length (items); i++)
    {
      JsonNode   *node = json_array_get_element (items, i);
      JsonObject *object;
      JsonNode   *answers;
      FbRequest  *request;
      gchar      *url;

      if (!JSON_NODE_HOLDS_OBJECT (node))
        continue;
      object = json_node_get_object (node);
      url = member_text (object, "url");
      if (url == NULL || !g_str_has_prefix (url, "https://"))
        {
          g_free (url);
          continue;
        }
      request = g_new0 (FbRequest, 1);
      request->url = url;
      request->id = member_text (object, "id");
      request->type = member_text (object, "type");
      request->sent = member_text (object, "sent");
      request->message = member_text (object, "message");
      request->status = member_text (object, "status");
      request->finished = member_text (object, "finished");
      request->replied = member_true (object, "replied");
      request->shared = member_true (object, "public");
      answers = json_object_get_member (object, "answers");
      if (answers != NULL && JSON_NODE_HOLDS_VALUE (answers) && json_node_get_value_type (answers) == G_TYPE_INT64
          && json_node_get_int (answers) > 0)
        request->answers = (gint) MIN (json_node_get_int (answers), G_MAXINT);
      g_ptr_array_add (requests, request);
    }
  g_object_unref (parser);
  return requests;
}

gboolean
fb_request_finished (const FbRequest *request)
{
  return g_strcmp0 (request->status, "RESOLVED") == 0 || g_strcmp0 (request->status, "CLOSED") == 0
         || g_strcmp0 (request->status, "GONE") == 0;
}

static GDateTime *
read_date (const gchar *iso)
{
  GTimeZone *local;
  GDateTime *when;

  if (iso == NULL || *iso == '\0')
    return NULL;
  local = g_time_zone_new_local ();
  when = g_date_time_new_from_iso8601 (iso, local);  /* no zone in it: local, as JavaScript's Date */
  g_time_zone_unref (local);
  return when;
}

gboolean
fb_request_listed (const FbRequest *request, gint64 now)
{
  GDateTime *when;
  gint64     age;

  if (!fb_request_finished (request))
    return TRUE;
  when = read_date (request->finished);
  if (when == NULL)
    return TRUE;
  age = now - g_date_time_to_unix (when) * G_USEC_PER_SEC - g_date_time_get_microsecond (when);
  g_date_time_unref (when);
  return age <= (gint64) FB_KEEP_FINISHED_DAYS * 24 * 3600 * G_USEC_PER_SEC;
}

const gchar *
fb_kind_name (const gchar *kind)
{
  if (g_strcmp0 (kind, "driver") == 0)
    return fb_text ("Driver help");
  if (g_strcmp0 (kind, "bug") == 0)
    return fb_text ("Bug report");
  if (g_strcmp0 (kind, "feedback") == 0)
    return fb_text ("Feedback");
  return fb_text ("Help");
}

gchar *
fb_short_date (const gchar *iso)
{
  GDateTime *when = read_date (iso), *local;
  gchar     *text;

  if (when == NULL)
    return g_strdup ("");
  local = g_date_time_to_local (when);
  text = g_strdup_printf ("%d/%d", g_date_time_get_day_of_month (local), g_date_time_get_month (local));
  g_date_time_unref (local);
  g_date_time_unref (when);
  return text;
}

gchar *
fb_shorten (const gchar *text)
{
  GString *flat = g_string_new (NULL);
  gboolean space = FALSE;
  glong    length;
  gchar   *cut, *out;

  for (const gchar *p = text != NULL ? text : ""; *p != '\0'; p = g_utf8_next_char (p))
    {
      gunichar c = g_utf8_get_char (p);

      if (g_unichar_isspace (c))
        space = flat->len > 0;
      else
        {
          if (space)
            g_string_append_c (flat, ' ');
          space = FALSE;
          g_string_append_unichar (flat, c);
        }
    }
  length = g_utf8_strlen (flat->str, -1);
  if (length <= FB_MESSAGE_CHARS)
    return g_string_free (flat, FALSE);
  cut = g_utf8_substring (flat->str, 0, FB_MESSAGE_CHARS - 1);
  out = g_strconcat (cut, "…", NULL);
  g_free (cut);
  g_string_free (flat, TRUE);
  return out;
}

gchar *
fb_request_title (const FbRequest *request)
{
  GPtrArray *parts = g_ptr_array_new ();
  gchar     *date = fb_short_date (request->sent), *title;

  if (request->id != NULL && *request->id != '\0')
    g_ptr_array_add (parts, request->id);
  g_ptr_array_add (parts, (gpointer) fb_kind_name (request->type));
  if (*date != '\0')
    g_ptr_array_add (parts, date);
  g_ptr_array_add (parts, NULL);
  title = g_strjoinv (" · ", (gchar **) parts->pdata);
  g_ptr_array_free (parts, TRUE);
  g_free (date);
  return title;
}

gboolean
fb_request_status (const FbRequest *request, const gchar **icon, const gchar **text)
{
  const gchar *i = NULL, *t = NULL;

  if (g_strcmp0 (request->status, "GONE") == 0)
    i = "action-unavailable-symbolic", t = fb_text ("No longer on VNLF");
  else if (request->replied)
    i = "mail-replied-symbolic", t = fb_text ("VNLF answered");
  else if (g_strcmp0 (request->status, "IN_REVIEW") == 0)
    i = "view-reveal-symbolic", t = fb_text ("VNLF is looking at it");
  else if (g_strcmp0 (request->status, "RESOLVED") == 0)
    i = "emblem-ok-symbolic", t = fb_text ("Resolved");
  else if (g_strcmp0 (request->status, "CLOSED") == 0)
    i = "window-close-symbolic", t = fb_text ("Closed");
  if (icon != NULL)
    *icon = i;
  if (text != NULL)
    *text = t;
  return i != NULL;
}
