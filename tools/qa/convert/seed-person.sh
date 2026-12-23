#!/usr/bin/env bash
# seed-person.sh: make a caramconv-* machine look like a person's Linux Mint that was used for a while (qa.md 2.4,
# plan-phase-3.md Task 10). Run as root inside the machine: make-vm.sh seed NAME [--input-method].
#
#   seed-person.sh [--user caram] [--input-method] [--dry-run]
#
# What it does, the same way every time:
# - the main account's look, as qa.md 2.4's "đã chỉnh" list for Mint: Cinnamon (own wallpaper, Mint-Y-Dark-Aqua,
#   one applet less (the corner bar) and Weather added, panel at the top, two more pinned programs, another screenshot
#   key, interface font size 11) or Xfce (own wallpaper, theme, panel 36 px and at the top, clock plugin taken out, another
#   screenshot key); on both, Firefox opens PDF files (mimeapps.list) and an autostart entry of the person's own.
#   The CaramOS-only items of 2.4 (lunar calendar, CaramOS's clock plugin, Fcitx's order) have nothing to change on
#   Mint and are left out;
# - VLC removed when the machine has it, Hypnotix otherwise (a program that came with the machine and was taken away);
# - a third-party PPA (git-core) with git installed from it, and a Flatpak (Flatseal) from Flathub;
# - a second account, ban2, that logged in once;
# - documents in both accounts, with their sha256 in /var/lib/caramconv/documents.sha256 (checked after a run with
#   sha256sum -c);
# - /var/lib/caramconv/user-choices.txt: every value set above, which A2 / TC-CONV-14 compare against.
# With --input-method, two more accounts (TC-CONV-17):
# - gobamboo: ibus-bamboo, ~/.xinputrc with "run_im ibus", and GTK_IM_MODULE=ibus with its companions in ~/.profile;
# - gounikey: fcitx5 with fcitx5-unikey, chosen with im-config; Unikey itself is added afterwards through Fcitx's own
#   settings window, in that account's session: make-vm.sh drive NAME fcitx5-add-unikey --out DIR.
#
# CARAMCONV_ROOT (tests) is another place for the mark and Mint's info file, with --dry-run only.
#
# It refuses on any computer without /etc/caramconv-machine, which only make-vm.sh base writes: never on the host,
# never on a person's computer.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

ROOT="${CARAMCONV_ROOT:-}"
MARK="${ROOT}/etc/caramconv-machine"
STATE="${ROOT}/var/lib/caramconv"
SECOND_USER=ban2
PASSWORD=caram123
PPA=ppa:git-core/ppa
FLATPAK=com.github.tchx84.Flatseal
WEATHER_APPLET=weather@mockturtl
DRY_RUN=0
PICTURE=""

die() {
  echo "seed-person.sh: $*" >&2
  exit 1
}

# Runs a command that changes the machine; with --dry-run it is only printed.
act() {
  if [[ "${DRY_RUN}" == 1 ]]; then
    printf '+'
    printf ' %q' "$@"
    printf '\n'
  else
    "$@"
  fi
}

choice() {
  # One value set for the person: "account<TAB>what<TAB>value" in user-choices.txt.
  if [[ "${DRY_RUN}" == 1 ]]; then
    printf '= %s\t%s\t%s\n' "$1" "$2" "$3"
  else
    printf '%s\t%s\t%s\n' "$1" "$2" "$3" >>"${STATE}/user-choices.txt"
  fi
}

# --- the two input method accounts: their files are written here, as the person would have written them ----------

# ~/.xinputrc and the lines of ~/.profile of somebody who set up ibus-bamboo by its own instructions.
bamboo_files() {
  local home="$1"
  printf '%s\n' '# im-config(8) generated' 'run_im ibus' >"${home}/.xinputrc" || return 1
  # Once, however often this runs.
  grep -qsxF '# ibus-bamboo' "${home}/.profile" && return 0
  {
    printf '\n# ibus-bamboo\n'
    printf '%s\n' 'export GTK_IM_MODULE=ibus' 'export QT_IM_MODULE=ibus' 'export XMODIFIERS=@im=ibus'
  } >>"${home}/.profile" || return 1
}

