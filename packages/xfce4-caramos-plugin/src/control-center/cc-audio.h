/*
 * CaramOS Control Center for the Xfce panel: sound output and input.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The sound server (PipeWire's pipewire-pulse on CaramOS) through libpulse on the GLib main loop. The Python Control
 * Center asked `pactl -f json` and followed `pactl subscribe`; this asks the same things with the library calls that
 * pactl makes, so the devices, the defaults, the volumes and the mutes are the same. Every call is asynchronous. The
 * object emits "changed" when the state changes (server events are gathered for CC_AUDIO_REFRESH_DELAY_MS); when the
 * server goes away the state is unavailable and the object connects again every CC_AUDIO_RESUBSCRIBE_SECONDS.
 *
 * "changed" is often emitted from inside libpulse's dispatch on the GLib main loop (a server answer, a lost
 * connection): a handler must never drop the last reference to the object. Unref it from an idle callback instead.
 */

#ifndef CC_AUDIO_H
#define CC_AUDIO_H

#include <glib-object.h>

#define CC_AUDIO_NORM 65536 /* PulseAudio's 100 % */
#define CC_AUDIO_REFRESH_DELAY_MS 120
#define CC_AUDIO_RESUBSCRIBE_SECONDS 3

typedef struct
{
  char *name;
  char *description;
  double volume; /* 1.0 is 100 % */
  gboolean muted;
  gboolean is_default;
} CcAudioDevice;

typedef struct
{
  gboolean available;
  GPtrArray *outputs; /* of CcAudioDevice, owned, never NULL */
  GPtrArray *inputs;  /* of CcAudioDevice, owned, never NULL; monitors of sound cards are left out */
} CcAudioState;

/* The default device of KIND ("output", anything else is an input), else the first one; NULL when there is none. */
CcAudioDevice *cc_audio_state_device (const CcAudioState *state, const char *kind);

#define CC_TYPE_AUDIO_BACKEND (cc_audio_backend_get_type ())
G_DECLARE_FINAL_TYPE (CcAudioBackend, cc_audio_backend, CC, AUDIO_BACKEND, GObject)

CcAudioBackend *cc_audio_backend_new (void);

/* Owned by the object; valid until the next "changed". */
const CcAudioState *cc_audio_backend_state (CcAudioBackend *self);

/* TRUE while an application (not a level meter of the sound settings) records: the panel shows the microphone. */
gboolean cc_audio_backend_recording (CcAudioBackend *self);

/* TRUE while the object waits to connect to the sound server again (the tests read it). */
gboolean cc_audio_backend_reconnecting (CcAudioBackend *self);

/* Reads the state again now ("changed" follows when the server answers). */
void cc_audio_backend_refresh (CcAudioBackend *self);

/* Sets the default device's volume (0 to 1) on every channel; while a slider is dragged, only the newest value is sent
 * next. */
void cc_audio_backend_set_volume (CcAudioBackend *self, const char *kind, double fraction);

/* Mutes or unmutes the default device; the state shows the change at once. */
void cc_audio_backend_toggle_mute (CcAudioBackend *self, const char *kind);

/* Makes the device NAME the default output or input. */
void cc_audio_backend_set_default (CcAudioBackend *self, const char *kind, const char *name);

#endif
