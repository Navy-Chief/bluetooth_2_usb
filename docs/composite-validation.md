# Composite bridge interactive validation

Date: 2026-12-29 (Pi local time, UTC-05:00).

Scope: manually launched HID and UAC2 gadget with transient user-session
PipeWire audio routing. Appliance deployment and release acceptance are pending.

## Baseline

- Raspberry Pi 4 Model B Rev 1.5, 8 GB.
- Raspberry Pi OS Lite ARM64, Debian 13.8 Trixie.
- Kernel 6.18.65+rpt-rpi-v8; Python 3.13.5.
- BlueZ 5.82-1.1+rpt3; PipeWire 1.4.2-1+rpt5; WirePlumber 0.5.8-2;
  ALSA utilities 1.2.14-1+rpt1.
- DWC2 UDC fe980000.usb; Ethernet management; Wi-Fi disabled.
- Upstream baseline d93ebaeaa78fd94ee3175ee61c469b4ca5c00954, tagged
  baseline-hid-validated. Work on feat/uac2-audio.
- Existing runtime venv reused. `pip check` reported no broken requirements.

## Acceptance evidence

| ID | Result | Evidence |
|---|---|---|
| T01 | Pass | Baseline 451 tests from handoff; final 461 tests in 15.650 s, exit 0. HID-only default enumerates at high speed and exposes all three HID functions. |
| T02 | Pass | Composite UDC configured at high speed; three HID functions and one UAC2 function; all expected Windows devices report OK with Microsoft drivers. |
| T03 | Pass, operator | Keyboard, modifiers, supported media keys, mouse movement, clicks, vertical/horizontal scrolling and supported extra buttons reported working as expected. |
| T04 | Pass, CVSD | Operator heard Windows USB playback in headset and observed mic meter response; verified Windows direct headset Bluetooth endpoint was disconnected. Pi directly rendered CVSD tone. mSBC render test silent. |
| T05 | Pass, 300.1 s transport | Both USB PCM hardware counters progressed continuously from 10:37:04 to 10:42:04. Initial 60 s achieved at 10:38:04. Operator confirmed functionality before taking headset off for the remaining endurance interval. No incremental PipeWire error count or matching kernel I/O error during observed interval. Proposed 30-minute test not performed. |
| T06 | Pass for format, codec, counters and resources | USB S16_LE 48 kHz, mono host playback and stereo host mic; HFP CVSD S16_LE mono 8 kHz, PipeWire resamples. One startup error count on mic loopback remained at 1 during observed load; other relevant nodes 0. Independent end-to-end latency and long-term clock drift measurements pending. |
| T07 | Pass | All three devices reconnected after power cycle/wake; HID event paths reallocated and relay reactivated. Audio supervisor reselected CVSD and restarted both routes. Controlled UDC software unbind/rebind restored native Windows device entries; both PCM directions advanced and operator reconfirmed all devices. |
| T08 | Pass | Audio supervisor and composite runtime both exited 0. Owned ConfigFS tree removed; UDC not attached; UAC2 ALSA card and owned loopbacks disappeared; three Bluetooth connections preserved. A subsequent HID-only session enumerated original interfaces and exited 0 with an empty gadget root. |
| T09 | Pass | Managed unattended startup, ordered stop/restart, Windows enumeration and concurrent physical acceptance passed. See [appliance validation](composite-appliance-validation.md). |
| T10 | Pass (existing Pi) | Exact pinned wheels, offline installation and HID-only rollback verified. Fresh-image installation not run. See [appliance validation](composite-appliance-validation.md). |

The upstream managed-service smoketest was run on the manual setup and
returned exit 1. It verified the expected peripheral overlay, ConfigFS, UDC,
Bluetooth service, controller and three paired devices. It requires a
`modules-load=libcomposite` boot command-line token, managed
`/opt/bluetooth_2_usb/venv`, and enabled/active service. The current manual
setup loads libcomposite from `/etc/modules-load.d/usb-gadget.conf` and uses
the existing home-directory venv. The upstream managed live-debug workflow
is deferred to deployment because the manual setup has no managed service.
Direct source-checkout `--validate-env` passed.

## Host-visible USB device

Initial functional-validation device names were verified using Windows PowerShell Get-PnpDevice and DriverProvider /
BusReportedDeviceDesc properties, filtered to VID 1D6B, PID 0104 and the
corresponding audio endpoints.

| Windows name | Bus-reported description or interface | Status |
|---|---|---|
| USB Composite Device | USB Combo Device Audio | OK, Microsoft |
| USB Input Device (x3) | HID Interface | OK, Microsoft |
| HID Keyboard Device | MI_00 | OK, Microsoft |
| HID-compliant mouse | MI_01 | OK, Microsoft |
| HID-compliant consumer control device | MI_02 | OK, Microsoft |
| Source/Sink | MI_03, USB audio | OK, Microsoft |
| Speakers (2- Source/Sink) | Windows audio endpoint | OK |
| Microphone (2- Source/Sink) | Windows audio endpoint | OK |

