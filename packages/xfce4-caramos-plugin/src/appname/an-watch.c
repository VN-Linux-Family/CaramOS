/*
 * CaramOS app name for the Xfce panel: the active window's app, followed with libwnck (appname-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See an-watch.h. Only signals: the active window, its class, its app's name; the .desktop files are read again
 * when they change. A panel or a menu taking the focus (a dock window) leaves the name as it was.
 */

#include "an-watch.h"

struct _AnWatch
{
  WnckScreen *screen;
  WnckWindow *window;   /* the window followed (weak) */
  WnckApplication *app; /* its app (weak) */
  gulong class_id, app_name_id, active_id;
  AnIndex *index;
  GAppInfoMonitor *monitor;
  gulong monitor_id;
  char *text;
  AnWatchChanged func;
  gpointer data;
};

static void update (AnWatch *watch);

static void
on_class_changed (WnckWindow *window, gpointer data)
{
  update (data);
}

static void
on_app_name_changed (WnckApplication *app, gpointer data)
{
  update (data);
}

static void
unfollow (AnWatch *watch)
{
  if (watch->window != NULL)
    {
      g_clear_signal_handler (&watch->class_id, watch->window);
      g_clear_weak_pointer (&watch->window);
    }
  if (watch->app != NULL)
    {
      g_clear_signal_handler (&watch->app_name_id, watch->app);
      g_clear_weak_pointer (&watch->app);
    }
  watch->class_id = watch->app_name_id = 0;
}

static void
follow (AnWatch *watch, WnckWindow *window)
{
  WnckApplication *app = window != NULL ? wnck_window_get_application (window) : NULL;

  if (window == watch->window)
    return;
  unfollow (watch);
  if (window != NULL)
    {
      g_set_weak_pointer (&watch->window, window);
      watch->class_id = g_signal_connect (window, "class-changed", G_CALLBACK (on_class_changed), watch);
    }
  if (app != NULL)
    {
      g_set_weak_pointer (&watch->app, app);
      watch->app_name_id = g_signal_connect (app, "name-changed", G_CALLBACK (on_app_name_changed), watch);
    }
}

static void
update (AnWatch *watch)
{
  WnckWindow *window = wnck_screen_get_active_window (watch->screen);
  WnckWindowType type = window != NULL ? wnck_window_get_window_type (window) : WNCK_WINDOW_DESKTOP;
  WnckApplication *app;
  char *text;

  /* A panel, its menus, a dock: not an app of its own. */
  if (window != NULL && (type == WNCK_WINDOW_DOCK || type == WNCK_WINDOW_MENU || type == WNCK_WINDOW_SPLASHSCREEN)
      && watch->text != NULL)
    return;
  follow (watch, type == WNCK_WINDOW_DESKTOP ? NULL : window);
  app = window != NULL ? wnck_window_get_application (window) : NULL;
  text = an_text (watch->index, type == WNCK_WINDOW_DESKTOP,
                  window != NULL ? wnck_window_get_class_group_name (window) : NULL,
                  window != NULL ? wnck_window_get_class_instance_name (window) : NULL,
                  app != NULL ? wnck_application_get_name (app) : NULL);
  if (g_strcmp0 (text, watch->text) == 0)
    {
      g_free (text);
      return;
    }
  g_free (watch->text);
  watch->text = text;
  if (watch->func != NULL)
    watch->func (watch->text, watch->data);
}

static void
on_active_window_changed (WnckScreen *screen, WnckWindow *previous, gpointer data)
{
  update (data);
}

static void
on_apps_changed (GAppInfoMonitor *monitor, gpointer data)
{
  AnWatch *watch = data;

  an_index_free (watch->index);
  watch->index = an_index_new ();
  update (watch);
}

AnWatch *
an_watch_new (WnckScreen *screen, AnWatchChanged func, gpointer data)
{
  AnWatch *watch = g_new0 (AnWatch, 1);

  watch->screen = g_object_ref (screen);
  watch->index = an_index_new ();
  watch->monitor = g_app_info_monitor_get ();
  watch->monitor_id = g_signal_connect (watch->monitor, "changed", G_CALLBACK (on_apps_changed), watch);
  watch->active_id = g_signal_connect (screen, "active-window-changed", G_CALLBACK (on_active_window_changed), watch);
  update (watch);
  watch->func = func;
  watch->data = data;
  return watch;
}

void
an_watch_free (AnWatch *watch)
{
  if (watch == NULL)
    return;
  unfollow (watch);
  g_clear_signal_handler (&watch->active_id, watch->screen);
  g_clear_signal_handler (&watch->monitor_id, watch->monitor);
  g_object_unref (watch->monitor);
  g_object_unref (watch->screen);
  an_index_free (watch->index);
  g_free (watch->text);
  g_free (watch);
}

const char *
an_watch_get_text (AnWatch *watch)
{
  return watch->text;
}
