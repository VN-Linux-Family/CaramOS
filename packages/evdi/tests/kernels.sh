#!/bin/bash
# evdi on CaramOS 2.x, in a container of Ubuntu 26.04 as root (`make test`): evdi-dkms and libevdi1 from /debs install
# beside dkms and the real headers of each kernel of $KERNELS, and DKMS builds the module evdi for each one.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
: "${KERNELS:?the kernels, as in uname -r}"
apt-get update -qq
headers=()
for kernel in ${KERNELS}; do headers+=("linux-headers-${kernel}"); done
apt-get install -y -qq --no-install-recommends dkms build-essential kmod "${headers[@]}" \
  /debs/evdi-dkms_*_all.deb /debs/libevdi1_*_amd64.deb >/dev/null
version=$(dpkg-query -W -f '${Version}' evdi-dkms)
echo "installed evdi-dkms ${version}, libevdi1 $(dpkg-query -W -f '${Version}' libevdi1)"
module_version=$(sed -n 's/^PACKAGE_VERSION="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' /usr/src/evdi-*/dkms.conf)
status=0
for kernel in ${KERNELS}; do
  printf '\n== dkms build for %s\n' "${kernel}"
  if dkms install "evdi/${module_version}" -k "${kernel}" > "/tmp/dkms-${kernel}.log" 2>&1; then
    ko=$(find "/lib/modules/${kernel}/updates" -name 'evdi.ko*' | head -1)
    echo "built: ${ko}"
    modinfo -F vermagic "${ko}"
  else
    echo "FAILED for ${kernel}:"
    tail -30 "/var/lib/dkms/evdi/${module_version}/build/make.log" 2>/dev/null || tail -30 "/tmp/dkms-${kernel}.log"
    status=1
  fi
done
dkms status
exit "${status}"
