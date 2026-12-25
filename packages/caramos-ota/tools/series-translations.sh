#!/usr/bin/env bash
# The words that CaramOS changes in other programs' catalogs for one series only (series/README.md, "Words").
#
#   series-translations.sh series/<suite> <the package's folder>
#
# series/<suite>/po/<domain>/<language>.po -> <folder>/usr/share/locale/<language>/LC_MESSAGES/<domain>.mo, joined with
# po/<domain>/<language>.po where that is there: both would be the same file, and the series' words win.
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "Usage: $0 series/<suite> <the package's folder>" >&2
  exit 2
fi
series="$1"
folder="$2"
joined="$(mktemp)"
trap 'rm -f -- "${joined}"' EXIT
for po in "${series}"/po/*/*.po; do
  [[ -f "${po}" ]] || continue
  domain="$(basename "$(dirname "${po}")")"
  language="$(basename "${po}" .po)"
  files=("${po}")
  if [[ -f "po/${domain}/${language}.po" ]]; then
    files+=("po/${domain}/${language}.po")
  fi
  msgcat --use-first --output-file="${joined}" "${files[@]}"
  install -d -m 0755 "${folder}/usr/share/locale/${language}/LC_MESSAGES"
  msgfmt --check --output-file="${folder}/usr/share/locale/${language}/LC_MESSAGES/${domain}.mo" "${joined}"
done
