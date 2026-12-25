"""Tests for user-facing OTA notifier package normalization."""

from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest import mock

from caramos_ota.models import ReleaseInfo
from caramos_ota_notifier import state
from caramos_ota_notifier.state import change_rows, normalize_package, size_parts, update_versions


class NotifierStateTests(unittest.TestCase):
    def test_technical_pending_item_keeps_description_for_ui(self) -> None:
        package = normalize_package(
            {
                "name": "20260805111120_update_taskbar_pins_cleanup_desktop",
                "current_version": "pending",
                "available_version": None,
                "description": "Ghim ứng dụng cần thiết vào taskbar và dọn Desktop.",
                "required": True,
            }
        )

        self.assertEqual("Ghim ứng dụng cần thiết vào taskbar và dọn Desktop.", package["description"])
        self.assertEqual("pending", package["current"])

    def test_blank_display_versions_use_fallback_without_crashing(self) -> None:
        package = normalize_package(
            {
                "name": "Cập nhật taskbar CaramOS",
                "current_version": "",
                "available_version": "",
                "description": "Cập nhật bố cục taskbar.",
                "required": False,
            }
        )

        # No compiled catalog in the source tree, so the English fallback shows.
        self.assertEqual("Unknown", package["current"])
        self.assertEqual("Unknown", package["available"])
        self.assertEqual("Cập nhật bố cục taskbar.", package["description"])


class ChangeRowTests(unittest.TestCase):
    """What the update page lists; no compiled catalog in the source tree, so English shows."""

    def test_each_change_shows_its_title_and_description(self) -> None:
        info = {"packages": [{"name": "Phím tắt quen thuộc như trên Windows", "description": "Super+L khóa máy."},
                             {"name": "Các menu bo tròn góc", "description": "Các menu bo tròn góc"}]}
        self.assertEqual([("Các menu bo tròn góc", ""),
                          ("Phím tắt quen thuộc như trên Windows", "Super+L khóa máy.")], change_rows(info))

    def test_a_migration_id_is_not_shown(self) -> None:
        info = {"packages": [{"name": "20260805111120_update_taskbar_pins_cleanup_desktop",
                              "description": "Ghim ứng dụng cần thiết vào taskbar và dọn Desktop."},
                             {"name": "v1_0_12", "description": ""}, "Zalo"]}
        self.assertEqual([("Zalo", ""), ("Ghim ứng dụng cần thiết vào taskbar và dọn Desktop.", "")],
                         change_rows(info))
        self.assertEqual([("CaramOS update", "")], change_rows({"packages": [{"name": "v1_0_9"}]}))

    def test_an_update_of_the_version_number_alone_says_so_in_words(self) -> None:
        info = {"release": "1.4.1", "current_version": "1.4.0",
                "packages": [{"name": state.RELEASE_METADATA_NAME,
                              "description": "Update CaramOS release metadata to packaged target."}]}
        self.assertEqual([("Version information", "The system will record that it runs CaramOS 1.4.1.")],
                         change_rows(info))

    def test_versions_and_sizes(self) -> None:
        self.assertEqual(("1.3.11", "1.4.0"), update_versions({"current_version": "1.3.11", "release": "1.4.0"}))
        self.assertEqual(("1.0.20", "1.3.0"), update_versions({"from_version": "1.0.20", "to_version": "1.3.0"}))
        self.assertEqual(("", ""), update_versions({"current_version": "Unknown", "release": " "}))
        self.assertEqual(["CopyQ (~3 MB)", "Look (under 1 MB)", "Shortcuts (under 1 MB)"],
                         size_parts("CopyQ (~3 MB) + Look (under 1 MB) + Look (under 1 MB) + Shortcuts (under 1 MB)"))
        self.assertEqual([], size_parts(None))


