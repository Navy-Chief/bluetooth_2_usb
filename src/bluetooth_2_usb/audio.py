"""Interactive user-session USB-to-Bluetooth audio routing via PipeWire."""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import time
from dataclasses import dataclass

POLL_SECONDS = 2
USB_CARD_NAME = "UAC2_Gadget"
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


def run_audio_bridge(address: str, profile: str) -> None:
    children: list[subprocess.Popen] = []
    active_routes: tuple[tuple[AudioNode, AudioNode], ...] = ()
    status = None
    try:
        while True:
            routes = ()
            try:
                objects = json.loads(subprocess.check_output(["pw-dump"], text=True, timeout=5))
                device = headset_device(objects, address)
                if device is None:
                    message = "Waiting for paired headset"
                elif current_profile(device) != profile:
                    _stop_loopbacks(children)
                    index = profile_index(device, profile)
                    if index is None:
                        message = f"Waiting for headset profile {profile}"
                    else:
                        subprocess.run(["wpctl", "set-profile", str(device["id"]), str(index)], check=True, timeout=5)
                        message = f"Selecting headset profile {profile}"
                else:
                    routes = resolve_routes(objects, device)
                    message = "Audio endpoints ready" if routes else "Waiting for USB and headset audio endpoints"
            except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
                message = f"Waiting for PipeWire: {exc}"

            if routes != active_routes or any(child.poll() is not None for child in children):
                _stop_loopbacks(children)
                if routes:
                    for name, (source, sink) in zip(("b2u-host-to-shokz", "b2u-shokz-to-host"), routes, strict=True):
                        children.append(subprocess.Popen(loopback_command(name, source, sink)))
                    print("Started explicitly targeted audio loopbacks", flush=True)
                active_routes = routes
            if message != status:
                print(message, flush=True)
                status = message
            time.sleep(POLL_SECONDS)
    finally:
        _stop_loopbacks(children)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headset", required=True, help="Paired Bluetooth headset address (AA:BB:CC:DD:EE:FF)")
    parser.add_argument("--profile", default=PROFILE_NAME, help="Exact PipeWire headset profile name")
    args = parser.parse_args()
    address = args.headset.upper()
    if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", address):
        parser.error("Invalid Bluetooth address")
    if os.geteuid() == 0:
        parser.error("Run this command as the PipeWire user")

    def request_stop(_signal, _frame) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, request_stop)
    try:
        run_audio_bridge(address, args.profile)
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
