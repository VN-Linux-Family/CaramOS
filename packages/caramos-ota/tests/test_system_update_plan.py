"""Tests for caramos_ota.system_update_plan and the command of caramos_ota.system_update_apt (no apt needed)."""

import operator
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from caramos_ota import system_update_apt  # noqa: E402
from caramos_ota.own_apps import candidate_from_ppa  # noqa: E402
from caramos_ota.system_update_apt import (  # noqa: E402
    BROKEN_DEPENDENCIES, _all_remove_nothing, _is_dkms, _removes, auto_installed, build_packages, command,
    from_caramos_ppa, restore_auto_command)
from caramos_ota.system_update_plan import (  # noqa: E402
    CARAMOS_PPA, DKMS_NO_PREBUILT, GROUP_BLOCKED, HELD, NEEDS_HELD, PROTECTED, WOULD_REMOVE, Pkg, Plan,
    is_kernel_package, plan)
from computer_1x import on_noble as setUpModule  # noqa: F401

RUNNING = "6.14.0-37-generic"
SECURITY = ("noble-security",)
UPDATES = ("noble-updates",)

KERNEL_MEMBERS = (
    "linux-generic-hwe-24.04",
    "linux-image-generic-hwe-24.04",
    "linux-headers-generic-hwe-24.04",
    "linux-image-6.14.0-37-generic",
    "linux-modules-6.14.0-37-generic",
    "linux-modules-nvidia-580-6.14.0-37-generic",
    "linux-headers-6.14.0-37-generic",
    "linux-hwe-6.14-headers-6.14.0-37",
)


def pkg(name, *, installed="1", candidate="2", origins=UPDATES, held=False, is_dkms=False, prebuilt=False,
        removes=(), ppa=False, needs_held=()):
    return Pkg(name, installed, candidate, origins, held, is_dkms, prebuilt, removes, ppa, needs_held)


def run(packages, phase="rest", **kwargs):
    return plan(packages, phase=phase, running_kernel=RUNNING, **kwargs)


def kernel_group(origins=UPDATES, **kwargs):
    return [pkg(name, origins=origins, **kwargs) for name in KERNEL_MEMBERS]


class PhaseTests(unittest.TestCase):
    def test_security_phase_takes_only_security_origins(self):
        result = run([pkg("a", origins=SECURITY), pkg("b", origins=UPDATES)], phase="security")
        self.assertEqual(result.install, ["a"])

    def test_rest_phase_takes_the_others(self):
        result = run([pkg("a", origins=SECURITY), pkg("b", origins=UPDATES)], phase="rest")
        self.assertEqual(result.install, ["b"])

    def test_one_security_origin_among_several_is_security(self):
        both = pkg("a", origins=("noble-updates", "noble-security"))
        self.assertEqual(run([both], phase="security").install, ["a"])
        self.assertEqual(run([both], phase="rest").install, [])

    def test_origin_must_end_in_security(self):
        self.assertEqual(run([pkg("a", origins=("noble-security-extra",))], phase="rest").install, ["a"])
        self.assertEqual(run([pkg("a", origins=("security-noble",))], phase="security").install, [])

    def test_no_origin_is_not_security(self):
        self.assertEqual(run([pkg("a", origins=())], phase="rest").install, ["a"])

    def test_unknown_phase_raises(self):
        with self.assertRaises(ValueError):
            run([pkg("a")], phase="all")

    def test_package_of_the_other_phase_is_not_reported_as_skipped(self):
        result = run([pkg("a", origins=SECURITY, held=True)], phase="rest")
        self.assertEqual(result, Plan())

    def test_empty_list(self):
        self.assertEqual(run([]), Plan())

    def test_same_version_is_no_upgrade(self):
        self.assertEqual(run([pkg("a", installed="2", candidate="2")]), Plan())

    def test_no_candidate_is_no_upgrade(self):
        self.assertEqual(run([pkg("a", candidate=None)]), Plan())

    def test_not_installed_is_no_upgrade(self):
        self.assertEqual(run([pkg("a", installed=None)]), Plan())

    def test_install_is_sorted(self):
        self.assertEqual(run([pkg("c"), pkg("a"), pkg("b")]).install, ["a", "b", "c"])


class NeverTests(unittest.TestCase):
    def test_held_is_skipped(self):
        result = run([pkg("a", held=True)])
        self.assertEqual(result.install, [])
        self.assertEqual(result.skipped, {"a": HELD})

    def test_caramos_ota_is_skipped(self):
        self.assertEqual(run([pkg("caramos-ota")]).skipped, {"caramos-ota": PROTECTED})

    def test_caramos_app_center_is_skipped(self):
        self.assertEqual(run([pkg("caramos-app-center")]).skipped, {"caramos-app-center": PROTECTED})

    def test_other_caramos_names_are_not_protected(self):
        self.assertEqual(run([pkg("caramos-ota-extras"), pkg("caramos-theme")]).install,
                         ["caramos-ota-extras", "caramos-theme"])

    def test_nvidia_packages_are_skipped(self):
        for name in ("nvidia-driver-580", "nvidia-settings", "nvidia-dkms-470", "nvidia-kernel-source-580",
                     "libnvidia-gl-580", "libnvidia-compute-580", "xserver-xorg-video-nvidia-580",
                     "xserver-xorg-video-nvidia"):
            with self.subTest(name=name):
                result = run([pkg(name)])
                self.assertEqual(result.install, [])
                self.assertEqual(result.skipped, {name: PROTECTED})

    def test_nvidia_in_the_security_phase_too(self):
        result = run([pkg("nvidia-driver-580", origins=SECURITY)], phase="security")
        self.assertEqual(result.skipped, {"nvidia-driver-580": PROTECTED})

    def test_protected_beats_the_other_reasons(self):
        result = run([pkg("nvidia-driver-580", held=True, removes=("x",))])
        self.assertEqual(result.skipped, {"nvidia-driver-580": PROTECTED})

    def test_held_beats_would_remove(self):
        self.assertEqual(run([pkg("a", held=True, removes=("x",))]).skipped, {"a": HELD})

    def test_linux_modules_nvidia_is_not_protected(self):
        result = run(kernel_group())
        self.assertIn("linux-modules-nvidia-580-6.14.0-37-generic", result.install)

    def test_linux_modules_nvidia_does_not_go_alone_when_the_group_is_blocked(self):
        result = run([pkg("linux-modules-nvidia-580-6.14.0-37-generic", held=True)])
        self.assertEqual(result.skipped, {"linux-modules-nvidia-580-6.14.0-37-generic": HELD})


class CaramosPpaTests(unittest.TestCase):
    def test_ppa_packages_are_left_to_the_ota(self):
        # TC-ROL-10, TC-OTA-06: the OTA path upgrades them, at the percentage of their release.
        for phase, origins in (("security", SECURITY), ("rest", UPDATES)):
            with self.subTest(phase=phase):
                result = run([pkg("fcitx5", origins=origins, ppa=True), pkg("firefox", origins=origins)], phase=phase)
                self.assertEqual(result.install, ["firefox"])
                self.assertEqual(result.skipped, {"fcitx5": CARAMOS_PPA})

    def test_the_reason_comes_right_after_protected(self):
        result = run([pkg("caramos-ota", ppa=True), pkg("opensc", held=True, removes=("x",), ppa=True)])
        self.assertEqual(result.skipped, {"caramos-ota": PROTECTED, "opensc": CARAMOS_PPA})

    def test_a_kernel_from_the_ppa_blocks_the_kernel_group(self):
        group = kernel_group()
        group[3] = pkg("linux-image-6.14.0-37-generic", ppa=True)
        result = run(group)
        self.assertEqual(result.install, [])
        self.assertEqual(result.skipped["linux-image-6.14.0-37-generic"], CARAMOS_PPA)
        self.assertEqual(result.skipped["linux-generic-hwe-24.04"], GROUP_BLOCKED)


