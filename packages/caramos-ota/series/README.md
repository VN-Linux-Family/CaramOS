# What only one series gets

`series/<Ubuntu's code name>/usr/` is copied over the package's own files when the package is built for that series
(`debian/rules`). The package of any other series does not change.

- `resolute` (CaramOS 2.0, Mint 27): five symbolic icons that CaramOS's programs name and that neither
  Adwaita nor Mint's themes have there: `emblem-ok`, `emblem-synchronizing`, `emblem-documents`, `applications-internet` and
  `preferences-system-power`. They are in hicolor, where a theme looks last, so a theme that has the icon (CaramOS's own
  does) shows its own. Drawn for CaramOS, under the package's licence.

## Words

`series/<Ubuntu's code name>/po/<domain>/<language>.po` holds messages of other programs that CaramOS changes for that
series only, like `po/<domain>/vi_VN.po` for every series (`po/README.md`). `tools/series-translations.sh` compiles them
into the package, joined with the file of `po/` where there is one: the series' words win.

They are only for a message whose own Vietnamese is wrong or is the English text itself. A message that has no Vietnamese
at all belongs into `packages/caramos-desktop/series/resolute/po`, where the program's own translation wins once it comes.

| Domain | Program on `resolute` | What CaramOS changes |
|---|---|---|
| `nemo` | Files (Nemo) | The menu items that Mint's catalog "translates" as English: Cut, Copy, Pin, Move to Trash, and others |
| `nemo-extensions` | Files (Nemo) | The same in "Share this folder", "Resize", "Rename by tags" |
| `cinnamon` | Cinnamon | The same in the menu of a window: Minimize, Maximize, Move, Resize |
| `captain` | The installer behind apt: links | Its button "Install" |
| `xfdesktop` | The Xfce desktop | Wrong words of its old catalog: "Vảy" (a fish's scale) for a scaled picture, "sọt rác" and others |
| `xfce4-panel` | The Xfce panel | "Đăng nhập" (log in) for "Log Out...", and English words |
