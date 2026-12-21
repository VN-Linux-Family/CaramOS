/*
 * CaramOS app name for the Xfce panel: the active window's buttons next to its name (appname-2).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See an-buttons.h. No libwnck here: the plugin tells which window is active and does what a click asks for, so the
 * tests need no window manager. Three buttons made once (caramos-appname-button.caramos-appname-btn and
 * caramos-appname-close, -min or -max), the theme's symbolic icons; the settings only show, hide and order them.
 * The buttons are GtkButtons but caramos-appname-button nodes in CSS: the theme's button rules never reach them, and
 * the plugin's look for them (at the fallback priority, caramos-appname.c) is theirs until CaramOS Looks' says otherwise.
 */

#include <string.h>

#include "an-buttons.h"
#include "an-i18n.h"

struct _AnButtons
{
  GtkWidget *box;
  GtkWidget *close;
  GtkWidget *min;
  GtkWidget *max;
  GtkWidget *max_icon;
  AnButtonsKind kind;
  AnButtonsSide side;
  AnButtonsWhen when;
  gboolean has_window;
  gboolean maximised;
  AnButtonsActivate func;
  gpointer data;
};

static int
word (const char *text, const char *const *words)
{
  for (int i = 0; text != NULL && words[i] != NULL; i++)
    if (strcmp (text, words[i]) == 0)
      return i;
  return 0;
}

AnButtonsKind
an_buttons_kind_parse (const char *text)
{
  static const char *const words[] = { "none", "close", "all", NULL };

  return word (text, words);
}

AnButtonsSide
an_buttons_side_parse (const char *text)
{
  static const char *const words[] = { "left", "right", NULL };

  return word (text, words);
}

AnButtonsWhen
an_buttons_when_parse (const char *text)
{
  /* "maximized" as xfwm4 and GTK spell it, too. */
  static const char *const words[] = { "maximised", "always", NULL };

  return g_strcmp0 (text, "maximized") == 0 ? AN_WHEN_MAXIMISED : word (text, words);
}

static void
on_clicked (GtkButton *button, gpointer user_data)
{
  AnButtons *b = user_data;
  AnAction action;

  if (GTK_WIDGET (button) == b->close)
    action = AN_ACTION_CLOSE;
  else if (GTK_WIDGET (button) == b->min)
    action = AN_ACTION_MINIMISE;
  else
    action = b->maximised ? AN_ACTION_UNMAXIMISE : AN_ACTION_MAXIMISE;
  if (b->func != NULL)
    b->func (action, b->data);
}

typedef struct
{
  GtkButton parent_instance;
} AnButton;

typedef struct
{
  GtkButtonClass parent_class;
} AnButtonClass;

G_DEFINE_TYPE (AnButton, an_button, GTK_TYPE_BUTTON)

static void
an_button_class_init (AnButtonClass *klass)
{
  gtk_widget_class_set_css_name (GTK_WIDGET_CLASS (klass), "caramos-appname-button");
}

static void
an_button_init (AnButton *button)
{
}

static GtkWidget *
button_new (AnButtons *b, const char *css_class, const char *icon, GtkWidget **image)
{
  GtkWidget *button = g_object_new (an_button_get_type (), NULL);
  GtkWidget *picture = gtk_image_new_from_icon_name (icon, GTK_ICON_SIZE_MENU);
  GtkStyleContext *context = gtk_widget_get_style_context (button);

  gtk_image_set_pixel_size (GTK_IMAGE (picture), 16);
  gtk_container_add (GTK_CONTAINER (button), picture);
  gtk_button_set_relief (GTK_BUTTON (button), GTK_RELIEF_NONE);
  gtk_widget_set_can_focus (button, FALSE);
  gtk_widget_set_valign (button, GTK_ALIGN_CENTER);
  gtk_style_context_add_class (context, "caramos-appname-btn");
  gtk_style_context_add_class (context, css_class);
  g_signal_connect (button, "clicked", G_CALLBACK (on_clicked), b);
  gtk_widget_show_all (button);
  gtk_box_pack_start (GTK_BOX (b->box), button, FALSE, FALSE, 0);
  if (image != NULL)
    *image = picture;
  return button;
}

/* The words a button says (tooltip, screen reader). */
static void
name (GtkWidget *button, const char *text)
{
  gtk_widget_set_tooltip_text (button, text);
  atk_object_set_name (gtk_widget_get_accessible (button), text);
}