class RemovesTests(unittest.TestCase):
    def test_package_that_would_remove_is_skipped(self):
        result = run([pkg("a", removes=("old-lib",)), pkg("b")])
        self.assertEqual(result.install, ["b"])
        self.assertEqual(result.skipped, {"a": WOULD_REMOVE})

    def test_empty_removes_installs(self):
        self.assertEqual(run([pkg("a", removes=())]).install, ["a"])

    def test_skipped_does_not_count_toward_the_limit(self):
        result = run([pkg("a", removes=("x",)), pkg("b"), pkg("c")], max_packages=2)
        self.assertEqual(result.install, ["b", "c"])
        self.assertEqual(result.deferred, [])

    def test_broken_dependencies_is_skipped_like_a_removal(self):
        result = run([pkg("a", removes=(BROKEN_DEPENDENCIES,)), pkg("b")])
        self.assertEqual(result.install, ["b"])
        self.assertEqual(result.skipped, {"a": WOULD_REMOVE})


class NeedsHeldTests(unittest.TestCase):
    def test_what_needs_a_held_package_is_skipped_with_its_name(self):
        for phase, origins in (("security", SECURITY), ("rest", UPDATES)):
            with self.subTest(phase=phase):
                result = run([pkg("curl", origins=origins, needs_held=("libcurl4t64",)), pkg("b", origins=origins),
                              pkg("libcurl4t64", origins=origins, held=True)], phase=phase)
                self.assertEqual(result.install, ["b"])
                self.assertEqual(result.skipped, {"curl": f"{NEEDS_HELD}: libcurl4t64", "libcurl4t64": HELD})

    def test_every_held_package_is_named(self):
        self.assertEqual(run([pkg("a", needs_held=("x", "y"))]).skipped, {"a": f"{NEEDS_HELD}: x, y"})

    def test_the_reason_comes_after_held(self):
        self.assertEqual(run([pkg("a", held=True, needs_held=("x",))]).skipped, {"a": HELD})
        self.assertEqual(run([pkg("nvidia-settings", needs_held=("x",))]).skipped, {"nvidia-settings": PROTECTED})

    def test_a_kernel_package_that_needs_a_held_one_blocks_the_group(self):
        group = kernel_group()
        group[1] = pkg(KERNEL_MEMBERS[1], needs_held=("linux-firmware",))
        result = run([*group, pkg("firefox")])
        self.assertEqual(result.install, ["firefox"])
        self.assertEqual(result.skipped[KERNEL_MEMBERS[1]], f"{NEEDS_HELD}: linux-firmware")
        self.assertEqual(result.skipped[KERNEL_MEMBERS[0]], GROUP_BLOCKED)


class KernelGroupTests(unittest.TestCase):
    def test_membership(self):
        for name in KERNEL_MEMBERS:
            with self.subTest(name=name):
                self.assertTrue(is_kernel_package(name))

    def test_not_members(self):
        for name in ("linux-firmware", "linux-libc-dev", "linux-tools-common", "linux-base", "firefox",
                     "nvidia-driver-580", "xserver-xorg-core"):
            with self.subTest(name=name):
                self.assertFalse(is_kernel_package(name))

    def test_whole_group_installs_together(self):
        result = run(kernel_group())
        self.assertEqual(result.install, sorted(KERNEL_MEMBERS))
        self.assertEqual(result.skipped, {})

    def test_reboot_needed_when_the_group_is_in(self):
        self.assertTrue(run(kernel_group()).reboot_needed_if_installed)

    def test_no_reboot_without_the_kernel(self):
        self.assertFalse(run([pkg("a")]).reboot_needed_if_installed)

    def test_no_reboot_when_the_group_is_blocked(self):
        group = kernel_group()
        group[0] = pkg(KERNEL_MEMBERS[0], held=True)
        self.assertFalse(run(group).reboot_needed_if_installed)

    def test_kernel_goes_with_the_others(self):
        result = run([*kernel_group(), pkg("firefox")])
        self.assertEqual(result.install, sorted([*KERNEL_MEMBERS, "firefox"]))

    def test_single_member_is_a_group_of_one(self):
        result = run([pkg("linux-headers-6.14.0-37-generic")])
        self.assertEqual(result.install, ["linux-headers-6.14.0-37-generic"])
        self.assertTrue(result.reboot_needed_if_installed)

    def test_held_member_blocks_all(self):
        group = kernel_group()
        group[3] = pkg("linux-image-6.14.0-37-generic", held=True)
        result = run(group)
        self.assertEqual(result.install, [])
        self.assertEqual(result.skipped["linux-image-6.14.0-37-generic"], HELD)
        others = {name: reason for name, reason in result.skipped.items() if name != "linux-image-6.14.0-37-generic"}
        self.assertEqual(set(others), set(KERNEL_MEMBERS) - {"linux-image-6.14.0-37-generic"})
        self.assertEqual(set(others.values()), {GROUP_BLOCKED})

    def test_would_remove_member_blocks_all(self):
        group = kernel_group()
        group[4] = pkg("linux-modules-6.14.0-37-generic", removes=("linux-modules-6.8.0-1-generic",))
        result = run(group)
        self.assertEqual(result.install, [])
        self.assertEqual(result.skipped["linux-modules-6.14.0-37-generic"], WOULD_REMOVE)
        self.assertEqual(result.skipped["linux-generic-hwe-24.04"], GROUP_BLOCKED)

    def test_blocked_group_leaves_other_packages_alone(self):
        group = kernel_group()
        group[0] = pkg(KERNEL_MEMBERS[0], held=True)
        self.assertEqual(run([*group, pkg("firefox")]).install, ["firefox"])

    def test_group_in_security_phase_when_one_member_is_security(self):
        group = kernel_group()
        group[1] = pkg(KERNEL_MEMBERS[1], origins=SECURITY)
        self.assertEqual(run(group, phase="security").install, sorted(KERNEL_MEMBERS))
        self.assertEqual(run(group, phase="rest"), Plan())

    def test_group_in_rest_phase_without_security_origins(self):
        group = kernel_group()
        self.assertEqual(run(group, phase="rest").install, sorted(KERNEL_MEMBERS))
        self.assertEqual(run(group, phase="security"), Plan())


