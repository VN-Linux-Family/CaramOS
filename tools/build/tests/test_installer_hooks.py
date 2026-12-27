"""The hooks that Ubiquity runs in target-config: their stdout is the pipe on which the installer talks to debconf."""

import os
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[3] / "config/includes.chroot/usr/lib/ubiquity/target-config"

# The tools of the hook, as they answer on a fresh ext4 partition without a name. Each says something on stdout.
TOOLS = {
    "findmnt": "echo /dev/vda2",
    "blkid": 'case "$*" in *TYPE*) echo ext4 ;; esac',
    "e2label": "true",
    "lsblk": 'case "$*" in *PTTYPE*) echo gpt ;; *PARTLABEL*) ;; *PKNAME*) echo vda ;; *PARTN*) echo 2 ;; *TYPE*) echo part ;; esac',
    "sfdisk": "echo \"Partition name changed from '' to 'CaramOS'.\"",
}


class RootLabel(unittest.TestCase):
    def test_nothing_goes_to_the_pipe_of_debconf(self):
        # A line there together with the installer's next command: both sides waited for ever (24 December 2026).
        with tempfile.TemporaryDirectory() as folder:
            for name, body in TOOLS.items():
                tool = Path(folder, name)
                tool.write_text(f"#!/bin/sh\n{body}\n")
                tool.chmod(0o755)
            run = subprocess.run(["sh", str(HOOKS / "50caramos_root_label")], capture_output=True, text=True,
                                 env={"PATH": f"{folder}:{os.environ['PATH']}", "CARAMOS_TARGET": f"{folder}/target"})
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("name of partition 2 of /dev/vda set to CaramOS", run.stderr)
        self.assertEqual(run.stdout, "")


class Target(unittest.TestCase):
    """The hooks on a new system that is only a folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name)

    def write(self, place, text=""):
        path = self.target / place
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_hook(self, name):
        run = subprocess.run(["sh", str(HOOKS / name)], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                             env={"PATH": os.environ["PATH"], "CARAMOS_TARGET": str(self.target), "CARAMOS_CMDLINE": "/dev/null",
                                  "CARAMOS_LIB": str(HOOKS.parents[1] / "caramos")})
        self.assertEqual((run.returncode, run.stdout), (0, ""), run.stderr)

    def test_vietnamese_names_its_encoding(self):
        conf = self.write("etc/locale.conf", "LANG=vi_VN\nLANGUAGE=vi_VN:vi\n")
        locale = self.write("etc/default/locale", 'LANG="vi_VN"\nLANGUAGE="vi_VN:vi"\nLC_TIME="vi_VN"\nLC_PAPER=en_GB.UTF-8\n')
        for _ in range(2):
            self.run_hook("60caramos_language")
            self.assertEqual(locale.read_text(), 'LANG="vi_VN.UTF-8"\nLANGUAGE="vi_VN:vi"\nLC_TIME="vi_VN.UTF-8"\nLC_PAPER=en_GB.UTF-8\n')
            self.assertEqual(conf.read_text(), "LANG=vi_VN.UTF-8\nLANGUAGE=vi_VN:vi\n")

    def test_the_link_of_mint_stays_a_link(self):
        conf = self.write("etc/locale.conf", "LANG=vi_VN\n")
        (self.target / "etc/default").mkdir()
        (self.target / "etc/default/locale").symlink_to("../locale.conf")
        self.run_hook("60caramos_language")
        self.assertTrue((self.target / "etc/default/locale").is_symlink())
        self.assertEqual(conf.read_text(), "LANG=vi_VN.UTF-8\n")

    def boot(self, *versions):
        for version in versions:
            for name in ("vmlinuz", "initrd.img", "System.map", "config"):
                self.write(f"boot/{name}-{version}")

    def kernels(self):
        return sorted(p.name.partition("-")[2] for p in (self.target / "boot").glob("vmlinuz-*"))

    def test_kernels_of_the_system_before_go(self):
        # Without its modules a kernel ends in the emergency mode, and GRUB starts the newest number.
        self.boot("6.14.0-37-generic", "7.3.0-23-generic", "7.3.0-99-generic")
        self.write("boot/vmlinuz-7.3.0-23-generic.efi.signed")
        self.write("boot/grub/grubenv")
        self.write("usr/lib/modules/7.3.0-23-generic/kernel/fs/ext4.ko")
        (self.target / "boot/vmlinuz").symlink_to("vmlinuz-7.3.0-23-generic")
        (self.target / "boot/vmlinuz.old").symlink_to("vmlinuz-6.14.0-37-generic")
        self.run_hook("70caramos_old_kernels")
        self.assertEqual(sorted(p.name for p in (self.target / "boot").iterdir()),
                         ["System.map-7.3.0-23-generic", "config-7.3.0-23-generic", "grub", "initrd.img-7.3.0-23-generic", "vmlinuz",
                          "vmlinuz-7.3.0-23-generic", "vmlinuz-7.3.0-23-generic.efi.signed"])

    def test_the_only_kernels_stay(self):
        self.boot("6.14.0-37-generic")
        self.run_hook("70caramos_old_kernels")
        self.assertEqual(self.kernels(), ["6.14.0-37-generic"])

    def test_a_boot_partition_of_its_own_is_left_alone(self):
        self.boot("6.14.0-37-generic", "7.3.0-23-generic")
        self.write("usr/lib/modules/7.3.0-23-generic/kernel/fs/ext4.ko")
        findmnt = self.write("bin/findmnt", '#!/bin/sh\ncase "$*" in */boot) echo /dev/vda2 ;; *) exit 1 ;; esac\n')
        findmnt.chmod(0o755)
        with unittest.mock.patch.dict(os.environ, PATH=f"{findmnt.parent}:{os.environ['PATH']}"):
            self.run_hook("70caramos_old_kernels")
        self.assertEqual(self.kernels(), ["6.14.0-37-generic", "7.3.0-23-generic"])

    OTHERS = """cat <<'EOF'
