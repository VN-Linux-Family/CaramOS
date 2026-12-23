# The machine of a replay (replay.py). It runs old releases of caramos-ota as root, so it has no network when it runs,
# and of the host it sees the pack of seeds and the releases, read-only. Built from tools/:
#   docker build --tag caramos-adoption-replay --file tools/build/adoption/Dockerfile tools
# dconf, gsettings, xfconf-query, msgfmt and patch are what the migrations start; everything else that they would start
# is a stub (STUBS in replay_inside.py).
FROM ubuntu:24.04

RUN apt-get update -qq \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
        python3 dconf-cli dconf-gsettings-backend libglib2.0-bin dbus xfconf libxfconf-0-3 gettext patch \
    && rm -rf /var/lib/apt/lists/*

# The same folders as in the repository, and every module that one of these imports (test_adoption_replay.py).
COPY qa/file_owners.py /replay/tools/qa/
COPY build/adoption/__init__.py build/adoption/http_range.py build/adoption/iso_seed.py build/adoption/seed_pack.py \
    build/adoption/observe.py build/adoption/replay_inside.py /replay/tools/build/adoption/

ENV LC_ALL=C.UTF-8 PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python3", "-I", "/replay/tools/build/adoption/replay_inside.py"]
