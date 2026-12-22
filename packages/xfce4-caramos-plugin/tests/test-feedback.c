/*
 * CaramOS Feedback & Help for the Xfce panel: tests (feedback-1, src/feedback/).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The requests need no display; the menu does (Xvfb in `make check`), and is skipped without one. What they check is
 * what the Cinnamon applet (caramos-ota's applets/caramos-help@caramos/applet.js) does: owner 20/12, Xfce must look
 * and behave like Cinnamon.
 */

#include <gtk/gtk.h>
#include <string.h>

#include "fb-menu.h"
#include "fb-requests.h"

static gboolean have_display;

static const char *REQUESTS =
  "{\"requests\": ["
  "{\"id\": \"H-1300\", \"url\": \"https://vnlf.example/h/1300\", \"type\": \"bug\", \"sent\": \"2026-12-03T09:15:00+07:00\","
  " \"message\": \"  Không   mở được\\n máy in  \", \"public\": true},"
  "{\"id\": 1299, \"url\": \"https://vnlf.example/h/1299\", \"type\": \"driver\", \"sent\": \"2026-12-02T09:15:00+07:00\","
  " \"message\": \"x\", \"status\": \"IN_REVIEW\", \"answers\": 2},"
  "{\"id\": \"H-1298\", \"url\": \"http://vnlf.example/h/1298\", \"message\": \"not https\"},"
  "{\"id\": \"H-1297\", \"message\": \"no page\"},"
  "{\"id\": \"H-1296\", \"url\": \"https://vnlf.example/h/1296\", \"type\": \"feedback\", \"status\": \"RESOLVED\","
  " \"finished\": \"2026-12-01T10:00:00+07:00\", \"replied\": true},"
  "{\"id\": \"H-1295\", \"url\": \"https://vnlf.example/h/1295\", \"status\": \"CLOSED\","
  " \"finished\": \"2026-10-01T10:00:00+07:00\"},"
  "{\"id\": \"H-1294\", \"url\": \"https://vnlf.example/h/1294\", \"status\": \"GONE\", \"replied\": true},"
  "{\"id\": \"H-1293\", \"url\": \"https://vnlf.example/h/1293\"},"
  "{\"id\": \"H-1292\", \"url\": \"https://vnlf.example/h/1292\"},"
  "{\"id\": \"H-1291\", \"url\": \"https://vnlf.example/h/1291\"}"
  "]}";

/* 21/12/2026 12:00 in Vietnam. */
static gint64
now (void)
{
  GDateTime *when = g_date_time_new_from_iso8601 ("2026-12-21T12:00:00+07:00", NULL);
  gint64     at = g_date_time_to_unix (when) * G_USEC_PER_SEC;

  g_date_time_unref (when);
  return at;
}

