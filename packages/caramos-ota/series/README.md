# What only one series gets

`series/<Ubuntu's code name>/usr/` is copied over the package's own files when the package is built for that series
(`debian/rules`). The package of any other series does not change.

- `resolute` (CaramOS 2.0, Mint 27): five symbolic icons that CaramOS's programs name and that neither
  Adwaita nor Mint's themes have there: `emblem-ok`, `emblem-synchronizing`, `emblem-documents`, `applications-internet` and
  `preferences-system-power`. They are in hicolor, where a theme looks last, so a theme that has the icon (CaramOS's own
  does) shows its own. Drawn for CaramOS, under the package's licence.

## The trial version

While `series/<Ubuntu's code name>/TRIAL` is here, a test build (`2.0.0~test2-0caramos1`) for that series is the trial version that people
install. Such a build of caramos-ota differs in three things, all from `debian/rules`:

- its update source is the test PPA (`caram-os-test`), so later test builds arrive by themselves;
- the file `usr/share/caramos-ota/trial` holds its number, and the system's information says "CaramOS 2.0.0 Cinnamon (bản dùng thử)";
- the daily count sends that number, so the site shows trial computers apart from the release without a change of its own.

`stamp_test_build.py --auto` then stamps every ISO, also when the changelog has the release's number already: without `~test` in it an
installed computer would take no later test build.

**From the trial version to the release**, without a new installation: the commit of the release deletes `TRIAL`. Its last test build
(`make upload-test` with the next number, which comes before the release anyway) brings the usual source, the main PPA, to every trial
computer, and from there it takes the release. `tools/release/upload.py` sends caramos-ota to the main PPA only when the file is gone.
That last test build has to stay on the test PPA for as long as trial computers that were switched off may come back.

## Lines

`series/<Ubuntu's code name>/append/` has the path of a file of the package with the lines that only that series' package
gets, at the end of the file.

- `resolute`: the Vietnamese names of CaramOS's own entries in the list of programs that start at login. The files are
  shared with CaramOS 1.x, where nothing changes for them.

## Words

`series/<Ubuntu's code name>/po/<domain>/<language>.po` holds messages of other programs that CaramOS changes for that
series only, like `po/<domain>/vi_VN.po` for every series (`po/README.md`). `tools/series-translations.sh` compiles them
into the package, joined with the file of `po/` where there is one: the series' words win.

They are only for a message whose own Vietnamese is wrong or is the English text itself. A message that has no Vietnamese
at all belongs into `packages/caramos-desktop/series/resolute/po`, where the program's own translation wins once it comes.

| Domain | Program on `resolute` | What CaramOS changes |
|---|---|---|
| `nemo` | Files (Nemo) | The menu items that Mint's catalog "translates" as English: Cut, Copy, Pin, Move to Trash, and others; the heading "My Computer", which was too long |
| `nemo-extensions` | Files (Nemo) | The same in "Share this folder", "Resize", "Rename by tags" |
| `cinnamon` | Cinnamon | The same in the menu of a window: Minimize, Maximize, Move, Resize; the question after a change of the display, which was cut off; "Ngủ" for suspend in the question before a shutdown and on the power page |
| `muffin` | Cinnamon's window manager | "Không hiểu màn hình" for a screen that does not tell its name, on the page for the displays |
| `captain` | The installer behind apt: links | Its button "Install" |
| `xfce4-panel` | The Xfce panel | "Đăng nhập" (log in) for "Log Out...", and English words |
| `xfce4-terminal` | The terminal of Xfce | "Terminal" for "Trình dòng lệnh" in its title, menu and settings |
| `xfce4-appfinder` | The app finder of Xfce | "Application Finder", its title |
| `thunar-archive-plugin` | The archive lines in the menu of Xfce's Files | "thất bạn" for "Failed to create archive" |
| `polkit-gnome-1` | The window that asks for the password on Xfce | "Một ứng dụng là cố gắng thực hiện một hành động đòi hỏi các đặc quyền", Ubuntu's word-for-word text |
| `xfce4-power-manager` | The Power Manager of Xfce | "Ngủ" for suspend, where Xfce's own catalog says "Tạm dừng"; the menus and the Control Center say "Ngủ" |
| `slick-greeter` | The login screen | "Ngủ" for suspend in its power menu (Mint's says "Tạm dừng") |
| `xdg-desktop-portal` | The questions of Flatpak apps: screenshots, camera, location | It has no Vietnamese: "Allow Flameshot to Take Screenshots?". Its English says that an answer can be changed "in the privacy settings", which neither edition has: the Vietnamese says that the answer is kept, or for "run in background", which the portal does not keep, that it asks again |
| `xdg-user-dirs` | The folders of a new account | "Ảnh động" for Videos, "Công" for Public |
| `simple-scan` | The scanner | Its name in the menus, "Document Scanner". Ubuntu's language pack has a catalog without it, and a file of ours in `vi` would stand beside that catalog instead of adding to it |
