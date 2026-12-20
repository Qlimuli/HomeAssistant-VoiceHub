"""Direct, allowlist-enforced Home Assistant access for the Spoofoogle add-on.

Uses the Supervisor's Home Assistant Core API proxy. No external HA-MCP service
is required. Every service call is checked against the locally stored entity
allowlist immediately before dispatch.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "http://supervisor/core/api"
ENTITY_RE = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
MAX_ENTITIES = 10000
MAX_ALLOWED = 1000

# Only entities with a bounded, entity-scoped Assist target can be exposed.
# Scripts/scenes/automations/buttons can fan out to arbitrary other entities
# and therefore break the per-device allowlist guarantee.
VOICE_SAFE_DOMAINS = frozenset({
    "light", "switch", "input_boolean", "fan", "cover", "climate",
    "media_player", "vacuum", "lock", "lawn_mower", "humidifier",
    "water_heater", "valve", "number", "select", "input_select",
    "input_number", "sensor", "binary_sensor", "weather", "sun",
    "person", "device_tracker",
})

def voice_entity_supported(entity_id):
    return isinstance(entity_id, str) and "." in entity_id and entity_id.split(".", 1)[0] in VOICE_SAFE_DOMAINS
TIMEOUT = 8

SERVICE_RULES = {
    "light": {"turn_on": {}, "turn_off": {}, "toggle": {}},
    "switch": {"turn_on": {}, "turn_off": {}, "toggle": {}},
    "input_boolean": {"turn_on": {}, "turn_off": {}, "toggle": {}},
    "fan": {"turn_on": {}, "turn_off": {}, "toggle": {}, "set_percentage": {"percentage": "int"}},
    "cover": {"open_cover": {}, "close_cover": {}, "stop_cover": {}, "set_cover_position": {"position": "int"}},
    "climate": {"set_temperature": {"temperature": "number"}, "set_hvac_mode": {"hvac_mode": "hvac_mode"}},
    "media_player": {
        "turn_on": {}, "turn_off": {}, "media_play_pause": {}, "media_play": {},
        "media_pause": {}, "media_stop": {}, "media_next_track": {}, "media_previous_track": {},
        "volume_up": {}, "volume_down": {}, "volume_mute": {"is_volume_muted": "bool"},
    },
    "lock": {"lock": {}, "unlock": {}},
    "vacuum": {"start": {}, "stop": {}, "pause": {}, "return_to_base": {}},
}

def _data_dir() -> Path:
    return Path(os.environ.get("SPOOFOOGLE_DATA_DIR", "/data/spoofoogle"))

def _permission_path() -> Path:
    return _data_dir() / "ha_native_permissions.json"

def _token() -> str:
    value = os.environ.get("SUPERVISOR_TOKEN", "").strip()
    if not value:
        raise RuntimeError("Home Assistant API ist im Add-on nicht freigeschaltet.")
    return value

def _request(method: str, path: str, data=None):
    body = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        API + path,
        data=body,
        method=method,
        headers={"Authorization": "Bearer " + _token(), "Content-Type": "application/json"},
    )
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=TIMEOUT) as response:
            raw = response.read(8_000_001)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Home Assistant API antwortet mit HTTP {error.code}.") from None
    if len(raw) > 8_000_000:
        raise RuntimeError("Home Assistant API-Antwort ist zu groß.")
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        raise RuntimeError("Home Assistant lieferte eine ungültige API-Antwort.") from None

def _websocket_commands(commands: list[tuple[str, dict]]):
    """Run read-only registry commands on one authenticated HA WebSocket."""
    try:
        import websocket
    except ImportError:
        raise RuntimeError("WebSocket-Abhängigkeit fehlt im Add-on.") from None
    ws = websocket.create_connection(
        "ws://supervisor/core/websocket", timeout=TIMEOUT,
        http_proxy_host=None, http_proxy_port=None,
        origin="http://supervisor",
    )
    try:
        greeting = json.loads(ws.recv())
        if greeting.get("type") != "auth_required":
            raise RuntimeError("Unerwarteter Home-Assistant-WebSocket-Handshake.")
        ws.send(json.dumps({"type": "auth", "access_token": _token()}))
        auth = json.loads(ws.recv())
        if auth.get("type") != "auth_ok":
            raise RuntimeError("Home-Assistant-WebSocket-Authentifizierung fehlgeschlagen.")
        result = []
        for ident, (command, payload) in enumerate(commands, 1):
            ws.send(json.dumps({"id": ident, "type": command, **payload}))
            while True:
                message = json.loads(ws.recv())
                if message.get("id") != ident:
                    continue
                if not message.get("success"):
                    raise RuntimeError("Home-Assistant-Registry konnte nicht gelesen werden.")
                result.append(message.get("result"))
                break
        return result
    finally:
        ws.close()

def _catalog():
    states = _request("GET", "/states")
    if not isinstance(states, list) or len(states) > MAX_ENTITIES:
        raise RuntimeError("Ungültige oder zu große Entity-Liste von Home Assistant.")
    entity_registry, device_registry, area_registry, floor_registry = _websocket_commands([
        ("config/entity_registry/list", {}),
        ("config/device_registry/list", {}),
        ("config/area_registry/list", {}),
        ("config/floor_registry/list", {}),
    ])
    if not all(isinstance(value, list) for value in (entity_registry, device_registry, area_registry, floor_registry)):
        raise RuntimeError("Home-Assistant-Registry ist unvollständig.")
    entities = {row.get("entity_id"): row for row in entity_registry if isinstance(row, dict)}
    devices = {row.get("id"): row for row in device_registry if isinstance(row, dict)}
    areas = {row.get("area_id"): row for row in area_registry if isinstance(row, dict)}
    floors = {row.get("floor_id"): row for row in floor_registry if isinstance(row, dict)}
    output = []
    for state in states:
        if not isinstance(state, dict):
            continue
        entity_id = state.get("entity_id")
        if not isinstance(entity_id, str) or not ENTITY_RE.fullmatch(entity_id):
            continue
        entry = entities.get(entity_id, {})
        if entry.get("disabled_by") or entry.get("hidden_by"):
            continue
        device_id = entry.get("device_id")
        device = devices.get(device_id, {})
        area_id = entry.get("area_id") or device.get("area_id")
        visited = set()
        current_device = device
        while not area_id and current_device.get("via_device_id") and current_device["via_device_id"] not in visited:
            visited.add(current_device["via_device_id"])
            current_device = devices.get(current_device["via_device_id"], {})
            area_id = current_device.get("area_id")
        area = areas.get(area_id, {})
        floor_id = area.get("floor_id")
        attrs = state.get("attributes") or {}
        output.append({
            "entity_id": entity_id,
            "domain": entity_id.split(".", 1)[0],
            "name": str(attrs.get("friendly_name") or entry.get("name") or entry.get("original_name") or entity_id),
            "device_id": device_id,
            "device_name": str(device.get("name_by_user") or device.get("name") or "Weitere Entitäten"),
            "manufacturer": device.get("manufacturer"),
            "model": device.get("model"),
            "area_id": area_id,
            "area": areas.get(area_id, {}).get("name") or "Nicht zugeordnet",
            "floor_id": floor_id,
            "floor": floors.get(floor_id, {}).get("name") if floor_id else None,
            "state": str(state.get("state", "unknown")),
            "unit": attrs.get("unit_of_measurement"),
            "device_class": attrs.get("device_class"),
            "hvac_modes": attrs.get("hvac_modes") if isinstance(attrs.get("hvac_modes"), list) else [],
        })
    output.sort(key=lambda item: (item["area"].casefold(), item["device_name"].casefold(), item["domain"], item["name"].casefold()))
    return output

def _load_permissions():
    try:
        value = json.loads(_permission_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        value = {"entity_ids": []}
    ids = value.get("entity_ids", []) if isinstance(value, dict) else []
    if not isinstance(ids, list):
        ids = []
    ids = sorted({item for item in ids if isinstance(item, str)
                   and ENTITY_RE.fullmatch(item) and voice_entity_supported(item)})
    return {"entity_ids": ids}

def _revision(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()

def _write_permissions(value):
    path = _permission_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, pending = tempfile.mkstemp(prefix=".ha-permissions-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump(value, output, ensure_ascii=False, indent=2)
            output.write("\n")
        os.chmod(pending, 0o600)
        os.replace(pending, path)
    finally:
        if os.path.exists(pending):
            os.unlink(pending)


def _chunks(items, size=250):
    for offset in range(0, len(items), size):
        yield items[offset:offset + size]


def _exposure_state(catalog=None):
    exposed, assist_default, google_default = _websocket_commands([
        ("homeassistant/expose_entity/list", {}),
        ("homeassistant/expose_new_entities/get", {"assistant": "conversation"}),
        ("homeassistant/expose_new_entities/get", {"assistant": "cloud.google_assistant"}),
    ])
    if not isinstance(exposed, dict) or not isinstance(exposed.get("exposed_entities"), dict):
        raise RuntimeError("Home Assistant lieferte keinen gültigen Assist-Freigabestatus.")
    mapping = exposed["exposed_entities"]
    allowed = set(_load_permissions()["entity_ids"])
    conversation_on = {ident for ident, flags in mapping.items()
                       if isinstance(flags, dict) and flags.get("conversation") is True}
    google_on = {ident for ident, flags in mapping.items()
                 if isinstance(flags, dict) and flags.get("cloud.google_assistant") is True}
    assist_missing = sorted(allowed - conversation_on)
    assist_extra = sorted(conversation_on - allowed)
    google_extra = sorted(google_on)
    return {
        "conversation_expose_new": bool(assist_default.get("expose_new", True)) if isinstance(assist_default, dict) else True,
        "google_expose_new": bool(google_default.get("expose_new", True)) if isinstance(google_default, dict) else True,
        "conversation_exposed_count": len(conversation_on),
        "google_exposed_count": len(google_on),
        "assist_missing": assist_missing[:50],
        "assist_extra": assist_extra[:50],
        "google_exposed": google_extra[:50],
        "synchronized": (isinstance(assist_default, dict) and assist_default.get("expose_new") is False
                         and isinstance(google_default, dict) and google_default.get("expose_new") is False
                         and not assist_missing and not assist_extra and not google_extra),
    }


def verify_voice_assistant_policy():
    exposed, assist_default, google_default = _websocket_commands([
        ("homeassistant/expose_entity/list", {}),
        ("homeassistant/expose_new_entities/get", {"assistant": "conversation"}),
        ("homeassistant/expose_new_entities/get", {"assistant": "cloud.google_assistant"}),
    ])
    if not isinstance(exposed, dict) or not isinstance(exposed.get("exposed_entities"), dict):
        raise RuntimeError("Home Assistant lieferte keinen gültigen Assist-Freigabestatus.")
    mapping = exposed["exposed_entities"]
    allowed = set(_load_permissions()["entity_ids"])
    conversation_on = {ident for ident, flags in mapping.items()
                       if isinstance(flags, dict) and flags.get("conversation") is True}
    google_on = {ident for ident, flags in mapping.items()
                 if isinstance(flags, dict) and flags.get("cloud.google_assistant") is True}
    synchronized = (
        isinstance(assist_default, dict) and assist_default.get("expose_new") is False
        and isinstance(google_default, dict) and google_default.get("expose_new") is False
        and conversation_on == allowed and not google_on
    )
    return {
        "synchronized": synchronized,
        "conversation_allowed_count": len(conversation_on),
        "google_cloud_exposed_count": len(google_on),
        "conversation_expose_new": assist_default.get("expose_new") if isinstance(assist_default, dict) else None,
        "google_expose_new": google_default.get("expose_new") if isinstance(google_default, dict) else None,
    }


def apply_voice_assistant_policy(entity_ids=None):
    """Make HA Assist the only HA voice assistant allowed to see Voice Hub devices."""
    catalog = _catalog()
    all_ids = sorted({item["entity_id"] for item in catalog})
    if entity_ids is None:
        stored = _load_permissions()["entity_ids"]
        allowed = sorted(set(stored) & set(all_ids))
        if allowed != sorted(set(stored)):
            _write_permissions({"entity_ids": allowed, "updated_at": int(time.time())})
    else:
        allowed = sorted(set(entity_ids))
    if not set(allowed).issubset(set(all_ids)):
        raise ValueError("Die Freigabeliste enthält nicht mehr vorhandene Entitäten.")
    if any(not voice_entity_supported(item) for item in allowed):
        raise ValueError("Scripts, Szenen, Automationen, Buttons und nicht unterstützte Entitätstypen bleiben gesperrt.")
    exposure_rows = _websocket_commands([("homeassistant/expose_entity/list", {})])[0]
    exposed_ids = list((exposure_rows or {}).get("exposed_entities", {}).keys()) if isinstance(exposure_rows, dict) else []
    clear_ids = sorted(set(all_ids) | set(exposed_ids))
    commands = [
        ("homeassistant/expose_new_entities/set", {"assistant": "conversation", "expose_new": False}),
        ("homeassistant/expose_new_entities/set", {"assistant": "cloud.google_assistant", "expose_new": False}),
    ]
    for chunk in _chunks(clear_ids):
        commands.append(("homeassistant/expose_entity", {
            "assistants": ["conversation"], "entity_ids": chunk, "should_expose": False,
        }))
        commands.append(("homeassistant/expose_entity", {
            "assistants": ["cloud.google_assistant"], "entity_ids": chunk, "should_expose": False,
        }))
    for chunk in _chunks(allowed):
        commands.append(("homeassistant/expose_entity", {
            "assistants": ["conversation"], "entity_ids": chunk, "should_expose": True,
        }))
    _websocket_commands(commands)
    verified = _exposure_state(catalog)
    if not verified["synchronized"]:
        raise RuntimeError("Home Assistant hat die lokale Assist-Freigabe nicht vollständig bestätigt.")
    return verified


def _save_permissions(entity_ids, expected_revision):
    if not isinstance(entity_ids, list) or len(entity_ids) > MAX_ALLOWED:
        raise ValueError("Wähle höchstens 1.000 Geräte-Entitäten aus.")
    if any(not isinstance(item, str) or not ENTITY_RE.fullmatch(item) for item in entity_ids):
        raise ValueError("Die Freigabeliste enthält eine ungültige Entity-ID.")
    current = _load_permissions()
    if not isinstance(expected_revision, str) or expected_revision != _revision(current):
        raise ValueError("Die Freigabeliste wurde zwischenzeitlich geändert. Bitte neu laden.")
    catalog = _catalog()
    existing = {item["entity_id"] for item in catalog}
    proposed = sorted(set(entity_ids))
    if not set(proposed).issubset(existing):
        raise ValueError("Mindestens eine ausgewählte Entität existiert nicht mehr in Home Assistant.")
    if any(not voice_entity_supported(item) for item in proposed):
        raise ValueError("Scripts, Szenen, Automationen, Buttons und nicht unterstützte Entitätstypen können nicht freigegeben werden. Sie können indirekt andere Geräte steuern.")
    value = {"entity_ids": proposed, "updated_at": int(time.time())}
    _write_permissions(value)
    try:
        apply_voice_assistant_policy(proposed)
    except Exception as error:
        _write_permissions(current)
        try:
            apply_voice_assistant_policy(current["entity_ids"])
        except Exception:
            pass
        raise RuntimeError("Home Assistant konnte die lokale Assist-Freigabe nicht bestätigen. Es wurde kein erfolgreicher Speichervorgang gemeldet.") from error
    return snapshot()


def conversation_process(data):
    """Run HA's built-in local conversation agent over the Supervisor WebSocket."""
    if not isinstance(data, dict) or set(data) - {"text", "language", "agent_id", "conversation_id", "device_id", "satellite_id"}:
        raise ValueError("Ungültige Home-Assistant-Konversationsanfrage.")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise ValueError("Der erkannte Sprachbefehl ist leer oder zu lang.")
    payload = dict(data)
    payload["agent_id"] = payload.get("agent_id") or "conversation.home_assistant"
    result = _websocket_commands([("conversation/process", payload)])[0]
    if not isinstance(result, dict) or not isinstance(result.get("response"), dict):
        raise RuntimeError("Home Assistant hat keine gültige Sprachantwort geliefert.")
    return result


