/*
 * CaramOS Control Center for the Xfce panel: tests of the sound and network backends.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Each test runs in a subprocess. Sound: without a server (PULSE_SERVER points nowhere), and, when pulseaudio is
 * installed (the developers' container; not on Launchpad, where these parts skip), against a private pulseaudio with
 * null sinks and a null source, which pactl changes from outside as a user would. Network: a private dbus-daemon as
 * the system bus without NetworkManager. VPN: a small fake nmcli first on PATH, which logs its arguments. No display
 * is needed.
 */

#include <gio/gio.h>
#include <glib/gstdio.h>
#include <math.h>
#include <signal.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/wait.h>

#include "cc-audio.h"
#include "cc-network.h"

/* ---- environment ---- */

static char *tmp_root;

static void
remove_tree (const char *path)
{
  GDir *dir = g_dir_open (path, 0, NULL);
  const char *name;

  if (dir != NULL)
    {
      while ((name = g_dir_read_name (dir)) != NULL)
        {
          char *child = g_build_filename (path, name, NULL);

          remove_tree (child);
          g_free (child);
        }
      g_dir_close (dir);
    }
  g_remove (path);
}

static void
die_with_parent (gpointer data)
{
  prctl (PR_SET_PDEATHSIG, SIGTERM);
}

/* A folder of the test's own, which is also HOME. */
static void
make_root (void)
{
  GError *error = NULL;

  tmp_root = g_dir_make_tmp ("cc-media-XXXXXX", &error);
  g_assert_no_error (error);
  g_setenv ("HOME", tmp_root, TRUE);
}

static void
drop_root (void)
{
  remove_tree (tmp_root);
  g_clear_pointer (&tmp_root, g_free);
}

/* Runs the main loop until EXPR holds (FALSE after 8 s). */
#define WAIT(expr) \
  ({ \
    gint64 end_ = g_get_monotonic_time () + 30 * G_USEC_PER_SEC; \
    while (!(expr) && g_get_monotonic_time () < end_) \
      { \
        g_main_context_iteration (NULL, FALSE); \
        g_usleep (2000); \
      } \
    (expr) ? TRUE : FALSE; \
  })

static void
pump (guint ms)
{
  gint64 end = g_get_monotonic_time () + ms * 1000;

  while (g_get_monotonic_time () < end)
    {
      while (g_main_context_iteration (NULL, FALSE))
        ;
      g_usleep (2000);
    }
}

static void
count_changes (gpointer instance, int *counter)
{
  (*counter)++;
}

static void
stop_child (GPid pid)
{
  kill (pid, SIGTERM);
  waitpid (pid, NULL, 0);
  g_spawn_close_pid (pid);
}

/* ---- a private sound server ---- */

static GPid pulse_pid;

/* pulseaudio, and pactl and parec (pulseaudio-utils) to talk to it. */
static gboolean
have_pulse (void)
{
  static const char *const programs[] = { "pulseaudio", "pactl", "parec" };

  for (guint i = 0; i < G_N_ELEMENTS (programs); i++)
    {
      char *path = g_find_program_in_path (programs[i]);

      if (path == NULL)
        return FALSE;
      g_free (path);
    }
  return TRUE;
}

/* Starts pulseaudio with sinks "a" (Alpha) and "b" (Beta) and a source "mic" (Microphone), and points libpulse and
 * pactl at it. FALSE when pulseaudio or its tools are not installed. */
static gboolean
start_pulse (void)
{
  GError *error = NULL;
  char *run, *socket, *conf, *protocol, *server;
  gboolean ready;

  if (!have_pulse ())
    return FALSE;
  run = g_build_filename (tmp_root, "run", NULL);
  g_mkdir (run, 0700);
  g_setenv ("XDG_RUNTIME_DIR", run, TRUE);
  /* pactl must never start a server of its own when ours is down. */
  conf = g_build_filename (tmp_root, "client.conf", NULL);
  g_file_set_contents (conf, "autospawn = no\n", -1, &error);
  g_assert_no_error (error);
  g_setenv ("PULSE_CLIENTCONFIG", conf, TRUE);
  socket = g_build_filename (tmp_root, "pulse", NULL);
  protocol = g_strdup_printf ("--load=module-native-protocol-unix socket=%s auth-anonymous=1", socket);
  {
    /* The devices first and the socket last: once the socket is there, the devices are too. */
    char *argv[] = { (char *) "pulseaudio", (char *) "-n", (char *) "--daemonize=no", (char *) "--exit-idle-time=-1",
                     (char *) "--use-pid-file=no", (char *) "--realtime=no", (char *) "--high-priority=no",
                     (char *) "--log-target=stderr", (char *) "--log-level=error",
                     (char *) "--load=module-null-sink sink_name=a sink_properties=device.description=Alpha",
                     (char *) "--load=module-null-sink sink_name=b sink_properties=device.description=Beta",
                     (char *) "--load=module-null-source source_name=mic description=Microphone",
                     protocol, NULL };

    g_spawn_async (NULL, argv, NULL,
                   G_SPAWN_SEARCH_PATH | G_SPAWN_DO_NOT_REAP_CHILD | G_SPAWN_STDOUT_TO_DEV_NULL
                       | G_SPAWN_STDERR_TO_DEV_NULL,
                   die_with_parent, NULL, &pulse_pid, &error);
  }
  g_assert_no_error (error);
  ready = WAIT (g_file_test (socket, G_FILE_TEST_EXISTS));
  g_assert_true (ready);
  server = g_strdup_printf ("unix:%s", socket);
  g_setenv ("PULSE_SERVER", server, TRUE);
  g_free (server);
  g_free (protocol);
  g_free (socket);
  g_free (conf);
  g_free (run);
  return TRUE;
}

static void
stop_pulse (void)
{
  stop_child (pulse_pid);
  pulse_pid = 0;
}

