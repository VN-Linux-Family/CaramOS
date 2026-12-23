"""fetch_released: the seeds of the released ISOs that are only on a server (docs/caramos-1.7-packages/plan-phase-2b.md,
Task 9). Every server here is on 127.0.0.1; no test asks for an ISO anywhere else.

The images are the small ones of test_adoption_seed.py, and iso_seed.extract() stands for the container that reads
them; the last test starts the container and needs CARAMOS_RANGE_TEST=1. With CARAMOS_RANGE_ISOS=<folder> it reads the
real ISOs in there, laid out as on the server, v<V>/CaramOS-<V>-<E>-amd64.iso (README.md of tools/build/adoption)."""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest import mock

from adoption import fetch_released, iso_seed, seed_pack

from .support import require_tools
from .test_adoption_seed import ImageTestCase, RangeHandler, RangeServer, range_test, write

IMAGES = (("1.4.0", "cinnamon"), ("1.4.0", "xfce"), ("1.3.0", "cinnamon"), ("1.5.4", "cinnamon"))


class SiteServer(RangeServer):
    """A folder with v<V>/<ISO> below it, behind the same redirect. `cut`: the numbers of the requests whose answer
    breaks off in the middle."""

    def __init__(self, folder: Path, cut: tuple[int, ...] = ()) -> None:
        super().__init__(folder)
        self.RequestHandlerClass, self.folder, self.cut, self.asked = SiteHandler, folder, cut, []

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/project"


