import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / "spoofoogle/rootfs/opt/spoofoogle/app"
sys.path.insert(0, str(APP))

import ha_native
_messages = types.ModuleType("speech_system_messages")
_messages.message = lambda *args, **kwargs: "test message"
sys.modules.setdefault("speech_system_messages", _messages)
import ha_local_assist
import voice_audit
import voice_watchdog


class GoogleAssistantBridgeTests(unittest.TestCase):
    def test_yaml_exports_only_voicehub_allowlist_and_area_names(self):
        rows = [
            {"entity_id": "light.kitchen", "name": 'Kitchen "Main"',
             "area": "Küche", "domain": "light"},
            {"entity_id": "sensor.temperature", "name": "Temperature",
             "area": "Nicht zugeordnet", "domain": "sensor"},
        ]
        with patch.object(ha_native, "_catalog", return_value=rows), \\
             patch.object(ha_native, "_load_permissions", return_value={
                 "entity_ids": ["light.kitchen"]
             }), \\
             patch.object(ha_native, "voice_entity_supported", return_value=True):
            from google_assistant_bridge import generate
            result = generate("home-assistant-12345")
        self.assertEqual(result["entity_count"], 1)
        self.assertIn('"light.kitchen":', result["yaml"])
        self.assertIn('name: "Kitchen \\"Main\\""', result["yaml"])
        self.assertIn('room: "Küche"', result["yaml"])
        self.assertNotIn("sensor.temperature", result["yaml"])
        self.assertIn("expose_by_default: false", result["yaml"])

    def test_rejects_invalid_project_id(self):
        from google_assistant_bridge import generate
        with self.assertRaises(ValueError):
            generate("../not-a-project")

    def test_rejects_stale_allowlist_entries(self):
        with patch.object(ha_native, "_catalog", return_value=[]), \\
             patch.object(ha_native, "_load_permissions", return_value={
                 "entity_ids": ["light.missing"]
             }):
            from google_assistant_bridge import generate
            with self.assertRaises(ValueError):
                generate("home-assistant-12345")


