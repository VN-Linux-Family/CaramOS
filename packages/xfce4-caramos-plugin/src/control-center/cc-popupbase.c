/*
 * CaramOS Control Center for the Xfce panel: the card popup.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-widgets.h.
 */

#include <gdk/gdkkeysyms.h>

#include "cc-popupbase.h"
#include "cc-util.h"
#include "cc-widgets.h"

/* The sound keys' command (an Xfce keyboard shortcut): while the popup holds the keyboard, the popup runs it. */
#define SOUND_KEYS "/usr/share/caramos-ota/xfce/caramos-volume"

typedef struct
{
  GtkWidget *card;
  GdkRectangle anchor;
  gboolean has_anchor;
  gboolean grabbed;
  gboolean no_grab; /* cc_card_popup_set_grabs (FALSE): a card that only shows something */
  guint retry_id;
  gint64 hidden_at; /* monotonic microseconds */
  GtkWidget *part;  /* cc_card_popup_set_part: the caller keeps it alive as long as the popup */
  int plain_height; /* the window's height the last time it was shown without the part */
  int edge, gap;    /* CC_POPUP_EDGE and CC_POPUP_GAP unless cc_card_popup_set_margins */
  GdkScreen *screen; /* whose "composited-changed" marks the window .caramos-cc-solid */
} CcCardPopupPrivate;

G_DEFINE_TYPE_WITH_PRIVATE (CcCardPopup, cc_card_popup, GTK_TYPE_WINDOW)

static int
default_left (CcCardPopup *popup, const GdkRectangle *area, int width)
{
  return area->x + area->width - cc_card_popup_edge (popup) - width;
}

int
cc_card_popup_edge (CcCardPopup *popup)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  return priv->edge;
}

void
cc_card_popup_set_margins (CcCardPopup *popup, int edge, int gap)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  if (priv->edge == edge && priv->gap == gap)
    return;
  priv->edge = edge;
  priv->gap = gap;
  if (gtk_widget_get_visible (GTK_WIDGET (popup)))
    cc_card_popup_place (popup);
}

int
cc_card_popup_left (CcCardPopup *popup, const GdkRectangle *area, int width)
{
  return CC_CARD_POPUP_GET_CLASS (popup)->left (popup, area, width);
}

void
cc_card_popup_set_part (CcCardPopup *popup, GtkWidget *part)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  priv->part = part;
}

static gboolean
part_open (CcCardPopup *popup)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  return priv->part != NULL && gtk_widget_is_ancestor (priv->part, GTK_WIDGET (popup));
}

/* TOP, or higher when the opened part would end below the screen; its heading before its last rows. */
static int
keep_part (CcCardPopup *popup, const GdkRectangle *area, int top)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);
  int x, y, bottom;

  if (!part_open (popup)
      || !gtk_widget_translate_coordinates (priv->part, GTK_WIDGET (popup), 0, 0, &x, &y))
    return top;
  bottom = y + gtk_widget_get_allocated_height (priv->part);
  return MIN (top, MAX (area->y + priv->gap - y, area->y + area->height - priv->gap - bottom));
}

static int
card_top (CcCardPopup *popup, const GdkRectangle *area, int height)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  if (!priv->has_anchor)
    return MAX (area->y + priv->gap, area->y + area->height - 48 + priv->edge - priv->gap - height);
  /* A button on a panel at the top (a look's top bar, the clock in its middle): the card opens below it. */
  if (priv->anchor.y + priv->anchor.height / 2 < area->y + area->height / 2)
    return priv->anchor.y + priv->anchor.height + priv->gap;
  /* A card higher than the room above the panel (the Control Center with the network or the power part open, on a
   * laptop's 768 or 800 lines) keeps its top on the screen and goes over the panel: the opened part's heading and first
   * rows are at the top, the date at the bottom. */
  return MAX (area->y + priv->gap, priv->anchor.y - priv->gap - height);
}

int
cc_card_popup_top (CcCardPopup *popup, const GdkRectangle *area, int height)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);
  int top = card_top (popup, area, height);

  /* Higher than the room above the panel because a part opened: what stands above the part stays where it was, so a second
   * click on the button that opened it closes it. Moved up by some 90 px at 1280x800, "Suspend" lay under the pointer. */
  if (top == area->y + priv->gap && part_open (popup) && priv->plain_height > 0)
    top = MAX (top, card_top (popup, area, priv->plain_height));
  return keep_part (popup, area, top);
}

/* The monitor of the anchor. Its geometry, not its work area, as popupbase.py: the card lines up with the screen's edge,
 * where the right island ends, also when a panel at the side reserves room. */