/* What pactl prints for ARGS (it must succeed). */
static char *
pactl (const char *args)
{
  GError *error = NULL;
  char *command = g_strdup_printf ("pactl %s", args);
  char *out = NULL;
  int status = 0;

  g_spawn_command_line_sync (command, &out, NULL, &status, &error);
  g_assert_no_error (error);
  g_assert_true (g_spawn_check_wait_status (status, NULL));
  g_free (command);
  return out;
}

static gboolean
pactl_says (const char *args, const char *text)
{
  char *out = pactl (args);
  gboolean found = strstr (out, text) != NULL;

  if (!found)
    g_test_message ("pactl %s: %s", args, out);
  g_free (out);
  return found;
}

static CcAudioDevice *
find_device (GPtrArray *devices, const char *name)
{
  for (guint i = 0; i < devices->len; i++)
    {
      CcAudioDevice *device = g_ptr_array_index (devices, i);

      if (g_strcmp0 (device->name, name) == 0)
        return device;
    }
  return NULL;
}

static const char *
default_name (CcAudioBackend *audio, const char *kind)
{
  CcAudioDevice *device = cc_audio_state_device (cc_audio_backend_state (audio), kind);

  return device != NULL ? device->name : "";
}

static double
default_volume (CcAudioBackend *audio, const char *kind)
{
  return cc_audio_state_device (cc_audio_backend_state (audio), kind)->volume;
}

/* All of start_pulse's devices are in the state. */
static gboolean
devices_loaded (CcAudioBackend *audio)
{
  const CcAudioState *state = cc_audio_backend_state (audio);

  return state->available && state->outputs->len == 2 && state->inputs->len == 1;
}

/* ---- sound ---- */

static CcAudioDevice *
device_new (const char *name, gboolean is_default)
{
  CcAudioDevice *device = g_new0 (CcAudioDevice, 1);

  device->name = g_strdup (name);
  device->is_default = is_default;
  return device;
}

static void
device_free (CcAudioDevice *device)
{
  g_free (device->name);
  g_free (device);
}

/* The default device, else the first, else none (AudioState.device). */
static void
test_audio_state_device (void)
{
  CcAudioState state = { TRUE, g_ptr_array_new_with_free_func ((GDestroyNotify) device_free),
                         g_ptr_array_new_with_free_func ((GDestroyNotify) device_free) };

  g_assert_null (cc_audio_state_device (&state, "output"));
  g_assert_null (cc_audio_state_device (&state, "input"));
  g_ptr_array_add (state.outputs, device_new ("speakers", FALSE));
  g_assert_cmpstr (cc_audio_state_device (&state, "output")->name, ==, "speakers");
  g_ptr_array_add (state.outputs, device_new ("headset", TRUE));
  g_assert_cmpstr (cc_audio_state_device (&state, "output")->name, ==, "headset");
  g_assert_null (cc_audio_state_device (&state, "input"));
  g_ptr_array_add (state.inputs, device_new ("mic", FALSE));
  g_assert_cmpstr (cc_audio_state_device (&state, "input")->name, ==, "mic");
  g_assert_cmpstr (cc_audio_state_device (&state, "anything else")->name, ==, "mic");
  g_ptr_array_unref (state.outputs);
  g_ptr_array_unref (state.inputs);
}

static void
body_audio_without_server (void)
{
  CcAudioBackend *audio;
  const CcAudioState *state;
  int changes = 0;

  make_root ();
  g_setenv ("PULSE_SERVER", "unix:/nonexistent", TRUE);
  audio = cc_audio_backend_new ();
  g_signal_connect (audio, "changed", G_CALLBACK (count_changes), &changes);
  g_assert_true (WAIT (cc_audio_backend_reconnecting (audio)));
  state = cc_audio_backend_state (audio);
  g_assert_false (state->available);
  g_assert_cmpuint (state->outputs->len, ==, 0);
  g_assert_cmpuint (state->inputs->len, ==, 0);
  g_assert_null (cc_audio_state_device (state, "output"));
  g_assert_false (cc_audio_backend_recording (audio));
  /* Nothing to change: no calls, no crash. */
  cc_audio_backend_set_volume (audio, "output", 0.5);
  cc_audio_backend_toggle_mute (audio, "input");
  cc_audio_backend_set_default (audio, "output", "a");
  cc_audio_backend_refresh (audio);
  /* It tries again, fails again and waits again. */
  pump (CC_AUDIO_RESUBSCRIBE_SECONDS * 1000 + 500);
  g_assert_true (cc_audio_backend_reconnecting (audio));
  g_assert_false (cc_audio_backend_state (audio)->available);
  g_object_unref (audio);
  pump (50);
  drop_root ();
}

static GPid
start_recorder (const char *property)
{
  GError *error = NULL;
  char *argv[] = { (char *) "parec", (char *) "-d", (char *) "mic", (char *) property, NULL };
  GPid pid;

  g_spawn_async (NULL, argv, NULL,
                 G_SPAWN_SEARCH_PATH | G_SPAWN_DO_NOT_REAP_CHILD | G_SPAWN_STDOUT_TO_DEV_NULL
                     | G_SPAWN_STDERR_TO_DEV_NULL,
                 die_with_parent, NULL, &pid, &error);
  g_assert_no_error (error);
  return pid;
}

