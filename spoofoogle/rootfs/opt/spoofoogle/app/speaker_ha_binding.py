"""Read-only Google Cast to Home Assistant binding using the native Supervisor API."""
import logging
from pathlib import Path
from panel_data import read_json, atomic_json

def bind(profile, root, client=None):
    from ha_native import speaker_binding
    binding = speaker_binding(profile["id"])
    binding["expected_mac"] = profile["mac"]

    # Music Assistant discovery remains optional; native Cast room/device
    # binding does not depend on MCP.
    try:
        from ai_backend_settings import optional_mcp_connection
        if optional_mcp_connection(root):
            from ha_entity_catalog import Client
            from ha_local_assist import unpack
            from speaker_music_binding import discover
            mcp_client = client or Client(timeout=3)
            def tool(name, args):
                return unpack(mcp_client.rpc("tools/call", {"name": name, "arguments": args}))
            music = discover(profile["id"], tool)
            if music:
                binding.update(music)
    except (ImportError, OSError, ValueError, RuntimeError, TimeoutError) as error:
        logging.info("[speaker-binding] optional Music Assistant discovery unavailable: %s", type(error).__name__)

    path = Path(root) / "device_agent_bindings.json"
    bindings = read_json(path, {})
    old = bindings.get(profile["id"], {})
    for key in ("music_assistant_entity_id", "music_assistant_config_entry_id"):
        if key in old and key not in binding:
            binding[key] = old[key]
    bindings[profile["id"]] = binding
    atomic_json(path, bindings)

    from device_onboarding import key_for
    saved_path = Path(root).parent / "runtime/device_profiles" / (key_for(profile["id"]) + ".json")
    saved = read_json(saved_path, {})
    if saved.get("id") == profile["id"] and saved.get("mac") == profile["mac"]:
        saved.update(room=binding["room"], agent_available=True)
        saved.pop("standalone", None)
        atomic_json(saved_path, saved)
    return binding