class DkmsTests(unittest.TestCase):
    def test_dkms_without_prebuilt_skips_the_whole_group(self):
        result = run([*kernel_group(), pkg("nvidia-dkms-580", installed="1", candidate="1", is_dkms=True)])
        self.assertEqual(result.install, [])
        self.assertEqual(result.skipped, {name: DKMS_NO_PREBUILT for name in KERNEL_MEMBERS})
        self.assertFalse(result.reboot_needed_if_installed)

    def test_dkms_with_prebuilt_does_not_block(self):
        dkms = pkg("nvidia-dkms-580", installed="1", candidate="1", is_dkms=True, prebuilt=True)
        result = run([*kernel_group(), dkms])
        self.assertEqual(result.install, sorted(KERNEL_MEMBERS))

    def test_one_dkms_without_prebuilt_is_enough(self):
        good = pkg("nvidia-dkms-580", installed="1", candidate="1", is_dkms=True, prebuilt=True)
        bad = pkg("nvidia-dkms-470", installed="1", candidate="1", is_dkms=True, prebuilt=False)
        self.assertEqual(run([*kernel_group(), good, bad]).install, [])

    def test_prebuilt_flag_does_not_matter_without_dkms(self):
        other = pkg("a", installed="1", candidate="1", is_dkms=False, prebuilt=False)
        self.assertEqual(run([*kernel_group(), other]).install, sorted(KERNEL_MEMBERS))

    def test_dkms_not_installed_is_ignored(self):
        absent = pkg("nvidia-dkms-470", installed=None, candidate="1", is_dkms=True)
        self.assertEqual(run([*kernel_group(), absent]).install, sorted(KERNEL_MEMBERS))

    def test_held_dkms_package_still_blocks(self):
        held = pkg("nvidia-dkms-470", installed="1", candidate="2", is_dkms=True, held=True)
        result = run([*kernel_group(), held])
        self.assertEqual(result.install, [])
        self.assertEqual(result.skipped["linux-image-6.14.0-37-generic"], DKMS_NO_PREBUILT)
        self.assertEqual(result.skipped["nvidia-dkms-470"], PROTECTED)

    def test_dkms_in_the_other_phase_still_blocks(self):
        dkms = pkg("nvidia-dkms-470", installed="1", candidate="2", is_dkms=True, origins=SECURITY)
        result = run([*kernel_group(), dkms], phase="rest")
        self.assertEqual(result.install, [])
        self.assertEqual(result.skipped, {name: DKMS_NO_PREBUILT for name in KERNEL_MEMBERS})

    def test_dkms_does_not_stop_other_packages(self):
        dkms = pkg("nvidia-dkms-470", installed="1", candidate="1", is_dkms=True)
        self.assertEqual(run([*kernel_group(), dkms, pkg("firefox")]).install, ["firefox"])

    def test_dkms_without_a_kernel_in_the_plan_changes_nothing(self):
        dkms = pkg("nvidia-dkms-470", installed="1", candidate="1", is_dkms=True)
        result = run([dkms, pkg("firefox")])
        self.assertEqual(result, Plan(install=["firefox"]))

    def test_other_dkms_package_that_upgrades_is_a_normal_package(self):
        # virtualbox-dkms is not an NVIDIA driver: the adapter gives it is_dkms=False.
        dkms = pkg("virtualbox-dkms", installed="1", candidate="2", is_dkms=False)
        self.assertEqual(run([dkms]).install, ["virtualbox-dkms"])

    def test_other_dkms_package_does_not_block_the_kernel(self):
        wifi = pkg("rtl8821ce-dkms", installed="1", candidate="1", is_dkms=False, prebuilt=False)
        self.assertEqual(run([*kernel_group(), wifi]).install, sorted(KERNEL_MEMBERS))


class LimitTests(unittest.TestCase):
    def test_default_limit_is_150(self):
        result = run([pkg(f"p{i:03d}") for i in range(160)])
        self.assertEqual(len(result.install), 150)
        self.assertEqual(len(result.deferred), 10)

    def test_extra_packages_are_deferred(self):
        result = run([pkg(n) for n in "edcba"], max_packages=3)
        self.assertEqual(result.install, ["a", "b", "c"])
        self.assertEqual(result.deferred, ["d", "e"])

    def test_exactly_the_limit_defers_nothing(self):
        result = run([pkg("a"), pkg("b")], max_packages=2)
        self.assertEqual(result.install, ["a", "b"])
        self.assertEqual(result.deferred, [])

    def test_zero_limit_defers_everything(self):
        result = run([pkg("a"), pkg("b")], max_packages=0)
        self.assertEqual(result.install, [])
        self.assertEqual(result.deferred, ["a", "b"])

    def test_deferred_is_sorted(self):
        self.assertEqual(run([pkg(n) for n in "dcbae"], max_packages=1).deferred, ["b", "c", "d", "e"])

    def test_kernel_group_counts_as_its_members(self):
        limit = len(KERNEL_MEMBERS) + 2
        result = run([*kernel_group(), pkg("a"), pkg("b")], max_packages=limit)
        self.assertEqual(len(result.install), limit)
        self.assertEqual(result.deferred, [])
        self.assertTrue(result.reboot_needed_if_installed)

    def test_kernel_group_that_does_not_fit_by_one_waits_whole(self):
        result = run([*kernel_group(), pkg("a"), pkg("b")], max_packages=len(KERNEL_MEMBERS) + 1)
        self.assertEqual(result.install, ["a", "b"])
        self.assertEqual(result.deferred, sorted(KERNEL_MEMBERS))
        self.assertFalse(result.reboot_needed_if_installed)

    def test_kernel_group_is_never_split(self):
        limit = len(KERNEL_MEMBERS) - 1
        result = run(kernel_group(), max_packages=limit)
        self.assertEqual(result.install, [])
        self.assertEqual(result.deferred, sorted(KERNEL_MEMBERS))
        self.assertFalse(result.reboot_needed_if_installed)

    def test_kernel_group_waits_whole_behind_the_others(self):
        # The others fill the limit first: the group does not squeeze in by pieces.
        others = [pkg(f"p{i}") for i in range(3)]
        result = run([*kernel_group(), *others], max_packages=4)
        self.assertEqual(result.install, ["p0", "p1", "p2"])
        self.assertEqual(result.deferred, sorted(KERNEL_MEMBERS))
        self.assertFalse(result.reboot_needed_if_installed)

    def test_group_fits_exactly(self):
        result = run(kernel_group(), max_packages=len(KERNEL_MEMBERS))
        self.assertEqual(result.install, sorted(KERNEL_MEMBERS))
        self.assertEqual(result.deferred, [])


class CommandTests(unittest.TestCase):
    def test_argv(self):
        self.assertEqual(
            command(Plan(install=["a", "b"])),
            ["apt-get", "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold",
             "-o", "DPkg::Lock::Timeout=600", "install", "--no-remove", "-y", "a", "b"])

    def test_never_confnew(self):
        self.assertNotIn("confnew", " ".join(command(Plan(install=["a"]))))

    def test_nothing_to_install_raises(self):
        with self.assertRaises(ValueError):
            command(Plan())


class FakeAptPackage:
    """What auto_installed() and _is_dkms() read from a python3-apt Package."""

    def __init__(self, name, *, installed=True, auto=False):
        self.name = name
        self.installed = object() if installed else None
        self.is_auto_installed = auto


class AutoInstalledTests(unittest.TestCase):
    def test_only_installed_auto_packages(self):
        cache = [FakeAptPackage("lib-auto", auto=True),
                 FakeAptPackage("app-manual", auto=False),
                 FakeAptPackage("lib-removed", installed=False, auto=True)]
        self.assertEqual(auto_installed(cache), {"lib-auto"})

    def test_empty_cache(self):
        self.assertEqual(auto_installed([]), set())

    def test_runner_restores_only_the_names_in_the_plan(self):
        cache = [FakeAptPackage("lib-a", auto=True), FakeAptPackage("lib-b", auto=True),
                 FakeAptPackage("app", auto=False)]
        before = auto_installed(cache)
        install = Plan(install=["app", "lib-a"]).install
        self.assertEqual(restore_auto_command(before & set(install)), ["apt-mark", "auto", "lib-a"])

    def test_restore_auto_command_is_sorted(self):
        self.assertEqual(restore_auto_command({"c", "a", "b"}), ["apt-mark", "auto", "a", "b", "c"])

    def test_restore_auto_command_takes_any_iterable(self):
        self.assertEqual(restore_auto_command(["b", "a"]), ["apt-mark", "auto", "a", "b"])