static void
body_audio_server (void)
{
  CcAudioBackend *audio;
  const CcAudioState *state;
  CcAudioDevice *device;
  GPid recorder;
  int changes = 0, before;

  make_root ();
  if (!start_pulse ())
    {
      drop_root ();
      g_test_skip ("pulseaudio is not installed");
      return;
    }
  audio = cc_audio_backend_new ();
  g_signal_connect (audio, "changed", G_CALLBACK (count_changes), &changes);
  /* Every device of start_pulse, and no monitor among the inputs. */
  g_assert_true (WAIT (devices_loaded (audio)));
  g_assert_false (cc_audio_backend_reconnecting (audio));

  /* The devices, as `pactl -f json list sinks/sources` gave them: monitors left out, descriptions, the defaults. */
  state = cc_audio_backend_state (audio);
  g_assert_cmpuint (state->outputs->len, ==, 2);
  device = g_ptr_array_index (state->outputs, 0);
  g_assert_cmpstr (device->name, ==, "a");
  g_assert_cmpstr (device->description, ==, "Alpha");
  g_assert_true (device->is_default);
  g_assert_cmpfloat (device->volume, ==, 1.0);
  g_assert_false (device->muted);
  device = g_ptr_array_index (state->outputs, 1);
  g_assert_cmpstr (device->name, ==, "b");
  g_assert_cmpstr (device->description, ==, "Beta");
  g_assert_false (device->is_default);
  g_assert_cmpuint (state->inputs->len, ==, 1);
  device = g_ptr_array_index (state->inputs, 0);
  g_assert_cmpstr (device->name, ==, "mic");
  g_assert_cmpstr (device->description, ==, "Microphone");
  g_assert_true (device->is_default);
  g_assert_false (cc_audio_backend_recording (audio));

  /* set_volume = `pactl set-sink-volume a 50%`: every channel gets the value. */
  before = changes;
  cc_audio_backend_set_volume (audio, "output", 0.5);
  g_assert_cmpfloat (default_volume (audio, "output"), ==, 0.5);
  g_assert_true (WAIT (pactl_says ("get-sink-volume a", "front-left: 32768 /  50%")));
  g_assert_true (pactl_says ("get-sink-volume a", "front-right: 32768 /  50%"));
  g_assert_true (WAIT (changes > before));
  g_assert_cmpfloat (default_volume (audio, "output"), ==, 0.5);
  /* Rounded to a percent, cut to whole steps as pactl does (33 % = 21626.88), and held between 0 and 100 %. */
  cc_audio_backend_set_volume (audio, "output", 0.333);
  g_assert_true (WAIT (pactl_says ("get-sink-volume a", "front-left: 21626 /  33%")));
  /* A half goes to the even percent, as Python's round(): 12.5 % is 12 % (7864.32), not 13 %. */
  cc_audio_backend_set_volume (audio, "output", 0.125);
  g_assert_true (WAIT (pactl_says ("get-sink-volume a", "front-left: 7864 /  12%")));
  cc_audio_backend_set_volume (audio, "output", 1.7);
  g_assert_true (WAIT (pactl_says ("get-sink-volume a", "front-left: 65536 / 100%")));
  /* While one value is on its way, only the newest of the next ones is sent. */
  cc_audio_backend_set_volume (audio, "output", 0.1);
  cc_audio_backend_set_volume (audio, "output", 0.2);
  cc_audio_backend_set_volume (audio, "output", 0.3);
  g_assert_true (WAIT (pactl_says ("get-sink-volume a", "front-left: 19660 /  30%")));
  g_assert_true (WAIT (fabs (default_volume (audio, "output") - 0.29998) < 0.0001));
  /* The input too (`pactl set-source-volume`). */
  cc_audio_backend_set_volume (audio, "input", 0.25);
  g_assert_true (WAIT (pactl_says ("get-source-volume mic", "front-right: 16384 /  25%")));

  /* toggle_mute shows at once, then the server has it. */
  before = changes;
  cc_audio_backend_toggle_mute (audio, "output");
  g_assert_cmpint (changes, ==, before + 1);
  g_assert_true (cc_audio_state_device (cc_audio_backend_state (audio), "output")->muted);
  g_assert_true (WAIT (pactl_says ("get-sink-mute a", "Mute: yes")));
  pump (CC_AUDIO_REFRESH_DELAY_MS * 3);
  g_assert_true (cc_audio_state_device (cc_audio_backend_state (audio), "output")->muted);
  cc_audio_backend_toggle_mute (audio, "output");
  g_assert_true (WAIT (pactl_says ("get-sink-mute a", "Mute: no")));
  cc_audio_backend_toggle_mute (audio, "input");
  g_assert_true (WAIT (pactl_says ("get-source-mute mic", "Mute: yes")));

  /* set_default = `pactl set-default-sink b`. */
  cc_audio_backend_set_default (audio, "output", "b");
  g_assert_true (WAIT (g_strcmp0 (default_name (audio, "output"), "b") == 0));
  g_assert_true (pactl_says ("get-default-sink", "b"));
  g_assert_false (find_device (cc_audio_backend_state (audio)->outputs, "a")->is_default);

  /* A change from outside (another program, the volume keys) comes in as "changed". */
  before = changes;
  g_free (pactl ("set-sink-volume b 40%"));
  g_assert_true (WAIT (changes > before
                       && fabs (find_device (cc_audio_backend_state (audio)->outputs, "b")->volume - 0.4) < 0.0001));
  before = changes;
  g_free (pactl ("set-default-sink a"));
  g_assert_true (WAIT (changes > before && g_strcmp0 (default_name (audio, "output"), "a") == 0));

  /* An application records: the microphone shows; a level meter of the sound settings does not count. */
  recorder = start_recorder ("--client-name=recorder");
  g_assert_true (WAIT (cc_audio_backend_recording (audio)));
  stop_child (recorder);
  g_assert_true (WAIT (!cc_audio_backend_recording (audio)));
  recorder = start_recorder ("--property=application.id=org.PulseAudio.pavucontrol");
  g_assert_true (WAIT (pactl_says ("list short source-outputs", "\t")));
  pump (CC_AUDIO_REFRESH_DELAY_MS * 4);
  g_assert_false (cc_audio_backend_recording (audio));
  stop_child (recorder);

  /* The server goes away: unavailable, then back once it returns. */
  stop_pulse ();
  g_assert_true (WAIT (!cc_audio_backend_state (audio)->available && cc_audio_backend_reconnecting (audio)));
  g_assert_cmpuint (cc_audio_backend_state (audio)->outputs->len, ==, 0);
  g_assert_true (start_pulse ());
  g_assert_true (WAIT (devices_loaded (audio)));

  g_object_unref (audio);
  pump (50);
  stop_pulse ();
  drop_root ();
}

