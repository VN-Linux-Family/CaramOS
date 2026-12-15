/*
 * CaramOS Control Center for the Xfce panel: files copied on the Xfce Desktop paste in Files (Nemo), ticket H-1204.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-copied-files.h. xfdesktop 4.18.1 (Ubuntu 24.04) ends each URI of x-special/gnome-copied-files with "\r\n";
 * Nemo 6.6 splits at "\n" only, so each file keeps a "\r" and does not exist. Thunar and Nemo write "\n" alone, and
 * xfdesktop does since 4.20.1. When the owner offers a list with a "\r", this reads it once and offers the same files
 * itself, with plain line ends: Nemo then pastes them (a copy, or a move after Cut), and xfdesktop and Thunar still
 * paste them, as they read either form. Text pasted elsewhere gets the files' paths, as Thunar and Nemo give. Any
 * other content is left alone, and so is everything after the next copy.
 */

#include <gdk/gdkx.h>
#include <gio/gio.h>
#include <gtk/gtk.h>
#include <string.h>

#include "cc-copied-files.h"

#define COPIED_FILES "x-special/gnome-copied-files"
#define URI_LIST "text/uri-list"

/* What the offer serves; the index is the "info" of the target. */
static const char *const TARGETS[] = { COPIED_FILES, URI_LIST, "UTF8_STRING", "text/plain;charset=utf-8", "text/plain",
                                       "STRING", "TEXT", "COMPOUND_TEXT" };

/* LINE without the "\r" at either end, as a new string. */
static char *
strip_cr (const char *line)
{
  const char *end = line + strlen (line);

  while (*line == '\r')
    line++;
  while (end > line && end[-1] == '\r')
    end--;
  return g_strndup (line, end - line);
}

gboolean
cc_copied_files_fixed_list (const guchar *data, gsize len, char **action, char ***uris)
{
  char *text;
  char **lines;
  char *first;
  GPtrArray *found;

  if (data == NULL || len == 0 || memchr (data, '\0', len) != NULL || !g_utf8_validate ((const char *) data, len, NULL)
      || memchr (data, '\r', len) == NULL)
    return FALSE;
  text = g_strndup ((const char *) data, len);
  lines = g_strsplit (text, "\n", -1);
  g_free (text);
  first = strip_cr (lines[0]);
  found = g_ptr_array_new_with_free_func (g_free);
  for (guint i = 1; lines[i] != NULL; i++)
    {
      char *line = strip_cr (lines[i]);

      if (line[0] != '\0')
        g_ptr_array_add (found, line);
      else
        g_free (line);
    }
  g_strfreev (lines);
  if ((g_strcmp0 (first, "copy") != 0 && g_strcmp0 (first, "cut") != 0) || found->len == 0)
    {
      g_free (first);
      g_ptr_array_free (found, TRUE);
      return FALSE;
    }
  g_ptr_array_add (found, NULL);
  *action = first;
  *uris = (char **) g_ptr_array_free (found, FALSE);
  return TRUE;
}

GBytes *
cc_copied_files_bytes (const char *action, char **uris)
{
  GString *list = g_string_new (action);

  for (guint i = 0; uris != NULL && uris[i] != NULL; i++)
    g_string_append_printf (list, "\n%s", uris[i]);
  return g_string_free_to_bytes (list);
}

char *
cc_copied_files_paths (char **uris)
{
  GString *text = g_string_new (NULL);

  for (guint i = 0; uris != NULL && uris[i] != NULL; i++)
    {
      GFile *file = g_file_new_for_uri (uris[i]);
      char *name = g_file_get_parse_name (file);

      if (i > 0)
        g_string_append_c (text, '\n');
      g_string_append (text, name);
      g_free (name);
      g_object_unref (file);
    }
  return g_string_free (text, FALSE);
}

/* ---- the watcher ---- */

#define CC_TYPE_COPIED_FILES_FIX (cc_copied_files_fix_get_type ())
G_DECLARE_FINAL_TYPE (CcCopiedFilesFix, cc_copied_files_fix, CC, COPIED_FILES_FIX, GObject)

struct _CcCopiedFilesFix
{
  GObject parent;
  GtkClipboard *clipboard;
  GtkWidget *widget; /* the owner of our offer; never shown */
  gulong owner_change_id;
  char *action; /* the offer: NULL when we offer nothing */
  char **uris;
};

G_DEFINE_FINAL_TYPE (CcCopiedFilesFix, cc_copied_files_fix, G_TYPE_OBJECT)

static gboolean
owns_clipboard (CcCopiedFilesFix *self)
{
  GdkWindow *window = gtk_widget_get_window (self->widget);

  return window != NULL && gdk_selection_owner_get (GDK_SELECTION_CLIPBOARD) == window;
}

static void
forget_offer (CcCopiedFilesFix *self)
{
  g_clear_pointer (&self->action, g_free);
  g_clear_pointer (&self->uris, g_strfreev);
}

