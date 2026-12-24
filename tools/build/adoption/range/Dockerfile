# Reads an ISO on a web server through HTTP range requests, as if it were a local file (iso_seed.py fetch).
FROM ubuntu:24.04
RUN apt-get update -qq \
    && apt-get install -y -qq --no-install-recommends ca-certificates libnbd-bin nbdkit python3 squashfs-tools xorriso \
    && rm -rf /var/lib/apt/lists/*
