/*
 * CaramOS Control Center for the Xfce panel: sound output and input.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Every pa_operation is unreferenced as soon as it is started: libpulse keeps it alive until it ends. A call that could
 * not be started returns NULL, which pa_operation_unref would abort the panel on: unref_op takes it, and the caller
 * then does what the operation's failure would have done. The callbacks get
 * the object itself as user data, which is safe because the context never outlives the object and disconnecting it
 * (dispose, or a lost server) cancels its pending operations without calling them.
 */

#include <math.h>
#include <pulse/glib-mainloop.h>
#include <pulse/pulseaudio.h>

#include "cc-audio.h"

#define OUTPUT 0
#define INPUT 1

/* The newest volume for one kind of device, and whether one is on its way. */
typedef struct
{
  gboolean busy;
  gboolean pending;
  char *name;
  double fraction; /* the newest value */
  double sending;  /* the value on its way */
} VolumeSlot;

struct _CcAudioBackend
{
  GObject parent;
  CcAudioState state;
  gboolean recording;
  pa_glib_mainloop *mainloop;
  pa_context *context;
  guint reconnect_id;
  guint refresh_id;
  VolumeSlot volume[2];

  /* The refresh being gathered: what `pactl info`, `list sinks`, `list sources` and `list source-outputs` said. */
  gboolean refreshing;
  gboolean again;
  int answers_left;
  gboolean info_ok;
  char *default_sink;
  char *default_source;
  GPtrArray *new_outputs;
  GPtrArray *new_inputs;
  gboolean new_recording;
};

G_DEFINE_FINAL_TYPE (CcAudioBackend, cc_audio_backend, G_TYPE_OBJECT)

enum
{
  SIGNAL_CHANGED,
  N_SIGNALS
};
static guint signals[N_SIGNALS];

static void connect_server (CcAudioBackend *self);

/* FALSE when the operation could not be started (OPERATION is NULL). */
static gboolean
unref_op (pa_operation *operation)
{
  if (operation == NULL)
    return FALSE;
  pa_operation_unref (operation);
  return TRUE;
}

static void schedule_refresh (CcAudioBackend *self);

static void
device_free (CcAudioDevice *device)
{
  if (device == NULL)
    return;
  g_free (device->name);
  g_free (device->description);
  g_free (device);
}

static GPtrArray *
device_array (void)
{
  return g_ptr_array_new_with_free_func ((GDestroyNotify) device_free);
}

CcAudioDevice *
cc_audio_state_device (const CcAudioState *state, const char *kind)
{
  GPtrArray *devices = g_strcmp0 (kind, "output") == 0 ? state->outputs : state->inputs;

  for (guint i = 0; i < devices->len; i++)
    {
      CcAudioDevice *device = g_ptr_array_index (devices, i);

      if (device->is_default)
        return device;
    }
  return devices->len > 0 ? g_ptr_array_index (devices, 0) : NULL;
}

static void
changed (CcAudioBackend *self)
{
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
}

/* ---- reading ---- */

static void
drop_gathered (CcAudioBackend *self)
{
  g_clear_pointer (&self->default_sink, g_free);
  g_clear_pointer (&self->default_source, g_free);
  g_clear_pointer (&self->new_outputs, g_ptr_array_unref);
  g_clear_pointer (&self->new_inputs, g_ptr_array_unref);
}

static gboolean
context_ready (CcAudioBackend *self)
{
  return self->context != NULL && pa_context_get_state (self->context) == PA_CONTEXT_READY;
}

/* The channel average, as the Python averaged the channels of `pactl -f json`. */
static double
device_volume (const pa_cvolume *volume)
{
  double sum = 0;

  if (volume->channels == 0)
    return 0.0;
  for (guint8 i = 0; i < volume->channels; i++)
    sum += volume->values[i];
  return sum / volume->channels / CC_AUDIO_NORM;
}

static CcAudioDevice *
device_new (const char *name, const char *description, const pa_cvolume *volume, int mute)
{
  CcAudioDevice *device = g_new0 (CcAudioDevice, 1);

  device->name = g_strdup (name);
  device->description = g_strdup (description != NULL && description[0] != '\0' ? description : name);
  device->volume = device_volume (volume);
  device->muted = mute != 0;
  return device;
}

