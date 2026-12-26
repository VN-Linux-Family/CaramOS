"""fetch_released: the seeds of the released ISOs that are only on a server (docs/caramos-1.7-packages/plan-phase-2b.md,
Task 9). Every server here is on 127.0.0.1; no test asks for an ISO anywhere else.

The images are the small ones of test_adoption_seed.py, and iso_seed.extract() stands for the container that reads
them; the last test starts the container and needs CARAMOS_RANGE_TEST=1. With CARAMOS_RANGE_ISOS=<folder> it reads the
real ISOs in there, laid out as on the server, v<V>/CaramOS-<V>-<E>-amd64.iso (README.md of tools/build/adoption)."""

from __future__ import annotations

import contextlib
import datetime
import email.utils
import errno
import fcntl
import io
import json
import os
import random
import re
import shutil
import signal
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest import mock

from adoption import fetch_released, http_range, iso_seed, seed_pack

from .support import require_tools
from .test_adoption_seed import DPKG, ImageTestCase, RangeHandler, RangeServer, range_test, snapshot, write

IMAGES = (("1.4.0", "cinnamon"), ("1.4.0", "xfce"), ("1.3.0", "cinnamon"), ("1.5.4", "cinnamon"))


BUSY = b"<html>This mirror is busy</html>"


class SiteServer(RangeServer):
    """A folder with v<V>/<ISO> below it, behind the same redirect. `cut`: the numbers of the requests whose answer
    breaks off in the middle. `wrong`: what is wrong with the answers to the requests `at`:

    - whole: status 200 and the whole file, as from a server without ranges; page: status 200 and a page; long page: the
      same with as many bytes as were asked for; error page: such a page with status 206 and no range;
    - range: another part of the file, and it says so; size: another size of the file in Content-Range;
    - longer, shorter: more or fewer bytes than were asked for, with a Content-Length to match;
    - hang: no byte more after the headers;
    - other: another file of the same size. `moved` gives that one at the second look-up of the address.

    `slow`: seconds before each answer. `marks`: whether the answers name an ETag and a date."""

    def __init__(self, folder: Path, cut: tuple[int, ...] = (), wrong: str = "", at: range = range(0), *,
                 moved: bool = False, slow: float = 0, marks: bool = True) -> None:
        super().__init__(folder)
        self.RequestHandlerClass, self.folder, self.cut, self.asked = SiteHandler, folder, cut, []
        self.wrong, self.at, self.moved, self.slow, self.marks, self.lookups = wrong, at, moved, slow, marks, 0
        self.ended = threading.Event()

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A client that went away is what some of these tests are about."""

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
            with self.server.lock:
                self.server.lookups += body
                moved = self.server.moved and self.server.lookups > 1
            self.send_response(302)
            self.send_header("Location", f"/mirror/{'other.iso' if moved else name}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        with self.server.lock:
            self.server.requests += body
            number = self.server.requests
            self.server.asked.append(name)
        time.sleep(self.server.slow)
        wrong = self.server.wrong if body and number in self.server.at else ""
        if wrong == "other":
            file = self.server.folder / "other.iso"
        info = file.stat()
        size = info.st_size
        first, _, last = self.headers.get("Range", "bytes=0-").removeprefix("bytes=").partition("-")
        start, end = int(first), min(int(last or size - 1), size - 1)
        length, status, says = end - start + 1, 206, f"bytes {start}-{end}/{size}"
        if wrong == "range":
            start = start - length if start >= length else start + length
            says = f"bytes {start}-{start + length - 1}/{size}"
        with file.open("rb") as content:
            content.seek(start)
            data = content.read(length)
        if wrong == "whole":
            status, says, data = 200, "", b""  # in pieces, below: a real one has 3 GB
        elif wrong in ("page", "long page"):
            status, says, data = 200, "", BUSY.ljust(length if wrong == "long page" else 0)
        elif wrong == "error page":
            says, data = "", BUSY.ljust(length)
        elif wrong == "size":
            says = says.replace(f"/{size}", f"/{size + 2048}")
        elif wrong == "longer":
            data += b"x" * 5000
        elif wrong == "shorter":
            data = data[: length // 2]
        self.send_response(status)
        self.send_header("Accept-Ranges", "bytes")
        if self.server.marks:
            self.send_header("ETag", f'"{info.st_ino:x}-{size:x}"')
            self.send_header("Last-Modified", self.date_time_string(info.st_mtime))
        if says:
            self.send_header("Content-Range", says)
        self.send_header("Content-Length", str(size if wrong == "whole" else len(data)))
        self.end_headers()
        if not body:
            return
        if wrong == "whole":
            with file.open("rb") as content:
                shutil.copyfileobj(content, self.wfile)
            return
        if wrong == "hang":
            self.server.ended.wait(120)
            self.close_connection = True
            return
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
            server.ended.set()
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
        write(self.tree, {"etc/default/good": "as shipped\n"})
        self.site, self.kept, self.pack = self.work / "site", self.work / "kept", self.work / "seeds.tar.xz"
        self.sizes, self.extracted, self.at_work, self.most = {}, [], 0, 0
        self.lock, self.status = threading.Lock(), (self.tree / DPKG / "status").read_text()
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
        patch = mock.patch.object(fetch_released, "_stop_containers")  # there are none here
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(fetch_released, "today", lambda: ["/etc/caramos-release", "/etc/default/"])
        patch.start()
        self.addCleanup(patch.stop)

    def file(self, release: str, edition: str) -> Path:
        return self.site / f"v{release}/CaramOS-{release}-{edition}-amd64.iso"

    def publish(self, release: str, edition: str, *, says: str | None = None, ota: str | None = None,
                volume: str = "CaramOS") -> None:
        """`says`: what /etc/caramos-release names, "" for an image without it; `ota`: the version of caramos-ota."""
        says, ota = release if says is None else says, f"{release}-0caramos1" if ota is None else ota
        write(self.tree, {"etc/default/which": f"{release} {edition}\n", f"{DPKG}/status": self.status + (
            f"\nPackage: caramos-ota\nStatus: install ok installed\nVersion: {ota}\n" if ota else "")})
        named = self.tree / "etc/caramos-release"
        named.unlink(missing_ok=True)
        if says:
            write(self.tree, {"etc/caramos-release": f'NAME="CaramOS"\nVERSION="{says}"\n'})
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
            for release in ("1.0.1", "1.3.0", "1.4.0")), encoding="utf-8")
        patch = mock.patch.object(fetch_released, "README", file)
        patch.start()
        self.addCleanup(patch.stop)

    def extract_remote(self, iso: http_range.File, out: Path, paths: list[str], seconds: float) -> int:
        folder, name = iso.address.split("/")[-2:]
        with self.lock:
            self.at_work += 1
            self.most = max(self.most, self.at_work)
            self.extracted.append(name)
        try:
            time.sleep(0.1)
            iso_seed.extract(self.site / folder / name, out, paths)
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
                self.sizes[seed.key], 1000 + fetch_released.VOLUME_BYTES,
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

        def breaks(iso: http_range.File, out: Path, paths: list[str], seconds: float) -> int:
            if "1.4.0-xfce" in iso.address and len(broken) < 2:
                write(out, {"etc/half": "x"})
                broken.append(iso)
                raise iso_seed.SeedError("the connection broke")
            return real(iso, out, paths, seconds)

        with site(self.site) as server, mock.patch.object(iso_seed, "extract_remote", breaks):
            status, said = self.run_main(server.url)
        self.assertEqual((status, len(broken)), (0, 2), said)
        self.assertNotIn("/etc/half", seed_pack.load(self.pack)["1.4.0-xfce"].files)

    def test_stopped_is_not_broken(self) -> None:
        # The containers are ended, and a read that ended with its container does not start again.
        ended, begun = threading.Event(), []

        def reads(iso: http_range.File, out: Path, paths: list[str], seconds: float) -> int:
            if "1.5.4" in iso.address:
                return self.extract_remote(iso, out, paths, seconds)
            begun.append(iso)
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
                         ["1.5.4-cinnamon", "lock", "paths"])

    def test_a_stop_during_the_control(self) -> None:
        # Its container ends too, and so does one that was only started when the others were ended.
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):  # the last one: the terminal was closed
            # Ours in the place of what the tests were started with: nohup's would hide a signal that nobody handles.
            self.addCleanup(signal.signal, number, signal.signal(number, lambda *_: None))
            with self.subTest(signal=number.name):
                shutil.rmtree(self.kept, ignore_errors=True)
                self.stop_during_the_control(number)

    def stop_during_the_control(self, number: signal.Signals) -> None:
        ended, calls = threading.Event(), []

        def end() -> None:
            calls.append(1)
            if len(calls) > 1:
                ended.set()

        def reads(iso: http_range.File, out: Path, paths: list[str], seconds: float) -> int:
            os.kill(os.getpid(), number)
            ended.wait(2)
            raise iso_seed.SeedError("the container was killed")

        with site(self.site) as server, mock.patch.object(iso_seed, "extract_remote", reads), \
                mock.patch.object(fetch_released, "PAUSE", 30), \
                mock.patch.object(fetch_released, "_stop_containers", end), self.assertRaises(SystemExit) as stopped:
            self.run_main(server.url)
        self.assertEqual(stopped.exception.code, 128 + number)
        self.assertTrue(ended.is_set())  # already when main() ends, not some time later

    def test_a_stop_while_a_full_disk_ends_the_run(self) -> None:
        # The containers are being ended already, and Ctrl+C does not break that off.
        ended, waits, calls = threading.Event(), threading.Event(), []

        def end() -> None:
            calls.append(1)
            if len(calls) == 1:
                os.kill(os.getpid(), signal.SIGINT)
                time.sleep(0.1)
            else:
                ended.set()

        def reads(iso: http_range.File, out: Path, paths: list[str], seconds: float) -> int:
            if "1.5.4" in iso.address:
                return self.extract_remote(iso, out, paths, seconds)
            if "1.4.0-xfce" in iso.address:  # the first one
                waits.wait(10)
                raise iso_seed.SeedError("Write failed: No space left on device")
            waits.set()
            ended.wait(5)
            raise iso_seed.SeedError("the container was killed")

        with site(self.site) as server, mock.patch.object(iso_seed, "extract_remote", reads), \
                mock.patch.object(fetch_released, "_stop_containers", end):
            status, said = self.run_main(server.url, "--jobs", "2")
        self.assertEqual(status, 2, said)
        self.assertIn("the disk is full", said)
        self.assertTrue(ended.is_set())

    def test_on_the_disk_before_it_has_its_name(self) -> None:
        # A computer that loses its power afterwards has the folder with everything in it.
        found = []

        def sync() -> None:
            found.append(sorted(path.name for path in self.kept.glob("1.*") if (path / "about.json").is_file()))

        with site(self.site) as server, mock.patch.object(fetch_released.os, "sync", sync):
            self.assertEqual(self.run_main(server.url, "--only", "1.3.0-cinnamon")[0], 0)
        self.assertEqual(found, [["1.5.4-cinnamon.part"], ["1.3.0-cinnamon.part", "1.5.4-cinnamon"]])

    def test_a_damaged_copy(self) -> None:
        # The right size, date and range, and another content: only dpkg's checksums in the image itself tell.
        write(self.tree, {"etc/default/good": "as shippee\n"})
        self.publish("1.3.0", "cinnamon")
        self.readme()
        with site(self.site) as server:
            status, said = self.run_main(server.url, "--only", "1.3.0-cinnamon")
            self.assertEqual(status, 1, said)
            self.assertRegex(said, r"(?m)^not fetched: 1\.3\.0-cinnamon: .*/etc/default/good")
            self.assertNotIn("/etc/default/which", said)  # no package has it
            self.assertNotIn("1.3.0-cinnamon", seed_pack.load(self.pack))
            # Somebody looked, and it was CaramOS: what was read is still there.
            self.extracted.clear()
            with mock.patch.object(fetch_released, "REWRITTEN", ("/etc/default",)):
                self.assertEqual(self.run_main(server.url, "--only", "1.3.0-cinnamon")[0], 0)
        self.assertEqual(self.extracted, [])

    def test_a_server_that_names_the_time_to_wait(self) -> None:
        class Busy(SiteHandler):
            def answer(self, body: bool) -> None:
                if self.server.lookups != 1 or self.server.busy:
                    return super().answer(body)
                self.server.busy = time.monotonic()
                self.send_response(503)
                self.send_header("Retry-After", "1")
                self.send_header("Content-Length", "0")
                self.end_headers()

        real, looked = http_range.find, []

        def find(url: str) -> http_range.File:
            looked.append(time.monotonic())
            return real(url)

        with site(self.site) as server, mock.patch.object(http_range, "find", find):
            server.RequestHandlerClass, server.busy = Busy, 0
            status, said = self.run_main(server.url, "--only", "1.3.0-cinnamon")
        self.assertEqual(status, 0, said)
        self.assertGreaterEqual(looked[1] - server.busy, 1)

    def test_one_run_at_a_time(self) -> None:
        # Two runs with one folder would delete and fill each other's half-read images.
        self.kept.mkdir()
        with site(self.site) as server:
            with (self.kept / "lock").open("w") as other:
                fcntl.flock(other, fcntl.LOCK_EX)
                status, said = self.run_main(server.url)
            self.assertEqual((status, server.lookups, self.extracted), (2, 0, []), said)
            self.assertIn("another run", said)
            self.assertEqual(self.run_main(server.url)[0], 0)  # the file alone holds nobody up

    def test_the_file_that_was_checked_is_the_one_that_is_read(self) -> None:
        read = []

        def reads(iso: http_range.File, out: Path, paths: list[str], seconds: float) -> int:
            read.append(iso)
            return self.extract_remote(iso, out, paths, seconds)

        with site(self.site) as server, mock.patch.object(iso_seed, "extract_remote", reads):
            self.assertEqual(self.run_main(server.url, "--only", "1.4.0-xfce")[0], 0)
        self.assertEqual(server.lookups, 2)  # one for the control, one for the image
        self.assertTrue(read[1].address.endswith("/mirror/v1.4.0/CaramOS-1.4.0-xfce-amd64.iso"), read[1])
        self.assertEqual(read[1].size, self.sizes["1.4.0-xfce"])

    def test_a_busy_page_for_the_volume_is_tried_again(self) -> None:
        for wrong in ("long page", "error page", "range", "size"):
            shutil.rmtree(self.kept, ignore_errors=True)
            # Requests 1 and 2 are the control's; 3 finds the size of the image, 4 asks for its volume.
            with self.subTest(wrong=wrong), site(self.site, wrong=wrong, at=range(4, 5)) as server:
                status, said = self.run_main(server.url, "--only", "1.3.0-cinnamon", "--again")
                self.assertEqual(status, 0, said)
                self.assertIn("1.3.0-cinnamon: ", said.partition("; again in")[0])

    def test_one_time_limit_for_an_image(self) -> None:
        # However often it starts again; and the reason says so.
        given = []

        def slow(iso: http_range.File, out: Path, paths: list[str], seconds: float) -> int:
            if "1.4.0-xfce" not in iso.address:
                return self.extract_remote(iso, out, paths, seconds)
            given.append(seconds)
            time.sleep(0.4)
            raise iso_seed.SeedError("nothing came")

        with site(self.site) as server, mock.patch.object(iso_seed, "extract_remote", slow), \
                mock.patch.object(fetch_released, "IMAGE_SECONDS", 1), mock.patch.object(fetch_released, "ATTEMPTS", 9):
            status, said = self.run_main(server.url, "--only", "1.4.0-xfce")
        self.assertEqual(status, 1, said)
        self.assertRegex(said, r"(?m)^not fetched: 1\.4\.0-xfce: not read within 1 s.*nothing came")
        self.assertIn(len(given), (2, 3))
        self.assertEqual(given, sorted(given, reverse=True))
        self.assertLessEqual(given[0], 1)

    def test_no_room_from_the_start(self) -> None:
        room = shutil.disk_usage(self.work)._replace(free=4 * fetch_released.ONE_IMAGE - 1)
        with site(self.site) as server, mock.patch.object(fetch_released.shutil, "disk_usage", return_value=room):
            status, said = self.run_main(server.url)  # three images and the control
            self.assertEqual((status, server.lookups), (2, 0), said)
            self.assertIn("free", said)
            self.assertEqual(self.run_main(server.url, "--only", "1.4.0-xfce")[0], 0)

    def test_a_full_disk_stops_the_run(self) -> None:
        in_the_container = iso_seed.SeedError("x: unsquashfs exited 1: Write failed: No space left on device")
        for error in (in_the_container, OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))):
            tried = []

            def full(iso: http_range.File, out: Path, paths: list[str], seconds: float) -> int:
                if "1.5.4" in iso.address:
                    return self.extract_remote(iso, out, paths, seconds)
                tried.append(iso)
                raise error

            with self.subTest(error=error), site(self.site) as server, \
                    mock.patch.object(iso_seed, "extract_remote", full):
                status, said = self.run_main(server.url, "--jobs", "1")
                self.assertEqual((status, len(tried)), (2, 1), said)
                self.assertIn("the disk is full", said)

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

    def test_the_release_by_its_caramos_ota(self) -> None:
        # 1.0.10 and 1.0.11 have one size and one volume name, and may have no /etc/caramos-release.
        for says, ota, problem in (
                ("", "1.3.1-0caramos1", r"caramos-ota .*1\.3\.1"),
                ("1.3.0", "1.3.1-0caramos1", r"caramos-ota .*1\.3\.1"),
                ("", "1.3.0.1-0caramos1", r"caramos-ota .*1\.3\.0\.1"), ("", "", "nothing in it names"),
                ("1.3.0", "", "caramos-ota"), ("", "1.3.0-0caramos2", None)):
            with self.subTest(says=says, ota=ota):
                shutil.rmtree(self.kept, ignore_errors=True)
                self.publish("1.3.0", "cinnamon", says=says, ota=ota)
                self.readme()
                with site(self.site) as server:
                    status, said = self.run_main(server.url, "--only", "1.3.0-cinnamon")
                if problem:
                    self.assertEqual(status, 1, said)
                    self.assertRegex(said, rf"(?m)^not fetched: 1\.3\.0-cinnamon: .*{problem}")
                    self.assertNotIn("1.3.0-cinnamon", seed_pack.load(self.pack))
                else:
                    self.assertEqual(status, 0, said)
                    self.assertRegex(said, "(?m)^1.3.0-cinnamon: no /etc/caramos-release in it; .*1.3.0-0caramos2")

    def test_the_first_release_names_itself_nowhere(self) -> None:
        # 1.0.1 is older than caramos-ota. It is taken by its size, which no other has, and the run says so.
        self.publish("1.0.1", "cinnamon", says="", ota="")
        self.readme()
        with site(self.site) as server:
            status, said = self.run_main(server.url, "--only", "1.0.1-cinnamon")
        self.assertEqual(status, 0, said)
        self.assertRegex(said, r"(?m)^1\.0\.1-cinnamon: nothing in it names its release")

    def test_names_of_the_volume(self) -> None:
        # repack.sh named it "CaramOS" up to 1.5.2 and "CaramOS <release> <Edition>" since.
        self.publish("1.4.0", "xfce", volume="CaramOS 1.4.0 Xfce")
        self.readme()
        with site(self.site) as server:
            self.assertEqual(self.run_main(server.url, "--only", "1.4.0-xfce")[0], 0)

    def test_a_control_that_differs_stops_everything(self) -> None:
        self.publish("1.5.4", "cinnamon")
        real = self.extract_remote

        def another(iso: http_range.File, out: Path, paths: list[str], seconds: float) -> int:
            size = real(iso, out, paths, seconds)
            write(out, {"etc/default/which": "another content\n"})
            return size

        with site(self.site) as server, mock.patch.object(iso_seed, "extract_remote", another):
            status, said = self.run_main(server.url)
        self.assertEqual(status, 1)
        self.assertIn("/etc/default/which", said)
        self.assertEqual(self.extracted, ["CaramOS-1.5.4-cinnamon-amd64.iso"])
        self.assertEqual(set(seed_pack.load(self.pack)), {"1.5.4-cinnamon"})

    def test_the_list_asks_no_server(self) -> None:
        with mock.patch.object(http_range, "find", side_effect=AssertionError("asked")):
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


class HttpRangeTests(unittest.TestCase):
    """http_range alone: the one look-up, what an answer has to be, and what the container reads through."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="http-range-test-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.data = random.Random(1).randbytes(300_000)
        write(self.folder, {"a.iso": self.data, "other.iso": self.data[::-1]})

    def test_find(self) -> None:
        with site(self.folder) as server:
            found = http_range.find(f"{server.url}/a.iso")
        self.assertEqual((found.address, found.size), (server.url.replace("project", "mirror") + "/a.iso", 300_000))
        self.assertRegex(found.etag, '^".*"$')
        self.assertRegex(found.modified, "GMT$")

    def test_a_file_that_cannot_be_told_from_another(self) -> None:
        # Without an ETag and a date nobody would see that the next answer is from another file.
        with site(self.folder, marks=False) as server, self.assertRaisesRegex(iso_seed.SeedError, "ETag"):
            http_range.find(f"{server.url}/a.iso")

    def test_every_wrong_answer_is_refused(self) -> None:
        for wrong in ("whole", "page", "long page", "error page", "range", "longer", "shorter", "size", "other"):
            with self.subTest(wrong=wrong), site(self.folder, wrong=wrong, at=range(2, 3)) as server:
                file = http_range.find(f"{server.url}/a.iso")
                kind = http_range.Changed if wrong in ("size", "other") else http_range.BadAnswer
                with self.assertRaises(iso_seed.SeedError) as refused:
                    http_range.read(file, 100_000, 199_999)
                self.assertIs(type(refused.exception), kind, refused.exception)
                self.assertEqual(http_range.read(file, 100_000, 199_999), self.data[100_000:200_000])

    def test_an_answer_that_hangs_or_breaks_off(self) -> None:
        for options in ({"wrong": "hang", "at": range(2, 3)}, {"cut": (2,)}):
            with self.subTest(**options), site(self.folder, **options) as server, \
                    mock.patch.object(http_range, "ANSWER_SECONDS", 0.5):
                file = http_range.find(f"{server.url}/a.iso")
                started = time.monotonic()
                with self.assertRaises(http_range.BadAnswer):
                    http_range.read(file, 0, 9999)
                self.assertLess(time.monotonic() - started, 5)

    def test_an_answer_that_trickles(self) -> None:
        # Each byte comes in time, and the whole never would: the limit is for the answer, not for a wait. http.client
        # lets go of the socket at once when the server will close the connection.
        class Trickles(SiteHandler):
            def answer(self, body: bool) -> None:
                self.wfile.write(b"HTTP/1.1 206 x\r\nContent-Range: bytes 0-9999/300000\r\nETag: x\r\n"
                                 b"Content-Length: 10000\r\n" + self.server.more + b"\r\n")
                for _ in range(80):
                    if self.server.ended.wait(0.1):
                        break
                    self.wfile.write(b"x")
                self.close_connection = True

        for more in (b"", b"Connection: close\r\n"):
            with self.subTest(more=more), site(self.folder) as server, \
                    mock.patch.object(http_range, "ANSWER_SECONDS", 1):
                server.RequestHandlerClass, server.more = Trickles, more
                started = time.monotonic()
                with self.assertRaisesRegex(http_range.BadAnswer, "1 s"):
                    http_range.read(http_range.File(f"{server.url}/a.iso", 300_000, "x", ""), 0, 9999)
                self.assertLess(time.monotonic() - started, 7)

    def answered(self, *headers: str, body: bytes = b"right", status: int = 206) -> bytes:
        """read() of the bytes 5 to 9, with this answer in the place of the file's."""
        class Raw(SiteHandler):
            def answer(self, **_: bool) -> None:
                self.wfile.write("\r\n".join([f"HTTP/1.1 {status} x", "ETag: x", *headers, "", ""]).encode() + body)
                self.close_connection = True

        with site(self.folder) as server:
            server.RequestHandlerClass = Raw
            return http_range.read(http_range.File(f"{server.url}/a.iso", 300_000, "x", ""), 5, 9)

    def test_headers_that_contradict_each_other(self) -> None:
        says, length = "Content-Range: bytes 5-9/300000", "Content-Length: 5"
        chunks = b"5\r\nright\r\n0\r\n\r\n"
        self.assertEqual(self.answered(says, length), b"right")
        self.assertEqual(self.answered(says, length, "Content-Encoding: identity"), b"right")
        self.assertEqual(self.answered(says, "Transfer-Encoding: Chunked", body=chunks), b"right")
        for headers in (
                (says, "Content-Range: bytes 15-19/300000", length), ("Content-Range: bytes 15-19/300000", says, length),
                (says, length, "Content-Encoding: gzip"),
                (says, length, "Content-Encoding: identity", "Content-Encoding: gzip"),
                (says, "Transfer-Encoding: gzip, chunked"), (says, length, "Transfer-Encoding: gzip"),
                (says, "Transfer-Encoding: chunked", "Transfer-Encoding: gzip")):
            with self.subTest(headers=headers), self.assertRaises(http_range.BadAnswer):
                self.answered(*headers, body=chunks if headers[1].endswith(": chunked") else b"wrong")

    def test_how_long_a_server_asks_to_wait(self) -> None:
        soon = email.utils.format_datetime(email.utils.localtime() + datetime.timedelta(seconds=60))
        for says, least, most in (("7", 7, 7), (soon, 50, 60), ("999999", *[http_range.MOST_WAIT] * 2),
                                  ("Wed, 21 Oct 2015 07:28:00 GMT", 0, 0), ("later", 0, 0), ("-5", 0, 0), ("", 0, 0)):
            for status in (429, 503):
                with self.subTest(says=says, status=status), self.assertRaises(http_range.BadAnswer) as busy:
                    self.answered(f"Retry-After: {says}", "Content-Length: 0", body=b"", status=status)
                self.assertGreaterEqual(busy.exception.wait, least)
                self.assertLessEqual(busy.exception.wait, most)

    def test_no_question_before_that_time(self) -> None:
        # Not even the one at once that a closed connection gets.
        class Busy(SiteHandler):
            def answer(self, body: bool) -> None:
                self.server.times.append(time.monotonic())
                if len(self.server.times) != 4:  # after the look-up with its redirect, and one good answer
                    return super().answer(body)
                self.send_response(503)
                self.send_header("Retry-After", "1")
                self.send_header("Content-Length", "0")
                self.end_headers()

        with site(self.folder) as server, mock.patch.object(http_range, "PAUSE", 0.01):
            server.RequestHandlerClass, server.times = Busy, []
            file = http_range.find(f"{server.url}/a.iso")
            with http_range.Server(file, self.folder) as checking, \
                    contextlib.closing(http_range._connect(file.address)) as connection:  # noqa: SLF001
                for first in (0, 10):
                    self.assertEqual(checking.part(first, first + 9, connection), self.data[first:first + 10])
        self.assertEqual(len(server.times), 5)
        self.assertGreaterEqual(server.times[4] - server.times[3], 1)

    def test_nbdkit_waits_longer(self) -> None:
        # Otherwise it gives up first, and nobody learns the reason.
        script = Path(http_range.__file__).with_name("range") / "extract.sh"
        limit = int(re.search(r" timeout=(\d+)", script.read_text(encoding="utf-8"))[1])
        self.assertGreater(limit, http_range.READ_SECONDS + http_range.MOST_WAIT + 2 * http_range.ANSWER_SECONDS)

    def test_what_the_container_reads_through(self) -> None:
        # curl, or nbdkit with it, on the socket: a wrong answer is asked again, and only the right bytes come out.
        for wrong in ("whole", "page", "long page", "error page", "range", "longer", "shorter"):
            with self.subTest(wrong=wrong), site(self.folder, wrong=wrong, at=range(3, 5)) as server, \
                    mock.patch.object(http_range, "PAUSE", 0.01), self.checked(server) as (get, folder):
                parts = [get(first, first + 65535) for first in range(0, 300_000, 65536)]
                self.assertEqual(b"".join(data for _, data in parts), self.data)
                self.assertEqual({status for status, _ in parts}, {206})
                self.assertEqual(sum(map(int, (folder / "reads").read_text().split())), 300_000)

    def test_another_file_ends_the_reading_at_once(self) -> None:
        for wrong in ("other", "size"):
            with self.subTest(wrong=wrong), site(self.folder, wrong=wrong, at=range(3, 4)) as server, \
                    self.checked(server) as (get, folder):
                self.assertEqual(get(0, 9)[0], 206)
                self.assertEqual([get(0, 9)[0], get(0, 9)[0]], [502, 502])
                self.assertEqual(server.requests, 3)  # one of the two refusals needed no further question
                self.assertIn("another file", (folder / "reason").read_text())

    def test_a_server_that_stays_busy(self) -> None:
        with site(self.folder, wrong="page", at=range(2, 10**6)) as server, \
                mock.patch.multiple(http_range, PAUSE=0.05, READ_SECONDS=0.5), self.checked(server) as (get, folder):
            self.assertEqual(get(0, 9)[0], 502)
            self.assertGreater(server.requests, 4)
            self.assertIn("200", (folder / "reason").read_text())

    @contextlib.contextmanager
    def checked(self, server: SiteServer) -> Iterator[Any]:
        """A reader of the file through http_range's own server, and the folder with that server's notes."""
        folder = Path(tempfile.mkdtemp(dir=self.folder))
        with http_range.Server(http_range.find(f"{server.url}/a.iso"), folder) as checking:
            thread = threading.Thread(target=checking.serve_forever, kwargs={"poll_interval": 0.02})
            thread.start()

            def get(first: int, last: int) -> tuple[int, bytes]:
                result = subprocess.run(["curl", "--silent", "--unix-socket", str(folder / "socket"), "--range",
                                         f"{first}-{last}", "--write-out", "%{stderr}%{http_code}", "http://iso/"],
                                        capture_output=True, timeout=60)
                return int(result.stderr), result.stdout

            try:
                yield get, folder
            finally:
                checking.shutdown()
                thread.join()

    def test_https_is_never_left_for_http(self) -> None:
        require_tools("openssl")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=x",
                        "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", str(self.folder / "key"),
                        "-out", str(self.folder / "cert")], check=True, capture_output=True)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.folder / "cert", self.folder / "key")

        class Leads(SiteHandler):
            def answer(self, body: bool) -> None:
                self.send_response(302)
                self.send_header("Location", self.server.leads)
                self.send_header("Content-Length", "0")
                self.end_headers()

        with mock.patch.dict(os.environ, {"SSL_CERT_FILE": str(self.folder / "cert")}), \
                site(self.folder) as plain, site(self.folder) as safe, site(self.folder) as first:
            for server in (safe, first):
                server.socket = context.wrap_socket(server.socket, server_side=True)
            first.RequestHandlerClass = Leads
            start = f"https://127.0.0.1:{first.server_address[1]}/"
            first.leads = f"https://127.0.0.1:{safe.server_address[1]}/mirror/a.iso"
            self.assertEqual(http_range.find(start).address, first.leads)
            first.leads = f"{plain.url}/a.iso"
            with self.assertRaisesRegex(iso_seed.SeedError, "https"):
                http_range.find(start)
            self.assertEqual(plain.lookups, 0)

    def test_redirects_have_an_end(self) -> None:
        class Circle(SiteHandler):
            def answer(self, body: bool) -> None:
                self.send_response(302)
                self.send_header("Location", "/again")
                self.send_header("Content-Length", "0")
                self.end_headers()

        with site(self.folder) as server:
            server.RequestHandlerClass = Circle
            with self.assertRaisesRegex(iso_seed.SeedError, "redirect"):
                http_range.find(server.url)


