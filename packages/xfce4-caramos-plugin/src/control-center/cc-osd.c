/*
 * CaramOS Control Center for the Xfce panel: the sound level OSD.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-osd.h. It was Cinnamon's square until ticket H-1216: the square took much room, showed no number, and the
 * theme's 32 px minimum for a level bar's block drew every level under about a third the same. The block has no
 * minimum now (style.css).
 */

#include "cc-osd.h"
#include "cc-text.h"
#include "cc-widgets.h"

struct _CcOsd
{
  GtkWindow parent_instance;

  GtkWidget *card;
  GtkWidget *image;
  GtkWidget *level;
  GtkWidget *percent;
  guint timeout_id;
};

G_DEFINE_FINAL_TYPE (CcOsd, cc_osd, GTK_TYPE_WINDOW)

/* An empty input shape: clicks go to what is under the bar. */
static void
on_realize (GtkWidget *widget, gpointer user_data)
{
  cairo_region_t *region = cairo_region_create ();

  gdk_window_input_shape_combine_region (gtk_widget_get_window (widget), region, 0, 0);
  cairo_region_destroy (region);
}

static gboolean
done (gpointer user_data)
{
  CcOsd *osd = user_data;

  osd->timeout_id = 0;
  gtk_widget_hide (GTK_WIDGET (osd));
  return G_SOURCE_REMOVE;
}

void
cc_osd_show_level (CcOsd *osd, const char *icon_name, double fraction, gboolean muted, gboolean dark)
{
  GdkDisplay *display = gdk_display_get_default ();
  GdkMonitor *monitor;
  GdkRectangle area = { 0, 0, 0, 0 };
  GtkRequisition natural;
  char *text;

  cc_icon_set (osd->image, CC_ICON (icon_name));
  gtk_level_bar_set_value (GTK_LEVEL_BAR (osd->level), muted ? 0.0 : CLAMP (fraction, 0.0, 1.0));
  /* Muted: the bar is empty, the number stays (greyed), the level the key brings back. */
  text = cc_percent_text (fraction);
  gtk_label_set_text (GTK_LABEL (osd->percent), text);
  g_free (text);
  cc_set_class (osd->percent, "muted", muted);
  cc_set_class (GTK_WIDGET (osd), "dark", dark);
  gtk_widget_show_all (osd->card);
  gtk_widget_get_preferred_size (GTK_WIDGET (osd), NULL, &natural);
  monitor = gdk_display_get_primary_monitor (display);
  if (monitor == NULL)
    monitor = gdk_display_get_monitor (display, 0);
  if (monitor != NULL)
    gdk_monitor_get_geometry (monitor, &area);
  gtk_window_move (GTK_WINDOW (osd), area.x + (area.width - natural.width) / 2,
                   area.y + area.height - CC_OSD_ABOVE_DOCK - natural.height);
  gtk_widget_show (GTK_WIDGET (osd));
  if (osd->timeout_id != 0)
    g_source_remove (osd->timeout_id);
  osd->timeout_id = g_timeout_add (CC_OSD_SHOW_MS, done, osd);
}

static void
cc_osd_dispose (GObject *object)
{
  CcOsd *osd = CC_OSD (object);

  if (osd->timeout_id != 0)
    {
      g_source_remove (osd->timeout_id);
      osd->timeout_id = 0;
    }
  G_OBJECT_CLASS (cc_osd_parent_class)->dispose (object);
}

static void
cc_osd_class_init (CcOsdClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_osd_dispose;
}

static void
cc_osd_init (CcOsd *osd)
{
  GtkWidget *widget = GTK_WIDGET (osd);
  GdkVisual *visual = gdk_screen_get_rgba_visual (gtk_widget_get_screen (widget));

  if (visual != NULL)
    gtk_widget_set_visual (widget, visual);
  gtk_widget_set_app_paintable (widget, TRUE);
  gtk_window_set_accept_focus (GTK_WINDOW (osd), FALSE);
  cc_styled (widget, "caramos-cc", NULL);
  osd->card = cc_styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 14), "caramos-cc-osd", NULL);
  osd->image = cc_icon_new (CC_ICON ("audio-volume-high-symbolic"), CC_OSD_ICON_SIZE, "caramos-cc-osd-icon");
  osd->level = cc_styled (gtk_level_bar_new_for_interval (0, 1), "caramos-cc-osd-level", NULL);
  gtk_level_bar_remove_offset_value (GTK_LEVEL_BAR (osd->level), GTK_LEVEL_BAR_OFFSET_LOW);
  gtk_level_bar_remove_offset_value (GTK_LEVEL_BAR (osd->level), GTK_LEVEL_BAR_OFFSET_HIGH);
  gtk_level_bar_remove_offset_value (GTK_LEVEL_BAR (osd->level), GTK_LEVEL_BAR_OFFSET_FULL);
  gtk_widget_set_valign (osd->level, GTK_ALIGN_CENTER);
  /* "100%" fits, so the bar does not move as the number changes. */
  osd->percent = cc_styled (gtk_label_new (NULL), "caramos-cc-osd-percent", NULL);
  gtk_label_set_xalign (GTK_LABEL (osd->percent), 1.0);
  gtk_label_set_width_chars (GTK_LABEL (osd->percent), 4);
  gtk_box_pack_start (GTK_BOX (osd->card), osd->image, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (osd->card), osd->level, TRUE, TRUE, 0);
  gtk_box_pack_start (GTK_BOX (osd->card), osd->percent, FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (osd), osd->card);
  g_signal_connect (osd, "realize", G_CALLBACK (on_realize), NULL);
}

CcOsd *
cc_osd_new (void)
{
  return g_object_new (CC_TYPE_OSD, "type", GTK_WINDOW_POPUP, NULL);
}