class HotfixRowTests(unittest.TestCase):
    """The hotfixes an update brings, a row each with their own title and notes (release_metadata, 1.5.2.5)."""

    ENTRIES = [
        {"version": "1.5.2.5", "title": "Trung tâm cập nhật hiện ghi chú", "title_en": "The Update Center shows notes",
         "notes": ["Ghi chú 1.5.2.5"], "notes_en": ["Note 1.5.2.5"]},
        {"version": "1.5.2.4", "title": "Chữ ký số trong App Center", "title_en": "Digital signatures",
         "notes": ["Ghi chú A", "Ghi chú B"], "notes_en": ["Note A", "Note B"]},
    ]

    @staticmethod
    def rows(info, language):
        lang = "vi_VN.UTF-8" if language == "vi" else "en_US.UTF-8"
        with mock.patch.dict(os.environ, {"LANGUAGE": language, "LC_ALL": "", "LC_MESSAGES": "", "LANG": lang}):
            return change_rows(info)

    def test_a_version_only_update_shows_its_hotfixes_instead_of_version_information(self) -> None:
        info = {"release": "1.5.2.5", "current_version": "1.5.2.3",
                "packages": [{"name": state.RELEASE_METADATA_NAME,
                              "description": "Update CaramOS release metadata to packaged target."}],
                "version_entries": self.ENTRIES}
        self.assertEqual([("Trung tâm cập nhật hiện ghi chú", "Ghi chú 1.5.2.5"),
                          ("Chữ ký số trong App Center", "Ghi chú A\nGhi chú B")], self.rows(info, "vi"))
        self.assertEqual([("The Update Center shows notes", "Note 1.5.2.5"),
                          ("Digital signatures", "Note A\nNote B")], self.rows(info, "en"))

    def test_the_newest_is_on_top(self) -> None:
        # From 1.6.0 to 1.7.0.1 the oldest change stood first, and the news of 1.7.0.1 at the very end.
        info = {"release": "1.5.2.5", "current_version": "1.5.1", "version_entries": self.ENTRIES,
                "packages": [{"name": "Thay đổi cũ", "description": ""}, {"name": "Thay đổi mới", "description": ""}]}
        self.assertEqual(["Trung tâm cập nhật hiện ghi chú", "Chữ ký số trong App Center", "Thay đổi mới",
                          "Thay đổi cũ"], [title for title, _notes in self.rows(info, "vi")])

    def test_the_hotfixes_come_before_the_migrations(self) -> None:
        info = {"release": "1.5.2.5", "current_version": "1.5.2",
                "packages": [{"name": "Phòng máy: Veyon 4.11.5", "description": "Veyon được nâng lên 4.11.5.",
                              "name_en": "Computer lab: Veyon 4.11.5", "description_en": "Veyon is upgraded."}],
                "version_entries": self.ENTRIES[:1]}
        self.assertEqual([("Trung tâm cập nhật hiện ghi chú", "Ghi chú 1.5.2.5"),
                          ("Phòng máy: Veyon 4.11.5", "Veyon được nâng lên 4.11.5.")], self.rows(info, "vi"))
        self.assertEqual([("The Update Center shows notes", "Note 1.5.2.5"),
                          ("Computer lab: Veyon 4.11.5", "Veyon is upgraded.")], self.rows(info, "en"))

    def test_without_entries_or_from_an_older_state_file_nothing_changes(self) -> None:
        base = {"release": "1.4.1", "current_version": "1.4.0",
                "packages": [{"name": state.RELEASE_METADATA_NAME, "description": "x"}]}
        expected = [("Version information", "The system will record that it runs CaramOS 1.4.1.")]
        for info in (base, {**base, "version_entries": []}, {**base, "version_entries": "broken"},
                     {**base, "version_entries": [None, {"notes": ["no title"]}]}):
            with self.subTest(entries=info.get("version_entries", "absent")):
                self.assertEqual(expected, self.rows(info, "en"))

    def test_an_entry_without_english_shows_the_vietnamese_text(self) -> None:
        info = {"packages": [{"name": state.RELEASE_METADATA_NAME}],
                "version_entries": [{"title": "Tiêu đề", "notes": ["Ghi chú"]}]}
        self.assertEqual([("Tiêu đề", "Ghi chú")], self.rows(info, "en"))

    def test_the_update_center_check_carries_the_entries(self) -> None:
        release = ReleaseInfo(name="CaramOS", version="1.5.2.3", codename="noble", channel="stable")
        manifest = SimpleNamespace(release="1.5.2.5", source="", channel="stable", severity="normal", size="",
                                   size_en="", title="", summary="", title_en="", summary_en="", release_notes_vi=[],
                                   release_notes_en=[])
        plan = SimpleNamespace(migrations=[], target_version="1.5.2.5")
        history = (("1.5.2.5", "T5", "E5", ("n5",), ("e5",)), ("1.5.2.4", "T4", "E4", ("n4",), ("e4",)),
                   ("1.5.2.3", "T3", "E3", ("n3",), ("e3",)))
        from caramos_ota import manifest as manifest_module

        with mock.patch.object(state, "_read_release_info", return_value=release), \
                mock.patch.object(state, "read_no_update_status", return_value={}), \
                mock.patch.object(state, "resolve_update_plan", return_value=plan), \
                mock.patch.object(state, "manifest_for_plan", return_value=manifest), \
                mock.patch.object(manifest_module, "RELEASE_HISTORY", history):
            update_info, _status = state.resolve_available_update_now()
        self.assertEqual(["1.5.2.5", "1.5.2.4"], [entry["version"] for entry in update_info["version_entries"]])
        self.assertEqual([("E5", "e5"), ("E4", "e4")], self.rows(update_info, "en"))


