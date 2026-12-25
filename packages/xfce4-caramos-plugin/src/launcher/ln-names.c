/* Vietnamese names for the apps and folders without one (ln-names.h). */
#include "ln-names.h"

#include <string.h>

/* Sorted by id, bytewise (bsearch). Apps by desktop id; the Xfce menu's folders (libgarcon-common's .directory
 * files) by the file's name without .directory. The apps: the ones of CaramOS Xfce 1.5.4 whose .desktop has no
 * Name[vi] (xfce4-settings, blueman, the GNOME tools whose translations Ubuntu moved to language packs, which garcon
 * does not read...), and the other Xfce settings, which may lose theirs the same way. The names say what a
 * Vietnamese user calls the thing, as the CaramOS look on Cinnamon does where the same setting exists ("Giao diện",
 * "Bàn phím", "Ổ đĩa"). The words are for the search, also of an app that has a Vietnamese name of its own: Linux
 * Mint 27 gives one to most of them. */
static const LnName NAMES[] = {
  { "blueman-adapters.desktop", "Bộ thu phát Bluetooth", "bluetooth adapter" },
  { "blueman-manager.desktop", "Bluetooth", "thiết bị kết nối tai nghe loa chuột" },
  { "ccsm.desktop", "Hiệu ứng Compiz", "compiz hiệu ứng cửa sổ" },
  { "com.github.hluk.copyq.desktop", NULL, "lịch sử sao chép dán clipboard" },
  { "gufw.desktop", "Tường lửa", "firewall ufw chặn cổng mạng" },
  { "io.github.celluloid_player.Celluloid.desktop", NULL, "xem phim video nhạc" },
  { "kbd-layout-viewer5.desktop", "Xem bố cục bàn phím", "kiểu bàn phím layout" },
  { "light-locker-settings.desktop", "Khóa màn hình", "khóa máy mật khẩu" },
  { "menulibre.desktop", "Sửa menu", "chỉnh menu ứng dụng" },
  { "mintreport.desktop", NULL, "giới thiệu thông tin máy phiên bản cấu hình" },
  { "mintsysadm-settings-user.desktop", NULL, "đổi mật khẩu tài khoản người dùng" },
  { "nm-connection-editor.desktop", "Kết nối mạng", "mạng wifi vpn địa chỉ ip dns" },
  { "onboard.desktop", "Bàn phím ảo", "bàn phím trên màn hình" },
  { "org.bluesabre.Mugshot.desktop", "Thông tin cá nhân", "tài khoản ảnh đại diện họ tên" },
  { "org.fcitx.fcitx5-migrator.desktop", "Chuyển cài đặt sang Fcitx 5", "bộ gõ" },
  { "org.flameshot.Flameshot.desktop", NULL, "chụp màn hình ảnh" },
  { "org.gnome.Calculator.desktop", "Máy tính", "tính toán cộng trừ nhân chia" },
  { "org.gnome.Calendar.desktop", "Lịch", "ngày tháng sự kiện" },
  { "org.gnome.DiskUtility.desktop", "Ổ đĩa", "phân vùng định dạng usb ổ cứng" },
  { "org.gnome.FileRoller.desktop", "Nén và giải nén", "zip rar nén tệp" },
  { "org.gnome.baobab.desktop", "Dung lượng ổ đĩa", "dung lượng trống thư mục nặng" },
  { "org.gnome.font-viewer.desktop", "Phông chữ", "font chữ cài phông" },
  { "org.gnome.seahorse.Application.desktop", "Mật khẩu và khóa", "mật khẩu khóa chứng chỉ" },
  { "org.pulseaudio.pavucontrol.desktop", "Âm thanh", "âm lượng loa mic tai nghe" },
  { "org.x.clockenstein.Calendar.desktop", "Lịch", "ngày tháng sự kiện" },
  { "org.x.unfold.desktop", "Nén và giải nén", "zip rar nén tệp" },
  { "org.xfce.Catfish.desktop", "Tìm tệp", "tìm kiếm tệp thư mục" },
  { "panel-preferences.desktop", "Thanh tác vụ", "panel thanh công cụ" },
  { "pavucontrol.desktop", "Âm thanh", "âm lượng loa mic tai nghe" },
  { "simple-scan.desktop", "Quét tài liệu", "máy quét scan" },
  { "system-config-printer.desktop", "Máy in", "in ấn máy in" },
  { "thunar-volman-settings.desktop", "USB và ổ đĩa rời", "ổ đĩa rời usb thẻ nhớ tự mở" },
  { "timeshift-gtk.desktop", NULL, "sao lưu khôi phục hệ thống" },
  { "xfce-accessories", "Phụ kiện", NULL },
  { "xfce-backdrop-settings.desktop", "Màn hình nền", "hình nền biểu tượng màn hình nền" },
  { "xfce-development", "Lập trình", NULL },
  { "xfce-display-settings.desktop", "Màn hình", "độ phân giải màn hình phụ máy chiếu" },
  { "xfce-education", "Giáo dục", NULL },
  { "xfce-games", "Trò chơi", NULL },
  { "xfce-graphics", "Đồ họa", NULL },
  { "xfce-hardware", "Phần cứng", NULL },
  { "xfce-keyboard-settings.desktop", "Bàn phím", "phím tắt bàn phím" },
  { "xfce-mouse-settings.desktop", "Chuột và bàn di", "chuột bàn di touchpad con trỏ" },
  { "xfce-multimedia", "Âm thanh và video", NULL },
  { "xfce-network", "Internet", NULL },
  { "xfce-office", "Văn phòng", NULL },
  { "xfce-other", "Khác", NULL },
  { "xfce-personal", "Cá nhân", NULL },
  { "xfce-science", "Khoa học", NULL },
  { "xfce-screensavers", "Bảo vệ màn hình", NULL },
  { "xfce-session-settings.desktop", "Phiên và khởi động", "ứng dụng tự chạy khởi động" },
  { "xfce-settings", "Cài đặt", NULL },
  { "xfce-settings-manager.desktop", "Cài đặt hệ thống", "cài đặt" },
  { "xfce-system", "Hệ thống", NULL },
  { "xfce-ui-settings.desktop", "Giao diện", "chủ đề biểu tượng phông chữ sáng tối" },
  { "xfce-wm-settings.desktop", "Quản lý cửa sổ", "cửa sổ" },
  { "xfce-wmtweaks-settings.desktop", "Tinh chỉnh cửa sổ", "cửa sổ hiệu ứng" },
  { "xfce-workspaces-settings.desktop", "Không gian làm việc", "màn hình ảo" },
  { "xfce4-accessibility-settings.desktop", "Trợ năng", "trợ năng phóng to chữ lớn" },
  { "xfce4-appfinder.desktop", "Tìm ứng dụng", "tìm chạy lệnh" },
  { "xfce4-color-settings.desktop", "Hồ sơ màu", "màu sắc màn hình" },
  { "xfce4-mime-settings.desktop", "Ứng dụng mặc định", "mở bằng mặc định" },
  { "xfce4-notifyd-config.desktop", "Thông báo", "thông báo" },
  { "xfce4-power-manager-settings.desktop", "Điện năng", "pin nguồn tiết kiệm điện ngủ" },
  { "xfce4-settings-editor.desktop", "Cài đặt nâng cao", "sửa cài đặt xfconf" },
  { "xfce4-terminal.desktop", "Dòng lệnh", "terminal lệnh" },
};