static void
mark_default (GPtrArray *devices, const char *name)
{
  for (guint i = 0; i < devices->len; i++)
    {
      CcAudioDevice *device = g_ptr_array_index (devices, i);

      device->is_default = name != NULL && g_strcmp0 (device->name, name) == 0;
    }
}

/* All four answers are in: the new state. */
static void
finish_refresh (CcAudioBackend *self)
{
  self->refreshing = FALSE;
  g_clear_pointer (&self->state.outputs, g_ptr_array_unref);
  g_clear_pointer (&self->state.inputs, g_ptr_array_unref);
  self->state.available = self->info_ok;
  if (self->info_ok)
    {
      self->state.outputs = g_steal_pointer (&self->new_outputs);
      self->state.inputs = g_steal_pointer (&self->new_inputs);
      mark_default (self->state.outputs, self->default_sink);
      mark_default (self->state.inputs, self->default_source);
    }
  else
    {
      self->state.outputs = device_array ();
      self->state.inputs = device_array ();
    }
  self->recording = self->new_recording;
  drop_gathered (self);
  changed (self);
  if (self->again)
    {
      self->again = FALSE;
      cc_audio_backend_refresh (self);
    }
}

static void
answered (CcAudioBackend *self)
{
  if (--self->answers_left == 0)
    finish_refresh (self);
}

static void
on_server_info (pa_context *context, const pa_server_info *info, void *user_data)
{
  CcAudioBackend *self = user_data;

  /* A failed request also ends here, with no info. */
  if (info != NULL)
    {
      self->info_ok = TRUE;
      self->default_sink = g_strdup (info->default_sink_name);
      self->default_source = g_strdup (info->default_source_name);
    }
  answered (self);
}

static void
on_sink (pa_context *context, const pa_sink_info *info, int eol, void *user_data)
{
  CcAudioBackend *self = user_data;

  if (eol == 0)
    {
      if (info->name != NULL && info->name[0] != '\0')
        g_ptr_array_add (self->new_outputs, device_new (info->name, info->description, &info->volume, info->mute));
      return;
    }
  /* A failed list leaves no outputs, as the Python's empty answer did. */
  if (eol < 0)
    g_ptr_array_set_size (self->new_outputs, 0);
  answered (self);
}

/* A source that only records what a sound card plays, not a microphone. */
static gboolean
is_monitor (const pa_source_info *info)
{
  return g_str_has_suffix (info->name, ".monitor") || info->monitor_of_sink != PA_INVALID_INDEX;
}

static void
on_source (pa_context *context, const pa_source_info *info, int eol, void *user_data)
{
  CcAudioBackend *self = user_data;

  if (eol == 0)
    {
      if (info->name != NULL && info->name[0] != '\0' && !is_monitor (info))
        g_ptr_array_add (self->new_inputs, device_new (info->name, info->description, &info->volume, info->mute));
      return;
    }
  if (eol < 0)
    g_ptr_array_set_size (self->new_inputs, 0);
  answered (self);
}

/* Whether this recording stream is an application's, not a level meter of the sound settings. */
static gboolean
records (const pa_source_output_info *info)
{
  const char *application = pa_proplist_gets (info->proplist, "application.id");
  const char *monitor = pa_proplist_gets (info->proplist, "stream.monitor");
  const char *media = pa_proplist_gets (info->proplist, "media.name");

  if (g_strcmp0 (application, "org.PulseAudio.pavucontrol") == 0)
    return FALSE;
  if (g_strcmp0 (monitor, "true") == 0 || (media != NULL && g_str_has_prefix (media, "Peak detect")))
    return FALSE;
  return TRUE;
}

static void
on_source_output (pa_context *context, const pa_source_output_info *info, int eol, void *user_data)
{
  CcAudioBackend *self = user_data;

  if (eol == 0)
    {
      if (records (info))
        self->new_recording = TRUE;
      return;
    }
  if (eol < 0)
    self->new_recording = FALSE;
  answered (self);
}

