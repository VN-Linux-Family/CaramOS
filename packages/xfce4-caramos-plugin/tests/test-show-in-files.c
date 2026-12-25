/* caramos-show-in-files: "Show in folder" goes to Files, not to the Thunar that Xfce starts in every session.
 *
 * The program is the real one (../src/caramos-show-in-files), on a session bus of its own; Files and Thunar are
 * stand-ins here that write down what they are asked. */
#include <signal.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include <gio/gio.h>
#include <glib/gstdio.h>

#define PROGRAM "../src/caramos-show-in-files"
#define NAME "org.freedesktop.FileManager1"
#define PATH "/org/freedesktop/FileManager1"
#define URI "file:///home/an/T%E1%BA%A3i%20v%E1%BB%81/b%C3%A1o%20c%C3%A1o.pdf"

static const gchar XML[] =
  "<node><interface name='" NAME "'><method name='ShowItems'><arg type='as' direction='in'/>"
  "<arg type='s' direction='in'/></method></interface></node>";

typedef struct
{
  GDBusConnection *bus;
  GString *asked;
} Manager;

static gchar *home;
static GPid helper;

static void
spin (guint ms)
{
  GMainLoop *loop = g_main_loop_new (NULL, FALSE);

  g_timeout_add_once (ms, (GSourceOnceFunc) g_main_loop_quit, loop);
  g_main_loop_run (loop);
  g_main_loop_unref (loop);
}

static void
on_call (GDBusConnection *bus, const gchar *sender, const gchar *path, const gchar *interface, const gchar *method,
         GVariant *arguments, GDBusMethodInvocation *call, gpointer data)
{
  gchar *text = g_variant_print (arguments, FALSE);

  g_string_append_printf (((Manager *) data)->asked, "%s%s", method, text);
  g_free (text);
  g_dbus_method_invocation_return_value (call, NULL);
}

static const GDBusInterfaceVTable CALLS = { .method_call = on_call };

static GDBusConnection *
connection (void)
{
  GError *error = NULL;
  GDBusConnection *bus = g_dbus_connection_new_for_address_sync (
    g_getenv ("DBUS_SESSION_BUS_ADDRESS"),
    G_DBUS_CONNECTION_FLAGS_AUTHENTICATION_CLIENT | G_DBUS_CONNECTION_FLAGS_MESSAGE_BUS_CONNECTION, NULL, NULL, &error);

  g_assert_no_error (error);
  return bus;
}

static void
offer (Manager *m)
{
  static GDBusNodeInfo *node;

  if (node == NULL)
    node = g_dbus_node_info_new_for_xml (XML, NULL);
  g_dbus_connection_register_object (m->bus, PATH, node->interfaces[0], &CALLS, m, NULL, NULL);
}

static Manager *
manager (const gchar *own_name, gboolean offers)
{
  Manager *m = g_new0 (Manager, 1);

  m->bus = connection ();
  m->asked = g_string_new (NULL);
  if (offers)
    offer (m);
  g_bus_own_name_on_connection (m->bus, own_name, G_BUS_NAME_OWNER_FLAGS_NONE, NULL, NULL, NULL, NULL);
  /* both take the name for "show in folder" as well, when it is free */
  g_bus_own_name_on_connection (m->bus, NAME, G_BUS_NAME_OWNER_FLAGS_NONE, NULL, NULL, NULL, NULL);
  spin (100);
  return m;
}

static void
gone (Manager *m)
{
  g_dbus_connection_close_sync (m->bus, NULL, NULL);
  g_object_unref (m->bus);
  g_string_free (m->asked, TRUE);
  g_free (m);
}

static GPid
start (void)
{
  gchar *argv[] = { PROGRAM, NULL };
  GError *error = NULL;
  GPid pid;

  g_spawn_async (NULL, argv, NULL, G_SPAWN_DO_NOT_REAP_CHILD, NULL, NULL, &pid, &error);
  g_assert_no_error (error);
  spin (400);
  return pid;
}

static void
shown (GObject *source, GAsyncResult *result, gpointer data)
{
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_finish (G_DBUS_CONNECTION (source), result, &error);

  g_assert_no_error (error);
  g_variant_unref (reply);
  *(gboolean *) data = TRUE;
}

/* What a browser does. */
static void
show (void)
{
  GDBusConnection *bus = connection ();
  const gchar *uris[] = { URI, NULL };
  gboolean done = FALSE;

  g_dbus_connection_call (bus, NAME, PATH, NAME, "ShowItems", g_variant_new ("(^ass)", uris, "id_TIME7"), NULL,
                          G_DBUS_CALL_FLAGS_NONE, 8000, NULL, shown, &done);
  while (!done)
    g_main_context_iteration (NULL, TRUE);
  g_object_unref (bus);
}

static void
end (void)
{
  kill (helper, SIGTERM);
  waitpid (helper, NULL, 0);
}

#define ASKED "ShowItems(['" URI "'], 'id_TIME7')"

static void
test_files_not_thunar (void)
{
  Manager *thunar, *files;

  helper = start ();
  thunar = manager ("org.xfce.FileManager", TRUE);
  files = manager ("org.Nemo", TRUE);
  show ();
  g_assert_cmpstr (files->asked->str, ==, ASKED);
  g_assert_cmpstr (thunar->asked->str, ==, "");
  gone (files);
  gone (thunar);
  end ();
}

