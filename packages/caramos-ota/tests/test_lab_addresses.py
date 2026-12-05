"""Phòng máy: a teacher's Veyon follows its students' computers when the router gives them other addresses
(caramos_lab/addresses.py, run by the lab's check every two minutes on a teacher's computer)."""

from __future__ import annotations

import errno
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "usr/share/caramos-ota/lab"
sys.path.insert(0, str(LAB))

from caramos_lab import STUDENT, TEACHER, VEYON, addresses, watchdog  # noqa: E402

ROOM = {"Type": 2, "Uid": "{room}", "Name": "Phòng máy 1"}
ARP_HEADER = "IP address       HW type     Flags       HW address            Mask     Device\n"


def computer(name: str, host: str, mac: str, uid: str) -> dict:
    return {"Type": 3, "Uid": "{" + uid + "}", "ParentUid": "{room}", "Name": name, "HostAddress": host,
            "MacAddress": mac}


def arp(*pairs: tuple[str, str]) -> str:
    return ARP_HEADER + "".join(f"{ip:<17}0x1         0x2         {mac}     *        wlp2s0\n" for ip, mac in pairs)


class FakeVeyonCli:
    """veyon-cli's builtin directory: config get prints it, networkobjects remove/add change it."""

    def __init__(self, objects: list[dict], fail_add: bool = False) -> None:
        self.objects = objects
        self.fail_add = fail_add
        self.calls: list[list[str]] = []

    def __call__(self, command: list[str]) -> subprocess.CompletedProcess:
        self.calls.append(list(command))
        if command[:3] == ["veyon-cli", "config", "get"]:
            return subprocess.CompletedProcess(command, 0, json.dumps(self.objects), "")
        if command[:3] == ["veyon-cli", "networkobjects", "remove"]:
            self.objects = [item for item in self.objects if item["Uid"].strip("{}") != command[3]]
            return subprocess.CompletedProcess(command, 0, "", "")
        if command[:4] == ["veyon-cli", "networkobjects", "add", "computer"]:
            if self.fail_add and command[5].startswith(addresses.PREFIX):
                return subprocess.CompletedProcess(command, 1, "[ERROR]", "")
            name, host, mac, room = command[4:8]
            self.objects.append(computer(name, host, mac, f"new-{len(self.objects)}"))
            return subprocess.CompletedProcess(command, 0, "", "")
        return subprocess.CompletedProcess(command, 0, "", "")


class AddressTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.hosts = self.root / "hosts"
        self.hosts.write_text("127.0.0.1\tlocalhost\n127.0.1.1\tmaygv\n\n# IPv6\n::1\tip6-localhost\n", encoding="utf-8")
        self.arp = self.root / "arp"

    def refresh(self, cli: FakeVeyonCli) -> list[str]:
        return addresses.refresh(cli, hosts=self.hosts, arp=self.arp, sweep=lambda: None)

    def block(self) -> dict[str, str]:
        return addresses.hosts_block(self.hosts.read_text(encoding="utf-8"))

    def test_a_name_from_the_network_card(self) -> None:
        self.assertEqual("caramos-lab-525400aabbcc", addresses.alias("52:54:00:AA:BB:CC"))
        self.assertTrue(addresses.valid_mac("52:54:00:aa:bb:cc"))
        self.assertFalse(addresses.valid_mac("00:00:00:00:00:00"))

    def test_the_neighbour_table(self) -> None:
        self.arp.write_text(ARP_HEADER
                            + "192.168.1.81     0x1         0x2         52:54:00:00:00:81     *        enp3s0\n"
                            + "192.168.1.99     0x1         0x0         00:00:00:00:00:00     *        enp3s0\n",
                            encoding="ascii")
        self.assertEqual({"52:54:00:00:00:81": "192.168.1.81"}, addresses.read_neighbours(self.arp))
        self.assertEqual({}, addresses.read_neighbours(self.root / "missing"))

    def test_the_marked_lines_of_the_hosts_file(self) -> None:
        text = self.hosts.read_text(encoding="utf-8")
        with_two = addresses.with_block(text, {"caramos-lab-b": "192.168.1.2", "caramos-lab-a": "192.168.1.1"})
        self.assertTrue(with_two.startswith(text.rstrip("\n")), "the file's own lines stay, in their order")
        self.assertIn(f"\n\n{addresses.MARK_BEGIN}\n192.168.1.1\tcaramos-lab-a\n192.168.1.2\tcaramos-lab-b\n"
                      f"{addresses.MARK_END}\n", with_two)
        self.assertEqual({"caramos-lab-a": "192.168.1.1", "caramos-lab-b": "192.168.1.2"},
                         addresses.hosts_block(with_two))
        self.assertEqual(with_two, addresses.with_block(with_two, addresses.hosts_block(with_two)))
        self.assertEqual(text.rstrip("\n") + "\n", addresses.with_block(with_two, {}))

    def test_an_entry_by_address_gets_its_name_and_follows_its_card(self) -> None:
        # As in a school lab on 2/12/2026: one entry still had the address that another computer has now.
        cli = FakeVeyonCli([ROOM, computer("hs-24", "192.168.1.81", "52:54:00:00:02:24", "a"),
                            computer("hs-16", "192.168.1.95", "52:54:00:00:02:16", "b"),
                            computer("maygv", "maygv", "52:54:00:00:00:01", "t")])
        self.arp.write_text(arp(("192.168.1.81", "52:54:00:00:02:16"), ("192.168.1.102", "52:54:00:00:02:24")),
                            encoding="ascii")
        messages = self.refresh(cli)
        hosts = {item["Name"]: item["HostAddress"] for item in cli.objects if item["Type"] == 3}
        self.assertEqual({"hs-24": "caramos-lab-525400000224", "hs-16": "caramos-lab-525400000216",
                          "maygv": "maygv"}, hosts, "the teacher's own computer stays by its name")
        self.assertEqual({"caramos-lab-525400000224": "192.168.1.102", "caramos-lab-525400000216": "192.168.1.81"},
                         self.block())
        self.assertTrue(all(item["MacAddress"] for item in cli.objects if item["Type"] == 3), "Power on needs it")
        self.assertIn("hs-24 goes by caramos-lab-525400000224 now (was 192.168.1.81)", messages)
        # The names are in /etc/hosts before Veyon uses them.
        self.assertLess(0, len(self.block()))

    def test_a_named_entry_follows_its_card_and_says_so(self) -> None:
        name = "caramos-lab-525400000224"
        self.hosts.write_text(addresses.with_block(self.hosts.read_text(encoding="utf-8"), {name: "192.168.1.81"}),
                              encoding="utf-8")
        cli = FakeVeyonCli([ROOM, computer("hs-24", name, "52:54:00:00:02:24", "a")])
        self.arp.write_text(arp(("192.168.1.102", "52:54:00:00:02:24")), encoding="ascii")
        self.assertEqual(["hs-24 is now at 192.168.1.102 (was 192.168.1.81)"], self.refresh(cli))
        self.assertEqual({name: "192.168.1.102"}, self.block())
        self.assertEqual(1, len([call for call in cli.calls if call[0] == "veyon-cli"]), "only read Veyon's rooms")

    def test_a_card_that_did_not_answer_keeps_its_last_address(self) -> None:
        name = "caramos-lab-525400000224"
        self.hosts.write_text(addresses.with_block("127.0.0.1\tlocalhost\n", {name: "192.168.1.81"}), encoding="utf-8")
        cli = FakeVeyonCli([ROOM, computer("hs-24", name, "52:54:00:00:02:24", "a")])
        self.arp.write_text(ARP_HEADER, encoding="ascii")
        before = self.hosts.read_text(encoding="utf-8")
        self.assertEqual([], self.refresh(cli))
        self.assertEqual(before, self.hosts.read_text(encoding="utf-8"))

    def test_a_computer_that_left_the_room_leaves_the_hosts_file(self) -> None:
        self.hosts.write_text(addresses.with_block("127.0.0.1\tlocalhost\n", {"caramos-lab-525400000999": "192.168.1.9",
                                                                             "caramos-lab-525400000224": "192.168.1.81"}),
                              encoding="utf-8")
        cli = FakeVeyonCli([ROOM, computer("hs-24", "caramos-lab-525400000224", "52:54:00:00:02:24", "a")])
        self.arp.write_text(ARP_HEADER, encoding="ascii")
        self.refresh(cli)
        self.assertEqual({"caramos-lab-525400000224": "192.168.1.81"}, self.block())

    def test_entries_phong_may_did_not_make_are_left_alone(self) -> None:
        cli = FakeVeyonCli([ROOM, computer("no-mac", "192.168.1.30", "", "a"),
                            computer("by-name", "pc-lab.local", "52:54:00:00:00:30", "b")])
        self.arp.write_text(arp(("192.168.1.31", "52:54:00:00:00:30")), encoding="ascii")
        self.assertEqual([], self.refresh(cli))
        self.assertEqual({"no-mac": "192.168.1.30", "by-name": "pc-lab.local"},
                         {item["Name"]: item["HostAddress"] for item in cli.objects if item["Type"] == 3})

    def test_a_failed_rename_puts_the_computer_back(self) -> None:
        cli = FakeVeyonCli([ROOM, computer("hs-24", "192.168.1.81", "52:54:00:00:02:24", "a")], fail_add=True)
        self.arp.write_text(ARP_HEADER, encoding="ascii")
        self.refresh(cli)
        self.assertEqual([("hs-24", "192.168.1.81", "52:54:00:00:02:24")],
                         [(item["Name"], item["HostAddress"], item["MacAddress"]) for item in cli.objects
                          if item["Type"] == 3])

    def test_no_room_no_look(self) -> None:
        swept = []
        cli = FakeVeyonCli([])
        self.assertEqual([], addresses.refresh(cli, hosts=self.hosts, arp=self.arp, sweep=lambda: swept.append(1)))
        self.assertEqual([], swept)

    def test_the_sweep_asks_each_neighbour_of_a_small_network(self) -> None:
        listing = json.dumps([{"addr_info": [{"local": "192.168.1.2", "prefixlen": 24, "scope": "global"},
                                             {"local": "127.0.0.1", "prefixlen": 8, "scope": "host"}]},
                              {"addr_info": [{"local": "10.0.0.2", "prefixlen": 8, "scope": "global"}]}])
        found = addresses.neighbour_addresses(lambda command: subprocess.CompletedProcess(command, 0, listing, ""))
        self.assertEqual(253, len(found))
        self.assertNotIn("192.168.1.2", found)
        self.assertEqual(("192.168.1.1", "192.168.1.254"), (found[0], found[-1]))

    def test_once_every_two_minutes(self) -> None:
        stamp = self.root / "run/stamp"
        self.assertTrue(addresses.due(stamp, now=1000.0))
        self.assertFalse(addresses.due(stamp, now=1000.0 + addresses.REFRESH - 1))
        self.assertTrue(addresses.due(stamp, now=1000.0 + addresses.REFRESH))

    def test_leaving_takes_the_names_away(self) -> None:
        self.hosts.write_text(addresses.with_block("127.0.0.1\tlocalhost\n", {"caramos-lab-a": "192.168.1.9"}),
                              encoding="utf-8")
        addresses.forget(self.hosts)
        self.assertEqual("127.0.0.1\tlocalhost\n", self.hosts.read_text(encoding="utf-8"))

    def test_never_through_a_symbolic_link(self) -> None:
        target = self.root / "elsewhere"
        target.write_text("x\n", encoding="utf-8")
        link = self.root / "linked-hosts"
        link.symlink_to(target)
        with self.assertRaises(OSError):
            addresses.write_hosts({"caramos-lab-a": "192.168.1.9"}, link)
        self.assertEqual("x\n", target.read_text(encoding="utf-8"))

    def test_a_hosts_file_mounted_over_is_written_in_place(self) -> None:
        # Docker, LXC and systemd-nspawn mount the container's /etc/hosts over it: rename() says EBUSY.
        busy = OSError(errno.EBUSY, "Device or resource busy")
        with mock.patch.object(addresses.os, "replace", side_effect=busy):
            self.assertTrue(addresses.write_hosts({"caramos-lab-a": "192.168.1.9"}, self.hosts))
        self.assertEqual({"caramos-lab-a": "192.168.1.9"}, self.block())
        self.assertEqual(["hosts"], sorted(item.name for item in self.root.iterdir() if item.name != "arp"),
                         "no temporary file is left next to it")

    def test_other_errors_still_stop_the_write(self) -> None:
        before = self.hosts.read_text(encoding="utf-8")
        with mock.patch.object(addresses.os, "replace", side_effect=OSError(errno.EROFS, "Read-only file system")):
            with self.assertRaises(OSError):
                addresses.write_hosts({"caramos-lab-a": "192.168.1.9"}, self.hosts)
        self.assertEqual(before, self.hosts.read_text(encoding="utf-8"))
        self.assertEqual(["hosts"], sorted(item.name for item in self.root.iterdir() if item.name != "arp"))


