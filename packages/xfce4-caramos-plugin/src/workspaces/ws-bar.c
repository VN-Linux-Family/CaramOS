/*
 * CaramOS workspaces for the Xfce panel: the row of buttons (workspaces-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include "ws-bar.h"

struct _WsBar
{
  GtkWidget *events; /* #caramos-workspaces */
  GtkWidget *box;
  GPtrArray *buttons;
  WsStyle style;
  WsItem *items; /* a copy of the last ones, for the labels when the style changes */
  guint n_items;
  WsBarActivate activate;
  gpointer data;
};

/* Every selector starts with #caramos-workspaces (tests/test-launcher.py): the sheets are the whole panel's.
 *
 * WS_CSS is the look, at GTK's fallback priority, below the theme: CaramOS Looks' gtk.css (in the theme) overrides any
 * of it. The buttons are caramos-ws-button nodes (WsButton), not button ones, so the theme's button rules (a panel
 * button's background, border, :checked colour) never reach them. Dots as Cinnamon's switcher in the CaramOS looks:
 * 8 px, 6 px apart, the one in use 20 px long and filled; numbers and names in small pills, the one in use in the
 * theme's selection colours.
 *
 * WS_LAYOUT_CSS is the padding only, at the application's priority: GTK themes reset it on every node
 * (Adwaita's `* { padding: 0; outline... }`, and the themes made from it), which a fallback rule cannot beat. */
static const char WS_CSS[] =
  "#caramos-workspaces .caramos-ws { background-color: transparent; background-image: none; border: none; "
  "box-shadow: none; margin: 0; min-width: 0; min-height: 0; }"
  "#caramos-workspaces .caramos-ws-mark { margin: 0; border-radius: 999px; }"
  "#caramos-workspaces.caramos-ws-dots .caramos-ws-mark { min-width: 8px; min-height: 8px; font-size: 1px; "
  "background-color: alpha(currentColor, 0.35); }"
  "#caramos-workspaces.caramos-ws-dots .caramos-ws:hover .caramos-ws-mark { background-color: alpha(currentColor, 0.55); }"
  "#caramos-workspaces.caramos-ws-dots .caramos-ws:checked .caramos-ws-mark { min-width: 20px; "
  "background-color: currentColor; }"
  "#caramos-workspaces.caramos-ws-numbers .caramos-ws-mark, #caramos-workspaces.caramos-ws-names .caramos-ws-mark { "
  "font-size: 0.85em; background-color: alpha(currentColor, 0.08); }"
  "#caramos-workspaces.caramos-ws-numbers .caramos-ws:hover .caramos-ws-mark, "
  "#caramos-workspaces.caramos-ws-names .caramos-ws:hover .caramos-ws-mark { background-color: alpha(currentColor, 0.16); }"
  "#caramos-workspaces.caramos-ws-numbers .caramos-ws:checked .caramos-ws-mark, "
  "#caramos-workspaces.caramos-ws-names .caramos-ws:checked .caramos-ws-mark { "
  "background-color: @theme_selected_bg_color; color: @theme_selected_fg_color; }";

static const char WS_LAYOUT_CSS[] =
  "#caramos-workspaces .caramos-ws { padding: 0 3px; outline-style: none; }"
  "#caramos-workspaces .caramos-ws-mark { padding: 0; }"
  "#caramos-workspaces.caramos-ws-numbers .caramos-ws, #caramos-workspaces.caramos-ws-names .caramos-ws { padding: 0 2px; }"
  "#caramos-workspaces.caramos-ws-numbers .caramos-ws-mark, #caramos-workspaces.caramos-ws-names .caramos-ws-mark { "
  "padding: 2px 8px; }";

/* A workspace's button: a GtkButton, caramos-ws-button for CSS (see WS_CSS). */
typedef struct
{
  GtkButton parent_instance;
} WsButton;

typedef struct
{
  GtkButtonClass parent_class;
} WsButtonClass;

G_DEFINE_TYPE (WsButton, ws_button, GTK_TYPE_BUTTON)

static void
ws_button_class_init (WsButtonClass *klass)
{
  gtk_widget_class_set_css_name (GTK_WIDGET_CLASS (klass), "caramos-ws-button");
}

