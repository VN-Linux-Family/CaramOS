# Resolute has the plugin itself, 0.5.1, which is above noble's 0.4.2 of ours: Ubuntu's source with our patch.
# The number ends in caramos1, without a +: an Ubuntu update (0.5.1-2ubuntu0.1) must win over it.
UBUNTU_VERSION := 0.5.1-2
VERSION := 0.5.1-2caramos2
UBUNTU_FILES := \
	190e2c773a9543efced180ebe6e0ca019565b9c7207ceb255d9b34ed4cdf00c5:xfce4-docklike-plugin_0.5.1-2.dsc \
	9d7b355c2be37fb0a73b77b4ed75f092d23c012a67b102c9f847c55ddc3095df:xfce4-docklike-plugin_0.5.1.orig.tar.xz \
	8e2e25638269e581aab9a3a07d4cf26cad19071e9be6bbf21bdef28c1c529684:xfce4-docklike-plugin_0.5.1-2.debian.tar.xz
PATCHES := series/resolute/patches/caramos-new-app-icon.patch series/resolute/patches/caramos-start-pkexec-apps.patch \
	series/resolute/patches/caramos-quit-with-settings-open.patch
CHANGELOG_ENTRY := series/resolute/changelog-entry.txt