class FakeTarget:
    def __init__(self, name, *, error=None):
        self.name = name
        self.error = error
        self.marked = None

    def mark_install(self, **kwargs):
        if self.error is not None:
            raise self.error
        self.marked = kwargs


class FakeChange:
    def __init__(self, name, marked_delete):
        self.name = name
        self.marked_delete = marked_delete
        self.installed = object()
        self.candidate = SimpleNamespace(uris=[])


class FakeCache:
    def __init__(self, *, broken_count=0, changes=()):
        self.broken_count = broken_count
        self.changes = list(changes)
        self.cleared = 0

    def get_changes(self):
        return self.changes

    def clear(self):
        self.cleared += 1


class RemovesAdapterTests(unittest.TestCase):
    def test_nothing_removed(self):
        cache = FakeCache(changes=[FakeChange("a", False), FakeChange("a-lib", False)])
        target = FakeTarget("a")
        self.assertEqual(_removes(cache, target), ())
        self.assertEqual(target.marked, {"auto_fix": False, "from_user": True})
        self.assertEqual(cache.cleared, 1)

    def test_removed_names_are_sorted(self):
        cache = FakeCache(changes=[FakeChange("z-old", True), FakeChange("a", False), FakeChange("b-old", True)])
        self.assertEqual(_removes(cache, FakeTarget("a")), ("b-old", "z-old"))

    def test_broken_dependencies_is_not_installable(self):
        cache = FakeCache(broken_count=1, changes=[FakeChange("a", False)])
        self.assertEqual(_removes(cache, FakeTarget("a")), (BROKEN_DEPENDENCIES,))
        self.assertEqual(BROKEN_DEPENDENCIES, "(broken dependencies)")
        self.assertEqual(cache.cleared, 1)

    def test_broken_dependencies_beats_the_removals(self):
        cache = FakeCache(broken_count=2, changes=[FakeChange("old", True)])
        self.assertEqual(_removes(cache, FakeTarget("a")), (BROKEN_DEPENDENCIES,))

    def test_an_upgrade_that_apt_does_not_mark_is_not_installable(self):
        # A dependency that no repository has: APT marks nothing and says nothing.
        self.assertEqual(_removes(FakeCache(), FakeTarget("a")), (BROKEN_DEPENDENCIES,))

    def test_unresolvable_upgrade(self):
        cache = FakeCache()
        self.assertEqual(_removes(cache, FakeTarget("a", error=SystemError())), ("(cannot resolve a)",))
        self.assertEqual(cache.cleared, 1)


class IsDkmsTests(unittest.TestCase):
    def test_nvidia_dkms_packages(self):
        for name in ("nvidia-dkms-580", "nvidia-dkms-580-open", "nvidia-dkms-470"):
            with self.subTest(name=name):
                self.assertTrue(_is_dkms(FakeAptPackage(name)))

    def test_other_dkms_packages_are_not(self):
        for name in ("virtualbox-dkms", "v4l2loopback-dkms", "broadcom-sta-dkms", "rtl8821ce-dkms",
                     "dkms", "nvidia-driver-580", "nvidia-kernel-source-580"):
            with self.subTest(name=name):
                self.assertFalse(_is_dkms(FakeAptPackage(name)))

    def test_depending_on_dkms_is_not_enough(self):
        # The old rule looked at the dependencies of the installed version; the name is all that counts now.
        wifi = FakeAptPackage("rtl88xxau")
        wifi.installed = type("Version", (), {"dependencies": [[type("Base", (), {"name": "dkms"})()]]})()
        self.assertFalse(_is_dkms(wifi))


if __name__ == "__main__":
    unittest.main()


class _Group:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class GroupCache(FakeCache):
    def actiongroup(self):
        return _Group()


class AllRemoveNothingTests(unittest.TestCase):
    def test_clean_set_skips_the_one_by_one_check(self):
        cache = GroupCache(changes=[FakeChange("a", False), FakeChange("b", False)])
        targets = [FakeTarget("a"), FakeTarget("b")]
        self.assertTrue(_all_remove_nothing(cache, targets))
        self.assertTrue(all(t.marked == {"auto_fix": False, "from_user": True} for t in targets))
        self.assertEqual(cache.cleared, 1)

    def test_a_removal_in_the_set_needs_the_one_by_one_check(self):
        self.assertFalse(_all_remove_nothing(GroupCache(changes=[FakeChange("old", True)]), [FakeTarget("a")]))

    def test_an_upgrade_that_is_not_marked_is_not_clean(self):
        cache = GroupCache(changes=[FakeChange("a", False)])
        self.assertFalse(_all_remove_nothing(cache, [FakeTarget("a"), FakeTarget("b")]))

    def test_broken_set_needs_the_one_by_one_check(self):
        self.assertFalse(_all_remove_nothing(GroupCache(broken_count=1), [FakeTarget("a")]))

    def test_unresolvable_set_needs_the_one_by_one_check(self):
        cache = GroupCache()
        self.assertFalse(_all_remove_nothing(cache, [FakeTarget("a", error=SystemError("x"))]))
        self.assertEqual(cache.cleared, 1)

    def test_no_upgrades(self):
        self.assertTrue(_all_remove_nothing(GroupCache(), []))


def in_repository(address, archive="noble"):
    """What python3-apt says of a version that this repository has: the address of its file, and its origin."""

    return SimpleNamespace(uris=[f"{address}/pool/main/p/package.deb"], origins=[SimpleNamespace(archive=archive)])


MAIN_PPA = in_repository("https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu")
TEST_PPA = in_repository("https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu")
CACHED_PPA = in_repository("http://cache:3142/ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu")
OTHER_PPA = in_repository("https://ppa.launchpadcontent.net/mozillateam/ppa/ubuntu")
UBUNTU = in_repository("http://archive.ubuntu.com/ubuntu", "noble-updates")
LOCAL = in_repository("file:/srv/caram-os")


class FromCaramosPpaTests(unittest.TestCase):
    def test_both_ppas_and_no_other(self):
        for name, version, expected in (("main", MAIN_PPA, True), ("test", TEST_PPA, True), ("other", OTHER_PPA, False),
                                        ("Ubuntu", UBUNTU, False), ("local", LOCAL, False)):
            with self.subTest(name=name):
                self.assertIs(from_caramos_ppa(version), expected)

    def test_the_ppa_behind_an_apt_cache(self):
        # The same rule as the OTA path, which reads the addresses of apt-cache policy.
        self.assertTrue(from_caramos_ppa(CACHED_PPA))
        policy = ("caramos-ota:\n  Installed: 1\n  Candidate: 2\n  Version table:\n     2 500\n        500 "
                  "http://cache:3142/ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu noble/main amd64 "
                  "Packages\n")
        self.assertEqual(candidate_from_ppa("caramos-ota", lambda _package: policy), "2")

    def test_a_version_that_ubuntu_has_too_is_the_ppas(self):
        self.assertTrue(from_caramos_ppa(SimpleNamespace(uris=[*UBUNTU.uris, *MAIN_PPA.uris])))

    def test_a_version_in_no_repository(self):
        self.assertFalse(from_caramos_ppa(SimpleNamespace(uris=[])))