static void
ws_button_init (WsButton *button)
{
}

void
ws_bar_style_load (GdkScreen *screen)
{
  static gboolean loaded;
  g_autoptr (GtkCssProvider) provider = NULL;

  if (loaded || screen == NULL)
    return;
  loaded = TRUE;
  provider = gtk_css_provider_new ();
  gtk_css_provider_load_from_data (provider, WS_CSS, -1, NULL);
  gtk_style_context_add_provider_for_screen (screen, GTK_STYLE_PROVIDER (provider),
                                             GTK_STYLE_PROVIDER_PRIORITY_FALLBACK);
  g_clear_object (&provider);
  provider = gtk_css_provider_new ();
  gtk_css_provider_load_from_data (provider, WS_LAYOUT_CSS, -1, NULL);
  gtk_style_context_add_provider_for_screen (screen, GTK_STYLE_PROVIDER (provider),
                                             GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
}

static void
on_clicked (GtkButton *button, WsBar *bar)
{
  guint index = GPOINTER_TO_UINT (g_object_get_data (G_OBJECT (button), "caramos-ws-index"));

  bar->activate (index, gtk_get_current_event_time (), bar->data);
}

static int
active_index (WsBar *bar)
{
  for (guint i = 0; i < bar->n_items; i++)
    if (bar->items[i].active)
      return (int) i;
  return -1;
}

void
ws_bar_scroll (WsBar *bar, int direction, guint32 time)
{
  int next = ws_step (active_index (bar), (int) bar->n_items, direction);

  if (next >= 0)
    bar->activate ((guint) next, time, bar->data);
}

static gboolean
on_scroll (GtkWidget *widget, GdkEventScroll *event, WsBar *bar)
{
  switch (event->direction)
    {
    case GDK_SCROLL_UP:
    case GDK_SCROLL_LEFT:
      ws_bar_scroll (bar, -1, event->time);
      return TRUE;
    case GDK_SCROLL_DOWN:
    case GDK_SCROLL_RIGHT:
      ws_bar_scroll (bar, 1, event->time);
      return TRUE;
    default:
      return FALSE;
    }
}

static GtkWidget *
button_new (WsBar *bar, guint index)
{
  GtkWidget *button = g_object_new (ws_button_get_type (), NULL);
  GtkWidget *label = gtk_label_new (NULL);

  gtk_widget_set_can_focus (button, FALSE);
  gtk_button_set_relief (GTK_BUTTON (button), GTK_RELIEF_NONE);
  gtk_style_context_add_class (gtk_widget_get_style_context (button), "caramos-ws");
  gtk_style_context_add_class (gtk_widget_get_style_context (label), "caramos-ws-mark");
  gtk_label_set_single_line_mode (GTK_LABEL (label), TRUE);
  gtk_label_set_ellipsize (GTK_LABEL (label), PANGO_ELLIPSIZE_END);
  gtk_label_set_max_width_chars (GTK_LABEL (label), WS_NAME_MAX_CHARS);
  gtk_widget_set_halign (label, GTK_ALIGN_CENTER);
  gtk_widget_set_valign (label, GTK_ALIGN_CENTER);
  gtk_container_add (GTK_CONTAINER (button), label);
  g_object_set_data (G_OBJECT (button), "caramos-ws-index", GUINT_TO_POINTER (index));
  g_signal_connect (button, "clicked", G_CALLBACK (on_clicked), bar);
  gtk_widget_show_all (button);
  return button;
}

static void
set_class (GtkWidget *widget, const char *name, gboolean on)
{
  GtkStyleContext *context = gtk_widget_get_style_context (widget);

  if (on)
    gtk_style_context_add_class (context, name);
  else
    gtk_style_context_remove_class (context, name);
}

/* The buttons from bar->items and bar->style. */
static void
update (WsBar *bar)
{
  while (bar->buttons->len > bar->n_items)
    {
      gtk_widget_destroy (g_ptr_array_index (bar->buttons, bar->buttons->len - 1));
      g_ptr_array_set_size (bar->buttons, bar->buttons->len - 1);
    }
  while (bar->buttons->len < bar->n_items)
    {
      GtkWidget *button = button_new (bar, bar->buttons->len);

      gtk_box_pack_start (GTK_BOX (bar->box), button, FALSE, FALSE, 0);
      g_ptr_array_add (bar->buttons, button);
    }
  for (guint i = 0; i < bar->n_items; i++)
    {
      GtkWidget *button = g_ptr_array_index (bar->buttons, i);
      GtkWidget *label = gtk_bin_get_child (GTK_BIN (button));
      g_autofree char *text = ws_label (bar->style, i, bar->items[i].name);
      g_autofree char *tooltip = ws_tooltip (i, bar->items[i].name);

      /* Every change of a window comes here: the same text is not set again (GTK would lay it out and draw it). */
      if (g_strcmp0 (gtk_label_get_text (GTK_LABEL (label)), text) != 0)
        gtk_label_set_text (GTK_LABEL (label), text);
      gtk_widget_set_tooltip_text (button, tooltip);
      atk_object_set_name (gtk_widget_get_accessible (button), tooltip);
      if (bar->items[i].active)
        gtk_widget_set_state_flags (button, GTK_STATE_FLAG_CHECKED, FALSE);
      else
        gtk_widget_unset_state_flags (button, GTK_STATE_FLAG_CHECKED);
      set_class (button, "caramos-ws-active", bar->items[i].active);
      set_class (button, "caramos-ws-empty", bar->items[i].empty);
    }
}

WsBar *
ws_bar_new (WsBarActivate activate, gpointer data)
{
  WsBar *bar = g_new0 (WsBar, 1);

  bar->activate = activate;
  bar->data = data;
  bar->buttons = g_ptr_array_new ();
  bar->events = g_object_ref_sink (gtk_event_box_new ());
  gtk_event_box_set_visible_window (GTK_EVENT_BOX (bar->events), FALSE);
  gtk_widget_set_name (bar->events, "caramos-workspaces");
  gtk_widget_add_events (bar->events, GDK_SCROLL_MASK);
  g_signal_connect (bar->events, "scroll-event", G_CALLBACK (on_scroll), bar);
  bar->box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);
  gtk_container_add (GTK_CONTAINER (bar->events), bar->box);
  bar->style = WS_STYLE_DOTS;
  set_class (bar->events, ws_style_class (bar->style), TRUE);
  gtk_widget_show_all (bar->events);
  return bar;
}