class SiteHandler(RangeHandler):
    server: SiteServer

    def answer(self, body: bool) -> None:
        kind, _, name = self.path.lstrip("/").partition("/")
        file = self.server.folder / name
        if not file.is_file():
            self.send_error(404)
            return
        if kind == "project":
            self.send_response(302)
            self.send_header("Location", f"/mirror/{name}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        with self.server.lock:
            self.server.requests += body
            number = self.server.requests
            self.server.asked.append(name)
        size = file.stat().st_size
        first, _, last = self.headers.get("Range", "bytes=0-").removeprefix("bytes=").partition("-")
        start, end = int(first), min(int(last or size - 1), size - 1)
        self.send_response(206)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        if not body:
            return
        with file.open("rb") as content:
            content.seek(start)
            data = content.read(end - start + 1)
        if number in self.server.cut:
            data = data[: len(data) // 2]
            self.close_connection = True
        with self.server.lock:
            self.server.sent += len(data)
        self.wfile.write(data)


@contextlib.contextmanager
def site(folder: Path, **options: Any) -> Iterator[SiteServer]:
    with SiteServer(folder, **options) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


class ReadmeTests(unittest.TestCase):
    def test_the_released_images(self) -> None:
        # Counted in the 2b plan: 32 released images before 1.6.0, two of them (1.5.4) in the pack since Task 6.
        images = fetch_released.read_images(fetch_released.README)
        known = {(image.release, image.edition): image.iso_bytes for image in images}
        self.assertEqual(len(images), len(known))
        self.assertEqual(known.get(("1.0.1", "cinnamon"), 3982929920), 3982929920)
        self.assertEqual(known.get(("1.5.3.1", "xfce"), 2874454016), 2874454016)
        packed = seed_pack.load(iso_seed.PACK)
        self.assertEqual(len({*(f"{release}-{edition}" for release, edition in known),
                              *(key for key in packed if not key.startswith("mint") and key < "1.6")}), 32)

    def test_the_table_is_read(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder, "README.md")
            file.write_text("| Release | Cinnamon, bytes | Xfce, bytes |\n|---|---|---|\n| 1.0.1 | 12 | — |\n"
                            "| 1.4.0 | 34 | 56 |\n| 1.3.10 | 78 | — |\n| 1.3.9 | 90 | — |\n", encoding="utf-8")
            images = fetch_released.read_images(file)
        # The Xfce images first (4b waits for them), then by release.
        self.assertEqual([(image.key, image.iso_bytes) for image in images], [
            ("1.4.0-xfce", 56), ("1.0.1-cinnamon", 12), ("1.3.9-cinnamon", 90), ("1.3.10-cinnamon", 78),
            ("1.4.0-cinnamon", 34)])
        self.assertEqual(images[0].url("http://h/x"), "http://h/x/v1.4.0/CaramOS-1.4.0-xfce-amd64.iso")


class FetchTests(ImageTestCase):
    """The command against a folder of small ISOs on 127.0.0.1, with extract() in the place of the container."""

    def setUp(self) -> None:
        super().setUp()
        self.site, self.kept, self.pack = self.work / "site", self.work / "kept", self.work / "seeds.tar.xz"
        self.sizes, self.extracted, self.at_work, self.most = {}, [], 0, 0
        self.lock = threading.Lock()
        for release, edition in IMAGES:
            self.publish(release, edition)
        local = self.work / "local"
        iso_seed.extract(self.file("1.5.4", "cinnamon"), local, ["/etc/default/", "/etc/caramos-release"])
        seed_pack.add(self.pack, iso_seed.make_seed(
            local, ["/etc/default/", "/etc/caramos-release"], release="1.5.4", edition="cinnamon",
            iso_bytes=self.sizes["1.5.4-cinnamon"], source="local"), local)
        self.readme()
        for name, value in (("PAUSE", 0), ("extract_remote", self.extract_remote)):
            patch = mock.patch.object(fetch_released if name == "PAUSE" else iso_seed, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(fetch_released, "today", lambda: ["/etc/caramos-release", "/etc/default/"])
        patch.start()
        self.addCleanup(patch.stop)

    def file(self, release: str, edition: str) -> Path:
        return self.site / f"v{release}/CaramOS-{release}-{edition}-amd64.iso"

    def publish(self, release: str, edition: str, *, says: str | None = None, volume: str = "CaramOS") -> None:
        write(self.tree, {"etc/caramos-release": f'NAME="CaramOS"\nVERSION="{says or release}"\n',
                          "etc/default/which": f"{release} {edition}\n"})
        file = self.file(release, edition)
        file.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(self.image(f"{release}-{edition}.iso"), file)
        if volume != "CaramOS":
            with file.open("r+b") as image:
                image.seek(fetch_released.VOLUME_AT)
                image.write(volume.encode().ljust(fetch_released.VOLUME_BYTES))
        self.sizes[f"{release}-{edition}"] = file.stat().st_size

    def readme(self, **sizes: int) -> None:
        sizes = {**self.sizes, **{key.replace("_", "."): size for key, size in sizes.items()}}
        file = self.work / "README.md"
        file.write_text("".join(
            f"| {release} | {sizes.get(f'{release}-cinnamon', '—')} | {sizes.get(f'{release}-xfce', '—')} |\n"
            for release in ("1.3.0", "1.4.0")), encoding="utf-8")
        patch = mock.patch.object(fetch_released, "README", file)
        patch.start()
        self.addCleanup(patch.stop)

    def extract_remote(self, url: str, out: Path, paths: list[str]) -> int:
        with self.lock:
            self.at_work += 1
            self.most = max(self.most, self.at_work)
            self.extracted.append(url.rpartition("/")[2])
        try:
            time.sleep(0.1)
            iso_seed.extract(self.site / url.partition("/project/")[2], out, paths)
        finally:
            with self.lock:
                self.at_work -= 1
        return 1000

    def run_main(self, url: str, *arguments: str) -> tuple[int, str]:
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            status = fetch_released.main(["--base-url", url, "--kept", str(self.kept), "--pack", str(self.pack),
                                          *arguments])
        return status, out.getvalue()

    def test_every_image_and_the_control_first(self) -> None:
        with site(self.site) as server:
            status, said = self.run_main(server.url)
        self.assertEqual(status, 0, said)
        self.assertEqual(self.extracted[0], "CaramOS-1.5.4-cinnamon-amd64.iso")
        self.assertEqual(sorted(self.extracted), sorted(
            f"CaramOS-{release}-{edition}-amd64.iso" for release, edition in IMAGES))
        seeds = seed_pack.load(self.pack)
        self.assertEqual(set(seeds), {f"{release}-{edition}" for release, edition in IMAGES})
        self.assertEqual(seeds["1.5.4-cinnamon"].source, "local")  # only compared, never put in the place of ours
        for release, edition in IMAGES[:3]:
            seed = seeds[f"{release}-{edition}"]
            self.assertEqual((seed.iso_bytes, seed.fetched_bytes, seed.source), (
                self.sizes[seed.key], 1000 + fetch_released.VOLUME_BYTES + 1,
                f"{server.url}/v{release}/CaramOS-{release}-{edition}-amd64.iso"))
            self.assertIn("/etc/default/which", seed.files)

    def test_no_more_than_so_many_at_a_time(self) -> None:
        with site(self.site) as server:
            self.assertEqual(self.run_main(server.url, "--jobs", "2")[0], 0)
            self.assertEqual(self.most, 2)
        for jobs in ("0", "5"):
            with self.assertRaises(SystemExit):
                self.run_main("http://127.0.0.1:1", "--jobs", jobs)

    def test_what_is_fetched_is_not_fetched_again(self) -> None:
        # A row of licences.tsv that comes later needs the contents once more, and no server.
        with site(self.site) as server:
            self.assertEqual(self.run_main(server.url)[0], 0)
        self.extracted.clear()
        self.assertEqual(self.run_main(server.url, "--again")[0], 0)
        self.assertEqual(self.run_main(server.url)[0], 0)  # everything is in the pack: nothing to do
        self.assertEqual(self.extracted, [])

    def test_an_unfinished_folder_is_fetched_again(self) -> None:
        write(self.kept / "1.3.0-cinnamon.part", {"etc/default/which": "half a fi"})
        with site(self.site) as server:
            self.assertEqual(self.run_main(server.url, "--only", "1.3.0-cinnamon")[0], 0)
        self.assertEqual((self.kept / "1.3.0-cinnamon/tree/etc/default/which").read_text(), "1.3.0 cinnamon\n")
        self.assertFalse((self.kept / "1.3.0-cinnamon.part").exists())

    def test_one_list_of_paths_for_all(self) -> None:
        # Another branch is merged while the images are read: they still all give the same paths, and the run says so.
        with site(self.site) as server:
            self.assertEqual(self.run_main(server.url, "--only", "1.3.0-cinnamon")[0], 0)
            with mock.patch.object(fetch_released, "today", lambda: ["/etc/default/", "/etc/new"]):
                status, said = self.run_main(server.url)
        self.assertEqual(status, 0, said)
        self.assertIn("/etc/new", said)
        self.assertIn("/etc/caramos-release", seed_pack.load(self.pack)["1.4.0-xfce"].files)

    def test_a_broken_read_starts_again(self) -> None:
        real, broken = self.extract_remote, []

        def breaks(url: str, out: Path, paths: list[str]) -> int:
            if "1.4.0-xfce" in url and len(broken) < 2:
                write(out, {"etc/half": "x"})
                broken.append(url)
                raise iso_seed.SeedError("the connection broke")
            return real(url, out, paths)

        with site(self.site) as server, mock.patch.object(iso_seed, "extract_remote", breaks):
            status, said = self.run_main(server.url)
        self.assertEqual((status, len(broken)), (0, 2), said)
        self.assertNotIn("/etc/half", seed_pack.load(self.pack)["1.4.0-xfce"].files)

    def test_stopped_is_not_broken(self) -> None:
        # The containers are ended, and a read that ended with its container does not start again.
        ended, begun = threading.Event(), []

        def reads(url: str, out: Path, paths: list[str]) -> int:
            if "1.5.4" in url:
                return self.extract_remote(url, out, paths)
            begun.append(url)
            if len(begun) == 2:
                os.kill(os.getpid(), signal.SIGTERM)
            self.assertTrue(ended.wait(20))
            raise iso_seed.SeedError("the container was killed")

        started = time.monotonic()
        with site(self.site) as server, mock.patch.object(iso_seed, "extract_remote", reads), \
                mock.patch.object(fetch_released, "PAUSE", 30), \
                mock.patch.object(fetch_released, "_stop_containers", ended.set):
            with self.assertRaises(SystemExit) as stopped:
                self.run_main(server.url, "--jobs", "2")
            for thread in threading.enumerate():  # those of the reads: Python waits for them before it ends
                if thread.name.startswith("ThreadPoolExecutor"):
                    thread.join(15)
        self.assertEqual(stopped.exception.code, 128 + signal.SIGTERM)
        self.assertEqual(len(begun), 2)
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual(sorted(path.name for path in self.kept.iterdir() if path.suffix != ".part"),
                         ["1.5.4-cinnamon", "paths"])

    def test_one_that_never_comes_stops_no_other(self) -> None:
        self.file("1.4.0", "xfce").unlink()
        with site(self.site) as server:
            status, said = self.run_main(server.url)
        self.assertEqual(status, 1)
        self.assertRegex(said, r"(?m)^not fetched: 1\.4\.0-xfce: .*404")
        self.assertLessEqual({"1.3.0-cinnamon", "1.4.0-cinnamon"}, set(seed_pack.load(self.pack)))

    def test_not_the_released_image(self) -> None:
        # Refused before anything is read, and not tried again.
        for what, change in (
                ("size", lambda: self.readme(**{"1_3_0-cinnamon": 5})),
                ("volume", lambda: self.publish("1.3.0", "cinnamon", volume="CaramOS 1.4.0 Cinnamon"))):
            with self.subTest(what=what):
                self.readme()
                change()
                self.extracted.clear()
                with site(self.site) as server:
                    status, said = self.run_main(server.url, "--only", "1.3.0-cinnamon")
                self.assertEqual(status, 1)
                self.assertRegex(said, rf"(?m)^not fetched: 1\.3\.0-cinnamon: .*{what}")
                self.assertEqual(self.extracted, ["CaramOS-1.5.4-cinnamon-amd64.iso"] if what == "size" else [])
                self.assertNotIn("1.3.0-cinnamon", seed_pack.load(self.pack))

    def test_another_release_inside(self) -> None:
        self.publish("1.3.0", "cinnamon", says="1.3.1")
        self.readme()
        with site(self.site) as server:
            status, said = self.run_main(server.url, "--only", "1.3.0-cinnamon")
        self.assertEqual(status, 1)
        self.assertRegex(said, r"(?m)^not fetched: 1\.3\.0-cinnamon: /etc/caramos-release .*1\.3\.1")
        self.assertNotIn("1.3.0-cinnamon", seed_pack.load(self.pack))

    def test_names_of_the_volume(self) -> None:
        # repack.sh named it "CaramOS" up to 1.5.2 and "CaramOS <release> <Edition>" since.
        self.publish("1.4.0", "xfce", volume="CaramOS 1.4.0 Xfce")
        self.readme()
        with site(self.site) as server:
            self.assertEqual(self.run_main(server.url, "--only", "1.4.0-xfce")[0], 0)

    def test_a_control_that_differs_stops_everything(self) -> None:
        self.publish("1.5.4", "cinnamon")
        real = self.extract_remote

        def another(url: str, out: Path, paths: list[str]) -> int:
            size = real(url, out, paths)
            write(out, {"etc/default/which": "another content\n"})
            return size

        with site(self.site) as server, mock.patch.object(iso_seed, "extract_remote", another):
            status, said = self.run_main(server.url)
        self.assertEqual(status, 1)
        self.assertIn("/etc/default/which", said)
        self.assertEqual(self.extracted, ["CaramOS-1.5.4-cinnamon-amd64.iso"])
        self.assertEqual(set(seed_pack.load(self.pack)), {"1.5.4-cinnamon"})

    def test_the_list_asks_no_server(self) -> None:
        with mock.patch.object(iso_seed, "probe", side_effect=AssertionError("asked")):
            status, said = self.run_main("http://127.0.0.1:1/x", "--list")
        self.assertEqual(status, 0)
        self.assertIn(f"http://127.0.0.1:1/x/v1.4.0/CaramOS-1.4.0-xfce-amd64.iso\t{self.sizes['1.4.0-xfce']}\n", said)
        self.assertIn("3 images", said)

    def test_the_address_is_asked_for(self) -> None:
        # Nobody reads from SourceForge by leaving something out.
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            fetch_released.main(["--kept", str(self.kept)])

    def test_runs_isolated(self) -> None:
        result = subprocess.run(["python3", "-I", fetch_released.__file__, "--help"], capture_output=True, text=True,
                                cwd="/")
        self.assertEqual(result.returncode, 0, result.stderr)


class ContainerTests(ImageTestCase):
    @range_test
    def test_a_seed_in_parts_equals_the_one_from_the_file(self) -> None:
        # Through the real container, with answers that break off on the way.
        require_tools("docker")
        given = os.environ.get("CARAMOS_RANGE_ISOS")
        folder, paths = Path(given) if given else self.work / "site", ["/etc/default/", "/usr/lib/good/tool"]
        if given:
            paths = fetch_released.today()
        else:
            (folder / "v1.4.0").mkdir(parents=True)
            shutil.move(self.image(), folder / "v1.4.0/CaramOS-1.4.0-xfce-amd64.iso")
        for file in sorted(folder.glob("v*/*.iso")):
            release, edition = file.stem.split("-")[1:3]
            image = fetch_released.Image(release, edition, file.stat().st_size)
            with self.subTest(image=image.key), site(folder, cut=(4, 6)) as server:
                started = time.monotonic()
                kept = fetch_released.fetch(image, server.url, self.work / "kept", paths)
                took = time.monotonic() - started
                local = self.work / image.key
                iso_seed.extract(file, local, paths)
                about = {"release": release, "edition": edition, "iso_bytes": image.iso_bytes, "source": "x"}
                self.assertEqual(iso_seed.make_seed(kept.tree, paths, **about),
                                 iso_seed.make_seed(local, paths, **about))
                print(f"\n{image.key}: {kept.fetched_bytes} bytes in {server.requests} requests, {took:.0f} s, of "
                      f"{image.iso_bytes}")
                self.assertGreater(server.requests, 6)  # beyond those that broke off


if __name__ == "__main__":
    unittest.main()
