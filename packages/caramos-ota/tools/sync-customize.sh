#!/bin/bash
# Bring CaramOS Looks into this package from caramos-looks at a tag or commit:
#
#     tools/sync-customize.sh v0.2.0
#
# (A second argument, a local clone, tries a branch before it is merged; SOURCE then names that clone.)
# caramos-looks (https://github.com/VN-Linux-Family/caramos-looks) holds the app, its modules and looks, and builds
# what a machine runs with `tools/build.py` (Pillow needed). This copies that build into
# usr/share/caramos-ota/customize and the applet it brings into usr/share/caramos-ota/applets, and writes which commit
# it came from into usr/share/caramos-ota/customize/SOURCE. Icon sets, themes, cursors and the wallpapers are not
# copied: CaramOS Looks downloads them from the caramos-looks release when a look needs them, signed with the key in
# usr/share/caramos-ota/customize/caramos-looks-release.gpg. Edit the app in caramos-looks, never here.
#
# One exception: the sets of CaramOS's own look (preset caramos-dark, the default of a new account since 1.6.0), built
# here with caramos-looks' tools/packs.py from the fork commit its catalog pins, go to usr/share/themes, so a fresh
# install puts that look on at its first login without a network. Their mark says "packaged": CaramOS Looks never
# downloads them again (download.PACKAGED); the next sync does.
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

# The default look's sets: those `preset caramos-dark` needs (both halves), made by the catalog entries providing them.
"${PYTHON:-python3}" - "$work/src" "$work/dist/look" "$work/packs" <<'EOF'
import pathlib, sys
src, look, out = (pathlib.Path(a) for a in sys.argv[1:])
sys.argv = [sys.argv[0], str(out)]  # packs.py builds into its first argument
sys.path[:0] = [str(look), str(src / "tools")]
import download, engine, packs
mods = engine.load_modules()
preset = engine.load_preset("caramos-dark")
wanted = download.wanted_by_part(mods, engine.resolve(mods, preset["modules"], preset["variant"]))
keys = sorted({k for ks in wanted.values() for k in ks})
# Themes, and since caramos-looks #341 (21/12) the Windows look's cursors the CaramOS look uses too.
assert keys and all(k.split("/", 1)[0] in ("themes", "icons") for k in keys), keys
out.mkdir(parents=True)
for entry in packs.catalog():
    if {k.split("/", 1)[1] for k in keys} & set(entry["provides"]):
        fork = packs.fetch(entry)
        made = packs.RECIPES[entry["recipe"]](fork)
        if entry["kind"] == "themes":   # as packs.main() does: lighter for every GTK 3 app
            for theme in made:
                packs.lean_gtk(theme)
        packs.credits(made, entry, fork)
bad = packs.check(out)
assert not bad, bad[:20]
for k in keys:
    (out / k / download.MARK).write_text(download.PACKAGED + "\n")
(out / "KEYS").write_text("".join(k + "\n" for k in keys))  # only these sets go in the package
EOF
while read -r key; do
    rsync -a --delete "$work/packs/$key/" "$here/usr/share/$key/"
done < "$work/packs/KEYS"
{
    echo "repository $repo"
    echo "commit $(git -C "$work/src" rev-parse HEAD)"
    echo "version $(git -C "$work/src" describe --tags --always)"
} > "$here/usr/share/caramos-ota/customize/SOURCE"
echo "CaramOS Looks from caramos-looks $(git -C "$work/src" describe --tags --always)"