# ~/.xinputrc of somebody who chose Fcitx 5 in im-config; ~/.profile stays as the system made it.
unikey_files() {
  local home="$1"
  printf '%s\n' '# im-config(8) generated' 'run_im fcitx5' >"${home}/.xinputrc" || return 1
}

# --- steps ---------------------------------------------------------------------------------------------------------

as_user() {
  # A command as the account, on its own session bus when it is logged in, on a private one otherwise.
  local user="$1" uid bus
  shift
  if [[ "${DRY_RUN}" == 1 ]]; then
    printf '+ as %s:' "${user}"
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  uid="$(id -u "${user}")"
  bus="/run/user/${uid}/bus"
  if [[ -S "${bus}" ]]; then
    act runuser -u "${user}" -- env DBUS_SESSION_BUS_ADDRESS="unix:path=${bus}" "$@"
  else
    act runuser -u "${user}" -- dbus-run-session -- "$@"
  fi
}

user_home() {
  local home
  home="$(getent passwd "$1" | cut -d: -f6)" || true
  printf '%s\n' "${home:-/home/$1}"
}

edition() {
  # cinnamon or xfce, from Mint's own info file.
  local desktop
  desktop="$(sed -n 's/^EDITION="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' "${ROOT}/etc/linuxmint/info" | head -n1)"
  case "${desktop,,}" in
    *cinnamon*) echo cinnamon ;;
    *xfce*) echo xfce ;;
    *) die "this machine is neither Cinnamon nor Xfce (${desktop}); nothing to set for qa.md 2.4" ;;
  esac
}

wallpaper() {
  # A picture of the person's own: a plain 1920x1080 PNG, made here. Its path goes into PICTURE.
  local user="$1" file
  file="$(user_home "${user}")/Pictures/hinh-nen-cua-toi.png"
  PICTURE="${file}"
  act install -d -o "${user}" -g "${user}" "$(dirname "${file}")"
  act runuser -u "${user}" -- python3 -c '
import struct, sys, zlib
w, h = 1920, 1080
row = b"\x00" + bytes((30, 90, 140)) * w
def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
png += chunk(b"IDAT", zlib.compress(row * h, 9)) + chunk(b"IEND", b"")
open(sys.argv[1], "wb").write(png)
' "${file}"
}

# gsettings' list of applets on stdin, the person's on stdout: one of Mint's own less, the Weather applet more. Mint
# 22.3's default list has both of the two named here; the first that is there goes. The list of a second run stays as it
# is.
person_applets() {
  python3 -c '
import ast, sys
items = ast.literal_eval(sys.stdin.read().strip())
def named(uuid):
    return [a for a in items if a.split(":")[3:4] == [uuid]]
if not named(sys.argv[1]):
    gone = next(filter(None, map(named, ("cornerbar@cinnamon.org", "printers@cinnamon.org"))), None)
    if gone is None:
        sys.exit("no applet to take away: neither cornerbar nor printers is on the panel")
    items = [a for a in items if a not in gone] + ["panel1:right:0:" + sys.argv[1] + ":90"]
print(repr(items))
' "${WEATHER_APPLET}"
}

