# Interactive composite HID and UAC2 validation

The optional `--uac2` runtime flag adds one USB Audio Class 2 function to
the existing keyboard, mouse, and consumer-control configuration. HID-only
mode remains the default. The audio variant uses the existing VID/PID with a
distinct serial suffix and device revision so Windows can enumerate a fresh
device instance. The shared UAC2 function name is USB Headset, appearing in
Windows as Speakers (USB Headset) and Microphone (USB Headset). No persistent
service changes are required for this test.

## Start the gadget

Use the existing development environment and explicit checkout source:

```bash
cd ~/src/bluetooth_2_usb
sudo env PYTHONPATH="$PWD/src" ~/.venvs/bluetooth_2_usb/bin/python -m bluetooth_2_usb \
  --uac2 --devices "Keychron K10 HE,MX Master 3"
```

Keep this terminal running. Use Ethernet for management and independent host
input devices for recovery. The Pi USB-C port carries USB data and power in
the lab. The legacy `g_audio` module must not own the UDC simultaneously.

The initial USB format is 48 kHz, S16_LE in both directions. ALSA capture on
the Pi (Windows playback) is mono. ALSA playback on the Pi (Windows microphone)
is stereo. This matches the prior standalone USB audio test.

## Route audio in the existing user session

Run audio commands as the user running PipeWire and WirePlumber. Use
`wpctl status`, `wpctl inspect ID`, and `pw-dump` to identify the current
device and node properties. The UAC2 ALSA card is `UAC2Gadget` and its
PipeWire card property is `api.alsa.card.name = UAC2_Gadget`. Select the
headset by its paired Bluetooth identity. The HFP profile called
`headset-head-unit` provides mSBC on the tested headset. Resolve its index
from the device's `EnumProfile` and apply it with `wpctl set-profile`.

Set these variables to the exact observed `node.name` values; use the
audio source exposed by the headset rather than its internal capture node.

```bash
USB_CAPTURE=alsa_input.platform-fe980000.usb.mono-fallback
USB_PLAYBACK=alsa_output.platform-fe980000.usb.stereo-fallback
# Set BT_PLAYBACK and BT_CAPTURE from the selected headset's actual node names.
```

The interactive audio supervisor resolves these node names automatically and
restarts the two transient loopback streams if the selected headset or USB
endpoint disappears. It selects the requested headset profile on reconnection.
Run it from the same source checkout, as the PipeWire user:

```bash
PYTHONPATH=src ~/.venvs/bluetooth_2_usb/bin/python -m bluetooth_2_usb.audio \
  --headset AA:BB:CC:DD:EE:FF
```

Replace the example address with the paired headset's address. An optional
`--profile` selects an exact PipeWire profile (default `headset-head-unit`).
When mSBC negotiates but playback is silent, try the explicit CVSD profile:

```bash
PYTHONPATH=src ~/.venvs/bluetooth_2_usb/bin/python -m bluetooth_2_usb.audio \
  --headset AA:BB:CC:DD:EE:FF --profile headset-head-unit-cvsd
```

During the Pi 4 lab validation the headset rendered a direct CVSD diagnostic
tone after a silent mSBC direct-render test. Disconnect any direct Windows
Bluetooth connection to the headset before testing the USB bridge. In Windows
select the USB speakers and microphone named USB Headset. A separate headset
endpoint can bypass the Pi.
For manual diagnosis only, the corresponding transient commands are:

```bash
pw-loopback --name b2u-host-to-shokz --channels 1 --channel-map '[ MONO ]' \
  --latency 50 --capture "$USB_CAPTURE" --playback "$BT_PLAYBACK" \
  --capture-props 'node.dont-fallback=true node.dont-move=true' \
  --playback-props 'node.dont-fallback=true node.dont-move=true'
```

```bash
pw-loopback --name b2u-shokz-to-host --channels 1 --channel-map '[ MONO ]' \
  --latency 50 --capture "$BT_CAPTURE" --playback "$USB_PLAYBACK" \
  --capture-props 'node.dont-fallback=true node.dont-move=true' \
  --playback-props 'node.dont-fallback=true node.dont-move=true'
```

Inspect the graph with `pw-link -l` to confirm each stream has only its
intended endpoint. Check `pw-top -b -n 3` for errors and actual formats.
Confirm both directions using deliberate Windows test audio and microphone
meter activity; graph links alone establish routing, not audible playback.
The 50 ms loopback setting requests a buffering latency. End-to-end latency
requires an independent measurement.

## Stop and roll back

Stop the audio supervisor (Ctrl+C) or the two manual loopbacks first, then stop the
gadget runtime (Ctrl+C). Confirm the owned tree is removed and UDC is not
attached:

```bash
sudo ls -la /sys/kernel/config/usb_gadget
cat /sys/class/udc/*/state
```

To return to HID-only, restart the gadget command without `--uac2`.
Persistent service orchestration and unattended startup are separate work.

## Development validation

Run the regression suite from the checkout:

```bash
PYTHONPATH=src ~/.venvs/bluetooth_2_usb/bin/python -m unittest discover -s tests
```

On the Raspberry Pi 4 / kernel 6.18.65+rpt-rpi-v8, short interactive HID-only
and composite runs reached UDC configured at high speed and exited cleanly.
The composite configuration contained three HID functions and one UAC2
function and exposed the UAC2Gadget ALSA card with both PCM directions.
The first live teardown exposed an EPERM for the kernel-managed webusb
directory; teardown was corrected and both modes subsequently exited 0 with
an empty gadget root.
