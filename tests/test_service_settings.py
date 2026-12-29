import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from bluetooth_2_usb import service_settings
from bluetooth_2_usb.args import CustomArgumentParser
from bluetooth_2_usb.service_settings import (
    ServiceSettings,
    ServiceSettingsError,
    build_runtime_argv,
    build_runtime_shell_command,
    canonicalize_service_settings_bools,
    load_service_settings,
    normalize_service_settings_file,
)


class ServiceSettingsTest(unittest.TestCase):
    def test_loads_structured_runtime_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text(
                "\n".join(
                    [
                        "B2U_AUTO=0",
                        "B2U_GRAB=1",
                        "B2U_SHORTCUT=CTRL+SHIFT+F12",
                        "B2U_DEBUG=1",
                        "B2U_DEVICES='mouse, keyboard'",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            settings = load_service_settings(env_file)

        self.assertFalse(settings.auto)
        self.assertTrue(settings.grab)
        self.assertTrue(settings.debug)
        self.assertEqual(settings.devices, ["mouse", "keyboard"])

    def test_loads_multiple_boolean_spellings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text(
                "\n".join(
                    ["B2U_AUTO=false", "B2U_GRAB=yes", "B2U_SHORTCUT=CTRL+SHIFT+F12", "B2U_DEBUG=no", "B2U_DEVICES="]
                )
                + "\n",
                encoding="utf-8",
            )

            settings = load_service_settings(env_file)

        self.assertFalse(settings.auto)
        self.assertTrue(settings.grab)
        self.assertFalse(settings.debug)

    def test_unknown_key_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text("NOPE=1\n", encoding="utf-8")

            with self.assertRaises(ServiceSettingsError):
                load_service_settings(env_file)

    def test_malformed_devices_value_is_rejected_as_service_settings_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text("B2U_DEVICES=', ,'\n", encoding="utf-8")

            with self.assertRaisesRegex(ServiceSettingsError, "Invalid device filter list"):
                load_service_settings(env_file)

    def test_normalize_service_settings_renames_legacy_device_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text("# Settings\nB2U_DEVICE_IDS='keyboard, mouse'\n", encoding="utf-8")

            changed = normalize_service_settings_file(env_file)
            settings = load_service_settings(env_file)
            migrated_text = env_file.read_text(encoding="utf-8")

        self.assertTrue(changed)
        self.assertEqual(settings.devices, ["keyboard", "mouse"])
        self.assertEqual(migrated_text, "# Settings\nB2U_DEVICES='keyboard, mouse'\n")

    def test_normalize_service_settings_drops_legacy_device_ids_when_devices_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text("B2U_DEVICE_IDS=keyboard\nB2U_DEVICES=mouse\n", encoding="utf-8")

            changed = normalize_service_settings_file(env_file)
            settings = load_service_settings(env_file)
            migrated_text = env_file.read_text(encoding="utf-8")

        self.assertTrue(changed)
        self.assertEqual(settings.devices, ["mouse"])
        self.assertEqual(migrated_text, "B2U_DEVICES=mouse\n")

    def test_normalize_service_settings_renames_legacy_device_ids_when_devices_blank(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text("B2U_DEVICES=\nB2U_DEVICE_IDS='keyboard, mouse'\n", encoding="utf-8")

            changed = normalize_service_settings_file(env_file)
            settings = load_service_settings(env_file)
            migrated_text = env_file.read_text(encoding="utf-8")

        self.assertTrue(changed)
        self.assertEqual(settings.devices, ["keyboard", "mouse"])
        self.assertEqual(migrated_text, "B2U_DEVICES='keyboard, mouse'\n")

    def test_normalize_service_settings_uses_later_non_empty_legacy_device_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text("B2U_DEVICE_IDS=\nB2U_DEVICE_IDS='keyboard, mouse'\n", encoding="utf-8")

            changed = normalize_service_settings_file(env_file)
            settings = load_service_settings(env_file)
            migrated_text = env_file.read_text(encoding="utf-8")

        self.assertTrue(changed)
        self.assertEqual(settings.devices, ["keyboard", "mouse"])
        self.assertEqual(migrated_text, "B2U_DEVICES='keyboard, mouse'\n")

    def test_normalize_service_settings_renames_old_auto_and_shortcut_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text(
                "B2U_AUTO_DISCOVER=true\nB2U_INTERRUPT_SHORTCUT='CTRL + SHIFT + F12'\n", encoding="utf-8"
            )

            changed = normalize_service_settings_file(env_file)
            settings = load_service_settings(env_file)
            migrated_text = env_file.read_text(encoding="utf-8")

        self.assertTrue(changed)
        self.assertTrue(settings.auto)
        self.assertEqual(settings.shortcut, "CTRL + SHIFT + F12")
        self.assertEqual(migrated_text, "B2U_AUTO=true\nB2U_SHORTCUT='CTRL + SHIFT + F12'\n")

    def test_normalize_service_settings_renames_legacy_grab_devices(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text("B2U_GRAB_DEVICES=false\n", encoding="utf-8")

            changed = normalize_service_settings_file(env_file)
            settings = load_service_settings(env_file)
            migrated_text = env_file.read_text(encoding="utf-8")

        self.assertTrue(changed)
        self.assertFalse(settings.grab)
        self.assertEqual(migrated_text, "B2U_GRAB=false\n")

    def test_normalize_service_settings_removes_removed_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text(
                "B2U_USB_SERIAL=b2u-test\nB2U_USB_PRODUCT_SUFFIX=pi0w\nB2U_UDC_PATH=/tmp/udc\nB2U_AUTO=true\n",
                encoding="utf-8",
            )

            changed = normalize_service_settings_file(env_file)
            settings = load_service_settings(env_file)
            migrated_text = env_file.read_text(encoding="utf-8")

        self.assertTrue(changed)
        self.assertTrue(settings.auto)
        self.assertEqual(migrated_text, "B2U_AUTO=true\n")

    def test_builds_runtime_argv_and_shell_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text(
                "\n".join(
                    ["B2U_AUTO=1", "B2U_GRAB=1", "B2U_SHORTCUT=CTRL+SHIFT+F12", "B2U_DEBUG=0", "B2U_DEVICES='MX Keys'"]
                )
                + "\n",
                encoding="utf-8",
            )

            settings = load_service_settings(env_file)
            argv = build_runtime_argv(settings, append_debug=True)
            command = build_runtime_shell_command("python -m bluetooth_2_usb", settings=settings, append_debug=True)

        self.assertIn("--auto", argv)
        self.assertIn("--grab", argv)
        self.assertIn("--debug", argv)
        self.assertIn("'MX Keys'", command)

    def test_unknown_runtime_setting_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text("B2U_UNKNOWN_SETTING=1\n", encoding="utf-8")

            with self.assertRaises(ServiceSettingsError):
                load_service_settings(env_file)

    def test_default_runtime_argv_matches_default_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "missing"

            settings = load_service_settings(env_file)
            argv = build_runtime_argv(settings)

        self.assertEqual(argv, ["--auto", "--grab", "--shortcut", "CTRL+SHIFT+F12"])

    def test_generated_runtime_argv_is_accepted_by_runtime_parser(self) -> None:
        settings = ServiceSettings(
            auto=True, devices=["MX Keys", "/dev/input/event3"], grab=True, shortcut="CTRL+SHIFT+F12", debug=True
        )
        argv = build_runtime_argv(settings)

        parsed = CustomArgumentParser().parse_args(argv)

        self.assertTrue(parsed.auto)
        self.assertEqual(parsed.devices, ["MX Keys", "/dev/input/event3"])

    def test_canonicalize_service_settings_quotes_shortcut_when_needed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text("\n".join(["B2U_SHORTCUT='CTRL + SHIFT + F12'"]) + "\n", encoding="utf-8")

            changed = canonicalize_service_settings_bools(env_file)

            self.assertTrue(changed)
            self.assertIn("B2U_SHORTCUT='CTRL + SHIFT + F12'", env_file.read_text(encoding="utf-8"))

    def test_canonicalize_service_settings_bools_rewrites_bool_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text(
                "\n".join(
                    [
                        "# Managed runtime settings",
                        "B2U_AUTO=1",
                        "",
                        "B2U_GRAB=yes",
                        "B2U_DEBUG=0",
                        "B2U_DEVICES='MX Keys'",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            changed = canonicalize_service_settings_bools(env_file)

            self.assertTrue(changed)
            self.assertEqual(
                env_file.read_text(encoding="utf-8"),
                "\n".join(
                    [
                        "# Managed runtime settings",
                        "B2U_AUTO=true",
                        "",
                        "B2U_GRAB=true",
                        "B2U_DEBUG=false",
                        "B2U_DEVICES='MX Keys'",
                        "B2U_SHORTCUT=CTRL+SHIFT+F12",
                        "B2U_UAC2=0",
                        "B2U_HEADSET_ADDRESS=",
                        "B2U_AUDIO_PROFILE=headset-head-unit",
                        "B2U_USB_VID=0x1d6b",
                        "B2U_USB_PID=0x0104",
                        "B2U_USB_MANUFACTURER=quaxalber",
                        "B2U_USB_PRODUCT=",
                    ]
                )
                + "\n",
            )

    def test_canonicalize_service_settings_bools_preserves_canonical_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text(
                "\n".join(
                    [
                        "B2U_AUTO=true",
                        "B2U_DEVICES=",
                        "B2U_GRAB=true",
                        "B2U_SHORTCUT=CTRL+SHIFT+F12",
                        "B2U_DEBUG=false",
                        "B2U_UAC2=0",
                        "B2U_HEADSET_ADDRESS=",
                        "B2U_AUDIO_PROFILE=headset-head-unit",
                        "B2U_USB_VID=0x1d6b",
                        "B2U_USB_PID=0x0104",
                        "B2U_USB_MANUFACTURER=quaxalber",
                        "B2U_USB_PRODUCT=",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            changed = canonicalize_service_settings_bools(env_file)

        self.assertFalse(changed)

    def test_check_does_not_normalize_service_settings_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            original_text = "B2U_AUTO=1\n"
            env_file.write_text(original_text, encoding="utf-8")

            with patch.object(service_settings, "DEFAULT_ENV_FILE", env_file):
                self.assertEqual(service_settings.main(["--check"]), 0)

            self.assertEqual(env_file.read_text(encoding="utf-8"), original_text)

    def test_print_summary_json_does_not_normalize_service_settings_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            original_text = "B2U_AUTO=1\n"
            env_file.write_text(original_text, encoding="utf-8")
            stdout = io.StringIO()

            with patch.object(service_settings, "DEFAULT_ENV_FILE", env_file), redirect_stdout(stdout):
                self.assertEqual(service_settings.main(["--print-summary-json"]), 0)

            self.assertEqual(env_file.read_text(encoding="utf-8"), original_text)

    def test_print_shell_command_does_not_normalize_service_settings_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            original_text = "B2U_AUTO=1\n"
            env_file.write_text(original_text, encoding="utf-8")
            stdout = io.StringIO()

            with patch.object(service_settings, "DEFAULT_ENV_FILE", env_file), redirect_stdout(stdout):
                self.assertEqual(service_settings.main(["--print-shell-command"]), 0)

            self.assertEqual(env_file.read_text(encoding="utf-8"), original_text)

    def test_canonicalize_bools_normalizes_service_settings_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text("B2U_AUTO_DISCOVER=1\n", encoding="utf-8")

            with patch.object(service_settings, "DEFAULT_ENV_FILE", env_file):
                self.assertEqual(service_settings.main(["--canonicalize-bools"]), 0)

            self.assertEqual(
                env_file.read_text(encoding="utf-8"),
                "\n".join(
                    [
                        "B2U_AUTO=true",
                        "B2U_DEVICES=",
                        "B2U_GRAB=true",
                        "B2U_SHORTCUT=CTRL+SHIFT+F12",
                        "B2U_DEBUG=false",
                        "B2U_UAC2=0",
                        "B2U_HEADSET_ADDRESS=",
                        "B2U_AUDIO_PROFILE=headset-head-unit",
                        "B2U_USB_VID=0x1d6b",
                        "B2U_USB_PID=0x0104",
                        "B2U_USB_MANUFACTURER=quaxalber",
                        "B2U_USB_PRODUCT=",
                    ]
                )
                + "\n",
            )

    def test_optional_uac2_setting_defaults_off_and_builds_runtime_flag(self) -> None:
        self.assertNotIn("--uac2", build_runtime_argv(ServiceSettings()))
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text("B2U_UAC2=true\n", encoding="utf-8")
            settings = load_service_settings(env_file)
            self.assertTrue(settings.uac2)
            self.assertIn("--uac2", build_runtime_argv(settings))

    def test_custom_usb_settings_flow_to_runtime(self) -> None:
        from bluetooth_2_usb.args import parse_args
        from bluetooth_2_usb.runtime.config import runtime_config_from_args

        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            env_file.write_text(
                "B2U_USB_VID=0x1209\nB2U_USB_PID=0001\nB2U_USB_MANUFACTURER='Generic Devices'\n"
                "B2U_USB_PRODUCT='USB Composite Device'\n",
                encoding="utf-8",
            )
            settings = load_service_settings(env_file)
            config = runtime_config_from_args(parse_args(build_runtime_argv(settings)))
            self.assertEqual((config.usb_vid, config.usb_pid), (0x1209, 1))
            self.assertEqual(config.usb_manufacturer, "Generic Devices")
            self.assertEqual(config.usb_product, "USB Composite Device")
            canonicalize_service_settings_bools(env_file)
            self.assertEqual(load_service_settings(env_file), settings)

    def test_invalid_usb_settings_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            for assignment in ("B2U_USB_VID=0x10000", "B2U_USB_PID=xyz", "B2U_USB_VID=0", "B2U_USB_MANUFACTURER="):
                with self.subTest(assignment=assignment):
                    env_file.write_text(assignment + "\n", encoding="utf-8")
                    with self.assertRaises(ServiceSettingsError):
                        load_service_settings(env_file)

    def test_audio_switch_controls_runtime_and_service_condition(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / "bluetooth_2_usb"
            with patch.object(service_settings, "DEFAULT_ENV_FILE", env_file):
                self.assertEqual(service_settings.main(["--audio-enabled"]), 1)
                for value, expected in (("1", 0), ("0", 1), ("true", 0), ("false", 1)):
                    with self.subTest(value=value):
                        env_file.write_text(
                            f"B2U_UAC2={value}\nB2U_HEADSET_ADDRESS=AA:BB:CC:DD:EE:03\n", encoding="utf-8"
                        )
                        self.assertEqual(service_settings.main(["--audio-enabled"]), expected)
                        settings = load_service_settings(env_file)
                        self.assertEqual("--uac2" in build_runtime_argv(settings), expected == 0)
                        canonicalize_service_settings_bools(env_file)
                        self.assertIn(f"B2U_UAC2={1 if expected == 0 else 0}\n", env_file.read_text())
                env_file.write_text("B2U_UAC2=invalid\n", encoding="utf-8")
                self.assertEqual(service_settings.main(["--audio-enabled"]), 255)

    def test_consolidation_preserves_values_and_comments(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env = Path(tmpdir) / "bluetooth_2_usb"
            legacy = Path(tmpdir) / "bluetooth_2_usb_audio"
            env.write_text("B2U_UAC2=1\nB2U_GRAB=false\nB2U_USB_PRODUCT='USB Composite Device'\n")
            legacy.write_text("B2U_HEADSET_ADDRESS=aa:bb:cc:dd:ee:03\nB2U_AUDIO_PROFILE=headset-head-unit-cvsd\n")
            self.assertTrue(service_settings.consolidate_audio_settings(env))
            settings = load_service_settings(env)
            self.assertEqual(settings.headset_address, "AA:BB:CC:DD:EE:03")
            self.assertEqual(settings.audio_profile, "headset-head-unit-cvsd")
            self.assertTrue(settings.uac2)
            self.assertFalse(settings.grab)
            self.assertEqual(settings.usb_product, "USB Composite Device")
            text = env.read_text()
            self.assertIn("# --- Headset audio ---", text)
            self.assertFalse(canonicalize_service_settings_bools(env))
            legacy.write_text("B2U_HEADSET_ADDRESS=AA:BB:CC:DD:EE:99\n")
            self.assertFalse(service_settings.consolidate_audio_settings(env))
            self.assertEqual(env.read_text(), text)

    def test_headset_validation_and_missing_managed_address(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env = Path(tmpdir) / "bluetooth_2_usb"
            env.write_text("B2U_HEADSET_ADDRESS=not-a-mac\n")
            with self.assertRaises(ServiceSettingsError):
                load_service_settings(env)
            env.write_text("B2U_UAC2=1\n")
            with patch.object(service_settings, "DEFAULT_ENV_FILE", env):
                self.assertEqual(service_settings.main(["--audio-enabled"]), 255)
