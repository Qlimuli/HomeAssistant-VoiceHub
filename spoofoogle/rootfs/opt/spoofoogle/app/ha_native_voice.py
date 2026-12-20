"""Conservative German on/off voice intents with allowlist enforcement and audit."""
import re
import unicodedata


def _norm(value):
    value = unicodedata.normalize("NFKD", str(value).casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


ON = {"an", "ein", "auf"}
OFF = {"aus", "ab", "zu"}
LEADS = ("schalte ", "schalt ", "mach ", "mache ", "stell ", "stelle ")
ARTICLES = ("das ", "die ", "den ", "der ", "ein ", "eine ", "einen ")
GENERIC = {
    "licht": "light", "lichter": "light", "lampe": "light", "lampen": "light",
    "steckdose": "switch", "steckdosen": "switch", "schalter": "switch",
    "ventilator": "fan", "lufter": "fan",
    "rollladen": "cover", "rollo": "cover", "jalousie": "cover", "jalousien": "cover",
}


def _parse(text):
    value = _norm(text)
    match = re.search(r"\b(an|ein|auf|aus|ab|zu)$", value)
    if not match:
        return None
    word = match.group(1)
    action = "on" if word in ON else "off"
    value = value[:match.start()].strip()
    for lead in LEADS:
        if value.startswith(lead):
            value = value[len(lead):]
            break
    for article in ARTICLES:
        if value.startswith(article):
            value = value[len(article):]
            break
    room = None
    room_match = re.search(r"\b(?:im|in der|in den|in dem|in)\s+(.+)$", value)
    if room_match:
        room = room_match.group(1).strip()
        value = value[:room_match.start()].strip()
        for article in ARTICLES:
            if room.startswith(article):
                room = room[len(article):]
                break
    for article in ARTICLES:
        if value.startswith(article):
            value = value[len(article):]
            break
    if not value:
        return None
    return {"target": value, "room": room, "action": action}


def _speaker_area(root, catalog):
    """Derive the source speaker room from its HA Cast device ID."""
    try:
        from pathlib import Path
        import json
        policy = json.loads((Path(root) / "ha_local_assist.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return None
    device_id = policy.get("device_id") if isinstance(policy, dict) else None
    if not isinstance(device_id, str) or not re.fullmatch(r"[a-f0-9]{32}", device_id):
        return None
    matches = {
        (_norm(item.get("area", "")), item.get("area_id"))
        for item in catalog
        if item.get("device_id") == device_id and item.get("area_id")
        and item.get("area") and item.get("area") != "Nicht zugeordnet"
    }
    if len(matches) != 1:
        return None
    room, _area_id = next(iter(matches))
    return room or None


def _record(root, question, status, response, targets=None):
    try:
        from voice_audit import record
        record(root, question, status=status, response=response,
               targets=targets or [], route="native_intent")
    except Exception:
        pass
    try:
        from voice_watchdog import record_execution
        record_execution(status == "success", response)
    except Exception:
        pass


def handle(question, root=None):
    parsed = _parse(question)
    if parsed is None:
        return None
    from ha_native import snapshot, call_service
    try:
        catalog = snapshot()["entities"]
    except Exception:
        answer = "Ich kann Home Assistant gerade nicht erreichen. Ich habe kein Gerät geschaltet."
        _record(root, question, "error", answer)
        return answer

    target, room = parsed["target"], parsed["room"]
    domain_hint = GENERIC.get(target)
    # Explicitly spoken room takes precedence. Otherwise use this worker's
    # bound Google Home Cast device area; never guess across the whole house.
    if room is None:
        room = _speaker_area(root, catalog)
    candidates = []
    for item in catalog:
        domain = item["domain"]
        if domain not in {"light", "switch", "input_boolean", "fan", "cover"}:
            continue
        if domain_hint and domain != domain_hint:
            continue
        if room and _norm(item.get("area", "")) != room:
            continue
        if domain_hint:
            candidates.append(item)
        else:
            name = _norm(item["name"])
            entity = _norm(item["entity_id"].replace(".", " "))
            if target == name or target == entity or target in name or target in entity:
                candidates.append(item)

    if not candidates:
        return None
    allowed = [item for item in candidates if item.get("allowed")]
    if not allowed:
        answer = "Das passende Gerät ist in Voice Hub nicht freigegeben. Es wurde nichts gesteuert."
        _record(root, question, "blocked", answer, [{
            "entity_id": item["entity_id"], "name": item["name"],
            "device_name": item.get("device_name"), "area": item.get("area"),
        } for item in candidates])
        return answer
    if len(candidates) > 1 and not (room and domain_hint):
        answer = "Ich habe mehrere passende Geräte gefunden. Bitte nenne zusätzlich den Raum oder den vollständigen Gerätenamen."
        _record(root, question, "blocked", answer, [{
            "entity_id": item["entity_id"], "name": item["name"],
            "device_name": item.get("device_name"), "area": item.get("area"),
        } for item in candidates])
        return answer

    service_by_domain = {
        "light": ("turn_on", "turn_off"),
        "switch": ("turn_on", "turn_off"),
        "input_boolean": ("turn_on", "turn_off"),
        "fan": ("turn_on", "turn_off"),
        "cover": ("open_cover", "close_cover"),
    }
    selected = allowed if room and domain_hint else candidates
    completed = []
    targets = []
    for item in selected:
        if not item.get("allowed"):
            continue
        service = service_by_domain[item["domain"]][0 if parsed["action"] == "on" else 1]
        entry = {
            "entity_id": item["entity_id"], "name": item["name"],
            "device_name": item.get("device_name"), "area": item.get("area"),
            "domain": item["domain"], "state": item.get("state"), "service": service,
        }
        try:
            call_service({"entity_id": item["entity_id"], "service": service, "service_data": {}})
        except Exception as error:
            status = "partial" if completed else "error"
            answer = "Home Assistant konnte die Steuerung nicht vollständig bestätigen. Bereits ausgeführte Aktionen wurden nicht wiederholt."
            _record(root, question, status, answer + " (" + type(error).__name__ + ")", targets + [entry])
            return answer
        completed.append(item["name"])
        targets.append(entry)

    if not completed:
        answer = "Keines der passenden Geräte ist freigegeben."
        _record(root, question, "blocked", answer)
        return answer
    if len(completed) == 1:
        answer = f"{completed[0]} ist {'eingeschaltet' if parsed['action'] == 'on' else 'ausgeschaltet'}."
    else:
        answer = f"{len(completed)} freigegebene Geräte im Bereich {room} wurden {'eingeschaltet' if parsed['action'] == 'on' else 'ausgeschaltet'}."
    _record(root, question, "success", answer, targets)
    return answer
