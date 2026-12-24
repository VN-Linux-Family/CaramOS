# Ubuntu 26.04's xfce4-panel, which Linux Mint 27 uses, with one patch: the tray icons of the old kind are right there
# since 4.20.4. The number ends in caramos1, without a +: an Ubuntu update (4.20.7-1ubuntu0.1) must win over it.
UBUNTU_VERSION := 4.20.7-1
VERSION := 4.20.7-1caramos1
UBUNTU_FILES := \
	f8d09dcd5b891f39fb2c1d206e239bc124408591a87d305dab0018b3e3ebbc5f:xfce4-panel_4.20.7-1.dsc \
	696e3eff0b1b5bfa8ba90fd7afdea58f5b06e5547840a7443d11388f2fd578ea:xfce4-panel_4.20.7.orig.tar.bz2 \
	af006f0f1a41a554294b4b71346b2f90a11a85dd72455cb6505a2dcb9a2a4228:xfce4-panel_4.20.7-1.debian.tar.xz
PATCHES := series/resolute/patches/caramos-restart-keeps-a-panel.patch
CHANGELOG_ENTRY := series/resolute/changelog-entry.txt