cinnamon_look() {
  local user="$1" picture="$2" home font applets
  home="$(user_home "${user}")"
  as_user "${user}" gsettings set org.cinnamon.desktop.background picture-uri "file://${picture}"
  choice "${user}" org.cinnamon.desktop.background/picture-uri "file://${picture}"
  as_user "${user}" gsettings set org.cinnamon.desktop.interface gtk-theme Mint-Y-Dark-Aqua
  as_user "${user}" gsettings set org.cinnamon.theme name Mint-Y-Dark-Aqua
  choice "${user}" org.cinnamon.desktop.interface/gtk-theme Mint-Y-Dark-Aqua
  choice "${user}" org.cinnamon.theme/name Mint-Y-Dark-Aqua
  as_user "${user}" gsettings set org.cinnamon panels-enabled "['1:0:top']"
  choice "${user}" org.cinnamon/panels-enabled "['1:0:top']"
  as_user "${user}" gsettings set org.cinnamon.desktop.keybindings.media-keys screenshot "['<Shift><Super>s']"
  choice "${user}" org.cinnamon.desktop.keybindings.media-keys/screenshot "['<Shift><Super>s']"
  # The interface font keeps its family, size 11.
  if [[ "${DRY_RUN}" == 1 ]]; then
    font="Ubuntu 11"
  else
    font="$(runuser -u "${user}" -- dbus-run-session -- gsettings get org.cinnamon.desktop.interface font-name | tr -d "'")"
    font="${font% *} 11"
  fi
  as_user "${user}" gsettings set org.cinnamon.desktop.interface font-name "${font}"
  choice "${user}" org.cinnamon.desktop.interface/font-name "${font}"
  # One applet less (the corner bar), the Weather applet from Cinnamon Spices more.
  act install -d -o "${user}" -g "${user}" "${home}/.local/share/cinnamon/applets"
  act runuser -u "${user}" -- python3 -c '
import io, sys, urllib.request, zipfile
data = urllib.request.urlopen("https://cinnamon-spices.linuxmint.com/files/applets/" + sys.argv[1] + ".zip", timeout=60).read()
zipfile.ZipFile(io.BytesIO(data)).extractall(sys.argv[2])
' "${WEATHER_APPLET}" "${home}/.local/share/cinnamon/applets"
  if [[ "${DRY_RUN}" == 1 ]]; then
    applets="<enabled-applets without cornerbar@cinnamon.org, with ${WEATHER_APPLET}>"
  else
    applets="$(runuser -u "${user}" -- dbus-run-session -- gsettings get org.cinnamon enabled-applets |
      person_applets)"
  fi
  as_user "${user}" gsettings set org.cinnamon enabled-applets "${applets}"
  choice "${user}" org.cinnamon/enabled-applets "${applets}"
  # Two more programs pinned in the grouped window list (its settings file exists after the first login).
  act runuser -u "${user}" -- python3 -c '
import glob, json, os, sys
files = glob.glob(os.path.expanduser("~/.config/cinnamon/spices/grouped-window-list@cinnamon.org/*.json"))
if not files:
    sys.exit("no settings of the grouped window list: log in once before seed-person.sh")
for path in files:
    data = json.load(open(path))
    pinned = data["pinned-apps"]["value"]
    for app in ("libreoffice-writer.desktop", "org.gnome.Calculator.desktop"):
        if app not in pinned:
            pinned.append(app)
    json.dump(data, open(path, "w"), indent=4)
'
  choice "${user}" grouped-window-list/pinned-apps "+libreoffice-writer.desktop +org.gnome.Calculator.desktop"
}

xfce_look() {
  local user="$1" picture="$2"
  as_user "${user}" xfconf-query -c xfce4-desktop -p /backdrop/screen0/monitorVirtual-1/workspace0/last-image -n -t string -s "${picture}"
  choice "${user}" xfce4-desktop/backdrop/screen0/monitorVirtual-1/workspace0/last-image "${picture}"
  as_user "${user}" xfconf-query -c xsettings -p /Net/ThemeName -s Mint-Y-Dark-Aqua
  choice "${user}" xsettings/Net/ThemeName Mint-Y-Dark-Aqua
  as_user "${user}" xfconf-query -c xfwm4 -p /general/theme -s Mint-Y-Dark-Aqua
  choice "${user}" xfwm4/general/theme Mint-Y-Dark-Aqua
  as_user "${user}" xfconf-query -c xfce4-panel -p /panels/panel-1/size -s 36
  choice "${user}" xfce4-panel/panels/panel-1/size 36
  as_user "${user}" xfconf-query -c xfce4-panel -p /panels/panel-1/position -s "p=6;x=0;y=0"
  choice "${user}" xfce4-panel/panels/panel-1/position "p=6;x=0;y=0"
  as_user "${user}" xfconf-query -c xfce4-keyboard-shortcuts -p "/commands/custom/<Shift><Super>s" -n -t string -s "xfce4-screenshooter -r"
  choice "${user}" "xfce4-keyboard-shortcuts/commands/custom/<Shift><Super>s" "xfce4-screenshooter -r"
  # The clock plugin out of panel 1's list.
  # In one shell on the session's own bus, as the values above: the xfconfd there would write its list over another's.
  as_user "${user}" bash -c '
set -euo pipefail
ids=$(xfconf-query -c xfce4-panel -p /panels/panel-1/plugin-ids | tail -n +3)
args=()
for id in ${ids}; do
  [ "$(xfconf-query -c xfce4-panel -p /plugins/plugin-${id} 2>/dev/null)" = clock ] && continue
  args+=(-t int -s "${id}")
done
xfconf-query -c xfce4-panel -p /panels/panel-1/plugin-ids --force-array "${args[@]}"
'
  choice "${user}" xfce4-panel/panels/panel-1/plugin-ids "without clock"
}