NEEDS = ("PreDepends", "Depends")
AGAINST = ("Breaks", "Conflicts")


class SystemDependency:
    """What a version says of `name` (python3-apt's Dependency): it needs that version or a later one, or exactly that
    one ("="), or it does not go with the earlier ones ("<<", in Breaks and Conflicts)."""

    COMPARE = {">=": operator.ge, "=": operator.eq, "<<": operator.lt}

    def __init__(self, cache, name, version, relation):
        self.cache, self.name, self.version, self.compare = cache, name, version, self.COMPARE[relation]

    @property
    def target_versions(self):
        package = self.cache.packages.get(self.name)   # None: no repository has it
        return [version for version in ((package.installed, package.upgrade) if package else ())
                if version is not None and self.compare(version.version, self.version)]

    @property
    def installed_target_versions(self):
        return [version for version in self.target_versions if version is version.package.installed]

    @property
    def met(self):
        """By what the marks leave on the computer."""

        return any(version is version.package.left for version in self.target_versions)


class SystemVersion:
    """relations: {"Depends": (("name", "version"),)...}, with the names of the fields that python3-apt uses; a third
    value is the relation, when it is not the usual one."""

    def __init__(self, package, version, repository=UBUNTU, source="", relations=None):
        self.package, self.version = package, version
        self.uris, self.origins = repository.uris, repository.origins
        self.source_name = source or package.name
        self.relations = {field: [SystemDependency(package.cache, wanted[0], wanted[1],
                                                   wanted[2] if len(wanted) > 2 else "<<" if field in AGAINST else ">=")
                                  for wanted in names] for field, names in (relations or {}).items()}

    def get_dependencies(self, *fields):
        return [dependency for field in fields for dependency in self.relations.get(field, ())]


# mark(), mark_its_source(), hurt() and FakeResolver below are libapt's rules written once more, after its depcache.cc.
# No test here sees it when libapt changes them. They were compared with the real library (libapt 2.8.3, python3-apt
# 2.7.7ubuntu5.3) on 22/12/2026, with 865 upgrades and one hold in each of 334 source packages (pull request #345).
# With another libapt, or before a change of these rules, compare again, in an ubuntu:24.04 container with python3-apt
# and an older computer's list of installed packages: `apt-mark hold` one package, then
#   - everything that system_update_apt.build_packages() lets in goes in with one `apt-get -s install --no-remove`;
#   - every upgrade that it says waits for the held package is refused when `apt-get -s install` gets it alone.
class SystemPackage:
    """An installed package with version 2 waiting, and libapt's rules for marking it (pkgDepCache::MarkInstall)."""

    def __init__(self, cache, name, installed, broken, held, needs_now):
        self.cache, self.name, self.broken, self.held = cache, name, broken, held
        self.installed = SystemVersion(self, installed, relations={"Depends": needs_now} if needs_now else None
                                       ) if installed else None
        self.upgrade = None
        self.clear()
        self._pkg = SimpleNamespace(selected_state="hold" if held else "install")

    def clear(self):
        self.marked = self.marked_delete = self.given_up = False

    @property
    def candidate(self):
        """While the marks are there, libapt has no newer version for a package that it could not mark."""

        return self.installed if self.given_up else self.upgrade

    @property
    def left(self):
        """The version that the marks leave on the computer, or None."""

        return None if self.marked_delete else self.upgrade if self.marked else self.installed

    @property
    def is_inst_broken(self):
        version = self.left
        return version is not None and (self.broken and version is self.upgrade
                                        or any(not dependency.met for dependency in version.get_dependencies(*NEEDS))
                                        or any(dependency.met for dependency in version.get_dependencies(*AGAINST)))

    @property
    def has_needs(self):
        return self.installed is not None and bool(self.installed.relations)

    def on_hold(self):
        return self.held and self.cache.config.find("APT::Ignore-Hold") != "true"

    def mark_install(self, **_kwargs):
        self.mark(by_user=True)

    def mark_keep(self):
        self.marked = self.marked_delete = False

    def give_up(self):
        self.mark_keep()
        self.given_up = True

    def mark(self, by_user=False):
        """True when it goes in. What the user asks for stays marked, broken when it has to be, also a held package;
        any other package is given up when something it needs does not go in."""

        cache = self.cache
        if not by_user and self.on_hold() or self.candidate is None:
            return False
        if (self.candidate is self.installed or self in cache.marking
                or self.marked and not self.is_inst_broken):
            return True
        needs = self.candidate.get_dependencies(*NEEDS)
        if not all(any(version in (version.package.candidate, version.package.installed)
                       for version in dependency.target_versions) for dependency in needs):
            self.give_up()   # also when the user asks: nothing is marked and nothing is broken
            return False
        cache.marking.append(self)
        self.marked, self.marked_delete = True, False
        self.mark_its_source()
        done = all([self.upgrade_or_remove(package) for package in self.hurt()])   # a list: each one is tried
        for dependency in self.candidate.get_dependencies(*NEEDS, "Recommends"):
            if not dependency.met and not any(version is version.package.candidate and version.package.mark()
                                              for version in dependency.target_versions):
                done = done and dependency not in needs
        cache.marking.remove(self)
        if not done and not by_user:
            self.give_up()
        return done

    def mark_its_source(self):
        """APT::Get::Upgrade-By-Source-Package: first marked without a look at what they need, then with one."""

        others = [package for package in self.cache if package.upgrade.source_name == self.upgrade.source_name
                  and package is not self and package.installed is not None
                  and package.candidate is not package.installed and not package.on_hold()]
        for package in others:
            package.marked = True
        for package in others:
            package.mark()

    def hurt(self):
        """The packages that do not go with this version as they are, and those that need the old one."""

        broken = [version.package for dependency in self.candidate.get_dependencies(*AGAINST)
                  for version in dependency.installed_target_versions if version is version.package.left]
        return broken + [package for package in self.cache
                         if package.has_needs and package.left is package.installed
                         and any(self.installed in dependency.target_versions and not dependency.met
                                 for dependency in package.installed.get_dependencies(*NEEDS))]

    def upgrade_or_remove(self, package):
        if package.candidate is not package.installed and package.mark():
            return True
        if package.on_hold():
            return False
        package.marked, package.marked_delete = False, True
        return True


class SystemCache:
    """A small APT cache. As in libapt, marking an upgrade also marks what its unmet dependencies need, the upgrade of
    what it does not go with, and those of the other packages of its source (APT::Get::Upgrade-By-Source-Package)."""

    def __init__(self):
        self.packages = {}
        self.marking = []
        self.config = FakeConfig()

    def add(self, name, repository=UBUNTU, *, installed="1", source="", broken=False, held=False, needs_now=(),
            **relations):
        """The package has version 2 in the repository, waiting or installed, which says this of others (SystemVersion).
        needs_now is what an older installed version depends on."""

        package = self.packages[name] = SystemPackage(self, name, installed, broken, held, needs_now)
        package.upgrade = SystemVersion(package, "2", repository, source, relations)
        if installed == "2":
            package.installed = package.upgrade

    def __iter__(self):
        return iter(list(self.packages.values()))

    def __getitem__(self, name):
        return self.packages[name]

    @property
    def broken_count(self):
        return sum(package.is_inst_broken for package in self)

    def actiongroup(self):
        return _Group()

    def get_changes(self):
        return [package for package in self if package.marked or package.marked_delete]

    def clear(self):
        for package in self:
            package.clear()


