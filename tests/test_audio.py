import json
import unittest
from subprocess import CompletedProcess
from unittest.mock import Mock, patch

from bluetooth_2_usb.audio import (
    AudioNode,
    adaptive_loopback_command,
    connect_paired_headset,
    current_profile,
    headset_device,
    loopback_command,
    profile_index,
    resolve_routes,
    run_audio_bridge,
)

HEADSET = "00:11:22:33:44:55"


def audio_object(object_id, media_class, **props):
    return {"id": object_id, "info": {"props": {"media.class": media_class, **props}}}


class AudioRouteTest(unittest.TestCase):
    def setUp(self):
        self.device = audio_object(7, "Audio/Device", **{"api.bluez5.address": HEADSET})
        self.device["info"]["params"] = {
            "Profile": [{"name": "headset-head-unit"}],
            "EnumProfile": [{"name": "headset-head-unit", "index": 19, "available": "yes"}],
        }
        self.usb_source = audio_object(
            11, "Audio/Source", **{"api.alsa.card.name": "UAC2_Gadget", "node.name": "usb-source", "object.serial": 11}
        )
        self.usb_sink = audio_object(
            12, "Audio/Sink", **{"api.alsa.card.name": "UAC2_Gadget", "node.name": "usb-sink", "object.serial": 12}
        )
        self.bt_source = audio_object(
            13, "Audio/Source", **{"device.id": 7, "node.name": "bt-source", "object.serial": 13}
        )
        self.bt_internal = audio_object(
            14, "Audio/Source/Internal", **{"device.id": 7, "node.name": "internal", "object.serial": 14}
        )
        self.bt_sink = audio_object(15, "Audio/Sink", **{"device.id": 7, "node.name": "bt-sink", "object.serial": 15})
        self.objects = [
            self.device,
            self.usb_source,
            self.usb_sink,
            self.bt_source,
            self.bt_internal,
            self.bt_sink,
            audio_object(16, "Audio/Sink", **{"node.name": "unrelated", "object.serial": 16}),
        ]

    def test_selects_exact_headset_and_current_profile(self):
        self.assertIs(headset_device(self.objects, HEADSET), self.device)
        self.assertIsNone(headset_device(self.objects, "00:00:00:00:00:00"))
        self.assertEqual(current_profile(self.device), "headset-head-unit")
        self.assertEqual(profile_index(self.device, "headset-head-unit"), 19)
        self.assertIsNone(profile_index(self.device, "unavailable"))

    def test_resolves_both_routes_and_ignores_unrelated_nodes(self):
        self.assertEqual(
            resolve_routes(self.objects, self.device),
            (
                (AudioNode("usb-source", "11"), AudioNode("bt-sink", "15")),
                (AudioNode("bt-source", "13"), AudioNode("usb-sink", "12")),
            ),
        )

    def test_missing_or_ambiguous_endpoint_fails_closed(self):
        missing_source = [obj for obj in self.objects if obj is not self.bt_source]
        self.assertEqual(resolve_routes(missing_source, self.device), ())
        duplicate_sink = self.objects + [
            audio_object(17, "Audio/Sink", **{"device.id": 7, "node.name": "ambiguous", "object.serial": 17})
        ]
        self.assertEqual(resolve_routes(duplicate_sink, self.device), ())

    def test_recreated_node_with_same_name_changes_route_identity(self):
        original = resolve_routes(self.objects, self.device)
        self.bt_source["info"]["props"]["object.serial"] = 43
        self.assertNotEqual(resolve_routes(self.objects, self.device), original)

    def test_loopback_has_explicit_targets_and_disables_fallback(self):
        command = loopback_command("bridge-test", AudioNode("source", "1"), AudioNode("sink", "2"))
        self.assertEqual(command[command.index("--capture") + 1], "source")
        self.assertEqual(command[command.index("--playback") + 1], "sink")
        for option in ("--capture-props", "--playback-props"):
            self.assertIn("node.dont-fallback=true", command[command.index(option) + 1])

    def test_adaptive_render_uses_usb_capture_and_explicit_headset_at_200ms(self):
        command, env = adaptive_loopback_command(
            AudioNode("usb-source", "1"), AudioNode("bt-sink", "2"), host_to_headset=True
        )
        self.assertEqual(command[command.index("-C") + 1], "hw:CARD=UAC2Gadget,DEV=0")
        self.assertEqual(command[command.index("-P") + 1], "pipewire:PERIOD_BYTES=2048,BUFFER_BYTES=32768")
        self.assertEqual(command[command.index("-t") + 1], "200000")
        self.assertEqual(command[command.index("-S") + 1], "4")
        self.assertEqual(command[command.index("-c") + 1], "1")
        self.assertEqual(env["PIPEWIRE_NODE"], "bt-sink")
        self.assertIn("node.dont-fallback=true", env["PIPEWIRE_ALSA"])

    def test_adaptive_mic_uses_explicit_headset_and_usb_playback_at_100ms(self):
        command, env = adaptive_loopback_command(
            AudioNode("bt-source", "1"), AudioNode("usb-sink", "2"), host_to_headset=False
        )
        self.assertEqual(command[command.index("-C") + 1], "pipewire:PERIOD_BYTES=4096,BUFFER_BYTES=32768")
        self.assertEqual(command[command.index("-P") + 1], "hw:CARD=UAC2Gadget,DEV=0")
        self.assertEqual(command[command.index("-t") + 1], "100000")
        self.assertEqual(command[command.index("-S") + 1], "4")
        self.assertEqual(command[command.index("-c") + 1], "2")
        self.assertEqual(env["PIPEWIRE_NODE"], "bt-source")
        self.assertIn("node.dont-reconnect=true", env["PIPEWIRE_ALSA"])

    def test_cvsd_supervisor_keeps_native_loopback_backend(self):
        profile = "headset-head-unit-cvsd"
        self.device["info"]["params"]["Profile"] = [{"name": profile}]
        children = [Mock(poll=Mock(return_value=None)) for _ in range(2)]
        with (
            patch(
                "bluetooth_2_usb.audio.subprocess.check_output",
                side_effect=[json.dumps(self.objects), KeyboardInterrupt],
            ),
            patch("bluetooth_2_usb.audio.subprocess.Popen", side_effect=children) as start,
            patch("bluetooth_2_usb.audio.time.sleep"),
            self.assertRaises(KeyboardInterrupt),
        ):
            run_audio_bridge(HEADSET, profile)
        self.assertEqual(start.call_count, 2)
        self.assertTrue(all(call.args[0][0] == "pw-loopback" for call in start.call_args_list))

    def test_supervisor_stops_routes_when_headset_disappears_and_restarts_on_return(self):
        disconnected = [obj for obj in self.objects if obj not in (self.device, self.bt_source, self.bt_sink)]
        children = [Mock(poll=Mock(return_value=None)) for _ in range(4)]
        with (
            patch(
                "bluetooth_2_usb.audio.subprocess.check_output",
                side_effect=[
                    json.dumps(self.objects),
                    json.dumps(disconnected),
                    json.dumps(self.objects),
                    KeyboardInterrupt,
                ],
            ),
            patch("bluetooth_2_usb.audio.subprocess.Popen", side_effect=children) as start,
            patch("bluetooth_2_usb.audio.time.sleep"),
            self.assertRaises(KeyboardInterrupt),
        ):
            run_audio_bridge(HEADSET, "headset-head-unit")
        self.assertEqual(start.call_count, 4)
        self.assertTrue(all("alsaloop" in call.args[0] for call in start.call_args_list))
        self.assertEqual(
            [call.kwargs["env"]["PIPEWIRE_NODE"] for call in start.call_args_list],
            ["bt-sink", "bt-source", "bt-sink", "bt-source"],
        )
        for child in children:
            child.terminate.assert_called_once_with()
            child.wait.assert_called_once_with(timeout=5)

    def test_pending_profile_selection_is_not_repeated_during_transition(self):
        ready = json.dumps(self.objects)
        self.device["info"]["params"]["Profile"] = [{"name": "a2dp-sink"}]
        pending = json.dumps(self.objects)
        children = [Mock(poll=Mock(return_value=None)) for _ in range(2)]
        with (
            patch(
                "bluetooth_2_usb.audio.subprocess.check_output",
                side_effect=[pending, pending, ready, KeyboardInterrupt],
            ),
            patch("bluetooth_2_usb.audio.subprocess.run") as set_profile,
            patch("bluetooth_2_usb.audio.subprocess.Popen", side_effect=children) as start,
            patch("bluetooth_2_usb.audio.time.sleep"),
            self.assertRaises(KeyboardInterrupt),
        ):
            run_audio_bridge(HEADSET, "headset-head-unit")
        set_profile.assert_called_once_with(["wpctl", "set-profile", "7", "19"], check=True, timeout=5)
        self.assertEqual(start.call_count, 2)

    def test_only_disconnected_paired_and_trusted_headset_is_connected(self):
        with patch("bluetooth_2_usb.audio.subprocess.run") as command:
            command.return_value = CompletedProcess([], 0, "\tPaired: yes\n\tTrusted: yes\n\tConnected: no\n", "")
            connect_paired_headset(HEADSET)
        self.assertEqual(command.call_count, 2)
        self.assertEqual(command.call_args.args[0], ["bluetoothctl", "--timeout", "10", "connect", HEADSET])

    def test_untrusted_or_already_connected_headset_is_not_connected(self):
        for info in (
            "Paired: yes\nTrusted: no\nConnected: no",
            "Paired: yes\nTrusted: yes\nConnected: yes",
            "Paired: no\nTrusted: yes\nConnected: no",
        ):
            with patch(
                "bluetooth_2_usb.audio.subprocess.run", return_value=CompletedProcess([], 0, info, "")
            ) as command:
                connect_paired_headset(HEADSET)
            command.assert_called_once()
