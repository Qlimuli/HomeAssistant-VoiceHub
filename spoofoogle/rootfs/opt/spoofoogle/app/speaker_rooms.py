"""Speaker room assignment through Home Assistant's native device registry."""
import time
from pathlib import Path
from panel_data import read_json, atomic_json
from ha_native import areas, device_registry, set_device_area

BUSY = {"active", "starting", "stopping", "testing", "queued", "restarting", "address_changed"}

def _targets(speaker, root):
    devices = device_registry()
    binding = read_json(Path(root) / "device_agent_bindings.json", {}).get(speaker.get("discovery_id"), {})
    device_id = binding.get("ha_device_id")
    if not device_id and speaker.get("driver") == "primary":
        from speaker_registry import primary_identity
        primary_entity = primary_identity(root).get("cast_entity_id")
        if primary_entity:
            for candidate in devices:
                if any(entity.get("entity_id") == primary_entity for entity in candidate.get("entities", [])):
                    device_id = candidate.get("id")
                    break
    if not device_id and speaker.get("discovery_id"):
        from speaker_ha_binding import uuid_text
        matches = [device for device in devices if any(
            isinstance(pair, (list, tuple)) and len(pair) == 2 and pair[0] == "cast"
            and uuid_text(pair[1]) == uuid_text(speaker["discovery_id"])
            for pair in device.get("identifiers", [])
        )]
        if len(matches) != 1:
            raise ValueError("Google-Cast-Gerät wurde nicht eindeutig in Home Assistant gefunden.")
        device_id = matches[0]["id"]
    device = next((item for item in devices if item.get("id") == device_id), None)
    if device is None:
        raise ValueError("Das zugeordnete Google-Cast-Gerät ist in Home Assistant nicht verfügbar.")
    entities = [item for item in device.get("entities", [])
                if item.get("platform") == "cast" and str(item.get("entity_id", "")).startswith("media_player.")]
    if len(entities) != 1:
        raise ValueError("Die Google-Cast-Media-Player-Entität ist nicht eindeutig.")
    targets = [device]
    if speaker.get("driver") == "primary":
        original = read_json(Path(root).parent / "runtime/speaker_primary.json", {})
        native_id = original.get("ha_policy", {}).get("device_id")
        if native_id and native_id != device_id:
            native_device = next((item for item in devices if item.get("id") == native_id), None)
            if native_device is None:
                raise ValueError("Das zugeordnete Assist-Gerät ist in Home Assistant nicht verfügbar.")
            targets.append(native_device)
    return device, entities[0]["entity_id"], targets

def _version(targets):
    return {item["id"]: item.get("area_id") for item in targets}

def _view(speaker, root):
    device, entity, targets = _targets(speaker, root)
    return {"speaker_id": speaker["speaker_id"], "area_id": device.get("area_id"),
            "expected": _version(targets), "areas": areas(),
            "can_save": speaker["status"] not in BUSY,
            "message": "Schalte zuerst den Lautsprecher aus, bevor du den Raum änderst." if speaker["status"] in BUSY else ""}

def read(speaker_id, root, client=None):
    from speaker_registry import canonical_id, resolve
    from speaker_settings import initialize
    initialize(root)
    return _view(resolve(canonical_id(speaker_id, root), root), root)

def save(speaker_id, area_id, expected, root, client=None):
    from speaker_registry import canonical_id, resolve
    from device_onboarding import _LOCK, profile_path
    from speaker_settings import initialize, config_lock, _materialize
    root = Path(root)
    initialize(root)
    if not isinstance(area_id, str) or not area_id or not isinstance(expected, dict):
        raise ValueError("Wähle einen existierenden Raum und lade die aktuelle Zuordnung neu.")
    with _LOCK:
        speaker = resolve(canonical_id(speaker_id, root), root)
        if speaker["status"] in BUSY:
            raise ValueError("Schalte zuerst den Lautsprecher aus, bevor du den Raum änderst.")
        if speaker["driver"] != "primary" and not speaker["profile_ready"]:
            raise ValueError("Prüfe zuerst die Verbindung zu diesem Lautsprecher.")
        catalog = areas()
        selected_area = next((item for item in catalog if item["id"] == area_id), None)
        if selected_area is None:
            raise ValueError("Der Raum existiert nicht mehr in Home Assistant.")
        device, entity, targets = _targets(speaker, root)
        if expected != _version(targets):
            raise ValueError("Die Gerätezuordnung wurde geändert. Öffne die Raum-Auswahl erneut.")
        atomic_json(root.parent / "runtime/speaker_room_previous.json",
                    {"timestamp": time.time(), "speaker_id": speaker_id, "areas": expected})
        for target in targets:
            if target.get("area_id") != area_id:
                set_device_area(target["id"], area_id)
        after_device, after_entity, after_targets = _targets(speaker, root)
        if any(item.get("area_id") != area_id for item in after_targets) or after_device["id"] != device["id"] or after_entity != entity:
            raise RuntimeError("Home Assistant hat die neue Raumzuordnung nicht bestätigt.")
        with config_lock(root):
            room = selected_area["name"]
            if speaker["driver"] == "primary":
                path = root.parent / "runtime/speaker_primary.json"
                original = read_json(path, {})
                original["voice_device"]["room"] = room
                atomic_json(path, original)
                _materialize(root, speaker_id)
            else:
                path = profile_path(root, speaker_id)
                profile = read_json(path, {})
                if profile.get("id") != speaker["discovery_id"]:
                    raise ValueError("Das Lautsprecherprofil wurde geändert. Lade die Seite neu.")
                bindings_path = root / "device_agent_bindings.json"
                bindings = read_json(bindings_path, {})
                binding = bindings.get(profile["id"], {})
                binding.update(room=room, ha_area_id=area_id, ha_device_id=device["id"],
                               cast_entity_id=entity, expected_mac=profile["mac"])
                bindings[profile["id"]] = binding
                atomic_json(bindings_path, bindings)
                profile.update(room=room, agent_available=True)
                profile.pop("standalone", None)
                atomic_json(path, profile)
                _materialize(root, speaker_id, profile=profile)
        return {"ok": True, "speaker_id": speaker_id, "room": room, "area_id": area_id,
                "expected": _version(after_targets)}