class FakeConfig(dict):
    """apt_pkg.config"""

    def find(self, key, default=""):
        return self.get(key, default)

    def set(self, key, value):
        self[key] = value


class FakeResolver:
    """apt.ProblemResolver: resolve_by_keep() takes marks away until nothing is broken. (Compared with the real one:
    see above SystemPackage.)"""

    def __init__(self, cache):
        self.cache = cache

    def resolve_by_keep(self):
        while broken := [package for package in self.cache if package.is_inst_broken]:
            package = broken[0]
            if package.marked:
                package.mark_keep()
                continue
            for dependency in package.installed.get_dependencies(*NEEDS):
                if not dependency.met:
                    for version in dependency.installed_target_versions:
                        version.package.mark_keep()


class CacheTestCase(unittest.TestCase):
    def read(self, cache):
        """({name: Pkg}, the names that were checked alone) of build_packages()."""

        apt = SimpleNamespace(ProblemResolver=FakeResolver)
        apt_pkg = SimpleNamespace(SELSTATE_HOLD="hold", config=cache.config)
        with mock.patch.dict(sys.modules, {"apt": apt, "apt_pkg": apt_pkg}), \
                mock.patch.object(system_update_apt, "_removes", wraps=_removes) as alone:
            packages = {package.name: package for package in build_packages(cache)}
        self.assertEqual(cache.get_changes(), [])
        self.assertNotEqual(cache.config.find("APT::Ignore-Hold"), "true")
        return packages, [call.args[1].name for call in alone.call_args_list]


class PpaInTheCacheTests(CacheTestCase):
    """build_packages() on a cache with packages of the PPA."""

    def test_the_ppas_packages_are_marked(self):
        cache = SystemCache()
        cache.add("fcitx5", MAIN_PPA)
        cache.add("caramos-ota", TEST_PPA)
        cache.add("firefox")
        packages, _alone = self.read(cache)
        self.assertEqual({name: package.from_caramos_ppa for name, package in packages.items()},
                         {"fcitx5": True, "caramos-ota": True, "firefox": False})

    def test_an_ubuntu_upgrade_that_pulls_a_ppa_package_waits(self):
        cache = SystemCache()
        cache.add("opensc", MAIN_PPA)
        cache.add("openssl-tools", Depends=(("opensc", "2"),))
        cache.add("fine", Depends=(("opensc", "1"),))   # the installed opensc is enough
        packages, _alone = self.read(cache)
        self.assertEqual(packages["openssl-tools"].removes, ("(needs opensc from the CaramOS PPA)",))
        result = run(packages.values())
        self.assertEqual(result.install, ["fine"])
        self.assertEqual(result.skipped, {"opensc": CARAMOS_PPA, "openssl-tools": WOULD_REMOVE})

    def test_a_ppa_package_that_is_not_installed_holds_nothing_back(self):
        # The OTA path never installs a new package, so the upgrade, a security one too, would wait for ever.
        cache = SystemCache()
        cache.add("fastfetch", MAIN_PPA, installed=None)
        cache.add("openssl", Recommends=(("fastfetch", "2"),))
        packages, alone = self.read(cache)
        self.assertEqual(alone, [])
        self.assertEqual(run(packages.values()).install, ["openssl"])

    def test_a_new_ppa_package_that_changes_an_installed_one_waits(self):
        cache = SystemCache()
        cache.add("veyon-master", MAIN_PPA, installed=None, source="veyon", Depends=(("libveyon-core", "2"),))
        cache.add("libveyon-core", MAIN_PPA, source="veyon")
        cache.add("school", Depends=(("veyon-master", "1"),))
        cache.add("a")
        packages, alone = self.read(cache)
        self.assertEqual(alone, ["school"])
        self.assertEqual(packages["school"].removes, ("(needs libveyon-core from the CaramOS PPA)",))

    def test_a_pulled_ppa_package_is_not_clean(self):
        cache = SystemCache()
        cache.add("opensc", MAIN_PPA)
        cache.add("openssl-tools", Depends=(("opensc", "2"),))
        self.assertFalse(_all_remove_nothing(cache, [cache["openssl-tools"]]))
        self.assertEqual(cache.get_changes(), [])

    def test_ppa_packages_do_not_slow_the_check(self):
        cache = SystemCache()
        cache.add("veyon-service", MAIN_PPA, broken=True)
        cache.add("a")
        cache.add("b")
        packages, alone = self.read(cache)
        self.assertEqual(alone, [])
        self.assertEqual(run(packages.values()).install, ["a", "b"])

    def test_one_puller_does_not_slow_the_others(self):
        cache = SystemCache()
        cache.add("opensc", MAIN_PPA)
        for number in range(399):
            cache.add(f"p{number:03d}")
        cache.add("openssl-tools", Depends=(("opensc", "2"),))
        packages, alone = self.read(cache)
        self.assertEqual(alone, ["openssl-tools"])
        result = run(packages.values(), max_packages=1000)
        self.assertEqual(len(result.install), 399)
        self.assertEqual(result.skipped, {"opensc": CARAMOS_PPA, "openssl-tools": WOULD_REMOVE})

    def test_the_ppas_packages_are_never_checked(self):
        # The PPA's own packages need each other too (opensc and opensc-pkcs11).
        cache = SystemCache()
        cache.add("opensc", MAIN_PPA, Depends=(("opensc-pkcs11", "2"),))
        cache.add("opensc-pkcs11", MAIN_PPA)
        cache.add("openssl-tools", Depends=(("opensc", "2"),))
        packages, alone = self.read(cache)
        self.assertEqual(alone, ["openssl-tools"])
        self.assertEqual(packages["openssl-tools"].removes, ("(needs opensc, opensc-pkcs11 from the CaramOS PPA)",))

    def test_what_needs_the_puller_is_taken_out_with_it(self):
        # gui pulls the new library, which pulls the PPA's; theme does through a package that is not installed yet.
        cache = SystemCache()
        cache.add("opensc", MAIN_PPA)
        cache.add("gui", Depends=(("library", "2"),))
        cache.add("library", Depends=(("opensc", "2"),))
        cache.add("theme", Depends=(("gui-extra", "2"),))
        cache.add("gui-extra", installed=None, Depends=(("opensc", "2"),))
        cache.add("a")
        cache.add("b", Depends=(("a", "2"),))
        packages, alone = self.read(cache)
        self.assertEqual(sorted(alone), ["gui", "library", "theme"])
        self.assertEqual(run(packages.values()).install, ["a", "b"])

    def test_every_way_to_bring_a_ppa_package_in(self):
        # In noble: cloud-init Breaks python3-minimal << 3.12.3-0ubuntu2~, and APT upgrades python3-minimal for it.
        for field in ("PreDepends", "Depends", "Recommends", "Breaks", "Conflicts"):
            with self.subTest(field=field):
                cache = SystemCache()
                cache.add("xfdesktop4", MAIN_PPA)
                cache.add("thunar", **{field: (("xfdesktop4", "2"),)})
                cache.add("a")
                packages, alone = self.read(cache)
                self.assertEqual(alone, ["thunar"])
                self.assertEqual(run(packages.values()).skipped, {"xfdesktop4": CARAMOS_PPA, "thunar": WOULD_REMOVE})

    def test_the_other_packages_of_the_pullers_source_are_taken_out_too(self):
        # APT upgrades the packages of one source together: upgrading samba-libs brings libwbclient0 along.
        cache = SystemCache()
        cache.add("opensc", MAIN_PPA)
        cache.add("libwbclient0", source="samba", Depends=(("opensc", "2"),))
        cache.add("samba-libs", source="samba", Depends=(("libwbclient0", "1"),))
        cache.add("a")
        packages, alone = self.read(cache)
        self.assertEqual(sorted(alone), ["libwbclient0", "samba-libs"])
        self.assertEqual(run(packages.values()).install, ["a"])

    def test_another_conflict_still_needs_the_one_by_one_check(self):
        cache = SystemCache()
        cache.add("opensc", MAIN_PPA)
        cache.add("openssl-tools", Depends=(("opensc", "2"),))
        cache.add("a", broken=True)
        cache.add("b")
        packages, alone = self.read(cache)
        self.assertEqual(sorted(alone), ["a", "b", "openssl-tools"])
        self.assertEqual(run(packages.values()).install, ["b"])
        self.assertEqual(packages["a"].removes, (BROKEN_DEPENDENCIES,))