void
ws_bar_free (WsBar *bar)
{
  if (bar == NULL)
    return;
  g_signal_handlers_disconnect_by_data (bar->events, bar);
  for (guint i = 0; i < bar->buttons->len; i++)
    g_signal_handlers_disconnect_by_data (g_ptr_array_index (bar->buttons, i), bar);
  gtk_widget_destroy (bar->events);
  g_object_unref (bar->events);
  g_ptr_array_unref (bar->buttons);
  ws_items_free (bar->items, bar->n_items);
  g_free (bar);
}

GtkWidget *
ws_bar_widget (WsBar *bar)
{
  return bar->events;
}

void
ws_bar_set_style (WsBar *bar, WsStyle style)
{
  if (style == bar->style)
    return;
  set_class (bar->events, ws_style_class (bar->style), FALSE);
  bar->style = style;
  set_class (bar->events, ws_style_class (bar->style), TRUE);
  update (bar);
}

void
ws_bar_set_orientation (WsBar *bar, GtkOrientation orientation)
{
  gtk_orientable_set_orientation (GTK_ORIENTABLE (bar->box), orientation);
}

void
ws_bar_set_items (WsBar *bar, const WsItem *items, guint n)
{
  ws_items_free (bar->items, bar->n_items);
  bar->items = g_new0 (WsItem, MAX (n, 1));
  bar->n_items = n;
  for (guint i = 0; i < n; i++)
    {
      bar->items[i] = items[i];
      bar->items[i].name = g_strdup (items[i].name != NULL ? items[i].name : "");
    }
  update (bar);
}

GtkWidget *
ws_bar_button (WsBar *bar, guint index)
{
  return index < bar->buttons->len ? g_ptr_array_index (bar->buttons, index) : NULL;
}