# The command in a process of its own, without the README's table, the lists of this checkout and the long waits.
RUN = """
import json, sys
sys.path[:0] = [sys.argv[1]]
from pathlib import Path
from adoption import fetch_released as f, seed_pack
given = json.loads(sys.argv[2])
f.README, seed_pack.LICENCES, f.PAUSE = Path(given["readme"]), Path(given["licences"]), 1
f.today = lambda: given["paths"]
sys.exit(f.main(given["arguments"]))
"""


class ContainerTests(ImageTestCase):
    """Through the real container. A file of random bytes lies in the squashfs as it is, without a checksum: nothing but
    fetch_released sees that a wrong answer came for it."""

    PATHS = ["/etc/default/", "/usr/lib/good/tool"]

    def published(self, release: str = "1.4.0", edition: str = "xfce") -> tuple[fetch_released.Image, Path, Path]:
        """An image on the site, another one of the same size beside it, and what is in the first."""
        folder, chance = self.work / "site", random.Random(1)
        write(self.tree, {"etc/default/good": "as shipped\n", "usr/lib/good/tool": "tool as shipped"})
        ota = f"\nPackage: caramos-ota\nStatus: install ok installed\nVersion: {release}-0caramos1\n"
        status = (self.tree / DPKG / "status").read_text()
        iso = folder / f"v{release}/CaramOS-{release}-{edition}-amd64.iso"
        iso.parent.mkdir(parents=True)
        for name in ("other.iso", "image.iso"):
            write(self.tree, {"etc/default/large": chance.randbytes(6_000_000), f"{DPKG}/status": status + ota})
            shutil.move(self.image(name), folder / name)
        shutil.move(folder / "image.iso", iso)
        self.assertEqual(iso.stat().st_size, (folder / "other.iso").stat().st_size)
        iso_seed.extract(iso, self.out, self.PATHS)
        return fetch_released.Image(release, edition, iso.stat().st_size), folder, iso

    def command(self, server: SiteServer, *arguments: str) -> subprocess.Popen[str]:
        """The command in a process of its own, with a pack that has the 1.5.4 of the site from its file."""
        pack, readme, sizes = self.work / "seeds.tar.xz", self.work / "README.md", {}
        for file in server.folder.glob("v*/*.iso"):
            sizes[file.stem.split("-")[1], file.stem.split("-")[2]] = file.stat().st_size
        if not pack.exists():
            seed_pack.add(pack, iso_seed.make_seed(self.out, self.PATHS, release="1.5.4", edition="cinnamon",
                                                   iso_bytes=sizes["1.5.4", "cinnamon"], source="local"), self.out)
        readme.write_text(f"| 1.4.0 | — | {sizes.get(('1.4.0', 'xfce'), 1)} |\n", encoding="utf-8")
        given = {"readme": str(readme), "licences": str(self.work / "licences.tsv"), "paths": self.PATHS,
                 "arguments": ["--base-url", server.url, "--kept", str(self.work / "kept"), "--pack", str(pack),
                               *arguments]}
        process = subprocess.Popen(
            [sys.executable, "-IBc", RUN, str(Path(fetch_released.__file__).parents[1]), json.dumps(given)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.terminate)
        return process

    def containers(self, process: subprocess.Popen[str]) -> list[str]:
        return subprocess.run(["docker", "ps", "--quiet", "--filter", f"label={iso_seed.RANGE_IMAGE}={process.pid}"],
                              capture_output=True, text=True, check=True).stdout.split()

    @range_test
    def test_wrong_answers_never_become_the_seed(self) -> None:
        require_tools("docker")
        image, folder, _ = self.published()
        cases = {wrong: {"wrong": wrong, "at": range(9, 12)} for wrong in (
            "whole", "page", "long page", "error page", "range", "longer", "shorter")}
        cases |= {"another file on the way": {"wrong": "other", "at": range(9, 10**6)},
                  "another file from the second look-up on": {"moved": True}}
        for name, options in cases.items():
            with self.subTest(case=name), site(folder, **options) as server, \
                    mock.patch.object(fetch_released, "ATTEMPTS", 1):
                kept = self.work / "kept" / name.replace(" ", "-")
                if name == "another file on the way":
                    with self.assertRaisesRegex(iso_seed.SeedError, "another file"):
                        fetch_released.fetch(image, server.url, kept, self.PATHS)
                    self.assertFalse((kept / image.key).exists())
                    continue
                with contextlib.redirect_stdout(io.StringIO()):
                    got = fetch_released.fetch(image, server.url, kept, self.PATHS)
                self.assertEqual(snapshot(got.tree), snapshot(self.out))

    @range_test
    def test_an_answer_that_never_ends(self) -> None:
        require_tools("docker")
        image, folder, _ = self.published()
        with site(folder, wrong="hang", at=range(9, 10**6)) as server, \
                mock.patch.object(fetch_released, "IMAGE_SECONDS", 8):
            started = time.monotonic()
            with self.assertRaisesRegex(iso_seed.SeedError, "not read within 8 s"):
                fetch_released.fetch(image, server.url, self.work / "kept", self.PATHS)
            self.assertLess(time.monotonic() - started, 40)

    @range_test
    def test_two_runs_at_the_same_time(self) -> None:
        require_tools("docker")
        _, folder, iso = self.published()
        shutil.copytree(folder / "v1.4.0", folder / "v1.5.4")
        (folder / "v1.5.4" / iso.name).rename(folder / "v1.5.4/CaramOS-1.5.4-cinnamon-amd64.iso")
        write(self.work / "kept", {"1.5.4-cinnamon/about.json": '{"source": "x", "fetched_bytes": 1}'})
        shutil.copytree(self.out, self.work / "kept/1.5.4-cinnamon/tree", symlinks=True)
        with site(folder, slow=0.2) as server:
            first = self.command(server)
            while not self.containers(first) and first.poll() is None:
                time.sleep(0.1)
            time.sleep(1)
            second = self.command(server)
            said = second.communicate(timeout=120)[0]
            self.assertEqual(second.returncode, 2, said)
            self.assertIn("another run", said)
            said = first.communicate(timeout=120)[0]
            self.assertEqual(first.returncode, 0, said)
        self.assertEqual(snapshot(self.work / "kept/1.4.0-xfce/tree"), snapshot(self.out))

    @range_test
    def test_a_stop_leaves_no_container(self) -> None:
        require_tools("docker")
        _, folder, _ = self.published("1.5.4", "cinnamon")
        with site(folder, slow=0.5) as server:
            process = self.command(server)
            while not self.containers(process) and process.poll() is None:
                time.sleep(0.1)
            time.sleep(1)
            process.send_signal(signal.SIGTERM)
            said = process.communicate(timeout=60)[0]
            self.assertEqual(self.containers(process), [])
            self.assertEqual(process.returncode, 128 + signal.SIGTERM, said)
            asked = server.requests
            time.sleep(2)
            self.assertEqual(server.requests, asked)

    @range_test
    def test_a_seed_in_parts_equals_the_one_from_the_file(self) -> None:
        # Through the real container, with answers that break off on the way.
        require_tools("docker")
        given = os.environ.get("CARAMOS_RANGE_ISOS")
        folder, paths = (Path(given), fetch_released.today()) if given else (self.published()[1], self.PATHS)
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