void
cc_audio_backend_refresh (CcAudioBackend *self)
{
  g_return_if_fail (CC_IS_AUDIO_BACKEND (self));
  /* Not connected: the state already says unavailable, and the connection refreshes once it is up. */
  if (!context_ready (self))
    return;
  if (self->refreshing)
    {
      self->again = TRUE;
      return;
    }
  self->refreshing = TRUE;
  self->info_ok = FALSE;
  self->new_recording = FALSE;
  drop_gathered (self);
  self->new_outputs = device_array ();
  self->new_inputs = device_array ();
  /* The server answers in order; each list ends with its own last call. */
  self->answers_left = 4;
  /* A request that could not be started counts as a failed answer. */
  if (!unref_op (pa_context_get_server_info (self->context, on_server_info, self)))
    answered (self);
  if (!unref_op (pa_context_get_sink_info_list (self->context, on_sink, self)))
    answered (self);
  if (!unref_op (pa_context_get_source_info_list (self->context, on_source, self)))
    answered (self);
  if (!unref_op (pa_context_get_source_output_info_list (self->context, on_source_output, self)))
    answered (self);
}

static gboolean
refresh_now (gpointer user_data)
{
  CcAudioBackend *self = user_data;

  self->refresh_id = 0;
  cc_audio_backend_refresh (self);
  return G_SOURCE_REMOVE;
}

static void
schedule_refresh (CcAudioBackend *self)
{
  if (self->refresh_id == 0)
    self->refresh_id = g_timeout_add (CC_AUDIO_REFRESH_DELAY_MS, refresh_now, self);
}

/* `pactl subscribe` printed lines with "sink", "source", "server" or "card", which also matched "sink-input" and
 * "source-output": the same facilities are subscribed here. */
#define SUBSCRIPTION                                                                                                   \
  (PA_SUBSCRIPTION_MASK_SINK | PA_SUBSCRIPTION_MASK_SOURCE | PA_SUBSCRIPTION_MASK_SINK_INPUT                         \
   | PA_SUBSCRIPTION_MASK_SOURCE_OUTPUT | PA_SUBSCRIPTION_MASK_SERVER | PA_SUBSCRIPTION_MASK_CARD)

static void
on_event (pa_context *context, pa_subscription_event_type_t type, uint32_t index, void *user_data)
{
  schedule_refresh (user_data);
}

/* ---- the connection ---- */

/* Drops the context: its callbacks first, so that disconnecting (which cancels the pending operations) calls none. */
static void
drop_context (CcAudioBackend *self)
{
  if (self->context == NULL)
    return;
  pa_context_set_state_callback (self->context, NULL, NULL);
  pa_context_set_subscribe_callback (self->context, NULL, NULL);
  pa_context_disconnect (self->context);
  pa_context_unref (self->context);
  self->context = NULL;
}

static gboolean
reconnect (gpointer user_data)
{
  CcAudioBackend *self = user_data;

  self->reconnect_id = 0;
  connect_server (self);
  return G_SOURCE_REMOVE;
}

/* The server is gone (or was never there): nothing to show, and another try in a moment. The dead context stays until
 * then, since this may run inside its own callback. */
static void
lost (CcAudioBackend *self)
{
  if (self->reconnect_id != 0)
    return;
  self->reconnect_id = g_timeout_add_seconds (CC_AUDIO_RESUBSCRIBE_SECONDS, reconnect, self);
  /* Its pending operations will never answer. */
  self->refreshing = FALSE;
  self->again = FALSE;
  drop_gathered (self);
  for (int kind = OUTPUT; kind <= INPUT; kind++)
    {
      self->volume[kind].busy = FALSE;
      self->volume[kind].pending = FALSE;
      g_clear_pointer (&self->volume[kind].name, g_free);
    }
  if (self->refresh_id != 0)
    g_source_remove (self->refresh_id);
  self->refresh_id = 0;
  g_clear_pointer (&self->state.outputs, g_ptr_array_unref);
  g_clear_pointer (&self->state.inputs, g_ptr_array_unref);
  self->state.outputs = device_array ();
  self->state.inputs = device_array ();
  self->state.available = FALSE;
  self->recording = FALSE;
  changed (self);
}

static void
on_state (pa_context *context, void *user_data)
{
  CcAudioBackend *self = user_data;

  switch (pa_context_get_state (context))
    {
    case PA_CONTEXT_READY:
      pa_context_set_subscribe_callback (context, on_event, self);
      unref_op (pa_context_subscribe (context, SUBSCRIPTION, NULL, NULL));
      cc_audio_backend_refresh (self);
      break;
    case PA_CONTEXT_FAILED:
    case PA_CONTEXT_TERMINATED:
      g_info ("Sound server: %s", pa_strerror (pa_context_errno (context)));
      lost (self);
      break;
    default:
      break;
    }
}

