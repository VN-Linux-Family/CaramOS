<p align="center">
  <img src="assets/CaramOS_logo.png" alt="CaramOS Logo" width="220">
</p>

<h1 align="center">CaramOS</h1>

<p align="center">
  <strong>Sweet & Simple Linux — A Linux distro made for Vietnamese users</strong>
</p>

<p align="center">
  <em>Caram = Carambola — the starfruit, whose 5 points mirror the star on Vietnam's flag, a fruit tied to every Vietnamese childhood</em>
</p>

<p align="center">
  <a href="https://github.com/VN-Linux-Family/CaramOS/releases/tag/v1.7.0.2"><img src="https://img.shields.io/github/v/release/VN-Linux-Family/CaramOS?style=for-the-badge&label=latest&color=F59F22" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/Linux%20Mint-22.3%20Cinnamon-87CF3E?style=for-the-badge&logo=linuxmint&logoColor=white" alt="Linux Mint 22.3 Cinnamon">
  <img src="https://img.shields.io/badge/Ubuntu-24.04%20LTS-E95420?style=for-the-badge&logo=ubuntu&logoColor=white" alt="Ubuntu 24.04 LTS">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-2F7048?style=for-the-badge" alt="GPL-3.0"></a>
</p>

<p align="center">
  <a href="https://caramos.vietnamlinuxfamily.net/tai/cinnamon?from=github"><strong>Download CaramOS 1.7.0.2</strong></a> ·
  <a href="https://caramos.vietnamlinuxfamily.net/tai/xfce?from=github">Xfce edition</a> ·
  <a href="https://caramos.vietnamlinuxfamily.net/?lang=en">Website</a> ·
  <a href="README.md">Tiếng Việt</a> ·
  <a href="https://vietnamlinuxfamily.net">VNLF</a>
</p>

<p align="center">
  <img src="assets/screenshots/first-login.webp" alt="CaramOS: the App Center and Driver Check at the first login" width="900">
</p>

---

## What is CaramOS?

**CaramOS** is a Linux distribution based on **Linux Mint 22.3 Cinnamon** (Ubuntu 24.04 LTS),
made for **Vietnamese users**. Its goal is to make Linux easy for everyone moving from Windows:
Vietnamese out of the box, typing that just works, a friendly desktop, and everything else a few clicks
away. Since 1.4.0 there is also a lighter **Xfce edition** for 2 GB computers and school computer labs.