class ManualCheckTests(unittest.TestCase):
    def test_changes_for_the_other_edition_are_not_listed(self) -> None:
        release = ReleaseInfo(name="CaramOS", version="1.4.0", codename="noble", channel="stable")
        cinnamon = SimpleNamespace(migration_id="20261112100000_screenshot_shortcuts", desktops=("cinnamon",),
                                   title="PrtSc", summary="", title_en="PrtSc", summary_en="")
        everywhere = SimpleNamespace(migration_id="20261119100000_open_office_documents", desktops=(),
                                     title="Office", summary="", title_en="Office", summary_en="")
        manifest = SimpleNamespace(release="1.4.0", source="", channel="stable", severity="normal", size="", size_en="",
                                   title="", summary="", title_en="", summary_en="", release_notes_vi=[],
                                   release_notes_en=[])
        # Only the other edition's changes waiting is no update (Xfce's notifications showed as one on Cinnamon up to
        # 1.5.2-0caramos7), unless the version is newer: then the version alone is the update.
        for pending, target, listed in (([cinnamon, everywhere], "1.4.0", ["Office"]), ([cinnamon], "1.4.0", None),
                                        ([cinnamon], "1.4.1", ["CaramOS release metadata"]),
                                        ([], "1.4.1", ["CaramOS release metadata"]), ([], "1.4.0", None)):
            plan = SimpleNamespace(migrations=pending, target_version=target)
            with mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "xfce"}), \
                    mock.patch.object(state, "_read_release_info", return_value=release), \
                    mock.patch.object(state, "read_no_update_status", return_value={}), \
                    mock.patch.object(state, "resolve_update_plan", return_value=plan), \
                    mock.patch.object(state, "manifest_for_plan", return_value=manifest):
                update_info, _status = state.resolve_available_update_now()
            with self.subTest(pending=[item.migration_id for item in pending], target=target):
                if listed is None:
                    self.assertIsNone(update_info)
                    continue
                self.assertEqual(listed, [package["name"] for package in update_info["packages"]])
                self.assertEqual([item.migration_id for item in pending], update_info["migration_ids"])


if __name__ == "__main__":
    unittest.main()
