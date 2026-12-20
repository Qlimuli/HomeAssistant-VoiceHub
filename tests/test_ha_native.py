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


if __name__ == "__main__":
    unittest.main()
