/*
 * CaramOS Control Center for the Xfce panel: tests of the widgets and the card popup.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Every test needs a display and exits 77 (skipped) without one; `make check` runs it under xvfb-run.
 */

#include <gdk/gdkkeysyms.h>
#include <gtk/gtk.h>
#include <string.h>

#include "cc-popupbase.h"
#include "cc-util.h"
#include "cc-widgets.h"

static gboolean
has_class (GtkWidget *widget, const char *css_class)
{
  return gtk_style_context_has_class (gtk_widget_get_style_context (widget), css_class);
}

static void
iterate_for (guint ms)
{
  gint64 end = g_get_monotonic_time () + ms * 1000;

  while (g_get_monotonic_time () < end)
    {
      while (gtk_events_pending ())
        gtk_main_iteration ();
      g_usleep (2000);
    }
}

static void
noop (GtkWidget *widget, gpointer data)
{
}

static GtkWidget *
find_class (GtkWidget *widget, const char *css_class)
{
  GtkWidget *found = NULL;

  if (has_class (widget, css_class))
    return widget;
  if (GTK_IS_CONTAINER (widget))
    {
      GList *children = gtk_container_get_children (GTK_CONTAINER (widget));

      for (GList *l = children; l != NULL && found == NULL; l = l->next)
        found = find_class (l->data, css_class);
      g_list_free (children);
    }
  return found;
}

/* The Cinnamon applet (21/12, 1280x800) centres the icon and the two lines together in the tile, then the icon in the
 * lines' height: 12 px under a 42 px tile's top, 13 under a 44 px one. GTK drew the icon in the middle of the whole
 * tile, 1 px lower. */
static void
test_tile_icon_centred_with_its_lines (void)
{
  GtkWidget *simple = g_object_ref_sink (cc_tile_new (CC_ICON ("dark-mode-symbolic"), "Dark mode", "Off", G_CALLBACK (noop), NULL, NULL));
  GtkWidget *split = g_object_ref_sink (cc_tile_new (CC_ICON ("network-wireless-symbolic"), "Wi-Fi", "Home", G_CALLBACK (noop), G_CALLBACK (noop), NULL));
  GtkWidget *tiles[2] = { simple, split };

  for (int i = 0; i < 2; i++)
    {
      GtkWidget *slot = find_class (tiles[i], "caramos-cc-tile-icon-slot");

      g_assert_nonnull (slot);
      g_assert_cmpint (gtk_widget_get_valign (gtk_widget_get_parent (slot)), ==, GTK_ALIGN_CENTER);
    }
  g_object_unref (simple);
  g_object_unref (split);
}

static void
test_tile_classes (void)
{
  GtkWidget *simple = g_object_ref_sink (cc_tile_new (CC_ICON ("dark-mode-symbolic"), "Dark mode", "Off", G_CALLBACK (noop), NULL, NULL));
  GtkWidget *split = g_object_ref_sink (cc_tile_new (CC_ICON ("network-wireless-symbolic"), "Wi-Fi", "Home", G_CALLBACK (noop), G_CALLBACK (noop), NULL));
  GtkWidget *tiles[2] = { simple, split };

  /* A simple tile is a box around its button, a split one carries the classes itself. */
  g_assert_true (cc_tile_target (simple) != simple);
  g_assert_true (has_class (cc_tile_target (simple), "caramos-cc-simple-tile"));
  g_assert_true (cc_tile_target (split) == split);
  g_assert_true (has_class (split, "caramos-cc-split-tile"));
  for (int i = 0; i < 2; i++)
    {
      GtkWidget *target = cc_tile_target (tiles[i]);
      int w, h;

      gtk_widget_get_size_request (tiles[i], &w, &h);
      g_assert_cmpint (w, ==, 130);
      g_assert_cmpint (h, ==, 44);
      g_assert_true (gtk_widget_get_hexpand (tiles[i]));
      g_assert_false (has_class (target, "caramos-cc-tile-active"));
      cc_tile_set_active (tiles[i], TRUE);
      g_assert_true (has_class (target, "caramos-cc-tile-active"));
      cc_tile_set_active (tiles[i], FALSE);
      g_assert_false (has_class (target, "caramos-cc-tile-active"));
      cc_tile_set_loading (tiles[i], TRUE);
      g_assert_true (has_class (target, "caramos-cc-loading"));
      cc_tile_set_loading (tiles[i], FALSE);
      g_assert_false (has_class (target, "caramos-cc-loading"));
      cc_tile_set_enabled (tiles[i], FALSE);
      g_assert_true (has_class (target, "caramos-cc-disabled"));
      cc_tile_set_enabled (tiles[i], TRUE);
      g_assert_false (has_class (target, "caramos-cc-disabled"));
    }
  g_object_unref (simple);
  g_object_unref (split);
}

