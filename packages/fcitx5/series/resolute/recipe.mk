# Resolute's fcitx5 5.1.19, with the same two patches: both faults are still in it.
# The number ends in caramos1, without a +: an Ubuntu update (5.1.19-1ubuntu0.1) must win over it.
UBUNTU_VERSION := 5.1.19-1
VERSION := 5.1.19-1caramos1
UBUNTU_FILES := \
	8781598d708f2a0d8c24dbeb8691a7b1a2da8652ea7996e9d5d69dbc786f4c1f:fcitx5_5.1.19-1.dsc \
	8957c0a5bbd3caad42215496c21666abefe3be7399a38928639f3bb484ed6a1b:fcitx5_5.1.19.orig.tar.xz \
	ddc83bcc4a08ca5e3a26522b9f78cd250ade5167fdeb27371693e953738b0ddf:fcitx5_5.1.19-1.debian.tar.xz
# A false alarm, in Ubuntu's own package too: the script turns extglob on while it runs, `bash -n` reads it without.
LINTIAN_OVERRIDE := fcitx5: shell-script-fails-syntax-check [usr/bin/fcitx5-diagnose]
