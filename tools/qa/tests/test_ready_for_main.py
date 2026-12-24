"""What has to be done before caramos-1.7-packages goes into main (Task 9 of
docs/caramos-1.7-packages/plan-phase-4a-release.md). Task 11 of that plan is the way there; this file says what is still
missing.

The workflow tests run on every commit: the branch's workflows must already be right for main. The others ask for what
can only be done for the release itself, so they read caramos-ota's changelog and skip while its newest entry is below
1.7.0-0caramos1. The pull request that stamps 1.7.0 (Task 11 Step 4) carries the number, so it is red until each of them
is done.

The record of the gate, the table "Cổng GĐ4a" in docs/caramos-1.7-packages/qa-runs/phase-4a.md (Task 10b), is a
Markdown table below a heading that holds "Cổng GĐ4a", with the columns case, machine, N, result, link in this order.
The case is written as in qa.md ("TC-ROL-07", "TC-REL-04, phần thử", "REG-05"; backticks and the "TC-" are optional),
the result is "đạt", or "anh đồng ý bỏ qua" for a case that is not a P0, and the link is a Markdown link or an address.
A case may have several rows (REG-01..17 run on three kinds of machine); each of them must be such a row.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import tempfile
import unicodedata
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WORKFLOWS = REPO / ".github" / "workflows"
BRANCH = "caramos-1.7-packages"
DOCS = REPO / "docs" / "caramos-1.7-packages"
QA = DOCS / "qa.md"
GATE_RECORD = DOCS / "qa-runs" / "phase-4a.md"
GATE_HEADING = "Cổng GĐ4a"
CHANGELOG = REPO / "packages" / "caramos-ota" / "debian" / "changelog"
RELEASE = "1.7.0-0caramos1"
DIST = REPO / "packages" / "caramos-ota" / "usr" / "lib" / "python3" / "dist-packages"
ROLLOUT = DIST / "caramos_ota" / "rollout.py"
MIGRATIONS = DIST / "caramos_ota_update" / "migrations"
SUPERSEDED_TEST = REPO / "packages" / "caramos-ota" / "tests" / "test_superseded.py"
LEDGER_FIELD = "superseded_by_package"
PLAN = "Task 11 of docs/caramos-1.7-packages/plan-phase-4a-release.md"

# Workflows that run for the branch only, and why main needs no such run.
BRANCH_ONLY = {
    "iso-branch.yml": "on main build.yml itself builds both ISOs on every push, and can be started by hand",
}

# Kept on the branch only for comparing with main's hand-written RELEASE_HISTORY (docs/caramos-1.7-packages/README.md).
FROZEN_COPIES = (
    "tools/qa/tests/test_release_history_main.py",
    "packages/caramos-ota/tests/test_release_history_hand_written.py",
    "packages/caramos-ota/tests/data/release_history_hand_written.py",
)

# Cases of qa.md that can only happen after the gate, and are recorded after the release (Task 12). BOOT-04 is about
# caramos-convert, which has a release of its own after 1.7.0 (the owner's decision of 24/12/2026, in qa.md).
AFTER_THE_RELEASE = ("TC-REL-04, phần thật", "TC-BOOT-04")
# Asked for by the gate although its brackets do not say 4a: the gate runs it again (qa.md section 6).
GATE_BY_NAME = ("TC-REL-01",)
REGRESSIONS = tuple(f"REG-{number:02d}" for number in range(1, 18))
PASSED = "đạt"
WAIVED = "anh đồng ý bỏ qua"


# --- reading the files -------------------------------------------------------------------------------------------

def _plain(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip()


def _scalar(text: str) -> str:
    """A YAML scalar of one line, without its comment and quotes."""

    text = re.sub(r"\s+#.*$", "", text).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        text = text[1:-1]
    return text


def triggers(path: Path) -> dict[str, dict[str, list[str]]]:
    """The events under `on:` of a workflow, each with its keys (branches, paths, ...) and their values.

    Enough YAML for these files: events two spaces in, their keys four, a value inline (`[a, b]` or a scalar) or as a
    list of `- item` lines below the key. Deeper keys (the inputs of workflow_dispatch) are not read.
    """

    events: dict[str, dict[str, list[str]]] = {}
    event = key = None
    inside = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            inside = line.startswith("on:")
            if inside and _scalar(line[3:]):
                raise AssertionError(f"{path.name}: `on:` in one line is not read by this test, write it as a block")
            continue
        if not inside:
            continue
        stripped = line.strip()
        if indent == 2:
            event = stripped.split(":", 1)[0]
            events[event] = {}
            key = None
        elif indent == 4 and event is not None and not stripped.startswith("- "):
            key, _, value = stripped.partition(":")
            value = _scalar(value)
            if value.startswith("[") and value.endswith("]"):
                events[event][key] = [_scalar(item) for item in value[1:-1].split(",") if item.strip()]
            else:
                events[event][key] = [value] if value else []
        elif stripped.startswith("- ") and event is not None and key is not None:
            events[event][key].append(_scalar(stripped[2:]))
        elif not stripped.startswith("- "):
            key = None              # a deeper key: what follows belongs to it
    return events


def workflow_files() -> list[Path]:
    files = sorted([*WORKFLOWS.glob("*.yml"), *WORKFLOWS.glob("*.yaml")])
    if not files:
        raise AssertionError(f"no workflow in {WORKFLOWS}")
    return files


def caramos_ota_version() -> str:
    first = CHANGELOG.read_text(encoding="utf-8").splitlines()[0]
    match = re.match(r"caramos-ota \(([^)\s]+)\)", first)
    if match is None:
        raise AssertionError(f"{CHANGELOG}: the first line names no version: {first!r}")
    return match.group(1)


def at_least(version: str, other: str) -> bool:
    return subprocess.run(["dpkg", "--compare-versions", version, "ge", other], check=False).returncode == 0


def qa_entries() -> dict[str, tuple[str, list[str]]]:
    """Every `**TC-…**` entry of qa.md: its name, with its priority and the phases of its brackets.

    "(P0 · VM · GĐ4a, 4b)" gives ("P0", ["4a", "4b"]); "(P0 · tay · khi phát hành 1.7.0)" gives one phase with those
    words.
    """

    entries: dict[str, tuple[str, list[str]]] = {}
    for line in QA.read_text(encoding="utf-8").splitlines():
        match = re.match(r"- \*\*(TC-[^*]+)\*\* \(([^)]*)\)", line)
        if match is None:
            continue
        name = _plain(match.group(1))
        parts = [part.strip() for part in match.group(2).split("·")]
        phases = [re.sub(r"^GĐ", "", phase.strip()) for phase in parts[-1].split(",")]
        if name in entries:
            raise AssertionError(f"qa.md: {name} is there twice")
        entries[name] = (parts[0], phases)
    if not entries:
        raise AssertionError("qa.md: no entry **TC-…** found")
    return entries


def regressions() -> list[str]:
    return re.findall(r"^\| (REG-\d+) \|", QA.read_text(encoding="utf-8"), flags=re.M)


def gate_cases() -> dict[str, str]:
    """The cases of the gate of phase 4a, each with its priority (a REG case counts as a P0: qa.md asks all to pass)."""

    cases = {}
    for name, (priority, phases) in qa_entries().items():
        if "4a" in phases or (priority == "P0" and {"2", "3"} & set(phases)) or name in GATE_BY_NAME:
            cases[name] = priority
    for name in REGRESSIONS:
        cases[name] = "P0"
    return cases


def _case_key(text: str) -> str:
    return re.sub(r"^TC-", "", _plain(text.replace("`", "").replace("*", "")))


def gate_record(path: Path) -> dict[str, list[tuple[str, str]]]:
    """The rows of the table "Cổng GĐ4a": case -> [(result, link)]. The first table below the first heading that
    holds those words."""

    where = path.relative_to(REPO) if path.is_relative_to(REPO) else path
    if not path.exists():
        raise AssertionError(f'{where} is not there: Task 10b writes the table "{GATE_HEADING}" into it.')
    rows: dict[str, list[tuple[str, str]]] = {}
    heading = under = header_seen = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            if header_seen:
                break
            under = GATE_HEADING in _plain(line)
            heading = heading or under
            continue
        if not under:
            continue
        if not line.startswith("|"):
            if header_seen:
                break
            continue
        cells = [_plain(cell) for cell in line.strip().strip("|").split("|")]
        if not header_seen:
            header_seen = True
            continue
        if all(re.fullmatch(r":?-+:?", cell) for cell in cells):
            continue
        if len(cells) != 5:
            raise AssertionError(f'{where}, "{GATE_HEADING}": a row without the five columns case, machine, N, '
                                 f"result, link: {line}")
        rows.setdefault(_case_key(cells[0]), []).append((cells[3].replace("*", "").strip(), cells[4]))
    if not heading:
        raise AssertionError(f'{where} has no heading "{GATE_HEADING}" (Task 10b).')
    return rows


def gate_problems(cases: dict[str, str], rows: dict[str, list[tuple[str, str]]]) -> tuple[list[str], list[str]]:
    """The cases without a row, and the rows that do not pass the gate."""

    missing, wrong = [], []
    for name, priority in sorted(cases.items()):
        recorded = rows.get(_case_key(name))
        if not recorded:
            missing.append(name)
            continue
        allowed = (PASSED,) if priority == "P0" else (PASSED, WAIVED)
        for result, link in recorded:
            if result.lower() not in allowed:
                wrong.append(f"{name}: result {result!r}, needs {' or '.join(repr(a) for a in allowed)}")
            if not re.search(r"\[[^\]]+\]\([^)\s]+\)|https?://\S+", link):
                wrong.append(f"{name}: no link to the run")
    return missing, wrong


def _literal(path: Path, name: str):
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            return ast.literal_eval(node.value)
    raise AssertionError(f"{path.relative_to(REPO)} assigns no {name}")


# --- the tests ---------------------------------------------------------------------------------------------------

class BranchWorkflowsTests(unittest.TestCase):
    """Right on every commit: after the merge these files are main's."""

    def test_workflows_of_the_branch_run_for_main(self) -> None:
        missing = []
        for path in workflow_files():
            for event, keys in triggers(path).items():
                branches = keys.get("branches", [])
                if BRANCH in branches and "main" not in branches and path.name not in BRANCH_ONLY:
                    missing.append(f"{path.name} ({event})")
        self.assertEqual([], missing, f"these run for {BRANCH} and not for main, so after 1.7.0 they would never "
                                      f"run again: write `branches: [main, {BRANCH}]`, or name the file in "
                                      "BRANCH_ONLY with the reason main needs no such run")

    def test_path_filtered_workflows_can_be_started(self) -> None:
        missing = []
        for path in workflow_files():
            events = triggers(path)
            push = events.get("push", {})
            if ("paths" in push or "paths-ignore" in push) and "workflow_dispatch" not in events \
                    and path.name not in BRANCH_ONLY:
                missing.append(path.name)
        self.assertEqual([], missing, "these run on a push only when it changes their paths, so a release commit "
                                      "may have no run of them (check 4 of Task 4 asks for one): add "
                                      "`workflow_dispatch:` under `on:`")

    def test_no_workflow_checks_out_the_branch(self) -> None:
        pattern = re.compile(r"^\s*ref:\s*['\"]?(refs/heads/)?" + re.escape(BRANCH) + r"['\"]?\s*(#.*)?$", re.M)
        found = [path.name for path in workflow_files() if pattern.search(path.read_text(encoding="utf-8"))]
        self.assertEqual([], found, f"these check out {BRANCH} by name; after 1.7.0 they must read the commit they "
                                    "run on: take the branch's copy of the file, without `ref:`")

    def test_the_reader_reads_these_files(self) -> None:
        """The small YAML reader above finds what the three tests need, on files whose triggers are known."""

        pr_checks = triggers(WORKFLOWS / "pr-checks.yml")
        self.assertEqual(["main", BRANCH, "caramos-2.0*"], pr_checks["push"]["branches"])
        self.assertEqual(["**.md"], pr_checks["push"]["paths-ignore"])
        self.assertIn("workflow_dispatch", pr_checks)
        build = triggers(WORKFLOWS / "build.yml")
        self.assertEqual(["v*"], build["push"]["tags"])
        self.assertEqual({"inputs": []}, build["workflow_dispatch"])       # its inputs are not read
        self.assertIn("packages/caramos-artwork/**", triggers(WORKFLOWS / "artwork.yml")["push"]["paths"])