both_look() {
  local user="$1" home
  home="$(user_home "${user}")"
  act runuser -u "${user}" -- mkdir -p "${home}/.config/autostart"
  act runuser -u "${user}" -- xdg-mime default firefox.desktop application/pdf
  choice "${user}" mimeapps.list/application/pdf firefox.desktop
  if [[ "${DRY_RUN}" == 1 ]]; then
    printf '+ write %q\n' "${home}/.config/autostart/nhac-viec.desktop"
  else
    runuser -u "${user}" -- tee "${home}/.config/autostart/nhac-viec.desktop" >/dev/null <<'EOF'
[Desktop Entry]
Type=Application
Name=Nhắc việc
Exec=sh -c 'date >> "$HOME/.nhac-viec.log"'
X-GNOME-Autostart-enabled=true
EOF
  fi
  choice "${user}" autostart nhac-viec.desktop
}

documents() {
  local user="$1" dir
  dir="$(user_home "${user}")/Documents"
  act runuser -u "${user}" -- mkdir -p "${dir}/Công việc"
  if [[ "${DRY_RUN}" == 1 ]]; then
    printf '+ write documents of %s into %q\n' "${user}" "${dir}"
    return 0
  fi
  runuser -u "${user}" -- python3 -c '
import os, sys
d = sys.argv[1]
open(os.path.join(d, "Báo cáo tháng 12.txt"), "w").write("Báo cáo tháng 12 của " + sys.argv[2] + ".\n")
open(os.path.join(d, "Công việc", "danh-sach.csv"), "w").write("STT,Việc\n1,Nộp báo cáo\n")
open(os.path.join(d, "du-lieu.bin"), "wb").write(os.urandom(1 << 20))
' "${dir}" "${user}"
  find "${dir}" -type f -print0 | sort -z | xargs -0 sha256sum >>"${STATE}/documents.sha256"
}

add_account() {
  local user="$1"
  if id "${user}" >/dev/null 2>&1; then
    return 0
  fi
  act adduser --disabled-password --gecos "${user}" "${user}"
  if [[ "${DRY_RUN}" == 1 ]]; then
    printf '+ chpasswd %s\n' "${user}"
  else
    printf '%s:%s\n' "${user}" "${PASSWORD}" | chpasswd
  fi
  # Its home folders, as a first login makes them. The first real login of the account, at the login screen, is a
  # step of README.md: only a session makes the panel and the settings files that a used account has.
  act runuser -u "${user}" -- xdg-user-dirs-update
}

# Whether the installed version of a program is a PPA's: from_ppa git ppa:git-core/ppa. In the version table, "***" marks
# the installed version, and the lines below it say where it can be had.
from_ppa() {
  LC_ALL=C apt-cache policy "$1" | awk -v want="/${2#ppa:}/ubuntu" '
    /^ \*\*\* / { here = 1; next }
    /^     [^ ]/ { here = 0 }
    here && index($0, want) { found = 1 }
    END { exit !found }'
}