def resolve_conversation_targets(targets):
    """Resolve Assist success/failure selectors to the exact allowlisted HA entities."""
    catalog = _catalog()
    permissions = set(_load_permissions()["entity_ids"])
    rows = [item for item in targets if isinstance(item, dict)] if isinstance(targets, list) else []
    entity_ids = set()
    device_ids = set()
    areas = set()
    floors = set()
    domains = set()
    device_classes = set()
    for target in rows:
        kind, ident = target.get("type"), target.get("id")
        if not isinstance(ident, str) or not ident:
            continue
        if kind == "entity":
            entity_ids.add(ident)
        elif kind == "device":
            device_ids.add(ident)
        elif kind == "area":
            areas.add(ident)
        elif kind == "floor":
            floors.add(ident)
        elif kind == "domain":
            domains.add(ident)
        elif kind == "device_class":
            device_classes.add(ident)

    selected = []
    if entity_ids:
        selected = [item for item in catalog if item["entity_id"] in entity_ids]
    else:
        for item in catalog:
            if device_ids and item.get("device_id") not in device_ids:
                continue
            if areas and item.get("area_id") not in areas:
                continue
            if floors and item.get("floor_id") not in floors:
                continue
            if domains and item.get("domain") not in domains:
                continue
            if device_classes and item.get("device_class") not in device_classes:
                continue
            if not (device_ids or areas or floors or domains or device_classes):
                continue
            selected.append(item)

    output = []
    for item in selected:
        if item["entity_id"] not in permissions:
            continue
        output.append({
            "entity_id": item["entity_id"], "name": item["name"],
            "device_name": item["device_name"], "area": item["area"],
            "domain": item["domain"], "state": item["state"],
        })
    return output