static int
compare (const void *key, const void *entry)
{
  return strcmp (key, ((const LnName *) entry)->id);
}

gboolean
ln_names_wanted (void)
{
  const char *const *names = g_get_language_names ();
  const char *first = names != NULL ? names[0] : NULL;

  if (first == NULL || strncmp (first, "vi", 2) != 0)
    return FALSE;
  return first[2] == '\0' || first[2] == '_' || first[2] == '.' || first[2] == '@';
}

const LnName *
ln_names_all (guint *n)
{
  *n = G_N_ELEMENTS (NAMES);
  return NAMES;
}

const LnName *
ln_names_lookup (const char *id)
{
  if (id == NULL)
    return NULL;
  return bsearch (id, NAMES, G_N_ELEMENTS (NAMES), sizeof NAMES[0], compare);
}

/* Whether PATH is the person's own copy of a packaged file and NAME, its Name, is not the package's: the person renamed
 * the app. The menu editor ("Sửa menu") writes such a name into Name and Name[vi_VN], an editor often into Name alone. */
static gboolean
renamed_by_the_person (const char *path, const char *name)
{
  const char *own = g_get_user_data_dir ();
  gsize length = strlen (own);

  if (strncmp (path, own, length) != 0 || path[length] != '/')
    return FALSE;
  for (const char *const *dir = g_get_system_data_dirs (); *dir != NULL; dir++)
    {
      g_autofree char *packaged = g_strconcat (*dir, path + length, NULL);
      g_autofree char *theirs = NULL;
      g_autoptr (GKeyFile) file = g_key_file_new ();

      if (!g_key_file_load_from_file (file, packaged, G_KEY_FILE_NONE, NULL))
        continue;
      theirs = g_key_file_get_string (file, "Desktop Entry", "Name", NULL);
      return g_strcmp0 (theirs != NULL ? g_strstrip (theirs) : NULL, name) != 0;
    }
  return FALSE;
}

const LnName *
ln_names_for (const char *id, const char *path)
{
  static const char *const keys[] = { "Name[vi]", "Name[vi_VN]" };
  const LnName *entry;
  g_autoptr (GKeyFile) file = NULL;
  g_autofree char *name = NULL;

  if (!ln_names_wanted ())
    return NULL;
  entry = ln_names_lookup (id);
  if (entry == NULL || path == NULL)
    return entry;
  file = g_key_file_new ();
  if (!g_key_file_load_from_file (file, path, G_KEY_FILE_NONE, NULL))
    return entry;
  name = g_key_file_get_string (file, "Desktop Entry", "Name", NULL);
  if (name != NULL && renamed_by_the_person (path, g_strstrip (name)))
    return NULL;
  /* A Name[vi] of its own wins, unless it only repeats the English (xfdesktop's Name[vi]=Desktop). */
  for (guint i = 0; i < G_N_ELEMENTS (keys); i++)
    {
      g_autofree char *vi = g_key_file_get_string (file, "Desktop Entry", keys[i], NULL);

      if (vi != NULL && g_strcmp0 (g_strstrip (vi), name != NULL ? g_strstrip (name) : NULL) != 0)
        return NULL;
    }
  return entry;
}