static int changes;
static double last_change;

static void
on_change (double value, gpointer data)
{
  changes++;
  last_change = value;
}

static void
fake_button (GtkWidget *widget, GdkEventType type)
{
  GdkEvent *event = gdk_event_new (type);
  gboolean handled;

  g_signal_emit_by_name (widget, type == GDK_BUTTON_PRESS ? "button-press-event" : "button-release-event", event, &handled);
  gdk_event_free (event);
}

static void
test_slider_ignores_set_while_dragging (void)
{
  GtkWidget *row = g_object_ref_sink (cc_slider_row_new ("audio-volume-high-symbolic", "Volume", on_change, NULL, NULL));
  GtkWidget *scale = cc_slider_row_scale (row);

  /* The program's own set does not call ON_CHANGE. */
  cc_slider_row_set_value (row, 0.4);
  g_assert_cmpfloat (gtk_range_get_value (GTK_RANGE (scale)), ==, 0.4);
  g_assert_cmpint (changes, ==, 0);

  /* The user's change does. */
  gtk_range_set_value (GTK_RANGE (scale), 0.5);
  g_assert_cmpint (changes, ==, 1);
  g_assert_cmpfloat (last_change, ==, 0.5);

  fake_button (scale, GDK_BUTTON_PRESS);
  cc_slider_row_set_value (row, 0.9);
  g_assert_cmpfloat (gtk_range_get_value (GTK_RANGE (scale)), ==, 0.5);

  /* After the release the drag stays "on" for 250 ms, then values from outside are taken again. */
  fake_button (scale, GDK_BUTTON_RELEASE);
  cc_slider_row_set_value (row, 0.9);
  g_assert_cmpfloat (gtk_range_get_value (GTK_RANGE (scale)), ==, 0.5);
  iterate_for (400);
  cc_slider_row_set_value (row, 0.9);
  g_assert_cmpfloat (gtk_range_get_value (GTK_RANGE (scale)), ==, 0.9);
  g_assert_cmpint (changes, ==, 1);

  /* Out of range values are clamped. */
  cc_slider_row_set_value (row, 3);
  g_assert_cmpfloat (gtk_range_get_value (GTK_RANGE (scale)), ==, 1.0);
  g_object_unref (row);
}

static void
test_tile_long_subtitle_keeps_width (void)
{
  CcCardPopup *popup = cc_card_popup_new ("Test");
  GtkWidget *card = cc_card_popup_card (popup);
  GtkWidget *row = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 10);
  GtkAllocation allocation;
  int min;

  gtk_box_set_homogeneous (GTK_BOX (row), TRUE);
  gtk_widget_set_size_request (card, 362, -1);
  for (int i = 0; i < 2; i++)
    gtk_box_pack_start (GTK_BOX (row), cc_tile_new (CC_ICON ("network-wireless-symbolic"), "Wi-Fi",
                                                    "Mạng không dây của gia đình và công ty Việt", G_CALLBACK (noop),
                                                    i ? G_CALLBACK (noop) : NULL, NULL),
                        TRUE, TRUE, 0);
  gtk_box_pack_start (GTK_BOX (card), row, FALSE, FALSE, 0);
  cc_card_popup_show (popup, NULL, 0);
  gtk_widget_get_preferred_width (card, &min, NULL); /* hidden widgets ask for nothing, so after show */
  g_assert_cmpint (min, ==, 362);
  iterate_for (100);
  gtk_widget_get_allocation (card, &allocation);
  g_assert_cmpint (allocation.width, ==, 362);
  cc_card_popup_hide (popup);
  gtk_widget_destroy (GTK_WIDGET (popup));
}


static int tile_clicks, tile_mores;

static void
count_click (GtkWidget *widget, gpointer data)
{
  tile_clicks++;
}

