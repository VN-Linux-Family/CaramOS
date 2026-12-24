# What only one series gets

`series/<Ubuntu's code name>/usr/` is copied over the package's own files when the package is built for that series
(`debian/rules`). The package of any other series does not change.

- `resolute` (CaramOS 2.0, Mint 27): five symbolic icons that CaramOS's programs name and that neither
  Adwaita nor Mint's themes have there: `emblem-ok`, `emblem-synchronizing`, `emblem-documents`, `applications-internet` and
  `preferences-system-power`. They are in hicolor, where a theme looks last, so a theme that has the icon (CaramOS's own
  does) shows its own. Drawn for CaramOS, under the package's licence.