The HID-only re-enumeration contained the parent and HID entries, without
the Source/Sink entries. No other USB functions were observed.

Following the initial functional-validation commit, the owner approved the
generic USB Headset audio label. The audio variant's device revision was
advanced to 0x0207 and serial suffix to -headset to obtain a fresh Windows
instance. The 10:52 short enumeration verified UDC configured, live
`function_name = USB Headset`, Windows MEDIA USB Headset and Speakers (USB
Headset) / Microphone (USB Headset), all reporting OK. The operator confirmed
the new names and the short runtime exited 0, leaving an empty ConfigFS root.
The HID descriptors and audio stream parameters were unchanged. The earlier
five-minute functional test used the Source/Sink label.

## Resource measurements

Brief observations, not a controlled benchmark. The isolated development
tool installation and wheel build occurred during the longer endurance
test after the initial active-load snapshot.

| Metric | Idle (10:17) | HID only (10:21) | Active duplex (10:38:44) |
|---|---:|---:|---:|
| System memory used, MiB | 244 | 271 | 308 |
| Swap used, MiB | 0 | 0 | 0 |
| Temperature, deg C | 38.4 | 38.4 | 41.3 |
| Throttling | 0x0 | 0x0 | 0x0 |
| HID runtime RSS, KiB | - | 32868 | 33624 |
| HID runtime lifetime CPU, % of one core | - | 16.2 (startup sample) | 1.3 |
| PipeWire RSS, KiB | - | 12128 | 18500 |
| WirePlumber RSS, KiB | - | 21616 | 22628 |
| Two loopbacks RSS, KiB | - | - | 7360 + 7388 |
| One-minute load average | - | - | 0.17 |

At the end of the five-minute window, system memory was 344 MiB, swap was
zero, temperature 42.8 C, one-minute load 0.38, and no throttling was reported.
The continuous hardware counter deltas were about 14.40 million frames per
direction. These samples establish transport continuity; they do not provide
a controlled latency or independent clock-drift characterization.

## Automated checks

From the Pi checkout, use the existing runtime venv and explicit source:

```bash
PYTHONPATH=src ~/.venvs/bluetooth_2_usb/bin/python -m unittest discover -s tests -v
PYTHONPATH=src ~/.venvs/bluetooth_2_usb/bin/python -m compileall -q src tests
PYTHONPATH=src ~/.venvs/bluetooth_2_usb/bin/python -m bluetooth_2_usb --validate-env
PYTHONPATH=src ~/.venvs/bluetooth_2_usb/bin/python -m bluetooth_2_usb --help
PYTHONPATH=src ~/.venvs/bluetooth_2_usb/bin/python -m bluetooth_2_usb --version
PYTHONPATH=src ~/.venvs/bluetooth_2_usb/bin/python -m bluetooth_2_usb.audio --help
~/.venvs/bluetooth_2_usb/bin/python -m pip check
```

461 passed. Black 26.12.0 checked 103 Python files after formatting only
changed tests; Ruff 0.17.8, yamllint 1.38.0, compileall and CLI checks
passed. Build 1.6.1 produced a wheel in an isolated temporary development
environment. Runtime dependencies were not upgraded.

The Pi-local evidence logs are `/tmp/b2u-uac2-tests.log`,
`/tmp/b2u-composite-runtime.log`, `/tmp/b2u-audio-cvsd.log`,
`/tmp/b2u-cvsd-duplex.log`, `/tmp/b2u-hid-rollback.log`,
`/tmp/b2u-wheel-build.log` and `/tmp/b2u-managed-smoketest.log`. These are
temporary diagnostic records; no raw audio recordings or keystroke
captures were retained. The managed smoketest also created its standard
report in /var/log/bluetooth_2_usb.

## Outstanding engineering issues

- Initial mSBC direct-render and bridge-render tests were silent, while
  CVSD passed. A subsequent investigation validated an adaptive mSBC
  routing approach. See [mSBC validation](msbc-validation.md) for the
  findings, hybrid buffering settings and remaining limitations.
- PipeWire reports RTKit scheduling warnings on the current image. The
  warnings did not prevent measured CVSD functionality.
- Validate unattended PipeWire startup and add minimal service orchestration
  before appliance acceptance. Include definitive deployment and rollback
  tests and a longer endurance/latency/drift characterization.
- Pi Zero 2 W evaluation remains outside this implementation; low observed
  Pi 4 resource usage warrants a separate evaluation after deployment is
  reproducible, including its lower memory and USB endpoint constraints.
