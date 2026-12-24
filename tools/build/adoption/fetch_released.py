#!/usr/bin/env python3
"""fetch-released: the seeds of the released ISOs that lie only on a server, into the pack
(docs/caramos-1.7-packages/plan-phase-2b.md, Task 9; README.md here, "The older ISOs").

  fetch_released.py --base-url URL --kept DIR [--jobs 4]  fetch what the README's table names and the pack lacks
  fetch_released.py --base-url URL --kept DIR --list      print the addresses and sizes; asks no server

It reads parts of each ISO through HTTP ranges, never a whole one. First comes a control: the seed of 1.5.4 Cinnamon,
read from the server, has to equal the one in the pack, which was read from a local ISO; otherwise nothing else is
fetched. Then the others, the Xfce images first. An image is refused, before anything is read, when its size is not the
one of the README's table or its volume has another name, and afterwards when /etc/caramos-release or the version of
caramos-ota in it names another release. Every answer of the server has to be the part that was asked for, of the file
that was checked (http_range.py). A read that broke starts again, ATTEMPTS times in all and within IMAGE_SECONDS. A copy
that was damaged on the server has files that are not as dpkg records them in the image; it does not enter the pack.

What was read stays in DIR, one folder for each image. So a run that was stopped goes on where it was, and after a new
row in licences.tsv `--again` puts the seeds into the pack once more without asking the server. All images are read
with the list of paths of the first run in DIR. One run at a time has DIR. Delete it when the tables are written.

Exit status: 0; 1 when an image is missing or the control differs; 2 when something did not work, another run has DIR or
the disk is full; 129, 130, 143: stopped, with every container of this run.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))  # python3 -I leaves the script's own directory out of sys.path

from adoption import http_range, iso_seed, seed_pack  # noqa: E402
from adoption.iso_seed import SeedError  # noqa: E402

README = HERE / "README.md"
CONTROL = "1.5.4-cinnamon"
# Images at a time. nbdkit was seen to read up to three parts of one image at once, though mostly one, so a mirror may get
# about twelve requests of ours at the same time. When it answers with 429 or 503, --jobs 2 is the polite choice.
MOST_JOBS = 4
ATTEMPTS = 4
PAUSE = 60  # seconds before a read starts again; another try may get another mirror
IMAGE_SECONDS = iso_seed.IMAGE_SECONDS  # for all attempts at one image together
ONE_IMAGE = 150_000_000  # bytes of disk, at the most
VERSION_FILE = "/etc/caramos-release"
# Where the hooks of the ISO build rewrite whatever file has a certain word in it, and where building Mint's own image has
# rewritten some. What they rewrite by its name is in takeover-paths.txt or the leftovers.
REWRITTEN = ("/etc/skel", "/usr/lib/linuxmint", "/usr/share/applications", "/usr/share/linuxmint",
             "/usr/share/icons/Bibata-Modern-Classic")
WITHOUT_OTA = "1.0.1"  # the one release before caramos-ota; no other image has its size
# The volume's name in an ISO 9660 image: 32 characters in the primary volume descriptor, which is sector 16.
VOLUME_AT = 16 * 2048 + 40
VOLUME_BYTES = 32


class Refused(SeedError):
    """The server has the file, and it is not the released image. Trying again would change nothing."""


class DiskFull(SeedError):
    """No room for this image, so there is none for the others."""


class Image(NamedTuple):
    release: str
    edition: str
    iso_bytes: int

    @property
    def key(self) -> str:
        return f"{self.release}-{self.edition}"

    def url(self, base: str) -> str:
        return f"{base.rstrip('/')}/v{self.release}/CaramOS-{self.release}-{self.edition}-amd64.iso"


class Kept(NamedTuple):
    """An image that was read: the folder with its files, and what the index says about it."""

    tree: Path
    source: str
    fetched_bytes: int


def read_images(readme: Path) -> list[Image]:
    """The images of the README's table (release, bytes of the Cinnamon ISO, bytes of the Xfce ISO): the Xfce ones first,
    because no Xfce computer is handed over before they are in the tables, then the older release first."""
    images = []
    for release, *sizes in re.findall(r"^\| (\d[\d.]*) \| (\d+|—) \| (\d+|—) \|$", readme.read_text(encoding="utf-8"),
                                      re.MULTILINE):
        images += [Image(release, edition, int(size)) for edition, size in zip(("cinnamon", "xfce"), sizes)
                   if size != "—"]
    return sorted(images, key=lambda image: (image.edition != "xfce", [int(part) for part in image.release.split(".")]))


def today() -> list[str]:
    """What a seed takes from an image, by the lists and the history of this checkout."""
    with tempfile.TemporaryDirectory(prefix="fetch-released-") as work:
        return iso_seed.seed_paths([iso_seed.history_tree(iso_seed.REPO, Path(work))])


def paths_of(kept: Path) -> list[str]:
    """The list of paths of the first run in this folder, so that all images are read with the same one."""
    file, now = kept / "paths", today()
    if not file.exists():
        unfinished = file.with_suffix(".part")
        unfinished.write_text("".join(f"{path}\n" for path in now), encoding="utf-8")
        unfinished.replace(file)
    paths = file.read_text(encoding="utf-8").splitlines()
    if new := sorted(set(now) - set(paths)):
        print(f"these paths were listed after the first run in {kept}, and are not read: {' '.join(new)}")
    return paths


# --- one image --------------------------------------------------------------------------------------------------------


def check_before(image: Image, url: str) -> http_range.File:
    """Find the image on the server. What is read afterwards is this file and no other."""
    iso = http_range.find(url)
    if iso.size != image.iso_bytes:
        raise Refused(f"its size is {iso.size}, not {image.iso_bytes}: not the released image")
    # scripts/repack.sh gave the bare name first, and later the release and the edition with it.
    name = http_range.read(iso, VOLUME_AT, VOLUME_AT + VOLUME_BYTES - 1).decode("ascii", "replace").strip()
    if name not in ("CaramOS", f"CaramOS {image.release} {image.edition.capitalize()}"):
        raise Refused(f"its volume is named {name!r}: not the released image")
    return iso


def check_after(image: Image, tree: Path) -> None:
    """Whether the image names its release, in either of two places; it says so when one of them is missing."""
    file = tree / VERSION_FILE[1:]
    if named := file.is_file():  # the first releases had none
        text = file.read_text(encoding="utf-8", errors="replace")
        found = re.search(r'^VERSION="?([^"\n]*)"?$', text, re.MULTILINE)
        if not found or found[1] != image.release:
            raise Refused(f"{VERSION_FILE} in it names {found[1] if found else 'no release'}")
    ota = iso_seed.installed(tree).get("caramos-ota")
    if ota and re.split("[-+~]", ota)[0] != image.release:
        raise Refused(f"caramos-ota in it is {ota}")
    if not ota and image.release != WITHOUT_OTA:
        raise Refused(f"no caramos-ota in it{'' if named else f', no {VERSION_FILE}: nothing in it names a release'}")
    if not named:
        print(f"{image.key}: no {VERSION_FILE} in it; caramos-ota is {ota}" if ota else
              f"{image.key}: nothing in it names its release; only its size and its volume were checked", flush=True)


def check_contents(tree: Path) -> None:
    """The only check that sees a copy which was damaged on the server and has the right size and date there: whether the
    files of packages are as dpkg records them in the same image. Not for files that CaramOS changes."""
    ours = {*REWRITTEN, *iso_seed.file_owners.read_paths(iso_seed.TAKEOVER), *iso_seed.leftover_paths()}
    if others := [path for path in iso_seed.altered(tree) if not iso_seed.is_below(path, ours)]:
        raise Refused(f"not as dpkg records them, {len(others)} in all: {' '.join(others[:10])}. Look at them in {tree}: "
                      f"if the copy is damaged, delete {tree.parent} and start again; if CaramOS wrote them, add them to "
                      "REWRITTEN and start again")


def is_full(error: Exception, kept: Path) -> bool:
    """Whether an error comes from a full disk. In the container only the message of a tool says so."""
    return (getattr(error, "errno", None) == errno.ENOSPC or os.strerror(errno.ENOSPC) in str(error)
            or shutil.disk_usage(kept).free < 1 << 20)


def fetch(image: Image, base: str, kept: Path, paths: list[str], stopped: threading.Event | None = None) -> Kept:
    """Read the image into <kept>/<key>, or find it there. The folder has its name only once everything is in it.
    `stopped`: set when somebody has ended the run, and the containers with it; then nothing is tried again."""
    stopped = stopped or threading.Event()
    folder, url = kept / image.key, image.url(base)
    if not folder.is_dir():
        unfinished, end = kept / f"{image.key}.part", time.monotonic() + IMAGE_SECONDS
        for attempt in range(1, ATTEMPTS + 1):
            if unfinished.exists():
                shutil.rmtree(unfinished)
            unfinished.mkdir(parents=True)
            try:
                iso = check_before(image, url)
                left = max(1, end - time.monotonic())
                fetched = VOLUME_BYTES + iso_seed.extract_remote(iso, unfinished / "tree", paths, left)
                break
            except Refused:
                raise
            except SeedError as error:
                if attempt == ATTEMPTS or stopped.is_set() or is_full(error, kept):
                    raise
                pause = max(PAUSE, getattr(error, "wait", 0))
                if time.monotonic() + pause >= end:
                    raise SeedError(f"not read within {IMAGE_SECONDS} s, in {attempt} attempts; the last one: {error}"
                                    ) from error
                print(f"{image.key}: {error}; again in {pause:.0f} s, {ATTEMPTS - attempt} more", flush=True)
                if stopped.wait(pause):
                    raise
        check_after(image, unfinished / "tree")
        (unfinished / "about.json").write_text(json.dumps({"source": url, "fetched_bytes": fetched}), encoding="utf-8")
        os.sync()  # or a computer that loses its power has the name on the disk, and not what is in the folder
        unfinished.rename(folder)
    about = json.loads((folder / "about.json").read_text(encoding="utf-8"))
    return Kept(folder / "tree", about["source"], about["fetched_bytes"])


def put_into_the_pack(image: Image, got: Kept, pack: Path, paths: list[str]) -> str:
    return iso_seed._store(pack, got.tree, paths, release=image.release, edition=image.edition,  # noqa: SLF001
                           iso_bytes=image.iso_bytes, source=got.source, fetched_bytes=got.fetched_bytes)


def control(base: str, kept: Path, pack: Path, paths: list[str], stopped: threading.Event) -> list[str]:
    """What differs between the seed of CONTROL in the pack, from a local ISO, and the same one from the server."""
    ours = seed_pack.load(pack)[CONTROL]
    image = Image(ours.release, ours.edition, ours.iso_bytes)
    got = fetch(image, base, kept, paths, stopped)
    theirs = iso_seed.make_seed(got.tree, paths, release=image.release, edition=image.edition,
                                iso_bytes=image.iso_bytes, source=got.source)
    differs = []
    for part in ("files", "links", "packages"):
        here, there = getattr(ours, part), getattr(theirs, part)
        differs += [name for name in sorted({*here, *there}) if here.get(name) != there.get(name)]
    return differs + sorted(set(ours.dirs) ^ set(theirs.dirs))


# --- the command ------------------------------------------------------------------------------------------------------


def _stop_containers() -> None:
    """End the containers that this process started."""
    ours = subprocess.run(["docker", "ps", "--quiet", "--filter", f"label={iso_seed.RANGE_IMAGE}={os.getpid()}"],
                          capture_output=True, text=True).stdout.split()
    if ours:
        subprocess.run(["docker", "kill", *ours], capture_output=True)


@contextlib.contextmanager
def only_run(kept: Path) -> Iterator[None]:
    """Hold the folder: two runs would delete and fill each other's half-read images. The lock ends with the process,
    the file means nothing."""
    kept.mkdir(parents=True, exist_ok=True)
    with (kept / "lock").open("w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise SeedError(f"another run is reading into {kept}") from error
        yield


def check_room(images: list[Image], kept: Path) -> None:
    missing = [key for key in {CONTROL, *(image.key for image in images)} if not (kept / key).is_dir()]
    needed, free = len(missing) * ONE_IMAGE, shutil.disk_usage(kept).free
    if free < needed:
        raise SeedError(f"{len(missing)} images need up to {needed} bytes in {kept}, only {free} are free")


def run(images: list[Image], base: str, kept: Path, pack: Path, jobs: int) -> int:
    check_room(images, kept)
    paths = paths_of(kept)
    missing, stopped = 0, threading.Event()

    def one(image: Image) -> str:
        if stopped.is_set():
            raise SeedError("the run has ended")
        try:
            got = fetch(image, base, kept, paths, stopped)
            check_contents(got.tree)
            return put_into_the_pack(image, got, pack, paths)
        except (OSError, SeedError) as error:
            if is_full(error, kept):
                stopped.set()
                raise DiskFull(f"{image.key}: the disk is full: {error}") from error
            raise

    pool = ThreadPoolExecutor(max_workers=jobs)
    try:
        # In the pool too: this thread only waits, so whatever ends the run finds it here, and no container stays.
        if differs := pool.submit(control, base, kept, pack, paths, stopped).result():
            print(f"the control {CONTROL} from the server is not the seed in the pack: {' '.join(differs[:20])}\n"
                  "nothing else was fetched. If the lists of paths have changed since, add the local ISO again "
                  "(iso_seed.py add), delete the folder of --kept, and start again")
            pool.shutdown()
            return 1
        print(f"{CONTROL} from the server equals the seed from the local ISO", flush=True)
        waiting = {pool.submit(one, image): image for image in images}
        for done in as_completed(waiting):
            try:
                print(done.result(), flush=True)
            except DiskFull:
                raise
            except (OSError, ValueError, SeedError) as error:
                missing += 1
                print(f"not fetched: {waiting[done].key}: {error}", flush=True)
    except BaseException:  # stopped: what is complete stays in the folder and in the pack
        _ignore_stops()  # when it was a full disk, one may still come, and would leave containers behind
        stopped.set()
        ending = threading.Thread(target=pool.shutdown, kwargs={"cancel_futures": True})
        ending.start()
        while ending.is_alive():  # more than once: a thread may be about to start one more container
            _stop_containers()
            ending.join(1)
        raise
    pool.shutdown()
    print(f"{len(images) - missing} of {len(images)} images are in {pack.name}")
    return 1 if missing else 0


STOPS = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)


def _ignore_stops() -> None:
    """The containers are being ended. main() takes its signals back at its end."""
    for each in STOPS:
        signal.signal(each, signal.SIG_IGN)


def _stopped_by(number: int, frame: object) -> None:
    _ignore_stops()
    raise SystemExit(128 + number)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fetch-released", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", required=True, help=f"what holds v<V>/<ISO>; {iso_seed.SOURCEFORGE} waits for "
                                                          "the owner's OK")
    parser.add_argument("--kept", type=Path, required=True, metavar="DIR",
                        help="where what was read stays until the tables are written, about 110 MB for each image")
    parser.add_argument("--jobs", type=int, choices=range(1, MOST_JOBS + 1), default=MOST_JOBS,
                        help="images at a time")
    parser.add_argument("--only", action="append", metavar="KEY", help="for example 1.4.0-xfce; may be repeated")
    parser.add_argument("--again", action="store_true", help="also those that the pack has already")
    parser.add_argument("--list", action="store_true", help="print the images and stop")
    parser.add_argument("--pack", type=Path, default=iso_seed.PACK)
    args = parser.parse_args(argv)
    images = read_images(README)
    if unknown := sorted(set(args.only or ()) - {image.key for image in images}):
        parser.error(f"not in the table of {README.name}: {', '.join(unknown)}")
    before = {number: signal.getsignal(number) for number in STOPS}
    for number, handler in before.items():
        if handler != signal.SIG_IGN:  # nohup's, for one
            signal.signal(number, _stopped_by)
    try:
        packed = set() if args.again else set(seed_pack.load(args.pack))
        images = [image for image in images if image.key not in packed and image.key in (args.only or [image.key])]
        if args.list:
            for image in images:
                print(f"{image.url(args.base_url)}\t{image.iso_bytes}")
        if args.list or not images:
            print(f"{len(images)} images, {sum(image.iso_bytes for image in images)} bytes")
            return 0
        with only_run(args.kept):
            return run(images, args.base_url, args.kept, args.pack, args.jobs)
    except (OSError, ValueError, SeedError) as error:
        print(f"fetch-released: {error}", file=sys.stderr)
        return 2
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


if __name__ == "__main__":
    sys.exit(main())
