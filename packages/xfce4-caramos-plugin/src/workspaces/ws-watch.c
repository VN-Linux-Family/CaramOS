/*
 * CaramOS workspaces for the Xfce panel: the workspaces and their windows, followed with libwnck (workspaces-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See ws-watch.h. A workspace is empty when no window of its own is on it: windows on every workspace (pinned), the
 * desktop, the panels and windows left out of the taskbar do not count.
 */

#include "ws-watch.h"

struct _WsWatch
{
  WnckScreen *screen;
  guint idle;
  WsWatchChanged func;
  gpointer data;
};

static gboolean
on_idle (gpointer data)
{
  WsWatch *watch = data;

  watch->idle = 0;
  watch->func (watch->data);
  return G_SOURCE_REMOVE;
}

static void
changed (WsWatch *watch)
{
  if (watch->idle == 0)
    watch->idle = g_idle_add (on_idle, watch);
}

static void
on_changed (gpointer object, gpointer data)
{
  changed (data);
}

static void
on_window_state_changed (WnckWindow *window, WnckWindowState mask, WnckWindowState state, gpointer data)
{
  changed (data);
}

static void
follow_window (WsWatch *watch, WnckWindow *window)
{
  g_signal_connect (window, "workspace-changed", G_CALLBACK (on_changed), watch);
  g_signal_connect (window, "state-changed", G_CALLBACK (on_window_state_changed), watch);
}

static void
follow_workspace (WsWatch *watch, WnckWorkspace *workspace)
{
  g_signal_connect (workspace, "name-changed", G_CALLBACK (on_changed), watch);
}

static void
on_window_opened (WnckScreen *screen, WnckWindow *window, gpointer data)
{
  follow_window (data, window);
  changed (data);
}

static void
on_window_closed (WnckScreen *screen, WnckWindow *window, gpointer data)
{
  g_signal_handlers_disconnect_by_data (window, data);
  changed (data);
}

static void
on_workspace_created (WnckScreen *screen, WnckWorkspace *workspace, gpointer data)
{
  follow_workspace (data, workspace);
  changed (data);
}

static void
on_workspace_destroyed (WnckScreen *screen, WnckWorkspace *workspace, gpointer data)
{
  g_signal_handlers_disconnect_by_data (workspace, data);
  changed (data);
}

static void
on_active_workspace_changed (WnckScreen *screen, WnckWorkspace *previous, gpointer data)
{
  changed (data);
}

WsWatch *
ws_watch_new (WnckScreen *screen, WsWatchChanged func, gpointer data)
{
  WsWatch *watch = g_new0 (WsWatch, 1);

  watch->screen = g_object_ref (screen);
  watch->func = func;
  watch->data = data;
  for (GList *l = wnck_screen_get_workspaces (screen); l != NULL; l = l->next)
    follow_workspace (watch, l->data);
  for (GList *l = wnck_screen_get_windows (screen); l != NULL; l = l->next)
    follow_window (watch, l->data);
  g_signal_connect (screen, "window-opened", G_CALLBACK (on_window_opened), watch);
  g_signal_connect (screen, "window-closed", G_CALLBACK (on_window_closed), watch);
  g_signal_connect (screen, "workspace-created", G_CALLBACK (on_workspace_created), watch);
  g_signal_connect (screen, "workspace-destroyed", G_CALLBACK (on_workspace_destroyed), watch);
  g_signal_connect (screen, "active-workspace-changed", G_CALLBACK (on_active_workspace_changed), watch);
  return watch;
}

void
ws_watch_free (WsWatch *watch)
{
  if (watch == NULL)
    return;
  for (GList *l = wnck_screen_get_workspaces (watch->screen); l != NULL; l = l->next)
    g_signal_handlers_disconnect_by_data (l->data, watch);
  for (GList *l = wnck_screen_get_windows (watch->screen); l != NULL; l = l->next)
    g_signal_handlers_disconnect_by_data (l->data, watch);
  g_signal_handlers_disconnect_by_data (watch->screen, watch);
  g_clear_handle_id (&watch->idle, g_source_remove);
  g_object_unref (watch->screen);
  g_free (watch);
}

/* Whether WINDOW makes its workspace not empty. */
static gboolean
counts (WnckWindow *window)
{
  switch (wnck_window_get_window_type (window))
    {
    case WNCK_WINDOW_NORMAL:
    case WNCK_WINDOW_DIALOG:
    case WNCK_WINDOW_UTILITY:
      break;
    default:
      return FALSE;
    }
  return !wnck_window_is_skip_tasklist (window) && !wnck_window_is_pinned (window);
}

WsItem *
ws_watch_items (WsWatch *watch, guint *n)
{
  GList *workspaces = wnck_screen_get_workspaces (watch->screen);
  WnckWorkspace *active = wnck_screen_get_active_workspace (watch->screen);
  guint count = g_list_length (workspaces);
  WsItem *items = g_new0 (WsItem, MAX (count, 1));
  guint i = 0;

  for (GList *l = workspaces; l != NULL; l = l->next, i++)
    {
      items[i].name = g_strdup (wnck_workspace_get_name (l->data));
      items[i].active = l->data == active;
      items[i].empty = TRUE;
    }
  for (GList *l = wnck_screen_get_windows (watch->screen); l != NULL; l = l->next)
    {
      WnckWorkspace *workspace = wnck_window_get_workspace (l->data);
      int number = workspace != NULL ? wnck_workspace_get_number (workspace) : -1;

      if (number >= 0 && (guint) number < count && counts (l->data))
        items[number].empty = FALSE;
    }
  *n = count;
  return items;
}

void
ws_watch_activate (WsWatch *watch, guint index, guint32 time)
{
  WnckWorkspace *workspace = wnck_screen_get_workspace (watch->screen, (int) index);

  if (workspace != NULL && workspace != wnck_screen_get_active_workspace (watch->screen))
    wnck_workspace_activate (workspace, time);
}