static void
count_more (GtkWidget *widget, gpointer data)
{
  tile_mores++;
}

/* "Kính kiểu macOS" (the Tahoe layout): the icon becomes a round badge before the words that switches the tile, the
 * words open its details (or switch it, without details), the arrow goes; the tile's box says so for the look's CSS
 * (.caramos-cc-tile-badge, .caramos-cc-tile-on). Back to CaramOS's tile: all as it was. */
static void
test_tile_badge (void)
{
  GtkWidget *simple = g_object_ref_sink (cc_tile_new (CC_ICON ("dark-mode-symbolic"), "Dark mode", "Off", G_CALLBACK (count_click), NULL, NULL));
  GtkWidget *split = g_object_ref_sink (cc_tile_new (CC_ICON ("network-wireless-symbolic"), "Wi-Fi", "Home", G_CALLBACK (count_click), G_CALLBACK (count_more), NULL));
  GtkWidget *tiles[2] = { simple, split };

  for (int i = 0; i < 2; i++)
    {
      GtkWidget *toggle;

      g_assert_null (cc_tile_toggle (tiles[i]));
      cc_tile_set_badge (tiles[i], TRUE);
      toggle = cc_tile_toggle (tiles[i]);
      g_assert_nonnull (toggle);
      g_assert_true (gtk_widget_get_parent (toggle) == tiles[i]);
      g_assert_true (has_class (toggle, "caramos-cc-tile-toggle"));
      g_assert_true (has_class (tiles[i], "caramos-cc-tile-badge"));
      cc_tile_set_active (tiles[i], TRUE);
      g_assert_true (has_class (tiles[i], "caramos-cc-tile-on"));
      cc_tile_set_active (tiles[i], FALSE);
      g_assert_false (has_class (tiles[i], "caramos-cc-tile-on"));

      tile_clicks = tile_mores = 0;
      gtk_button_clicked (GTK_BUTTON (toggle));
      g_assert_cmpint (tile_clicks, ==, 1);
      g_assert_cmpint (tile_mores, ==, 0);
      {
        GList *parts = gtk_container_get_children (GTK_CONTAINER (split)); /* the badge, then the main part */

        gtk_button_clicked (GTK_BUTTON (i == 0 ? cc_tile_target (simple) : parts->next->data));
        g_list_free (parts);
      }
      /* the words: the details of a split tile, the switch of a simple one */
      g_assert_cmpint (tile_clicks, ==, i == 0 ? 2 : 1);
      g_assert_cmpint (tile_mores, ==, i == 0 ? 0 : 1);

      cc_tile_set_badge (tiles[i], FALSE);
      g_assert_null (cc_tile_toggle (tiles[i]));
      g_assert_false (has_class (tiles[i], "caramos-cc-tile-badge"));
    }
  g_object_unref (simple);
  g_object_unref (split);
}

/* A tile not available (cc_tile_set_enabled FALSE) before the Tahoe layout is first chosen: its new badge is not
 * available either, so it cannot switch what the words cannot. */
static void
test_tile_badge_follows_enabled (void)
{
  GtkWidget *tile = g_object_ref_sink (cc_tile_new (CC_ICON ("bluetooth-active-symbolic"), "Bluetooth", "Off",
                                                    G_CALLBACK (count_click), G_CALLBACK (count_more), NULL));

  cc_tile_set_enabled (tile, FALSE);
  cc_tile_set_badge (tile, TRUE);
  g_assert_false (gtk_widget_get_sensitive (cc_tile_toggle (tile)));
  cc_tile_set_enabled (tile, TRUE);
  g_assert_true (gtk_widget_get_sensitive (cc_tile_toggle (tile)));
  g_object_unref (tile);
}

/* The icon in the middle of its slot, whatever the slot's size: "Kính kiểu macOS" makes the slot a 34 px badge, and
 * the icon sat at its left, 9 px off the middle (owner 21/12, Cinnamon's in the middle). */