class DkmsInTheCacheTests(unittest.TestCase):
    """The upgrades that bring a driver which DKMS builds on this computer."""

    def cache(self):
        cache = SystemCache()
        cache.add("dkms")
        cache.add("evdi-dkms", source="evdi", Depends=(("dkms", "1"),))
        cache.add("libevdi1", source="evdi")
        cache.add("displaylink", Depends=(("evdi-dkms", "2"),))
        cache.add("bcmwl-kernel-source", Depends=(("broadcom-sta-dkms", "2"),))
        cache.add("broadcom-sta-dkms", installed=None, Depends=(("dkms", "1"),))
        cache.add("bash")
        return cache

    def test_what_builds_a_driver_is_found_also_behind_a_dependency(self):
        cache = self.cache()
        self.assertEqual(["broadcom-sta-dkms", "evdi-dkms"], system_update_apt.builds_drivers(
            cache, ["bash", "bcmwl-kernel-source", "displaylink"]))
        self.assertEqual([], system_update_apt.builds_drivers(cache, ["bash", "dkms"]))
        self.assertEqual([], cache.get_changes())

    def test_a_driver_that_stays_out_takes_out_what_brings_it(self):
        """APT upgrades the packages of one source together: libevdi1 alone would bring evdi-dkms along."""

        cache = self.cache()
        names = ["bash", "bcmwl-kernel-source", "displaylink", "evdi-dkms", "libevdi1"]
        self.assertEqual(["bash", "bcmwl-kernel-source"], system_update_apt.without(cache, names, ["evdi-dkms"]))
        self.assertEqual(["bash", "displaylink", "evdi-dkms", "libevdi1"],
                         system_update_apt.without(cache, names, ["broadcom-sta-dkms"]))
        self.assertEqual([], cache.get_changes())