/* Shown, in order, with the maximise button saying what it does now. */
static void
update (AnButtons *b)
{
  gboolean shown = b->kind != AN_BUTTONS_NONE && b->has_window && (b->when == AN_WHEN_ALWAYS || b->maximised);
  gboolean all = b->kind == AN_BUTTONS_ALL;
  /* Left: close, minimise, maximise (macOS); right: minimise, maximise, close (Windows). */
  GtkWidget *order[3] = { b->close, b->min, b->max };

  if (b->side == AN_SIDE_RIGHT)
    {
      order[0] = b->min;
      order[1] = b->max;
      order[2] = b->close;
    }
  for (int i = 0; i < 3; i++)
    gtk_box_reorder_child (GTK_BOX (b->box), order[i], i);
  gtk_widget_set_visible (b->min, all);
  gtk_widget_set_visible (b->max, all);
  gtk_image_set_from_icon_name (GTK_IMAGE (b->max_icon),
                                b->maximised ? "window-restore-symbolic" : "window-maximize-symbolic",
                                GTK_ICON_SIZE_MENU);
  name (b->max, b->maximised ? _("Restore") : _("Maximize"));
  gtk_widget_set_visible (b->box, shown);
}

AnButtons *
an_buttons_new (AnButtonsActivate func, gpointer data)
{
  AnButtons *b = g_new0 (AnButtons, 1);

  b->func = func;
  b->data = data;
  b->box = g_object_ref_sink (gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 2));
  gtk_style_context_add_class (gtk_widget_get_style_context (b->box), "caramos-appname-buttons");
  gtk_widget_set_no_show_all (b->box, TRUE);
  b->close = button_new (b, "caramos-appname-close", "window-close-symbolic", NULL);
  b->min = button_new (b, "caramos-appname-min", "window-minimize-symbolic", NULL);
  b->max = button_new (b, "caramos-appname-max", "window-maximize-symbolic", &b->max_icon);
  name (b->close, _("Close"));
  name (b->min, _("Minimize"));
  update (b);
  return b;
}

void
an_buttons_free (AnButtons *b)
{
  if (b == NULL)
    return;
  g_signal_handlers_disconnect_by_data (b->close, b);
  g_signal_handlers_disconnect_by_data (b->min, b);
  g_signal_handlers_disconnect_by_data (b->max, b);
  gtk_widget_destroy (b->box);
  g_object_unref (b->box);
  g_free (b);
}

GtkWidget *
an_buttons_widget (AnButtons *b)
{
  return b->box;
}

void
an_buttons_set_settings (AnButtons *b, AnButtonsKind kind, AnButtonsSide side, AnButtonsWhen when)
{
  b->kind = kind;
  b->side = side;
  b->when = when;
  update (b);
}

void
an_buttons_set_window (AnButtons *b, gboolean has_window, gboolean maximised)
{
  b->has_window = has_window;
  b->maximised = has_window && maximised;
  update (b);
}

GtkWidget *
an_buttons_get_button (AnButtons *b, AnAction action)
{
  GtkWidget *button = action == AN_ACTION_CLOSE ? b->close : action == AN_ACTION_MINIMISE ? b->min : b->max;

  return gtk_widget_get_visible (b->box) && gtk_widget_get_visible (button) ? button : NULL;
}

static gboolean
on_patch_crossing (GtkWidget *events, GdkEventCrossing *event, gpointer patch)
{
  if (event->detail == GDK_NOTIFY_INFERIOR)
    return GDK_EVENT_PROPAGATE; /* onto or off a button inside: still over the name */
  if (event->type == GDK_ENTER_NOTIFY)
    gtk_widget_set_state_flags (patch, GTK_STATE_FLAG_PRELIGHT, FALSE);
  else
    gtk_widget_unset_state_flags (patch, GTK_STATE_FLAG_PRELIGHT);
  return GDK_EVENT_PROPAGATE;
}

void
an_patch_follow_pointer (GtkWidget *events, GtkWidget *patch)
{
  gtk_widget_add_events (events, GDK_ENTER_NOTIFY_MASK | GDK_LEAVE_NOTIFY_MASK);
  g_signal_connect_object (events, "enter-notify-event", G_CALLBACK (on_patch_crossing), patch, 0);
  g_signal_connect_object (events, "leave-notify-event", G_CALLBACK (on_patch_crossing), patch, 0);
}
