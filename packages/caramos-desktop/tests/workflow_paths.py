"""Which files start a workflow, and which files a test loads: for the tests that compare the two. The `paths` of a
workflow miss a file sooner or later when somebody writes them down from memory, and then a change that breaks the cases
is merged without having run them (handover.yml: test_handover_apt.py)."""

from __future__ import annotations

import ast
import re
import subprocess
from collections.abc import Iterable
from pathlib import Path

TOP = Path(__file__).resolve().parents[3]
# In the folders of the packages, but in no case of a test: words about the package.
NOT_READ = re.compile(r".*\.md|.*/debian/copyright(\.d/.*)?|.*\.lintian-overrides")


def filters(workflow: Path, event: str) -> list[str]:
    """The `paths` of `on.<event>` in the workflow, in their order. No YAML library: Ubuntu's runner may lack one."""

    text = workflow.read_text(encoding="utf-8")
    block = re.search(rf"^  {event}:\n(?P<body>(?:    .*\n)+)", text, re.MULTILINE)
    paths = re.search(r"^    paths:\n(?P<items>(?:      [-#].*\n)+)", block["body"], re.MULTILINE) if block else None
    if not paths:
        raise AssertionError(f"{event} of {workflow.name} has no paths")
    items = [line.strip()[2:] for line in paths["items"].splitlines() if line.strip().startswith("- ")]
    return [re.sub(r"\s+#.*", "", item).strip().strip("'\"") for item in items]


def pattern(glob: str) -> re.Pattern[str]:
    """GitHub's filter pattern: `**` any characters, `*` and `?` none of them a slash."""

    words = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.compile("".join(words.get(part, re.escape(part)) for part in re.split(r"(\*\*/?|\*|\?)", glob)))


def matched(path: str, rules: Iterable[str]) -> bool:
    """As GitHub decides it: the last pattern that fits counts, and a `!` one leaves the path out."""

    found = False
    for rule in rules:
        if pattern(rule.removeprefix("!")).fullmatch(path):
            found = not rule.startswith("!")
    return found


def tracked(*folders: str) -> list[str]:
    """The files that git knows below these folders of the repository."""

    shown = subprocess.run(["git", "-C", str(TOP), "ls-files", "-z", "--", *folders], capture_output=True, check=True)
    return [name for name in shown.stdout.decode().split("\0") if name]


def imported(starts: Iterable[Path], folders: Iterable[Path]) -> set[str]:
    """The files of the repository that these modules import from these folders, and those import, and so on; an import
    inside a function counts too, which no look at sys.modules would show before the function runs."""

    folders, todo, found = list(folders), list(starts), set()

    def look(folder: Path, name: str) -> None:
        """The files of the module `name`: its own and that of every package above it."""

        parts = [part for part in name.split(".") if part]
        for count in range(1, len(parts) + 1):
            base = folder.joinpath(*parts[:count])
            todo.extend(path for path in (base.with_suffix(".py"), base / "__init__.py") if path.is_file())

    while todo:
        path = todo.pop().resolve()
        if path in found:
            continue
        found.add(path)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
            if isinstance(node, ast.Import):
                names, places = [alias.name for alias in node.names], folders
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                names = [module, *(f"{module}.{alias.name}" for alias in node.names)]
                places = [path.parents[node.level - 1]] if node.level else folders
            else:
                continue
            for name in names:
                for place in places:
                    look(place, name)
    return {path.relative_to(TOP).as_posix() for path in found}