def speaker_binding(discovery_id):
    """Resolve a Google Cast UUID against HA's local device/entity registries."""
    if not isinstance(discovery_id, str) or not discovery_id or len(discovery_id) > 128:
        raise ValueError("Ungültige Cast-Gerätekennung.")
    devices, entity_rows, area_rows = _websocket_commands([
        ("config/device_registry/list", {}),
        ("config/entity_registry/list", {}),
        ("config/area_registry/list", {}),
    ])
    wanted = discovery_id.replace("-", "").lower()
    matches = []
    for device in devices:
        identifiers = device.get("identifiers", [])
        if any(isinstance(pair, (list, tuple)) and len(pair) == 2
               and pair[0] == "cast"
               and str(pair[1]).replace("-", "").lower() == wanted
               for pair in identifiers):
            matches.append(device)
    if len(matches) != 1:
        raise ValueError("Google-Cast-Gerät wurde in Home Assistant nicht eindeutig gefunden.")
    device = matches[0]
    entities = [row for row in entity_rows
                if row.get("device_id") == device.get("id")
                and row.get("platform") == "cast"
                and str(row.get("entity_id", "")).startswith("media_player.")]
    if len(entities) != 1:
        raise ValueError("Die Google-Cast-Media-Player-Entität ist nicht eindeutig.")
    entity = entities[0]
    area_id = entity.get("area_id") or device.get("area_id")
    areas = {row.get("area_id"): row.get("name") for row in area_rows}
    visited = set()
    device_by_id = {row.get("id"): row for row in devices}
    current = device
    while not area_id and current.get("via_device_id") and current["via_device_id"] not in visited:
        visited.add(current["via_device_id"])
        current = device_by_id.get(current["via_device_id"], {})
        area_id = current.get("area_id")
    room = areas.get(area_id)
    if not isinstance(room, str) or not room.strip():
        raise ValueError("Weise den Google-Home-Lautsprecher zuerst einem Raum in Home Assistant zu.")
    return {
        "room": room.strip(),
        "ha_area_id": area_id,
        "ha_device_id": device["id"],
        "cast_entity_id": entity["entity_id"],
    }

