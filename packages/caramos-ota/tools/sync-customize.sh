#!/bin/bash
# Bring Tùy biến (the Customize app) into this package from caramos-looks at a tag or commit:
#
#     tools/sync-customize.sh v0.2.0
#
# (A second argument, a local clone, tries a branch before it is merged; SOURCE then names that clone.)
# caramos-looks (https://github.com/VN-Linux-Family/caramos-looks) holds the app, its modules and looks, and builds
# what a machine runs with `tools/build.py` (Pillow needed). This copies that build into
# usr/share/caramos-ota/customize and the applet it brings into usr/share/caramos-ota/applets, and writes which commit
# it came from into usr/share/caramos-ota/customize/SOURCE. Icon sets, themes, cursors and the wallpapers are not
# copied: Tùy biến downloads them from the caramos-looks release when a look needs them, signed with the key in
# usr/share/caramos-ota/customize/caramos-looks-release.gpg. Edit the app in caramos-looks, never here.
set -euo pipefail

ref=${1:?usage: tools/sync-customize.sh <caramos-looks tag or commit> [caramos-looks clone, to try a branch]}
repo=${2:-https://github.com/VN-Linux-Family/caramos-looks}
here=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

git clone -q "$repo" "$work/src"
git -C "$work/src" -c advice.detachedHead=false checkout -q "$ref"
"${PYTHON:-python3}" "$work/src/tools/build.py" "$work/dist" >/dev/null

rsync -a --delete "$work/dist/look/" "$here/usr/share/caramos-ota/customize/"
for applet in "$work"/dist/applets/*/; do
    rsync -a --delete "$applet" "$here/usr/share/caramos-ota/applets/$(basename "$applet")/"
done
find "$here/usr/share/caramos-ota/customize" -name __pycache__ -prune -exec rm -rf {} +
{
    echo "repository $repo"
    echo "commit $(git -C "$work/src" rev-parse HEAD)"
    echo "version $(git -C "$work/src" describe --tags --always)"
} > "$here/usr/share/caramos-ota/customize/SOURCE"
echo "Tùy biến from caramos-looks $(git -C "$work/src" describe --tags --always)"