static void
test_tile_icon_centred (void)
{
  GtkCssProvider *css = gtk_css_provider_new ();
  GtkWidget *window = gtk_offscreen_window_new ();
  GtkWidget *tile = cc_tile_new (CC_ICON ("dark-mode-symbolic"), "Dark mode", "Off", G_CALLBACK (noop), NULL, NULL);
  GtkWidget *slot, *image;
  GtkAllocation outer, inner;
  GList *children;

  gtk_css_provider_load_from_data (css, ".caramos-cc-tile-icon-slot { min-width: 34px; min-height: 34px; }", -1, NULL);
  gtk_style_context_add_provider_for_screen (gdk_screen_get_default (), GTK_STYLE_PROVIDER (css),
                                             GTK_STYLE_PROVIDER_PRIORITY_USER);
  cc_tile_set_badge (tile, TRUE);
  gtk_container_add (GTK_CONTAINER (window), tile);
  gtk_widget_show_all (window);
  iterate_for (50);
  children = gtk_container_get_children (GTK_CONTAINER (cc_tile_toggle (tile)));
  slot = children->data;
  g_list_free (children);
  children = gtk_container_get_children (GTK_CONTAINER (slot));
  image = children->data;
  g_list_free (children);
  gtk_widget_get_allocation (slot, &outer);
  gtk_widget_get_allocation (image, &inner);
  g_assert_cmpint (outer.width, ==, 34);
  g_assert_cmpint (inner.x + inner.width / 2, ==, outer.x + outer.width / 2);
  g_assert_cmpint (inner.y + inner.height / 2, ==, outer.y + outer.height / 2);
  gtk_style_context_remove_provider_for_screen (gdk_screen_get_default (), GTK_STYLE_PROVIDER (css));
  g_object_unref (css);
  gtk_widget_destroy (window);
}

/* The Tahoe layout's slider: no number after the track, the icon again instead. */
static void
test_slider_tahoe (void)
{
  GtkWidget *row = g_object_ref_sink (cc_slider_row_new ("audio-volume-high-symbolic", "Volume", on_change, NULL, NULL));

  gtk_widget_show_all (row);
  g_assert_false (cc_slider_row_get_tahoe (row));
  g_assert_cmpint (gtk_box_get_spacing (GTK_BOX (row)), ==, 6);
  cc_slider_row_set_tahoe (row, TRUE);
  g_assert_true (cc_slider_row_get_tahoe (row));
  g_assert_cmpint (gtk_box_get_spacing (GTK_BOX (row)), ==, 8); /* Cinnamon's tahoe.css: 8 px between the parts */
  /* The icon after the track follows the volume and the mute as the one before it. */
  cc_slider_row_set_icon_name (row, "audio-volume-muted-symbolic");
  {
    const char *first = NULL, *end = NULL;

    gtk_image_get_icon_name (GTK_IMAGE (find_class (row, "caramos-cc-slider-icon")), &first, NULL);
    gtk_image_get_icon_name (GTK_IMAGE (find_class (row, "caramos-cc-slider-end-icon")), &end, NULL);
    g_assert_nonnull (first);
    g_assert_cmpstr (end, ==, first);
    g_assert_true (g_str_has_prefix (end, "audio-volume-muted"));
  }
  cc_slider_row_set_tahoe (row, FALSE);
  g_assert_false (cc_slider_row_get_tahoe (row));
  g_assert_cmpint (gtk_box_get_spacing (GTK_BOX (row)), ==, 6);
  g_object_unref (row);
}

static void
test_popup_left_clamps_to_edge (void)
{
  CcCardPopup *popup = cc_card_popup_new ("Test");
  GdkRectangle first = { 0, 0, 1920, 1080 };
  GdkRectangle second = { 1920, 0, 1366, 768 };

  g_assert_cmpint (cc_card_popup_left (popup, &first, 362), ==, 1920 - 4 - 362);
  g_assert_cmpint (cc_card_popup_left (popup, &second, 296), ==, 1920 + 1366 - 4 - 296);
  gtk_widget_destroy (GTK_WIDGET (popup));
}

/* Above a button at the bottom (the right island); under one at the top of the screen (clock-2's clock on a top bar);
 * without an anchor, above the bottom of the monitor. */