def snapshot():
    permissions = _load_permissions()
    catalog = _catalog()
    allowed = set(permissions["entity_ids"])
    for item in catalog:
        item["permission_supported"] = voice_entity_supported(item["entity_id"])
        item["allowed"] = item["permission_supported"] and item["entity_id"] in allowed
        item.pop("hvac_modes", None)
    exposed = _exposure_state(catalog)
    groups = {}
    for item in catalog:
        key = item.get("device_id") or ("entity:" + item["entity_id"])
        group = groups.setdefault(key, {
            "device_id": item.get("device_id"), "name": item.get("device_name") or "Weitere Entitäten",
            "manufacturer": item.get("manufacturer"), "model": item.get("model"),
            "area": item.get("area"), "area_id": item.get("area_id"),
            "floor": item.get("floor"), "entities": [], "allowed_count": 0,
        })
        group["entities"].append(item)
        if item["allowed"]:
            group["allowed_count"] += 1
        if group["area"] == "Nicht zugeordnet" and item["area"] != "Nicht zugeordnet":
            group["area"], group["area_id"] = item["area"], item["area_id"]
    devices = sorted(groups.values(), key=lambda item: (item["area"] or "", item["name"].casefold()))
    return {
        "connected": True,
        "message": "Home Assistant ist direkt über die Supervisor-API verbunden.",
        "entities": catalog,
        "devices": devices,
        "allowed_count": len(allowed),
        "device_count": len(devices),
        "revision": _revision(permissions),
        "assist_policy": exposed,
    }

