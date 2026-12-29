from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .gadgets.identity import (
    USB_GADGET_PID_COMBO,
    USB_GADGET_VID_LINUX,
    USB_MANUFACTURER,
    parse_usb_id,
    usb_configfs_hex_u16,
    validate_usb_string,
)
from .inputs.filter import parse_devices

DEFAULT_ENV_FILE = Path("/etc/default/bluetooth_2_usb")
BOOL_KEYS = {"B2U_AUTO", "B2U_GRAB", "B2U_DEBUG", "B2U_UAC2"}
USB_KEYS = ("B2U_USB_VID", "B2U_USB_PID", "B2U_USB_MANUFACTURER", "B2U_USB_PRODUCT")
AUDIO_KEYS = ("B2U_HEADSET_ADDRESS", "B2U_AUDIO_PROFILE")
DEFAULT_AUDIO_PROFILE = "headset-head-unit"
RUNTIME_ENV_KEY_ORDER = (
    "B2U_AUTO",
    "B2U_DEVICES",
    "B2U_GRAB",
    "B2U_SHORTCUT",
    "B2U_DEBUG",
    "B2U_UAC2",
    *AUDIO_KEYS,
    *USB_KEYS,
)
ALLOWED_KEYS = set(RUNTIME_ENV_KEY_ORDER)


class ServiceSettingsError(ValueError):
    pass


@dataclass(slots=True)
class ServiceSettings:
    auto: bool = True
    devices: list[str] = field(default_factory=list)
    grab: bool = True
    shortcut: str = "CTRL+SHIFT+F12"
    debug: bool = False
    uac2: bool = False
    headset_address: str = ""
    audio_profile: str = DEFAULT_AUDIO_PROFILE
    usb_vid: int = USB_GADGET_VID_LINUX
    usb_pid: int = USB_GADGET_PID_COMBO
    usb_manufacturer: str = USB_MANUFACTURER
    usb_product: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _parse_bool(raw_value: str, key: str) -> bool:
    normalized = raw_value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ServiceSettingsError(f"Invalid boolean value for {key}: {raw_value!r}")


def _parse_value(raw_value: str) -> str:
    raw_value = raw_value.strip()
    if raw_value == "":
        return ""

    try:
        parts = shlex.split(raw_value, posix=True)
    except ValueError as exc:
        raise ServiceSettingsError(f"Invalid settings value: {raw_value!r}") from exc

    if len(parts) != 1:
        raise ServiceSettingsError(f"Expected a single settings value, got: {raw_value!r}")
    return parts[0]


def _parse_devices(raw_value: str) -> list[str]:
    if not raw_value.strip():
        return []
    try:
        return parse_devices(raw_value)
    except ValueError as exc:
        raise ServiceSettingsError(f"Invalid device filter list: {raw_value!r}") from exc


def _canonical_bool(value: bool) -> str:
    return "true" if value else "false"


def _quote_if_needed(value: str) -> str:
    return shlex.join([value]) if value else ""


def _canonical_value_for_key(key: str, settings: ServiceSettings) -> str:
    if key == "B2U_AUTO":
        return _canonical_bool(settings.auto)
    if key == "B2U_DEVICES":
        return _quote_if_needed(", ".join(settings.devices))
    if key == "B2U_GRAB":
        return _canonical_bool(settings.grab)
    if key == "B2U_SHORTCUT":
        return _quote_if_needed(settings.shortcut)
    if key == "B2U_DEBUG":
        return _canonical_bool(settings.debug)
    if key == "B2U_UAC2":
        return "1" if settings.uac2 else "0"
    if key == "B2U_HEADSET_ADDRESS":
        return _quote_if_needed(settings.headset_address)
    if key == "B2U_AUDIO_PROFILE":
        return _quote_if_needed(settings.audio_profile)
    if key == "B2U_USB_VID":
        return usb_configfs_hex_u16(settings.usb_vid)
    if key == "B2U_USB_PID":
        return usb_configfs_hex_u16(settings.usb_pid)
    if key == "B2U_USB_MANUFACTURER":
        return _quote_if_needed(settings.usb_manufacturer)
    if key == "B2U_USB_PRODUCT":
        return _quote_if_needed(settings.usb_product)
    raise ServiceSettingsError(f"Unexpected runtime settings key: {key!r}")