set timeout_style=menu
if [ "$grub_platform" = "efi" ]; then
menuentry 'Windows Boot Manager (trên /dev/sda1)' --class windows --class os $menuentry_id_option 'osprober-efi-A' {
	chainloader /EFI/Microsoft/Boot/bootmgfw.efi
}
fi
menuentry 'Ubuntu 24.04 (trên /dev/sda5)' --class ubuntu {
}
EOF
"""

    def grub_entries(self):
        """What update-grub takes from /etc/grub.d: the scripts that can be executed, in their order."""
        scripts = sorted(path for path in (self.target / "etc/grub.d").iterdir() if os.access(path, os.X_OK))
        return "".join(subprocess.run([str(path)], capture_output=True, text=True, check=True).stdout for path in scripts)

    def test_the_boot_menu_says_windows(self):
        prober = self.write("etc/grub.d/30_os-prober", "#!/bin/sh\n" + self.OTHERS)
        prober.chmod(0o755)
        before = self.grub_entries()
        self.run_hook("80caramos_windows_name")
        self.assertEqual(self.grub_entries(), before.replace("'Windows Boot Manager (trên /dev/sda1)'", "'Windows'"))
        # Windows stays where GRUB has it, before the entry for the firmware's settings (30_uefi-firmware).
        names = sorted(path.name for path in (self.target / "etc/grub.d").iterdir())
        self.assertEqual(sorted([*names, "30_uefi-firmware"]), ["30_os-prober", "30_os-prober_caramos", "30_uefi-firmware"])
        # A newer GRUB brings a new 30_os-prober; dpkg keeps the mode of the old one.
        prober.write_text("#!/bin/sh\necho '# newer'\n" + self.OTHERS)
        self.assertIn("# newer\n", self.grub_entries())
        self.assertIn("menuentry 'Windows' --class windows", self.grub_entries())
        # Somebody wants GRUB's own entries again: no entry twice.
        prober.chmod(0o755)
        self.assertEqual(self.grub_entries().count("chainloader"), 1)

    def test_two_windows_in_the_boot_menu_stay_apart(self):
        prober = self.write("etc/grub.d/30_os-prober", "#!/bin/sh\n" + self.OTHERS + self.OTHERS.replace("sda", "sdb"))
        prober.chmod(0o755)
        self.run_hook("80caramos_windows_name")
        self.assertIn("menuentry 'Windows (trên /dev/sda1)' ", self.grub_entries())
        self.assertIn("menuentry 'Windows (trên /dev/sdb1)' ", self.grub_entries())

    def test_a_windows_beside_the_one_with_bitlocker_says_where_it_is(self):
        # caramos-branding's own script writes "Windows" for the one with BitLocker, and GRUB's script the other one.
        self.write("etc/grub.d/30_os-prober", "#!/bin/sh\n" + self.OTHERS).chmod(0o755)
        self.run_hook("80caramos_windows_name")
        with unittest.mock.patch.dict(os.environ, CARAMOS_WINDOWS="1E9B-D545|x|/dev/sdb1|one"):
            self.assertIn("menuentry 'Windows (trên /dev/sda1)' ", self.grub_entries())

    def test_a_system_without_os_prober_keeps_its_boot_menu(self):
        (self.target / "etc/grub.d").mkdir(parents=True)
        self.run_hook("80caramos_windows_name")
        self.assertEqual(list((self.target / "etc/grub.d").iterdir()), [])

    def test_nothing_of_the_installer_is_left(self):
        for place in ("usr/lib/ubiquity/target-config/90caramos_leftovers", "usr/share/ubiquity-slideshow/slides/vi/welcome.html",
                      "usr/share/applications/firefox.desktop"):
            self.write(place)
        (self.target / "cdrom").mkdir()
        self.run_hook("90caramos_leftovers")
        self.assertEqual(sorted(str(p.relative_to(self.target)) for p in self.target.rglob("*") if p.is_file()),
                         ["usr/share/applications/firefox.desktop"])
        self.assertFalse((self.target / "cdrom").exists() or (self.target / "usr/lib/ubiquity").exists())

    def test_a_folder_that_somebody_uses_stays(self):
        self.write("usr/lib/ubiquity/target-config/of-another")
        self.write("cdrom/README.diskdefines")
        self.run_hook("90caramos_leftovers")
        self.assertTrue((self.target / "usr/lib/ubiquity/target-config/of-another").exists())
        self.assertTrue((self.target / "cdrom/README.diskdefines").exists())


if __name__ == "__main__":
    unittest.main()