def save_permissions(data):
    if not isinstance(data, dict) or set(data) != {"entity_ids", "expected_revision"}:
        raise ValueError("Ungültige Freigabe-Anfrage.")
    return _save_permissions(data["entity_ids"], data["expected_revision"])

def _validate_service(entity, service, service_data):
    domain = entity.split(".", 1)[0]
    rules = SERVICE_RULES.get(domain, {})
    if service not in rules:
        raise ValueError("Dieser Dienst ist für den ausgewählten Gerätetyp nicht freigegeben.")
    schema = rules[service]
    if not isinstance(service_data, dict) or set(service_data) != set(schema):
        raise ValueError("Ungültige Parameter für diesen Dienst.")
    clean = {}
    for key, kind in schema.items():
        value = service_data[key]
        if kind == "int":
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError("Der Wert muss zwischen 0 und 100 liegen.")
        elif kind == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not -50 <= float(value) <= 100:
                raise ValueError("Ungültiger Zahlenwert.")
            value = float(value)
        elif kind == "bool":
            if type(value) is not bool:
                raise ValueError("Ungültiger Wahrheitswert.")
        elif kind == "hvac_mode":
            if not isinstance(value, str) or len(value) > 40 or any(ord(c) < 32 for c in value):
                raise ValueError("Ungültiger HVAC-Modus.")
        clean[key] = value
    return domain, clean