def load_service_settings(env_file: Path = DEFAULT_ENV_FILE) -> ServiceSettings:
    settings = ServiceSettings()
    if not env_file.exists():
        return settings

    for line_number, raw_line in enumerate(env_file.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if "=" not in raw_line:
            raise ServiceSettingsError(f"{env_file}:{line_number}: expected KEY=value, got {raw_line!r}")

        key, raw_value = raw_line.split("=", 1)
        key = key.strip()
        if key not in ALLOWED_KEYS:
            raise ServiceSettingsError(f"{env_file}:{line_number}: unexpected key {key!r} in runtime settings")

        value = _parse_value(raw_value)
        if key == "B2U_AUTO":
            settings.auto = _parse_bool(value, key)
        elif key == "B2U_GRAB":
            settings.grab = _parse_bool(value, key)
        elif key == "B2U_SHORTCUT":
            settings.shortcut = value
        elif key == "B2U_DEBUG":
            settings.debug = _parse_bool(value, key)
        elif key == "B2U_UAC2":
            settings.uac2 = _parse_bool(value, key)
        elif key == "B2U_DEVICES":
            settings.devices = _parse_devices(value)
        elif key == "B2U_HEADSET_ADDRESS":
            if value and not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", value):
                raise ServiceSettingsError("B2U_HEADSET_ADDRESS must be a Bluetooth MAC address or empty.")
            settings.headset_address = value.upper()
        elif key == "B2U_AUDIO_PROFILE":
            if not value or not value.isascii() or not value.isprintable():
                raise ServiceSettingsError("B2U_AUDIO_PROFILE must be a nonempty PipeWire profile name.")
            settings.audio_profile = value
        elif key in USB_KEYS:
            try:
                if key == "B2U_USB_VID":
                    settings.usb_vid = parse_usb_id(value)
                elif key == "B2U_USB_PID":
                    settings.usb_pid = parse_usb_id(value)
                elif key == "B2U_USB_MANUFACTURER":
                    settings.usb_manufacturer = validate_usb_string(value)
                else:
                    settings.usb_product = validate_usb_string(value) if value else ""
            except ValueError as exc:
                raise ServiceSettingsError(f"Invalid {key}: {exc}") from exc

    return settings


def render_commented_settings(settings: ServiceSettings) -> str:
    """Render the complete user-editable appliance configuration."""
    return f"""# Bluetooth-2-USB appliance configuration
# Edit values below; quote values containing spaces. Restart bluetooth_2_usb.service to apply.
# Boolean settings accept 1/0, true/false, yes/no or on/off.

# --- Keyboard, mouse and media controls ---
# Auto relay: true = all eligible inputs; false = only the listed devices.
B2U_AUTO={_canonical_value_for_key("B2U_AUTO", settings)}
# Comma-separated device MAC addresses, input paths, uniq/phys or name filters.
# Leave empty for automatic discovery when B2U_AUTO=true.
B2U_DEVICES={_canonical_value_for_key("B2U_DEVICES", settings)}
# Grab inputs: true = suppress Pi-local input; false = allow local input too.
B2U_GRAB={_canonical_value_for_key("B2U_GRAB", settings)}
# Relay pause/resume shortcut (e.g. CTRL+SHIFT+F12); empty disables it.
B2U_SHORTCUT={_canonical_value_for_key("B2U_SHORTCUT", settings)}

# --- Headset audio ---
# 1 = expose USB headset playback and capture; 0 = HID-only, no USB audio.
B2U_UAC2={_canonical_value_for_key("B2U_UAC2", settings)}
# Paired and trusted headset Bluetooth MAC (AA:BB:CC:DD:EE:FF).
# Required for the managed audio supervisor when audio is enabled.
B2U_HEADSET_ADDRESS={_canonical_value_for_key("B2U_HEADSET_ADDRESS", settings)}
# PipeWire headset profile: headset-head-unit = mSBC (preferred);
# headset-head-unit-cvsd = CVSD fallback. Use an exact supported profile name.
B2U_AUDIO_PROFILE={_canonical_value_for_key("B2U_AUDIO_PROFILE", settings)}

# --- Shared USB identity ---
# Authorized USB vendor and product IDs, hexadecimal (0x0001–0xffff).
# 0x1209:0x0001 is reserved for private testing only and is not unique.
B2U_USB_VID={_canonical_value_for_key("B2U_USB_VID", settings)}
B2U_USB_PID={_canonical_value_for_key("B2U_USB_PID", settings)}
# Manufacturer shown to the host (1–126 printable ASCII characters).
B2U_USB_MANUFACTURER={_canonical_value_for_key("B2U_USB_MANUFACTURER", settings)}
# Exact product name (1–126 printable ASCII characters); empty uses default.
B2U_USB_PRODUCT={_canonical_value_for_key("B2U_USB_PRODUCT", settings)}

# --- Diagnostics ---
# Debug logging: true = verbose diagnostic logging; false = normal logging.
B2U_DEBUG={_canonical_value_for_key("B2U_DEBUG", settings)}
"""


def consolidate_audio_settings(env_file: Path = DEFAULT_ENV_FILE) -> bool:
    """Copy missing headset settings from the old sibling file into one documented file."""
    settings = load_service_settings(env_file)
    original = env_file.read_text(encoding="utf-8") if env_file.exists() else ""
    existing_keys = {_line_key(line) for line in original.splitlines()}
    legacy_file = env_file.with_name(f"{env_file.name}_audio")
    if legacy_file.exists() and any(key not in existing_keys for key in AUDIO_KEYS):
        legacy = load_service_settings(legacy_file)
        if "B2U_HEADSET_ADDRESS" not in existing_keys:
            settings.headset_address = legacy.headset_address
        if "B2U_AUDIO_PROFILE" not in existing_keys:
            settings.audio_profile = legacy.audio_profile
    updated = render_commented_settings(settings)
    if updated == original:
        return False
    env_file.write_text(updated, encoding="utf-8")
    return True


def canonicalize_service_settings_bools(env_file: Path = DEFAULT_ENV_FILE) -> bool:
    if not env_file.exists():
        return False

    original_text = env_file.read_text(encoding="utf-8")
    settings = load_service_settings(env_file)
    # Preserve section headings, explanatory comments and existing key order.
    lines = original_text.splitlines()
    last_key_index = {key: index for index, line in enumerate(lines) if (key := _line_key(line))}
    updated_lines = []
    for index, line in enumerate(lines):
        key = _line_key(line)
        if key is None:
            updated_lines.append(line)
        elif last_key_index[key] == index:
            updated_lines.append(f"{key}={_canonical_value_for_key(key, settings)}")
    updated_lines.extend(
        f"{key}={_canonical_value_for_key(key, settings)}" for key in RUNTIME_ENV_KEY_ORDER if key not in last_key_index
    )
    updated_text = "\n".join(updated_lines)
    if original_text.endswith("\n"):
        updated_text += "\n"

    if updated_text == original_text:
        return False

    env_file.write_text(updated_text, encoding="utf-8")
    return True


def normalize_service_settings_file(env_file: Path = DEFAULT_ENV_FILE) -> bool:
    if not env_file.exists():
        return False

    original_text = env_file.read_text(encoding="utf-8")
    original_lines = original_text.splitlines()
    key_migrations = {
        "B2U_AUTO_DISCOVER": "B2U_AUTO",
        "B2U_DEVICE_IDS": "B2U_DEVICES",
        "B2U_GRAB_DEVICES": "B2U_GRAB",
        "B2U_INTERRUPT_SHORTCUT": "B2U_SHORTCUT",
    }
    removed_keys = {"B2U_LOG_PATH", "B2U_LOG_TO_FILE", "B2U_UDC_PATH", "B2U_USB_SERIAL", "B2U_USB_PRODUCT_SUFFIX"}
    target_keys = set(key_migrations.values())
    non_empty_targets = {
        key
        for key in target_keys
        if any(_line_key(line) == key and not _line_value_is_blank(line) for line in original_lines)
    }
    updated_lines: list[str] = []
    changed = False

    for line in original_lines:
        key = _line_key(line)
        if key in removed_keys:
            changed = True
            continue

        if key in target_keys:
            has_non_empty_legacy = any(
                current_target == key and _line_key(candidate) == legacy and not _line_value_is_blank(candidate)
                for legacy, current_target in key_migrations.items()
                for candidate in original_lines
            )
            if key not in non_empty_targets and has_non_empty_legacy:
                changed = True
                continue
            updated_lines.append(line)
            continue

        if key not in key_migrations:
            updated_lines.append(line)
            continue

        changed = True
        target_key = key_migrations[key]
        if target_key not in non_empty_targets:
            migrated_line = line.replace(key, target_key, 1)
            if not _line_value_is_blank(migrated_line):
                updated_lines.append(migrated_line)
                non_empty_targets.add(target_key)

    if not changed:
        return False

    updated_text = "\n".join(updated_lines)
    if original_text.endswith("\n"):
        updated_text += "\n"
    env_file.write_text(updated_text, encoding="utf-8")
    return True


def _line_key(raw_line: str) -> str | None:
    line = raw_line.strip()
    if not line or line.startswith("#") or "=" not in raw_line:
        return None
    key, _raw_value = raw_line.split("=", 1)
    return key.strip()


def _line_value_is_blank(raw_line: str) -> bool:
    _key, raw_value = raw_line.split("=", 1)
    try:
        return _parse_value(raw_value) == ""
    except ServiceSettingsError:
        return False


def build_runtime_argv(settings: ServiceSettings, *, append_debug: bool = False) -> list[str]:
    argv: list[str] = []
    if settings.auto:
        argv.append("--auto")
    if settings.devices:
        argv.extend(["--devices", ",".join(settings.devices)])
    if settings.grab:
        argv.append("--grab")
    if settings.shortcut:
        argv.extend(["--shortcut", settings.shortcut])
    if settings.uac2:
        argv.append("--uac2")
    if settings.usb_vid != USB_GADGET_VID_LINUX:
        argv.extend(["--usb-vid", usb_configfs_hex_u16(settings.usb_vid)])
    if settings.usb_pid != USB_GADGET_PID_COMBO:
        argv.extend(["--usb-pid", usb_configfs_hex_u16(settings.usb_pid)])
    if settings.usb_manufacturer != USB_MANUFACTURER:
        argv.extend(["--usb-manufacturer", settings.usb_manufacturer])
    if settings.usb_product:
        argv.extend(["--usb-product", settings.usb_product])
    if settings.debug or append_debug:
        argv.append("--debug")
    return argv


def build_runtime_shell_command(
    executable: str,
    *,
    settings: ServiceSettings | None = None,
    env_file: Path = DEFAULT_ENV_FILE,
    append_debug: bool = False,
) -> str:
    resolved_settings = load_service_settings(env_file) if settings is None else settings
    command = shlex.split(executable) + build_runtime_argv(resolved_settings, append_debug=append_debug)
    return shlex.join(command)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect bluetooth_2_usb service settings.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Validate the settings file.")
    group.add_argument("--audio-enabled", action="store_true", help="Exit successfully only when USB audio is enabled.")
    group.add_argument(
        "--consolidate-audio",
        action="store_true",
        help="Consolidate legacy headset settings and write a commented configuration.",
    )
    group.add_argument(
        "--print-shell-command", action="store_true", help="Print a shell-quoted command for the configured runtime."
    )
    group.add_argument("--print-summary-json", action="store_true", help="Print the parsed settings as JSON.")
    group.add_argument(
        "--canonicalize-bools",
        action="store_true",
        help="Rewrite boolean values in place using canonical true/false values.",
    )
    parser.add_argument(
        "--executable",
        default=f"{sys.executable} -m bluetooth_2_usb",
        help="Executable command to use with --print-shell-command.",
    )
    parser.add_argument("--append-debug", action="store_true", help="Append --debug to the generated runtime command.")
    args = parser.parse_args(argv)

    try:
        if args.consolidate_audio:
            normalize_service_settings_file(DEFAULT_ENV_FILE)
            consolidate_audio_settings(DEFAULT_ENV_FILE)
            return 0
        if args.canonicalize_bools:
            normalize_service_settings_file(DEFAULT_ENV_FILE)
            canonicalize_service_settings_bools(DEFAULT_ENV_FILE)
            return 0
        settings = load_service_settings(DEFAULT_ENV_FILE)
    except (ServiceSettingsError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 255 if args.audio_enabled else 1

    if args.audio_enabled:
        if settings.uac2 and not settings.headset_address:
            print("B2U_HEADSET_ADDRESS is required for the managed audio supervisor.", file=sys.stderr)
            return 255
        return 0 if settings.uac2 else 1
    if args.check:
        return 0
    if args.print_shell_command:
        print(
            build_runtime_shell_command(
                args.executable, settings=settings, append_debug=args.append_debug, env_file=DEFAULT_ENV_FILE
            )
        )
        return 0
    if args.print_summary_json:
        print(json.dumps(settings.to_dict(), sort_keys=True))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
