"""The section about caramos-convert in docs/release-process.md: its names, links and commands are the real ones."""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
import unittest
from pathlib import Path

from caramos_convert import way_back

PACKAGE = Path(__file__).resolve().parents[1]
TOP = PACKAGE.parents[1]
DOC = TOP / "docs/release-process.md"
HEADING = "## caramos-convert: file `.deb` cho máy Linux Mint"
ANCHOR = "#caramos-convert-file-deb-cho-máy-linux-mint"
VERSION = "<số phiên bản>"
SCRIPT = "install-caramos-mint.sh"


class ReleaseDocTest(unittest.TestCase):
    def setUp(self) -> None:
        self.document = DOC.read_text(encoding="utf-8")
        self.assertEqual(self.document.count(f"\n{HEADING}\n"), 1)
        self.section = self.document.partition(f"\n{HEADING}\n")[2].partition("\n## ")[0]
        self.commands = [line.strip() for block in re.findall(r"```bash\n(.*?)```", self.section, re.DOTALL)
                         for line in block.splitlines()]

    def test_file_name_is_the_one_that_make_deb_builds(self) -> None:
        result = subprocess.run(["make", "-n", "-C", PACKAGE, "deb"], capture_output=True, text=True, check=True)
        built = set(re.findall(r"caramos-convert_[^/'\"\s]+_all\.deb", result.stdout))
        self.assertEqual(len(built), 1, result.stdout)
        version = subprocess.run(["dpkg-parsechangelog", "-S", "Version"], cwd=PACKAGE, capture_output=True, text=True,
                                 check=True).stdout.strip()
        named = set(re.findall(r"caramos-convert_.*?\.deb", self.section))
        self.assertEqual({name.replace(VERSION, version) for name in named}, built)
        self.assertIn("make -C packages/caramos-convert deb", self.commands)

    def test_the_tag_starts_no_build_and_is_no_release_tag(self) -> None:
        """convert-<version>: no workflow runs for it, and the tools that read CaramOS's release tags pass over it."""
        name = f"convert-{VERSION}"
        self.assertIn(f"git push origin refs/tags/{name}", self.commands)
        self.assertTrue(any(line.startswith(f"git clone --depth 1 --branch {name} ") for line in self.commands))
        tag = "convert-1.0.1"
        for workflow in sorted((TOP / ".github/workflows").glob("*.yml")):
            with self.subTest(workflow=workflow.name):
                text = workflow.read_text(encoding="utf-8")
                self.assertNotRegex(text, r"(?m)^  (create|delete|release):")
                push = re.search(r"(?m)^  push:\n((?:    .*\n|\s*\n)+)", text)
                self.assertEqual(push is None, not re.search(r"(?m)^  push:", text))
                if push is None:
                    continue
                # Without `branches` or `tags`, a push of any tag starts it.
                self.assertRegex(push[1], r"(?m)^    (branches|tags):")
                self.assertNotIn("tags-ignore:", push[1])
                tags = re.search(r"(?m)^    tags:\n((?:      - .*\n)+)", push[1])
                self.assertEqual(tags is None, "    tags:" not in push[1])
                for pattern in re.findall(r"- ['\"]?([^'\"\n]+)", tags[1]) if tags else ():
                    self.assertFalse(fnmatch.fnmatchcase(tag, pattern), pattern)
        for tool, pattern in (("tools/build/adoption/releases.py", r'RELEASE_TAG = re.compile\(r"([^"]+)"\)'),
                              ("tools/release/release.py", r'"--match", "([^"]+)"')):
            found = re.findall(pattern, (TOP / tool).read_text(encoding="utf-8"))
            self.assertTrue(found, tool)
            for one in found:
                fits = re.match(one, tag) if tool.endswith("releases.py") else fnmatch.fnmatchcase(tag, one)
                self.assertFalse(fits, f"{tool}: {one}")

    def test_the_three_lines_for_a_terminal(self) -> None:
        name = f"caramos-convert_{VERSION}_all.deb"
        start = self.commands.index("wget <địa chỉ của file>")
        self.assertEqual(self.commands[start + 1:start + 3], [f"sha256sum {name}", f"sudo apt install ./{name}"])

    def test_the_one_line(self) -> None:
        """The only line piped into a shell is the one of the website, and it fetches the script that `make web` fills."""
        piped = [line for line in self.commands if re.search(r"\|\s*(sudo\s+)?(ba)?sh\b", line)]
        self.assertEqual(piped, [f"curl -fsSL https://caramos.vietnamlinuxfamily.net/{SCRIPT} | sudo bash"])
        self.assertIn("make -C packages/caramos-convert web URL='<địa chỉ của file>'", self.commands)
        result = subprocess.run(["make", "-n", "-C", PACKAGE, "web", "URL=x"], capture_output=True, text=True,
                                check=True)
        self.assertIn(f"build/{SCRIPT}", result.stdout)
        self.assertIn(f"packages/caramos-convert/build/{SCRIPT}", self.section)
        self.assertIn(f"public/{SCRIPT}", self.section)
        self.assertIn(SCRIPT, (PACKAGE / "README.md").read_text(encoding="utf-8"))

    def test_the_text_for_the_page(self) -> None:
        """The command is run as it stands there: it prints the whole text, without the marks of the template."""
        command = next(line for line in self.commands if "way_back" in line)
        result = subprocess.run(["bash", "-c", command], cwd=TOP, env={**os.environ, "LC_ALL": "C.UTF-8"},
                                capture_output=True, text=True, encoding="utf-8", check=True)
        self.assertEqual(result.stdout, way_back.text([]))
        self.assertNotIn("@", result.stdout)
        self.assertIn(way_back.ENGLISH_HEADING, result.stdout)

    def test_links_and_paths(self) -> None:
        targets = [DOC.parent / link for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", self.section)]
        targets += [TOP / path for path in re.findall(r"packages/caramos-convert/[\w./-]+", self.section)
                    if "/build" not in path]
        targets += [PACKAGE / "data/cach-quay-lai.txt", TOP / "install-caramos-ota.sh"]
        for target in targets:
            with self.subTest(target=target):
                self.assertTrue(target.exists())
        for document in (DOC, TOP / "packages/README.md", PACKAGE / "README.md"):
            links = re.findall(rf"\]\(([^)#]*){ANCHOR}\)", document.read_text(encoding="utf-8"))
            self.assertTrue(links, document)
            for link in links:
                self.assertEqual((document.parent / link).resolve() if link else document, DOC, document)


if __name__ == "__main__":
    unittest.main()
