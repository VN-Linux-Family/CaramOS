# Mint 27's xfdesktop4, which is Ubuntu's 4.20.1 with Mint's wallpaper, and our six patches. Mint packs it as one
# tarball ("3.0 (native)"). Mint pins this package at 700, above every PPA: a computer takes ours only with the pin of
# caramos-settings-xfce, at any number.
UBUNTU_VERSION := 4.20.1-1ubuntu3+mint27
VERSION := 4.20.1-1ubuntu3+mint27+caramos4
SOURCE_URL := http://packages.linuxmint.com/pool/upstream/x/xfdesktop4
UBUNTU_FILES := \
	d166006d807f7d1db54cb6150710601b4c3feb6351823488a8c9b2c499e10d6b:xfdesktop4_4.20.1-1ubuntu3+mint27.dsc \
	8a5cdb4f3f4546493d690f525c1c301ef8ac717701871e5007d9036b55198bcd:xfdesktop4_4.20.1-1ubuntu3+mint27.tar.xz
PATCHES := series/resolute/patches/caramos-new-folder-submenu.patch series/resolute/patches/caramos-wallpaper.patch \
	series/resolute/patches/caramos-vietnamese.patch \
	series/resolute/patches/caramos-compile-vietnamese.patch \
	series/resolute/patches/caramos-ctrl-wheel-icon-size.patch \
	series/resolute/patches/caramos-second-screen-wallpaper.patch
CHANGELOG_ENTRY := series/resolute/changelog-entry.txt
