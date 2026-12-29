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

The interactive audio supervisor resolves endpoints and restarts both owned
routes if the headset or USB endpoint disappears. The default mSBC profile
uses ALSA's adaptive resampling loopback utility and the PipeWire ALSA
adapter. Install the matching distribution package if it is absent:

~~~bash
sudo apt-get install --no-install-recommends pipewire-alsa
~~~

Run the audio supervisor from the same checkout as the PipeWire user:

~~~bash
PYTHONPATH=src ~/.venvs/bluetooth_2_usb/bin/python -m bluetooth_2_usb.audio \
  --headset AA:BB:CC:DD:EE:FF
~~~

Replace the example address with the paired headset's address. The supervisor
selects the headset-head-unit mSBC profile, opens the USB ALSA hardware PCM
in each direction, and targets the explicit PipeWire headset streams. The
adaptive resampler bridges independent USB and Bluetooth device clocks.
The measured settings request 200 ms playback buffering and 100 ms
microphone buffering. The Windows USB format remains 48 kHz S16_LE and the
Bluetooth headset format is 16 kHz mono mSBC. The requested buffering is not
a measured end-to-end latency.

A CVSD fallback remains available using the previously validated native
PipeWire loopback routing:

~~~bash
PYTHONPATH=src ~/.venvs/bluetooth_2_usb/bin/python -m bluetooth_2_usb.audio \
  --headset AA:BB:CC:DD:EE:FF --profile headset-head-unit-cvsd
~~~

Disconnect any direct Windows Bluetooth connection to the headset before
testing the USB bridge. Select Speakers (USB Headset) and Microphone (USB
Headset). Inspect pw-link -l for exact headset links, pw-top -b -n 3 for
formats and error counters, and the supervisor terminal for alsaloop
buffering and underrun diagnostics. The adaptive path accesses the USB ALSA
card directly, so USB-side PipeWire links are only expected in the native
CVSD path. Confirm actual listening and microphone-meter activity.

See [mSBC investigation and validation](msbc-validation.md) for the measured
routing choices and known limitations.

## Stop and roll back

Stop the audio supervisor first (Ctrl+C), then stop the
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
