# Resolute's OpenSC 0.27.0~rc1. None of the five fixes is in it. 0002 to 0004 are the files that noble uses, 0001 is
# upstream's own commit, which fits 0.27 as it is, and 0005 is the pull request carried over to 0.27 (README.md).
# The number ends in caramos1, without a +: an Ubuntu update (0.27.0~rc1-1ubuntu0.1) must win over it.
UBUNTU_VERSION := 0.27.0~rc1-1
VERSION := 0.27.0~rc1-1caramos1
UBUNTU_FILES := \
	440ff0d346b53d2e9b5eab66a85c906902d59ce2d58738da1d3ed0b3935ec7c9:opensc_0.27.0~rc1-1.dsc \
	9177217f9efca256dd1fb679c7da90669d59dae9b287126b3d1771e7492f5441:opensc_0.27.0~rc1.orig.tar.gz \
	49d13c431c4928b46702e19d8e5c7469d0b8e618a30e12912dafc37bf14f79ce:opensc_0.27.0~rc1-1.debian.tar.xz
PATCHES := series/resolute/patches/caramos-0001-epass2003-pin-cmd-867f25a4.patch \
	patches/caramos-0002-sm-retry-after-6988-ca31e3b1.patch \
	patches/caramos-0003-epass2003-reestablish-sm-64184620.patch \
	patches/caramos-0004-sm-check-open-on-retry-bf9e8190.patch \
	series/resolute/patches/caramos-0005-epass2003-mscp-pkcs15-emulator-pr3835.patch
CHANGELOG_ENTRY := series/resolute/changelog-entry.txt