class HeldInTheCacheTests(CacheTestCase):
    """build_packages() on a computer whose owner holds packages (apt-mark hold)."""

    def assert_waits(self, cache, held, install, *, alone=()):
        """held: {name: the held packages it waits for}; install: what goes in."""

        packages, checked = self.read(cache)
        self.assertEqual({name: package.needs_held for name, package in packages.items() if package.needs_held}, held)
        self.assertEqual(run(packages.values(), max_packages=1000).install, sorted(install))
        self.assertEqual(sorted(checked), sorted(alone))
        return packages

    def test_an_upgrade_that_needs_a_held_package_waits(self):
        cache = SystemCache()
        cache.add("libcurl4t64", held=True)
        cache.add("curl", Depends=(("libcurl4t64", "2"),))
        cache.add("a")
        packages = self.assert_waits(cache, {"curl": ("libcurl4t64",)}, ["a"])
        self.assertEqual(run(packages.values()).skipped, {"curl": "needs-held: libcurl4t64", "libcurl4t64": HELD})

    def test_apt_that_marks_nothing_and_says_nothing(self):
        # The upgrade of libcurl3t64-gnutls brings curl along, its source's; APT gives curl up, for the held library,
        # and marks nothing when curl itself is asked for.
        cache = SystemCache()
        cache.add("libcurl4t64", source="curl", held=True)
        cache.add("libcurl3t64-gnutls", source="curl")
        cache.add("curl", source="curl", Depends=(("libcurl4t64", "2"),))
        for name in ("libcurl3t64-gnutls", "curl"):
            cache[name].mark_install()
        self.assertEqual(([package.name for package in cache.get_changes()], cache.broken_count),
                         (["libcurl3t64-gnutls"], 0))
        cache.clear()
        self.assert_waits(cache, {"curl": ("libcurl4t64",)}, ["libcurl3t64-gnutls"])

    def test_what_a_held_application_needs_as_it_is_waits(self):
        # libcurl3t64-gnutls would go with the held curl, but APT brings libcurl4t64 along with it, and apt-get fails.
        cache = SystemCache()
        cache.add("curl", source="curl", held=True, needs_now=(("libcurl4t64", "1", "="),),
                  Depends=(("libcurl4t64", "2", "="),))
        cache.add("libcurl4t64", source="curl")
        cache.add("libcurl3t64-gnutls", source="curl")
        cache.add("a")
        self.assert_waits(cache, {"libcurl4t64": ("curl",), "libcurl3t64-gnutls": ("curl",)}, ["a"])

    def test_a_held_application_of_another_source(self):
        cache = SystemCache()
        cache.add("school", held=True, needs_now=(("libschool", "1", "="),), Depends=(("libschool", "2", "="),))
        cache.add("libschool")
        cache.add("a")
        self.assert_waits(cache, {"libschool": ("school",)}, ["a"])

    def test_several_upgrades_that_need_one_held_package(self):
        # gui does through library, theme through a package that is not installed yet, breaker as it Breaks the old one.
        cache = SystemCache()
        cache.add("held", held=True)
        cache.add("one", Depends=(("held", "2"),))
        cache.add("two", PreDepends=(("held", "2"),))
        cache.add("gui", Depends=(("library", "2"),))
        cache.add("library", Depends=(("held", "2"),))
        cache.add("theme", Depends=(("theme-extra", "2"),))
        cache.add("theme-extra", installed=None, Depends=(("held", "2"),))
        cache.add("breaker", Breaks=(("held", "2"),))
        cache.add("fine", Depends=(("held", "1"),))
        cache.add("wish", Recommends=(("held", "2"),))
        waits = ("one", "two", "gui", "library", "theme", "breaker")
        self.assert_waits(cache, {name: ("held",) for name in waits}, ["fine", "wish"])

    def test_each_upgrade_names_the_held_package_that_it_needs(self):
        cache = SystemCache()
        cache.add("held-1", held=True)
        cache.add("held-2", held=True)
        cache.add("held-3", held=True)
        cache.add("one", Depends=(("held-1", "2"),))
        cache.add("two", Depends=(("held-2", "2"),), Recommends=(("held-1", "2"),))
        cache.add("both", Depends=(("held-2", "2"), ("held-1", "2")))
        cache.add("a")
        self.assert_waits(cache, {"one": ("held-1",), "two": ("held-2",), "both": ("held-1", "held-2")}, ["a"])

    def test_a_package_on_hold_that_is_not_installed(self):
        cache = SystemCache()
        cache.add("snapd", installed=None, held=True)
        cache.add("firefox", Depends=(("snapd", "2"),))
        cache.add("a")
        self.assert_waits(cache, {"firefox": ("snapd",)}, ["a"])

    def test_a_held_ppa_package(self):
        cache = SystemCache()
        cache.add("opensc", MAIN_PPA, held=True)
        cache.add("openssl-tools", Depends=(("opensc", "2"),))
        cache.add("a")
        packages = self.assert_waits(cache, {"openssl-tools": ("opensc",)}, ["a"])
        self.assertEqual(run(packages.values()).skipped, {"opensc": CARAMOS_PPA, "openssl-tools": "needs-held: opensc"})

    def test_a_hold_and_an_upgrade_that_waits_for_the_ppa(self):
        cache = SystemCache()
        cache.add("opensc", MAIN_PPA)
        cache.add("openssl-tools", Depends=(("opensc", "2"),))
        cache.add("held", held=True)
        cache.add("one", Depends=(("held", "2"),))
        cache.add("a")
        packages = self.assert_waits(cache, {"one": ("held",)}, ["a"], alone=["openssl-tools"])
        self.assertEqual(packages["openssl-tools"].removes, ("(needs opensc from the CaramOS PPA)",))

    def test_a_package_at_its_candidate_version_is_not_held_back(self):
        cache = SystemCache()
        cache.add("held", held=True)
        cache.add("nvidia-dkms-580", installed="2", Depends=(("held", "1"),))
        cache.add("curl", installed="2", Depends=(("held", "1"),))
        cache.add("a")
        packages = self.assert_waits(cache, {}, ["a"])
        self.assertEqual(sorted(packages), ["a", "held", "nvidia-dkms-580"])
        self.assertEqual(run(packages.values()).skipped, {"held": HELD})

    def test_a_hold_does_not_slow_the_check(self):
        for needed in (False, True):
            with self.subTest(needed=needed):
                cache = SystemCache()
                cache.add("held", held=True)
                for number in range(150):
                    cache.add(f"p{number:03d}")
                    if needed:
                        cache.add(f"q{number:03d}", source="held", Depends=(("held", "2"),))
                self.assert_waits(cache, {f"q{number:03d}": ("held",) for number in range(150) if needed},
                                  [f"p{number:03d}" for number in range(150)])

    def test_a_dependency_that_no_repository_has(self):
        # No hold at all: APT marks nothing here either.
        cache = SystemCache()
        cache.add("half-published", Depends=(("vanished", "2"),))
        cache.add("a")
        packages = self.assert_waits(cache, {}, ["a"], alone=["half-published"])
        self.assertEqual(packages["half-published"].removes, (BROKEN_DEPENDENCIES,))

    def test_a_conflict_beside_a_hold_keeps_its_own_reason(self):
        cache = SystemCache()
        cache.add("held", held=True)
        cache.add("one", Depends=(("held", "2"),))
        cache.add("conflict", broken=True)
        cache.add("conflict-too", broken=True, Depends=(("held", "2"),))   # it would not go in without the hold either
        cache.add("a")
        packages = self.assert_waits(cache, {"one": ("held",)}, ["a"], alone=["conflict", "conflict-too"])
        for name in ("conflict", "conflict-too"):
            self.assertEqual(packages[name].removes, (BROKEN_DEPENDENCIES,))

    def test_a_removal_that_only_the_hold_causes(self):
        # theme does not go with the old gui, whose upgrade needs the held package: APT would remove gui.
        cache = SystemCache()
        cache.add("held", held=True)
        cache.add("theme", Breaks=(("gui", "2"),))
        cache.add("gui", Depends=(("held", "2"),))
        cache.add("a")
        self.assert_waits(cache, {"gui": ("held",), "theme": ("held",)}, ["a"])

    def test_what_brings_a_package_that_was_left_out_back_waits(self):
        # gui needs libcurl3t64-gnutls, which brings libcurl4t64 along; wish only recommends it and goes in without.
        cache = SystemCache()
        cache.add("curl", source="curl", held=True, needs_now=(("libcurl4t64", "1", "="),))
        cache.add("libcurl4t64", source="curl")
        cache.add("libcurl3t64-gnutls", source="curl")
        cache.add("gui", Depends=(("libcurl3t64-gnutls", "2"),))
        cache.add("wish", Recommends=(("libcurl4t64", "2"),))
        cache.add("a")
        waits = ("libcurl4t64", "libcurl3t64-gnutls", "gui")
        self.assert_waits(cache, {name: ("curl",) for name in waits}, ["a", "wish"])

    def test_an_upgrade_that_does_harm_through_its_source_waits(self):
        # As Mesa in noble with libdrm-amdgpu1 on hold: mesa-vdpau-drivers needs nothing new, but APT tries to bring
        # libgl1-mesa-dri along, removes what needs the old one, and only then gives libgl1-mesa-dri up. What another
        # hold leaves out does no such harm: libcurl3t64-gnutls goes in.
        cache = SystemCache()
        cache.add("libdrm-amdgpu1", held=True)
        cache.add("old-tool", installed="2", Depends=(("libgl1-mesa-dri", "1", "="),))
        cache.add("libgl1-mesa-dri", source="mesa", Depends=(("libdrm-amdgpu1", "2"),))
        cache.add("mesa-vdpau-drivers", source="mesa")
        cache.add("libcurl4t64", source="curl", held=True)
        cache.add("libcurl3t64-gnutls", source="curl")
        cache.add("curl", source="curl", Depends=(("libcurl4t64", "2"),))
        cache.add("a")
        packages = self.assert_waits(cache, {"curl": ("libcurl4t64",), "libgl1-mesa-dri": ("libdrm-amdgpu1",)},
                                     ["a", "libcurl3t64-gnutls"], alone=["libcurl3t64-gnutls", "mesa-vdpau-drivers"])
        self.assertEqual(packages["mesa-vdpau-drivers"].removes, ("old-tool",))

    def test_one_by_one_when_apt_cannot_say_what_is_in_the_way(self):
        cache = SystemCache()
        cache.add("held", source="held", held=True)
        cache.add("one", Depends=(("held", "2"),))
        cache.add("fine", source="held")   # its source is held's, but it does not need it
        cache.add("wish", Recommends=(("held", "2"),))
        cache.add("remover", Breaks=(("one", "2"),))
        with mock.patch.object(FakeResolver, "resolve_by_keep", side_effect=SystemError):
            packages = self.assert_waits(cache, {"one": ("held",)}, ["fine", "wish"],
                                         alone=["one", "fine", "wish", "remover"])
        self.assertEqual(packages["remover"].removes, ("one",))

    def test_an_upgrade_that_apt_leaves_out_for_another_is_not_planned(self):
        # Alone each of the two goes in; together APT keeps one back, and apt-get would fail with both.
        cache = SystemCache()
        cache.add("first")
        cache.add("second")
        cache.add("a")
        mark = cache["second"].mark

        def keep_first_back(by_user=False):
            cache["first"].mark_keep()
            return mark(by_user)

        cache["second"].mark = keep_first_back
        packages = self.assert_waits(cache, {}, ["a", "second"], alone=["first"])
        self.assertEqual(packages["first"].removes, ("(does not go in with the other upgrades)",))