static void
test_popup_top_follows_the_panel (void)
{
  CcCardPopup *popup = cc_card_popup_new ("Test");
  GdkRectangle screen = { 0, 0, 1366, 768 };
  GdkRectangle bottom = { 1200, 728, 60, 40 };
  GdkRectangle top = { 640, 0, 90, 28 };

  cc_card_popup_set_margins (popup, 4, 6);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, 300), ==, 768 - 48 + 4 - 6 - 300);
  cc_card_popup_show (popup, &bottom, GDK_CURRENT_TIME);
  cc_card_popup_hide (popup);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, 300), ==, 728 - 6 - 300);
  cc_card_popup_show (popup, &top, GDK_CURRENT_TIME);
  cc_card_popup_hide (popup);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, 300), ==, 28 + 6);
  gtk_widget_destroy (GTK_WIDGET (popup));
}

/* Higher than the room above the panel (the Control Center with "Nguồn" open is some 900 px high): its top stays on the
 * screen, where the opened part's heading and its first rows are. */
static void
test_popup_top_stays_on_the_screen (void)
{
  CcCardPopup *popup = cc_card_popup_new ("Test");
  GdkRectangle screen = { 0, 0, 1366, 768 };
  GdkRectangle below = { 0, 1080, 1366, 768 };
  GdkRectangle bottom = { 1200, 728, 60, 40 };

  cc_card_popup_set_margins (popup, 4, 6);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, 900), ==, 6);
  g_assert_cmpint (cc_card_popup_top (popup, &below, 900), ==, 1080 + 6);
  cc_card_popup_show (popup, &bottom, GDK_CURRENT_TIME);
  cc_card_popup_hide (popup);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, 900), ==, 6);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, 728 - 6 - 6), ==, 6);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, 700), ==, 728 - 6 - 700);
  gtk_widget_destroy (GTK_WIDGET (popup));
}

/* A card higher than the screen: the part that opened in it stays on the screen, its heading before its last rows; a part
 * that is not in the card changes nothing. */
static void
test_popup_keeps_the_opened_part_on_the_screen (void)
{
  CcCardPopup *popup = cc_card_popup_new ("Test");
  GtkWidget *filler = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  GtkWidget *part = g_object_ref_sink (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0));
  GdkRectangle screen = { 0, 0, 1366, 768 };
  GdkRectangle below = { 0, 1080, 1366, 768 };
  int x, y;

  cc_card_popup_set_margins (popup, 4, 6);
  cc_card_popup_set_part (popup, part);
  gtk_widget_set_size_request (filler, 200, 700);
  gtk_widget_set_size_request (part, 200, 200);
  gtk_container_add (GTK_CONTAINER (cc_card_popup_card (popup)), filler);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, 900), ==, 6);

  gtk_container_add (GTK_CONTAINER (cc_card_popup_card (popup)), part);
  cc_card_popup_show (popup, NULL, GDK_CURRENT_TIME);
  iterate_for (100);
  g_assert_true (gtk_widget_translate_coordinates (part, GTK_WIDGET (popup), 0, 0, &x, &y));
  g_assert_cmpint (y, >=, 700);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, y + 200), ==, 768 - 6 - 200 - y);
  g_assert_cmpint (cc_card_popup_top (popup, &below, y + 200), ==, 1080 + 768 - 6 - 200 - y);
  /* On a screen with room for all of it nothing moves. */
  screen.height = 1200;
  g_assert_cmpint (cc_card_popup_top (popup, &screen, y + 200), ==, 1200 - 48 + 4 - 6 - y - 200);

  /* A part higher than the screen itself begins at the upper edge. */
  screen.height = 768;
  gtk_widget_set_size_request (part, 200, 900);
  iterate_for (100);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, y + 900), ==, 6 - y);

  gtk_container_remove (GTK_CONTAINER (cc_card_popup_card (popup)), part);
  iterate_for (100);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, 900), ==, 6);
  gtk_widget_destroy (GTK_WIDGET (popup));
  g_object_unref (part);
}

/* The Control Center on a small screen: the power button's list opens under it, and the card is then higher than the room
 * above the panel. What stands above the list stays where it was: the card moved up, and a second click on the power button
 * hit "Suspend" (1280x800). */
