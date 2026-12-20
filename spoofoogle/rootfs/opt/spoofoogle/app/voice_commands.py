"""User-configurable exact voice commands with server-side HA allowlist enforcement."""
import json
import re
import unicodedata
from pathlib import Path

MAX_COMMANDS = 100
MAX_PHRASE = 120
SUPPORTED = {
    "light": {"turn_on", "turn_off", "toggle"},
    "switch": {"turn_on", "turn_off", "toggle"},
    "input_boolean": {"turn_on", "turn_off", "toggle"},
    "fan": {"turn_on", "turn_off", "toggle"},
    "cover": {"open_cover", "close_cover", "stop_cover"},
    "media_player": {"turn_on", "turn_off", "media_play", "media_pause", "media_stop", "media_play_pause", "volume_up", "volume_down"},
    "vacuum": {"start", "stop", "pause", "return_to_base"},
    "lock": {"lock", "unlock"},
}

def _path(root):
    from ha_native import _data_dir
    return _data_dir() / "voice_commands.json"

def _norm(value):
    value = unicodedata.normalize("NFKD", str(value).casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value).split())

def _validate(rows):
    if not isinstance(rows, list) or len(rows) > MAX_COMMANDS:
        raise ValueError("Es sind höchstens 100 Direktbefehle erlaubt.")
    output, phrases = [], set()
    for row in rows:
        if not isinstance(row, dict) or set(row) - {"phrase", "entity_id", "service", "enabled", "area"}:
            raise ValueError("Ein Direktbefehl enthält ungültige Felder.")
        phrase, entity, service = row.get("phrase"), row.get("entity_id"), row.get("service")
        if not isinstance(phrase, str) or not phrase.strip() or len(phrase) > MAX_PHRASE:
            raise ValueError("Jeder Befehl benötigt einen kurzen Sprachsatz.")
        key = _norm(phrase)
        if key in phrases:
            raise ValueError("Jeder Sprachsatz muss eindeutig sein.")
        phrases.add(key)
        if not isinstance(entity, str) or not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", entity):
            raise ValueError("Ungültige Home-Assistant-Entity-ID.")
        domain = entity.split(".", 1)[0]
        if not isinstance(service, str) or service not in SUPPORTED.get(domain, set()):
            raise ValueError("Dieser Dienst ist für die gewählte Geräteart nicht freigegeben.")
        enabled = row.get("enabled", True)
        area = row.get("area", "")
        if type(enabled) is not bool or not isinstance(area, str) or len(area) > 80:
            raise ValueError("Ungültige Aktivierung oder Raumangabe.")
        output.append({"phrase": phrase.strip(), "entity_id": entity, "service": service,
                       "enabled": enabled, "area": area.strip()})
    return output

def load(root):
    try:
        value = json.loads(_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        value = []
    return _validate(value)

def save(root, rows):
    rows = _validate(rows)
    from ha_native import snapshot
    catalog = {item["entity_id"]: item for item in snapshot()["entities"]}
    allowed = set(__import__("ha_native")._load_permissions()["entity_ids"])
    for row in rows:
        item = catalog.get(row["entity_id"])
        if item is None:
            raise ValueError("Eine ausgewählte Entität existiert nicht mehr in Home Assistant.")
        if row["entity_id"] not in allowed:
            raise ValueError("Direktbefehle dürfen nur bereits freigegebene Entitäten verwenden.")
        if row["area"] and _norm(item.get("area", "")) != _norm(row["area"]):
            raise ValueError("Die Raumangabe stimmt nicht mit dem Home-Assistant-Raum überein.")
    path = _path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.chmod(0o600)
    pending.replace(path)
    return {"commands": rows, "count": len(rows)}

def _record(root, question, status, response, target=None):
    try:
        from voice_audit import record
        record(root, question, status=status, response=response,
               targets=[target] if target else [], route="direct_phrase")
    except Exception:
        pass
    try:
        from voice_watchdog import record_execution
        record_execution(status == "success", response)
    except Exception:
        pass


def handle(question, root):
    spoken = _norm(question)
    if not spoken:
        return None
    try:
        matches = [row for row in load(root) if row["enabled"] and _norm(row["phrase"]) == spoken]
    except (OSError, ValueError):
        _record(root, question, "error", "Die Direktbefehls-Konfiguration ist fehlerhaft.")
        return "Die Direktbefehls-Konfiguration ist fehlerhaft. Es wurde kein Gerät gesteuert."
    if not matches:
        return None
    if len(matches) != 1:
        message = "Der Direktbefehl ist nicht eindeutig konfiguriert."
        _record(root, question, "blocked", message)
        return message
    row = matches[0]
    target = {"entity_id": row["entity_id"], "service": row["service"]}
    from ha_native import call_service, _load_permissions
    if row["entity_id"] not in _load_permissions()["entity_ids"]:
        message = "Das Gerät ist nicht mehr freigegeben. Der Befehl wurde nicht ausgeführt."
        _record(root, question, "blocked", message, target)
        return message
    try:
        call_service({"entity_id": row["entity_id"], "service": row["service"], "service_data": {}})
    except PermissionError:
        message = "Das Gerät ist nicht freigegeben. Der Befehl wurde nicht ausgeführt."
        _record(root, question, "blocked", message, target)
        return message
    except (ValueError, RuntimeError) as error:
        message = "Home Assistant konnte den Direktbefehl nicht sicher ausführen."
        _record(root, question, "error", message + " (" + type(error).__name__ + ")", target)
        return message
    _record(root, question, "success", "Befehl ausgeführt.", target)
    return "Befehl ausgeführt."
