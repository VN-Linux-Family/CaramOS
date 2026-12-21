/*
 * CaramOS launcher for the Xfce panel: the Start button's turning star fruit (start-spin-1).
 *
 * CaramOS Looks' "Khế động" turns the Start button's star fruit when the pointer comes onto it, when it is pressed
 * and when the launcher opens (the Super key too), as its Cinnamon extension does (caramos-look@caramos, spin()):
 * a fifth of a turn in 300 ms, the icon 8 % bigger half way. Drawn turned (the image's "draw" signal), not with CSS:
 * GTK stops CSS animations where xfsettingsd turns animations off, and CaramOS Looks' "Chuyển động: Tự động" does
 * that on a machine drawing with its CPU, where Cinnamon still turns the star fruit (owner 20/12, a VM). Only
 * "Chuyển động: Tắt", picked by the person, stops it.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <json-glib/json-glib.h>
#include <math.h>

#include "ln-spin.h"

#define SPIN_ANGLE 72.0 /* the star fruit has five arms: a fifth of a turn ends as it began */
#define SPIN_GROW 0.08

struct _LnSpin
{
  GtkWidget *image;
  char *motion;
  gboolean enabled;
  guint tick_id;
  guint timeout_id; /* ends a turn whose frames never come */
  gint64 start; /* the frame clock's time of the first frame, 0 before it */
  double angle, scale;
  gulong draw_id;
};

void
ln_spin_at (double ms, double *angle, double *scale)
{
  double t = CLAMP (ms / LN_SPIN_MS, 0.0, 1.0), u;

  /* Clutter's EASE_OUT_CUBIC for the angle; EASE_OUT_QUAD up, then EASE_IN_QUAD down, for the size. */
  *angle = SPIN_ANGLE * (1.0 - pow (1.0 - t, 3));
  if (t <= 0.5)
    {
      u = t / 0.5;
      *scale = 1.0 + SPIN_GROW * (1.0 - (1.0 - u) * (1.0 - u));
    }
  else
    {
      u = (t - 0.5) / 0.5;
      *scale = 1.0 + SPIN_GROW - SPIN_GROW * u * u;
    }
}

gboolean
ln_spin_motion_off (const char *path)
{
  g_autoptr (JsonParser) parser = json_parser_new ();
  JsonNode *root;
  JsonObject *object;

  if (path == NULL || !json_parser_load_from_file (parser, path, NULL))
    return FALSE;
  root = json_parser_get_root (parser);
  if (root == NULL || !JSON_NODE_HOLDS_OBJECT (root))
    return FALSE;
  object = json_node_get_object (root);
  return json_object_has_member (object, "choice")
         && JSON_NODE_HOLDS_VALUE (json_object_get_member (object, "choice"))
         && g_strcmp0 (json_object_get_string_member (object, "choice"), "off") == 0;
}

/* The image's own drawing, turned and grown about its middle, in its place. Not a transform left on CR for the
 * image's handler: GTK runs each "draw" handler between cairo_save and cairo_restore, so it was gone before the
 * image drew (the star fruit never turned, owner 21/12). */
static gboolean
on_draw (GtkWidget *widget, cairo_t *cr, LnSpin *spin)
{
  double cx, cy;

  if (spin->angle == 0 && spin->scale == 1)
    return FALSE;
  cx = gtk_widget_get_allocated_width (widget) / 2.0;
  cy = gtk_widget_get_allocated_height (widget) / 2.0;
  cairo_save (cr);
  cairo_translate (cr, cx, cy);
  cairo_rotate (cr, spin->angle * G_PI / 180.0);
  cairo_scale (cr, spin->scale, spin->scale);
  cairo_translate (cr, -cx, -cy);
  GTK_WIDGET_GET_CLASS (widget)->draw (widget, cr);
  cairo_restore (cr);
  return TRUE;
}

static void
stop (LnSpin *spin)
{
  if (spin->tick_id != 0)
    gtk_widget_remove_tick_callback (spin->image, spin->tick_id);
  spin->tick_id = 0;
  spin->angle = 0;
  spin->scale = 1;
  gtk_widget_queue_draw (spin->image);
}

static gboolean
on_tick (GtkWidget *widget, GdkFrameClock *clock, gpointer data)
{
  LnSpin *spin = data;
  gint64 now = gdk_frame_clock_get_frame_time (clock);
  double ms;

  if (spin->start == 0)
    spin->start = now;
  ms = (now - spin->start) / 1000.0;
  if (ms >= LN_SPIN_MS)
    {
      spin->tick_id = 0; /* removed by returning G_SOURCE_REMOVE */
      spin->angle = 0;
      spin->scale = 1;
      gtk_widget_queue_draw (widget);
      return G_SOURCE_REMOVE;
    }
  ln_spin_at (ms, &spin->angle, &spin->scale);
  /* The grown icon goes past the image: draw the button around it again. */
  gtk_widget_queue_draw (gtk_widget_get_parent (widget) != NULL ? gtk_widget_get_parent (widget) : widget);
  return G_SOURCE_CONTINUE;
}

/* Without a frame clock (not shown yet) or when it never ticks, the turn still ends. */
static gboolean
ln_spin_timeout (gpointer data)
{
  LnSpin *spin = data;

  spin->timeout_id = 0;
  if (spin->tick_id != 0 && spin->start == 0)
    stop (spin);
  return G_SOURCE_REMOVE;
}

LnSpin *
ln_spin_new (GtkWidget *image, const char *motion)
{
  LnSpin *spin = g_new0 (LnSpin, 1);

  spin->image = g_object_ref (image);
  spin->motion = g_strdup (motion);
  spin->scale = 1;
  spin->draw_id = g_signal_connect (image, "draw", G_CALLBACK (on_draw), spin);
  return spin;
}

void
ln_spin_free (LnSpin *spin)
{
  if (spin == NULL)
    return;
  stop (spin);
  g_clear_handle_id (&spin->timeout_id, g_source_remove);
  g_signal_handler_disconnect (spin->image, spin->draw_id);
  g_free (spin->motion);
  g_object_unref (spin->image);
  g_free (spin);
}

void
ln_spin_hold (LnSpin *spin, double angle, double scale)
{
  spin->angle = angle;
  spin->scale = scale;
  gtk_widget_queue_draw (spin->image);
}

void
ln_spin_set_enabled (LnSpin *spin, gboolean enabled)
{
  spin->enabled = enabled;
  if (!enabled)
    stop (spin);
}

gboolean
ln_spin_start (LnSpin *spin)
{
  if (!spin->enabled || spin->tick_id != 0 || ln_spin_motion_off (spin->motion))
    return FALSE;
  spin->start = 0;
  spin->tick_id = gtk_widget_add_tick_callback (spin->image, on_tick, spin, NULL);
  g_clear_handle_id (&spin->timeout_id, g_source_remove);
  spin->timeout_id = g_timeout_add (LN_SPIN_MS * 3, ln_spin_timeout, spin);
  return TRUE;
}

gboolean
ln_spin_running (LnSpin *spin)
{
  return spin->tick_id != 0;
}
