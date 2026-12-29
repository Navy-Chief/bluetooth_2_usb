"""Interactive user-session USB-to-Bluetooth audio routing via PipeWire."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass

POLL_SECONDS = 2
PROFILE_RETRY_SECONDS = 10
PROFILE_SETTLE_SECONDS = 0.25
CONNECT_RETRY_SECONDS = 25
USB_CARD_NAME = "UAC2_Gadget"
USB_PCM = "hw:CARD=UAC2Gadget,DEV=0"
USB_CTL = "hw:CARD=UAC2Gadget"
PROFILE_NAME = "headset-head-unit"
TARGET_PROPERTIES = "node.dont-fallback=true node.dont-move=true"


@dataclass(frozen=True)
class AudioNode:
    name: str
    serial: str


def _properties(obj: dict) -> dict:
    return obj.get("info", {}).get("props", {})


def _single_match(objects: list[dict], **properties) -> dict | None:
    matches = [obj for obj in objects if all(_properties(obj).get(k) == v for k, v in properties.items())]
    return matches[0] if len(matches) == 1 else None


def _node(obj: dict | None) -> AudioNode | None:
    if obj is None:
        return None
    props = _properties(obj)
    if not props.get("node.name") or props.get("object.serial") is None:
        return None
    return AudioNode(props["node.name"], str(props["object.serial"]))


def headset_device(objects: list[dict], address: str) -> dict | None:
    return _single_match(objects, **{"media.class": "Audio/Device", "api.bluez5.address": address})


def profile_index(device: dict, name: str) -> int | None:
    for profile in device.get("info", {}).get("params", {}).get("EnumProfile", []):
        if profile.get("name") == name and profile.get("available") != "no":
            return profile["index"]
    return None


def current_profile(device: dict) -> str | None:
    profiles = device.get("info", {}).get("params", {}).get("Profile", [])
    return profiles[0].get("name") if profiles else None


def resolve_routes(objects: list[dict], headset: dict) -> tuple[tuple[AudioNode, AudioNode], ...]:
    usb_source = _node(_single_match(objects, **{"media.class": "Audio/Source", "api.alsa.card.name": USB_CARD_NAME}))
    usb_sink = _node(_single_match(objects, **{"media.class": "Audio/Sink", "api.alsa.card.name": USB_CARD_NAME}))
    headset_nodes = [obj for obj in objects if str(_properties(obj).get("device.id")) == str(headset["id"])]
    bt_source = _node(_single_match(headset_nodes, **{"media.class": "Audio/Source"}))
    bt_sink = _node(_single_match(headset_nodes, **{"media.class": "Audio/Sink"}))
    if usb_source is None or usb_sink is None or bt_source is None or bt_sink is None:
        return ()
    return ((usb_source, bt_sink), (bt_source, usb_sink))


def loopback_command(name: str, source: AudioNode, sink: AudioNode) -> list[str]:
    return [
        "pw-loopback",
        "--name",
        name,
        "--channels",
        "1",
        "--channel-map",
        "[ MONO ]",
        "--latency",
        "50",
        "--capture",
        source.name,
        "--playback",
        sink.name,
        "--capture-props",
        TARGET_PROPERTIES,
        "--playback-props",
        TARGET_PROPERTIES,
    ]


def adaptive_loopback_command(
    source: AudioNode, sink: AudioNode, *, host_to_headset: bool
) -> tuple[list[str], dict[str, str]]:
    """Use ALSA's adaptive resampler across the independent USB and HFP clocks."""
    if host_to_headset:
        target = sink.name
        name = "b2u-alsaloop-render"
        endpoints = [
            "-C",
            USB_PCM,
            "-P",
            "pipewire:PERIOD_BYTES=2048,BUFFER_BYTES=32768",
            "-Y",
            USB_CTL,
            "-X",
            "pipewire",
            "-c",
            "1",
        ]
        latency = "200000"
    else:
        target = source.name
        name = "b2u-alsaloop-mic"
        endpoints = [
            "-C",
            "pipewire:PERIOD_BYTES=4096,BUFFER_BYTES=32768",
            "-P",
            USB_PCM,
            "-Y",
            "pipewire",
            "-X",
            USB_CTL,
            "-c",
            "2",
        ]
        latency = "100000"

    # The USB hardware remains at its native 48 kHz. PipeWire adapts the
    # targeted headset stream to mSBC, while alsaloop corrects clock drift.
    command = [
        "stdbuf",
        "-oL",
        "-eL",
        "alsaloop",
        *endpoints,
        "-r",
        "48000",
        "-f",
        "S16_LE",
        "-t",
        latency,
        "-S",
        "4",
        "-A",
        "2",
        "-U",
        "-v",
    ]
    env = dict(
        os.environ, PIPEWIRE_NODE=target, PIPEWIRE_ALSA=f"{TARGET_PROPERTIES} node.dont-reconnect=true node.name={name}"
    )
    return command, env


