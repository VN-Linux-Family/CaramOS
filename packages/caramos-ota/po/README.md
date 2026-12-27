# Translations

Source strings in the code are English. Each folder is one gettext domain with a Vietnamese catalog:

| Domain | Used by | Source files |
|---|---|---|
| `caramos-ota` | Update Center, Audit tool, notices from the CaramOS team (`caramos_ota/notices_window.py`), Driver Check and Feedback & Help (`caramos_ota.i18n`), Feedback & Help applet, Phòng máy, the office documents dialog, the clipboard history (Super+V), Print Screen to the clipboard, Chuyển mã sang Unicode, Chuyển dữ liệu từ Windows, Print Queue and its panel applet | `usr/lib/python3/dist-packages/caramos_ota_notifier/*.py`, `caramos_ota_audit/{ui,cli}.py`, `usr/share/caramos-ota/driver-check/caramos_driver_check/**/*.py`, `usr/share/caramos-ota/lab/caramos_lab/*.py`, `usr/share/caramos-ota/open-document/caramos_open_document.py`, `usr/bin/caramos-clipboard`, `usr/bin/caramos-print-screen`, `usr/bin/caramos-print-queue`, `usr/share/caramos-ota/unicode/caramos_unicode/*.py`, `usr/share/caramos-ota/windows-transfer/caramos_transfer/*.py`, `usr/share/caramos-ota/applets/caramos-help@caramos/applet.js`, `usr/share/caramos-ota/applets/caramos-printers@caramos/applet.js` |
| `caramos-control-center` | Control Center: the Cinnamon applet and the Xfce edition's Control Center (one catalog, the same words) | `usr/share/caramos-ota/applets/caramos-control-center@caramos/applet.js`, `usr/share/caramos-ota/xfce/control-center/caramos_xfce_cc/**/*.py` |
| `caramos-print-queue` | The words inside the Print Queue window. They are system-config-printer's messages (`jobviewer.py`, `statereason.py`), whose Vietnamese is in Ubuntu's `language-pack-gnome-vi`; a computer installed without a network does not have that pack. `usr/bin/caramos-print-queue` asks this catalog first, then system-config-printer's | `/usr/share/system-config-printer/{jobviewer,statereason}.py` of the version in the template's header: `xgettext --language=Python --from-code=UTF-8 --keyword=_ --keyword=N_ --sort-by-file` in that folder |

More folders are domains of other programs whose catalogs hold only the messages CaramOS changes. A `vi_VN.po` overrides
Mint's Vietnamese catalog (`/usr/share/locale/vi`): gettext looks in vi_VN before vi, message by message, so everything
else still comes from Mint. An `en.po` does the same for English sessions (`en_US` has no catalog, so gettext uses `en`).

| Domain | Program | What CaramOS changes |
|---|---|---|
| `nemo` | Files (Nemo) | The words of the right-click "Mới" menu, as in Windows (`en.po` has the English ones) |
| `xfdesktop` | The Xfce desktop | Only `en.po`: "New Folder..." and "New Document" in the right-click menu instead of "Create Folder..." and "Create Document" |
| `xfce4-session` | Xfce's window "Log out" and its session settings | What Xfce 4.18 leaves in English: "Switch User", "Hybrid Sleep", "Saving Session" |
| `system-config-printer` | The Print Queue window, the Printers window | The four texts of `ui/JobsWindow.ui`, which come through C and not through the catalog `caramos-print-queue`; the Printers window's title and its button Add, which Ubuntu's language pack lacks |
| `cinnamon-desktop` | Cinnamon's clock and lock screen | Dates: the day before the month, "10 tháng 12" |
| `cinnamon` | Cinnamon's calendar applet | Dates: "ngày 10 tháng 12 năm 2026" |
| `xed` | The text editor Xed | "Văn bản thường" for "Plain Text" in the status bar, where Mint's catalog says "Nhập thô" |

What only CaramOS 2.0 changes is in `series/resolute/po` (`series/README.md`).

`xdg-desktop-portal-gtk` is the program that draws the Open and Save dialogs of Chrome, of GTK 4 apps (CaramOS Looks) and
of Flatpak apps. Ubuntu has no Vietnamese catalog for it, and GLib then leaves out GTK's translations too in that
program, so the whole dialog was English. Its `vi.po` is a whole catalog, merged against
`xdg-desktop-portal-gtk.pot`, made from upstream's sources of the version Ubuntu ships (1.15.1): xgettext over the
`.c` and `.ui` files of upstream's `po/POTFILES.in`.

