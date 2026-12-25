/*
 * CaramOS Control Center for the Xfce panel: the popup's building blocks.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-widgets.h.
 */

#include <math.h>
#include <stdarg.h>

#include "cc-i18n.h"
#include "cc-text.h"
#include "cc-tooltips.h"
#include "cc-widgets.h"

/* ---- small helpers ---- */

void
cc_icon_set (GtkWidget *image, const char *const *names)
{
  GtkIconTheme *theme = gtk_icon_theme_get_default ();
  const char *chosen = names[0];

  for (guint i = 0; names[i] != NULL; i++)
    if (gtk_icon_theme_has_icon (theme, names[i]))
      {
        chosen = names[i];
        break;
      }
  /* The same icon again: nothing (GTK would clear the image, then lay it out and draw it again). */
  if (gtk_image_get_storage_type (GTK_IMAGE (image)) == GTK_IMAGE_ICON_NAME)
    {
      const char *shown = NULL;

      gtk_image_get_icon_name (GTK_IMAGE (image), &shown, NULL);
      if (g_strcmp0 (shown, chosen) == 0)
        return;
    }
  gtk_image_set_from_icon_name (GTK_IMAGE (image), chosen, GTK_ICON_SIZE_MENU);
}

void
cc_label_set_text (GtkWidget *label, const char *text)
{
  if (g_strcmp0 (gtk_label_get_label (GTK_LABEL (label)), text != NULL ? text : "") != 0
      || gtk_label_get_use_markup (GTK_LABEL (label)))
    gtk_label_set_text (GTK_LABEL (label), text);
}

void
cc_label_set_markup (GtkWidget *label, const char *markup)
{
  if (g_strcmp0 (gtk_label_get_label (GTK_LABEL (label)), markup != NULL ? markup : "") != 0
      || !gtk_label_get_use_markup (GTK_LABEL (label)))
    gtk_label_set_markup (GTK_LABEL (label), markup);
}

GtkWidget *
cc_icon_new (const char *const *names, int pixel_size, const char *css_class)
{
  GtkWidget *image = gtk_image_new ();

  cc_icon_set (image, names);
  gtk_image_set_pixel_size (GTK_IMAGE (image), pixel_size);
  cc_set_class (image, css_class, TRUE);
  return image;
}

GtkWidget *
cc_label_new (const char *text, const char *css_class, gboolean ellipsize)
{
  GtkWidget *label = gtk_label_new (text);

  gtk_label_set_xalign (GTK_LABEL (label), 0);
  cc_set_class (label, css_class, TRUE);
  if (ellipsize)
    {
      gtk_label_set_ellipsize (GTK_LABEL (label), PANGO_ELLIPSIZE_END);
      gtk_label_set_max_width_chars (GTK_LABEL (label), 1);
    }
  return label;
}

GtkWidget *
cc_styled (GtkWidget *widget, ...)
{
  va_list args;
  const char *css_class;

  va_start (args, widget);
  while ((css_class = va_arg (args, const char *)) != NULL)
    cc_set_class (widget, css_class, TRUE);
  va_end (args);
  return widget;
}

void
cc_set_class (GtkWidget *widget, const char *css_class, gboolean on)
{
  GtkStyleContext *context = gtk_widget_get_style_context (widget);

  if (on)
    gtk_style_context_add_class (context, css_class);
  else
    gtk_style_context_remove_class (context, css_class);
}

static void
set_accessible_name (GtkWidget *widget, const char *name)
{
  AtkObject *accessible = gtk_widget_get_accessible (widget);

  if (accessible != NULL)
    atk_object_set_name (accessible, name);
}

/* ---- round button and battery pill ---- */

GtkWidget *
cc_round_button (const char *icon_name, const char *tooltip, GCallback on_click, gpointer data)
{
  GtkWidget *button = cc_styled (gtk_button_new (), "caramos-cc-round-button", NULL);

  gtk_container_add (GTK_CONTAINER (button), cc_icon_new (CC_ICON (icon_name), 15, "caramos-cc-round-icon"));
  gtk_widget_set_tooltip_text (button, tooltip);
  set_accessible_name (button, tooltip);
  if (on_click != NULL)
    g_signal_connect (button, "clicked", on_click, data);
  return button;
}

void
cc_round_button_set_icon_size (GtkWidget *button, int pixel_size)
{
  gtk_image_set_pixel_size (GTK_IMAGE (gtk_bin_get_child (GTK_BIN (button))), pixel_size);
}

