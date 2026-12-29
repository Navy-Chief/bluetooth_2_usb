# Composite appliance deployment

This guide applies to the validated Raspberry Pi OS Trixie ARM64 setup,
with the peripheral DWC2 overlay, a mounted ConfigFS gadget directory,
libcomposite loaded at boot, Ethernet management and the manually paired
peripherals. It assumes the interactive composite and headset validation
has already passed. Keep an independent host keyboard and mouse available.

## Prepare exact source and runtime wheels

Use the reviewed feature revision from the development checkout, and retain
the baseline tag. The appliance uses upstream's managed
/opt/bluetooth_2_usb location and root-owned venv. The manual checkout and
venv remain available for recovery.

The validated runtime stack is in requirements-appliance.lock. From the
clean source checkout, build a wheel for that exact source revision and
prepare its pinned dependencies. Build uses an isolated development
environment with Python build installed.

~~~bash
git status --short
git rev-parse HEAD
WHEELHOUSE=$(mktemp -d /tmp/b2u-appliance-wheels.XXXXXX)
~/.venvs/bluetooth_2_usb/bin/python -m pip wheel --no-deps \
  --wheel-dir "$WHEELHOUSE" -r requirements-appliance.lock
python -m build --wheel --outdir "$WHEELHOUSE"
(cd "$WHEELHOUSE" && sha256sum *.whl > SHA256SUMS)
~~~

Use the validated package versions of BlueZ, PipeWire, WirePlumber,
alsa-utils, and pipewire-alsa. The last package provides the explicit
PipeWire PCM adapter for the default adaptive mSBC route. Bluetooth, the
user audio services, and the headless WirePlumber seat-monitoring setup
must be in place.

If the managed install directory already exists, inspect its ownership and
working tree before modifying it. For a new installation:

