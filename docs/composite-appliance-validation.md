# Phase 5 appliance validation

Validation performed 2026-12-29 on the existing Raspberry Pi OS Trixie
ARM64 Raspberry Pi 4 appliance and the Windows workstation. The deployed
source revision is 50a67a969b0aea135f8b4f3a61338771a276134e on
feat/uac2-audio. The development checkout retains the baseline tag
baseline-hid-validated and all prior commits. No remote branch was pushed.

## Firmware and installation

- Updated the default-channel EEPROM bootloader to 2026-11-17 20:39:59 UTC
  (1794947999); rpi-eeprom-update reports current equals latest. VL805
  000138c0 also reports current. Existing boot settings were retained and
  backed up by the firmware updater. Throttling was 0x0 after reboot.
- Used existing upstream service installation helpers with the separate
  root-owned /opt/bluetooth_2_usb checkout and venv. Retained the manual
  development checkout, boot overlay, module loading configuration and
  pairing state.
- Built the project wheel from the committed clean source and 23 locked
  runtime dependency wheels. All 24 SHA256 checks passed, and the new
  offline venv passed pip check. The deployed wheelhouse and SHA256SUMS
  are retained under /opt/bluetooth_2_usb/wheelhouse.
- Runtime packages: BlueZ 5.82-1.1+rpt3, PipeWire and pipewire-alsa
  1.4.2-1+rpt5, WirePlumber 0.5.8-2, alsa-utils 1.2.14-1+rpt1.
  No whole-system upgrade performed.
- 470 unit tests passed in 15.683 seconds. Black checks for the seven
  changed Python files, Ruff repository check, yamllint and git diff
  --check passed. systemd-analyze verify and service environment
  validation passed.

## T09 — unattended boot and basic functionality

PASS on existing Pi. First started both services interactively after
the prior composite acceptance. The gadget service runs as root; audio
supervisor and both alsaloop processes run as UID 1000. Enabled linger
and the two units after confirming gadget enumeration and audio links.

An ordered stop of the main service at Pi-local 12:06:54 stopped the
audio instance first, then the gadget service. Both units were inactive,
UDC state was not attached, and ConfigFS gadget root was empty. Restart
with the audio instance enabled restored both units; the managed smoke
test passed.

During the controlled reboot Windows observed the USB device removed at
12:07:21 and re-enumerated at 12:08:02 (Windows clock). No SSH connection
was initiated until after the Windows observation. Pi-local journal:
gadget service active 12:07:17; lingering systemd-user manager and audio
service active 12:07:21; first SSH authentication 12:07:32. Session 1 was
the noninteractive systemd-user manager. Both active endpoint names and
all seven USB/HID-related entries plus the three audio entries reported
OK, including HID Keyboard Device, HID-compliant mouse, HID-compliant
consumer control device, USB Headset, Speakers (USB Headset), and
Microphone (USB Headset). Post-boot smoke test passed with a warning for
sleeping HID peripherals. Three paired devices were retained.

The headset initially disconnected at reboot, then reconnected after
the supervisor requested the configured paired headset. All three
peripherals connected after being woken. Two 30-second duplex Windows
tests explicitly targeted USB Headset, with a generated 440 Hz tone and
frame counts only; transient microphone buffers were discarded and
no speech or audio payload was retained. Each completed 1,440,000
render and 1,440,000 capture frames at 48 kHz. Both gadget PCM streams
were RUNNING; PipeWire links were active and the Bluetooth input and
output node codec was msbc. One render underrun at each start and one
at the end of the second test were logged; no recurring underruns
during steady playback or controller hardware errors were observed.
The owner confirmed audible continuous tone with no skips, correct
keyboard and mouse operation, and correct microphone behavior.

Warnings: RTKit service absent and alsaloop round-robin scheduler
priority request denied; non-root routes remained functional. Final
smoke test at 12:12:32 passed (four relayable input nodes, three paired
Bluetooth devices); both services active with zero restarts.

## T10 — pinned installation and rollback

PASS on existing Pi. The installed revision and offline wheelhouse
were verified; all 24 hashes and pip check passed again after the
rollback test. Disabled and stopped audio instance, changed B2U_UAC2
to false, restarted gadget service, confirmed UDC configured with
three HID functions and no UAC2 function. Windows enumerated seven
USB/HID entries with OK status and no USB Headset endpoints. Restored
B2U_UAC2=true, enabled audio instance and restarted gadget service.
The composite functions re-enumerated and both services were active
and enabled. The owner completed the subsequent physical test.
This validates the documented deployment and HID-only rollback on
the existing Pi. A separate fresh-image installation was not run.

## Resource observations

Prior idle/HID-only/composite resource comparisons are in
[composite-validation.md](composite-validation.md). The final managed
composite sample at 12:12:32 showed 282 MiB memory used, zero swap,
45.7 C, throttled=0x0, HID runtime RSS 33,640 KiB, audio supervisor
21,128 KiB, PipeWire 15,492 KiB, WirePlumber 23,072 KiB and alsaloop
8,228 + 8,560 KiB. Lifetime CPU percentages of one core were 0.9
(HID), 2.3 (audio supervisor), 49.9 (render alsaloop), 2.3 (mic
alsaloop), 0.3 (PipeWire) and 1.8 (WirePlumber). The render route's
CPU cost includes idle waiting and playback over its entire lifetime;
it is not a steady-state benchmark. No thermal or swap issue observed.

The deployed appliance is left enabled in composite mSBC mode, with
CVSD available as the documented fallback. The local development
history and retained wheelhouse provide the reproducible deployment
record. See [composite-appliance.md](composite-appliance.md) for the
procedure.