input_method_accounts() {
  local home
  act add-apt-repository -y ppa:bamboo-engine/ibus-bamboo
  # Mint's add-apt-repository writes the source and the key, and does not read the lists.
  act apt-get update
  act apt-get install -y ibus ibus-bamboo fcitx5 fcitx5-unikey fcitx5-config-qt
  add_account gobamboo
  home="$(user_home gobamboo)"
  if [[ "${DRY_RUN}" == 1 ]]; then
    printf '+ bamboo_files %q\n' "${home}"
  else
    runuser -u gobamboo -- bash -c "$(declare -f bamboo_files); bamboo_files \"\$HOME\""
  fi
  as_user gobamboo gsettings set org.freedesktop.ibus.general preload-engines "['xkb:us::eng', 'Bamboo']"
  choice gobamboo input-method "ibus-bamboo (~/.xinputrc run_im ibus, GTK_IM_MODULE=ibus in ~/.profile)"
  add_account gounikey
  home="$(user_home gounikey)"
  if [[ "${DRY_RUN}" == 1 ]]; then
    printf '+ unikey_files %q\n' "${home}"
  else
    runuser -u gounikey -- bash -c "$(declare -f unikey_files); unikey_files \"\$HOME\""
  fi
  choice gounikey input-method "fcitx5 (~/.xinputrc run_im fcitx5); Unikey added with drive.py fcitx5-add-unikey"
}

# Whether removing a program would take Mint's meta package with it. The whole answer is read first: grep -q would end
# apt-get at the first match, and pipefail would then say "no".
takes_meta_away() {
  local plan
  plan="$(apt-get -s remove "$1" 2>/dev/null)" || true
  grep -q '^Remv mint-meta-' <<<"${plan}"
}

main() {
  local user=caram input_method=0
  while (($# > 0)); do
    case "$1" in
      --user) user="${2:?--user NAME}"; shift ;;
      --input-method) input_method=1 ;;
      --dry-run) DRY_RUN=1 ;;
      -h | --help) sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; return 0 ;;
      *) die "unknown option $1" ;;
    esac
    shift
  done
  [[ -z "${ROOT}" || "${DRY_RUN}" == 1 ]] || die "CARAMCONV_ROOT moves the mark, not the changes: only with --dry-run"
  [[ -f "${MARK}" ]] || die "${MARK} is missing: this is not a caramconv-* machine made by make-vm.sh base. Nothing done."
  [[ "${DRY_RUN}" == 1 || "$(id -u)" == 0 ]] || die "run as root (make-vm.sh seed NAME)"
  id "${user}" >/dev/null 2>&1 || [[ "${DRY_RUN}" == 1 ]] || die "no account ${user}"
  act install -d -m 0755 "${STATE}"
  # A second run writes the lists anew.
  act rm -f -- "${STATE}/user-choices.txt" "${STATE}/documents.sha256"
  local kind
  kind="$(edition)"
  wallpaper "${user}"
  if [[ "${kind}" == cinnamon ]]; then
    cinnamon_look "${user}" "${PICTURE}"
  else
    xfce_look "${user}" "${PICTURE}"
  fi
  both_look "${user}"
  local gone=hypnotix
  dpkg-query -W -f '${Status}' vlc 2>/dev/null | grep -q '^install ok installed' && gone=vlc
  # A person who takes a program away keeps Mint's meta package (TC-CONV-12 looks at it).
  if takes_meta_away "${gone}"; then
    die "removing ${gone} would remove mint-meta-*; pick another program"
  fi
  act apt-get remove -y --no-auto-remove "${gone}"
  choice root removed "${gone}"
  act add-apt-repository -y "${PPA}"
  act apt-get update
  act apt-get install -y git
  [[ "${DRY_RUN}" == 1 ]] || from_ppa git "${PPA}" || die "git is installed, but not from ${PPA}: apt-cache policy git"
  choice root ppa "${PPA} (git installed from it)"
  act flatpak install -y --noninteractive flathub "${FLATPAK}"
  choice root flatpak "${FLATPAK}"
  add_account "${SECOND_USER}"
  documents "${user}"
  documents "${SECOND_USER}"
  if ((input_method)); then
    input_method_accounts
  fi
  echo "[OK] ${user}'s machine is seeded; values in ${STATE}/user-choices.txt, documents in ${STATE}/documents.sha256"
}

if [[ "${SEED_PERSON_LIB:-0}" != 1 ]]; then
  main "$@"
fi