def call_service(data):
    if not isinstance(data, dict) or set(data) != {"entity_id", "service", "service_data"}:
        raise ValueError("Ungültige Service-Anfrage.")
    entity_id, service, service_data = data["entity_id"], data["service"], data["service_data"]
    if not isinstance(entity_id, str) or not ENTITY_RE.fullmatch(entity_id):
        raise ValueError("Ungültige Entity-ID.")
    if not isinstance(service, str):
        raise ValueError("Ungültiger Dienst.")
    allowed = set(_load_permissions()["entity_ids"])
    if entity_id not in allowed:
        raise PermissionError("Dieses Gerät ist in Voice Hub nicht freigegeben.")
    policy = verify_voice_assistant_policy()
    if not policy.get("synchronized"):
        raise PermissionError("Die Home-Assistant-Assist-Freigaben sind nicht synchron. Die Steuerung bleibt aus Sicherheitsgründen gesperrt.")
    domain, clean = _validate_service(entity_id, service, service_data)
    # Check that the target still exists and is not stale before dispatch.
    state = _request("GET", "/states/" + entity_id)
    if not isinstance(state, dict) or state.get("entity_id") != entity_id:
        raise ValueError("Das Gerät ist in Home Assistant nicht mehr verfügbar.")
    if domain == "climate" and service == "set_hvac_mode":
        modes = (state.get("attributes") or {}).get("hvac_modes", [])
        if clean["hvac_mode"] not in modes:
            raise ValueError("Dieser Klimamodus wird vom Gerät nicht unterstützt.")
    payload = {"entity_id": entity_id, **clean}
    _request("POST", f"/services/{domain}/{service}", payload)
    return {"ok": True, "entity_id": entity_id, "service": service}


def entity_state(entity_id):
    """Read one live entity state directly from Home Assistant."""
    if not isinstance(entity_id, str) or not ENTITY_RE.fullmatch(entity_id):
        raise ValueError("Ungültige Entity-ID.")
    state = _request("GET", "/states/" + entity_id)
    if not isinstance(state, dict) or state.get("entity_id") != entity_id:
        raise ValueError("Das Gerät ist in Home Assistant nicht verfügbar.")
    return state


def authorized_entity_state(entity_id):
    """Read an entity only after its Voice Hub permission and HA policy are verified."""
    if not isinstance(entity_id, str) or not ENTITY_RE.fullmatch(entity_id):
        raise ValueError("Ungültige Entity-ID.")
    if entity_id not in set(_load_permissions()["entity_ids"]):
        raise PermissionError("Dieses Gerät ist in Voice Hub nicht freigegeben.")
    policy = verify_voice_assistant_policy()
    if not policy.get("synchronized"):
        raise PermissionError("Die Home-Assistant-Assist-Freigaben sind nicht synchron.")
    return entity_state(entity_id)