static void
connect_server (CcAudioBackend *self)
{
  pa_proplist *props = pa_proplist_new ();

  drop_context (self);
  pa_proplist_sets (props, PA_PROP_APPLICATION_NAME, "CaramOS Control Center");
  pa_proplist_sets (props, PA_PROP_APPLICATION_ID, "net.vietnamlinuxfamily.caramos.ControlCenter");
  pa_proplist_sets (props, PA_PROP_APPLICATION_ICON_NAME, "multimedia-volume-control");
  self->context = pa_context_new_with_proplist (pa_glib_mainloop_get_api (self->mainloop), NULL, props);
  pa_proplist_free (props);
  if (self->context == NULL)
    {
      lost (self);
      return;
    }
  pa_context_set_state_callback (self->context, on_state, self);
  /* No autospawn: a missing server is waited for, never started from the panel. No NOFAIL: lost() tries again. */
  if (pa_context_connect (self->context, NULL, PA_CONTEXT_NOAUTOSPAWN, NULL) < 0)
    lost (self);
}

/* ---- the object ---- */

static void
cc_audio_backend_dispose (GObject *object)
{
  CcAudioBackend *self = CC_AUDIO_BACKEND (object);

  drop_context (self);
  if (self->reconnect_id != 0)
    g_source_remove (self->reconnect_id);
  self->reconnect_id = 0;
  if (self->refresh_id != 0)
    g_source_remove (self->refresh_id);
  self->refresh_id = 0;
  g_clear_pointer (&self->mainloop, pa_glib_mainloop_free);
  G_OBJECT_CLASS (cc_audio_backend_parent_class)->dispose (object);
}

static void
cc_audio_backend_finalize (GObject *object)
{
  CcAudioBackend *self = CC_AUDIO_BACKEND (object);

  drop_gathered (self);
  g_clear_pointer (&self->state.outputs, g_ptr_array_unref);
  g_clear_pointer (&self->state.inputs, g_ptr_array_unref);
  for (int kind = OUTPUT; kind <= INPUT; kind++)
    g_free (self->volume[kind].name);
  G_OBJECT_CLASS (cc_audio_backend_parent_class)->finalize (object);
}

static void
cc_audio_backend_class_init (CcAudioBackendClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_audio_backend_dispose;
  G_OBJECT_CLASS (klass)->finalize = cc_audio_backend_finalize;
  signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 0);
}

static void
cc_audio_backend_init (CcAudioBackend *self)
{
  self->state.outputs = device_array ();
  self->state.inputs = device_array ();
  self->mainloop = pa_glib_mainloop_new (NULL);
  connect_server (self);
}

CcAudioBackend *
cc_audio_backend_new (void)
{
  return g_object_new (CC_TYPE_AUDIO_BACKEND, NULL);
}

const CcAudioState *
cc_audio_backend_state (CcAudioBackend *self)
{
  return &self->state;
}

gboolean
cc_audio_backend_recording (CcAudioBackend *self)
{
  return self->recording;
}

gboolean
cc_audio_backend_reconnecting (CcAudioBackend *self)
{
  return self->reconnect_id != 0;
}

/* ---- changing ---- */

static int
kind_index (const char *kind)
{
  return g_strcmp0 (kind, "output") == 0 ? OUTPUT : INPUT;
}

/* After `pactl set-default-sink` and the mute toggle the Python refreshed, whether the call worked or not. */
static void
on_done_refresh (pa_context *context, int success, void *user_data)
{
  schedule_refresh (user_data);
}

static void send_volume (CcAudioBackend *self, int kind);

static void
volume_done (CcAudioBackend *self, int kind)
{
  self->volume[kind].busy = FALSE;
  if (self->volume[kind].pending)
    send_volume (self, kind);
}

static void
on_output_volume_set (pa_context *context, int success, void *user_data)
{
  volume_done (user_data, OUTPUT);
}

static void
on_input_volume_set (pa_context *context, int success, void *user_data)
{
  volume_done (user_data, INPUT);
}

/* The volume of `pactl set-sink-volume NAME N%`: N cut to whole volume steps, the same on every channel the device
 * has (pactl reads the device first for its channel count, as here). */
static pa_volume_t
percent_volume (double fraction)
{
  /* Python's round() goes to the even number at a half (12.5 -> 12); nearbyint does too, round() would not. */
  double percent = nearbyint (CLAMP (fraction, 0.0, 1.0) * 100);

  return (pa_volume_t) (percent * (double) PA_VOLUME_NORM / 100);
}