GtkWidget *
cc_pill_new (GCallback on_click, gpointer data)
{
  GtkWidget *pill = cc_styled (gtk_button_new (), "caramos-cc-battery-pill", NULL);
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 6);
  GtkWidget *image = cc_icon_new (CC_ICON ("battery-full-symbolic"), 14, "caramos-cc-pill-icon");
  GtkWidget *text = cc_label_new ("--%", "caramos-cc-pill-label", FALSE);

  gtk_box_pack_start (GTK_BOX (box), image, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), text, FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (pill), box);
  g_object_set_data (G_OBJECT (pill), "cc-image", image);
  g_object_set_data (G_OBJECT (pill), "cc-text", text);
  if (on_click != NULL)
    g_signal_connect (pill, "clicked", on_click, data);
  return pill;
}

void
cc_pill_set (GtkWidget *pill, const char *icon, const char *text)
{
  if (icon != NULL)
    cc_icon_set (g_object_get_data (G_OBJECT (pill), "cc-image"), CC_ICON (icon));
  if (text != NULL)
    gtk_label_set_text (g_object_get_data (G_OBJECT (pill), "cc-text"), text);
}

/* ---- slider row ---- */

typedef struct
{
  void (*on_change) (double value, gpointer data);
  gpointer data;
  GtkWidget *scale;
  GtkWidget *icon_button;
  GtkWidget *image;
  GtkWidget *value_label;
  GtkWidget *details_button;
  GtkWidget *end_icon; /* the Tahoe layout's icon after the slider (cc_slider_row_set_tahoe) */
  gulong handler;
  guint drag_over_id;
  gboolean dragging;
} SliderRow;

static void
slider_row_free (gpointer pointer)
{
  SliderRow *row = pointer;

  if (row->drag_over_id != 0)
    g_source_remove (row->drag_over_id);
  g_free (row);
}

static SliderRow *
slider_row (GtkWidget *widget)
{
  return g_object_get_data (G_OBJECT (widget), "cc-slider-row");
}

static void
show_value (SliderRow *row, double value)
{
  char *text = cc_percent_text (value);

  gtk_label_set_text (GTK_LABEL (row->value_label), text);
  g_free (text);
}

static gboolean
slider_press (GtkWidget *scale, GdkEvent *event, gpointer user_data)
{
  ((SliderRow *) user_data)->dragging = TRUE;
  return FALSE;
}

static gboolean
slider_drag_over (gpointer user_data)
{
  SliderRow *row = user_data;

  row->dragging = FALSE;
  row->drag_over_id = 0;
  return G_SOURCE_REMOVE;
}

/* The slider reports its value a moment after the button goes up: until then outside values would make it jump. */
static gboolean
slider_release (GtkWidget *scale, GdkEvent *event, gpointer user_data)
{
  SliderRow *row = user_data;

  if (row->drag_over_id != 0)
    g_source_remove (row->drag_over_id);
  row->drag_over_id = g_timeout_add (250, slider_drag_over, row);
  return FALSE;
}

static void
slider_changed (GtkRange *scale, gpointer user_data)
{
  SliderRow *row = user_data;
  double value = gtk_range_get_value (scale);

  show_value (row, value);
  if (row->on_change != NULL)
    row->on_change (value, row->data);
}