static void
test_requests (void)
{
  GPtrArray *requests = fb_requests_parse (REQUESTS, -1);
  FbRequest *r;
  const char *icon, *text;
  char *s;

  /* Only the ones with a https page, in their order. */
  g_assert_cmpuint (requests->len, ==, 8);
  r = requests->pdata[0];
  g_assert_cmpstr (r->id, ==, "H-1300");
  g_assert_true (r->shared);
  g_assert_false (fb_request_finished (r));
  g_assert_false (fb_request_status (r, &icon, &text));
  s = fb_request_title (r);
  g_assert_cmpstr (s, ==, "H-1300 · Bug report · 3/12");
  g_free (s);
  s = fb_shorten (r->message);
  g_assert_cmpstr (s, ==, "Không mở được máy in");
  g_free (s);

  r = requests->pdata[1];
  g_assert_cmpstr (r->id, ==, "1299");  /* a number, as text */
  g_assert_cmpint (r->answers, ==, 2);
  g_assert_true (fb_request_status (r, &icon, &text));
  g_assert_cmpstr (icon, ==, "view-reveal-symbolic");
  g_assert_cmpstr (text, ==, "VNLF is looking at it");
  s = fb_request_title (r);
  g_assert_cmpstr (s, ==, "1299 · Driver help · 2/12");
  g_free (s);

  r = requests->pdata[2];  /* H-1296: answered beats resolved, as the applet's statusOf */
  g_assert_true (fb_request_finished (r));
  g_assert_true (fb_request_listed (r, now ()));
  g_assert_true (fb_request_status (r, &icon, &text));
  g_assert_cmpstr (icon, ==, "mail-replied-symbolic");
  s = fb_request_title (r);
  g_assert_cmpstr (s, ==, "H-1296 · Feedback");
  g_free (s);

  r = requests->pdata[3];  /* H-1295: closed 81 days ago, only the window lists it */
  g_assert_false (fb_request_listed (r, now ()));
  g_assert_true (fb_request_status (r, &icon, &text));
  g_assert_cmpstr (text, ==, "Closed");

  r = requests->pdata[4];  /* H-1294: gone beats answered; no date, so it stays listed */
  g_assert_true (fb_request_listed (r, now ()));
  g_assert_true (fb_request_status (r, &icon, &text));
  g_assert_cmpstr (icon, ==, "action-unavailable-symbolic");
  g_assert_cmpstr (text, ==, "No longer on VNLF");
  s = fb_request_title (r);
  g_assert_cmpstr (s, ==, "H-1294 · Help");
  g_free (s);
  g_ptr_array_unref (requests);

  /* Nothing to read: no list. */
  requests = fb_requests_parse ("not json", -1);
  g_assert_cmpuint (requests->len, ==, 0);
  g_ptr_array_unref (requests);
  requests = fb_requests_parse ("{\"requests\": 3}", -1);
  g_assert_cmpuint (requests->len, ==, 0);
  g_ptr_array_unref (requests);
  requests = fb_requests_parse (NULL, -1);
  g_assert_cmpuint (requests->len, ==, 0);
  g_ptr_array_unref (requests);

  /* 48 characters at most, the last one "…". */
  s = fb_shorten ("Một hai ba bốn năm sáu bảy tám chín mười một hai ba bốn năm sáu");
  g_assert_cmpint (g_utf8_strlen (s, -1), ==, 48);
  g_assert_true (g_str_has_suffix (s, "…"));
  g_free (s);
  s = fb_short_date ("not a date");
  g_assert_cmpstr (s, ==, "");
  g_free (s);

  /* "icon-size": 16 unless CaramOS Looks says otherwise, never 0 nor a size no bar has. */
  g_assert_cmpuint (fb_icon_size (0), ==, 16);
  g_assert_cmpuint (fb_icon_size (18), ==, 18);
  g_assert_cmpuint (fb_icon_size (2), ==, 8);
  g_assert_cmpuint (fb_icon_size (500), ==, 64);

  g_setenv ("XDG_STATE_HOME", "/tmp/fb-state", TRUE);
  s = fb_requests_file ();
  g_assert_cmpstr (s, ==, "/tmp/fb-state/caramos-help/requests.json");
  g_free (s);
  g_unsetenv ("XDG_STATE_HOME");
}

/* The labels of an item's row, top to bottom, joined by "|". */
static void
collect_labels (GtkWidget *widget, gpointer data)
{
  if (GTK_IS_LABEL (widget))
    {
      GString *out = data;

      if (out->len > 0)
        g_string_append_c (out, '|');
      g_string_append (out, gtk_label_get_text (GTK_LABEL (widget)));
    }
  else if (GTK_IS_CONTAINER (widget))
    gtk_container_foreach (GTK_CONTAINER (widget), collect_labels, data);
}

static char *
item_text (GtkWidget *item)
{
  GString *out = g_string_new (NULL);

  if (GTK_IS_SEPARATOR_MENU_ITEM (item))
    g_string_append (out, "--");
  else
    gtk_container_foreach (GTK_CONTAINER (item), collect_labels, out);
  return g_string_free (out, FALSE);
}