/* Disposed with calls in flight, a gathered refresh pending, or the reconnect timer running: no callback may touch it
 * afterwards (ASan catches one that does). */
static void
body_audio_dispose_pending (void)
{
  CcAudioBackend *audio;

  make_root ();
  if (!start_pulse ())
    {
      drop_root ();
      g_test_skip ("pulseaudio is not installed");
      return;
    }
  /* 1. Still connecting. */
  g_object_unref (cc_audio_backend_new ());
  pump (300);

  /* 2. A refresh in flight. */
  audio = cc_audio_backend_new ();
  g_assert_true (WAIT (cc_audio_backend_state (audio)->available));
  cc_audio_backend_refresh (audio);
  g_object_unref (audio);
  pump (300);

  /* 3. Changes in flight. */
  audio = cc_audio_backend_new ();
  g_assert_true (WAIT (cc_audio_backend_state (audio)->available));
  cc_audio_backend_set_volume (audio, "output", 0.4);
  cc_audio_backend_set_volume (audio, "output", 0.6);
  cc_audio_backend_toggle_mute (audio, "output");
  cc_audio_backend_set_default (audio, "input", "mic");
  g_object_unref (audio);
  pump (300);

  /* 4. A server event gathered for the refresh delay. */
  audio = cc_audio_backend_new ();
  g_assert_true (WAIT (cc_audio_backend_state (audio)->available));
  g_free (pactl ("set-sink-volume a 20%"));
  pump (30);
  g_object_unref (audio);
  pump (CC_AUDIO_REFRESH_DELAY_MS * 3);

  /* 5. Waiting to connect again. */
  audio = cc_audio_backend_new ();
  g_assert_true (WAIT (cc_audio_backend_state (audio)->available));
  stop_pulse ();
  g_assert_true (WAIT (cc_audio_backend_reconnecting (audio)));
  g_object_unref (audio);
  pump (CC_AUDIO_RESUBSCRIBE_SECONDS * 1000 + 500);
  drop_root ();
}

/* ---- network ---- */

static char *bus_address;
static GPid bus_pid;

/* A private bus without NetworkManager, which the code under test finds as the system bus. */
static void
start_bus (void)
{
  GError *error = NULL;
  char *socket, *conf, *config_arg, *text;
  char *argv[] = { (char *) "dbus-daemon", (char *) "--nofork", (char *) "--print-address=1", NULL, NULL };
  int out_fd;
  GIOChannel *channel;

  socket = g_build_filename (tmp_root, "bus", NULL);
  conf = g_build_filename (tmp_root, "bus.conf", NULL);
  /* A session-type daemon: the system type wants the messagebus user. No service folder: nothing is activated. */
  text = g_strdup_printf ("<busconfig><type>session</type><listen>unix:path=%s</listen><auth>EXTERNAL</auth>"
                          "<policy context=\"default\"><allow send_destination=\"*\" eavesdrop=\"true\"/>"
                          "<allow eavesdrop=\"true\"/><allow own=\"*\"/></policy></busconfig>",
                          socket);
  g_file_set_contents (conf, text, -1, &error);
  g_assert_no_error (error);
  g_free (text);
  config_arg = g_strdup_printf ("--config-file=%s", conf);
  argv[3] = config_arg;
  g_spawn_async_with_pipes (NULL, argv, NULL,
                            G_SPAWN_SEARCH_PATH | G_SPAWN_DO_NOT_REAP_CHILD | G_SPAWN_STDERR_TO_DEV_NULL,
                            die_with_parent, NULL, &bus_pid, NULL, &out_fd, NULL, &error);
  g_assert_no_error (error);
  channel = g_io_channel_unix_new (out_fd);
  g_assert_cmpint (g_io_channel_read_line (channel, &bus_address, NULL, NULL, &error), ==, G_IO_STATUS_NORMAL);
  g_assert_no_error (error);
  g_io_channel_unref (channel);
  g_strstrip (bus_address);
  g_setenv ("DBUS_SYSTEM_BUS_ADDRESS", bus_address, TRUE);
  g_unsetenv ("DBUS_SESSION_BUS_ADDRESS");
  g_free (config_arg);
  g_free (conf);
  g_free (socket);
}

static void
stop_bus (void)
{
  stop_child (bus_pid);
  g_clear_pointer (&bus_address, g_free);
}

static void
body_network_without_nm (void)
{
  CcNetworkBackend *network;
  const CcNetworkState *state;
  CcWifiNetwork *wifi;
  int changes = 0;

  make_root ();
  start_bus ();
  network = cc_network_backend_new ();
  g_signal_connect (network, "changed", G_CALLBACK (count_changes), &changes);
  g_assert_true (WAIT (changes > 0));
  state = cc_network_backend_state (network);
  g_assert_false (state->available);
  g_assert_false (state->wifi_available);
  g_assert_cmpuint (state->wired->len, ==, 0);
  g_assert_cmpuint (state->wifi_networks->len, ==, 0);
  g_assert_cmpstr (state->primary_type, ==, "");
  /* Nothing to change. */
  g_assert_false (cc_network_backend_set_wifi_enabled (network, TRUE));
  g_assert_false (cc_network_backend_request_scan (network));
  wifi = cc_wifi_network_new ();
  g_assert_false (cc_network_backend_activate_wifi (network, wifi));
  cc_wifi_network_free (wifi);
  pump (CC_NETWORK_CHANGE_DELAY_MS * 2);
  g_object_unref (network);
  pump (100);
  stop_bus ();
  drop_root ();
}