def music_assistant_call(entity_id, service, service_data):
    """Allow only the Music Assistant search and play operations on an allowed HA player."""
    if not isinstance(entity_id, str) or not ENTITY_RE.fullmatch(entity_id):
        raise ValueError("Ungültige Media-Player-Entität.")
    if entity_id.split(".", 1)[0] != "media_player":
        raise ValueError("Music Assistant benötigt eine Media-Player-Entität.")
    allowed = set(_load_permissions()["entity_ids"])
    if entity_id not in allowed:
        raise PermissionError("Dieser Media-Player ist in Voice Hub nicht freigegeben.")
    policy = verify_voice_assistant_policy()
    if not policy.get("synchronized"):
        raise PermissionError("Die Home-Assistant-Assist-Freigaben sind nicht synchron. Die Musiksteuerung bleibt gesperrt.")
    state = entity_state(entity_id)
    if state.get("state") in ("unavailable", "unknown"):
        raise ValueError("Der freigegebene Media-Player ist momentan nicht verfügbar.")

    if service == "search":
        if not isinstance(service_data, dict) or set(service_data) != {"config_entry_id", "name", "media_type", "limit"}:
            raise ValueError("Ungültige Music-Assistant-Suchparameter.")
        entry = service_data["config_entry_id"]
        name = service_data["name"]
        media_type = service_data["media_type"]
        limit = service_data["limit"]
        if (not isinstance(entry, str) or not 1 <= len(entry) <= 128
                or not isinstance(name, str) or not 1 <= len(name.strip()) <= 120
                or any(ord(char) < 32 for char in entry + name)
                or media_type != ["artist"] or type(limit) is not int or not 1 <= limit <= 10):
            raise ValueError("Ungültige Music-Assistant-Suchparameter.")
        result = _websocket_commands([("call_service", {
            "domain": "music_assistant", "service": "search",
            "service_data": {
                "config_entry_id": entry, "name": name.strip(),
                "media_type": ["artist"], "limit": limit,
            },
            "return_response": True,
        })])[0]
        if not isinstance(result, dict):
            raise RuntimeError("Music Assistant lieferte keine gültige Suchantwort.")
        response = result.get("response")
        if not isinstance(response, dict):
            response = result.get("service_response")
        if not isinstance(response, dict):
            raise RuntimeError("Music Assistant lieferte keine Künstlerliste.")
        return {"service_response": response}

    if service == "play_media":
        if not isinstance(service_data, dict) or set(service_data) != {"media_id", "media_type", "enqueue"}:
            raise ValueError("Ungültige Music-Assistant-Wiedergabeparameter.")
        media_id, media_type, enqueue = service_data["media_id"], service_data["media_type"], service_data["enqueue"]
        if (not isinstance(media_id, str) or not 1 <= len(media_id) <= 512
                or any(ord(char) < 32 for char in media_id)
                or media_type != "artist" or enqueue != "play"):
            raise ValueError("Ungültige Music-Assistant-Wiedergabeparameter.")
        _request("POST", "/services/music_assistant/play_media", {
            "entity_id": entity_id, "media_id": media_id,
            "media_type": media_type, "enqueue": enqueue,
        })
        return {"ok": True, "entity_id": entity_id, "service": service}

    raise ValueError("Dieser Music-Assistant-Dienst ist nicht freigegeben.")

def status():
    try:
        token = _token()
        if not token:
            return {"connected": False, "message": "Home-Assistant-API nicht verfügbar."}
        return snapshot()
    except Exception as error:
        # Never disclose credentials, request headers, or raw exception text.
        return {"connected": False, "message": str(error) if isinstance(error, (RuntimeError, ValueError)) else "Home Assistant ist nicht erreichbar."}


def areas():
    floors, rows = _websocket_commands([
        ("config/floor_registry/list", {}),
        ("config/area_registry/list", {}),
    ])
    if not isinstance(floors, list) or not isinstance(rows, list):
        raise RuntimeError("Home-Assistant-Bereichsregister ist unvollständig.")
    floor_names = {item.get("floor_id"): item.get("name") for item in floors if isinstance(item, dict)}
    result = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("area_id"), str):
            continue
        result.append({"id": row["area_id"], "name": row.get("name") or row["area_id"],
                       "aliases": row.get("aliases") or [], "floor_id": row.get("floor_id"),
                       "floor": floor_names.get(row.get("floor_id"))})
    return sorted(result, key=lambda item: item["name"].casefold())

