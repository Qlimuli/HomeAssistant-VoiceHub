"""Read-only Google Cast to Home Assistant binding using the native Supervisor API."""
import logging
from pathlib import Path
from panel_data import read_json, atomic_json

BINDING_MESSAGES = {
    "ha_cast_missing": "Google-Cast-Lautsprecher wurde in Home Assistant nicht gefunden.",
    "ha_cast_ambiguous": "Google-Cast-Lautsprecher ist in Home Assistant nicht eindeutig.",
    "ha_cast_entity_missing": "Media-Player-Entität des Lautsprechers wurde nicht eindeutig gefunden.",
    "ha_area_missing": "Weise den Lautsprecher zuerst einem Raum in Home Assistant zu.",
    "ha_area_name_missing": "Der Raumname konnte nicht aus Home Assistant gelesen werden.",
    "ha_cast_catalog_incomplete": "Die Google-Cast-Geräteliste in Home Assistant ist unvollständig.",
}

class HABindingError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(BINDING_MESSAGES.get(code, "Home-Assistant-Gerätezuordnung fehlgeschlagen."))

def uuid_text(value):
    return str(value).replace("-", "").lower()

def select_device(devices, discovery_id, require_area=True):
    matches = [device for device in devices if any(
        isinstance(pair, (list, tuple)) and len(pair) == 2 and pair[0] == "cast"
        and uuid_text(pair[1]) == uuid_text(discovery_id)
        for pair in device.get("identifiers", [])
    )]
    if not matches:
        raise HABindingError("ha_cast_missing")
    if len(matches) != 1:
        raise HABindingError("ha_cast_ambiguous")
    device = matches[0]
    entities = [entity for entity in device.get("entities", [])
                if entity.get("platform") == "cast"
                and str(entity.get("entity_id", "")).startswith("media_player.")]
    if len(entities) != 1:
        raise HABindingError("ha_cast_entity_missing")
    area = device.get("effective_area_id") or device.get("area_id")
    if require_area and not area:
        raise HABindingError("ha_area_missing")
    return device, entities[0]["entity_id"], area

def area_name(area_id, catalog):
    names = [row.get("name") for row in catalog if row.get("id") == area_id]
    if len(names) != 1 or not isinstance(names[0], str) or not names[0].strip():
        raise HABindingError("ha_area_name_missing")
    return names[0].strip()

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
    except (OSError, ValueError, RuntimeError, TimeoutError) as error:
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
