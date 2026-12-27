/*
 * CaramOS launcher for the Xfce panel: bigger and smaller icons with Ctrl and the mouse wheel.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See ln-zoom.h.
 */

#include <errno.h>
#include <math.h>

#include <glib/gstdio.h>

#include "ln-zoom.h"

#define STEP 1.1
#define FARTHEST 20 /* steps either way: more than any size needs from its smallest to its biggest */
#define FRAME 16    /* ms: the steps that come within it are drawn as one */
#define REST 400    /* ms after the last step the file is written */

const LnZoomRange ln_zoom_grid = { 24, 128 };
const LnZoomRange ln_zoom_list = { 16, 64 };

struct _LnZoom
{
  int (*shown) (const LnZoomRange **range, gpointer data);
  void (*draw) (gpointer data);
  gpointer data;
  int level;
  double turned; /* a touchpad's small steps, added up: a notch is 1 */
  guint draw_id;
  guint save_id;
};

/* ---- sizes ---- */

int
ln_zoom_size (int usual, int level, const LnZoomRange *range)
{
  int size;

  if (usual <= 0 || level == 0)
    return usual;
  /* floor (x + 0.5): as JavaScript rounds. */
  size = (int) floor (usual * pow (STEP, level) + 0.5);
  return CLAMP (size, MIN (range->least, usual), MAX (range->most, usual));
}

int
ln_zoom_step (int usual, int level, int by, const LnZoomRange *range)
{
  int from = level;

  /* A level beyond what this menu shows (kept from another look) counts as its last one. */
  while (from > 0 && ln_zoom_size (usual, from - 1, range) == ln_zoom_size (usual, from, range))
    from--;
  while (from < 0 && ln_zoom_size (usual, from + 1, range) == ln_zoom_size (usual, from, range))
    from++;
  return ln_zoom_size (usual, from + by, range) == ln_zoom_size (usual, from, range) ? level : from + by;
}

int
ln_zoom_cells (int total, int n, int usual, int size, int room, int least)
{
  double beside = (double) total / n - usual;

  if (size == usual)
    return n;
  if (size > usual)
    return CLAMP ((int) floor (total / (size + MIN (beside, room))), 1, n);
  return MAX (n, (int) floor (total / MAX (least, size + beside)));
}

/* ---- the file ---- */

static char *
level_path (void)
{
  return g_build_filename (g_get_user_config_dir (), "caramos", "menu-icon-size", NULL);
}

gboolean
ln_zoom_read (LnZoom *z)
{
  g_autofree char *path = level_path ();
  g_autofree char *text = NULL;
  int before = z->level;
  gint64 level = 0;

  if (z->save_id != 0)
    return FALSE; /* closed and opened again before it was written */
  if (g_file_get_contents (path, &text, NULL, NULL))
    {
      const char *number = g_strstrip (text);

      if (!g_ascii_string_to_signed (number[0] == '+' ? number + 1 : number, 10, -999, 999, &level, NULL))
        level = 0;
    }
  z->level = CLAMP ((int) level, -FARTHEST, FARTHEST);
  return z->level != before;
}

static void
save (LnZoom *z)
{
  g_autofree char *path = level_path ();
  g_autofree char *folder = g_path_get_dirname (path);
  g_autofree char *text = g_strdup_printf ("%d\n", z->level);
  g_autoptr (GError) error = NULL;

  if (z->level == 0)
    {
      if (g_unlink (path) != 0 && errno != ENOENT)
        g_warning ("launcher: %s: %s", path, g_strerror (errno));
      return;
    }
  g_mkdir_with_parents (folder, 0755);
  if (!g_file_set_contents (path, text, -1, &error))
    g_warning ("launcher: %s", error->message);
}

/* ---- the steps ---- */

static gboolean
draw_now (gpointer data)
{
  LnZoom *z = data;

  z->draw_id = 0;
  z->draw (z->data);
  return G_SOURCE_REMOVE;
}

static gboolean
save_now (gpointer data)
{
  LnZoom *z = data;

  z->save_id = 0;
  save (z);
  return G_SOURCE_REMOVE;
}

static void
step (LnZoom *z, int by)
{
  const LnZoomRange *range = &ln_zoom_grid;
  int usual = z->shown (&range, z->data), level;

  if (usual <= 0)
    return;
  level = by == 0 ? 0 : ln_zoom_step (usual, z->level, by, range);
  if (level == z->level)
    return;
  z->level = level;
  if (z->draw_id == 0)
    z->draw_id = g_timeout_add (FRAME, draw_now, z);
  g_clear_handle_id (&z->save_id, g_source_remove);
  z->save_id = g_timeout_add (REST, save_now, z);
}

gboolean
ln_zoom_scroll (LnZoom *z, const GdkEventScroll *event)
{
  if ((event->state & GDK_CONTROL_MASK) == 0)
    return FALSE;
  if (event->direction == GDK_SCROLL_UP)
    step (z, 1);
  else if (event->direction == GDK_SCROLL_DOWN)
    step (z, -1);
  else if (event->direction == GDK_SCROLL_SMOOTH)
    {
      int notches;

      z->turned -= event->delta_y;
      notches = (int) trunc (z->turned);
      z->turned -= notches;
      for (int i = 0; i < ABS (notches); i++)
        step (z, notches > 0 ? 1 : -1);
    }
  return TRUE;
}

gboolean
ln_zoom_key (LnZoom *z, const GdkEventKey *event)
{
  if ((event->state & GDK_CONTROL_MASK) == 0)
    return FALSE;
  switch (event->keyval)
    {
    case GDK_KEY_plus:
    case GDK_KEY_equal:
    case GDK_KEY_KP_Add:
      step (z, 1);
      return TRUE;
    case GDK_KEY_minus:
    case GDK_KEY_KP_Subtract:
      step (z, -1);
      return TRUE;
    case GDK_KEY_0:
    case GDK_KEY_KP_0:
      step (z, 0);
      return TRUE;
    default:
      return FALSE;
    }
}

static gboolean
on_scroll (GtkWidget *widget, GdkEventScroll *event, gpointer data)
{
  return ln_zoom_scroll (data, event);
}

void
ln_zoom_watch (LnZoom *z, GtkWidget *widget)
{
  gtk_widget_add_events (widget, GDK_SCROLL_MASK);
  g_signal_connect (widget, "scroll-event", G_CALLBACK (on_scroll), z);
}

void
ln_zoom_rest (LnZoom *z)
{
  z->turned = 0;
  if (z->draw_id != 0)
    {
      g_source_remove (z->draw_id);
      draw_now (z);
    }
  if (z->save_id != 0)
    {
      g_source_remove (z->save_id);
      save_now (z);
    }
}

int
ln_zoom_level (const LnZoom *z)
{
  return z->level;
}

LnZoom *
ln_zoom_new (int (*shown) (const LnZoomRange **range, gpointer data), void (*draw) (gpointer data), gpointer data)
{
  LnZoom *z = g_new0 (LnZoom, 1);

  z->shown = shown;
  z->draw = draw;
  z->data = data;
  ln_zoom_read (z);
  return z;
}

void
ln_zoom_free (LnZoom *z)
{
  if (z == NULL)
    return;
  g_clear_handle_id (&z->draw_id, g_source_remove);
  if (z->save_id != 0)
    {
      g_source_remove (z->save_id);
      save (z);
    }
  g_free (z);
}