static void
test_popup_header_stays_where_it_was (void)
{
  CcCardPopup *popup = cc_card_popup_new ("Test");
  GtkWidget *header = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0), *rest = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
  GtkWidget *part = g_object_ref_sink (gtk_box_new (GTK_ORIENTATION_VERTICAL, 0));
  GdkRectangle screen = { 0, 0, 1280, 800 };
  GdkRectangle bottom = { 1100, 752, 60, 48 };
  int plain, height, top;

  cc_card_popup_set_margins (popup, 4, 6);
  cc_card_popup_set_part (popup, part);
  gtk_widget_set_size_request (header, 200, 50);
  gtk_widget_set_size_request (rest, 200, 550);
  gtk_widget_set_size_request (part, 200, 250);
  gtk_container_add (GTK_CONTAINER (cc_card_popup_card (popup)), header);
  gtk_container_add (GTK_CONTAINER (cc_card_popup_card (popup)), rest);
  cc_card_popup_show (popup, &bottom, GDK_CURRENT_TIME);
  iterate_for (100);
  plain = gtk_widget_get_allocated_height (GTK_WIDGET (popup));
  top = cc_card_popup_top (popup, &screen, plain);
  g_assert_cmpint (top, ==, 752 - 6 - plain);
  g_assert_cmpint (top, >, 6);

  gtk_box_pack_start (GTK_BOX (cc_card_popup_card (popup)), part, FALSE, FALSE, 0);
  gtk_box_reorder_child (GTK_BOX (cc_card_popup_card (popup)), part, 1);
  gtk_widget_show_all (part);
  iterate_for (100);
  height = gtk_widget_get_allocated_height (GTK_WIDGET (popup));
  g_assert_cmpint (height, >=, plain + 250);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, height), ==, top);
  /* With room for all of it the card stands above the panel, as ever. */
  screen.height = 1080;
  bottom.y = 1032;
  cc_card_popup_show (popup, &bottom, GDK_CURRENT_TIME);
  g_assert_cmpint (cc_card_popup_top (popup, &screen, height), ==, 1032 - 6 - height);

  gtk_widget_destroy (GTK_WIDGET (popup));
  g_object_unref (part);
}

static GPtrArray *spawned;

static gboolean
record_spawn (const char *const *argv)
{
  g_ptr_array_add (spawned, g_strjoinv (" ", (char **) argv));
  return TRUE;
}

static gboolean
press (CcCardPopup *popup, guint keyval)
{
  GdkEvent *event = gdk_event_new (GDK_KEY_PRESS);
  gboolean handled = FALSE;

  event->key.keyval = keyval;
  g_signal_emit_by_name (popup, "key-press-event", event, &handled);
  gdk_event_free (event);
  return handled;
}

static void
test_sound_keys_forwarded (void)
{
  static const struct
  {
    guint key;
    const char *want;
  } cases[] = {
    { GDK_KEY_AudioRaiseVolume, "/usr/share/caramos-ota/xfce/caramos-volume up" },
    { GDK_KEY_AudioLowerVolume, "/usr/share/caramos-ota/xfce/caramos-volume down" },
    { GDK_KEY_AudioMute, "/usr/share/caramos-ota/xfce/caramos-volume mute" },
    { GDK_KEY_AudioMicMute, "/usr/share/caramos-ota/xfce/caramos-volume mic-mute" },
  };
  CcCardPopup *popup = cc_card_popup_new ("Test");

  spawned = g_ptr_array_new_with_free_func (g_free);
  cc_spawn_set_hook (record_spawn);
  for (guint i = 0; i < G_N_ELEMENTS (cases); i++)
    {
      g_assert_true (press (popup, cases[i].key));
      g_assert_cmpuint (spawned->len, ==, i + 1);
      g_assert_cmpstr (g_ptr_array_index (spawned, i), ==, cases[i].want);
    }
  /* Other keys are left to GTK, Escape closes the popup. */
  g_assert_false (press (popup, GDK_KEY_a));
  g_assert_cmpuint (spawned->len, ==, G_N_ELEMENTS (cases));
  cc_card_popup_show (popup, NULL, 0);
  g_assert_true (gtk_widget_get_visible (GTK_WIDGET (popup)));
  g_assert_true (press (popup, GDK_KEY_Escape));
  g_assert_false (gtk_widget_get_visible (GTK_WIDGET (popup)));
  cc_spawn_set_hook (NULL);
  g_ptr_array_free (spawned, TRUE);
  gtk_widget_destroy (GTK_WIDGET (popup));
}

