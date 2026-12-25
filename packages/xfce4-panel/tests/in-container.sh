#!/bin/sh
# `make test`: runs as root in a new container of the package's series, with this folder at /tests and the built packages
# at /debs.
# First Ubuntu's panel, where the fault has to show (else the test sees nothing), then ours, where every case passes.
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends xfce4-panel xfwm4 xvfb dbus xfconf python3-xlib procps \
  adwaita-icon-theme strace >/dev/null

# The tray inside the panel's process, as caramos-settings-xfce makes it (patches/systray-in-panel of caramos-desktop).
in_panel() {
  entry=/usr/share/xfce4/panel/plugins/systray.desktop
  sed -i 's/^X-XFCE-Internal=FALSE$/X-XFCE-Internal=true/' "$entry"
  grep -qx 'X-XFCE-Internal=true' "$entry"
}

echo "== Ubuntu's $(dpkg-query -W xfce4-panel)"
in_panel
# Xfce cured the tray icons itself in 4.20.4: only 4.18 has to show that fault.
if dpkg --compare-versions "$(dpkg-query -W -f='${Version}' xfce4-panel)" lt 4.20.4 &&
    python3 -B /tests/tray_cases.py bottom; then
  echo "The icons show with Ubuntu's panel too: is the patch still needed?" >&2
  exit 1
fi
if python3 -B /tests/restart_cases.py; then
  echo "Ubuntu's panel is there after a restart too: is the patch still needed?" >&2
  exit 1
fi
version=$(cat /debs/version)
dpkg -i "/debs/xfce4-panel_${version}_"*.deb "/debs/libxfce4panel-2.0-4_${version}_"*.deb >/dev/null
echo "== Ours: $(dpkg-query -W xfce4-panel)"
in_panel
python3 -B /tests/tray_cases.py
python3 -B /tests/restart_cases.py