/* No system bus at all: unavailable as well, without warnings. */
static void
body_network_without_bus (void)
{
  CcNetworkBackend *network;

  make_root ();
  {
    char *address = g_strdup_printf ("unix:path=%s/nothing", tmp_root);

    g_setenv ("DBUS_SYSTEM_BUS_ADDRESS", address, TRUE);
    g_free (address);
  }
  network = cc_network_backend_new ();
  pump (500);
  g_assert_false (cc_network_backend_state (network)->available);
  g_assert_false (cc_network_backend_set_wifi_enabled (network, FALSE));
  g_object_unref (network);
  pump (50);
  drop_root ();
}

static void
body_network_dispose_pending (void)
{
  make_root ();
  start_bus ();
  /* Disposed while the client is still being made. */
  g_object_unref (cc_network_backend_new ());
  pump (500);
  stop_bus ();
  drop_root ();
}

/* ---- a new network is told ---- */

#define NM "org.freedesktop.NetworkManager"
#define NM_PATH "/org/freedesktop/NetworkManager"

/* A NetworkManager with one Wi-Fi card and the profiles that the test gives it, and the notices that are shown. */
static GDBusConnection *nm_bus;
static GPtrArray *nm_profiles; /* what GetSettings of Settings/1, Settings/2 ... answers */
static guint nm_state, nm_active; /* the card's state; the number of the profile it uses, 0 for none */
static GString *told;

static GVariant *
nm_active_path (void)
{
  return g_variant_new_object_path (nm_active > 0 ? NM_PATH "/ActiveConnection/1" : "/");
}

static void
nm_call (GDBusConnection *bus, const char *sender, const char *path, const char *interface, const char *method,
         GVariant *arguments, GDBusMethodInvocation *call, gpointer data)
{
  if (g_str_equal (method, "Notify"))
    {
      const char *summary;

      g_variant_get_child (arguments, 3, "&s", &summary);
      g_string_append_printf (told, "%s;", summary);
      g_dbus_method_invocation_return_value (call, g_variant_new ("(u)", 1));
    }
  else if (g_str_equal (method, "GetSettings"))
    g_dbus_method_invocation_return_value (
      call, g_variant_new_tuple ((GVariant *[]) { g_ptr_array_index (nm_profiles, atoi (strrchr (path, '/') + 1) - 1) }, 1));
  else
    g_dbus_method_invocation_return_value (
      call,
      g_variant_new_parsed (
        "({objectpath '/org/freedesktop/NetworkManager': {'org.freedesktop.NetworkManager': "
        "  {'Devices': <[objectpath '/org/freedesktop/NetworkManager/Devices/1']>,"
        "   'AllDevices': <[objectpath '/org/freedesktop/NetworkManager/Devices/1']>,"
        "   'ActiveConnections': <@ao []>, 'State': <uint32 20>, 'Version': <'1.46.0'>, 'WirelessEnabled': <true>}},"
        " '/org/freedesktop/NetworkManager/Settings': {'org.freedesktop.NetworkManager.Settings':"
        "  {'Connections': <@ao []>, 'CanModify': <true>}},"
        " '/org/freedesktop/NetworkManager/Devices/1': {'org.freedesktop.NetworkManager.Device':"
        "  {'Interface': <'wlan0'>, 'DeviceType': <uint32 2>, 'State': <uint32 30>, 'Managed': <true>,"
        "   'ActiveConnection': <objectpath '/'>}, 'org.freedesktop.NetworkManager.Device.Wireless': {'Mode': <uint32 2>}}},)"));
}

static void
nm_register (const char *path, const char *xml)
{
  static const GDBusInterfaceVTable calls = { .method_call = nm_call };
  GError *error = NULL;
  GDBusNodeInfo *node = g_dbus_node_info_new_for_xml (xml, &error);

  g_assert_no_error (error);
  g_dbus_connection_register_object (nm_bus, path, node->interfaces[0], &calls, NULL, NULL, &error);
  g_assert_no_error (error);
  g_dbus_node_info_unref (node);
}

static void
nm_changed (const char *path, const char *interface, GVariant *changed)
{
  g_dbus_connection_emit_signal (nm_bus, NULL, path, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                 g_variant_new ("(s@a{sv}as)", interface, changed, NULL), NULL);
}

static void
nm_added (const char *path, const char *interface, GVariant *properties)
{
  g_dbus_connection_emit_signal (nm_bus, NULL, "/org/freedesktop", "org.freedesktop.DBus.ObjectManager",
                                 "InterfacesAdded", g_variant_new ("(o@a{sa{sv}})", path,
                                   g_variant_new_parsed ("{%s: %@a{sv}}", interface, properties)), NULL);
}

/* A profile is made. Its number. */
static guint
nm_profile (const char *name, const char *mode, guint64 used)
{
  GVariantBuilder paths;
  char *uuid = g_strdup_printf ("11111111-2222-3333-4444-%012u", nm_profiles->len + 1);
  char *path = g_strdup_printf (NM_PATH "/Settings/%u", nm_profiles->len + 1);
  GVariant *ssid = g_variant_new_fixed_array (G_VARIANT_TYPE_BYTE, name, strlen (name), 1);

  g_ptr_array_add (nm_profiles, g_variant_ref_sink (g_variant_new_parsed (
    "{'connection': {'id': <%s>, 'uuid': <%s>, 'type': <'802-11-wireless'>, 'timestamp': <%t>},"
    " '802-11-wireless': {'ssid': <%@ay>, 'mode': <%s>}}", name, uuid, used, ssid, mode)));
  nm_register (path, "<node><interface name='" NM ".Settings.Connection'><method name='GetSettings'>"
                     "<arg type='a{sa{sv}}' direction='out'/></method></interface></node>");
  nm_added (path, NM ".Settings.Connection", g_variant_new_parsed ("{'Unsaved': <false>, 'Flags': <uint32 0>}"));
  g_variant_builder_init (&paths, G_VARIANT_TYPE ("ao"));
  for (guint i = 1; i <= nm_profiles->len; i++)
    {
      char *one = g_strdup_printf (NM_PATH "/Settings/%u", i);

      g_variant_builder_add (&paths, "o", one);
      g_free (one);
    }
  nm_changed (NM_PATH "/Settings", NM ".Settings",
              g_variant_new_parsed ("{'Connections': <%@ao>}", g_variant_builder_end (&paths)));
  g_free (path);
  g_free (uuid);
  pump (100);
  return nm_profiles->len;
}