static gboolean
monitor_area (CcCardPopup *popup, GdkRectangle *area)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);
  GdkDisplay *display = gdk_display_get_default ();
  GdkMonitor *monitor = NULL;

  if (priv->has_anchor)
    monitor = gdk_display_get_monitor_at_point (display, priv->anchor.x + priv->anchor.width / 2, priv->anchor.y);
  else
    monitor = gdk_display_get_primary_monitor (display);
  if (monitor == NULL)
    monitor = gdk_display_get_monitor (display, 0);
  if (monitor == NULL)
    return FALSE;
  gdk_monitor_get_geometry (monitor, area);
  return TRUE;
}

int
cc_card_popup_room (CcCardPopup *popup)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);
  GdkRectangle area;

  if (!monitor_area (popup, &area))
    return G_MAXINT;
  if (!priv->has_anchor)
    return area.height - 48 + priv->edge - 2 * priv->gap;
  if (priv->anchor.y + priv->anchor.height / 2 < area.y + area.height / 2)
    return area.y + area.height - priv->anchor.y - priv->anchor.height - 2 * priv->gap;
  return priv->anchor.y - area.y - 2 * priv->gap;
}

/* The card's bottom just above the right island, or its top just under a button at the top of the screen. */
void
cc_card_popup_place (CcCardPopup *popup)
{
  GdkRectangle geometry;
  int width, height;

  if (!monitor_area (popup, &geometry))
    return;
  gtk_window_get_size (GTK_WINDOW (popup), &width, &height);
  gtk_window_move (GTK_WINDOW (popup), cc_card_popup_left (popup, &geometry, width),
                   cc_card_popup_top (popup, &geometry, height));
}

/* Without a compositor the window cannot be see-through, and the corners outside the card's round ones would be
 * black: the window's shape is cut to the card, with the radius its style gives it (CaramOS's or a look's). The cut
 * runs inside the card's border and one pixel more: a see-through border, and the smoothed edge of the round corners,
 * would come out over black as a dark ring. */
static void
update_shape (CcCardPopup *popup)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);
  GtkWidget *widget = GTK_WIDGET (popup);
  int width = gtk_widget_get_allocated_width (widget), height = gtk_widget_get_allocated_height (widget);
  GtkStyleContext *context = gtk_widget_get_style_context (priv->card);
  GtkAllocation card;
  GtkBorder border;
  cairo_surface_t *surface;
  cairo_region_t *region;
  cairo_t *cr;
  int radius = 0, inset;
  double r, x, y, w, h;

  if (priv->screen == NULL || gdk_screen_is_composited (priv->screen) || width <= 1 || height <= 1)
    {
      gtk_widget_shape_combine_region (widget, NULL);
      return;
    }
  gtk_widget_get_allocation (priv->card, &card);
  gtk_style_context_get (context, gtk_style_context_get_state (context), GTK_STYLE_PROPERTY_BORDER_RADIUS, &radius,
                         NULL);
  gtk_style_context_get_border (context, gtk_style_context_get_state (context), &border);
  inset = MAX (MAX (border.left, border.right), MAX (border.top, border.bottom)) + (radius > 0 ? 1 : 0);
  x = card.x + inset;
  y = card.y + inset;
  w = card.width - 2 * inset;
  h = card.height - 2 * inset;
  if (w <= 0 || h <= 0)
    {
      gtk_widget_shape_combine_region (widget, NULL);
      return;
    }
  r = CLAMP (radius - inset, 0, MIN (w, h) / 2);
  surface = cairo_image_surface_create (CAIRO_FORMAT_A1, width, height);
  cr = cairo_create (surface);
  cairo_new_sub_path (cr);
  cairo_arc (cr, x + w - r, y + r, r, -G_PI / 2, 0);
  cairo_arc (cr, x + w - r, y + h - r, r, 0, G_PI / 2);
  cairo_arc (cr, x + r, y + h - r, r, G_PI / 2, G_PI);
  cairo_arc (cr, x + r, y + r, r, G_PI, 3 * G_PI / 2);
  cairo_close_path (cr);
  cairo_fill (cr);
  cairo_destroy (cr);
  region = gdk_cairo_region_create_from_surface (surface);
  gtk_widget_shape_combine_region (widget, region);
  cairo_region_destroy (region);
  cairo_surface_destroy (surface);
}

static void
on_size_allocate (GtkWidget *widget, GdkRectangle *allocation, gpointer user_data)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (CC_CARD_POPUP (widget));

  if (!part_open (CC_CARD_POPUP (widget)))
    priv->plain_height = allocation->height;
  cc_card_popup_place (CC_CARD_POPUP (widget));
  update_shape (CC_CARD_POPUP (widget));
}

static void grab_seat (CcCardPopup *popup);