/* A real time for the selection, as GTK's own clipboard takes (CurrentTime confuses clipboard managers). */
static guint32
server_time (CcCopiedFilesFix *self)
{
  GdkWindow *window;

  gtk_widget_realize (self->widget);
  window = gtk_widget_get_window (self->widget);
  if (window != NULL && GDK_IS_X11_WINDOW (window))
    return gdk_x11_get_server_time (window);
  return GDK_CURRENT_TIME;
}

static void
on_copied_files (GtkClipboard *clipboard, GtkSelectionData *selection, gpointer user_data)
{
  CcCopiedFilesFix *self = user_data;
  char *action = NULL;
  char **uris = NULL;
  gint length = gtk_selection_data_get_length (selection);

  /* Disposed while the answer was on its way: take nothing (the user's copy must stay). */
  if (self->widget == NULL)
    {
      g_object_unref (self);
      return;
    }
  if (length > 0
      && cc_copied_files_fixed_list (gtk_selection_data_get_data (selection), length, &action, &uris))
    {
      forget_offer (self);
      self->action = action;
      self->uris = uris;
      if (gtk_selection_owner_set (self->widget, GDK_SELECTION_CLIPBOARD, server_time (self)))
        g_debug ("copied files: offered %u with plain line ends", g_strv_length (uris));
      else
        {
          g_warning ("copied files: could not take the clipboard");
          forget_offer (self);
        }
    }
  g_object_unref (self);
}

static void
on_targets (GtkClipboard *clipboard, GdkAtom *atoms, gint n_atoms, gpointer user_data)
{
  CcCopiedFilesFix *self = user_data;
  GdkAtom copied = gdk_atom_intern_static_string (COPIED_FILES);

  if (self->widget == NULL)
    {
      g_object_unref (self);
      return;
    }
  for (gint i = 0; i < n_atoms; i++)
    if (atoms[i] == copied)
      {
        /* The reference lives on until on_copied_files runs. */
        gtk_clipboard_request_contents (clipboard, copied, on_copied_files, g_object_ref (self));
        break;
      }
  g_object_unref (self);
}

static void
on_owner_change (GtkClipboard *clipboard, GdkEvent *event, gpointer user_data)
{
  CcCopiedFilesFix *self = user_data;

  /* Our own offer changes the owner too: do not read it again. */
  if (owns_clipboard (self))
    return;
  gtk_clipboard_request_targets (clipboard, on_targets, g_object_ref (self));
}

static void
on_selection_get (GtkWidget *widget, GtkSelectionData *selection, guint info, guint time, gpointer user_data)
{
  CcCopiedFilesFix *self = user_data;

  if (self->action == NULL || info >= G_N_ELEMENTS (TARGETS))
    return;
  if (info == 0)
    {
      GBytes *bytes = cc_copied_files_bytes (self->action, self->uris);
      gsize size;
      const guchar *data = g_bytes_get_data (bytes, &size);

      gtk_selection_data_set (selection, gtk_selection_data_get_target (selection), 8, data, size);
      g_bytes_unref (bytes);
    }
  else if (info == 1)
    gtk_selection_data_set_uris (selection, self->uris);
  else
    {
      char *text = cc_copied_files_paths (self->uris);

      gtk_selection_data_set_text (selection, text, -1);
      g_free (text);
    }
}

static gboolean
on_selection_clear (GtkWidget *widget, GdkEventSelection *event, gpointer user_data)
{
  /* Someone copied something else. */
  forget_offer (user_data);
  return FALSE;
}

static void
cc_copied_files_fix_dispose (GObject *object)
{
  CcCopiedFilesFix *self = CC_COPIED_FILES_FIX (object);

  if (self->owner_change_id != 0)
    {
      g_signal_handler_disconnect (self->clipboard, self->owner_change_id);
      self->owner_change_id = 0;
    }
  if (self->widget != NULL)
    {
      /* Destroying the window lets go of the clipboard if we own it. */
      g_signal_handlers_disconnect_by_data (self->widget, self);
      gtk_widget_destroy (self->widget);
      self->widget = NULL;
    }
  forget_offer (self);
  G_OBJECT_CLASS (cc_copied_files_fix_parent_class)->dispose (object);
}

static void
cc_copied_files_fix_class_init (CcCopiedFilesFixClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_copied_files_fix_dispose;
}

static void
cc_copied_files_fix_init (CcCopiedFilesFix *self)
{
  self->clipboard = gtk_clipboard_get (GDK_SELECTION_CLIPBOARD);
  self->widget = gtk_invisible_new ();
  for (guint i = 0; i < G_N_ELEMENTS (TARGETS); i++)
    gtk_selection_add_target (self->widget, GDK_SELECTION_CLIPBOARD, gdk_atom_intern (TARGETS[i], FALSE), i);
  g_signal_connect (self->widget, "selection-get", G_CALLBACK (on_selection_get), self);
  g_signal_connect (self->widget, "selection-clear-event", G_CALLBACK (on_selection_clear), self);
  self->owner_change_id = g_signal_connect (self->clipboard, "owner-change", G_CALLBACK (on_owner_change), self);
}

GObject *
cc_copied_files_fix_new (void)
{
  return g_object_new (CC_TYPE_COPIED_FILES_FIX, NULL);
}
