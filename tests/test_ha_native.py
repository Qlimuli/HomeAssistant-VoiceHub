import sys
import unittest
from pathlib import Path
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / "spoofoogle/rootfs/opt/spoofoogle/app"
sys.path.insert(0, str(APP))

import ha_native
import ha_native_voice


class NativeHomeAssistantTests(unittest.TestCase):
    def test_light_service_is_allowed_without_extra_parameters(self):
        domain, clean = ha_native._validate_service("light.kueche", "turn_on", {})
        self.assertEqual(domain, "light")
        self.assertEqual(clean, {})

    def test_unsupported_service_is_rejected(self):
        with self.assertRaises(ValueError):
            ha_native._validate_service("light.kueche", "delete", {})

    def test_scene_and_script_are_not_executable(self):
        with self.assertRaises(ValueError):
            ha_native._validate_service("script.good_night", "turn_on", {})
        with self.assertRaises(ValueError):
            ha_native._validate_service("scene.evening", "turn_on", {})

    def test_invalid_fan_percentage_is_rejected(self):
        with self.assertRaises(ValueError):
            ha_native._validate_service("fan.office", "set_percentage", {"percentage": 140})

    def test_permission_is_checked_before_home_assistant_call(self):
        with patch.object(ha_native, "_load_permissions", return_value={"entity_ids": []}), \
             patch.object(ha_native, "_request") as request:
            with self.assertRaises(PermissionError):
                ha_native.call_service({
                    "entity_id": "light.kueche",
                    "service": "turn_on",
                    "service_data": {},
                })
            request.assert_not_called()

    def test_allowed_entity_is_blocked_when_assist_policy_is_not_synchronized(self):
        with patch.object(ha_native, "_load_permissions", return_value={"entity_ids": ["light.kueche"]}), \
             patch.object(ha_native, "verify_voice_assistant_policy", return_value={"synchronized": False}), \
             patch.object(ha_native, "_request") as request:
            with self.assertRaises(PermissionError):
                ha_native.call_service({
                    "entity_id": "light.kueche",
                    "service": "turn_on",
                    "service_data": {},
                })
            request.assert_not_called()

    def test_allowed_entity_is_checked_against_live_state_and_dispatched(self):
        with patch.object(ha_native, "_load_permissions", return_value={"entity_ids": ["light.kueche"]}), \
             patch.object(ha_native, "verify_voice_assistant_policy", return_value={"synchronized": True}), \
             patch.object(ha_native, "_request", side_effect=[
                 {"entity_id": "light.kueche", "state": "off"},
                 None,
             ]) as request:
            result = ha_native.call_service({
                "entity_id": "light.kueche",
                "service": "turn_on",
                "service_data": {},
            })
        self.assertTrue(result["ok"])
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args.args[1], "/services/light/turn_on")

    def test_german_room_command_is_parsed(self):
        parsed = ha_native_voice._parse("Schalte das Licht im Wohnzimmer ein")
        self.assertEqual(parsed, {"target": "licht", "room": "wohnzimmer", "action": "on"})

    def test_german_named_device_command_is_parsed(self):
        parsed = ha_native_voice._parse("Mach Stehlampe aus")
        self.assertEqual(parsed, {"target": "stehlampe", "room": None, "action": "off"})

    def test_ambiguous_commands_without_explicit_target_are_not_parsed(self):
        self.assertIsNone(ha_native_voice._parse("Schalte das Licht"))


    def test_music_assistant_search_requires_allowlisted_media_player(self):
        with patch.object(ha_native, "_load_permissions", return_value={"entity_ids": ["media_player.wohnzimmer"]}), \
             patch.object(ha_native, "verify_voice_assistant_policy", return_value={"synchronized": True}), \
             patch.object(ha_native, "entity_state", return_value={"entity_id": "media_player.wohnzimmer", "state": "idle"}), \
             patch.object(ha_native, "_websocket_commands", return_value=[{
                 "response": {"artists": [{"name": "Daft Punk", "uri": "artist://daft-punk"}]}
             }]) as websocket:
            result = ha_native.music_assistant_call("media_player.wohnzimmer", "search", {
                "config_entry_id": "music-entry", "name": "Daft Punk",
                "media_type": ["artist"], "limit": 5,
            })
        self.assertEqual(result["service_response"]["artists"][0]["name"], "Daft Punk")
        self.assertEqual(websocket.call_args.args[0][0][0], "call_service")

    def test_music_assistant_search_is_blocked_for_unapproved_player(self):
        with patch.object(ha_native, "_load_permissions", return_value={"entity_ids": []}), \
             patch.object(ha_native, "_websocket_commands") as websocket:
            with self.assertRaises(PermissionError):
                ha_native.music_assistant_call("media_player.wohnzimmer", "search", {
                    "config_entry_id": "music-entry", "name": "Daft Punk",
                    "media_type": ["artist"], "limit": 5,
                })
            websocket.assert_not_called()

    def test_music_assistant_playback_uses_native_ha_service_after_allowlist_check(self):
        with patch.object(ha_native, "_load_permissions", return_value={"entity_ids": ["media_player.wohnzimmer"]}), \
             patch.object(ha_native, "verify_voice_assistant_policy", return_value={"synchronized": True}), \
             patch.object(ha_native, "entity_state", return_value={"entity_id": "media_player.wohnzimmer", "state": "idle"}), \
             patch.object(ha_native, "_request", return_value=None) as request:
            result = ha_native.music_assistant_call("media_player.wohnzimmer", "play_media", {
                "media_id": "artist://daft-punk", "media_type": "artist", "enqueue": "play",
            })
        self.assertTrue(result["ok"])
        self.assertEqual(request.call_args.args[1], "/services/music_assistant/play_media")

    def test_music_assistant_rejects_unexpected_or_unsafe_services(self):
        with patch.object(ha_native, "_load_permissions", return_value={"entity_ids": ["media_player.wohnzimmer"]}), \
             patch.object(ha_native, "verify_voice_assistant_policy", return_value={"synchronized": True}), \
             patch.object(ha_native, "entity_state", return_value={"entity_id": "media_player.wohnzimmer", "state": "idle"}):
            with self.assertRaises(ValueError):
                ha_native.music_assistant_call("media_player.wohnzimmer", "turn_on", {})
            with self.assertRaises(ValueError):
                ha_native.music_assistant_call("media_player.wohnzimmer", "play_media", {
                    "media_id": "artist://daft-punk", "media_type": "playlist", "enqueue": "play",
                })


    def test_voice_permission_domains_exclude_indirect_action_entities(self):
        self.assertTrue(ha_native.voice_entity_supported("light.kueche"))
        self.assertTrue(ha_native.voice_entity_supported("sensor.temperatur"))
        self.assertFalse(ha_native.voice_entity_supported("script.gute_nacht"))
        self.assertFalse(ha_native.voice_entity_supported("scene.abend"))
        self.assertFalse(ha_native.voice_entity_supported("automation.nacht"))
        self.assertFalse(ha_native.voice_entity_supported("button.reboot"))


    def test_authorized_entity_state_denies_before_reading_unapproved_entity(self):
        with patch.object(ha_native, "_load_permissions", return_value={"entity_ids": []}), \
             patch.object(ha_native, "_request") as request:
            with self.assertRaises(PermissionError):
                ha_native.authorized_entity_state("media_player.wohnzimmer")
            request.assert_not_called()

    def test_authorized_entity_state_checks_live_policy_before_reading(self):
        expected = {"entity_id": "media_player.wohnzimmer", "state": "playing"}
        with patch.object(ha_native, "_load_permissions", return_value={"entity_ids": ["media_player.wohnzimmer"]}), \
             patch.object(ha_native, "verify_voice_assistant_policy", return_value={"synchronized": True}), \
             patch.object(ha_native, "_request", return_value=expected) as request:
            result = ha_native.authorized_entity_state("media_player.wohnzimmer")
        self.assertEqual(result, expected)
        request.assert_called_once_with("GET", "/states/media_player.wohnzimmer")


    def test_generic_light_command_uses_the_speaking_speakers_ha_area(self):
        import json
        import tempfile
        from pathlib import Path
        kitchen_speaker_id = "a" * 32
        catalog = [
            {"entity_id": "media_player.google_home_kueche", "name": "Google Home Küche",
             "domain": "media_player", "device_id": kitchen_speaker_id, "area_id": "kitchen",
             "area": "Küche", "state": "idle", "allowed": False},
            {"entity_id": "light.kueche", "name": "Küchenlicht", "domain": "light",
             "device_id": "b" * 32, "area_id": "kitchen", "area": "Küche",
             "state": "off", "allowed": True},
            {"entity_id": "light.wohnzimmer", "name": "Wohnzimmerlicht", "domain": "light",
             "device_id": "c" * 32, "area_id": "living", "area": "Wohnzimmer",
             "state": "off", "allowed": True},
        ]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "ha_local_assist.json").write_text(
                json.dumps({"device_id": kitchen_speaker_id}), encoding="utf-8"
            )
            with patch.object(ha_native, "snapshot", return_value={"entities": catalog}), \
                 patch.object(ha_native, "call_service") as service, \
                 patch("voice_audit.record"), \
                 patch("voice_watchdog.record_execution"):
                response = ha_native_voice.handle("Licht an", root)
        self.assertIn("Küchenlicht", response)
        service.assert_called_once_with({
            "entity_id": "light.kueche", "service": "turn_on", "service_data": {}
        })

    def test_explicit_room_overrides_google_home_speakers_room(self):
        import json
        import tempfile
        from pathlib import Path
        kitchen_speaker_id = "a" * 32
        catalog = [
            {"entity_id": "media_player.google_home_kueche", "name": "Google Home Küche",
             "domain": "media_player", "device_id": kitchen_speaker_id, "area_id": "kitchen",
             "area": "Küche", "state": "idle", "allowed": False},
            {"entity_id": "light.kueche", "name": "Küchenlicht", "domain": "light",
             "device_id": "b" * 32, "area_id": "kitchen", "area": "Küche",
             "state": "off", "allowed": True},
            {"entity_id": "light.wohnzimmer", "name": "Wohnzimmerlicht", "domain": "light",
             "device_id": "c" * 32, "area_id": "living", "area": "Wohnzimmer",
             "state": "off", "allowed": True},
        ]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "ha_local_assist.json").write_text(
                json.dumps({"device_id": kitchen_speaker_id}), encoding="utf-8"
            )
            with patch.object(ha_native, "snapshot", return_value={"entities": catalog}), \
                 patch.object(ha_native, "call_service") as service, \
                 patch("voice_audit.record"), \
                 patch("voice_watchdog.record_execution"):
                response = ha_native_voice.handle("Licht im Wohnzimmer an", root)
        self.assertIn("Wohnzimmerlicht", response)
        service.assert_called_once_with({
            "entity_id": "light.wohnzimmer", "service": "turn_on", "service_data": {}
        })


if __name__ == "__main__":
    unittest.main()