`copyq` holds the words of the Super+V list that CopyQ itself draws ("Type to search", `<IMAGE>`, "(3 lines)"). CopyQ
is a Qt program and version 7.1 has no Vietnamese, so its `vi.po` is compiled to a Qt catalog
(`usr/share/caramos-ota/copyq/translations/copyq_vi.qm`, `msgfmt --qt`), and
`etc/X11/Xsession.d/86caramos-clipboard-words` gives CopyQ that folder (`COPYQ_TRANSLATION_PREFIX`). `msgctxt` is the
class in CopyQ's sources. Not in `/usr/share/copyq/translations`: a later CopyQ brings a `copyq_vi.qm` of its own there,
and dpkg would refuse to install it over ours. Upstream's catalog is not taken over whole, because it renames
"&clipboard", the tab that keeps the history: the history kept so far would no longer show.

`tools/caramos-ota-testkit.sh compile` (run by the package build) compiles every `po/<domain>/<lang>.po` to
`usr/share/locale/<lang>/LC_MESSAGES/<domain>.mo`, which `debian/install` ships. Build dependency: `gettext`.

After changing user-visible strings, refresh the template and merge it into `vi.po`, then translate the new
entries (no empty or fuzzy `msgstr`; the tests check this):

Two entries of the template are kept by hand: `caramos_ota_notifier/reboot_notice.py` holds its title and body as plain
constants (`TITLE`, `BODY`), which xgettext does not see. After the first `xgettext`, put "System updates installed"
and "Restart the computer when convenient to use the new kernel. Save your work first." back into the `.pot` (references
`reboot_notice.py:34` and `:35`), or `msgmerge` turns their translations into obsolete `#~` entries. After `msgmerge`,
check `grep -c '^#~' po/caramos-ota/vi.po` is 0.

```bash
cd packages/caramos-ota
xgettext --language=Python --from-code=UTF-8 --keyword=_ --keyword=ngettext:1,2 \
  --package-name=caramos-ota -o po/caramos-ota/caramos-ota.pot \
  usr/lib/python3/dist-packages/caramos_ota_notifier/{ui,app,state,problem,auto_update,reboot_notice}.py \
  usr/lib/python3/dist-packages/caramos_ota_audit/{ui,cli}.py \
  usr/lib/python3/dist-packages/caramos_ota/{cli,notices_window,restart_question,wait_words,welcome}.py \
  $(find usr/share/caramos-ota/driver-check/caramos_driver_check -name '*.py' | sort) \
  $(find usr/share/caramos-ota/lab/caramos_lab -name '*.py' | sort) \
  usr/share/caramos-ota/open-document/caramos_open_document.py \
  usr/share/caramos-ota/remove-application/caramos_remove_application.py \
  usr/bin/caramos-clipboard usr/bin/caramos-print-screen usr/bin/caramos-print-queue \
  $(find usr/share/caramos-ota/unicode/caramos_unicode usr/share/caramos-ota/windows-transfer/caramos_transfer \
    -name '*.py' | sort)
xgettext --language=JavaScript --from-code=UTF-8 --keyword=_ --keyword=ngettext:1,2 --join-existing \
  --package-name=caramos-ota -o po/caramos-ota/caramos-ota.pot \
  usr/share/caramos-ota/applets/caramos-help@caramos/applet.js \
  usr/share/caramos-ota/applets/caramos-printers@caramos/applet.js
xgettext --language=JavaScript --from-code=UTF-8 --keyword=_ --keyword=ngettext:1,2 \
  --add-comments=Translators: --package-name=caramos-control-center \
  -o po/caramos-control-center/caramos-control-center.pot \
  usr/share/caramos-ota/applets/caramos-control-center@caramos/applet.js
xgettext --language=Python --from-code=UTF-8 --keyword=_ --keyword=ngettext:1,2 --join-existing \
  --add-comments=Translators: --package-name=caramos-control-center \
  -o po/caramos-control-center/caramos-control-center.pot \
  $(find usr/share/caramos-ota/xfce/control-center/caramos_xfce_cc -name '*.py' | sort)
msgmerge --update --backup=none po/caramos-ota/vi.po po/caramos-ota/caramos-ota.pot
msgmerge --update --backup=none po/caramos-control-center/vi.po po/caramos-control-center/caramos-control-center.pot
for po in po/*/vi.po; do msgfmt --check --statistics -o /dev/null "$po"; done  # one at a time: given several files, msgfmt merges them and reports their shared strings as errors
```

Update metadata shown in the Update Center comes from each migration's `manifest.json`: `title`/`summary`/`size`
are Vietnamese and `title_en`/`summary_en`/`size_en` are shown in other languages. The App Center has its own
catalog (`caramos-app-center` domain) in its repository, `packages/caramos-app-center`.