GtkWidget *
cc_slider_row_new (const char *icon, const char *name, void (*on_change) (double value, gpointer data), gpointer data,
                   GCallback on_more)
{
  GtkWidget *box = cc_styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 6), "caramos-cc-slider-row", NULL);
  SliderRow *row = g_new0 (SliderRow, 1);
  char *text;

  row->on_change = on_change;
  row->data = data;
  g_object_set_data_full (G_OBJECT (box), "cc-slider-row", row, slider_row_free);

  row->icon_button = cc_styled (gtk_button_new (), "caramos-cc-slider-icon-button", NULL);
  gtk_widget_set_valign (row->icon_button, GTK_ALIGN_CENTER);
  row->image = cc_icon_new (CC_ICON (icon), 16, "caramos-cc-slider-icon");
  gtk_container_add (GTK_CONTAINER (row->icon_button), row->image);
  text = g_strdup_printf (_("Mute or unmute %s"), name);
  gtk_widget_set_tooltip_text (row->icon_button, text);
  g_free (text);
  gtk_widget_set_sensitive (row->icon_button, FALSE); /* until cc_slider_row_set_icon_handler */
  gtk_box_pack_start (GTK_BOX (box), row->icon_button, FALSE, FALSE, 0);

  row->scale = gtk_scale_new_with_range (GTK_ORIENTATION_HORIZONTAL, 0, 1, 0.01);
  gtk_scale_set_draw_value (GTK_SCALE (row->scale), FALSE);
  gtk_widget_set_hexpand (row->scale, TRUE);
  set_accessible_name (row->scale, name);
  row->handler = g_signal_connect (row->scale, "value-changed", G_CALLBACK (slider_changed), row);
  g_signal_connect (row->scale, "button-press-event", G_CALLBACK (slider_press), row);
  g_signal_connect (row->scale, "button-release-event", G_CALLBACK (slider_release), row);
  gtk_box_pack_start (GTK_BOX (box), row->scale, TRUE, TRUE, 0);

  /* As wide as "100%" and right-aligned, so the track does not move as the value changes. */
  row->value_label = cc_styled (gtk_label_new (NULL), "caramos-cc-slider-value", NULL);
  gtk_label_set_width_chars (GTK_LABEL (row->value_label), 4);
  gtk_label_set_xalign (GTK_LABEL (row->value_label), 1.0);
  gtk_widget_set_valign (row->value_label, GTK_ALIGN_CENTER);
  show_value (row, 0);
  /* Shown here and by cc_slider_row_set_tahoe only: a show_all of the card leaves it as it is. */
  gtk_widget_show (row->value_label);
  gtk_widget_set_no_show_all (row->value_label, TRUE);
  gtk_box_pack_start (GTK_BOX (box), row->value_label, FALSE, FALSE, 0);

  /* The Tahoe layout's: the icon again after the track, no number (cc_slider_row_set_tahoe). */
  row->end_icon = cc_icon_new (CC_ICON (icon), 16, "caramos-cc-slider-end-icon");
  gtk_widget_set_valign (row->end_icon, GTK_ALIGN_CENTER);
  gtk_widget_set_no_show_all (row->end_icon, TRUE);
  gtk_box_pack_start (GTK_BOX (box), row->end_icon, FALSE, FALSE, 0);

  if (on_more != NULL)
    {
      row->details_button = cc_styled (gtk_button_new (), "caramos-cc-audio-disclosure", NULL);
      gtk_widget_set_valign (row->details_button, GTK_ALIGN_CENTER);
      gtk_container_add (GTK_CONTAINER (row->details_button),
                         cc_icon_new (CC_ICON ("pan-end-symbolic"), 14, "caramos-cc-arrow-icon"));
      text = g_strdup_printf (_("Open details for %s"), name);
      gtk_widget_set_tooltip_text (row->details_button, text);
      g_free (text);
      g_signal_connect (row->details_button, "clicked", on_more, data);
      gtk_box_pack_start (GTK_BOX (box), row->details_button, FALSE, FALSE, 0);
    }
  return box;
}

void
cc_slider_row_set_icon_handler (GtkWidget *widget, GCallback on_icon, gpointer data)
{
  SliderRow *row = slider_row (widget);

  g_signal_connect (row->icon_button, "clicked", on_icon, data);
  gtk_widget_set_sensitive (row->icon_button, TRUE);
}

void
cc_slider_row_set_value (GtkWidget *widget, double value)
{
  SliderRow *row = slider_row (widget);

  if (row->dragging)
    return;
  g_signal_handler_block (row->scale, row->handler);
  gtk_range_set_value (GTK_RANGE (row->scale), CLAMP (value, 0.0, 1.0));
  g_signal_handler_unblock (row->scale, row->handler);
  show_value (row, gtk_range_get_value (GTK_RANGE (row->scale)));
}

void
cc_slider_row_set_icon_name (GtkWidget *widget, const char *icon)
{
  SliderRow *row = slider_row (widget);

  cc_icon_set (row->image, CC_ICON (icon));
  /* The Tahoe layout's icon after the track is the same one: muted, louder, quieter as it is. */
  cc_icon_set (row->end_icon, CC_ICON (icon));
}

void
cc_slider_row_set_enabled (GtkWidget *widget, gboolean enabled)
{
  SliderRow *row = slider_row (widget);

  gtk_widget_set_sensitive (row->scale, enabled);
  gtk_widget_set_sensitive (row->icon_button, enabled);
  if (row->details_button != NULL)
    gtk_widget_set_sensitive (row->details_button, enabled);
  cc_set_class (widget, "caramos-cc-disabled", !enabled);
}

GtkWidget *
cc_slider_row_scale (GtkWidget *widget)
{
  return slider_row (widget)->scale;
}