def _start_loopbacks(
    routes: tuple[tuple[AudioNode, AudioNode], ...], profile: str, children: list[subprocess.Popen]
) -> None:
    # mSBC was verified with independent adaptive ALSA streams. Shared
    # PipeWire loopback scheduling caused silent playback or controller faults.
    names = ("b2u-host-to-shokz", "b2u-shokz-to-host")
    for index, (name, (source, sink)) in enumerate(zip(names, routes, strict=True)):
        if profile == PROFILE_NAME:
            command, env = adaptive_loopback_command(source, sink, host_to_headset=index == 0)
            children.append(subprocess.Popen(command, env=env))
        else:
            children.append(subprocess.Popen(loopback_command(name, source, sink)))
    mode = "adaptive ALSA" if profile == PROFILE_NAME else "native PipeWire"
    print(f"Started explicitly targeted {mode} audio loopbacks", flush=True)


def _stop_loopbacks(children: list[subprocess.Popen]) -> None:
    for child in children:
        if child.poll() is None:
            child.terminate()
    for child in children:
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    children.clear()


def connect_paired_headset(address: str) -> None:
    """Request a connection only to the explicitly paired and trusted headset."""
    result = subprocess.run(["bluetoothctl", "info", address], capture_output=True, text=True, timeout=5, check=False)
    if result.returncode:
        return
    properties = {line.strip() for line in result.stdout.splitlines()}
    if not {"Paired: yes", "Trusted: yes", "Connected: no"}.issubset(properties):
        return
    print("Requesting connection to configured paired headset", flush=True)
    result = subprocess.run(
        ["bluetoothctl", "--timeout", "10", "connect", address], capture_output=True, text=True, timeout=15, check=False
    )
    if result.returncode:
        print(f"Headset connection request failed (exit {result.returncode}); will retry", flush=True)


def run_audio_bridge(address: str, profile: str, *, connect: bool = False) -> None:
    children: list[subprocess.Popen] = []
    active_routes: tuple[tuple[AudioNode, AudioNode], ...] = ()
    status = None
    last_connect_attempt: float | None = None
    profile_request: tuple[tuple[int, object], float] | None = None
    try:
        while True:
            routes = ()
            delay = POLL_SECONDS
            try:
                objects = json.loads(subprocess.check_output(["pw-dump"], text=True, timeout=5))
                device = headset_device(objects, address)
                if device is None:
                    profile_request = None
                    message = "Waiting for paired headset"
                    now = time.monotonic()
                    if connect and (
                        last_connect_attempt is None or now - last_connect_attempt >= CONNECT_RETRY_SECONDS
                    ):
                        last_connect_attempt = now
                        connect_paired_headset(address)
                elif current_profile(device) != profile:
                    last_connect_attempt = None
                    _stop_loopbacks(children)
                    index = profile_index(device, profile)
                    if index is None:
                        message = f"Waiting for headset profile {profile}"
                    else:
                        identity = (device["id"], _properties(device).get("object.serial"))
                        now = time.monotonic()
                        if (
                            profile_request is None
                            or profile_request[0] != identity
                            or now - profile_request[1] >= PROFILE_RETRY_SECONDS
                        ):
                            profile_request = (identity, now)
                            subprocess.run(
                                ["wpctl", "set-profile", str(device["id"]), str(index)], check=True, timeout=5
                            )
                            message = f"Selecting headset profile {profile}"
                            delay = PROFILE_SETTLE_SECONDS
                        else:
                            message = f"Waiting for headset profile {profile}"
                else:
                    last_connect_attempt = None
                    profile_request = None
                    routes = resolve_routes(objects, device)
                    message = "Audio endpoints ready" if routes else "Waiting for USB and headset audio endpoints"
            except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
                message = f"Waiting for PipeWire: {exc}"

            if routes != active_routes or any(child.poll() is not None for child in children):
                _stop_loopbacks(children)
                if routes:
                    _start_loopbacks(routes, profile, children)
                active_routes = routes
            if message != status:
                print(message, flush=True)
                status = message
            time.sleep(delay)
    finally:
        _stop_loopbacks(children)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headset", required=True, help="Paired Bluetooth headset address (AA:BB:CC:DD:EE:FF)")
    parser.add_argument("--profile", default=PROFILE_NAME, help="Exact PipeWire headset profile name (mSBC by default)")
    parser.add_argument("--connect", action="store_true", help="Reconnect the configured paired and trusted headset")
    args = parser.parse_args()
    address = args.headset.upper()
    if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", address):
        parser.error("Invalid Bluetooth address")
    if os.geteuid() == 0:
        parser.error("Run this command as the PipeWire user")
    if args.profile == PROFILE_NAME:
        if not shutil.which("alsaloop") or not shutil.which("aplay"):
            parser.error("mSBC routing requires ALSA utilities (alsaloop and aplay)")
        try:
            devices = subprocess.check_output(["aplay", "-L"], text=True, timeout=5)
        except (OSError, subprocess.SubprocessError) as exc:
            parser.error(f"Could not inspect ALSA PCM devices: {exc}")
        if "pipewire" not in devices.splitlines():
            parser.error("mSBC routing requires the pipewire-alsa package")

    def request_stop(_signal, _frame) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, request_stop)
    try:
        run_audio_bridge(address, args.profile, connect=args.connect)
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
