/*
 * CaramOS app name for the Xfce panel: the active window's buttons next to its name (appname-2).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef AN_BUTTONS_H
#define AN_BUTTONS_H

#include <gtk/gtk.h>

G_BEGIN_DECLS

/* Settings, under the plugin's xfconf base (caramos-looks docs/building-blocks-gap.md): */
typedef enum
{
  AN_BUTTONS_NONE,  /* buttons = none: the name alone, as appname-1 (default) */
  AN_BUTTONS_CLOSE, /* buttons = close: a close button */
  AN_BUTTONS_ALL,   /* buttons = all: close, minimise and maximise (or restore) */
} AnButtonsKind;

typedef enum
{
  AN_SIDE_LEFT,  /* buttons-side = left: before the name, close first, as macOS (default) */
  AN_SIDE_RIGHT, /* buttons-side = right: after the name, close last, as Windows */
} AnButtonsSide;

typedef enum
{
  AN_WHEN_MAXIMISED, /* buttons-when = maximised: only while the active window is maximised (its title bar is
                      * hidden by xfwm4's titleless_maximize) (default) */
  AN_WHEN_ALWAYS,    /* buttons-when = always: for every active window */
} AnButtonsWhen;

typedef enum
{
  AN_ACTION_CLOSE,
  AN_ACTION_MINIMISE,
  AN_ACTION_MAXIMISE,   /* the window is not maximised */
  AN_ACTION_UNMAXIMISE, /* it is: the button restores it */
} AnAction;

typedef struct _AnButtons AnButtons;

/* What a click asks for, on the window the buttons were last shown for (the plugin does it with libwnck). */
typedef void (*AnButtonsActivate) (AnAction action, gpointer data);

/* The words of the settings: their value, or the default for anything else (NULL too). */
AnButtonsKind an_buttons_kind_parse (const char *text);
AnButtonsSide an_buttons_side_parse (const char *text);
AnButtonsWhen an_buttons_when_parse (const char *text);

AnButtons *an_buttons_new (AnButtonsActivate func, gpointer data);
void an_buttons_free (AnButtons *buttons);

/* The box of the buttons (class caramos-appname-buttons); hidden while there is nothing to show. */
GtkWidget *an_buttons_widget (AnButtons *buttons);

void an_buttons_set_settings (AnButtons *buttons, AnButtonsKind kind, AnButtonsSide side, AnButtonsWhen when);

/* The active window: none (the desktop, no window), or one and whether it is maximised. */
void an_buttons_set_window (AnButtons *buttons, gboolean has_window, gboolean maximised);

/* The name lights when pointed at, as Cinnamon's applet (.applet-box:hover): EVENTS (the plugin, a window of its
 * own) gets the crossings and PATCH (#caramos-appname, the patch CaramOS Looks draws) takes :hover while the pointer
 * is over it, the buttons inside included. GTK gives :hover only to a widget with a window. */
void an_patch_follow_pointer (GtkWidget *events, GtkWidget *patch);

/* For the tests: the button of ACTION (AN_ACTION_MAXIMISE for maximise and restore), NULL when it is not there. */
GtkWidget *an_buttons_get_button (AnButtons *buttons, AnAction action);

G_END_DECLS

#endif
