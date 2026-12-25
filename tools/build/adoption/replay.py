#!/usr/bin/env python3
"""replay: run every released caramos-ota over the seed of an ISO, and record what CaramOS had written after each one
(docs/caramos-1.7-packages/plan-phase-2b.md, Task 7; README.md here).

  replay.py --out DIR [--seed KEY ...] [--chain each|jump] [--jobs N]

`each`: every later release in turn, then the caramos-ota of this checkout. `jump`: this checkout's at once. Without
--chain both, without --seed every seed of the pack. One of Mint's originals is only looked at. DIR gets
<seed>-<chain>.json and the log beside it.

Exit status: 0; 1 when a release changed a file that no list names, or said something that explained-lines.tsv does not
explain (each is printed with the migration that did it); 2 when something did not work; 130 and 143 when it was stopped
(nothing is left but the logs of the replays that had begun). Needs Docker. The containers have no network, and see the
pack and the releases, read-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed, wait
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for folder in (HERE.parent, HERE.parents[1] / "qa"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))  # python3 -I leaves the script's own directory out of sys.path

import file_owners  # noqa: E402
from adoption import iso_seed, releases, replay_inside, seed_pack  # noqa: E402

IMAGE = "caramos-adoption-replay"
EXPLAINED = HERE / "explained-lines.tsv"
CHAINS = ("each", "jump")
LOOK = "look"  # of an original of Mint's: no release runs on it
BRANCH = "branch"  # how a state names the caramos-ota of this checkout
MEMORY = "1g"  # a run takes about 100 MiB


class ReplayError(RuntimeError):
    """A container did not finish."""


class Stopped(ReplayError):
    """A container that ended, or never began, because another one failed or somebody stopped the replay: not a failure
    of its own."""


class Containers:
    """The `docker run` commands at work. One that fails, or stop(), ends them all, and none starts afterwards."""

    def __init__(self) -> None:
        self.running: set[subprocess.Popen] = set()
        self.stopped = threading.Event()

    def run(self, command: list[str], **options: Any) -> int:
        """The exit status of a container, once it has ended."""
        if self.stopped.is_set():
            raise Stopped("stopped before it began")
        container = subprocess.Popen(command, stdin=subprocess.DEVNULL, **options)
        self.running.add(container)
        if self.stopped.is_set():  # since the question above
            container.terminate()
        status = container.wait()
        self.running.discard(container)
        if status and self.stopped.is_set():
            raise Stopped(f"exit {status}: stopped")
        if status:
            self.stop()
        return status

    def stop(self) -> None:
        self.stopped.set()
        for container in list(self.running):
            container.terminate()  # docker passes it on to the container, which goes with --rm


def read_explained(file: Path) -> list[list[str]]:
    """explained-lines.tsv: seeds, who, line, reason and the line it needs (the columns of replay_inside.Row) of each
    row. A row for `changed nothing` has to name the line it needs."""
    rows = []
    for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        columns = line.split("\t")
        if len(columns) not in (4, 5) or not all(column.strip() for column in columns) \
                or not all(column.strip("* ") for column in (columns[2], *columns[4:])):
            raise ValueError(f"{file.name}, line {number}: not <seeds>TAB<who>TAB<line>TAB<reason>[TAB<needs>]: {line}")
        if len(columns) == 4 and columns[2] == replay_inside.NOTHING:
            raise ValueError(f"{file.name}, line {number}: a row for {replay_inside.NOTHING!r} names the line it needs,"
                             f" in a fifth column: {line}")
        rows.append(columns)
    return rows


def later(seed: seed_pack.Seed, known: list[releases.Release]) -> list[releases.Release]:
    """The releases that a machine installed from this image got after it."""
    if "caramos-ota" not in seed.packages:
        return list(known)
    installed = releases.version_key(seed.packages["caramos-ota"])
    return [release for release in known if releases.version_key(release.version) > installed]


def plan(seed: seed_pack.Seed, chain: str, known: list[releases.Release]) -> dict[str, Any]:
    """What one container does; its trees are folders beside the plan."""
    steps = later(seed, known) if chain == "each" else []
    trees = [{"release": step.version, "commit": step.commit, "folder": step.commit} for step in steps]
    if chain != LOOK:
        trees.append({"release": BRANCH, "commit": None, "folder": BRANCH})
    commits = {release.version: release.commit for release in known}
    again = []
    for row in seed_pack.read_checksum_only(seed_pack.CHECKSUM_ONLY).values():
        if seed.files.get(row.path, {}).get("sha256") == row.sha256:
            if row.release not in commits:
                raise ReplayError(f"{seed.key}: {row.path}: {seed_pack.CHECKSUM_ONLY.name} names no release in the "
                                  f"history of HEAD that makes {row.sha256}")
            again.append({**row._asdict(), "commit": commits[row.release]})
    return {
        "seed": seed.key, "trees": trees, "again": again, "takeover": file_owners.read_paths(iso_seed.TAKEOVER),
        "leftovers": sorted({path for file in iso_seed.LEFTOVERS.glob("*.txt")
                             for path in file_owners.read_paths(file)}),
        "ignored": iso_seed.read_ignored(iso_seed.IGNORED), "explained": read_explained(EXPLAINED),
    }


def image_name() -> str:
    """A name for what the Dockerfile and the files that it copies are now. Another checkout on the computer may build its
    own in the middle of a replay, and under the same name the rest of the replay would run in that one."""
    text = (HERE / "Dockerfile").read_text(encoding="utf-8")
    content = hashlib.sha256(text.encode())
    for line in text.replace("\\\n", " ").splitlines():
        if line.startswith("COPY "):
            for source in line.split()[1:-1]:
                content.update(hashlib.sha256((HERE.parents[1] / source).read_bytes()).digest())
    return f"{IMAGE}:{content.hexdigest()[:16]}"


def build_image() -> str:
    image = image_name()
    result = subprocess.run(["docker", "build", "--quiet", "--tag", image, "--label", IMAGE,
                             "--file", str(HERE / "Dockerfile"), str(HERE.parents[1])],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        raise ReplayError(f"docker build: {result.stderr.strip()}")
    return image


def run_container(name: str, pack: Path, trees: Path, out: Path, containers: Containers, image: str) -> None:
    """One replay, by the plan `name`.json in `trees`. Writes `name`.json and `name`.log into `out`."""
    descriptor, unfinished = tempfile.mkstemp(prefix=f".{name}.", dir=out)
    try:
        with os.fdopen(descriptor, "wb") as answer, (out / f"{name}.log").open("wb") as log:
            status = containers.run([
                "docker", "run", "--rm", "--init", "--network", "none", "--memory", MEMORY, "--log-driver", "none",
                "--volume", f"{pack.resolve()}:/seeds.tar.xz:ro", "--volume", f"{trees.resolve()}:/releases:ro",
                image, "--pack", "/seeds.tar.xz", "--plan", f"/releases/{name}.json",
            ], stdout=answer, stderr=log)
        if status:
            lines = (out / f"{name}.log").read_text(encoding="utf-8", errors="replace").splitlines()
            raise ReplayError("\n  ".join([f"{name}: exit {status}:", *lines[-iso_seed.STDERR_LINES:]]))
        os.chmod(unfinished, 0o644)
        os.replace(unfinished, out / f"{name}.json")
    finally:
        Path(unfinished).unlink(missing_ok=True)


def report(name: str, result: dict[str, Any]) -> list[str]:
    """What nobody has explained yet in one result."""
    found = []
    for state in result["states"]:
        found += [f"{name}: {state['release']}: unlisted: {path}, written by {', '.join(state['changed'][path]['by'])}"
                  for path in state["unlisted"]]
        found += [f"{name}: {state['release']}: unexplained: {who}: {line}"
                  for who, lines in state["lines"].items() for line, reason in lines.items() if reason is None]
    return found


def summary(name: str, result: dict[str, Any]) -> str:
    """What the migrations of one result did, in a line."""
    outcomes = [outcome.split(":")[0] for state in result["states"] for outcome in state["migrations"].values()]
    return f"{name}: {len(result['states'])} states; migrations: " + (
        ", ".join(f"{outcomes.count(each)} {each}" for each in sorted(set(outcomes))) or "none")


def replay(seeds: list[str], chain: str | None, out: Path, *, pack: Path, jobs: int = 1,
           repo: Path = releases.REPO, known: list[releases.Release] | None = None) -> int:
    packed = seed_pack.load(pack)
    if missing := sorted(set(seeds) - set(packed)):
        raise ReplayError(f"no such seed in {pack.name}: {', '.join(missing)}")
    known = releases.read() if known is None else known
    out.mkdir(parents=True, exist_ok=True)
    plans = {}
    for key in seeds or sorted(packed):
        for each in [LOOK] if packed[key].release.startswith("mint") else [chain] if chain else CHAINS:
            plans[f"{key}-{each}"] = plan(packed[key], each, known)
    image = build_image()
    with tempfile.TemporaryDirectory(prefix="replay-") as work:
        trees = Path(work, "trees")
        trees.mkdir()
        for commit in sorted({needed["commit"] for each in plans.values() for needed in (*each["trees"], *each["again"])
                              if needed["commit"]}):
            releases.export(repo, commit, trees / commit, Path(work, "contents"))
        releases.export_working_tree(repo, trees / BRANCH)
        for name, each in plans.items():
            (trees / f"{name}.json").write_text(json.dumps(each), encoding="utf-8")
        containers = Containers()
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            replays = []
            try:  # from the first one on: somebody may stop the replay while they are handed out
                replays += [pool.submit(run_container, name, pack, trees, out, containers, image) for name in plans]
                for each in as_completed(replays):
                    each.result()
            except BaseException as error:  # one that failed, or somebody who has had enough: no waiting for the others
                pool.shutdown(wait=False, cancel_futures=True)
                containers.stop()
                if isinstance(error, Stopped):  # what it stopped may be done before the one that failed: name that one
                    # Not those that the shutdown took out of the queue: they never begin, nor count as done for wait().
                    wait([each for each in replays if not each.cancelled()])
                    raise next((each.exception() for each in replays if not each.cancelled()
                                and isinstance(each.exception(), ReplayError)
                                and not isinstance(each.exception(), Stopped)), error) from None
                raise
    found = []
    for name in plans:
        result = json.loads((out / f"{name}.json").read_text(encoding="utf-8"))
        print(summary(name, result), file=sys.stderr)
        found += report(name, result)
    for line in found:
        print(line)
    return 1 if found else 0


def _stopped_by(number: int, frame: object) -> None:
    raise SystemExit(128 + number)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="replay", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", action="append", default=[], metavar="KEY", help="for example 1.5.4-xfce")
    parser.add_argument("--chain", choices=CHAINS)
    parser.add_argument("--out", type=Path, required=True, metavar="DIR")
    parser.add_argument("--jobs", type=int, default=1, metavar="N", help="containers at a time")
    args = parser.parse_args(argv)
    before = {number: signal.signal(number, _stopped_by) for number in (signal.SIGINT, signal.SIGTERM)}
    try:
        return replay(args.seed, args.chain, args.out, jobs=args.jobs, pack=iso_seed.PACK)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"replay: {error}", file=sys.stderr)
        return 2
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


if __name__ == "__main__":
    sys.exit(main())