static gboolean
retry_grab (gpointer user_data)
{
  CcCardPopup *popup = user_data;
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  priv->retry_id = 0;
  if (gtk_widget_get_visible (GTK_WIDGET (popup)) && !priv->grabbed)
    grab_seat (popup);
  return G_SOURCE_REMOVE;
}

static void
grab_seat (CcCardPopup *popup)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);
  GdkWindow *window = gtk_widget_get_window (GTK_WIDGET (popup));
  GdkSeat *seat = gdk_display_get_default_seat (gdk_display_get_default ());

  if (window == NULL || seat == NULL)
    return;
  priv->grabbed
      = gdk_seat_grab (seat, window, GDK_SEAT_CAPABILITY_ALL, TRUE, NULL, NULL, NULL, NULL) == GDK_GRAB_SUCCESS;
  /* Someone else holds the pointer (a menu): try once more in a moment. */
  if (!priv->grabbed && priv->retry_id == 0)
    priv->retry_id = g_timeout_add (100, retry_grab, popup);
}

static void
release_grab (CcCardPopup *popup)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  if (priv->retry_id != 0)
    {
      g_source_remove (priv->retry_id);
      priv->retry_id = 0;
    }
  if (priv->grabbed)
    {
      GdkSeat *seat = gdk_display_get_default_seat (gdk_display_get_default ());

      if (seat != NULL)
        gdk_seat_ungrab (seat);
      priv->grabbed = FALSE;
    }
}

static void
default_hide_popup (CcCardPopup *popup)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  release_grab (popup);
  if (gtk_widget_get_visible (GTK_WIDGET (popup)))
    {
      gtk_widget_hide (GTK_WIDGET (popup));
      priv->hidden_at = g_get_monotonic_time ();
    }
}

static void
default_show_popup (CcCardPopup *popup, const GdkRectangle *anchor, guint32 time)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  priv->has_anchor = anchor != NULL;
  if (anchor != NULL)
    priv->anchor = *anchor;
  gtk_widget_show_all (GTK_WIDGET (popup));
  cc_card_popup_place (popup);
}

void
cc_card_popup_hide (CcCardPopup *popup)
{
  CC_CARD_POPUP_GET_CLASS (popup)->hide_popup (popup);
}

void
cc_card_popup_show (CcCardPopup *popup, const GdkRectangle *anchor, guint32 time)
{
  CC_CARD_POPUP_GET_CLASS (popup)->show_popup (popup, anchor, time);
}

gboolean
cc_card_popup_get_anchor (CcCardPopup *popup, GdkRectangle *rect)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  if (priv->has_anchor && rect != NULL)
    *rect = priv->anchor;
  return priv->has_anchor;
}

void
cc_card_popup_toggle (CcCardPopup *popup, const GdkRectangle *anchor, guint32 time)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  if (gtk_widget_get_visible (GTK_WIDGET (popup)))
    {
      cc_card_popup_hide (popup);
      return;
    }
  /* The click that took the focus away is this one. */
  if (priv->hidden_at != 0 && g_get_monotonic_time () - priv->hidden_at < 300 * 1000)
    return;
  cc_card_popup_show (popup, anchor, time);
}

GtkWidget *
cc_card_popup_card (CcCardPopup *popup)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  return priv->card;
}

void
cc_card_popup_set_grabs (CcCardPopup *popup, gboolean grabs)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);

  priv->no_grab = !grabs;
}

void
cc_card_popup_set_dark (CcCardPopup *popup, gboolean dark)
{
  cc_set_class (GTK_WIDGET (popup), "dark", dark);
}

/* With the grab, a click anywhere reaches this window: outside the card it closes the popup. */
static gboolean
on_button_press (GtkWidget *widget, GdkEventButton *event, gpointer user_data)
{
  CcCardPopup *popup = CC_CARD_POPUP (widget);
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);
  GdkWindow *window = gtk_widget_get_window (widget);
  GtkAllocation card;
  int origin_x, origin_y;
  double x, y;

  if (window == NULL)
    return FALSE;
  gdk_window_get_origin (window, &origin_x, &origin_y);
  gtk_widget_get_allocation (priv->card, &card);
  x = event->x_root - origin_x;
  y = event->y_root - origin_y;
  if (card.x <= x && x < card.x + card.width && card.y <= y && y < card.y + card.height)
    return FALSE;
  cc_card_popup_hide (popup);
  return TRUE;
}

