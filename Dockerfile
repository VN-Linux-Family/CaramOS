FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    CI=1 \
    APT_LOCK_TIMEOUT=600

# Dependencies required by build.sh, hooks, and Makefile targets.
# The CaramOS packages are built here too (scripts/local_debs.sh): build-essential, debhelper, dpkg-dev, fakeroot, gettext
# and patch, and for their tests strace, python3-pil and, for the App Center's, python3-gi and python3-yaml. install_deps
# (scripts/utils.sh) installs the same ones on a host.
# CI=1 skips the optional gum installer, but gnupg is kept for parity if enabled later.
RUN apt-get update && apt-get upgrade -y && \
    apt-get install -y --no-install-recommends \
        apt-transport-https \
        build-essential \
        ca-certificates \
        curl \
        debhelper \
        dpkg-dev \
        fakeroot \
        file \
        fontconfig \
        gettext \
        git \
        gnupg \
        isolinux \
        locales \
        make \
        p7zip-full \
        patch \
        python3 \
        python3-gi \
        python3-pil \
        python3-yaml \
        rsync \
        sudo \
        squashfs-tools \
        strace \
        syslinux \
        syslinux-common \
        syslinux-utils \
        unzip \
        wget \
        xorriso \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

CMD ["/bin/bash"]