static void
test_style_load_reloads_one_provider (void)
{
  GtkCssProvider *first;
  char *css; /* GTK prints the parsed colours as rgb() */

  g_assert_null (cc_style_provider ());
  cc_style_load ("#123456", "#abcdef");
  first = cc_style_provider ();
  g_assert_nonnull (first);
  css = gtk_css_provider_to_string (first);
  g_assert_nonnull (strstr (css, "@define-color cc_accent rgb(18,52,86);"));
  g_assert_nonnull (strstr (css, "@define-color cc_trough rgb(171,205,239);"));
  g_assert_nonnull (strstr (css, "@define-color cc_accent_hover rgb(54,82,111);")); /* 15% towards white */
  g_free (css);

  cc_style_load ("#654321", "#fedcba");
  g_assert_true (cc_style_provider () == first);
  css = gtk_css_provider_to_string (first);
  g_assert_nonnull (strstr (css, "@define-color cc_accent rgb(101,67,33);"));
  g_assert_null (strstr (css, "rgb(18,52,86)"));
  g_assert_nonnull (strstr (css, ".caramos-cc-card")); /* style.css itself was read */
  g_free (css);
}

static void
test_dark_is_per_window (void)
{
  CcCardPopup *popup = cc_card_popup_new ("Test");
  GtkWidget *window = GTK_WIDGET (popup);

  g_assert_true (has_class (window, "caramos-cc"));
  g_assert_false (has_class (window, "dark"));
  cc_card_popup_set_dark (popup, TRUE);
  g_assert_true (has_class (window, "dark"));
  cc_card_popup_set_dark (popup, FALSE);
  g_assert_false (has_class (window, "dark"));
  gtk_widget_destroy (window);
}

/* Xvfb has no compositor: the window is marked solid (a look fills the card) and its shape cut to the card. The
 * margins start as CaramOS's and follow cc_card_popup_set_margins. */
static void
test_solid_without_compositor (void)
{
  CcCardPopup *popup = cc_card_popup_new ("Test");
  GtkWidget *window = GTK_WIDGET (popup);

  g_assert_cmpint (has_class (window, "caramos-cc-solid"), ==, !gdk_screen_is_composited (gdk_screen_get_default ()));
  g_assert_cmpint (cc_card_popup_edge (popup), ==, CC_POPUP_EDGE);
  cc_card_popup_set_margins (popup, 8, 8);
  g_assert_cmpint (cc_card_popup_edge (popup), ==, 8);
  gtk_widget_set_size_request (cc_card_popup_card (popup), 200, 100);
  cc_card_popup_show (popup, NULL, GDK_CURRENT_TIME);
  iterate_for (100);
  gtk_widget_destroy (window);
}

static void
count_notify (GObject *object, GParamSpec *pspec, gpointer data)
{
  (*(int *) data)++;
}

/* The same text, markup or icon again changes nothing (GTK would lay the widget out and draw it again); another one,
 * or text after markup, is set. */
static void
test_set_only_when_changed (void)
{
  GtkWidget *label = g_object_ref_sink (gtk_label_new ("10:00"));
  GtkWidget *image = g_object_ref_sink (gtk_image_new ());
  const char *const volume[] = { "audio-volume-high-symbolic", NULL };
  const char *const muted[] = { "audio-volume-muted-symbolic", NULL };
  int labels = 0, icons = 0;

  g_signal_connect (label, "notify::label", G_CALLBACK (count_notify), &labels);
  g_signal_connect (image, "notify::icon-name", G_CALLBACK (count_notify), &icons);
  cc_label_set_text (label, "10:00");
  g_assert_cmpint (labels, ==, 0);
  cc_label_set_text (label, "10:01");
  g_assert_cmpint (labels, ==, 1);
  cc_label_set_markup (label, "<b>10:01</b>");
  g_assert_cmpint (labels, ==, 2);
  cc_label_set_markup (label, "<b>10:01</b>");
  g_assert_cmpint (labels, ==, 2);
  cc_label_set_text (label, "<b>10:01</b>"); /* the same characters, but no longer markup */
  g_assert_cmpint (labels, ==, 3);
  g_assert_false (gtk_label_get_use_markup (GTK_LABEL (label)));
  cc_label_set_text (label, NULL);
  g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (label)), ==, "");

  cc_icon_set (image, volume);
  g_assert_cmpint (icons, ==, 1);
  cc_icon_set (image, volume);
  g_assert_cmpint (icons, ==, 1);
  cc_icon_set (image, muted);
  g_assert_cmpint (icons, ==, 2);
  g_object_unref (label);
  g_object_unref (image);
}

