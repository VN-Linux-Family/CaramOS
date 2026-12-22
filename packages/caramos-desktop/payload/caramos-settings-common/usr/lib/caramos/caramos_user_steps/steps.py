"""The steps: `/usr/share/caramos/user-steps/<NNNN>-<scope>-<name>.py`, scope `all`, `cinnamon` or `xfce` (S1, S9).

The same names as the login snippet's globs (`[0-9][0-9][0-9][0-9]-{all,<desktop>}-*.py`, regular files), so both
sides agree on the newest step: when they did not, the runner would start at every login.
"""

from __future__ import annotations

import importlib.util
import re
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

SCOPES = ("all", "cinnamon", "xfce")
STEP_RE = re.compile(r"^([0-9]{4})-(all|cinnamon|xfce)-(.*)\.py$", re.DOTALL)


@dataclass(frozen=True)
class Step:
    number: int
    scope: str
    name: str
    path: Path

    @property
    def label(self) -> str:
        return self.path.name


def find_steps(folder: Path, desktop: str) -> list[Step]:
    """The steps of `desktop` (its own and the `all` ones) in `folder`, in number order."""
    try:
        names = [entry.name for entry in folder.iterdir()]
    except OSError:
        return []
    found = []
    for name in names:
        match = STEP_RE.match(name)
        if match is None or match.group(2) not in ("all", desktop):
            continue
        path = folder / name
        if not path.is_file():
            continue
        found.append(Step(int(match.group(1)), match.group(2), match.group(3), path))
    return sorted(found, key=lambda step: (step.number, step.path.name))


def latest(folder: Path, desktop: str) -> int:
    """The highest step number of `desktop` in `folder`; 0 without steps."""
    return max((step.number for step in find_steps(folder, desktop)), default=0)


def load(step: Step) -> ModuleType:
    """The step's module, loaded under a name of its own."""
    spec = importlib.util.spec_from_file_location(f"caramos_user_step_{step.number:04d}", step.path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {step.label}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