static gboolean
default_key_press (CcCardPopup *popup, GdkEventKey *event)
{
  const char *arg = NULL;

  switch (event->keyval)
    {
    case GDK_KEY_Escape:
      cc_card_popup_hide (popup);
      return TRUE;
    case GDK_KEY_AudioRaiseVolume:
      arg = "up";
      break;
    case GDK_KEY_AudioLowerVolume:
      arg = "down";
      break;
    case GDK_KEY_AudioMute:
      arg = "mute";
      break;
    case GDK_KEY_AudioMicMute:
      arg = "mic-mute";
      break;
    default:
      return FALSE;
    }
  /* The popup holds the keyboard, so the session's shortcut for the sound keys does not see them: run it here. */
  cc_spawn ((const char *const[]){ SOUND_KEYS, arg, NULL });
  return TRUE;
}

static gboolean
on_key_press (GtkWidget *widget, GdkEventKey *event, gpointer user_data)
{
  return CC_CARD_POPUP_GET_CLASS (widget)->key_press (CC_CARD_POPUP (widget), event);
}

static gboolean
on_map_event (GtkWidget *widget, GdkEvent *event, gpointer user_data)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (CC_CARD_POPUP (widget));

  if (!priv->no_grab)
    grab_seat (CC_CARD_POPUP (widget));
  return FALSE;
}

static gboolean
on_grab_broken (GtkWidget *widget, GdkEvent *event, gpointer user_data)
{
  cc_card_popup_hide (CC_CARD_POPUP (widget));
  return FALSE;
}

/* Without xfwm4's compositor a see-through card comes out over black: a look's style (CaramOS Looks' quick settings)
 * fills it with a solid colour on .caramos-cc-solid (CaramOS's own style has no such rule), and the window's shape
 * leaves out the corners. */
static void
update_solid (GdkScreen *screen, gpointer user_data)
{
  cc_set_class (GTK_WIDGET (user_data), "caramos-cc-solid", !gdk_screen_is_composited (screen));
  update_shape (user_data);
}

static void
cc_card_popup_dispose (GObject *object)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (CC_CARD_POPUP (object));

  if (priv->screen != NULL)
    {
      g_signal_handlers_disconnect_by_data (priv->screen, object);
      priv->screen = NULL;
    }
  release_grab (CC_CARD_POPUP (object));
  G_OBJECT_CLASS (cc_card_popup_parent_class)->dispose (object);
}

static void
cc_card_popup_class_init (CcCardPopupClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_card_popup_dispose;
  klass->left = default_left;
  klass->show_popup = default_show_popup;
  klass->hide_popup = default_hide_popup;
  klass->key_press = default_key_press;
}

static void
cc_card_popup_init (CcCardPopup *popup)
{
  CcCardPopupPrivate *priv = cc_card_popup_get_instance_private (popup);
  GtkWidget *widget = GTK_WIDGET (popup);
  GdkVisual *visual = gdk_screen_get_rgba_visual (gtk_widget_get_screen (widget));

  /* A popup window, as GTK's menus are: the window manager does not move it or draw a square shadow around it, and
   * it takes the pointer and keyboard while open (a click outside or Esc closes it). */
  if (visual != NULL)
    gtk_widget_set_visual (widget, visual);
  gtk_widget_set_app_paintable (widget, TRUE);
  gtk_window_set_type_hint (GTK_WINDOW (popup), GDK_WINDOW_TYPE_HINT_POPUP_MENU);
  gtk_window_set_resizable (GTK_WINDOW (popup), FALSE);
  cc_styled (widget, "caramos-cc", NULL);
  gtk_widget_add_events (widget, GDK_BUTTON_PRESS_MASK | GDK_KEY_PRESS_MASK);
  g_signal_connect (popup, "button-press-event", G_CALLBACK (on_button_press), NULL);
  g_signal_connect (popup, "key-press-event", G_CALLBACK (on_key_press), NULL);
  g_signal_connect (popup, "map-event", G_CALLBACK (on_map_event), NULL);
  g_signal_connect (popup, "grab-broken-event", G_CALLBACK (on_grab_broken), NULL);
  g_signal_connect (popup, "size-allocate", G_CALLBACK (on_size_allocate), NULL);

  /* The card fills the window, which is transparent outside the card's round corners. */
  priv->card = cc_styled (gtk_box_new (GTK_ORIENTATION_VERTICAL, 8), "caramos-cc-card", NULL);
  gtk_container_add (GTK_CONTAINER (popup), priv->card);
  priv->edge = CC_POPUP_EDGE;
  priv->gap = CC_POPUP_GAP;
  priv->screen = gtk_widget_get_screen (widget);
  g_signal_connect (priv->screen, "composited-changed", G_CALLBACK (update_solid), popup);
  update_solid (priv->screen, popup);
}

CcCardPopup *
cc_card_popup_new (const char *title)
{
  CcCardPopup *popup = g_object_new (CC_TYPE_CARD_POPUP, "type", GTK_WINDOW_POPUP, NULL);

  gtk_window_set_title (GTK_WINDOW (popup), title);
  return popup;
}