class GateListTests(unittest.TestCase):
    """Right on every commit: the gate can be passed before the release."""

    def test_the_gate_lists_nothing_after_the_release(self) -> None:
        entries = qa_entries()
        cases = gate_cases()
        for name in AFTER_THE_RELEASE:
            self.assertIn(name, entries, f"qa.md has no entry **{name}**; AFTER_THE_RELEASE names the cases that "
                                         "are recorded after the release")
        self.assertEqual([], sorted(set(AFTER_THE_RELEASE) & set(cases)),
                         "the gate asks for a case that can only be done after the release: it could never be "
                         "green. Split the case in qa.md, as TC-REL-04 is split into \"phần thử\" and \"phần thật\"")
        for name in ("TC-REL-04, phần thử", *GATE_BY_NAME):
            self.assertIn(name, cases)
        self.assertEqual(list(REGRESSIONS), regressions(), "qa.md's table of regression cases changed: "
                                                           "REGRESSIONS here must name the same")


class GateRecordReaderTests(unittest.TestCase):
    """How the table of the gate is read and judged, on small records of its own."""

    CASES = {"TC-ROL-07": "P0", "TC-REP-06": "P1", "TC-REL-04, phần thử": "P0", "REG-05": "P0"}
    GOOD = (
        "# GĐ4a\n\n## Bộ phát dần, chạy sớm\n\n| Ca | Máy | N | Kết quả | Link |\n|---|---|---|---|---|\n"
        "| TC-ROL-07 | — | 3 | lỗi | — |\n\n"
        "## Cổng GĐ4a\n\nGhi theo Task 10b.\n\n| Ca | Máy | N | Kết quả | Link |\n|---|---|---|---|---|\n"
        "| ROL-07 | caram2a | 7 | đạt | [log](runs/rol-07.md) |\n"
        "| `TC-REP-06` | — | 7 | anh đồng ý bỏ qua | https://github.com/VN-Linux-Family/CaramOS/issues/1 |\n"
        "| TC-REL-04, phần thử | caram2a | 7 | **đạt** | [run](https://example.invalid/r) |\n"
        "| REG-05 | qa-c-170 | 7 | Đạt | [a](a.md) |\n"
        "| REG-05 | caramos-real | 7 | đạt | [b](b.md) |\n\n"
        "| TC-ROL-07 | — | — | lỗi | — |\n"
    )

    def record(self, text: str) -> dict[str, list[tuple[str, str]]]:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        (folder / "phase-4a.md").write_text(text, encoding="utf-8")
        return gate_record(folder / "phase-4a.md")

    def test_a_whole_record_passes(self) -> None:
        rows = self.record(self.GOOD)
        self.assertEqual(2, len(rows["REG-05"]))
        self.assertEqual(([], []), gate_problems(self.CASES, rows))

    def test_what_does_not_pass(self) -> None:
        for old, new, expected in (
                ("| ROL-07 | caram2a | 7 | đạt |", "| ROL-07 | caram2a | 7 | anh đồng ý bỏ qua |", "ROL-07: result"),
                ("| REG-05 | caramos-real | 7 | đạt |", "| REG-05 | caramos-real | 7 | lỗi |", "REG-05: result"),
                ("anh đồng ý bỏ qua | https://github.com/VN-Linux-Family/CaramOS/issues/1",
                 "lỗi | https://example.invalid/r", "REP-06: result"),
                ("[log](runs/rol-07.md)", "xem log", "ROL-07: no link"),
                ("| TC-REL-04, phần thử |", "| TC-REL-04, phần thật |", "missing"),
        ):
            with self.subTest(new=new):
                self.assertIn(old, self.GOOD)
                missing, wrong = gate_problems(self.CASES, self.record(self.GOOD.replace(old, new)))
                if expected == "missing":
                    self.assertEqual((["TC-REL-04, phần thử"], []), (missing, wrong))
                else:
                    self.assertEqual([], missing)
                    self.assertEqual(1, len(wrong), wrong)
                    self.assertIn(expected, wrong[0])

    def test_a_record_that_cannot_be_read(self) -> None:
        with self.assertRaisesRegex(AssertionError, "no heading"):
            self.record(self.GOOD.replace("## Cổng GĐ4a", "## Cổng"))
        with self.assertRaisesRegex(AssertionError, "five columns"):
            self.record(self.GOOD.replace("| REG-05 | qa-c-170 | 7 |", "| REG-05 | 7 |"))
        with self.assertRaisesRegex(AssertionError, "Task 10b writes"):
            gate_record(Path(tempfile.gettempdir()) / "no-such-folder-of-task-9" / "phase-4a.md")


