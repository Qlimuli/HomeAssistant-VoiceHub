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
        "media_pause": {}, "media_next_track": {}, "media_previous_track": {},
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
    entity_registry, device_registry, area_registry = _websocket_commands([
        ("config/entity_registry/list", {}),
        ("config/device_registry/list", {}),
        ("config/area_registry/list", {}),
    ])
    if not all(isinstance(value, list) for value in (entity_registry, device_registry, area_registry)):
        raise RuntimeError("Home-Assistant-Registry ist unvollständig.")
    entities = {row.get("entity_id"): row for row in entity_registry if isinstance(row, dict)}
    devices = {row.get("id"): row for row in device_registry if isinstance(row, dict)}
    areas = {row.get("area_id"): row.get("name") for row in area_registry if isinstance(row, dict)}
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
        device = devices.get(entry.get("device_id"), {})
        area_id = entry.get("area_id") or device.get("area_id")
        visited = set()
        while not area_id and device.get("via_device_id") and device["via_device_id"] not in visited:
            visited.add(device["via_device_id"])
            device = devices.get(device["via_device_id"], {})
            area_id = device.get("area_id")
        attrs = state.get("attributes") or {}
        output.append({
            "entity_id": entity_id,
            "domain": entity_id.split(".", 1)[0],
            "name": str(attrs.get("friendly_name") or entry.get("name") or entry.get("original_name") or entity_id),
            "area_id": area_id,
            "area": areas.get(area_id) or "Nicht zugeordnet",
            "state": str(state.get("state", "unknown")),
            "unit": attrs.get("unit_of_measurement"),
            "device_class": attrs.get("device_class"),
            "hvac_modes": attrs.get("hvac_modes") if isinstance(attrs.get("hvac_modes"), list) else [],
        })
    output.sort(key=lambda item: (item["area"].casefold(), item["domain"], item["name"].casefold()))
    return output

def _load_permissions():
    try:
        value = json.loads(_permission_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        value = {"entity_ids": []}
    ids = value.get("entity_ids", []) if isinstance(value, dict) else []
    if not isinstance(ids, list):
        ids = []
    ids = sorted({item for item in ids if isinstance(item, str) and ENTITY_RE.fullmatch(item)})
    return {"entity_ids": ids}

def _revision(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()

def _save_permissions(entity_ids, expected_revision):
    if not isinstance(entity_ids, list) or len(entity_ids) > MAX_ALLOWED:
        raise ValueError("Wähle höchstens 1.000 freigegebene Geräte-Entitäten aus.")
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
    value = {"entity_ids": proposed, "updated_at": int(time.time())}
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
    return snapshot()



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
        item["allowed"] = item["entity_id"] in allowed
        # The panel does not need internal HVAC metadata for display.
        item.pop("hvac_modes", None)
    return {
        "connected": True,
        "message": "Direkte Home-Assistant-Verbindung aktiv.",
        "entities": catalog,
        "allowed_count": len(allowed),
        "revision": _revision(permissions),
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
        raise PermissionError("Dieses Gerät ist in Spoofoogle nicht freigegeben.")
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
