/*
 * CaramOS Control Center for the Xfce panel: the settings CaramOS Looks writes for the plugin.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * caramos-looks' docs/xfce-plugin-spec-*.md: each setting is an xfconf property PROPERTY_BASE/<name> of xfce4-panel's
 * channel (PROPERTY_BASE is xfce_panel_plugin_get_property_base's "/plugins/plugin-<id>"), bound with
 * xfconf_g_property_bind to the GObject property <name> of the widget that uses it (the status button, the clock).
 *
 * The widget's properties are only read: they have G_PARAM_EXPLICIT_NOTIFY and the widget never emits notify, so
 * the binding never writes a value back, and a value the widget does not know stays as CaramOS Looks wrote it.
 * xfconf's binding does nothing when a property is taken away: RESET is then called with the property's id, and the
 * widget goes back to the default (the look before the setting existed).
 */

#ifndef CC_SETTINGS_H
#define CC_SETTINGS_H

#include <glib-object.h>

typedef void (*CcSettingsReset) (GObject *object, guint prop);

typedef struct _CcSettings CcSettings;

/* Binds PROPS[1..N_PROPS-1] (PROPS[0] is unused, as in g_object_class_install_properties) of OBJECT. NULL when
 * PROPERTY_BASE is not a path or xfconf cannot be reached. Free with cc_settings_free before OBJECT goes. */
CcSettings *cc_settings_follow (GObject *object, const char *property_base, GParamSpec **props, guint n_props,
                                CcSettingsReset reset);
void cc_settings_free (CcSettings *settings);

/* Sets each value of VALUES[1..N_PROPS-1] to its property's default (the GValues are initialised here). */
void cc_settings_init_values (GValue *values, GParamSpec **props, guint n_props);

#endif