/* The card connects with a profile, or leaves (0). What was told by then. */
static const char *
nm_connect (guint profile)
{
  g_string_truncate (told, 0);
  nm_active = profile;
  nm_state = profile > 0 ? 100 : 30;
  if (profile > 0)
    {
      char *path = g_strdup_printf (NM_PATH "/Settings/%u", profile);
      char *uuid = g_strdup_printf ("11111111-2222-3333-4444-%012u", profile);
      GVariant *about = g_variant_lookup_value (g_ptr_array_index (nm_profiles, profile - 1), "connection", NULL);
      const char *id;

      g_assert_true (g_variant_lookup (about, "id", "&s", &id));
      nm_added (NM_PATH "/ActiveConnection/1", NM ".Connection.Active", g_variant_new_parsed (
        "{'Connection': <%o>, 'Id': <%s>, 'Uuid': <%s>, 'Type': <'802-11-wireless'>, 'State': <uint32 2>,"
        " 'Devices': <[objectpath '/org/freedesktop/NetworkManager/Devices/1']>}", path, id, uuid));
      g_variant_unref (about);
      g_free (uuid);
      g_free (path);
    }
  else
    g_dbus_connection_emit_signal (nm_bus, NULL, "/org/freedesktop", "org.freedesktop.DBus.ObjectManager",
                                   "InterfacesRemoved", g_variant_new_parsed (
                                     "(objectpath '/org/freedesktop/NetworkManager/ActiveConnection/1',"
                                     " ['org.freedesktop.NetworkManager.Connection.Active'])"), NULL);
  nm_changed (NM_PATH "/Devices/1", NM ".Device", g_variant_new_parsed (
    "{'State': <%u>, 'StateReason': <(%u, uint32 0)>, 'ActiveConnection': <%@o>}", nm_state, nm_state,
    nm_active_path ()));
  pump (CC_NETWORK_CHANGE_DELAY_MS + 250);
  return told->str;
}

/* nm-applet's key, as CaramOS Xfce has it. */
static GSettings *
applet_settings (void)
{
  char *file = g_build_filename (tmp_root, "a.gschema.xml", NULL);
  char *argv[] = { (char *) "glib-compile-schemas", tmp_root, NULL };
  GError *error = NULL;
  int status;

  g_file_set_contents (file, "<schemalist><schema id='org.gnome.nm-applet' path='/org/gnome/nm-applet/'>"
                       "<key name='disable-connected-notifications' type='b'><default>true</default></key>"
                       "</schema></schemalist>", -1, &error);
  g_assert_no_error (error);
  g_spawn_sync (NULL, argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, NULL, &status, &error);
  g_assert_no_error (error);
  g_assert_cmpint (status, ==, 0);
  g_setenv ("GSETTINGS_SCHEMA_DIR", tmp_root, TRUE);
  g_setenv ("GSETTINGS_BACKEND", "memory", TRUE);
  g_free (file);
  return g_settings_new ("org.gnome.nm-applet");
}

static void
body_network_new_is_told (void)
{
  CcNetworkBackend *network;
  GSettings *applet;
  GError *error = NULL;
  guint cafe, home, own, other;

  make_root ();
  start_bus ();
  g_setenv ("DBUS_SESSION_BUS_ADDRESS", bus_address, TRUE);
  g_setenv ("LC_ALL", "C.UTF-8", TRUE);
  applet = applet_settings ();
  told = g_string_new (NULL);
  nm_profiles = g_ptr_array_new_with_free_func ((GDestroyNotify) g_variant_unref);
  nm_bus = g_dbus_connection_new_for_address_sync (
    bus_address, G_DBUS_CONNECTION_FLAGS_AUTHENTICATION_CLIENT | G_DBUS_CONNECTION_FLAGS_MESSAGE_BUS_CONNECTION, NULL,
    NULL, &error);
  g_assert_no_error (error);
  nm_register ("/org/freedesktop", "<node><interface name='org.freedesktop.DBus.ObjectManager'>"
               "<method name='GetManagedObjects'><arg type='a{oa{sa{sv}}}' direction='out'/></method></interface></node>");
  nm_register ("/org/freedesktop/Notifications", "<node><interface name='org.freedesktop.Notifications'>"
               "<method name='Notify'><arg type='s' direction='in'/><arg type='u' direction='in'/>"
               "<arg type='s' direction='in'/><arg type='s' direction='in'/><arg type='s' direction='in'/>"
               "<arg type='as' direction='in'/><arg type='a{sv}' direction='in'/><arg type='i' direction='in'/>"
               "<arg type='u' direction='out'/></method></interface></node>");
  g_bus_own_name_on_connection (nm_bus, NM, G_BUS_NAME_OWNER_FLAGS_NONE, NULL, NULL, NULL, NULL);
  g_bus_own_name_on_connection (nm_bus, "org.freedesktop.Notifications", G_BUS_NAME_OWNER_FLAGS_NONE, NULL, NULL,
                                NULL, NULL);
  pump (100);
  network = cc_network_backend_new ();
  g_assert_true (WAIT (cc_network_backend_state (network)->wifi_available));

  /* The first connection to a new network; not its later ones. */
  cafe = nm_profile ("Quán cà phê", "infrastructure", 0);
  g_assert_cmpstr (nm_connect (cafe), ==, "Connected to Wi-Fi “Quán cà phê”;");
  g_assert_cmpstr (nm_connect (0), ==, "");
  g_assert_cmpstr (nm_connect (cafe), ==, "");
  nm_connect (0);
  /* One that had a connection before; this computer's own hotspot. */
  home = nm_profile ("Nhà", "infrastructure", 1766600000);
  g_assert_cmpstr (nm_connect (home), ==, "");
  nm_connect (0);
  own = nm_profile ("Điểm phát", "ap", 0);
  g_assert_cmpstr (nm_connect (own), ==, "");
  nm_connect (0);
  /* nm-applet tells it itself; the person wants no such notice ("Don't show this message again"). */
  g_settings_set_boolean (applet, "disable-connected-notifications", FALSE);
  other = nm_profile ("Khách sạn", "infrastructure", 0);
  g_assert_cmpstr (nm_connect (other), ==, "");
  nm_connect (0);
  g_settings_set_boolean (applet, "disable-connected-notifications", TRUE);
  other = nm_profile ("Sân bay", "infrastructure", 0);
  g_assert_cmpstr (nm_connect (other), ==, "");

  g_object_unref (network);
  pump (100);
  g_object_unref (applet);
  g_dbus_connection_close_sync (nm_bus, NULL, NULL);
  g_object_unref (nm_bus);
  g_ptr_array_unref (nm_profiles);
  g_string_free (told, TRUE);
  stop_bus ();
  drop_root ();
}

