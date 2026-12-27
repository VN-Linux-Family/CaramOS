#!/bin/sh
# `make test`: runs as root in a new Ubuntu 26.04 container, with this folder at /tests and the built packages at /debs.
# First Ubuntu's programs, where each fault has to show (else the test sees nothing), then ours.
set -eu
export DEBIAN_FRONTEND=noninteractive
# Docker's Ubuntu leaves translations out of every package that it installs.
rm -f /etc/dpkg/dpkg.cfg.d/excludes
apt-get update -qq
apt-get install -y -qq --no-install-recommends xfce4-settings python3-gi gir1.2-gtk-3.0 gir1.2-atspi-2.0 at-spi2-core \
  python3-xlib procps glycin-loaders xvfb xauth x11-xserver-utils xfconf dbus dbus-x11 locales xserver-xorg-core \
  xserver-xorg-video-dummy gcc libc6-dev libxrandr-dev >/dev/null
gcc -shared -fPIC -o /tmp/unplugged-display.so /tests/unplugged-display.c -ldl
sed -i 's/^# *vi_VN UTF-8/vi_VN UTF-8/' /etc/locale.gen && locale-gen >/dev/null
export LC_ALL=vi_VN.UTF-8

scale_field() { xvfb-run -a python3 -B /tests/scale_field.py /usr/bin/xfce4-display-settings; }
countdown() {
  xvfb-run -a env GTK_MODULES=gail:atk-bridge LC_ALL=C.UTF-8 dbus-run-session -- \
    timeout 90 python3 -B /tests/countdown.py /usr/bin/xfce4-display-settings
}
# 77: Xorg does not start here, as in a container that lets it have no display. The other tests need only Xvfb.
two_displays() {  # a test's name and what it gets
  Xorg :77 -config /tests/two-displays.conf -noreset -nolisten tcp -logfile /tmp/two-displays.log >/dev/null 2>&1 &
  server=$!; found=77
  for _ in $(seq 20); do
    if DISPLAY=:77 xrandr >/dev/null 2>&1; then found=0; break; fi
    sleep 1
  done
  if [ "$found" = 77 ]; then
    kill $server 2>/dev/null || true; wait $server || true
    return 77
  fi
  DISPLAY=:77 GTK_MODULES=gail:atk-bridge LC_ALL=C.UTF-8 dbus-run-session -- \
    timeout 150 python3 -B "/tests/$@" || found=$?
  kill $server; wait $server || true
  return $found
}
mirror_two_displays() { two_displays mirror_two_displays.py /usr/bin/xfce4-display-settings; }
size_after_a_projector() { two_displays size_after_a_projector.py /tmp/unplugged-display.so; }
clipboard() {
  xvfb-run -a dbus-run-session -- sh -c 'xfsettingsd --replace >/tmp/xfsettingsd.log 2>&1 & sleep 2
    python3 -B "/tests/$0"; status=$?; pkill -x xfsettingsd || kill $! 2>/dev/null; exit $status' "$1"
}
kept_pictures() { clipboard kept_pictures.py; }
readers_that_vanish() { clipboard readers_that_vanish.py; }

# Each menu entry has a Vietnamese name, description and search words.
vietnamese_entries() {
  missing=0
  for entry in $(dpkg -L xfce4-settings xfce4-helpers | grep '\.desktop$' | grep -E '/(applications|autostart)/'); do
    for key in Name Comment Keywords; do
      if grep -q "^$key=" "$entry" && ! grep -q "^$key\[vi\]=." "$entry"; then
        echo "$entry: no $key in Vietnamese"; missing=1
      fi
    done
  done
  return $missing
}

echo "== Ubuntu's $(dpkg-query -W xfce4-settings)"
if scale_field; then
  echo "The scale field reads 1.25 with Ubuntu's build too: is the patch still needed?" >&2
  exit 1
fi
status=0; countdown || status=$?
if [ "$status" != 1 ]; then
  echo "The countdown over an old Default: status $status with Ubuntu's build, where 1 (the fault) was expected" >&2
  exit 1
fi
status=0; mirror_two_displays || status=$?
with_two_displays=yes
if [ "$status" = 77 ]; then
  with_two_displays=no
  echo "SKIPPED, mirror on a smaller display: Xorg with two displays does not start here" >&2
  grep '(EE)' /tmp/two-displays.log >&2 || true
elif [ "$status" != 1 ]; then
  echo "Mirror on a smaller display: status $status with Ubuntu's build, where 1 (nothing happens) was expected" >&2
  exit 1
fi
if [ "$with_two_displays" = yes ]; then
  status=0; size_after_a_projector || status=$?
  if [ "$status" != 1 ]; then
    echo "The size after a projector: status $status with Ubuntu's build, where 1 (it stays small) was expected" >&2
    exit 1
  fi
fi
if kept_pictures; then
  echo "Ubuntu's xfsettingsd keeps the pictures too: is the patch still needed?" >&2
  exit 1
fi
if readers_that_vanish; then
  echo "Ubuntu's xfsettingsd lives on and lets go of the old pictures too: is the patch still needed?" >&2
  exit 1
fi
if vietnamese_entries; then
  echo "Ubuntu's menu entries are in Vietnamese too: is the patch still needed?" >&2
  exit 1
fi
version=$(cat /debs/version)
dpkg -i "/debs/xfce4-settings_${version}_"*.deb "/debs/xfce4-helpers_${version}_"*.deb >/dev/null
echo "== Ours: $(dpkg-query -W xfce4-settings)"
scale_field
countdown
if [ "$with_two_displays" = yes ]; then
  mirror_two_displays
  size_after_a_projector
fi
kept_pictures
readers_that_vanish
vietnamese_entries
if [ -e /usr/share/locale/vi/LC_MESSAGES/xfce4-settings.mo ]; then
  echo "The package has a Vietnamese catalogue of its own, which would hide caramos-desktop's" >&2
  exit 1
fi
