/*
 * CaramOS Control Center for the Xfce panel: tests of the copied-files fix (H-1204).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The expected values are tests/fixtures/copied_files.json, which tests/tools/make-fixtures.py writes from the Python
 * Control Center (the reference). The watcher test needs a display and exits 77 (skipped) without one.
 */

#include <gtk/gtk.h>
#include <string.h>

#include "cc-copied-files.h"
#include "test-helpers.h"

static JsonParser *fixture;

static guchar *
unhex (const char *hex, gsize *len)
{
  gsize n = strlen (hex) / 2;
  guchar *out = g_malloc (n + 1);

  for (gsize i = 0; i < n; i++)
    {
      unsigned int byte;
      sscanf (hex + 2 * i, "%2x", &byte);
      out[i] = (guchar) byte;
    }
  out[n] = 0;
  *len = n;
  return out;
}

static void
test_lists (void)
{
  JsonArray *rows = json_object_get_array_member (ROOT (fixture), "lists");

  for (guint i = 0; i < json_array_get_length (rows); i++)
    {
      JsonObject *row = json_array_get_object_element (rows, i);
      const char *hex = json_object_get_string_member (row, "data_hex");
      JsonNode *result = json_object_get_member (row, "result");
      gsize len;
      guchar *data = unhex (hex, &len);
      char *action = NULL;
      char **uris = NULL;
      gboolean fixed = cc_copied_files_fixed_list (data, len, &action, &uris);

      if (JSON_NODE_HOLDS_NULL (result))
        {
          if (fixed)
            g_error ("list %s: fixed, want left alone", hex);
          g_assert_null (action);
          g_assert_null (uris);
        }
      else
        {
          JsonObject *want = json_node_get_object (result);
          JsonArray *want_uris = json_object_get_array_member (want, "uris");
          GBytes *bytes;
          gsize want_len;
          guchar *want_bytes = unhex (json_object_get_string_member (want, "bytes_hex"), &want_len);

          if (!fixed)
            g_error ("list %s: left alone, want fixed", hex);
          g_assert_cmpstr (action, ==, json_object_get_string_member (want, "action"));
          g_assert_cmpuint (g_strv_length (uris), ==, json_array_get_length (want_uris));
          for (guint u = 0; uris[u] != NULL; u++)
            g_assert_cmpstr (uris[u], ==, json_array_get_string_element (want_uris, u));
          bytes = cc_copied_files_bytes (action, uris);
          g_assert_cmpmem (g_bytes_get_data (bytes, NULL), g_bytes_get_size (bytes), want_bytes, want_len);
          g_bytes_unref (bytes);
          g_free (want_bytes);
        }
      g_free (action);
      g_strfreev (uris);
      g_free (data);
    }
}

static void
test_null_and_empty (void)
{
  char *action = NULL;
  char **uris = NULL;

  g_assert_false (cc_copied_files_fixed_list (NULL, 0, &action, &uris));
  g_assert_false (cc_copied_files_fixed_list ((const guchar *) "", 0, &action, &uris));
  g_assert_false (cc_copied_files_fixed_list ((const guchar *) "copy\r\nfile:///a\0\r\n", 18, &action, &uris));
  g_assert_null (action);
  g_assert_null (uris);
}

static void
test_paths (void)
{
  JsonArray *rows = json_object_get_array_member (ROOT (fixture), "paths");

  for (guint i = 0; i < json_array_get_length (rows); i++)
    {
      JsonObject *row = json_array_get_object_element (rows, i);
      JsonArray *list = json_object_get_array_member (row, "uris");
      guint n = json_array_get_length (list);
      char **uris = g_new0 (char *, n + 1);
      char *got;

      for (guint u = 0; u < n; u++)
        uris[u] = g_strdup (json_array_get_string_element (list, u));
      got = cc_copied_files_paths (uris);
      g_assert_cmpstr (got, ==, json_object_get_string_member (row, "result"));
      g_free (got);
      g_strfreev (uris);
    }
}

/* ---- the watcher ---- */

static const char *const OFFERED[] = { "x-special/gnome-copied-files", "text/uri-list", "UTF8_STRING" };

/* When set, the owner disposes this fix while it serves the copied-files list: the fix's answer then comes late. */
static GObject *dispose_while_serving;

