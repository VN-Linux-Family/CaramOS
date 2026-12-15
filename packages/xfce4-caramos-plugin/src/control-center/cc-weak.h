/*
 * CaramOS Control Center for the Xfce panel: callbacks that may outlive their object.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef CC_WEAK_H
#define CC_WEAK_H

#include <glib-object.h>

/* An asynchronous call must not touch an object that was disposed while it ran, and a cancelled call can still
 * complete once more (its result may be queued already). So the call's user data is a weak reference to the object:
 * cc_weak_new before the call, cc_weak_take in the callback (the object with a new reference, or NULL when it is
 * gone; this also frees the box). */
static inline GWeakRef *
cc_weak_new (gpointer object)
{
  GWeakRef *weak = g_new0 (GWeakRef, 1);

  g_weak_ref_init (weak, object);
  return weak;
}

static inline gpointer
cc_weak_take (GWeakRef *weak)
{
  gpointer object = g_weak_ref_get (weak);

  g_weak_ref_clear (weak);
  g_free (weak);
  return object;
}

#endif