def save_area_aliases(area_id, aliases, expected=None):
    if not isinstance(area_id, str) or not area_id or not isinstance(aliases, list) or len(aliases) > 30:
        raise ValueError("Ungültige Raum-Aliase.")
    if any(not isinstance(value, str) or not 1 <= len(value.strip()) <= 80 or any(ord(c) < 32 for c in value) for value in aliases):
        raise ValueError("Jeder Alias muss 1 bis 80 gültige Zeichen enthalten.")
    aliases = list(dict.fromkeys(value.strip() for value in aliases))
    before = next((item for item in areas() if item["id"] == area_id), None)
    if before is None:
        raise ValueError("Der Home-Assistant-Raum existiert nicht mehr.")
    if expected is not None and sorted(expected) != sorted(before["aliases"]):
        raise ValueError("Die Raum-Aliase wurden in Home Assistant geändert. Bitte neu laden.")
    if sorted(before["aliases"]) == sorted(aliases):
        return {"area": before, "changed": False}
    _websocket_commands([("config/area_registry/update", {"area_id": area_id, "aliases": aliases})])
    after = next((item for item in areas() if item["id"] == area_id), None)
    if after is None or sorted(after["aliases"]) != sorted(aliases):
        raise RuntimeError("Home Assistant hat die Raum-Aliase nicht bestätigt.")
    return {"area": after, "changed": True}

def save_area_name(area_id, name, expected_name=None):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or any(ord(c) < 32 for c in name):
        raise ValueError("Der Raumname muss 1 bis 80 gültige Zeichen enthalten.")
    name = name.strip()
    before = areas()
    if area_id is None:
        if expected_name is not None:
            raise ValueError("Ungültige Anfrage zum Erstellen eines Raums.")
        if any(item["name"].casefold() == name.casefold() for item in before):
            raise ValueError("Ein Raum mit diesem Namen existiert bereits.")
        _websocket_commands([("config/area_registry/create", {"name": name})])
        after = areas()
        created = [item for item in after if item["name"] == name and item["id"] not in {old["id"] for old in before}]
        if len(created) != 1:
            raise RuntimeError("Der neue Raum wurde nicht eindeutig bestätigt.")
        return {"area": created[0], "areas": after, "changed": True}
    old = next((item for item in before if item["id"] == area_id), None)
    if old is None or old["name"] != expected_name:
        raise ValueError("Der Raumname wurde in Home Assistant geändert. Bitte neu laden.")
    if any(item["name"].casefold() == name.casefold() and item["id"] != area_id for item in before):
        raise ValueError("Ein anderer Raum hat bereits diesen Namen.")
    if old["name"] == name:
        return {"area": old, "areas": before, "changed": False}
    _websocket_commands([("config/area_registry/update", {"area_id": area_id, "name": name})])
    after = areas()
    updated = next((item for item in after if item["id"] == area_id and item["name"] == name), None)
    if updated is None:
        raise RuntimeError("Home Assistant hat die neue Raumbezeichnung nicht bestätigt.")
    return {"area": updated, "areas": after, "changed": True}


def device_registry():
    devices, entity_rows = _websocket_commands([
        ("config/device_registry/list", {}),
        ("config/entity_registry/list", {}),
    ])
    if not isinstance(devices, list) or not isinstance(entity_rows, list):
        raise RuntimeError("Home-Assistant-Geräteregister ist unvollständig.")
    entities_by_device = {}
    for entity in entity_rows:
        if isinstance(entity, dict) and entity.get("device_id"):
            entities_by_device.setdefault(entity["device_id"], []).append(entity)
    for device in devices:
        if isinstance(device, dict):
            device["entities"] = entities_by_device.get(device.get("id"), [])
    return devices

def set_device_area(device_id, area_id):
    if not isinstance(device_id, str) or not device_id or len(device_id) > 160:
        raise ValueError("Ungültige Gerätekennung.")
    if not isinstance(area_id, str) or not area_id or len(area_id) > 160:
        raise ValueError("Ungültige Raumkennung.")
    devices = device_registry()
    if not any(row.get("id") == device_id for row in devices):
        raise ValueError("Das Gerät existiert nicht mehr in Home Assistant.")
    if not any(row.get("id") == area_id for row in areas()):
        raise ValueError("Der ausgewählte Raum existiert nicht mehr.")
    _websocket_commands([("config/device_registry/update", {"device_id": device_id, "area_id": area_id})])
    after = next((row for row in device_registry() if row.get("id") == device_id), None)
    if after is None or after.get("area_id") != area_id:
        raise RuntimeError("Home Assistant hat die Raumzuordnung nicht bestätigt.")
    return after
