# mSBC investigation and validation

Date: 2026-12-29, Pi local time (UTC-05:00). Investigation after the initial
composite implementation and USB Headset naming milestone. The owner approved
testing, two controlled reboots, installing the matching PipeWire ALSA
adapter package, and integrating the measured adaptive route.

## Diagnostic evidence

| Experiment | Observation |
|---|---|
| Direct Pi mSBC render | Operator heard a deliberate low-level tone. |
| Direct Pi simultaneous mSBC render/capture | Operator heard the tone while the mic sample produced nonzero aggregate levels. |
| Existing native USB-to-Bluetooth loopbacks | USB source carried frames and a nonzero signal, but headset playback was silent. |
| Combined PipeWire scheduling group | Headset render monitor received a nonzero signal, but operator reported silence. |
| Independent record/play pipe | Operator heard playback with regular skips. Initially undersized buffering caused increasing PipeWire playback errors. |
| Independent native module routes | Brief audible playback followed by a controller failure. The failure reproduced after reboot. |
| Standalone mSBC, headset only | 120.2 seconds, 1,918,947 mic frames, playback exit 0, controller and paired headset remained connected. USB UDC not attached. |
| Prefilled independent streams, headset only | 60.6 s continuous simultaneous USB playback and mic frame movement. Operator reported consistent tone and mic meter activity. Larger buffering and return-path errors make this a diagnostic route. |
| Adaptive ALSA loop, 100 ms initial | Operator reported rapid skips and the render log showed underruns. |
| Adaptive ALSA loop, explicit PipeWire period and buffer settings, 200 ms both routes | Operator reported consistent playback. Final controlled interval was 62.9 s with all three devices connected. One render startup underrun, no mic underruns, no HCI controller fault during the interval. |
| Adaptive ALSA loop, 100 ms both routes | Mic remained active and more responsive, while render overran and playback stopped. |
| Adaptive ALSA hybrid, render 200 ms and mic 100 ms | Operator heard consistent tone and reported better mic responsiveness. All three devices connected. Render advanced 3,547,344 USB frames (73.9 s equivalent) and monitored simultaneous interval reached 31.5 s before the scheduled test shut down. Both route logs had zero underrun entries at the final snapshot. |

At 11:05:36 and 11:11:12 the Pi kernel reported Bluetooth hci0 hardware
error 0x00, followed by HCI reset opcode 0x0c03 failing with -110. The first
attempt to power Bluetooth back on failed. The two authorized controlled
reboots restored controller operation and pairing remained intact. Subsequent
standalone and adaptive ALSA test intervals did not reproduce the fault.
The association with native independently grouped routing is observed.
A specific firmware defect or causal mechanism has not been established.

## Firmware and package verification

- BCM4345C0 firmware build 0382, loaded Raspberry Pi 4 Model B patch.
- Kernel 6.18.65+rpt-rpi-v8, installed package 1:6.18.65-1+rpt1.
- firmware-brcm80211 1:20260519-1~bpo13+1+rpt4.
- raspi-firmware 1:1.20260915-1, GPU firmware dated 2026-09-14.
- BlueZ 5.82-1.1+rpt3, PipeWire 1.4.2-1+rpt5, WirePlumber 0.5.8-2.
- Live official Raspberry Pi repository InRelease metadata exactly
  matched the locally cached signed release dated 2026-12-22. These installed
  package versions matched the candidate versions for the configured repo.
- EEPROM bootloader 2025-10-14 installed, 2026-11-17 available. VL805 USB
  firmware 000138c0 current. No EEPROM, kernel or firmware update was applied.
- vcgencmd reported no throttling in the observed fault and working tests.

The approved package installation added only pipewire-alsa 1.4.2-1+rpt5,
with zero upgrades and removals. This installs the ALSA PipeWire PCM plugin,
including the distribution-provided default ALSA configuration. The runtime
uses explicit device targets. The existing alsaloop binary is linked with
libsamplerate.

## Measured route adopted

For the mSBC headset-head-unit profile, the audio supervisor uses two
alsaloop jobs at native USB 48 kHz S16_LE. PipeWire resamples to and from
the headset's 16 kHz mono mSBC stream. ALSA sample-rate synchronization
mode 4 (SRC_SINC_FASTEST) adjusts the independent device clocks.

- Host playback: USB hardware capture mono to the exact PipeWire headset
  sink, 200 ms requested latency.
- Host microphone: exact PipeWire headset capture to USB hardware playback
  stereo, 100 ms requested latency.
- Explicit PipeWire ALSA period and buffer byte constraints, exact headset
  target, fallback/move/reconnect disabled within each owned ALSA client.
- Existing supervisor monitors stable endpoint identities, manages both
  process lifecycles, and restarts them after endpoint recreation.
- CVSD uses the previously validated native PipeWire loopback backend.

The latency targets are buffering requests rather than measured end-to-end
delays. The operator found the hybrid mic path more responsive. A longer
combined endurance, independent latency and clock-drift characterization,
and unattended user-session recovery remain deployment validation items.
The Pi's headless PipeWire session can stop when its last SSH user session
ends because linger is not enabled. This is distinct from the observed
controller hardware failures and will be addressed during appliance
deployment.

## Integrated supervisor validation

The source-checkout suite passed 465 tests in 15.604 s. Black, Ruff,
yamllint, compileall, CLI environment validation, dependency consistency
and wheel build also passed. Regression coverage includes route direction,
explicit endpoint selection, 200/100-ms target latency, fallback backend,
profile transition settling and retry backoff, and disconnect/restart
lifecycle handling.

The final source-checkout smoke test started from A2DP with the USB gadget
configured, selected mSBC automatically, opened both UAC2 hardware PCM
directions, and verified both exact PipeWire headset targets. It reported
the 100-ms mic and 200-ms playback target latencies and SAMPLERATE
(SRC_SINC_FASTEST) for each. Both processes exited 0 and the UDC returned
to not attached. Host listening and concurrent-device evidence came from
the preceding measured experiments with the same effective route settings.

## Pi-local evidence

Current /tmp records include b2u-msbc-auto-audio.log,
b2u-msbc-final-tests.log, b2u-msbc-wheel.log, b2u-msbc-standalone-endurance.log,
b2u-msbc-prefilled-duplex.log, b2u-msbc-alsaloop-final-duplex.log,
b2u-msbc-alsaloop-hybrid-duplex.log, b2u-alsaloop-render-final.log,
b2u-alsaloop-mic-final.log, b2u-alsaloop-render-hybrid.log, and
b2u-alsaloop-mic-100ms.log. Earlier diagnostic output was collected
before the controlled reboots. No raw speech, tone recordings or input
event payloads were retained.
