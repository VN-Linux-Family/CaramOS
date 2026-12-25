"""Tests for timestamp migration auto-discovery and planning."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from caramos_ota_update.ledger import applied_ids, bootstrap_ledger, load_ledger, mark_applied
from caramos_ota_update.registry import (
    MigrationRegistryError,
    discover_migrations,
    latest_legacy_release,
    resolve_plan,
    version_le,
)


class MigrationRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def write_legacy(self, folder: str, from_version: str, to_version: str) -> None:
        directory = self.root / folder
        directory.mkdir()
        (directory / "manifest.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "version": to_version,
                    "from_version": from_version,
                    "codename": "noble",
                    "channel": "stable",
                    "summary": f"Legacy {to_version}",
                }
            ),
            encoding="utf-8",
        )
        (directory / "migration.py").write_text(
            f'FROM_VERSION = "{from_version}"\n'
            f'TO_VERSION = "{to_version}"\n'
            f'DESCRIPTION = "Legacy {to_version}"\n'
            "def run(context):\n    context.log('legacy')\n",
            encoding="utf-8",
        )

    def write_timestamp(
        self,
        migration_id: str,
        extra_manifest: dict[str, object] | None = None,
        *,
        root: Path | None = None,
    ) -> None:
        directory = (root or self.root) / migration_id
        directory.mkdir()
        manifest = {
            "schema": 2,
            "codename": "noble",
            "channel": "stable",
            "summary": migration_id,
        }
        if extra_manifest:
            manifest.update(extra_manifest)
        (directory / "manifest.json").write_text(
            json.dumps(manifest),
            encoding="utf-8",
        )
        (directory / "migration.py").write_text(
            f'DESCRIPTION = "{migration_id}"\n'
            "def run(context):\n    context.log('timestamp')\n",
            encoding="utf-8",
        )

    def test_bundled_catalog_uses_schema2_timestamps_without_release(self) -> None:
        catalog = discover_migrations()
        descriptors = {item.migration_id: item for item in catalog}

        self.assertEqual(111, len(catalog))
        self.assertNotIn("v1_0_13", descriptors)
        self.assertNotIn("v1_0_14", descriptors)
        self.assertEqual("1.0.12", latest_legacy_release(catalog))

        timestamp_ids = [item.migration_id for item in catalog if not item.legacy]
        self.assertEqual(
            [
                "20260715090258_install_control_center",
                "20260803120000_apply_three_dock_taskbar",
                "20260804223346_change_default_wallpaper",
                "20260805111120_update_taskbar_pins_cleanup_desktop",
                "20260808090000_restore_power_profiles_daemon",
                "20261003210000_fix_system_file_ownership",
                "20261004120000_fix_mint_base_codename",
                "20261005110000_update_zalo_appimage",
                "20261005190000_install_grub_theme",
                "20261006090000_fix_forced_locale",
                "20261006090100_fix_lotus_boot_deadlock",
                "20261009120000_add_app_center_launcher",
                "20261010120000_remove_unused_icon_colours",
                "20261010120100_lighten_desktop_session",
                "20261012120000_add_driver_check",
                "20261012180000_add_help_applet",
                "20261014120000_stop_copyq_autostart",
                "20261016220000_translate_cinnamon_spices",
                "20261018120000_restore_taskbar_after_cinnamon_update",
                "20261018120100_update_zalo_native_calls",
                "20261022120000_start_fcitx_at_login",
                "20261105120000_keep_lotus_settings",
                "20261105120100_search_menu_while_composing",
                "20261105120200_start_menu_file_search_without_freeze",
                "20261111090000_start_menu_ctrl_scroll_icon_size",
                "20261112100000_screenshot_shortcuts",
                "20261117100000_lotus_source_amd64_only",
                "20261117100100_nemo_actions_in_menu",
                "20261117100200_daily_wallpaper",
                "20261118090000_files_new_menu",
                "20261118090100_xfce_wallpapers",
                "20261119100000_open_office_documents",
                "20261119100200_lighten_xfce_session",
                "20261120100000_clipboard_history",
                "20261120100100_taskbar_alignment",
                "20261120100200_lunar_calendar",
                "20261120100300_external_monitor_brightness",
                "20261120100400_xfce_lunar_clock",
                "20261120100500_xfce_round_menus",
                "20261120100600_round_menus",
                "20261120100700_windows_shortcuts",
                "20261122100000_carlito_font",
                "20261122100100_administrative_templates",
                "20261122100200_windows_migration_tools",
                "20261123100000_automatic_updates",
                "20261123120000_hidden_password_typing",
                "20261123120100_desktop_shortcuts_anywhere",
                "20261124100000_show_desktop_button",
                "20261124100100_xfce_super_d_super_e",
                "20261124100200_print_screen_to_clipboard",
                "20261124100300_xfce_event_sounds",
                "20261124120000_desktop_icon_labels",
                "20261124130000_install_fastfetch",
                "20261124140000_show_trash_on_desktop",
                "20261124170000_tray_icons_follow_theme",
                "20261124180000_tray_icons_keep_their_place",
                "20261125090000_fcitx5_tray_shows_input_method",
                "20261125120000_computer_lab_stays_connected",
                "20261125120100_veyon_lock_and_demo_show",
                "20261125130000_lock_screen_later",
                "20261125130100_autologin_keyring",
                "20261125130200_online_accounts_sign_in",
                "20261125130300_apps_site_install_links",
                "20261126120000_computer_lab_veyon_4_11",
                "20261126200100_xfce_notifications_bottom_right",
                "20261130120000_computer_lab_demo_main_screen",
                "20261130120100_lotus_server_without_reload",
                "20261203100000_start_menu_search",
                "20261203110000_xfce_panel_first_start",
                "20261205100000_computer_lab_veyon_4_11_6",
                "20261205100100_print_queue",
                "20261205100200_xfce_timed_screenshot",
                "20261209200000_fcitx5_no_freeze_at_theme_change",
                "20261210100000_boot_screen_khe",
                "20261210120000_nemo_menu_spaces",
                "20261210180000_vietnamese_dates_and_files_icon",
                "20261210190000_login_names_readable",
                "20261210200000_whisker_favourites_fallback",
                "20261211140000_xfce_file_dialogs_fit",
                "20261211160000_look_extension_for_everyone",
                "20261212120000_computer_lab_veyon_4_11_7",
                "20261212160000_theme_setup_first_login_only",
                "20261213170000_hide_mint_update",
                "20261213200000_xfce_windows_open_centred",
                "20261213200100_login_list_readable",
                "20261214100000_xfce_plugins_in_panel",
                "20261215100000_taskbar_apps_keep_their_room",
                "20261215100100_login_back_button_visible",
                "20261215120000_start_menu_keeps_typing",
                "20261215130000_smooth_busy_cursor",
                "20261215140000_hide_software_manager",
                "20261215150000_cinnamon_no_firmware_refresh",
                "20261215210000_lighten_cinnamon_session",
                "20261215220000_bluetooth_waits_flameshot_dbus",
                "20261216100000_invite_to_new_look",
                "20261216100100_start_menu_caramos_first",
                "20261216100200_whisker_caramos_first",
                "20261218100000_app_center_desktop_icon",
                "20261220120000_lunar_mark_orange",
                "20270105100000_hand_over_to_packages",
            ],
            timestamp_ids,
        )
        for migration_id in timestamp_ids:
            descriptor = descriptors[migration_id]
            self.assertEqual(2, descriptor.schema)
            self.assertIsNone(descriptor.release)
            self.assertFalse(descriptor.legacy)

    def test_unapplied_timestamps_run_lexically_independent_of_target(self) -> None:
        catalog = discover_migrations()
        legacy_ids = {item.migration_id for item in catalog if item.legacy}

        plan = resolve_plan(
            "1.0.12",
            target_version="1.0.13",
            applied_ids=legacy_ids,
            descriptors=catalog,
        )

        self.assertEqual("1.0.13", plan.target_version)
        self.assertEqual(
            [
                "20260715090258_install_control_center",
                "20260803120000_apply_three_dock_taskbar",
                "20260804223346_change_default_wallpaper",
                "20260805111120_update_taskbar_pins_cleanup_desktop",
                "20260808090000_restore_power_profiles_daemon",
                "20261003210000_fix_system_file_ownership",
                "20261004120000_fix_mint_base_codename",
                "20261005110000_update_zalo_appimage",
                "20261005190000_install_grub_theme",
                "20261006090000_fix_forced_locale",
                "20261006090100_fix_lotus_boot_deadlock",
                "20261009120000_add_app_center_launcher",
                "20261010120000_remove_unused_icon_colours",
                "20261010120100_lighten_desktop_session",
                "20261012120000_add_driver_check",
                "20261012180000_add_help_applet",
                "20261014120000_stop_copyq_autostart",
                "20261016220000_translate_cinnamon_spices",
                "20261018120000_restore_taskbar_after_cinnamon_update",
                "20261018120100_update_zalo_native_calls",
                "20261022120000_start_fcitx_at_login",
                "20261105120000_keep_lotus_settings",
                "20261105120100_search_menu_while_composing",
                "20261105120200_start_menu_file_search_without_freeze",
                "20261111090000_start_menu_ctrl_scroll_icon_size",
                "20261112100000_screenshot_shortcuts",
                "20261117100000_lotus_source_amd64_only",
                "20261117100100_nemo_actions_in_menu",
                "20261117100200_daily_wallpaper",
                "20261118090000_files_new_menu",
                "20261118090100_xfce_wallpapers",
                "20261119100000_open_office_documents",
                "20261119100200_lighten_xfce_session",
                "20261120100000_clipboard_history",
                "20261120100100_taskbar_alignment",
                "20261120100200_lunar_calendar",
                "20261120100300_external_monitor_brightness",
                "20261120100400_xfce_lunar_clock",
                "20261120100500_xfce_round_menus",
                "20261120100600_round_menus",
                "20261120100700_windows_shortcuts",
                "20261122100000_carlito_font",
                "20261122100100_administrative_templates",
                "20261122100200_windows_migration_tools",
                "20261123100000_automatic_updates",
                "20261123120000_hidden_password_typing",
                "20261123120100_desktop_shortcuts_anywhere",
                "20261124100000_show_desktop_button",
                "20261124100100_xfce_super_d_super_e",
                "20261124100200_print_screen_to_clipboard",
                "20261124100300_xfce_event_sounds",
                "20261124120000_desktop_icon_labels",
                "20261124130000_install_fastfetch",
                "20261124140000_show_trash_on_desktop",
                "20261124170000_tray_icons_follow_theme",
                "20261124180000_tray_icons_keep_their_place",
                "20261125090000_fcitx5_tray_shows_input_method",
                "20261125120000_computer_lab_stays_connected",
                "20261125120100_veyon_lock_and_demo_show",
                "20261125130000_lock_screen_later",
                "20261125130100_autologin_keyring",
                "20261125130200_online_accounts_sign_in",
                "20261125130300_apps_site_install_links",
                "20261126120000_computer_lab_veyon_4_11",
                "20261126200100_xfce_notifications_bottom_right",
                "20261130120000_computer_lab_demo_main_screen",
                "20261130120100_lotus_server_without_reload",
                "20261203100000_start_menu_search",
                "20261203110000_xfce_panel_first_start",
                "20261205100000_computer_lab_veyon_4_11_6",
                "20261205100100_print_queue",
                "20261205100200_xfce_timed_screenshot",
                "20261209200000_fcitx5_no_freeze_at_theme_change",
                "20261210100000_boot_screen_khe",
                "20261210120000_nemo_menu_spaces",
                "20261210180000_vietnamese_dates_and_files_icon",
                "20261210190000_login_names_readable",
                "20261210200000_whisker_favourites_fallback",
                "20261211140000_xfce_file_dialogs_fit",
                "20261211160000_look_extension_for_everyone",
                "20261212120000_computer_lab_veyon_4_11_7",
                "20261212160000_theme_setup_first_login_only",
                "20261213170000_hide_mint_update",
                "20261213200000_xfce_windows_open_centred",
                "20261213200100_login_list_readable",
                "20261214100000_xfce_plugins_in_panel",
                "20261215100000_taskbar_apps_keep_their_room",
                "20261215100100_login_back_button_visible",
                "20261215120000_start_menu_keeps_typing",
                "20261215130000_smooth_busy_cursor",
                "20261215140000_hide_software_manager",
                "20261215150000_cinnamon_no_firmware_refresh",
                "20261215210000_lighten_cinnamon_session",
                "20261215220000_bluetooth_waits_flameshot_dbus",
                "20261216100000_invite_to_new_look",
                "20261216100100_start_menu_caramos_first",
                "20261216100200_whisker_caramos_first",
                "20261218100000_app_center_desktop_icon",
                "20261220120000_lunar_mark_orange",
                "20270105100000_hand_over_to_packages",
            ],
            [item.migration_id for item in plan.migrations],
        )

    def test_applied_timestamps_do_not_run_again_even_when_target_is_newer(self) -> None:
        catalog = discover_migrations()
        legacy_ids = {item.migration_id for item in catalog if item.legacy}

        plan = resolve_plan(
            "1.0.15",
            target_version="1.0.16",
            applied_ids=legacy_ids
            | {
                "20260715090258_install_control_center",
                "20260803120000_apply_three_dock_taskbar",
                "20260804223346_change_default_wallpaper",
            },
            descriptors=catalog,
        )

        self.assertEqual(
            [
                "20260805111120_update_taskbar_pins_cleanup_desktop",
                "20260808090000_restore_power_profiles_daemon",
                "20261003210000_fix_system_file_ownership",
                "20261004120000_fix_mint_base_codename",
                "20261005110000_update_zalo_appimage",
                "20261005190000_install_grub_theme",
                "20261006090000_fix_forced_locale",
                "20261006090100_fix_lotus_boot_deadlock",
                "20261009120000_add_app_center_launcher",
                "20261010120000_remove_unused_icon_colours",
                "20261010120100_lighten_desktop_session",
                "20261012120000_add_driver_check",
                "20261012180000_add_help_applet",
                "20261014120000_stop_copyq_autostart",
                "20261016220000_translate_cinnamon_spices",
                "20261018120000_restore_taskbar_after_cinnamon_update",
                "20261018120100_update_zalo_native_calls",
                "20261022120000_start_fcitx_at_login",
                "20261105120000_keep_lotus_settings",
                "20261105120100_search_menu_while_composing",
                "20261105120200_start_menu_file_search_without_freeze",
                "20261111090000_start_menu_ctrl_scroll_icon_size",
                "20261112100000_screenshot_shortcuts",
                "20261117100000_lotus_source_amd64_only",
                "20261117100100_nemo_actions_in_menu",
                "20261117100200_daily_wallpaper",
                "20261118090000_files_new_menu",
                "20261118090100_xfce_wallpapers",
                "20261119100000_open_office_documents",
                "20261119100200_lighten_xfce_session",
                "20261120100000_clipboard_history",
                "20261120100100_taskbar_alignment",
                "20261120100200_lunar_calendar",
                "20261120100300_external_monitor_brightness",
                "20261120100400_xfce_lunar_clock",
                "20261120100500_xfce_round_menus",
                "20261120100600_round_menus",
                "20261120100700_windows_shortcuts",
                "20261122100000_carlito_font",
                "20261122100100_administrative_templates",
                "20261122100200_windows_migration_tools",
                "20261123100000_automatic_updates",
                "20261123120000_hidden_password_typing",
                "20261123120100_desktop_shortcuts_anywhere",
                "20261124100000_show_desktop_button",
                "20261124100100_xfce_super_d_super_e",
                "20261124100200_print_screen_to_clipboard",
                "20261124100300_xfce_event_sounds",
                "20261124120000_desktop_icon_labels",
                "20261124130000_install_fastfetch",
                "20261124140000_show_trash_on_desktop",
                "20261124170000_tray_icons_follow_theme",
                "20261124180000_tray_icons_keep_their_place",
                "20261125090000_fcitx5_tray_shows_input_method",
                "20261125120000_computer_lab_stays_connected",
                "20261125120100_veyon_lock_and_demo_show",
                "20261125130000_lock_screen_later",
                "20261125130100_autologin_keyring",
                "20261125130200_online_accounts_sign_in",
                "20261125130300_apps_site_install_links",
                "20261126120000_computer_lab_veyon_4_11",
                "20261126200100_xfce_notifications_bottom_right",
                "20261130120000_computer_lab_demo_main_screen",
                "20261130120100_lotus_server_without_reload",
                "20261203100000_start_menu_search",
                "20261203110000_xfce_panel_first_start",
                "20261205100000_computer_lab_veyon_4_11_6",
                "20261205100100_print_queue",
                "20261205100200_xfce_timed_screenshot",
                "20261209200000_fcitx5_no_freeze_at_theme_change",
                "20261210100000_boot_screen_khe",
                "20261210120000_nemo_menu_spaces",
                "20261210180000_vietnamese_dates_and_files_icon",
                "20261210190000_login_names_readable",
                "20261210200000_whisker_favourites_fallback",
                "20261211140000_xfce_file_dialogs_fit",
                "20261211160000_look_extension_for_everyone",
                "20261212120000_computer_lab_veyon_4_11_7",
                "20261212160000_theme_setup_first_login_only",
                "20261213170000_hide_mint_update",
                "20261213200000_xfce_windows_open_centred",
                "20261213200100_login_list_readable",
                "20261214100000_xfce_plugins_in_panel",
                "20261215100000_taskbar_apps_keep_their_room",
                "20261215100100_login_back_button_visible",
                "20261215120000_start_menu_keeps_typing",
                "20261215130000_smooth_busy_cursor",
                "20261215140000_hide_software_manager",
                "20261215150000_cinnamon_no_firmware_refresh",
                "20261215210000_lighten_cinnamon_session",
                "20261215220000_bluetooth_waits_flameshot_dbus",
                "20261216100000_invite_to_new_look",
                "20261216100100_start_menu_caramos_first",
                "20261216100200_whisker_caramos_first",
                "20261218100000_app_center_desktop_icon",
                "20261220120000_lunar_mark_orange",
                "20270105100000_hand_over_to_packages",
            ],
            [item.migration_id for item in plan.migrations],
        )

    def test_bundled_ledger_bootstrap_at_1_0_12_does_not_infer_timestamp_ids(self) -> None:
        catalog = discover_migrations()
        ledger_path = self.root / "bundled-ledger.json"

        ledger = bootstrap_ledger("1.0.12", catalog, path=ledger_path)

        self.assertEqual(
            {f"v1_0_{version}" for version in range(2, 13)},
            applied_ids(ledger),
        )
        self.assertNotIn("20260715090258_install_control_center", applied_ids(ledger))

    def test_existing_ledger_ids_leave_only_new_timestamp_pending(self) -> None:
        catalog = discover_migrations()
        pending = ["20260808090000_restore_power_profiles_daemon", "20261003210000_fix_system_file_ownership", "20261004120000_fix_mint_base_codename", "20261005110000_update_zalo_appimage", "20261005190000_install_grub_theme", "20261006090000_fix_forced_locale", "20261006090100_fix_lotus_boot_deadlock", "20261009120000_add_app_center_launcher", "20261010120000_remove_unused_icon_colours", "20261010120100_lighten_desktop_session", "20261012120000_add_driver_check", "20261012180000_add_help_applet", "20261014120000_stop_copyq_autostart"]
        applied = {item.migration_id for item in catalog if item.migration_id not in pending}

        plan = resolve_plan(
            "1.0.16",
            target_version="1.0.16.1",
            applied_ids=applied,
            descriptors=catalog,
        )

        self.assertEqual(pending, [item.migration_id for item in plan.migrations])

    def test_auto_discovers_two_timestamps_without_release(self) -> None:
        self.write_legacy("v1_0_2", "1.0.1", "1.0.2")
        self.write_timestamp("20260714090000_first_change")
        self.write_timestamp("20260714090100_second_change")

        catalog = discover_migrations(self.root)
        plan = resolve_plan(
            "1.0.2",
            target_version="1.0.2",
            applied_ids={"v1_0_2"},
            descriptors=catalog,
        )

        self.assertEqual("1.0.2", plan.target_version)
        self.assertEqual(
            ["20260714090000_first_change", "20260714090100_second_change"],
            [item.migration_id for item in plan.migrations],
        )
        self.assertTrue(all(item.release is None for item in plan.migrations))

    def test_applied_timestamp_migration_does_not_run_again(self) -> None:
        self.write_legacy("v1_0_2", "1.0.1", "1.0.2")
        self.write_timestamp("20260714090000_first_change")
        self.write_timestamp("20260714090100_second_change")
        catalog = discover_migrations(self.root)

        plan = resolve_plan(
            "1.0.3",
            target_version="1.0.3",
            applied_ids={"v1_0_2", "20260714090000_first_change"},
            descriptors=catalog,
        )

        self.assertEqual(["20260714090100_second_change"], [item.migration_id for item in plan.migrations])

    def test_applied_timestamp_migrations_keep_target_for_finalization(self) -> None:
        self.write_legacy("v1_0_2", "1.0.1", "1.0.2")
        self.write_timestamp("20260714090000_first_change")
        self.write_timestamp("20260714090100_second_change")
        catalog = discover_migrations(self.root)

        plan = resolve_plan(
            "1.0.2",
            target_version="1.0.3",
            applied_ids={
                "v1_0_2",
                "20260714090000_first_change",
                "20260714090100_second_change",
            },
            descriptors=catalog,
        )

        self.assertEqual("1.0.3", plan.target_version)
        self.assertEqual([], plan.migrations)

    def test_downgrade_target_fails_even_when_timestamps_are_pending(self) -> None:
        self.write_legacy("v1_0_2", "1.0.1", "1.0.2")
        self.write_timestamp("20260714090000_pending_fix")
        catalog = discover_migrations(self.root)

        with self.assertRaisesRegex(MigrationRegistryError, "older than installed version"):
            resolve_plan(
                "1.0.2",
                target_version="1.0.1",
                applied_ids={"v1_0_2"},
                descriptors=catalog,
            )

    def test_bootstrap_marks_only_legacy_migrations_and_timestamp_record_omits_release(self) -> None:
        self.write_legacy("v1_0_2", "1.0.1", "1.0.2")
        self.write_timestamp("20260714090000_late_fix")
        catalog = discover_migrations(self.root)
        ledger_path = self.root / "ledger.json"

        ledger = bootstrap_ledger("1.0.2", catalog, path=ledger_path)

        self.assertEqual({"v1_0_2"}, applied_ids(ledger))
        timestamp = next(item for item in catalog if not item.legacy)
        mark_applied(ledger, timestamp, path=ledger_path)
        self.assertEqual(
            {"v1_0_2", "20260714090000_late_fix"},
            applied_ids(ledger),
        )
        timestamp_record = ledger["applied_migrations"][-1]
        self.assertEqual("20260714090000_late_fix", timestamp_record["id"])
        self.assertNotIn("release", timestamp_record)

    def test_old_ledger_records_with_release_remain_readable(self) -> None:
        ledger_path = self.root / "old-ledger.json"
        ledger_path.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "applied_migrations": [
                        {
                            "id": "20260714090000_old_timestamp",
                            "release": "1.0.13",
                            "applied_at": "2026-07-14T09:00:00+00:00",
                            "source": "old",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        ledger = load_ledger(ledger_path)

        self.assertIsNotNone(ledger)
        self.assertEqual({"20260714090000_old_timestamp"}, applied_ids(ledger or {}))

    def test_invalid_directory_fails_closed(self) -> None:
        self.write_legacy("v1_0_2", "1.0.1", "1.0.2")
        invalid = self.root / "random_folder"
        invalid.mkdir()
        (invalid / "manifest.json").write_text("{}", encoding="utf-8")

        with self.assertRaisesRegex(MigrationRegistryError, "invalid directory"):
            discover_migrations(self.root)

    def test_missing_timestamp_entrypoint_fails_closed(self) -> None:
        directory = self.root / "20260714090000_missing_entrypoint"
        directory.mkdir()
        (directory / "manifest.json").write_text(
            json.dumps(
                {
                    "schema": 2,
                    "codename": "noble",
                    "channel": "stable",
                }
            ),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(MigrationRegistryError, "missing migration.py"):
            discover_migrations(self.root)

    def test_timestamp_manifest_must_not_contain_version_fields(self) -> None:
        for field in ("release", "version", "from_version", "to_version"):
            with self.subTest(field=field):
                root = self.root / field
                root.mkdir()
                self.write_timestamp(
                    "20260714090000_bad_timestamp",
                    {field: "1.0.3"},
                    root=root,
                )

                with self.assertRaisesRegex(MigrationRegistryError, f"must not contain: {field}"):
                    discover_migrations(root)

    def test_legacy_manifest_and_module_must_match(self) -> None:
        self.write_legacy("v1_0_2", "1.0.1", "1.0.2")
        module = self.root / "v1_0_2" / "migration.py"
        module.write_text(
            'FROM_VERSION = "1.0.0"\n'
            'TO_VERSION = "1.0.2"\n'
            'DESCRIPTION = "bad"\n'
            "def run(context):\n    pass\n",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(MigrationRegistryError, "FROM_VERSION mismatch"):
            discover_migrations(self.root)


if __name__ == "__main__":
    unittest.main()