void
cc_slider_row_set_tahoe (GtkWidget *widget, gboolean tahoe)
{
  SliderRow *row = slider_row (widget);

  gtk_widget_set_visible (row->value_label, !tahoe);
  gtk_widget_set_visible (row->end_icon, tahoe);
  gtk_box_set_spacing (GTK_BOX (widget), tahoe ? 8 : 6); /* Cinnamon's tahoe.css */
}

gboolean
cc_slider_row_get_tahoe (GtkWidget *widget)
{
  return gtk_widget_get_visible (slider_row (widget)->end_icon);
}

/* ---- tile ---- */

typedef struct
{
  char *title;
  GtkWidget *main;
  GtkWidget *arrow; /* NULL for a simple tile */
  GtkWidget *image;
  GtkWidget *subtitle;
  GtkWidget *target;
  GtkWidget *box;     /* the tile */
  GtkWidget *content; /* in the main button: the icon's slot, then the words */
  GtkWidget *slot;
  GtkWidget *toggle; /* the Tahoe layout's round badge (cc_tile_set_badge), NULL until then */
  GCallback on_click, on_more;
  gpointer data;
  gboolean badge;
} Tile;

static void
tile_free (gpointer pointer)
{
  Tile *tile = pointer;

  g_free (tile->title);
  g_free (tile);
}

static Tile *
tile_of (GtkWidget *widget)
{
  return g_object_get_data (G_OBJECT (widget), "cc-tile");
}

static void
tile_update_accessible (Tile *tile)
{
  char *name = g_strdup_printf (_("%s: %s"), tile->title, gtk_label_get_text (GTK_LABEL (tile->subtitle)));

  set_accessible_name (tile->main, name);
  g_free (name);
}

typedef void (*ClickFunc) (GtkWidget *widget, gpointer data);

/* The main button: on, or off; in the Tahoe layout the badge does that and the button opens the details. */
static void
tile_main_clicked (GtkWidget *widget, gpointer user_data)
{
  Tile *tile = user_data;
  GCallback action = tile->badge && tile->on_more != NULL ? tile->on_more : tile->on_click;

  if (action != NULL)
    ((ClickFunc) action) (widget, tile->data);
}

static void
tile_toggle_clicked (GtkWidget *widget, gpointer user_data)
{
  Tile *tile = user_data;

  if (tile->on_click != NULL)
    ((ClickFunc) tile->on_click) (widget, tile->data);
}

GtkWidget *
cc_tile_new (const char *const *icon_names, const char *title, const char *subtitle, GCallback on_click,
             GCallback on_more, gpointer data)
{
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);
  Tile *tile = g_new0 (Tile, 1);
  GtkWidget *content = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);
  GtkWidget *slot = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);
  GtkWidget *labels = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  GtkWidget *title_label;

  tile->title = g_strdup (title);
  tile->box = box;
  tile->content = content;
  tile->slot = slot;
  tile->on_click = on_click;
  tile->on_more = on_more;
  tile->data = data;
  g_object_set_data_full (G_OBJECT (box), "cc-tile", tile, tile_free);
  tile->main = gtk_button_new ();
  gtk_widget_set_size_request (slot, 22, 22);
  tile->image = cc_icon_new (icon_names, 16, "caramos-cc-tile-icon");
  /* In the middle of the slot: "Kính kiểu macOS" makes it a 34 px badge (owner 21/12: the icon was at its left). */
  gtk_box_set_center_widget (GTK_BOX (slot), tile->image);
  gtk_box_pack_start (GTK_BOX (content), slot, FALSE, FALSE, 0);
  gtk_box_set_spacing (GTK_BOX (content), 6);
  /* The icon and the two lines in the middle of the tile together, the icon in the middle of the lines' height, as the
   * Cinnamon applet lays them out: the icon was 1 px lower in the middle of the whole tile. */
  gtk_widget_set_valign (content, GTK_ALIGN_CENTER);
  gtk_widget_set_valign (labels, GTK_ALIGN_CENTER);
  title_label = cc_label_new (title, "caramos-cc-tile-title", TRUE);
  tile->subtitle = cc_label_new (subtitle, "caramos-cc-tile-subtitle", TRUE);
  gtk_box_pack_start (GTK_BOX (labels), title_label, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (labels), tile->subtitle, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (content), labels, TRUE, TRUE, 0);
  gtk_container_add (GTK_CONTAINER (tile->main), content);
  cc_styled (slot, "caramos-cc-tile-icon-slot", NULL);
  g_signal_connect (tile->main, "clicked", G_CALLBACK (tile_main_clicked), tile);
  if (on_more != NULL)
    {
      char *tooltip = g_strdup_printf (_("Open details for %s"), title);

      cc_styled (box, "caramos-cc-split-tile", NULL);
      cc_styled (tile->main, "caramos-cc-split-main", NULL);
      gtk_box_pack_start (GTK_BOX (box), tile->main, TRUE, TRUE, 0);
      tile->arrow = cc_styled (gtk_button_new (), "caramos-cc-split-arrow", NULL);
      gtk_container_add (GTK_CONTAINER (tile->arrow),
                         cc_icon_new (CC_ICON ("pan-end-symbolic"), 14, "caramos-cc-arrow-icon"));
      gtk_widget_set_tooltip_text (tile->arrow, tooltip);
      g_free (tooltip);
      g_signal_connect (tile->arrow, "clicked", on_more, data);
      gtk_box_pack_start (GTK_BOX (box), tile->arrow, FALSE, FALSE, 0);
      tile->target = box;
    }
  else
    {
      cc_styled (tile->main, "caramos-cc-simple-tile", NULL);
      gtk_box_pack_start (GTK_BOX (box), tile->main, TRUE, TRUE, 0);
      tile->target = tile->main;
    }
  gtk_widget_set_size_request (box, CC_TILE_WIDTH, CC_TILE_HEIGHT);
  gtk_widget_set_hexpand (box, TRUE);
  tile_update_accessible (tile);
  return box;
}

