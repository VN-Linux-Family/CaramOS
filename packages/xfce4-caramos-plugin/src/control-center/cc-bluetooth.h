/*
 * CaramOS Control Center for the Xfce panel: Bluetooth.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Bluetooth through BlueZ on the system bus, as the Cinnamon applet does: the first adapter's power and search, and the
 * devices it knows. Pairing a new device stays in Blueman, whose applet is the pairing agent. The object emits
 * "changed" when the state changes (changes of BlueZ are gathered for CC_BLUETOOTH_CHANGE_DELAY_MS).
 */

#ifndef CC_BLUETOOTH_H
#define CC_BLUETOOTH_H

#include <glib-object.h>

#include "cc-text.h"

#define CC_BLUETOOTH_CHANGE_DELAY_MS 250

typedef struct
{
  gboolean available; /* BlueZ runs and has an adapter */
  gboolean powered;
  gboolean discovering;
  GPtrArray *devices; /* the devices to show (CcBluetoothDevice, owned), at most CC_BLUETOOTH_LIST_LIMIT */
} CcBluetoothState;

#define CC_TYPE_BLUETOOTH_BACKEND (cc_bluetooth_backend_get_type ())
G_DECLARE_FINAL_TYPE (CcBluetoothBackend, cc_bluetooth_backend, CC, BLUETOOTH_BACKEND, GObject)

CcBluetoothBackend *cc_bluetooth_backend_new (void);

/* Owned by the object; valid until the next "changed". */
const CcBluetoothState *cc_bluetooth_backend_state (CcBluetoothBackend *self);

/* FALSE when there is no adapter. The state follows when BlueZ reports the change. */
gboolean cc_bluetooth_backend_set_powered (CcBluetoothBackend *self, gboolean powered);
void cc_bluetooth_backend_set_discovering (CcBluetoothBackend *self, gboolean discovering);

/* Disconnects a connected device, connects any other. */
void cc_bluetooth_backend_toggle_device (CcBluetoothBackend *self, const CcBluetoothDevice *device);

#endif