class WatchdogFollowsStudentsTests(unittest.TestCase):
    def test_only_a_teachers_veyon_and_only_when_due(self) -> None:
        with mock.patch.object(addresses, "due", return_value=True), \
                mock.patch.object(addresses, "refresh", return_value=["hs-24 is now at 192.168.1.102"]) as refresh:
            self.assertEqual(["hs-24 is now at 192.168.1.102"],
                             watchdog.follow_students({"role": TEACHER, "backend": VEYON}))
            for state in ({"role": STUDENT, "backend": VEYON}, {"role": TEACHER, "backend": "epoptes"}, {}):
                self.assertEqual([], watchdog.follow_students(state))
            self.assertEqual(1, refresh.call_count)
        with mock.patch.object(addresses, "due", return_value=False), mock.patch.object(addresses, "refresh") as refresh:
            self.assertEqual([], watchdog.follow_students({"role": TEACHER, "backend": VEYON}))
            refresh.assert_not_called()

    def test_a_problem_never_stops_the_check(self) -> None:
        with mock.patch.object(addresses, "due", return_value=True), \
                mock.patch.object(addresses, "refresh", side_effect=OSError("read-only file system")):
            self.assertEqual(["could not look for the students' computers: read-only file system"],
                             watchdog.follow_students({"role": TEACHER, "backend": VEYON}))

    def test_moves_reach_the_journal(self) -> None:
        with mock.patch.object(watchdog, "check", return_value="Veyon Server is running"), \
                mock.patch.object(watchdog.system, "read_state", return_value={"role": TEACHER, "backend": VEYON}), \
                mock.patch.object(watchdog, "follow_students", return_value=["hs-24 is now at 192.168.1.102"]), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(0, watchdog.main())
        self.assertEqual([mock.call("<6>Veyon Server is running", flush=True),
                          mock.call("<5>hs-24 is now at 192.168.1.102", flush=True)], printed.call_args_list)


if __name__ == "__main__":
    unittest.main()