static gboolean
offer_late (gpointer data)
{
  offer (data);
  return G_SOURCE_REMOVE;
}

/* The call starts Files, which has its name before it can answer. */
static void
test_files_still_starting (void)
{
  Manager *files;

  helper = start ();
  files = manager ("org.Nemo", FALSE);
  g_timeout_add (500, offer_late, files);
  show ();
  g_assert_cmpstr (files->asked->str, ==, ASKED);
  gone (files);
  end ();
}

static void
test_without_files (void)
{
  Manager *thunar;

  helper = start ();
  thunar = manager ("org.xfce.FileManager", TRUE);
  show ();
  g_assert_cmpstr (thunar->asked->str, ==, ASKED);
  gone (thunar);
  end ();
}

static void
folders_open_with (const gchar *id)
{
  gchar *list = g_build_filename (home, "config", "mimeapps.list", NULL);
  gchar *text = g_strdup_printf ("[Default Applications]\ninode/directory=%s\n", id);

  g_file_set_contents (list, text, -1, NULL);
  g_free (text);
  g_free (list);
}

static void
test_thunar_chosen (void)
{
  Manager *thunar, *files;

  folders_open_with ("thunar.desktop");
  helper = start ();
  thunar = manager ("org.xfce.FileManager", TRUE);
  files = manager ("org.Nemo", TRUE);
  show ();
  g_assert_cmpstr (thunar->asked->str, ==, ASKED);
  g_assert_cmpstr (files->asked->str, ==, "");
  gone (files);
  gone (thunar);
  end ();
  folders_open_with ("nemo.desktop");
}

/* A second one, or a session where somebody has the name already. */
static void
test_leaves_when_taken (void)
{
  Manager *thunar = manager ("org.xfce.FileManager", TRUE);
  GPid pid = start ();

  g_assert_cmpint (waitpid (pid, NULL, WNOHANG), ==, pid);
  gone (thunar);
}

/* The shell of Xsession starts it and becomes the session; at logout nothing stays. */
static void
test_ends_with_the_session (void)
{
  gchar *argv[] = { "sh", "-c", PROGRAM " & exec sleep 1", NULL };
  GDBusConnection *bus = connection ();
  GVariant *reply;
  gboolean owned;
  GPid session;

  g_spawn_async (NULL, argv, NULL, G_SPAWN_SEARCH_PATH | G_SPAWN_DO_NOT_REAP_CHILD, NULL, NULL, &session, NULL);
  for (guint i = 0; i < 2; i++)
    {
      spin (i == 0 ? 500 : 1000);
      reply = g_dbus_connection_call_sync (bus, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                           "NameHasOwner", g_variant_new ("(s)", NAME), NULL, 0, -1, NULL, NULL);
      g_variant_get (reply, "(b)", &owned);
      g_assert_cmpint (owned, ==, i == 0);
      g_variant_unref (reply);
    }
  waitpid (session, NULL, 0);
  g_object_unref (bus);
}

int
main (int argc, char **argv)
{
  /* static: also the session of the last test, a fork that ends by itself, still holds them for LeakSanitizer */
  static GTestDBus *bus;
  static gchar *data, *apps, *config;
  int status;

  g_test_init (&argc, &argv, NULL);
  home = g_dir_make_tmp ("caramos-show-in-files-XXXXXX", NULL);
  data = g_build_filename (home, "data", NULL);
  apps = g_build_filename (data, "applications", NULL);
  config = g_build_filename (home, "config", NULL);
  g_mkdir_with_parents (apps, 0700);
  g_mkdir_with_parents (config, 0700);
  for (guint i = 0; i < 2; i++)
    {
      gchar *file = g_build_filename (apps, i == 0 ? "nemo.desktop" : "thunar.desktop", NULL);

      g_file_set_contents (file, "[Desktop Entry]\nType=Application\nName=F\nExec=true %U\nMimeType=inode/directory;\n",
                           -1, NULL);
      g_free (file);
    }
  folders_open_with ("nemo.desktop");
  g_setenv ("XDG_DATA_HOME", data, TRUE);
  g_setenv ("XDG_CONFIG_HOME", config, TRUE);
  g_setenv ("XDG_CONFIG_DIRS", config, TRUE);
  g_setenv ("XDG_DATA_DIRS", config, TRUE);
  g_unsetenv ("DISPLAY");
  bus = g_test_dbus_new (G_TEST_DBUS_NONE);
  g_test_dbus_up (bus);
  g_test_add_func ("/show-in-files/files-not-thunar", test_files_not_thunar);
  g_test_add_func ("/show-in-files/files-still-starting", test_files_still_starting);
  g_test_add_func ("/show-in-files/without-files", test_without_files);
  g_test_add_func ("/show-in-files/thunar-chosen", test_thunar_chosen);
  g_test_add_func ("/show-in-files/leaves-when-taken", test_leaves_when_taken);
  g_test_add_func ("/show-in-files/ends-with-the-session", test_ends_with_the_session);
  status = g_test_run ();
  g_test_dbus_stop (bus);
  for (const gchar *const *name = (const gchar *[]) { "data/applications/nemo.desktop", "data/applications/thunar.desktop",
         "data/applications", "data", "config/mimeapps.list", "config", ".", NULL }; *name != NULL; name++)
    {
      gchar *path = g_build_filename (home, g_str_equal (*name, ".") ? NULL : *name, NULL);

      g_remove (path);
      g_free (path);
    }
  return status;
}