/* xfdesktop's own offer, made by this test: CRLF line ends. */
static void
xfdesktop_get (GtkClipboard *clipboard, GtkSelectionData *selection, guint info, gpointer data)
{
  GdkAtom target = gtk_selection_data_get_target (selection);

  if (target == gdk_atom_intern ("x-special/gnome-copied-files", FALSE))
    {
      if (dispose_while_serving != NULL)
        {
          g_object_run_dispose (dispose_while_serving);
          dispose_while_serving = NULL;
        }
      const char *list = "cut\nfile:///tmp/a%20b.txt\r\nfile:///tmp/c.txt\r\n";

      gtk_selection_data_set (selection, target, 8, (const guchar *) list, strlen (list));
    }
  else if (target == gdk_atom_intern ("text/uri-list", FALSE))
    gtk_selection_data_set_uris (selection, (char *[]){ (char *) "file:///tmp/a%20b.txt", (char *) "file:///tmp/c.txt", NULL });
  else
    gtk_selection_data_set_text (selection, "xfdesktop text", -1);
}

static void
xfdesktop_clear (GtkClipboard *clipboard, gpointer data)
{
}

typedef struct
{
  GtkSelectionData *selection;
  gboolean done;
} Answer;

static void
got_contents (GtkClipboard *clipboard, GtkSelectionData *selection, gpointer data)
{
  Answer *answer = data;

  answer->selection = gtk_selection_data_copy (selection);
  answer->done = TRUE;
}

/* Asks for TARGET without waiting in the call itself, then runs the main loop until it is answered (30 s at most). */
static GtkSelectionData *
request (GtkClipboard *clipboard, const char *target)
{
  Answer answer = { NULL, FALSE };
  gint64 end = g_get_monotonic_time () + 30 * G_USEC_PER_SEC;

  gtk_clipboard_request_contents (clipboard, gdk_atom_intern (target, FALSE), got_contents, &answer);
  while (!answer.done && g_get_monotonic_time () < end)
    g_main_context_iteration (NULL, TRUE);
  return answer.selection;
}

static gboolean
stop_waiting (gpointer data)
{
  *(gboolean *) data = TRUE;
  return G_SOURCE_REMOVE;
}

static void
iterate_for (guint ms)
{
  gboolean over = FALSE;

  g_timeout_add (ms, stop_waiting, &over);
  while (!over)
    g_main_context_iteration (NULL, TRUE);
}

/* Polls until the clipboard serves the copied-files list without "\r" (the fix has taken it over), 30 s at most, so a
 * slow builder only makes the test slower. */
static void
wait_for_fix (GtkClipboard *clipboard)
{
  gint64 end = g_get_monotonic_time () + 30 * G_USEC_PER_SEC;

  while (g_get_monotonic_time () < end)
    {
      GtkSelectionData *selection = request (clipboard, OFFERED[0]);
      gboolean fixed = selection != NULL && gtk_selection_data_get_length (selection) > 0
                       && strchr ((const char *) gtk_selection_data_get_data (selection), '\r') == NULL;

      if (selection != NULL)
        gtk_selection_data_free (selection);
      if (fixed)
        return;
      iterate_for (20);
    }
}

/* This process plays both xfdesktop (it owns the clipboard with CRLF lists) and the pasting program (it asks the
 * clipboard through GtkClipboard). The fix, in the same process, sees the owner change through GTK's XFixes
 * notification, reads the list through a real selection conversion and takes the clipboard. What this proves: after the
 * fix ran, the clipboard serves the fixed list without "\r" (so the fix took the clipboard over from the test's own
 * offer), as a URI list, and as the files' paths text. That the fix reads from another process is not shown here; the
 * VM check of the plugin covers it. */
