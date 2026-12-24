#!/bin/bash
# Canon's CAPT driver 2.71 on Ubuntu 26.04 with caramos-canon-capt-libs, as root in a container (`make test`):
#  1. apt takes Canon's two packages with this package and the i386 libraries Driver Check adds on resolute
#     (canon_capt.py, I386_LIBRARIES);
#  2. without the unit's environment Canon's 32-bit monitors miss libxml2.so.2 (the folder is private), with it every
#     one of Canon's programs finds all its libraries;
#  3. Canon's daemon, started as caramos-canon-capt.service starts it (with the drop-in of this package), starts the
#     status monitor of a printer, and that monitor runs with Ubuntu 24.04's libxml2 from the private folder;
#  4. a page goes through the print queue: once into a file (Canon's filters, 32-bit captfilter included), once to
#     the daemon, which waits for the printer, as far as it goes without one.
# /canon.tar.gz is Canon's tarball, /debs this package, /units caramos-ota's systemd units.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
ROOT=linux-capt-drv-v271-uken
SHA256=8565a2fdc4f452bb8cf97ceadadd6614d12eac73e253ac6d59e61b8abae941be
PRIVATE=/usr/lib/caramos-canon-capt/i386-linux-gnu
DROPIN=/usr/lib/systemd/system/caramos-canon-capt.service.d/10-libraries.conf
step() { printf '\n== %s\n' "$*"; }
status=0

echo "${SHA256}  /canon.tar.gz" | sha256sum -c --quiet
mkdir -p /tmp/canon && tar -xzf /canon.tar.gz -C /tmp/canon \
  "${ROOT}/64-bit_Driver/Debian/cndrvcups-common_3.21-1_amd64.deb" "${ROOT}/64-bit_Driver/Debian/cndrvcups-capt_2.71-1_amd64.deb"

step "apt: Canon's packages, caramos-canon-capt-libs, the i386 libraries of resolute"
dpkg --add-architecture i386
apt-get update -qq
apt-get install -y -qq --no-install-recommends cups cups-client cups-bsd ghostscript procps file \
  >/dev/null
apt-get install -y --no-install-recommends \
  /tmp/canon/${ROOT}/64-bit_Driver/Debian/cndrvcups-common_3.21-1_amd64.deb \
  /tmp/canon/${ROOT}/64-bit_Driver/Debian/cndrvcups-capt_2.71-1_amd64.deb \
  /debs/caramos-canon-capt-libs_*_amd64.deb \
  libc6:i386 libpopt0:i386 zlib1g:i386 libstdc++6:i386 libgcc-s1:i386 liblzma5:i386 > /tmp/apt.log 2>&1 \
  || { tail -30 /tmp/apt.log; exit 1; }
grep -E '^(Setting up|Unpacking) (cndrv|caramos)' /tmp/apt.log | sort -u
dpkg-query -W cndrvcups-common cndrvcups-capt caramos-canon-capt-libs
dpkg --audit && echo "dpkg: clean"

step "the libraries of each Canon program"
environment=$(sed -n 's/^Environment=//p' "${DROPIN}")
echo "drop-in: ${environment}"
private_path=${environment#LD_LIBRARY_PATH=}
programs=$(dpkg -L cndrvcups-common cndrvcups-capt | while read -r f; do
  if [ -f "$f" ] && file -b "$f" | grep -q '^ELF'; then echo "$f"; fi; done | sort)
missing_without=0
for program in ${programs}; do
  without=$(ldd "${program}" 2>&1 | grep -c 'not found' || true)
  with=$(LD_LIBRARY_PATH=${private_path} ldd "${program}" 2>&1 | grep 'not found' || true)
  [ "${without}" = 0 ] || missing_without=$((missing_without + 1))
  if [ -n "${with}" ]; then
    case "${program}" in
      # Canon's graphical tools: GTK 2 and libglade, which CaramOS does not bring (README.md).
      */captstatusui|*/cngplp|*/libuictlcapt.so*) echo "not for printing: ${program}: $(echo "${with}" | tr -s ' \t\n' ' ')";;
      *) echo "MISSING ${program}: ${with}"; status=1;;
    esac
  fi