static void
test_menu (void)
{
  GPtrArray *requests;
  GtkWidget *menu;
  GList     *items, *l;
  GString   *all = g_string_new (NULL);
  const char *expected[] = {
    "Feedback & Help|Write to the Vietnam Linux Family community",
    "--",
    "Ask for help|Something does not work and you need advice",
    "Report a bug|CaramOS or one of its apps does something wrong",
    "Send feedback|An idea or a wish for CaramOS",
    "Driver Check|See which drivers this computer is missing",
    "--",
    "Your requests",
    "H-1300 · Bug report · 3/12|Không mở được máy in|Shared with the community",
    "1299 · Driver help · 2/12|x|VNLF is looking at it|2 answers from the community",
    "H-1296 · Feedback|VNLF answered",
    "H-1294 · Help|No longer on VNLF",
    "H-1293 · Help",
    "See all 8 requests",
    NULL };
  guint n = 0;

  if (!have_display)
    {
      g_test_skip ("no display");
      return;
    }
  /* No request: the header and the four actions only. */
  menu = fb_menu_new (NULL, now ());
  g_assert_true (gtk_style_context_has_class (gtk_widget_get_style_context (menu), "caramos-help-popup"));
  g_assert_false (gtk_menu_get_reserve_toggle_size (GTK_MENU (menu)));
  items = gtk_container_get_children (GTK_CONTAINER (menu));
  g_assert_cmpuint (g_list_length (items), ==, 6);
  g_list_free (items);
  gtk_widget_destroy (menu);

  requests = fb_requests_parse (REQUESTS, -1);
  menu = fb_menu_new (requests, now ());
  items = gtk_container_get_children (GTK_CONTAINER (menu));
  for (l = items; l != NULL; l = l->next, n++)
    {
      char *text = item_text (l->data);

      g_assert_nonnull (expected[n]);
      g_assert_cmpstr (text, ==, expected[n]);
      g_free (text);
    }
  g_assert_null (expected[n]);

  /* What each one opens: the applet's commands, the request's page. */
  g_assert_cmpstr (g_object_get_data (g_list_nth_data (items, 2), "caramos-fb-command"), ==, "caramos-help --type os");
  g_assert_cmpstr (g_object_get_data (g_list_nth_data (items, 3), "caramos-fb-command"), ==, "caramos-help --type bug");
  g_assert_cmpstr (g_object_get_data (g_list_nth_data (items, 4), "caramos-fb-command"), ==,
                   "caramos-help --type feedback");
  g_assert_cmpstr (g_object_get_data (g_list_nth_data (items, 5), "caramos-fb-command"), ==, "caramos-driver-check");
  g_assert_cmpstr (g_object_get_data (g_list_nth_data (items, 8), "caramos-fb-url"), ==, "https://vnlf.example/h/1300");
  g_assert_cmpstr (g_object_get_data (g_list_nth_data (items, 13), "caramos-fb-command"), ==, "caramos-help --requests");
  /* The header and the section title open nothing, and are not drawn as disabled. */
  g_assert_true (gtk_widget_get_sensitive (g_list_nth_data (items, 0)));
  g_assert_null (g_object_get_data (g_list_nth_data (items, 0), "caramos-fb-command"));
  g_assert_null (g_object_get_data (g_list_nth_data (items, 7), "caramos-fb-command"));
  /* A finished request is dimmer, as on Cinnamon (150 of 255). */
  g_assert_cmpfloat_with_epsilon (gtk_widget_get_opacity (gtk_bin_get_child (g_list_nth_data (items, 10))),
                                  150.0 / 255.0, 0.01);
  g_assert_cmpfloat_with_epsilon (gtk_widget_get_opacity (gtk_bin_get_child (g_list_nth_data (items, 8))), 1.0, 0.01);
  g_list_free (items);
  gtk_widget_destroy (menu);
  g_ptr_array_unref (requests);
  g_string_free (all, TRUE);
}

int
main (int argc, char **argv)
{
  g_setenv ("LANGUAGE", "C", TRUE);
  g_setenv ("TZ", "Asia/Ho_Chi_Minh", TRUE);
  g_setenv ("NO_AT_BRIDGE", "1", TRUE);
  have_display = g_getenv ("DISPLAY") != NULL && gtk_init_check (&argc, &argv);
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/feedback/requests", test_requests);
  g_test_add_func ("/feedback/menu", test_menu);
  return g_test_run ();
}