class ReadyForMainTests(unittest.TestCase):
    """Asked only from the release on: the pull request that stamps 1.7.0 is red until each is done."""

    def setUp(self) -> None:
        version = caramos_ota_version()
        if not at_least(version, RELEASE):
            self.skipTest(f"caramos-ota is at {version}, below {RELEASE}: asked by the pull request of {PLAN}")

    def test_frozen_copies_are_gone(self) -> None:
        left = [name for name in FROZEN_COPIES if (REPO / name).exists()]
        self.assertEqual([], left, "from 1.7.0 main writes no RELEASE_HISTORY by hand, so nothing is left to "
                                   f"compare: delete these files ({PLAN}, Step 4)")

    def test_the_gate_is_recorded(self) -> None:
        missing, wrong = gate_problems(gate_cases(), gate_record(GATE_RECORD))
        problems = [f"{name}: no row" for name in missing] + wrong
        self.assertEqual([], problems, f'the table "{GATE_HEADING}" of {GATE_RECORD.relative_to(REPO)} does not pass '
                                       "the gate yet: run each case and write its row, with a link to the run (Task "
                                       "10b of docs/caramos-1.7-packages/plan-phase-4a-release.md). A P0 needs "
                                       f"{PASSED!r}; another case {PASSED!r} or, when the owner said so, {WAIVED!r}")

    def test_the_engine_is_connected(self) -> None:
        url = _literal(ROLLOUT, "URL")
        self.assertTrue(url, f"{ROLLOUT.relative_to(REPO)}: URL is empty, so every release would go to everybody "
                             "at once: connect the rollout engine to the CaramOS site (engine Task 14 of "
                             "docs/caramos-1.7-packages/plan-phase-4a-engine.md)")

    def test_the_ledger_marks_are_fixed(self) -> None:
        unmarked = sorted(path.parent.name for path in MIGRATIONS.glob("*/manifest.json")
                          if re.match(r"\d{14}_", path.parent.name)
                          and LEDGER_FIELD not in json.loads(path.read_text(encoding="utf-8")))
        newest = unmarked[-1] if unmarked else ""
        seeded = _literal(SUPERSEDED_TEST, "SEEDED_UP_TO")
        self.assertEqual(newest, seeded,
                         f"{SUPERSEDED_TEST.relative_to(REPO)}: SEEDED_UP_TO must be the newest migration without "
                         f'"{LEDGER_FIELD}", {newest}: a system built from the packages of 1.7.0 has every migration '
                         "up to it in its seed. Set it (and WITHOUT_THE_FIELD) as the last merge of main does "
                         f"({PLAN}, Step 3); from 1.7.0 neither moves")


if __name__ == "__main__":
    unittest.main()