> [!IMPORTANT]
> **CaramOS 1.7.0.2 is the latest release** of the official series that began with 1.3.0, after the 1.0.x
> Open Beta releases.
>
> - **New install:** [download the 1.7.0.2 ISO](https://caramos.vietnamlinuxfamily.net/tai/cinnamon?from=github)
>   (2.9 GB) · [mirror](https://sourceforge.net/projects/caramos/files/v1.7.0.2/CaramOS-1.7.0.2-cinnamon-amd64.iso/download) · [SHA256SUMS](https://github.com/VN-Linux-Family/CaramOS/releases/download/v1.7.0.2/SHA256SUMS) ·
>   [release notes](https://caramos.vietnamlinuxfamily.net/?lang=en#release-notes)
> - **2 GB computers, school labs:** [download the 1.7.0.2 Xfce edition](https://caramos.vietnamlinuxfamily.net/tai/xfce?from=github)
>   (2.9 GB) · [mirror](https://sourceforge.net/projects/caramos/files/v1.7.0.2/CaramOS-1.7.0.2-xfce-amd64.iso/download) · [SHA256SUMS-xfce](https://github.com/VN-Linux-Family/CaramOS/releases/download/v1.7.0.2/SHA256SUMS-xfce)
> - **Already on CaramOS 1.0.2 or later:** no reinstall needed. The Update Center tells you when there is a new release; click
>   **Update**. 1.7.0.2 reaches computers in stages over some days, so yours may see it later. See [Upgrading from an earlier release](#upgrading-from-an-earlier-release).

## Highlights

### App Center — pick your apps, CaramOS installs them

<p align="center">
  <img src="assets/screenshots/app-center.webp" alt="CaramOS App Center: the Office suite group open, CHITUP Office ticked" width="860">
</p>

At the first login the App Center opens on **Suggestions**: apps in groups, every group folded. Nothing is
selected for you. Open a group, tick the boxes next to the apps you want (as many per group as you like),
click **Install** at the bottom and keep using the computer while CaramOS downloads and installs.

- **Office suites:** ONLYOFFICE, CHITUP Office (made in Vietnam, free for personal use, activated on 1
  computer), WPS Office, LibreOffice.
- **Browsers:** Google Chrome, Cốc Cốc, Microsoft Edge, Brave, Firefox.
- **Chat and meetings:** Zalo (with voice and video calls), LINE (the Windows app through Wine, unofficial), Telegram, Zoom, Teams for Linux, Discord.
- **Everyday tools:** Microsoft fonts (Times New Roman, Arial...), VLC, OBS Studio, RustDesk, GIMP,
  Thunderbird.

<table>
  <tr>
    <td align="center"><img src="assets/screenshots/app-center-chat.webp" alt="The Chat and meetings group open, with Zalo and Zoom ticked" width="560"></td>
    <td align="center"><img src="assets/screenshots/app-center-info.webp" alt="CHITUP Office details: strengths, what to know and the website" width="300"></td>
  </tr>
</table>

The ⓘ button next to an app shows its strengths, what to know, its size and where it comes from: Flathub,
the Ubuntu archive or the developer's website. Open the App Center any time from the Desktop or the menu. For
other apps, click **Find other apps**, or just type an app's name on Suggestions. On
[apps.vietnamlinuxfamily.net](https://apps.vietnamlinuxfamily.net), **Install on CaramOS** also opens the App
Center on that app, with no command to type.

Since App Center 1.0 the window has four sections on the left: **Suggestions** (the picker above),
**Find apps**, **Installed** and **Updates**. Installed lists everything on the computer by plain names, in
two tabs, Your apps and System. Each item has a page with where it came from, its version, disk space and
memory, and **Update**, **Reinstall** and **Remove**; background services can be started, stopped and their
logs read. Before removing, the App Center says what goes along and which services stop; what the computer
needs to run has no Remove button. Updates updates one app or all of them right away and keeps a history.
To give another computer the same apps, **Export app list** to a `.caramos-apps` file, open it there and
click Install.

<p align="center">
  <img src="assets/screenshots/app-center-installed.webp" alt="Installed in App Center 1.0: apps with a window, each row with Update, Reinstall and Remove" width="860">
</p>

Since App Center 1.2, **Find apps** searches the apps site's nearly 1,000 apps on the computer: the App Center
downloads the list once, then results come as you type, with or without accents ("van phong" finds "văn
phòng"). When it finds few, it also asks the apps site, which reads the long descriptions too, so "teamviewer"
still finds RustDesk.

<p align="center">
  <img src="assets/screenshots/app-center-find.webp" alt="Find apps in App Center 1.2: van phong typed without accents, the office suites shown as tiles" width="860">
</p>

### Driver Check — know what your computer is missing

<p align="center">
  <img src="assets/screenshots/driver-check.webp" alt="Driver Check: this computer works well with CaramOS" width="860">
</p>

As soon as you try CaramOS from the USB stick, Driver Check tells you whether the computer works well
with it, before you install. After installing it runs again at the first login, then only speaks up
about new problems. Plug in a printer that needs a driver and it tells you at once.

- Checks Wi-Fi, wired network, graphics, sound, Bluetooth, webcam, fingerprint reader and Canon CAPT printers
  (LBP2900, LBP6300dn…).
- Installs the **NVIDIA** and **Broadcom Wi-Fi** drivers Ubuntu recommends for the machine, with one
  click. **Canon LBP2900** printers also install with one click, with the open-source captdriver; the other Canon
  CAPT printers (**LBP6300dn**, LBP3300, LBP5000…) use Canon's own driver, downloaded from Canon once you agree to
  Canon's terms, network printers included (**Add printer…**).
- No network driver, so no Internet? It explains how to get online with a cable or a phone over USB, or
  installs the Broadcom driver straight from the CaramOS USB stick.
- Explains each case: no driver in the kernel yet, a driver waiting for a restart, a blocked driver
  (blacklist, Secure Boot), missing firmware.
- Stuck? **Ask for help** sends a message with the `hw-probe` hardware profile to the VNLF community.

### Update Center — upgrade without reinstalling

<p align="center">
  <img src="assets/screenshots/update-center.webp" alt="CaramOS Update Center: from 1.0.20 to 1.3.1" width="620">
</p>

CaramOS updates **over the air**: a machine installed from any release reaches the latest one without
reinstalling or losing data.

- CaramOS checks once a day. When there is a new release, the Update Center shows the current and the
  new version and every change that will be applied.
- From 1.5.0, new releases install by themselves after the daily check and say so when done (**Automatic
  updates**, on by default). From 1.5.2 they install while you use the computer too: what changes on your
  taskbar or desktop waits for your next login, so nothing moves on the screen while you work. To click yourself
  as before, turn Automatic updates off in the Update Center.
- What you changed yourself stays as it is: a wallpaper you picked, the icon colour you use, an applet
  you removed from the taskbar.

### CaramOS Looks (beta): change how the whole desktop looks

<table>
  <tr>
    <td align="center"><img src="assets/screenshots/looks-caramos-dark.webp" alt="The new CaramOS look in dark, with the Start menu open" width="420"></td>
    <td align="center"><img src="assets/screenshots/looks-win-light.webp" alt="Windows style in light" width="420"></td>
  </tr>
  <tr>
    <td align="center"><img src="assets/screenshots/looks-mac-light.webp" alt="macOS style in light" width="420"></td>
    <td align="center"><img src="assets/screenshots/looks-hypr-dark.webp" alt="Hyprland style in dark" width="420"></td>
  </tr>
</table>

New in 1.6.0, on both the Cinnamon and Xfce editions. Open **CaramOS Looks** from the Start menu and pick one
of six desktops: CaramOS, CaramOS classic, or a Windows, macOS, Hyprland or Unity style. Each has a light and a dark version.

- The taskbar, Start menu, icons, fonts, pointer and wallpaper can also be changed one by one, with an **Undo** button.
- New installs start on the new CaramOS look. Updated computers keep the look they have.

### Control Center — quick settings in one place

<table>
  <tr>
    <td align="center"><img src="assets/screenshots/control-center-light.webp" alt="Control Center, light" width="380"></td>
    <td align="center"><img src="assets/screenshots/control-center-dark.webp" alt="Control Center, dark" width="380"></td>
  </tr>
</table>

Click the right end of the taskbar to open the Control Center, which replaces Cinnamon's separate
network, sound and battery applets:

- Speaker and microphone volume, with the output and input device.
- Wired network, Wi-Fi, VPN and Bluetooth, each with its own list for quick choices.
- System-wide **Dark mode**, **Night light** and **Power mode** (Performance, Balanced, Power saver).
- An **Accent colour** for the Control Center: 8 presets, the theme's colour, or any colour you pick.
- Screen brightness and battery on laptops, a screenshot button, Settings, lock and power off.

### Feedback & Help — the VNLF community on your taskbar

<table>
  <tr>
    <td align="center" width="42%"><img src="assets/screenshots/help-menu.webp" alt="The Feedback & Help menu on the taskbar" width="340"></td>
    <td align="center"><img src="assets/screenshots/help-form.webp" alt="The Feedback & Help window" width="480"></td>
  </tr>
</table>

The question mark at the right end of the taskbar is a shortcut to the **Vietnam Linux Family**
community:

- **Ask for help** when something does not work, **Report a bug** when CaramOS or an app misbehaves,
  **Send feedback** when you have an idea for CaramOS.
- Attach screenshots (private parts can be blurred), screen recordings of up to a minute, or pictures and
  videos from the computer. They are made smaller and lose their location data before sending.
- Attach the hardware profile and the Driver Check results if you agree, so helpers see exactly your
  machine. The hardware profile leaves out user names, the computer's name and IP addresses.
- Requests are shared so the community can help too (you can untick it); VNLF reviews them before
  publishing, and your contact details are not made public.

<table>
  <tr>
    <td align="center"><img src="assets/screenshots/help-requests.webp" alt="Sent requests and how VNLF is doing on them" width="520"></td>
    <td align="center"><img src="assets/screenshots/help-notification.webp" alt="A notification when VNLF answers" width="340"></td>
  </tr>
</table>

The menu and the **Your requests** window show whether VNLF is looking at a request, has answered or has
resolved it, and how many answers the community gave. A new answer brings a notification that opens the
request's page.

### Island Dock — a taskbar of three islands

<p align="center">
  <img src="assets/screenshots/island-dock-en.webp" alt="The CaramOS three-island taskbar" width="900">
</p>

The CaramOS taskbar is split into three rounded, floating, evenly spaced islands:

- **Left:** the CaramOS Start Menu.
- **Center:** pinned and running apps, with a small dot under the ones that are open.
- **Right:** system tray, input method, clock, Control Center and Feedback & Help.

### Light and dark, consistent from power-on

<p align="center">
  <img src="assets/screenshots/desktop-dark.webp" alt="CaramOS in dark mode" width="900">
</p>

- Cinnamon Delight theme, Tela Circle icons, Bibata cursor and the **Be Vietnam Pro** font.
- One-click dark mode in the Control Center; the wallpaper follows (Sage Mist in light mode, Indigo Night
  in dark mode). Five CaramOS wallpapers at 2048×1152.
- **A photo of Vietnam a day** (opt-in): the Việt Nam mỗi ngày folder in System Settings > Backgrounds
  brings a new photo of Vietnam's nature, landscapes and buildings from Wikimedia Commons every day, with credits.
- The boot menu, splash screen, installer and even the GRUB menu on dual-boot machines carry the
  CaramOS look.

### Vietnamese from the start

<p align="center">
  <img src="assets/screenshots/installer-lotus.webp" alt="The Fcitx5 Lotus input method in the CaramOS installer" width="620">
</p>

- Vietnamese interface, Asia/Ho_Chi_Minh time zone and Vietnamese date formats. Pick another language
  in Settings > Languages and the whole system follows.
- **Fcitx5 + Lotus** is on from the start: Telex by default, with VNI and other common methods.
  **Ctrl+Shift** switches between English and Vietnamese, and the **`** key (below Esc) opens the
  method menu.
- Apps installed from Flathub type Vietnamese and use the system fonts as usual.

### Light and stable

- Based on **Linux Mint 22.3 / Ubuntu 24.04 LTS**, with security updates until 2029.
- **Less RAM:** 865 MiB in use when idle, against 941 MiB for stock Linux Mint 22.3 (same virtual
  machine with 4 cores and 6 GB of RAM, measured 5 minutes after boot).
- Fewer background services than stock Linux Mint: Cinnamon's services no longer load OpenGL for
  nothing, the input method no longer starts extra portals, the calendar reminder service runs only when
  you have a calendar, and the Ubuntu kernel crash reporter is off.
- **earlyoom:** when RAM and swap are nearly full, CaramOS closes the app using the most memory instead
  of letting the whole machine freeze. On a test machine with a slow disk, stock Linux Mint froze for
  over 30 minutes in this situation; CaramOS never stalled.
- A 2.9 GB ISO, smaller than the Linux Mint 22.3 ISO (3.1 GB), even with the App Center, Driver Check and
  Feedback & Help added.

### For schools: the Xfce edition, the computer lab, learning apps

- **The Xfce edition** for 2 GB computers: right after boot, Task Manager shows about 610 MB of RAM (2 GB VM). It
  keeps the three-island taskbar, the Control Center, the App Center, Driver Check and Vietnamese typing. Its
  interface is English by default, to match the Tin học textbooks; choosing Vietnamese at install gives
  Vietnamese.
- **Files:** right-click ▸ **New ▸ Folder** (**Mới ▸ Thư mục** on the Cinnamon edition), as in Windows and the
  textbooks, with Word, Excel and PowerPoint templates. The left pane is a folder tree like Windows Explorer.
- **Computer Lab:** installs and sets up Veyon or Epoptes, so the teacher can watch and control the students'
  computers. The teacher's computer shows a 6-digit code; a student's computer finds it on the school network,
  and entering the code is all it takes. Students' computers do not lock or sleep during the lesson, Veyon starts
  again when it stops, and Lock and the full-screen Demo show on the students' computers.
- **App Center** has an Education group of 19 apps: GCompris, TurboWarp (Scratch 3), GeoGebra 6, Tux Paint,
  KolourPaint, KTouch, Klavaro, Tux Typing, Klickety, KTurtle, Thonny, Stellarium, LeoCAD, eXeLearning, Veyon for
  the computer lab, and websites for mouse practice (MiniMouse), colouring (TheColor.com) and tangrams
  (Polypad).

## The CaramOS experience

| | |
|---|---|
| **Boot menu**<br>Try CaramOS from the USB stick or install it. | <img src="assets/screenshots/boot-menu.webp" alt="The CaramOS boot menu" width="420"> |
| **Installer**<br>A slideshow about the App Center, typing and the community while it installs. | <img src="assets/screenshots/installer-apps.webp" alt="The CaramOS installer" width="420"> |
| **Start Menu**<br>Search apps in Vietnamese, even typed without accents. Hold Ctrl and roll the mouse wheel to resize the icons. | <img src="assets/screenshots/start-menu.webp" alt="Finding the Update Center in the CaramOS Start Menu" width="420"> |
| **Terminal**<br>CaramOS identity right in `neofetch`. | <img src="assets/screenshots/neofetch.webp" alt="neofetch on CaramOS" width="420"> |

<p align="center">
  <img src="assets/caramos_vietnam_banner.png" alt="CaramOS — Linux for Vietnamese users" width="420">
</p>

## Download and install

### System requirements

- A 64-bit (x86_64) computer, UEFI or BIOS.
- 2 GB of RAM or more (use the Xfce edition on 2 GB), 4 GB recommended.
- 20 GB of free disk space or more, 100 GB recommended.
- A USB stick of 4 GB or more for the installer.

### 1. Download the ISO

- [CaramOS-1.7.0.2-cinnamon-amd64.iso](https://caramos.vietnamlinuxfamily.net/tai/cinnamon?from=github)
  (2.9 GB; [SourceForge mirror](https://sourceforge.net/projects/caramos/files/v1.7.0.2/CaramOS-1.7.0.2-cinnamon-amd64.iso/download)). The ISO is not on GitHub because GitHub limits the size of each release file.
- The Xfce edition for 2 GB computers and school labs: [CaramOS-1.7.0.2-xfce-amd64.iso](https://caramos.vietnamlinuxfamily.net/tai/xfce?from=github)
  (2.9 GB; [mirror](https://sourceforge.net/projects/caramos/files/v1.7.0.2/CaramOS-1.7.0.2-xfce-amd64.iso/download)), checked with [SHA256SUMS-xfce](https://github.com/VN-Linux-Family/CaramOS/releases/download/v1.7.0.2/SHA256SUMS-xfce).
- [SHA256SUMS](https://github.com/VN-Linux-Family/CaramOS/releases/download/v1.7.0.2/SHA256SUMS) to check
  the download:

```bash
sha256sum -c SHA256SUMS
```

### 2. Write it to a USB stick

Use [balenaEtcher](https://etcher.balena.io), [Ventoy](https://www.ventoy.net) or Rufus (Windows). On
Linux you can use `dd`:

```bash
sudo dd if=CaramOS-1.7.0.2-cinnamon-amd64.iso of=/dev/sdX bs=4M status=progress oflag=sync
```

### 3. Try it and install

1. Restart the computer, open the boot device menu (usually F12, F10, F2, Esc or Del depending on the
   computer) and pick the USB stick.
2. Choose **Start CaramOS** to try it. Driver Check opens and tells you whether the computer works well
   with CaramOS.
3. Open **Install CaramOS** (Cài đặt CaramOS) on the Desktop and follow the steps.

## Upgrading from an earlier release

Machines with CaramOS installed do not need the ISO again.

- **From CaramOS 1.0.2 or later:** the Update Center checks every day and tells you when there is a new release; click **Update
  now**. To upgrade right away, open a terminal and run:

  ```bash
  sudo caramos-ota --upgrade --yes
  ```

- **The Update Center fails right at downloading the package list:** a software source another program or an
  online guide added is broken. Open **Software Sources** from the Start Menu, go to **Additional
  repositories**, untick the broken line and update again. From 1.3.4 on, the Update Center skips such a
  source by itself.

- **From CaramOS 1.0.1:** install the Update Center once, then open **CaramOS Update Center** from the
  Start Menu:

  ```bash
  curl -fsSL https://caramos.vietnamlinuxfamily.net/install-caramos-ota.sh | sudo bash
  ```

---

## For developers

> [!NOTE]
> Since 1.7.0, CaramOS is a set of Debian packages. To change something on the computer (a default, the look, the
> panel, the input method), change its package in `packages/caramos-desktop/`: the same package goes into the next
> ISO and reaches computers in use through the Update Center. See [CONTRIBUTING_EN.md](CONTRIBUTING_EN.md).

### Tech stack

| Component | Technology / current role |
|---|---|
| **Base ISO** | Linux Mint 22.3 Cinnamon and Xfce, 64-bit |
| **Ubuntu base** | Ubuntu 24.04 LTS / noble |
| **Desktop** | Cinnamon or Xfce, LightDM from the Linux Mint base |
| **CaramOS packages** | `caramos-desktop` (six packages: two metapackages, shared settings, Cinnamon, Xfce, branding) and `caramos-artwork` (icons, fonts, theme), on `ppa:vietnamlinuxfamily/caram-os` |
| **Build method** | ISO remaster: unpack → build and install the CaramOS packages → the ISO's own files → repack |
| **Build scripts** | Bash + Makefile, split into modules under `scripts/`; the image is checked by `tools/build/iso_image.py` |
| **OTA** | `caramos-ota`: upgrades the CaramOS packages from the PPA, rolled out by percentage; 1.x computers not handed over yet still apply migrations through a ledger |
| **Update Center** | `caramos-ota-notifier` + `pkexec caramos-ota --upgrade --yes` |
| **App Center** | `caramos-app-center` (Python, GTK4, libadwaita), its own repository, published as signed GitHub releases |
| **Driver Check, Feedback & Help** | `caramos-driver-check`, `caramos-help` (GTK4, libadwaita) and the `caramos-help@caramos` Cinnamon applet, in the `caramos-ota` package |
| **Control Center** | The `caramos-control-center@caramos` Cinnamon applet; on Xfce, a plugin of `xfce4-caramos-plugin` |
| **ISO-only files** | `config/includes.chroot/` and four hooks in `config/hooks/live/`: the live session and the installer, each file with its reason in `tools/build/image-files.tsv` |
| **Compression** | SquashFS `lz4` for dev builds, `xz` for releases |
| **Theme / Icons / Cursor** | Cinnamon Delight, Tela Circle, Bibata |
| **Font / Input Method** | Be Vietnam Pro, Fcitx5 + Lotus |
| **Included apps** | Firefox and the apps in the metapackage's `10-apps.recommends`; everything else through the App Center (Flathub, the Ubuntu archive or downloaded packages) |

### Project structure

```text
./
├── build.sh                         # Main build script
├── Makefile                         # build/dev/release/debug targets
├── scripts/                         # ISO build modules
│   ├── config.sh                    # Version, Mint ISO and its SHA-256, mirror
│   ├── extract.sh                   # Mount ISO + rsync + unsquashfs
│   ├── customize.sh                 # Chroot: packages → overlay → hooks → image check
│   ├── local_debs.sh                # Build the .deb packages into a local apt repository
│   ├── ota_bootstrap.sh             # Build the caramos-ota and App Center .debs
│   ├── packages.sh                  # Install them into the image, remove unused Mint apps
│   ├── overlay.sh                   # Copy config/includes.chroot into the rootfs
│   ├── repack.sh                    # mksquashfs + xorriso
│   └── boot_config.sh               # Boot menu + Plymouth branding
├── config/                          # Only what the ISO needs and an installed system does not
│   ├── hooks/live/                  # 4 hooks: languages, installer name, Ubiquity fixes, initramfs
│   ├── includes.chroot/             # Files of the live session and the installer
│   └── copyright                    # Sources and licences of the installer's pictures
├── packages/
│   ├── caramos-desktop/             # The six CaramOS packages (README: how content gets into them)
│   ├── caramos-artwork/             # Icons, fonts, pointer, theme
│   ├── caramos-ota/                 # Update Center, Control Center, Driver Check, Feedback & Help, 1.x migrations
│   ├── xfce4-caramos-plugin/        # CaramOS's Xfce panel plugins
│   └── caramos-app-center/          # Git submodule VN-Linux-Family/CaramOS-app-center
├── tools/build/                     # Image checks, local repository, test-build stamping, image-files.tsv
├── docs/                            # Operations, release tracking, the 1.7 design
├── assets/                          # Logos, banners, screenshots
├── Dockerfile                       # Docker builder
└── docker-compose.yml               # Docker build entrypoint
```

The landing page [caramos.vietnamlinuxfamily.net](https://caramos.vietnamlinuxfamily.net) lives in its
own repository, [VN-Linux-Family/caramos-landing](https://github.com/VN-Linux-Family/caramos-landing).

### Version and release model

The product version lives in the source tree, in [scripts/config.sh](scripts/config.sh):

```bash
CARAMOS_VERSION="1.5.2"
```

`make release VERSION=x.y.z` stamps it into `scripts/config.sh`, the release metadata and the
`debian/changelog` of `caramos-ota` and `caramos-desktop` at once. The release tag must match it: version `1.5.2` is tag
`v1.5.2`, or GitHub Actions stops before building.

### OTA updates

```text
systemd timer (daily; a failed check runs again an hour later)
  └── caramos-ota --check
      ├── updates the caramos-ota package when the PPA has a newer build
      ├── upgrades CaramOS packages with a newer build on the PPA, once the computer is inside that release's rollout
      ├── updates the App Center from its signed GitHub release
      ├── 1.x computers not handed over yet: resolves the migrations not applied, using the ledger
      ├── writes /var/lib/caramos-ota/state.json
      └── on success: caramos-ota-auto-update.service (Automatic updates, on by default)
          └── caramos-ota --auto-upgrade, when each migration's manifest allows it now

Update Center (opened by hand)
  ├── runs the same check first (pkexec, no password), and says so when it could not
  └── user confirms the update
      └── pkexec caramos-ota --upgrade --yes
          └── caramos-ota-update runs each migration
```

Important rules:

- The check prepares state; it does not open the GUI.
- What changes on the computer lives in the packages. Computers installed from a 1.x ISO are handed over to the
  packages by release 1.7.0.n, rolled out 5% → 25% → 100%. Until then, a change that must reach them also gets a
  migration marked `superseded_by_package`
  ([CONTRIBUTING_EN.md](CONTRIBUTING_EN.md#computers-still-on-1x-and-migrations)).
- Migrations run after user confirmation, an explicit admin CLI command, or Automatic updates (which the user can
  turn off in the Update Center; a migration that changes open desktops waits until nobody is logged in).

See [packages/caramos-ota/README.md](packages/caramos-ota/README.md) for the OTA architecture and
developer workflow.

### Build the ISO

The build unpacks Linux Mint's ISO, builds CaramOS's `.deb` packages from the sources in `packages/`, installs them
into the root filesystem the way apt installs them on a real computer, adds the few files only the ISO needs, and
repacks it. The ISO therefore holds exactly the packages that computers in use receive through the Update Center.

`build.sh` installs the build tools it misses. The App Center comes from a submodule:

```bash
git submodule update --init

make build                      # dev build, lz4
make release VERSION=x.y.z      # stamp the version and build a release, xz
make docker-build               # dev build inside Docker
make docker-release VERSION=x.y.z
```

A Mint ISO you pass with `ISO=` must match the SHA-256 in `scripts/config.sh`. For the Xfce edition, first build the
Xfce packages that are not on the PPA yet, on the host (these commands use Docker); the build names any that is
missing:

```bash
make -C packages/xfce4-caramos-plugin deb
make -C packages/caramos-gtk-trim deb        # while it is unreleased
MINT_EDITION=xfce make build
```

Leave `CARAMOS_TEST_N` unset: a build from the branch stamps caramos-ota and `caramos-desktop` as test build `~test0`
by itself.

Common `make` targets:

| Command | Purpose |
|---|---|
| `make build` | Full dev build with fast `lz4` compression |
| `make release VERSION=x.y.z` | Stamp the version, release build with `xz` compression |
| `make prepare` | Extract the ISO/rootfs into `build/` for fast iteration |
| `make quick` | Prepare if needed, build and reinstall every package, overlay, hooks, then repack squashfs and ISO; a few minutes |
| `make customize-only` | Build and install the packages, copy the overlay, run the hooks; no repack |
| `make overlay` | Copy only `config/includes.chroot` into the rootfs |
| `make repack` | Repack squashfs and ISO from the existing work tree |
| `make boot-only` | Apply only boot menu, GRUB, and Plymouth branding |
| `make iso-only` | Recreate only the ISO from `build/custom` |
| `make shell` | Enter the `build/squashfs` chroot for manual debugging |
| `make debug-iso` | Print boot menu/Plymouth diagnostics |
| `make clean` | Remove build/cache/output ISO artifacts |

After a change in a package, `make quick`. The first run takes longer, since `caramos-artwork` needs 5 to 20 minutes
to build; its `.deb` is then kept until its sources change. After a change to a file of the live session or the
installer under `config/includes.chroot/`, `make overlay && make repack` is the short way once `make quick` has
made the work tree; `make overlay` leaves the packages alone. It deletes nothing, so after removing or renaming a file
there, run `make clean-work` and then `make quick`.

### Releasing

Pull requests run the fast checks in [.github/workflows/pr-checks.yml](.github/workflows/pr-checks.yml)
(tests, migrations and package builds, a few minutes).
[.github/workflows/build.yml](.github/workflows/build.yml) builds a dev ISO for pushes to `main` and
`develop`; before a release tag, the latest ISO builds of `main` must be green. A `v*` tag checks that it matches `CARAMOS_VERSION`, builds the release ISO,
writes `SHA256SUMS`, uploads the ISO to SourceForge and creates the GitHub Release with its download
link.

```bash
make -C packages/caramos-ota prepare-release VERSION=x.y.z   # stamp the version; it reaches main through a pull request
make upload-test N=1                  # to the test PPA, for a try
make tag-release VERSION=x.y.z        # check that all is ready, then tag: the ISO, SourceForge, the GitHub Release
make upload-release VERSION=x.y.z     # to the main PPA, with the release GPG key
```

These are the main steps only; all twelve, in order, are in [docs/release-process.md](docs/release-process.md) (Vietnamese).
Do not tag by hand with `git tag`: `make tag-release` first checks that everything is ready.

The App Center has its own version and release process, see
[VN-Linux-Family/CaramOS-app-center](https://github.com/VN-Linux-Family/CaramOS-app-center). The ISO bundles
the App Center from the submodule: when it has a new release, publish it and commit the submodule pointer
before tagging CaramOS.

### Contributing

We welcome contributions! See [CONTRIBUTING_EN.md](CONTRIBUTING_EN.md) for where a change goes,
how to build and test it, and the contribution workflow. In short:

| You want to | Change |
|---|---|
| change a default, the theme, the panel or a system file | `packages/caramos-desktop/`; its README, "How content gets into a package", says where each kind of file goes |
| add a default app: on the next ISO, and installed on computers that run on the packages at their next update | the metapackage's `10-apps.recommends`, in `packages/caramos-desktop/debian/caramos-desktop-*.d/` |
| change icons, fonts, the theme or the pointer | `packages/caramos-artwork/` |
| change the installer or the live session | `config/includes.chroot/` or a hook, with a row in `tools/build/image-files.tsv` |
| reach computers still on 1.x, from 1.7.0 until the handover is at 100% | a migration in caramos-ota as well ([docs/release-process.md](docs/release-process.md), in Vietnamese) |

**You can help with:**
- Bug reports and feature suggestions via [Issues](https://github.com/VN-Linux-Family/CaramOS/issues),
  or the Feedback & Help question mark on CaramOS itself
- Wallpaper, icon, theme, and branding design
- Testing ISO and OTA updates on different hardware or VM snapshots
- Documentation and translations
- Package changes, build scripts, and the installer and live session

## How CaramOS is made, and where AI helps

CaramOS is made by Vietnam Linux Family (VNLF), a Vietnamese Linux community. Since
October 2026, VNLF has used Claude, an AI model made by Anthropic, as a worker on the
project: Claude does the work it is given, and people decide and review. Almost every
commit since then was written with Claude, and most of those commits end with a
`Co-Authored-By: Claude` line; a few, mostly from October 2026, lack it.

What people at VNLF do:
- decide what CaramOS should do and what comes first, from what users ask for through
  Feedback & Help, GitHub Issues and the VNLF community;
- set the rules the work has to follow, from how the screens look to what a post may say;
- review Claude's work: what changed, the test results, the screenshots, and every text
  before it goes out;
- decide when each version is released;
- approve every reply to a bug report before it is sent;
- write their own posts and replies in forums, Facebook groups, Reddit and Hacker News.

What Claude does:
- writes and changes code, build scripts and OTA migrations, as VNLF asks;
- tests the changes in virtual machines installed from the latest CaramOS release;
- drafts release notes, website text, replies to bug reports and social media posts;
- makes the short videos on the VNLF Facebook page and YouTube channel, which use a
  synthetic Vietnamese voice;
- publishes some of this on a schedule VNLF approved: release notes on Unikorn, and the
  videos on Facebook and YouTube.

Problems on real computers reach us mostly from users, through Issues and the
Feedback & Help button in CaramOS. Whoever typed a line, VNLF is responsible for it, and
all of it is released under the GPL-3.0. If something looks wrong, report it like any
other bug.

## Contributors

Thanks to everyone who has contributed to CaramOS on GitHub.

<p align="center">
  <a href="https://github.com/VN-Linux-Family/CaramOS/graphs/contributors">
    <img src="https://contrib.rocks/image?repo=VN-Linux-Family/CaramOS" alt="CaramOS GitHub contributors">
  </a>
</p>

## License

CaramOS is open-source software licensed under [GPL-3.0](LICENSE).

## Acknowledgments

- [Linux Mint](https://linuxmint.com/) — Outstanding base distribution
- [Ubuntu](https://ubuntu.com/) — Stable LTS foundation through Linux Mint
- [VNLF (Vietnam Linux Family)](https://vietnamlinuxfamily.net) — Vietnamese Linux community
- [DrMcC0y](https://github.com/DrMcC0y) — Cinnamon Delight theme/icons
- [vinceliuice](https://github.com/vinceliuice) — Tela Circle icons
- [ful1e5](https://github.com/ful1e5) — Bibata cursor
- Fcitx5 and Lotus contributors — Vietnamese input method support

---

<p align="center">
  <strong>CaramOS</strong> — Sweet & Simple Linux<br>
  Made with love by <a href="https://vietnamlinuxfamily.net">Vietnam Linux Family</a>
</p>
