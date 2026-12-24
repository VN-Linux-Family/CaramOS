#!/bin/sh
# `make test`: runs as root in a new Ubuntu 26.04 container, with this folder at /tests and the built packages at /debs.
# First Ubuntu's display settings, where the fault has to show (else the test sees nothing), then ours.
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends xfce4-settings python3-gi gir1.2-gtk-3.0 gir1.2-atspi-2.0 \
  at-spi2-core dbus-daemon xfconf xvfb xauth x11-xserver-utils locales >/dev/null
sed -i 's/^# *vi_VN UTF-8/vi_VN UTF-8/' /etc/locale.gen && locale-gen >/dev/null
countdown() {
  xvfb-run -a env GTK_MODULES=gail:atk-bridge LC_ALL=C.UTF-8 dbus-run-session -- \
    timeout 90 python3 -B /tests/countdown.py /usr/bin/xfce4-display-settings
}
echo "== Ubuntu's $(dpkg-query -W xfce4-settings)"
if xvfb-run -a env LC_ALL=vi_VN.UTF-8 python3 -B /tests/scale_field.py /usr/bin/xfce4-display-settings; then
  echo "The scale field reads 1.25 with Ubuntu's build too: is the patch still needed?" >&2
  exit 1
fi
status=0; countdown || status=$?
if [ "$status" != 1 ]; then
  echo "The countdown over an old Default: status $status with Ubuntu's build, where 1 (the fault) was expected" >&2
  exit 1
fi
version=$(cat /debs/version)
dpkg -i "/debs/xfce4-settings_${version}_"*.deb >/dev/null
echo "== Ours: $(dpkg-query -W xfce4-settings)"
xvfb-run -a env LC_ALL=vi_VN.UTF-8 python3 -B /tests/scale_field.py /usr/bin/xfce4-display-settings
countdown
