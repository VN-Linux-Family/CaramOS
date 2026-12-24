#!/usr/bin/env bash
# fill.sh DEB URL OUT: writes OUT, the script of the one line on the website, from the template beside this file, with
# the version, the address and the SHA-256 of DEB (make web; docs/release-process.md, "Một dòng lệnh"). It refuses a
# package that is not released (UNRELEASED in its changelog), a missing value, and an address that is not https or does
# not end in the name of the file.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
TEMPLATE="$HERE/install-caramos-mint.sh"

fail() {
    printf 'make web: %s\n' "$*" >&2
    exit 1
}

[ $# -eq 3 ] || fail 'usage: fill.sh DEB URL OUT'
deb=$1 url=$2 out=$3
[ -n "$deb" ] || fail 'no .deb given (WEB_DEB=…)'
[ -n "$url" ] || fail 'no address given: make web URL=https://…/caramos-convert_<version>_all.deb'
[ -n "$out" ] || fail 'no output file given'
[ -f "$deb" ] || fail "$deb: no such file; build it first (make deb)"

package=$(dpkg-deb -f "$deb" Package)
version=$(dpkg-deb -f "$deb" Version)
[ "$package" = caramos-convert ] || fail "$deb: a package of $package, not of caramos-convert"
[ -n "$version" ] || fail "$deb: no version"
name="caramos-convert_${version}_all.deb"
[ "$(basename "$deb")" = "$name" ] || fail "$deb: the file of version $version is called $name"

# The first line of the package's own changelog: `caramos-convert (1.0.0) noble; urgency=medium`.
head=$(dpkg-deb --fsys-tarfile "$deb" | tar -xOf - ./usr/share/doc/caramos-convert/changelog.gz | gzip -dc | head -n 1)
distribution=$(printf '%s\n' "$head" | sed -n 's/^[^ ]* ([^)]*) \([^;]*\);.*/\1/p')
[ -n "$distribution" ] || fail "$deb: no distribution in the first line of its changelog: $head"
case " $distribution " in
    *UNRELEASED*) fail "$deb is not released: its changelog says UNRELEASED (docs/release-process.md, step 1 of the section about caramos-convert)" ;;
esac

case "$url" in
    https://*) ;;
    *) fail "$url: the address must begin with https://" ;;
esac
case "$url" in
    *[[:space:]\'\"\\\$\`?#\|\&]* | *'['* | *']'* | *'{'* | *'}'*) fail "$url: the address must not have spaces, quotes, brackets, ?, #, | or &" ;;
esac
case "$url" in
    https://?*/"$name") ;;
    *) fail "$url: the address must end in /$name, the name of the file" ;;
esac

sha256=$(sha256sum "$deb" | cut -d ' ' -f 1)
[ "${#sha256}" -eq 64 ] || fail "$deb: no SHA-256"

temporary="$out.$$"
trap 'rm -f -- "$temporary"' EXIT
mkdir -p "$(dirname "$out")"
# '|' does not occur in any of the three values (checked above).
sed -e "s|^DEB_VERSION='@VERSION@'$|DEB_VERSION='$version'|" \
    -e "s|^DEB_URL='@URL@'$|DEB_URL='$url'|" \
    -e "s|^DEB_SHA256='@SHA256@'$|DEB_SHA256='$sha256'|" "$TEMPLATE" >"$temporary"
for line in "DEB_VERSION='$version'" "DEB_URL='$url'" "DEB_SHA256='$sha256'"; do
    [ "$(grep -cxF "$line" "$temporary")" = 1 ] || fail "the template has no place for: $line"
done
if grep -n '@VERSION@\|@URL@\|@SHA256@' "$temporary" >&2; then
    fail 'a place of the template is left'
fi
bash -n "$temporary" || fail 'the filled script is no valid bash'
chmod 0644 "$temporary"
mv -f -- "$temporary" "$out"
trap - EXIT
printf '%s\n' "$out: caramos-convert $version" "  $url" "  sha256 $sha256"