~~~bash
SOURCE="$HOME/src/bluetooth_2_usb"
REVISION=$(git -C "$SOURCE" rev-parse HEAD)
sudo git -c safe.directory="$SOURCE" clone --no-local "$SOURCE" /opt/bluetooth_2_usb
sudo git -C /opt/bluetooth_2_usb checkout --detach "$REVISION"
sudo install -d -m 0755 /opt/bluetooth_2_usb/wheelhouse
sudo install -m 0644 "$WHEELHOUSE"/*.whl "$WHEELHOUSE/SHA256SUMS" /opt/bluetooth_2_usb/wheelhouse/
sudo python3 -m venv /opt/bluetooth_2_usb/venv
sudo /opt/bluetooth_2_usb/venv/bin/python -m pip install --no-index --no-deps /opt/bluetooth_2_usb/wheelhouse/*.whl
sudo /opt/bluetooth_2_usb/venv/bin/python -m pip check
~~~

Record the revision and wheel checksums. The root-owned checkout can be
updated from the authorised fork after a new local or published revision is
approved. A pinned detached checkout deliberately requires an explicit
revision update. Preserve existing work and review the upstream update
command before use.

## Configure the gadget service

The existing upstream install command normalizes boot files and refreshes
dependencies. The procedure here uses its existing service-install helpers
and prebuilt wheels to retain the already validated manual boot setup and
exact dependency versions.

~~~bash
sudo /opt/bluetooth_2_usb/venv/bin/python -c 'from bluetooth_2_usb.ops.deployment import install_service_unit, write_default_env_file, install_cli_links; install_service_unit(); write_default_env_file(); install_cli_links()'
sudo install -m 0644 /opt/bluetooth_2_usb/bluetooth_2_usb_audio@.service /etc/systemd/system/
~~~

Edit /etc/default/bluetooth_2_usb to contain the explicit paired HID
identities. Replace the example addresses with the actual paired keyboard
and mouse identities. The settings below match the manually validated
relay behavior, including disabling broad auto-discovery and grabbing.

~~~ini
B2U_AUTO=false
B2U_DEVICES='AA:BB:CC:DD:EE:01,AA:BB:CC:DD:EE:02'
B2U_GRAB=false
B2U_SHORTCUT=
B2U_DEBUG=false
B2U_UAC2=1
B2U_HEADSET_ADDRESS=AA:BB:CC:DD:EE:03
B2U_AUDIO_PROFILE=headset-head-unit
B2U_USB_VID=0x1d6b
B2U_USB_PID=0x0104
B2U_USB_MANUFACTURER=quaxalber
B2U_USB_PRODUCT=
~~~

Validate using the installed venv:

~~~bash
sudo /opt/bluetooth_2_usb/venv/bin/python -m bluetooth_2_usb.service_settings --check
sudo /opt/bluetooth_2_usb/venv/bin/python -m bluetooth_2_usb --validate-env
~~~

## USB identity

The VID and PID apply to the whole composite device. Use hexadecimal IDs
assigned or authorized for your device. The manufacturer and optional exact
product string accept 1–126 printable ASCII characters. Quote values containing
spaces. An empty B2U_USB_PRODUCT uses the original automatic product name
(including the Audio suffix in composite mode). The persistent serial remains
stable for each installation and retains the composite suffix.

For a private test appliance, pid.codes reserves VID 0x1209 / PID 0x0001 for
in-house testing only; it is not unique and must not be used for redistributed,
sold or manufactured devices. See https://pid.codes/1209/0001/ . Keep test
identities in local configuration. A VID/PID change results in new Windows
device instances; verify all HID and audio endpoints and select the new audio
endpoints when needed. Validate the settings before restarting the gadget
service. For host loopback tools, the default Linux udev rule and VID/PID
fallback match the original identifiers; for custom identifiers, use explicit
device selection and appropriate host permissions.

## Configure the unprivileged audio service

Use the dedicated user who owns the paired headset's working PipeWire and
WirePlumber session. Determine the numeric UID with id -u. Edit
/etc/default/bluetooth_2_usb with the exact paired, trusted headset
address and selected profile:

~~~ini
B2U_HEADSET_ADDRESS=AA:BB:CC:DD:EE:03
B2U_AUDIO_PROFILE=headset-head-unit
~~~

The profile above selects mSBC and the verified adaptive ALSA hybrid path.
The explicit CVSD fallback uses headset-head-unit-cvsd. All settings now
reside in the single commented /etc/default/bluetooth_2_usb file. For an
existing installation with a separate audio environment file, back up both
files and run the following using the updated installed venv before installing
the updated audio template and reloading systemd. The command retains existing
main-file settings and copies missing headset settings from the old file.

~~~bash
sudo /opt/bluetooth_2_usb/venv/bin/python -m bluetooth_2_usb.service_settings --consolidate-audio
sudo /opt/bluetooth_2_usb/venv/bin/python -m bluetooth_2_usb.service_settings --check
~~~

After confirming the consolidated configuration, archive the old audio file.

The audio instance runs as its numeric UID, requires that user's systemd
manager, waits for gadget readiness and the headset's audio endpoints, and
requests reconnect only for the selected already paired and trusted headset.
Systemd orders it after the gadget service and stops it first. The linger
setting must be enabled for the designated user so PipeWire and WirePlumber
can start prior to any interactive login.

~~~bash
AUDIO_USER=pi  # Replace with the dedicated user account.
AUDIO_UID=$(id -u "$AUDIO_USER")
sudo loginctl enable-linger "$AUDIO_USER"
systemctl --user enable pipewire.service pipewire-pulse.service wireplumber.service
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/bluetooth_2_usb.service /etc/systemd/system/bluetooth_2_usb_audio@.service
sudo systemctl start bluetooth_2_usb.service
sudo systemctl start "bluetooth_2_usb_audio@${AUDIO_UID}.service"
~~~

Check unit status, user session, USB enumeration, audio route targets and
actual functionality before enabling persistent services:

~~~bash
systemctl status bluetooth_2_usb.service
systemctl status "bluetooth_2_usb_audio@${AUDIO_UID}.service"
sudo bluetooth_2_usb smoketest --verbose
wpctl status
pw-link -l
~~~

When USB, HID and audio readiness are confirmed:

~~~bash
sudo systemctl enable bluetooth_2_usb.service "bluetooth_2_usb_audio@${AUDIO_UID}.service"
sudo reboot
~~~

The audio template is wanted by the gadget service and part of its lifecycle.
After reboot verify the devices enumerate prior to SSH login and inspect unit
start timestamps and previous boot journal. Wake sleeping peripherals when
needed. Run a deliberate playback/capture check to verify actual audio flow.

## Reversible rollback

For HID-only operation edit /etc/default/bluetooth_2_usb and set
B2U_UAC2=0. Validate and restart the gadget service:

~~~bash
sudo /opt/bluetooth_2_usb/venv/bin/python -m bluetooth_2_usb.service_settings --check
sudo systemctl restart bluetooth_2_usb.service
~~~

The companion audio unit remains enabled for future use, but its startup
condition skips the audio supervisor when B2U_UAC2=0. No UAC2 function or
USB headset endpoints are presented to the host. To restore audio, set
B2U_UAC2=1 and repeat the validation and restart. The companion unit
starts automatically if it has been installed and enabled. Existing true/false
values continue to be accepted.

For complete manual rollback, disable and stop both units, remove the
explicitly installed audio template,
and use the upstream uninstall procedure for its managed service only after
reviewing the documented uninstall flow. Retain the managed checkout,
wheelhouse and development venv. Disable linger only if it was introduced
solely for this appliance and the dedicated user needs no other lingering
services. The existing boot and pairing configuration remains in place.

The lab has Wi-Fi disabled by design. Avoid using broad auto-discovery,
legacy g_audio, unrelated gadget functions or the managed debug capture
workflow while real input activity is present.

See [Phase 5 validation](composite-appliance-validation.md) for the tested
deployment revision, firmware, package inventory and acceptance results.