class VoiceHubSecurityTests(unittest.TestCase):
    def test_assist_policy_requires_exact_local_and_cloud_exposures(self):
        with patch.object(ha_native, "_load_permissions", return_value={"entity_ids": ["light.kitchen"]}), \
             patch.object(ha_native, "_websocket_commands", return_value=[
                 {"exposed_entities": {"light.kitchen": {"conversation": True}}},
                 {"expose_new": False},
                 {"expose_new": False},
             ]):
            result = ha_native.verify_voice_assistant_policy()
        self.assertTrue(result["synchronized"])
        self.assertEqual(result["google_cloud_exposed_count"], 0)

    def test_assist_policy_rejects_unapproved_and_google_exposed_entities(self):
        with patch.object(ha_native, "_load_permissions", return_value={"entity_ids": ["light.kitchen"]}), \
             patch.object(ha_native, "_websocket_commands", return_value=[
                 {"exposed_entities": {
                     "light.kitchen": {"conversation": True},
                     "switch.garage": {"conversation": True, "cloud.google_assistant": True},
                 }},
                 {"expose_new": True},
                 {"expose_new": False},
             ]):
            result = ha_native.verify_voice_assistant_policy()
        self.assertFalse(result["synchronized"])
        self.assertEqual(result["google_cloud_exposed_count"], 1)

    def test_assist_area_and_domain_targets_intersect(self):
        catalog = [
            {"entity_id": "light.kitchen", "name": "Kitchen Light", "device_name": "Kitchen",
             "area": "Kitchen", "area_id": "kitchen", "floor_id": "ground",
             "domain": "light", "device_class": "light", "state": "on"},
            {"entity_id": "sensor.kitchen_temp", "name": "Temperature", "device_name": "Sensor",
             "area": "Kitchen", "area_id": "kitchen", "floor_id": "ground",
             "domain": "sensor", "device_class": "temperature", "state": "20"},
            {"entity_id": "light.bedroom", "name": "Bedroom Light", "device_name": "Bedroom",
             "area": "Bedroom", "area_id": "bedroom", "floor_id": "upstairs",
             "domain": "light", "device_class": "light", "state": "off"},
        ]
        with patch.object(ha_native, "_catalog", return_value=catalog), \
             patch.object(ha_native, "_load_permissions", return_value={
                 "entity_ids": [item["entity_id"] for item in catalog]
             }):
            result = ha_native.resolve_conversation_targets([
                {"type": "area", "id": "kitchen"},
                {"type": "domain", "id": "light"},
            ])
        self.assertEqual([item["entity_id"] for item in result], ["light.kitchen"])

    def test_specific_entity_target_is_not_expanded_to_whole_area(self):
        catalog = [
            {"entity_id": "light.kitchen", "name": "Kitchen Light", "device_name": "Kitchen",
             "area": "Kitchen", "area_id": "kitchen", "floor_id": "ground",
             "domain": "light", "device_class": "light", "state": "on"},
            {"entity_id": "light.kitchen_strip", "name": "Kitchen Strip", "device_name": "Kitchen",
             "area": "Kitchen", "area_id": "kitchen", "floor_id": "ground",
             "domain": "light", "device_class": "light", "state": "off"},
        ]
        with patch.object(ha_native, "_catalog", return_value=catalog), \
             patch.object(ha_native, "_load_permissions", return_value={
                 "entity_ids": [item["entity_id"] for item in catalog]
             }):
            result = ha_native.resolve_conversation_targets([
                {"type": "area", "id": "kitchen"},
                {"type": "domain", "id": "light"},
                {"type": "entity", "id": "light.kitchen"},
            ])
        self.assertEqual([item["entity_id"] for item in result], ["light.kitchen"])

    def test_native_conversation_uses_supervisor_websocket(self):
        response = {"response": {"response_type": "action_done", "data": {"success": [], "failed": []}}}
        with patch.object(ha_native, "_websocket_commands", return_value=[response]) as websocket:
            result = ha_native.conversation_process({"text": "Licht an", "language": "de"})
        self.assertEqual(result, response)
        websocket.assert_called_once_with([("conversation/process", {
            "text": "Licht an", "language": "de", "agent_id": "conversation.home_assistant"
        })])

    def test_native_conversation_rejects_invalid_payload(self):
        with self.assertRaises(ValueError):
            ha_native.conversation_process({"text": " "})
        with self.assertRaises(ValueError):
            ha_native.conversation_process({"text": "Licht an", "token": "not-allowed"})

    def test_device_command_without_assist_match_does_not_fall_through_to_llm(self):
        with patch.object(ha_native, "_catalog", return_value=[]):
            self.assertTrue(ha_local_assist._looks_like_device_command("Schalte das Licht im Wohnzimmer an"))
            self.assertTrue(ha_local_assist._looks_like_device_command("Stoppe den Saugroboter"))

    def test_custom_ha_entity_name_is_detected_for_fail_closed_routing(self):
        with patch.object(ha_native, "_catalog", return_value=[
            {"name": "Carportstrahler", "entity_id": "light.carportstrahler"}
        ]):
            self.assertTrue(ha_local_assist._looks_like_device_command("Bitte Carportstrahler einschalten"))

    def test_voice_history_persists_speaker_and_controlled_entities(self):
        with tempfile.TemporaryDirectory() as folder:
            data_dir = Path(folder) / "data"
            root = Path(folder) / "runtime" / "device_agents" / "0123456789abcdef" / "app"
            root.mkdir(parents=True)
            (root / "voice_device.json").write_text(json.dumps({
                "name": "Google Home Küche", "room": "Küche", "ha_device_id": "ha-device-id"
            }), encoding="utf-8")
            with patch.dict(os.environ, {"SPOOFOOGLE_DATA_DIR": str(data_dir)}):
                voice_audit.record(root, "Licht Küche an", status="success",
                    response="Küchenlicht eingeschaltet.", targets=[{
                        "entity_id": "light.kueche", "name": "Küchenlicht",
                        "device_name": "Küche", "area": "Küche", "service": "turn_on"
                    }], route="conversation")
                rows = voice_audit.recent(10)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["speaker"]["name"], "Google Home Küche")
        self.assertEqual(rows[0]["targets"][0]["entity_id"], "light.kueche")

    def test_watchdog_telemetry_is_shared_between_worker_processes(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"SPOOFOOGLE_DATA_DIR": folder}):
                voice_watchdog.record_execution(False, "HA call failed")
                snapshot = voice_watchdog.snapshot()
                runtime = json.loads((Path(folder) / "voice_watchdog_runtime.json").read_text(encoding="utf-8"))
        self.assertFalse(snapshot["last_command_ok"])
        self.assertGreaterEqual(snapshot["command_failures"], 1)
        self.assertEqual(runtime["last_command_message"], "HA call failed")


    def test_voice_tool_policy_allows_only_explicitly_read_only_tools(self):
        from types import SimpleNamespace
        import voice_tool_policy
        readonly = SimpleNamespace(name="ha_get_state", annotations=SimpleNamespace(readOnlyHint=True))
        known_without_hint = SimpleNamespace(name="ha_search", annotations=None)
        writer = SimpleNamespace(name="ha_remove_device", annotations=SimpleNamespace(readOnlyHint=False))
        unknown = SimpleNamespace(name="custom_tool", annotations=None)
        service_writer = SimpleNamespace(name="ha_call_service", annotations=SimpleNamespace(readOnlyHint=True))
        self.assertTrue(voice_tool_policy.allow_tool(readonly))
        self.assertTrue(voice_tool_policy.allow_tool(known_without_hint))
        self.assertFalse(voice_tool_policy.allow_tool(writer))
        self.assertFalse(voice_tool_policy.allow_tool(unknown))
        self.assertFalse(voice_tool_policy.allow_tool(service_writer))
        self.assertEqual(voice_tool_policy.filter_tools(
            [readonly, known_without_hint, writer, unknown, service_writer]
        ), [readonly, known_without_hint])
        self.assertFalse(voice_tool_policy.allow_call("ha_call_service", service_writer))

    def test_general_ai_backend_overlay_hides_service_write_tool(self):
        from pathlib import Path
        backend = APP / "openai_api_backend.py"
        source = backend.read_text(encoding="utf-8")
        self.assertIn("from voice_tool_policy import filter_tools", source)
        self.assertIn("from voice_tool_policy import allow_call", source)
        self.assertIn("if call.name=='ha_call_service':raise PermissionError", source)

    def test_codex_voice_backend_disables_general_ha_mcp(self):
        from pathlib import Path
        backend = APP / "codex_backend.py"
        source = backend.read_text(encoding="utf-8")
        self.assertIn('mcp_servers.home-assistant.enabled=false', source)
        self.assertNotIn('approval_mode="approve"', source)


    def test_native_assist_policy_is_checked_for_every_conversation(self):
        from ha_local_assist import Router
        router = Router()
        with patch.object(ha_native, "verify_voice_assistant_policy", return_value={"synchronized": True}) as verify:
            router.ensure_policy()
            router.ensure_policy()
        self.assertEqual(verify.call_count, 2)


    def test_local_media_controls_use_only_native_allowlist_checked_ha_helpers(self):
        source = (APP / "local_music.py").read_text(encoding="utf-8")
        self.assertIn("from ha_native import authorized_entity_state, call_service, music_assistant_call", source)
        self.assertNotIn("ha_call_service", source)
        self.assertNotIn("\n            after = entity_state(entity)", source)

    def test_primary_speaker_history_is_not_mislabeled_as_managed_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "spoofoogle" / "app"
            root.mkdir(parents=True)
            result = voice_audit._speaker(root)
        self.assertEqual(result["key"], "primary")


    def test_speaker_binding_preserves_upstream_setup_import_contract(self):
        import ast
        binding_tree = ast.parse((APP / "speaker_ha_binding.py").read_text(encoding="utf-8"))
        setup_tree = ast.parse((APP / "speaker_setup.py").read_text(encoding="utf-8"))
        exported = any(
            isinstance(node, (ast.Assign, ast.AnnAssign))
            and any(
                isinstance(target, ast.Name) and target.id == "BINDING_MESSAGES"
                for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
            )
            for node in binding_tree.body
        )
        imported = any(
            isinstance(node, ast.ImportFrom)
            and node.module == "speaker_ha_binding"
            and any(alias.name == "BINDING_MESSAGES" for alias in node.names)
            for node in setup_tree.body
        )
        self.assertTrue(exported, "speaker_ha_binding must export BINDING_MESSAGES")
        self.assertTrue(imported, "speaker_setup depends on BINDING_MESSAGES")



if __name__ == "__main__":
    unittest.main()