void
cc_tile_set_subtitle (GtkWidget *widget, const char *text)
{
  Tile *tile = tile_of (widget);

  if (g_strcmp0 (gtk_label_get_text (GTK_LABEL (tile->subtitle)), text) != 0)
    {
      gtk_label_set_text (GTK_LABEL (tile->subtitle), text);
      tile_update_accessible (tile);
    }
}

void
cc_tile_set_active (GtkWidget *widget, gboolean active)
{
  Tile *tile = tile_of (widget);

  cc_set_class (tile->target, "caramos-cc-tile-active", active);
  /* The tile itself says it too, for the Tahoe layout's badge beside a simple tile's button. */
  cc_set_class (tile->box, "caramos-cc-tile-on", active);
}

/* The Tahoe layout (CaramOS Looks' "Kính kiểu macOS", as its Cinnamon applet does): the icon is a round badge that
 * switches the tile on and off, the words open its details (the tile's click when it has none), no arrow. */
void
cc_tile_set_badge (GtkWidget *widget, gboolean badge)
{
  Tile *tile = tile_of (widget);

  if (tile->badge == badge)
    return;
  tile->badge = badge;
  if (badge && tile->toggle == NULL)
    {
      char *tooltip = g_strdup_printf (P_("Turn %s on or off"), tile->title);

      tile->toggle = g_object_ref_sink (cc_styled (gtk_button_new (), "caramos-cc-tile-toggle", NULL));
      gtk_widget_set_valign (tile->toggle, GTK_ALIGN_CENTER);
      gtk_widget_set_tooltip_text (tile->toggle, tooltip);
      g_free (tooltip);
      g_signal_connect (tile->toggle, "clicked", G_CALLBACK (tile_toggle_clicked), tile);
      g_object_set_data_full (G_OBJECT (widget), "cc-tile-toggle", tile->toggle, g_object_unref);
      /* A tile already switched off (cc_tile_set_enabled) stays off: the badge switches it too. */
      gtk_widget_set_sensitive (tile->toggle, gtk_widget_get_sensitive (tile->main));
    }
  g_object_ref (tile->slot);
  gtk_container_remove (GTK_CONTAINER (gtk_widget_get_parent (tile->slot)), tile->slot);
  if (badge)
    {
      gtk_container_add (GTK_CONTAINER (tile->toggle), tile->slot);
      gtk_box_pack_start (GTK_BOX (tile->box), tile->toggle, FALSE, FALSE, 0);
      gtk_box_reorder_child (GTK_BOX (tile->box), tile->toggle, 0);
      gtk_widget_show_all (tile->toggle);
    }
  else
    {
      gtk_box_pack_start (GTK_BOX (tile->content), tile->slot, FALSE, FALSE, 0);
      gtk_box_reorder_child (GTK_BOX (tile->content), tile->slot, 0);
      gtk_container_remove (GTK_CONTAINER (tile->box), tile->toggle);
    }
  g_object_unref (tile->slot);
  if (tile->arrow != NULL)
    gtk_widget_set_visible (tile->arrow, !badge);
  cc_set_class (tile->box, "caramos-cc-tile-badge", badge);
}

