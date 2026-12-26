#!/usr/bin/env python3
"""The two ISOs of a release that were built on our own machine: are they this commit's, and up to R2 with them.

    home_iso.py check FOLDER VERSION [--local-changes N]       changes nothing; what make tag-release HOME_ISO=FOLDER asks
    home_iso.py r2 FOLDER VERSION [--keys FILE]                after the tag is on GitHub

FOLDER has CaramOS-<version>-cinnamon-amd64.iso and CaramOS-<version>-xfce-amd64.iso, both made by `build.sh --release` in
a clone at the release's commit. check compares each with the commit HEAD of this repository:

  - .disk/caramos-build (scripts/repack.sh): the commit, and how many files of the clone were not that commit's. With more
    than 0 of them the person says the number: --local-changes N (HOME_CHANGES=N). "unknown" is never taken;
  - the edition, the Linux Mint and the number, there and in the image's own etc/caramos-release;
  - the version of every package of ours in the image: the one that this commit builds, and no ~test;
  - the image's files of caramos-ota's programs and of config/includes.chroot: the commit's, but for at most N of them;
  - xz, as every release.

r2 takes only what the tag on GitHub names (home_pair.py). It sends an ISO that is not there yet, and its checksum under a
name of its own, looks whether R2 has all of it, and can be started again as often as needed. An other file under the name
of a release stops it. SourceForge and the release page are the workflow's work, with GitHub's own keys: the last lines
say the command. --keys: KEY=value lines, by default ~/.config/caramos-r2.env, readable by its owner alone and outside
the repository; no key is printed or stands in a command line. The address of R2, with the number of the account, does.

Exit 0: good; 1: refused, with the reasons; 2: no answer, or the program broke. Run with python3 -I; standard library only,
and xorriso and unsquashfs for check, aws or docker for r2.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves this folder out

import home_pair  # noqa: E402
import ppa  # noqa: E402

TOP = Path(__file__).resolve().parents[2]
RECORD = ".disk/caramos-build"
MANIFEST = "casper/filesystem.manifest"
RELEASE_FILE = "etc/caramos-release"
# What a package or the overlay puts into the image as it is in git: (folder of the repository, folder of the image).
AS_IN_GIT = (("packages/caramos-ota/usr/lib/python3/dist-packages", "usr/lib/python3/dist-packages"),
             ("config/includes.chroot", ""))
SHOWN = 15

KEYS = Path.home() / ".config/caramos-r2.env"
KEY_NAMES = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
SETTINGS = {"AWS_DEFAULT_REGION": "auto", "AWS_REQUEST_CHECKSUM_CALCULATION": "when_required",
            "AWS_RESPONSE_CHECKSUM_VALIDATION": "when_required"}
ENDPOINT = re.compile(r"https://[0-9a-z]+(?:\.eu)?\.r2\.cloudflarestorage\.com")
BUCKET = "caramos-iso"
AWS_IMAGE = "amazon/aws-cli:2.22.35"


class Refused(Exception):
    """These files do not go out; the text says why."""


# ---- What an ISO says of itself ----------------------------------------------------------------------------------

def _iso_image():
    spec = importlib.util.spec_from_file_location("caramos_iso_image", TOP / "tools/build/iso_image.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Disc:
    """One ISO, read without root and without mounting it."""

    def __init__(self, path: Path):
        module = _iso_image()
        try:
            self.medium = module.Medium(path)
        except (module.IsoError, OSError) as error:
            raise Refused(f"{path.name} cannot be read as an ISO: {error}") from error
        self.path, self.offset = path, str(self.medium.squashfs_offset())

    def read(self, name: str) -> str | None:
        """A file of the medium, outside the image."""

        return self.medium.read(name).decode("utf-8", "replace") if name in self.medium.places else None

    def compression(self) -> str:
        said = subprocess.run(["unsquashfs", "-s", "-o", self.offset, str(self.path)], capture_output=True, text=True, check=False)
        found = re.search(r"^Compression (\S+)", said.stdout, re.MULTILINE)
        return found[1] if found else "nothing"

    def files(self, names: list[str], folder: Path) -> None:
        """These files of the image, below `folder`; one that is not there stays out."""

        wanted = folder.with_name(folder.name + ".names")
        wanted.write_text("".join(f"{name}\n" for name in names), encoding="utf-8")
        said = subprocess.run(["unsquashfs", "-quiet", "-no-progress", "-no-xattrs", "-no-wildcards", "-o", self.offset, "-d", str(folder),
                               "-ef", str(wanted), str(self.path)], capture_output=True, text=True, check=False)
        if said.returncode != 0:
            raise Refused(f"{self.path.name}: unsquashfs cannot read the image: {said.stderr.strip()[-300:]}")


def values(text: str) -> dict[str, str]:
    """KEY=value lines, as a shell or `docker --env-file` reads them."""

    pairs = (line.split("=", 1) for line in text.splitlines() if "=" in line and not line.lstrip().startswith("#"))
    return {key.strip(): value.strip().strip("\"'") for key, value in pairs}


def our_versions(tree: Path, series: ppa.Series) -> dict[str, str]:
    """binary package -> the version that this commit builds of it, for `series`"""

    tool = ppa._list_tool
    folders = [*(tool._debian_folder(tree, tree / "packages" / name) for name in ("caramos-ota", "caramos-desktop")),
               *tool.package_folders(tree, series=series)]
    return {name: folder.version for folder in folders if folder.released for name in folder.binaries or ()}


def in_git(tree: Path) -> dict[str, Path]:
    """path in the image -> the file of the commit that it is"""

    found = {}
    for source, target in AS_IN_GIT:
        for path in sorted((tree / source).rglob("*")):
            if path.is_file() and not path.is_symlink():
                found[str(Path(target) / path.relative_to(tree / source))] = path
    return found


def check_disc(disc: Disc, edition: str, version: str, commit: str, tree: Path, series: ppa.Series, told: int,
               say: Callable[[str], None] = print) -> list[str]:
    """Everything that says this ISO is not `edition` of that commit."""

    record = disc.read(RECORD)
    if record is None:
        return [f"it has no {RECORD}: it was built by an older repack.sh, and nobody can tell from which commit"]
    said, found = values(record), []
    for key, wanted in (("COMMIT", commit), ("VERSION", version), ("MINT_VERSION", series.mint_version), ("EDITION", edition)):
        if said.get(key) != wanted:
            found.append(f"{RECORD} says {key}={said.get(key)}, not {wanted}")
    changes = said.get("LOCAL_CHANGES", "unknown")
    if not changes.isdigit():
        found.append(f"{RECORD} says LOCAL_CHANGES={changes}: build in a clone with its .git, and do not change the sources "
                     "between the packages and the ISO")
    elif int(changes) != told:
        found.append(f"{changes} file(s) of the clone were not those of the commit when it was built, and you said {told}. When "
                     f"you know each of them: HOME_CHANGES={changes} (--local-changes {changes})")
    if (packed := disc.compression()) != "xz":
        found.append(f"the image is packed with {packed}, not with xz: build.sh --release makes a release")

    there = {}
    for line in (disc.read(MANIFEST) or "").splitlines():
        name, _, number = line.partition("\t")
        there[name.partition(":")[0]] = number
    ours = our_versions(tree, series)
    for name in ("caramos-ota", "caramos-branding", f"caramos-desktop-{edition}"):
        if name not in there:
            found.append(f"the image has no {name}")
    found += [f"the image has {name} {number}, and this commit builds {ours[name]}"
              for name, number in sorted(there.items()) if name in ours and number != ours[name]]
    found += [f"the image has {name} {number}, a test build" for name, number in sorted(there.items())
              if "~test" in number and name not in ours]

    with tempfile.TemporaryDirectory(prefix="caramos-home-iso-") as name:
        folder, files = Path(name) / "image", in_git(tree)
        disc.files([RELEASE_FILE, *files], folder)
        with contextlib.suppress(OSError):
            said = values((folder / RELEASE_FILE).read_text(encoding="utf-8"))
        for key, wanted in (("VERSION", version), ("UBUNTU_CODENAME", series.ubuntu)):
            if said.get(key) != wanted:
                found.append(f"the image's {RELEASE_FILE} says {key}={said.get(key)}, not {wanted}")
        other = []
        for path, source in files.items():
            inside = folder / path
            if inside.is_symlink() or not inside.is_file() or inside.read_bytes() != source.read_bytes():
                other.append(path)
    if other:
        shown = "".join(f"\n    {path}" for path in other[:SHOWN]) + (f"\n    and {len(other) - SHOWN} more" if len(other) > SHOWN else "")
        text = f"{len(other)} file(s) of the image are not those of the commit:{shown}"
        if len(other) > told:
            found.append(text)
        else:
            say(f"  {edition}: {text}")
    say(f"  {edition}: built from {commit} on Linux Mint {series.mint_version}, {changes} file(s) of the clone changed; "
        f"{len(files)} files and {len([name for name in there if name in ours])} packages of ours compared; App Center "
        f"{there.get('caramos-app-center', 'missing')}")
    return found


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def series_of(version: str) -> ppa.Series:
    series = ppa._list_tool.series_table.of_release(version)
    if series is None or not re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,3}){2,3}", version):
        raise Refused(f"{version!r} is not the number of a CaramOS release")
    return series


def pair_in(folder: Path, version: str) -> dict[str, Path]:
    paths = {edition: folder / home_pair.iso_name(version, edition) for edition in home_pair.EDITIONS}
    if missing := [path.name for path in paths.values() if not path.is_file()]:
        raise Refused(f"{folder} has no {' and no '.join(missing)}")
    return paths


def check_pair(folder: Path, version: str, commit: str, tree: Path, told: int,
               say: Callable[[str], None] = print) -> tuple[list[str], dict[str, str]]:
    """(why these two do not go out under the tag of `commit`, whose files are `tree`; edition -> SHA-256)"""

    series, found, sums = series_of(version), [], {}
    say(f"The ISOs in {folder}:")
    for edition, path in pair_in(folder, version).items():
        found += [f"{path.name}: {text}" for text in
                  check_disc(Disc(path), edition, version, commit, tree, series, told, say)]
        sums[edition] = sha256(path)
        say(f"  {sums[edition]}  {path.name}")
    return found, sums


# ---- R2 ----------------------------------------------------------------------------------------------------------

def read_keys(path: Path, top: Path = TOP) -> tuple[dict[str, str], str]:
    """(the variables for aws, the address of R2). No message has a key."""

    path = path.expanduser()
    try:
        mode = path.stat().st_mode
        given = values(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise Refused(f"the file of R2's keys cannot be read: {path}: {type(error).__name__}") from error
    if path.resolve().is_relative_to(top.resolve()):
        raise Refused(f"{path} lies in the repository: keys stay outside")
    if mode & 0o077:
        raise Refused(f"others can read {path}: chmod 600 {path}")
    address = given.get("R2") or f"https://{given.get('R2_ACCOUNT_ID', '')}.r2.cloudflarestorage.com"
    if missing := [name for name in KEY_NAMES if not given.get(name)]:
        raise Refused(f"{path} has no {' and no '.join(missing)}")
    if not ENDPOINT.fullmatch(address):
        raise Refused(f"{path} has neither R2=https://<account>.r2.cloudflarestorage.com nor R2_ACCOUNT_ID")
    return {**SETTINGS, **{name: given[name] for name in KEY_NAMES}}, address


class Bucket:
    """aws, the program or its Docker image, with the keys in the environment and never in the command."""

    def __init__(self, keys: Mapping[str, str], address: str, folder: Path,
                 run: Callable[..., subprocess.CompletedProcess] = subprocess.run, which: Callable = shutil.which):
        self.keys, self.address, self.folder, self.run = keys, address, folder.resolve(), run
        self.command, self.place = ["aws"], str(self.folder)
        if which("aws") is None:
            if which("docker") is None:
                raise Refused("there is neither aws nor docker on this computer")
            names = [word for name in keys for word in ("-e", name)]
            self.command, self.place = ["docker", "run", "--rm", *names, "-v", f"{self.folder}:/iso:ro", AWS_IMAGE], "/iso"

    def aws(self, *words: str, seen: bool = False) -> subprocess.CompletedProcess:
        return self.run([*self.command, *words, "--endpoint-url", self.address], text=True, check=False,
                        env={**os.environ, **self.keys}, stdout=None if seen else subprocess.PIPE,
                        stderr=None if seen else subprocess.PIPE)

    def head(self, name: str) -> tuple[int, str | None] | None:
        """(its size, the SHA-256 that was noted with it), or None when it is not there"""

        said = self.aws("s3api", "head-object", "--bucket", BUCKET, "--key", name)
        if said.returncode != 0:
            if re.search(r"\(404\)|Not Found|NoSuchKey", said.stderr):
                return None
            raise OSError(f"R2 does not say whether it has {name}: {said.stderr.strip()[-300:]}")
        answer = json.loads(said.stdout)
        return answer["ContentLength"], (answer.get("Metadata") or {}).get("sha256")

    def send(self, path: Path, name: str, value: str, kind: str, *more: str) -> None:
        said = self.aws("s3", "cp", f"{self.place}/{path.name}", f"s3://{BUCKET}/{name}", "--metadata", f"sha256={value}",
                        "--content-type", kind, *more, seen=True)
        if said.returncode != 0:
            raise OSError(f"{name} was not sent (aws ends with {said.returncode}). Start the same command again")


def to_r2(folder: Path, version: str, named: Mapping[str, str], bucket: Callable[[Path], Bucket],
          ask: Callable[[str], str | None]) -> None:
    """The pair that the tag names, each with its checksum beside it. What is there already is not sent again."""

    paths = pair_in(folder, version)
    for edition, path in paths.items():
        if (value := sha256(path)) != named[edition]:
            raise Refused(f"{path.name} is {value}, and the tag of {version} names {named[edition]}")
    with tempfile.TemporaryDirectory(prefix="caramos-home-iso-r2-") as place:
        r2, sums = bucket(folder), bucket(Path(place))
        todo = []
        for edition, path in paths.items():
            there = r2.head(path.name)
            if there is None:
                todo.append(edition)
            elif there != (path.stat().st_size, named[edition]):
                raise Refused(f"R2 has another file with the name {path.name} ({there[0]} bytes, SHA-256 "
                              f"{there[1] or 'not noted'}). Nothing was sent. Find out whose it is before anybody deletes it")
            else:
                print(f"{path.name}: on R2 already")
        if todo:
            print(f"To R2, where everybody can fetch them: {', '.join(paths[edition].name for edition in todo)}")
            if ask(f"Type the number of the release to go on ({version}): ") != version:
                raise Refused("not confirmed: nothing was sent")
        for edition, path in paths.items():
            if edition in todo:
                r2.send(path, path.name, named[edition], "application/x-iso9660-image", "--content-disposition",
                        f"attachment; filename={path.name}")
                if r2.head(path.name) != (path.stat().st_size, named[edition]):
                    raise OSError(f"R2 does not have all of {path.name} after it was sent. Start the same command again")
            line = Path(place) / f"{path.name}.sha256"
            line.write_text(f"{named[edition]}  {path.name}\n", encoding="utf-8")
            sums.send(line, line.name, sha256(line), "text/plain; charset=utf-8")
    print(f"Both are on R2. Next, SourceForge and the release page:\n"
          f"  gh run list -R VN-Linux-Family/CaramOS --workflow build.yml --branch v{version} -L 1\n"
          f"  gh run rerun <the number of that run> -R VN-Linux-Family/CaramOS --failed")


# ---- The command line --------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    import release  # here: release.py imports this file
    import upload

    parser = argparse.ArgumentParser(prog="home_iso.py", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("check", "compare the pair with HEAD"), ("r2", "send the pair that the tag names to R2")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("folder", type=Path)
        sub.add_argument("version")
    commands.choices["check"].add_argument("--local-changes", type=int, default=0, metavar="N")
    commands.choices["r2"].add_argument("--keys", type=Path, default=KEYS, metavar="FILE")
    given = parser.parse_args(argv)
    world = upload.real_world(TOP)
    try:
        if given.command == "check":
            with release._exported(TOP, world) as (head, tree):
                found, _ = check_pair(given.folder, given.version, head, tree, given.local_changes)
            for text in found:
                print(f"  not good: {text}")
            print("Not this commit's pair" if found else "Good: make tag-release takes this pair")
            return 1 if found else 0
        series_of(given.version)
        tag = f"v{given.version}"
        named = home_pair.read(upload.tag_message(world, tag) or "", given.version)
        if named is None:
            raise Refused(f"there is no tag {tag} on GitHub that names a pair built at home: make tag-release comes first")
        keys, address = read_keys(given.keys)
        to_r2(given.folder, given.version, named, lambda folder: Bucket(keys, address, folder), world.ask)
        return 0
    except (Refused, home_pair.Unreadable, upload.Refused) as error:
        print(f"home_iso.py: {error}", file=sys.stderr)
        return 1
    except (upload.NoAnswer, OSError, ValueError, KeyError) as error:
        print(f"home_iso.py: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