static void
test_watcher_refixes_clipboard (void)
{
  GtkClipboard *clipboard = gtk_clipboard_get (GDK_SELECTION_CLIPBOARD);
  GtkTargetEntry targets[] = {
    { (char *) "x-special/gnome-copied-files", 0, 0 }, { (char *) "text/uri-list", 0, 1 },
    { (char *) "UTF8_STRING", 0, 2 },
  };
  GObject *fix = cc_copied_files_fix_new ();
  GtkSelectionData *selection;
  const guchar *data;

  g_assert_true (gtk_clipboard_set_with_data (clipboard, targets, G_N_ELEMENTS (targets), xfdesktop_get,
                                              xfdesktop_clear, NULL));
  wait_for_fix (clipboard);

  selection = request (clipboard, OFFERED[0]);
  g_assert_nonnull (selection);
  data = gtk_selection_data_get_data (selection);
  g_assert_cmpint (gtk_selection_data_get_length (selection), ==, (int) strlen ("cut\nfile:///tmp/a%20b.txt\nfile:///tmp/c.txt"));
  g_assert_cmpstr ((const char *) data, ==, "cut\nfile:///tmp/a%20b.txt\nfile:///tmp/c.txt");
  g_assert_null (strchr ((const char *) data, '\r'));
  gtk_selection_data_free (selection);

  selection = request (clipboard, OFFERED[1]);
  g_assert_nonnull (selection);
  {
    char **uris = gtk_selection_data_get_uris (selection);

    g_assert_cmpuint (g_strv_length (uris), ==, 2);
    g_assert_cmpstr (uris[0], ==, "file:///tmp/a%20b.txt");
    g_strfreev (uris);
  }
  gtk_selection_data_free (selection);

  selection = request (clipboard, OFFERED[2]);
  g_assert_nonnull (selection);
  {
    guchar *text = gtk_selection_data_get_text (selection);

    g_assert_cmpstr ((const char *) text, ==, "/tmp/a b.txt\n/tmp/c.txt");
    g_free (text);
  }
  gtk_selection_data_free (selection);

  /* Plain text from another owner is left alone: the fix must not take the clipboard for it. */
  gtk_clipboard_set_text (clipboard, "just text", -1);
  /* Nothing to poll for when the fix does nothing: give it time to act wrongly, then look. */
  iterate_for (300);
  selection = request (clipboard, "UTF8_STRING");
  g_assert_nonnull (selection);
  {
    guchar *text = gtk_selection_data_get_text (selection);

    g_assert_cmpstr ((const char *) text, ==, "just text");
    g_free (text);
  }
  gtk_selection_data_free (selection);
  /* The fix did not take the clipboard: the copied-files target is gone with the old owner. */
  g_assert_false (gtk_clipboard_wait_is_target_available (clipboard, gdk_atom_intern (OFFERED[0], FALSE)));

  g_object_unref (fix);
  /* No handler stays connected: another owner change must not reach freed memory (ASan would report it). */
  gtk_clipboard_set_text (clipboard, "after dispose", -1);
  iterate_for (200);
  gtk_clipboard_clear (clipboard);
}

static void
remember_clear (GtkClipboard *clipboard, gpointer data)
{
  *(gboolean *) data = TRUE;
}

/* A clipboard answer that arrives after dispose must be dropped: no critical (warnings are fatal here) and the files
 * the user just copied stay on the clipboard (the fix must not take it, with a NULL widget, or let go of it). */
static void
test_watcher_dispose_with_pending_answer (void)
{
  GtkClipboard *clipboard = gtk_clipboard_get (GDK_SELECTION_CLIPBOARD);
  GtkTargetEntry targets[] = {
    { (char *) "x-special/gnome-copied-files", 0, 0 }, { (char *) "text/uri-list", 0, 1 },
    { (char *) "UTF8_STRING", 0, 2 },
  };
  GObject *fix = cc_copied_files_fix_new ();
  gboolean cleared = FALSE;
  GtkSelectionData *selection;

  dispose_while_serving = fix;
  g_assert_true (gtk_clipboard_set_with_data (clipboard, targets, G_N_ELEMENTS (targets), xfdesktop_get,
                                              remember_clear, &cleared));
  iterate_for (500);
  g_assert_null (dispose_while_serving); /* the fix did ask for the list, and was disposed while it was served */
  g_object_unref (fix);

  g_assert_false (cleared);
  selection = request (clipboard, OFFERED[0]);
  g_assert_nonnull (selection);
  g_assert_nonnull (strchr ((const char *) gtk_selection_data_get_data (selection), '\r'));
  gtk_selection_data_free (selection);
  gtk_clipboard_clear (clipboard);
}

int
main (int argc, char **argv)
{
  int status;

  g_setenv ("LC_ALL", "C", TRUE);
  g_setenv ("NO_AT_BRIDGE", "1", TRUE); /* no accessibility bus: its init leaks, and the test needs none */
  fixture = load_json ("copied_files.json");
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/copied-files/lists", test_lists);
  g_test_add_func ("/copied-files/null-and-empty", test_null_and_empty);
  g_test_add_func ("/copied-files/paths", test_paths);
  if (g_getenv ("DISPLAY") != NULL && gtk_init_check (&argc, &argv))
    {
      g_test_add_func ("/copied-files/watcher", test_watcher_refixes_clipboard);
      g_test_add_func ("/copied-files/dispose-pending", test_watcher_dispose_with_pending_answer);
    }
  else
    g_test_message ("no display: the watcher test is skipped");
  status = g_test_run ();
  g_object_unref (fixture);
  return status;
}