GtkWidget *
cc_tile_toggle (GtkWidget *widget)
{
  return tile_of (widget)->badge ? tile_of (widget)->toggle : NULL;
}

void
cc_tile_set_loading (GtkWidget *widget, gboolean loading)
{
  cc_set_class (tile_of (widget)->target, "caramos-cc-loading", loading);
}

void
cc_tile_set_enabled (GtkWidget *widget, gboolean enabled)
{
  Tile *tile = tile_of (widget);

  gtk_widget_set_sensitive (tile->main, enabled);
  if (tile->toggle != NULL)
    gtk_widget_set_sensitive (tile->toggle, enabled);
  if (tile->arrow != NULL)
    gtk_widget_set_sensitive (tile->arrow, enabled);
  cc_set_class (tile->target, "caramos-cc-disabled", !enabled);
}

void
cc_tile_set_icon_size (GtkWidget *widget, int pixel_size)
{
  gtk_image_set_pixel_size (GTK_IMAGE (tile_of (widget)->image), pixel_size);
}

void
cc_tile_set_icon_names (GtkWidget *widget, const char *const *names)
{
  cc_icon_set (tile_of (widget)->image, names);
}

GtkWidget *
cc_tile_target (GtkWidget *widget)
{
  return tile_of (widget)->target;
}

/* ---- list rows ---- */

GtkWidget *
cc_list_row (const char *lead, const char *text, const char *trail, GCallback on_click, gpointer data)
{
  GtkWidget *button = cc_styled (gtk_button_new (), "caramos-cc-list-row", NULL);
  GtkWidget *box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);

  if (lead != NULL && lead[0] != '\0')
    {
      GtkWidget *image = cc_icon_new (CC_ICON (lead), 15, "caramos-cc-row-lead-icon");

      gtk_widget_set_size_request (image, 22, -1);
      gtk_widget_set_margin_end (image, 6);
      gtk_widget_set_halign (image, GTK_ALIGN_START);
      gtk_box_pack_start (GTK_BOX (box), image, FALSE, FALSE, 0);
    }
  gtk_box_pack_start (GTK_BOX (box), cc_label_new (text, "caramos-cc-list-label", TRUE), TRUE, TRUE, 0);
  if (trail != NULL && trail[0] != '\0')
    gtk_box_pack_end (GTK_BOX (box), cc_icon_new (CC_ICON (trail), 12, "caramos-cc-row-trail-icon"), FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (button), box);
  set_accessible_name (button, text);
  if (on_click != NULL)
    g_signal_connect (button, "clicked", on_click, data);
  return button;
}

typedef struct
{
  void (*on_pick) (int step, gpointer data);
  gpointer data;
  int step;
} StepPick;

static void
step_clicked (GtkWidget *button, gpointer user_data)
{
  StepPick *pick = user_data;

  pick->on_pick (pick->step, pick->data);
}

GtkWidget *
cc_step_chooser (const char *text, const int *steps, guint n_steps, int current,
                 void (*on_pick) (int step, gpointer data), gpointer data)
{
  GtkWidget *row = cc_styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 6), "caramos-cc-step-row", NULL);

  gtk_box_pack_start (GTK_BOX (row), cc_label_new (text, "caramos-cc-list-label", TRUE), TRUE, TRUE, 0);
  for (guint i = 0; i < n_steps; i++)
    {
      char *label = g_strdup_printf ("%d%%", steps[i]);
      GtkWidget *button = cc_styled (gtk_button_new_with_label (label), "caramos-cc-step", NULL);
      StepPick *pick = g_new0 (StepPick, 1);
      char *name = g_strdup_printf ("%s: %d%%", text, steps[i]);

      if (steps[i] == current)
        cc_styled (button, "selected", NULL);
      set_accessible_name (button, name);
      pick->on_pick = on_pick;
      pick->data = data;
      pick->step = steps[i];
      g_signal_connect_data (button, "clicked", G_CALLBACK (step_clicked), pick, (GClosureNotify) (void (*) (void)) g_free, 0);
      gtk_box_pack_start (GTK_BOX (row), button, FALSE, FALSE, 0);
      g_free (label);
      g_free (name);
    }
  return row;
}

GtkWidget *
cc_empty_text (const char *text)
{
  GtkWidget *label = cc_label_new (text, "caramos-cc-expand-empty", FALSE);

  gtk_label_set_line_wrap (GTK_LABEL (label), TRUE);
  gtk_label_set_max_width_chars (GTK_LABEL (label), 34);
  return label;
}