static void
on_output_for_volume (pa_context *context, const pa_sink_info *info, int eol, void *user_data)
{
  CcAudioBackend *self = user_data;
  pa_cvolume volume;

  if (eol < 0)
    volume_done (self, OUTPUT);
  if (eol != 0)
    return;
  pa_cvolume_set (&volume, info->channel_map.channels, percent_volume (self->volume[OUTPUT].sending));
  if (!unref_op (pa_context_set_sink_volume_by_name (context, info->name, &volume, on_output_volume_set, self)))
    volume_done (self, OUTPUT);
}

static void
on_input_for_volume (pa_context *context, const pa_source_info *info, int eol, void *user_data)
{
  CcAudioBackend *self = user_data;
  pa_cvolume volume;

  if (eol < 0)
    volume_done (self, INPUT);
  if (eol != 0)
    return;
  pa_cvolume_set (&volume, info->channel_map.channels, percent_volume (self->volume[INPUT].sending));
  if (!unref_op (pa_context_set_source_volume_by_name (context, info->name, &volume, on_input_volume_set, self)))
    volume_done (self, INPUT);
}

/* Sends the newest value; a newer one waits in the slot until this one is done. */
static void
send_volume (CcAudioBackend *self, int kind)
{
  VolumeSlot *slot = &self->volume[kind];
  gboolean started;

  slot->pending = FALSE;
  slot->busy = TRUE;
  slot->sending = slot->fraction;
  if (kind == OUTPUT)
    started = unref_op (pa_context_get_sink_info_by_name (self->context, slot->name, on_output_for_volume, self));
  else
    started = unref_op (pa_context_get_source_info_by_name (self->context, slot->name, on_input_for_volume, self));
  /* Not sent: the next value may try again. */
  if (!started)
    slot->busy = FALSE;
}

void
cc_audio_backend_set_volume (CcAudioBackend *self, const char *kind, double fraction)
{
  CcAudioDevice *device = cc_audio_state_device (&self->state, kind);
  VolumeSlot *slot = &self->volume[kind_index (kind)];

  if (device == NULL || !context_ready (self))
    return;
  device->volume = fraction;
  g_free (slot->name);
  slot->name = g_strdup (device->name);
  slot->fraction = fraction;
  slot->pending = TRUE;
  if (!slot->busy)
    send_volume (self, kind_index (kind));
}

static void
on_output_for_mute (pa_context *context, const pa_sink_info *info, int eol, void *user_data)
{
  if (eol < 0)
    schedule_refresh (user_data);
  if (eol == 0 && !unref_op (pa_context_set_sink_mute_by_name (context, info->name, !info->mute, on_done_refresh,
                                                                user_data)))
    schedule_refresh (user_data);
}

static void
on_input_for_mute (pa_context *context, const pa_source_info *info, int eol, void *user_data)
{
  if (eol < 0)
    schedule_refresh (user_data);
  if (eol == 0 && !unref_op (pa_context_set_source_mute_by_name (context, info->name, !info->mute, on_done_refresh,
                                                                  user_data)))
    schedule_refresh (user_data);
}

void
cc_audio_backend_toggle_mute (CcAudioBackend *self, const char *kind)
{
  CcAudioDevice *device = cc_audio_state_device (&self->state, kind);
  gboolean started;

  if (device == NULL || !context_ready (self))
    return;
  device->muted = !device->muted;
  /* `pactl set-sink-mute NAME toggle` flips what the server has, which may differ from what the state showed. */
  if (kind_index (kind) == OUTPUT)
    started = unref_op (pa_context_get_sink_info_by_name (self->context, device->name, on_output_for_mute, self));
  else
    started = unref_op (pa_context_get_source_info_by_name (self->context, device->name, on_input_for_mute, self));
  /* As a failed pactl did: the refresh shows what the server really has. */
  if (!started)
    schedule_refresh (self);
  changed (self);
}

void
cc_audio_backend_set_default (CcAudioBackend *self, const char *kind, const char *name)
{
  gboolean started;

  if (name == NULL || !context_ready (self))
    return;
  if (kind_index (kind) == OUTPUT)
    started = unref_op (pa_context_set_default_sink (self->context, name, on_done_refresh, self));
  else
    started = unref_op (pa_context_set_default_source (self->context, name, on_done_refresh, self));
  if (!started)
    schedule_refresh (self);
}