done
echo "programs: $(echo "${programs}" | wc -w), missing a library without the drop-in: ${missing_without}"
[ "${missing_without}" -gt 0 ] || { echo "the private folder is searched without the drop-in"; status=1; }
ldd /usr/bin/captmon2 | grep libxml2 || true
LD_LIBRARY_PATH=${private_path} ldd /usr/bin/captmon2 | grep -E 'libxml2|libicu'

step "the monitor alone: without the folder, and with it"
without=$(/usr/bin/captmon2 --version 2>&1 || true)
with=$(env "${environment}" /usr/bin/captmon2 --version 2>&1 || true)
echo "without: ${without}"
echo "with:    ${with}"
case "${without}" in
  *"error while loading shared libraries"*) echo "without the drop-in it does not start, as wanted";;
  *) echo "captmon2 starts without the private folder"; status=1;;
esac
case "${with}" in
  *"error while loading shared libraries"*) echo "captmon2 does not start with the private folder"; status=1;;
esac

step "cupsd and two queues with Canon's PPD for the LBP2900: FILE (into a file), LBP2900 (Canon's daemon)"
mkdir -p /run/cups /srv/out
sed -i 's/^#*FileDevice.*/FileDevice Yes/' /etc/cups/cups-files.conf
grep -q '^FileDevice Yes' /etc/cups/cups-files.conf || echo 'FileDevice Yes' >> /etc/cups/cups-files.conf
/usr/sbin/cupsd
sleep 2
ppd=/usr/share/cups/model/CNCUPSLBP2900CAPTK.ppd
# cupsd writes a file: device as lp, and not below /tmp.
chown lp:lp /srv/out
install -o lp -g lp -m 0644 /dev/null /srv/out/page.capt
lpadmin -p FILE -P "${ppd}" -v file:///srv/out/page.capt -E -o PageSize=A4 2>/dev/null
lpadmin -p LBP2900 -P "${ppd}" -v ccp://localhost:59687 -E -o PageSize=A4 2>/dev/null
/usr/sbin/ccpdadmin -p LBP2900 -o /dev/usb/lp0 >/dev/null
grep -A2 '<Printer LBP2900>' /etc/ccpd.conf

step "a page into a file through Canon's filters (pstocapt, which runs the 32-bit captfilter)"
lp -d FILE /usr/share/cups/data/testprint
for _ in $(seq 60); do [ -z "$(lpstat -o FILE 2>/dev/null)" ] && break; sleep 2; done
lpstat -W completed -o FILE || true
ls -l /srv/out/page.capt
head -c 32 /srv/out/page.capt | od -A d -t x1 | head -2
if [ ! -s /srv/out/page.capt ] || [ "$(head -c 2 /srv/out/page.capt)" = '%!' ]; then
  echo "no CAPT page in the file"; status=1
else
  echo "a CAPT page of $(stat -c %s /srv/out/page.capt) bytes, not PostScript: captfilter ran"
fi

step "a page to Canon's daemon, started as caramos-canon-capt.service starts it (with the drop-in's Environment=)"
env "${environment}" /usr/sbin/ccpd
sleep 2
lp -d LBP2900 /usr/share/cups/data/testprint
# ccpd starts the printer's status monitor once the page reaches it, after Ghostscript and Canon's filters.
monitor=''
for _ in $(seq 60); do monitor=$(pgrep -x captmon2 | head -1 || true); [ -z "${monitor}" ] || break; sleep 2; done
ps -eo pid,comm,args | grep -E 'ccpd|captmon' | grep -v grep || true
if [ -n "${monitor}" ]; then
  echo "monitor captmon2 (pid ${monitor}), started by ccpd, has loaded:"
  grep -oE '/usr/lib/caramos-canon-capt/[^ ]+' "/proc/${monitor}/maps" | sort -u || true
  tr '\0' '\n' < "/proc/${monitor}/environ" | grep '^LD_LIBRARY_PATH=' || true
  grep -q "${PRIVATE}/libxml2.so" "/proc/${monitor}/maps" || { echo "the monitor did not load the private libxml2"; status=1; }
else
  echo "ccpd started no status monitor"; status=1
fi
lpstat -o LBP2900 || true
lpstat -p LBP2900 || true
echo "There is no printer at /dev/usb/lp0: the page stays with ccpd, which waits for it. That is as far as it goes here."
exit "${status}"