GtkWidget *
cc_separator (void)
{
  return cc_styled (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0), "caramos-cc-expand-separator", NULL);
}

/* ---- inline card ---- */

typedef struct
{
  GtkWidget *head_icon;
  GtkWidget *head_title;
  GtkWidget *close_button;
  GtkWidget *body;
  GtkWidget *scroll; /* around body: as high as body, or less (cc_inline_card_set_room) */
} InlineCard;

static InlineCard *
inline_card (GtkWidget *widget)
{
  return g_object_get_data (G_OBJECT (widget), "cc-inline-card");
}

GtkWidget *
cc_inline_card_new (GCallback on_close, gpointer data)
{
  GtkWidget *box = cc_styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 6), "caramos-cc-inline-card", NULL);
  InlineCard *card = g_new0 (InlineCard, 1);
  GtkWidget *head = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 8);

  g_object_set_data_full (G_OBJECT (box), "cc-inline-card", card, g_free);
  card->head_icon = cc_icon_new (CC_ICON ("emblem-system-symbolic"), 16, "caramos-cc-inline-head-icon");
  card->head_title = cc_label_new ("", "caramos-cc-inline-title", TRUE);
  card->close_button = cc_styled (gtk_button_new (), "caramos-cc-inline-close", NULL);
  gtk_container_add (GTK_CONTAINER (card->close_button),
                     cc_icon_new (CC_ICON ("window-close-symbolic"), 10, "caramos-cc-inline-close-icon"));
  if (on_close != NULL)
    g_signal_connect (card->close_button, "clicked", on_close, data);
  gtk_box_pack_start (GTK_BOX (head), card->head_icon, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (head), card->head_title, TRUE, TRUE, 0);
  gtk_box_pack_end (GTK_BOX (head), card->close_button, FALSE, FALSE, 0);
  gtk_box_pack_start (GTK_BOX (box), head, FALSE, FALSE, 0);
  card->body = gtk_box_new (GTK_ORIENTATION_VERTICAL, 1);
  card->scroll = gtk_scrolled_window_new (NULL, NULL);
  gtk_scrolled_window_set_policy (GTK_SCROLLED_WINDOW (card->scroll), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
  gtk_container_add (GTK_CONTAINER (card->scroll), card->body);
  /* The row that the keyboard reaches scrolls into sight. */
  gtk_container_set_focus_vadjustment (GTK_CONTAINER (card->body),
                                       gtk_scrolled_window_get_vadjustment (GTK_SCROLLED_WINDOW (card->scroll)));
  gtk_box_pack_start (GTK_BOX (box), card->scroll, FALSE, FALSE, 0);
  return box;
}

void
cc_inline_card_set_heading (GtkWidget *widget, const char *icon_name, const char *title)
{
  InlineCard *card = inline_card (widget);
  char *tooltip = g_strdup_printf (_("Close %s"), title);

  cc_icon_set (card->head_icon, CC_ICON (icon_name));
  gtk_label_set_text (GTK_LABEL (card->head_title), title);
  gtk_widget_set_tooltip_text (card->close_button, tooltip);
  g_free (tooltip);
}

void
cc_inline_card_clear (GtkWidget *widget)
{
  GList *children = gtk_container_get_children (GTK_CONTAINER (inline_card (widget)->body));

  for (GList *child = children; child != NULL; child = child->next)
    gtk_widget_destroy (child->data);
  g_list_free (children);
}

/* How high the rows are, all of them. */
int
cc_inline_card_body_height (GtkWidget *widget)
{
  int height;

  gtk_widget_get_preferred_height (inline_card (widget)->body, NULL, &height);
  return height;
}

/* At most `height` pixels for the rows; -1: as high as they are. A long list (the Wi-Fi networks) on a low screen
 * (1366x768) made the card taller than the screen, over the taskbar and past the edge. */
void
cc_inline_card_set_room (GtkWidget *widget, int height)
{
  GtkScrolledWindow *scroll = GTK_SCROLLED_WINDOW (inline_card (widget)->scroll);
  int body = cc_inline_card_body_height (widget);

  /* The scrolled window's minimum is what the card gets: as high as the rows, or the room. */
  height = height < 0 ? body : MIN (height, body);
  if (gtk_scrolled_window_get_min_content_height (scroll) == height
      && gtk_scrolled_window_get_max_content_height (scroll) == height)
    return;
  gtk_scrolled_window_set_min_content_height (scroll, -1);
  gtk_scrolled_window_set_max_content_height (scroll, height);
  gtk_scrolled_window_set_min_content_height (scroll, height);
}

