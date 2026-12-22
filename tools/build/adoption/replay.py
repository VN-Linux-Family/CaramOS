#!/usr/bin/env python3
"""replay: run every released caramos-ota over the seed of an ISO, and record what CaramOS had written after each one
(docs/caramos-1.7-packages/plan-phase-2b.md, Task 7; README.md here).

  replay.py --out DIR [--seed KEY ...] [--chain each|jump] [--jobs N]

`each`: every later release in turn, then the caramos-ota of this checkout. `jump`: this checkout's at once. Without
--chain both, without --seed every seed of the pack. One of Mint's originals is only looked at. DIR gets
<seed>-<chain>.json and the log beside it.

Exit status: 0; 1 when a release changed a file that no list names (each is printed with the migration that did it);
2 when something did not work. A migration that failed, or left something out, is printed and changes no status: read
those lines. Needs Docker. The containers have no network, and see the pack and the releases, read-only.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for folder in (HERE.parent, HERE.parents[1] / "qa"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))  # python3 -I leaves the script's own directory out of sys.path

import file_owners  # noqa: E402
from adoption import iso_seed, releases, seed_pack  # noqa: E402

IMAGE = "caramos-adoption-replay"
CHAINS = ("each", "jump")
LOOK = "look"  # of an original of Mint's: no release runs on it
BRANCH = "branch"  # how a state names the caramos-ota of this checkout
MEMORY = "1g"  # a run takes about 100 MiB


class ReplayError(RuntimeError):
    """A container did not finish."""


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
    return {
        "seed": seed.key, "trees": trees, "takeover": file_owners.read_paths(iso_seed.TAKEOVER),
        "leftovers": sorted({path for file in iso_seed.LEFTOVERS.glob("*.txt")
                             for path in file_owners.read_paths(file)}),
        "ignored": iso_seed.read_ignored(iso_seed.IGNORED),
    }


def build_image() -> None:
    result = subprocess.run(["docker", "build", "--quiet", "--tag", IMAGE, "--file", str(HERE / "Dockerfile"),
                             str(HERE.parents[1])], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        raise ReplayError(f"docker build: {result.stderr.strip()}")


def run_container(name: str, pack: Path, trees: Path, out: Path) -> None:
    """One replay, by the plan `name`.json in `trees`. Writes `name`.json and `name`.log into `out`."""
    descriptor, unfinished = tempfile.mkstemp(prefix=f".{name}.", dir=out)
    try:
        with os.fdopen(descriptor, "wb") as answer, (out / f"{name}.log").open("wb") as log:
            status = subprocess.run([
                "docker", "run", "--rm", "--init", "--network", "none", "--memory", MEMORY, "--log-driver", "none",
                "--volume", f"{pack.resolve()}:/seeds.tar.xz:ro", "--volume", f"{trees.resolve()}:/releases:ro",
                IMAGE, "--pack", "/seeds.tar.xz", "--plan", f"/releases/{name}.json",
            ], stdin=subprocess.DEVNULL, stdout=answer, stderr=log).returncode
        if status:
            lines = (out / f"{name}.log").read_text(encoding="utf-8", errors="replace").splitlines()
            raise ReplayError("\n  ".join([f"{name}: exit {status}:", *lines[-iso_seed.STDERR_LINES:]]))
        os.chmod(unfinished, 0o644)
        os.replace(unfinished, out / f"{name}.json")
    finally:
        Path(unfinished).unlink(missing_ok=True)


def report(name: str, result: dict[str, Any]) -> list[str]:
    """What a person has to look at in one result."""
    lines = []
    for state in result["states"]:
        lines += [f"{name}: {state['release']}: {migration}: {outcome}"
                  for migration, outcome in state["migrations"].items() if outcome != "ok"]
        lines += [f"{name}: {state['release']}: unlisted: {path}, written by {', '.join(state['changed'][path]['by'])}"
                  for path in state["unlisted"]]
    return lines


def replay(seeds: list[str], chain: str | None, out: Path, *, jobs: int = 1, pack: Path = iso_seed.PACK,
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
    build_image()
    with tempfile.TemporaryDirectory(prefix="replay-") as work:
        trees = Path(work, "trees")
        trees.mkdir()
        for commit in sorted({tree["commit"] for each in plans.values() for tree in each["trees"] if tree["commit"]}):
            releases.export(repo, commit, trees / commit, Path(work, "contents"))
        releases.export_working_tree(repo, trees / BRANCH)
        for name, each in plans.items():
            (trees / f"{name}.json").write_text(json.dumps(each), encoding="utf-8")
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            for container in [pool.submit(run_container, name, pack, trees, out) for name in plans]:
                container.result()
    results = {name: json.loads((out / f"{name}.json").read_text(encoding="utf-8")) for name in plans}
    for name, result in results.items():
        for line in report(name, result):
            print(line)
    return 1 if any(state["unlisted"] for result in results.values() for state in result["states"]) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="replay", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", action="append", default=[], metavar="KEY", help="for example 1.5.4-xfce")
    parser.add_argument("--chain", choices=CHAINS)
    parser.add_argument("--out", type=Path, required=True, metavar="DIR")
    parser.add_argument("--jobs", type=int, default=1, metavar="N", help="containers at a time")
    args = parser.parse_args(argv)
    try:
        return replay(args.seed, args.chain, args.out, jobs=args.jobs)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"replay: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