/* ---- VPN ---- */

static char *nmcli_log;

/* A fake nmcli first on PATH (and nothing else there). It logs its arguments and answers as nmcli does; `connection
 * up uuid bad` fails. With SLOW it takes 300 ms. */
static void
fake_nmcli (gboolean slow)
{
  GError *error = NULL;
  char *bin = g_build_filename (tmp_root, "bin", NULL);
  char *script = g_build_filename (bin, "nmcli", NULL);
  char *text;

  nmcli_log = g_build_filename (tmp_root, "nmcli.log", NULL);
  text = g_strdup_printf ("#!/bin/sh\n"
                          "echo \"$*\" >> '%s'\n"
                          "%s"
                          "case \"$*\" in\n"
                          "  *--active*) printf 'u1:Office VPN:vpn\\nu3:Wired:802-3-ethernet\\n' ;;\n"
                          "  *'connection show'*) printf 'u1:Office VPN:vpn\\nu2:Home\\\\:WG:wireguard\\n"
                          "u3:Wired:802-3-ethernet\\nu4::vpn\\n' ;;\n"
                          "  'connection up uuid bad') echo '  Error: boom ' >&2; exit 4 ;;\n"
                          "esac\n",
                          nmcli_log, slow ? "/bin/sleep 0.3\n" : "");
  g_mkdir (bin, 0700);
  g_file_set_contents (script, text, -1, &error);
  g_assert_no_error (error);
  g_chmod (script, 0755);
  g_setenv ("PATH", bin, TRUE);
  g_free (text);
  g_free (script);
  g_free (bin);
}

/* The lines nmcli was called with. */
static char **
nmcli_calls (void)
{
  char *text = NULL;
  char **lines;

  if (!g_file_get_contents (nmcli_log, &text, NULL, NULL))
    return g_new0 (char *, 1);
  g_strchomp (text);
  lines = text[0] != '\0' ? g_strsplit (text, "\n", -1) : g_new0 (char *, 1);
  g_free (text);
  return lines;
}

static guint
nmcli_count (void)
{
  char **lines = nmcli_calls ();
  guint n = g_strv_length (lines);

  g_strfreev (lines);
  return n;
}

static const char *const SHOW = "-t --escape yes -f UUID,NAME,TYPE connection show";

static void
body_vpn_nmcli (void)
{
  CcVpnBackend *vpn;
  GPtrArray *profiles;
  CcVpnProfile *profile;
  char **calls;
  char *active_show = g_strdup_printf ("%s --active", SHOW);
  CcVpnProfile bad = { (char *) "bad", (char *) "Bad", (char *) "vpn", FALSE };
  int changes = 0, reads;
  guint before;

  make_root ();
  fake_nmcli (FALSE);
  vpn = cc_vpn_backend_new ();
  g_signal_connect (vpn, "changed", G_CALLBACK (count_changes), &changes);
  g_assert_false (cc_vpn_backend_loaded (vpn));
  g_assert_true (cc_vpn_backend_available (vpn));
  g_assert_cmpuint (cc_vpn_backend_profiles (vpn)->len, ==, 0);
  cc_vpn_backend_refresh (vpn);
  cc_vpn_backend_refresh (vpn); /* busy: nothing */
  g_assert_true (WAIT (changes == 1));
  pump (100);
  g_assert_cmpint (changes, ==, 1);
  g_assert_true (cc_vpn_backend_loaded (vpn));
  g_assert_true (cc_vpn_backend_available (vpn));
  g_assert_cmpstr (cc_vpn_backend_error (vpn), ==, "");
  /* The active ones first, then the saved ones: the Python's two calls, word for word. */
  calls = nmcli_calls ();
  g_assert_cmpuint (g_strv_length (calls), ==, 2);
  g_assert_cmpstr (calls[0], ==, active_show);
  g_assert_cmpstr (calls[1], ==, SHOW);
  g_strfreev (calls);
  profiles = cc_vpn_backend_profiles (vpn);
  g_assert_cmpuint (profiles->len, ==, 3);
  profile = g_ptr_array_index (profiles, 0);
  g_assert_cmpstr (profile->uuid, ==, "u1");
  g_assert_cmpstr (profile->name, ==, "Office VPN");
  g_assert_cmpstr (profile->kind, ==, "vpn");
  g_assert_true (profile->active);
  profile = g_ptr_array_index (profiles, 1);
  g_assert_cmpstr (profile->uuid, ==, "u2");
  g_assert_cmpstr (profile->name, ==, "Home:WG");
  g_assert_cmpstr (profile->kind, ==, "wireguard");
  g_assert_false (profile->active);
  profile = g_ptr_array_index (profiles, 2);
  g_assert_cmpstr (profile->name, ==, "VPN");

  /* Connect: `nmcli connection up uuid u2`, then a read now and one a second later. */
  /* Each read ends with "changed"; a step waits for its reads to end, since a read asked for while one runs is
   * dropped. */
  before = nmcli_count ();
  reads = changes;
  cc_vpn_backend_set_active (vpn, g_ptr_array_index (profiles, 1), TRUE);
  g_assert_true (WAIT (nmcli_count () >= before + 3));
  calls = nmcli_calls ();
  g_assert_cmpstr (calls[before], ==, "connection up uuid u2");
  g_assert_cmpstr (calls[before + 1], ==, active_show);
  g_assert_cmpstr (calls[before + 2], ==, SHOW);
  g_strfreev (calls);
  g_assert_true (WAIT (changes == reads + 2));
  pump (200);
  g_assert_cmpuint (nmcli_count (), ==, before + 5);

  /* Disconnect, and a failure: the read that follows ends with the error cleared again, as in the Python. */
  before = nmcli_count ();
  reads = changes;
  cc_vpn_backend_set_active (vpn, g_ptr_array_index (cc_vpn_backend_profiles (vpn), 0), FALSE);
  g_assert_true (WAIT (nmcli_count () >= before + 1));
  calls = nmcli_calls ();
  g_assert_cmpstr (calls[before], ==, "connection down uuid u1");
  g_strfreev (calls);
  g_assert_true (WAIT (changes == reads + 2));
  g_assert_cmpuint (nmcli_count (), ==, before + 5);
  before = nmcli_count ();
  reads = changes;
  cc_vpn_backend_set_active (vpn, &bad, TRUE);
  g_assert_true (WAIT (nmcli_count () >= before + 1));
  calls = nmcli_calls ();
  g_assert_cmpstr (calls[before], ==, "connection up uuid bad");
  g_strfreev (calls);
  g_assert_true (WAIT (changes == reads + 2));
  g_assert_cmpuint (nmcli_count (), ==, before + 5);
  g_assert_true (cc_vpn_backend_available (vpn));
  g_assert_cmpstr (cc_vpn_backend_error (vpn), ==, "");

  g_object_unref (vpn);
  g_free (active_show);
  g_clear_pointer (&nmcli_log, g_free);
  drop_root ();
}

