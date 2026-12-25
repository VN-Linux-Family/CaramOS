#!/bin/sh
# `make test`: runs as root in a new Ubuntu 26.04 container, with this folder at /tests and the built packages at /debs.
# First Ubuntu's program, where each fault has to show (else the test sees nothing), then ours.
set -eu
export DEBIAN_FRONTEND=noninteractive
# Docker's Ubuntu leaves translations out of every package that it installs.
rm -f /etc/dpkg/dpkg.cfg.d/excludes
apt-get update -qq
apt-get install -y -qq --no-install-recommends xfce4-taskmanager xfconf python3-gi gir1.2-atspi-2.0 at-spi2-core \
  xvfb xauth dbus-x11 locales gettext >/dev/null
sed -i 's/^# *vi_VN UTF-8/vi_VN UTF-8/' /etc/locale.gen && locale-gen >/dev/null
export LC_ALL=vi_VN.UTF-8 NO_AT_BRIDGE=0

# Stand-ins for the loaders: the command line that a person sees, without a sandbox, which a container does not allow.
mkdir -p /usr/libexec/glycin-loaders/2+
for file in /usr/libexec/glycin-loaders/2+/stand-in /usr/bin/glycin-thumbnailer /usr/bin/bwrap-stand-in; do
  printf '#!/bin/sh\nsleep "$1"\n' >"$file"
  chmod +x "$file"
done

look() { xvfb-run -a dbus-run-session -- python3 -B /tests/look.py; }

echo "== Ubuntu's $(dpkg-query -W xfce4-taskmanager)"
if look; then
  echo "Ubuntu's task manager is right too: are the patches still needed?" >&2
  exit 1
fi
version=$(cat /debs/version)
dpkg -i "/debs/xfce4-taskmanager_${version}_"*.deb >/dev/null
echo "== Ours: $(dpkg-query -W xfce4-taskmanager)"
look
