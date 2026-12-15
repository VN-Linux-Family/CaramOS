/*
 * CaramOS Control Center for the Xfce panel: Night Light.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <X11/Xlib.h>
#include <X11/extensions/Xrandr.h>
#include <gdk/gdk.h>
#include <gdk/gdkx.h>

#include "cc-nightlight.h"
#include "cc-xfconf.h"

#define CHANNEL "caramos-control-center"
#define PROPERTY "/night-light"

static gboolean (*gamma_hook) (const double multipliers[3]);

void
cc_nightlight_set_gamma_hook (gboolean (*hook) (const double multipliers[3]))
{
  gamma_hook = hook;
}

/* Gives every CRTC of the panel's own X display a linear ramp scaled by the multipliers. The panel's connection is
 * used, not a new one for each call as the Python code had to (it had no access to GDK's), under GDK's error trap:
 * an X error outside a trap ends the whole panel, and a CRTC that goes away between the two calls would cause one. */
static gboolean
set_gamma (const double multipliers[3])
{
  GdkDisplay *gdk_display = gdk_display_get_default ();
  Display *display;
  XRRScreenResources *resources;
  gboolean ok;

  if (gamma_hook != NULL)
    return gamma_hook (multipliers);
  if (gdk_display == NULL || !GDK_IS_X11_DISPLAY (gdk_display))
    return FALSE;
  display = gdk_x11_display_get_xdisplay (gdk_display);
  gdk_x11_display_error_trap_push (gdk_display);
  resources = XRRGetScreenResourcesCurrent (display, DefaultRootWindow (display));
  if (resources != NULL)
    {
      for (int index = 0; index < resources->ncrtc; index++)
        {
          RRCrtc crtc = resources->crtcs[index];
          int size = XRRGetCrtcGammaSize (display, crtc);
          XRRCrtcGamma *gamma;

          if (size <= 1)
            continue;
          gamma = XRRAllocGamma (size);
          for (int i = 0; i < size; i++)
            {
              double level = (double) i / (size - 1) * 65535;

              gamma->red[i] = (unsigned short) (level * multipliers[0]);
              gamma->green[i] = (unsigned short) (level * multipliers[1]);
              gamma->blue[i] = (unsigned short) (level * multipliers[2]);
            }
          XRRSetCrtcGamma (display, crtc, gamma);
          XRRFreeGamma (gamma);
        }
      XRRFreeScreenResources (resources);
    }
  XFlush (display);
  ok = gdk_x11_display_error_trap_pop (gdk_display) == 0 && resources != NULL;
  return ok;
}

struct _CcNightLight
{
  GObject parent;
  gboolean xfconf_started;
  XfconfChannel *channel;
  GdkScreen *screen;
};

G_DEFINE_FINAL_TYPE (CcNightLight, cc_night_light, G_TYPE_OBJECT)

/* The probe found no xfconfd: the choice cannot be read, so it is off. */
static void
on_xfconf_gone (gpointer data)
{
  CcNightLight *self = data;

  self->channel = NULL;
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
}

static void
on_monitors_changed (GdkScreen *screen, gpointer data)
{
  cc_night_light_apply (data);
}

static void
cc_night_light_dispose (GObject *object)
{
  CcNightLight *self = CC_NIGHT_LIGHT (object);

  cc_xfconf_unwatch (on_xfconf_gone, self);
  if (self->screen != NULL)
    {
      g_signal_handlers_disconnect_by_data (self->screen, self);
      g_clear_object (&self->screen);
    }
  self->channel = NULL;
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
  G_OBJECT_CLASS (cc_night_light_parent_class)->dispose (object);
}

static void
cc_night_light_class_init (CcNightLightClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_night_light_dispose;
}

static void
cc_night_light_init (CcNightLight *self)
{
  GdkScreen *screen = gdk_screen_get_default ();

  if (cc_xfconf_start (CHANNEL))
    {
      self->xfconf_started = TRUE;
      self->channel = xfconf_channel_get (CHANNEL);
      cc_xfconf_watch (on_xfconf_gone, self);
    }
  if (screen != NULL)
    {
      self->screen = g_object_ref (screen);
      g_signal_connect (screen, "monitors-changed", G_CALLBACK (on_monitors_changed), self);
    }
}

CcNightLight *
cc_night_light_new (void)
{
  return g_object_new (CC_TYPE_NIGHT_LIGHT, NULL);
}

gboolean
cc_night_light_enabled (CcNightLight *self)
{
  return self->channel != NULL && xfconf_channel_get_bool (self->channel, PROPERTY, FALSE);
}

void
cc_night_light_set_enabled (CcNightLight *self, gboolean enabled)
{
  double rgb[3] = { 1.0, 1.0, 1.0 };

  if (self->channel != NULL)
    xfconf_channel_set_bool (self->channel, PROPERTY, enabled);
  if (enabled)
    cc_white_point (CC_NIGHT_LIGHT_TEMPERATURE, rgb);
  set_gamma (rgb);
}

void
cc_night_light_apply (CcNightLight *self)
{
  double rgb[3];

  if (!cc_night_light_enabled (self))
    return;
  cc_white_point (CC_NIGHT_LIGHT_TEMPERATURE, rgb);
  set_gamma (rgb);
}
