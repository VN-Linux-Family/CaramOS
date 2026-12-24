#!/bin/bash
# build-debs.sh OUT: the CaramOS packages of the trial image, from a copy that to-resolute.sh has changed, four at a time, without their tests.
# All of them are "Architecture: all", so any Debian-like system with debhelper builds them. fcitx5, veyon and fastfetch stay Mint 27's own.
set -u; TOP=$(pwd); OUT=$1; W=$(mktemp -d); trap 'rm -rf -- "$W"' EXIT; mkdir -p "$OUT" "$W/tree"
tar --exclude=./.git -cf - . | tar -C "$W/tree" -xf -; python3 -I -B tools/build/stamp_test_build.py --tree "$W/tree" --n 0 || exit 1; bash tools/trial-2.0/to-resolute.sh "$W/tree" || exit 1
one() { p=$1; mkdir -p "$W/$p"; cp -a "$W/tree" "$W/$p/t"; cd "$W/$p/t/packages/$p" || return 1
  { printf '%s (%s+26.04.1) resolute; urgency=medium\n\n  * Trial build for resolute.\n\n -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  %s\n\n' "$(dpkg-parsechangelog -S Source)" "$(dpkg-parsechangelog -S Version)" "$(date -R)"; cat debian/changelog; } > ../cl; cat ../cl > debian/changelog
  dpkg-checkbuilddeps 2>&1 | sed "s/^/$p: /"; DEB_BUILD_OPTIONS=nocheck dpkg-buildpackage -d -us -uc -b > "$OUT/$p.log" 2>&1; s=$?; [ $s = 0 ] && cp ../*.deb "$OUT/"; echo "$p: exit $s"; [ $s = 0 ] || tail -15 "$OUT/$p.log"; }
for p in caramos-desktop caramos-artwork caramos-ota caramos-app-center; do one $p & done; wait; ls -l "$OUT"/*.deb