/* nmcli missing (or failing): loaded, unavailable, and the Python's message. */
static void
body_vpn_without_nmcli (void)
{
  CcVpnBackend *vpn;
  char *empty;
  int changes = 0;

  make_root ();
  empty = g_build_filename (tmp_root, "empty", NULL);
  g_mkdir (empty, 0700);
  g_setenv ("PATH", empty, TRUE);
  vpn = cc_vpn_backend_new ();
  g_signal_connect (vpn, "changed", G_CALLBACK (count_changes), &changes);
  cc_vpn_backend_refresh (vpn);
  g_assert_cmpint (changes, ==, 0);
  g_assert_true (WAIT (changes == 1));
  g_assert_true (cc_vpn_backend_loaded (vpn));
  g_assert_false (cc_vpn_backend_available (vpn));
  g_assert_cmpstr (cc_vpn_backend_error (vpn), ==, "Could not read the VPN status");
  g_assert_cmpuint (cc_vpn_backend_profiles (vpn)->len, ==, 0);
  g_object_unref (vpn);
  g_free (empty);
  drop_root ();
}

static void
body_vpn_dispose_pending (void)
{
  CcVpnBackend *vpn;
  CcVpnProfile profile = { (char *) "u1", (char *) "Office VPN", (char *) "vpn", FALSE };

  make_root ();
  fake_nmcli (TRUE);
  /* A read in flight. */
  vpn = cc_vpn_backend_new ();
  cc_vpn_backend_refresh (vpn);
  g_object_unref (vpn);
  pump (900);
  /* A change in flight, then its second-later read. */
  vpn = cc_vpn_backend_new ();
  cc_vpn_backend_set_active (vpn, &profile, TRUE);
  pump (400);
  g_object_unref (vpn);
  pump (1500);
  g_clear_pointer (&nmcli_log, g_free);
  drop_root ();
}

/* ---- the tests ---- */

typedef void (*Body) (void);

static void
in_subprocess (gconstpointer data)
{
  if (g_test_subprocess ())
    {
      ((Body) data) ();
      return;
    }
  g_test_trap_subprocess (NULL, 90 * G_USEC_PER_SEC, G_TEST_SUBPROCESS_INHERIT_STDERR);
  g_test_trap_assert_passed ();
}

/* The same for a test that needs pulseaudio: skipped (and reported so) where it is not installed, as on Launchpad. */
static void
in_subprocess_with_pulse (gconstpointer data)
{
  if (!g_test_subprocess () && !have_pulse ())
    {
      g_test_skip ("pulseaudio is not installed");
      return;
    }
  in_subprocess (data);
}

int
main (int argc, char **argv)
{
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/media/audio-state-device", test_audio_state_device);
  g_test_add_data_func ("/media/audio-without-server", body_audio_without_server, in_subprocess);
  g_test_add_data_func ("/media/audio-server", body_audio_server, in_subprocess_with_pulse);
  g_test_add_data_func ("/media/audio-dispose-pending", body_audio_dispose_pending, in_subprocess_with_pulse);
  g_test_add_data_func ("/media/network-without-nm", body_network_without_nm, in_subprocess);
  g_test_add_data_func ("/media/network-without-bus", body_network_without_bus, in_subprocess);
  g_test_add_data_func ("/media/network-dispose-pending", body_network_dispose_pending, in_subprocess);
  g_test_add_data_func ("/media/network-new-is-told", body_network_new_is_told, in_subprocess);
  g_test_add_data_func ("/media/vpn-nmcli", body_vpn_nmcli, in_subprocess);
  g_test_add_data_func ("/media/vpn-without-nmcli", body_vpn_without_nmcli, in_subprocess);
  g_test_add_data_func ("/media/vpn-dispose-pending", body_vpn_dispose_pending, in_subprocess);
  return g_test_run ();
}