/* IN-14 of batch 1: a part with a long list (the Wi-Fi networks) on a low screen (1366x768) made the Control Center
 * taller than the screen. The list now gets the room it is given and scrolls, and as much as all its rows otherwise. */
static void
test_inline_card_list_takes_the_room_it_is_given (void)
{
  GtkWidget *card = cc_inline_card_new (NULL, NULL);
  GtkRequisition size;
  int body;

  g_object_ref_sink (card);
  cc_inline_card_set_heading (card, "network-wireless-symbolic", "Wi-Fi");
  for (int i = 0; i < 20; i++)
    {
      char *name = g_strdup_printf ("Network %d", i);

      cc_inline_card_append (card, gtk_button_new_with_label (name));
      g_free (name);
    }
  gtk_widget_show_all (card);
  body = cc_inline_card_body_height (card);
  g_assert_cmpint (body, >, 300);

  cc_inline_card_set_room (card, -1);
  gtk_widget_get_preferred_size (card, &size, NULL);
  g_assert_cmpint (size.height, >=, body);
  cc_inline_card_set_room (card, 120);
  gtk_widget_get_preferred_size (card, &size, NULL);
  g_assert_cmpint (size.height, <, 120 + 60);
  cc_inline_card_set_room (card, 10 * body);
  gtk_widget_get_preferred_size (card, &size, NULL);
  g_assert_cmpint (size.height, >=, body);
  cc_inline_card_set_room (card, -1);
  gtk_widget_get_preferred_size (card, &size, NULL);
  g_assert_cmpint (size.height, >=, body);
  g_object_unref (card);
}

int
main (int argc, char **argv)
{
  g_setenv ("LC_ALL", "C", TRUE);
  g_setenv ("NO_AT_BRIDGE", "1", TRUE);
  g_setenv ("CARAMOS_CC_DATADIR", DATA_DIR, TRUE);
  if (g_getenv ("DISPLAY") == NULL || !gtk_init_check (&argc, &argv))
    {
      g_print ("no display: skipped\n");
      return 77;
    }
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/widgets/tile-classes", test_tile_classes);
  g_test_add_func ("/widgets/inline-card-list-takes-the-room-it-is-given",
                   test_inline_card_list_takes_the_room_it_is_given);
  g_test_add_func ("/widgets/tile-badge", test_tile_badge);
  g_test_add_func ("/widgets/tile-badge-follows-enabled", test_tile_badge_follows_enabled);
  g_test_add_func ("/widgets/tile-icon-centred", test_tile_icon_centred);
  g_test_add_func ("/widgets/slider-tahoe", test_slider_tahoe);
  g_test_add_func ("/widgets/set-only-when-changed", test_set_only_when_changed);
  g_test_add_func ("/widgets/slider-ignores-set-while-dragging", test_slider_ignores_set_while_dragging);
  g_test_add_func ("/widgets/tile-long-subtitle-keeps-width", test_tile_long_subtitle_keeps_width);
  g_test_add_func ("/widgets/popup-left-clamps-to-edge", test_popup_left_clamps_to_edge);
  g_test_add_func ("/widgets/popup-top-follows-the-panel", test_popup_top_follows_the_panel);
  g_test_add_func ("/widgets/popup-top-stays-on-the-screen", test_popup_top_stays_on_the_screen);
  g_test_add_func ("/widgets/popup-keeps-the-opened-part-on-the-screen",
                   test_popup_keeps_the_opened_part_on_the_screen);
  g_test_add_func ("/widgets/popup-header-stays-where-it-was",
                   test_popup_header_stays_where_it_was);
  g_test_add_func ("/widgets/sound-keys-forwarded", test_sound_keys_forwarded);
  g_test_add_func ("/widgets/style-load-reloads-one-provider", test_style_load_reloads_one_provider);
  g_test_add_func ("/widgets/dark-is-per-window", test_dark_is_per_window);
  g_test_add_func ("/widgets/solid-without-compositor", test_solid_without_compositor);
  g_test_add_func ("/widgets/tile-icon-centred-with-its-lines", test_tile_icon_centred_with_its_lines);
  return g_test_run ();
}