void
cc_inline_card_append (GtkWidget *widget, GtkWidget *child)
{
  gtk_box_pack_start (GTK_BOX (inline_card (widget)->body), child, FALSE, FALSE, 0);
  gtk_widget_show_all (child);
}

/* ---- style sheet ---- */

#define DEFAULT_DATADIR "/usr/share/xfce4-caramos-plugin"

static GtkCssProvider *style_provider;
static GtkCssProvider *reset_provider;
static GtkCssProvider *panel_provider; /* panel.css, at the fallback priority */
static char *loaded_accent, *loaded_trough; /* what style.css was last loaded with */

GtkCssProvider *
cc_style_provider (void)
{
  return style_provider;
}

static char *
data_path (const char *name)
{
  const char *dir = g_getenv ("CARAMOS_CC_DATADIR");

  return g_build_filename (dir != NULL && dir[0] != '\0' ? dir : DEFAULT_DATADIR, name, NULL);
}

void
cc_style_load (const char *accent, const char *trough)
{
  GdkScreen *screen = gdk_screen_get_default ();
  GError *error = NULL;
  char *path, *css = NULL, *hover, *header, *all;

  if (screen == NULL)
    return;
  g_free (loaded_accent);
  g_free (loaded_trough);
  loaded_accent = g_strdup (accent);
  loaded_trough = g_strdup (trough);
  if (style_provider == NULL)
    {
      path = data_path ("tooltips.css");
      cc_tooltips_install (path);
      g_free (path);
      style_provider = gtk_css_provider_new ();
      reset_provider = gtk_css_provider_new ();
      gtk_style_context_add_provider_for_screen (screen, GTK_STYLE_PROVIDER (style_provider),
                                                 GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
      gtk_style_context_add_provider_for_screen (screen, GTK_STYLE_PROVIDER (reset_provider),
                                                 GTK_STYLE_PROVIDER_PRIORITY_APPLICATION - 1);
      /* reset.css has no colours: it is read once. Every load restyles the whole panel. */
      path = data_path ("reset.css");
      if (!gtk_css_provider_load_from_path (reset_provider, path, &error))
        {
          g_warning ("style: %s", error->message);
          g_clear_error (&error);
        }
      g_free (path);
      /* panel.css, the default look of the items on the panel, under the theme: CaramOS Looks' rules (in the theme)
       * override any of it. No colours either: read once. */
      panel_provider = gtk_css_provider_new ();
      gtk_style_context_add_provider_for_screen (screen, GTK_STYLE_PROVIDER (panel_provider),
                                                 GTK_STYLE_PROVIDER_PRIORITY_FALLBACK);
      path = data_path ("panel.css");
      if (!gtk_css_provider_load_from_path (panel_provider, path, &error))
        {
          g_warning ("style: %s", error->message);
          g_clear_error (&error);
        }
      g_free (path);
    }

  path = data_path ("style.css");
  if (!g_file_get_contents (path, &css, NULL, &error))
    {
      g_warning ("style: %s", error->message);
      g_clear_error (&error);
    }
  g_free (path);

  hover = cc_mix (accent, "#ffffff", 0.15);
  header = g_strdup_printf ("@define-color cc_accent %s;\n@define-color cc_accent_hover %s;\n"
                            "@define-color cc_trough %s;\n",
                            accent, hover != NULL ? hover : accent, trough);
  all = g_strconcat (header, css != NULL ? css : "", NULL);
  if (!gtk_css_provider_load_from_data (style_provider, all, -1, &error))
    {
      g_warning ("style: %s", error->message);
      g_clear_error (&error);
    }
  g_free (all);
  g_free (header);
  g_free (hover);
  g_free (css);
}

gboolean
cc_style_loaded_with (const char *accent, const char *trough)
{
  return style_provider != NULL && g_strcmp0 (accent, loaded_accent) == 0 && g_strcmp0 (trough, loaded_trough) == 0;
}

gboolean
cc_button_press_filter (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  gboolean menu = event->button == 3 && (event->state & GDK_CONTROL_MASK) != 0;

  g_object_set_data (G_OBJECT (widget), "caramos-cc-menu-press", GINT_TO_POINTER (menu));
  return event->button == 3 && !menu;
}

gboolean
cc_button_release_is_menu (GtkWidget *widget)
{
  gboolean menu = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (widget), "caramos-cc-menu-press"));

  g_object_set_data (G_OBJECT (widget), "caramos-cc-menu-press", NULL);
  return menu;
}
