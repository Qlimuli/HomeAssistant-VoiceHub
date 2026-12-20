"""Conservative German voice intents for allowlisted Home Assistant entities.

Only explicit, unambiguous on/off/open/close utterances are executed. Everything
else falls through to the existing assistant without issuing a device action.
"""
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
    action = None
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

def handle(question, root=None):
    parsed = _parse(question)
    if parsed is None:
        return None
    from ha_native import snapshot, call_service
    try:
        catalog = snapshot()["entities"]
    except Exception:
        return "Ich kann Home Assistant gerade nicht erreichen. Ich habe kein Gerät geschaltet."
    target, room = parsed["target"], parsed["room"]
    domain_hint = GENERIC.get(target)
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
    # A room-only generic phrase can control several matching, explicitly
    # authorized lights in that room. Without a room, require a unique target.
    if not candidates:
        return None
    allowed = [item for item in candidates if item.get("allowed")]
    if not allowed:
        return "Das passende Gerät ist in Spoofoogle nicht freigegeben. Bitte aktiviere es zuerst unter „Home-Assistant-Geräte“."
    if len(candidates) > 1 and not (room and domain_hint):
        return "Ich habe mehrere passende Geräte gefunden. Bitte nenne zusätzlich den Raum oder den vollständigen Gerätenamen."
    service_by_domain = {
        "light": ("turn_on", "turn_off"),
        "switch": ("turn_on", "turn_off"),
        "input_boolean": ("turn_on", "turn_off"),
        "fan": ("turn_on", "turn_off"),
        "cover": ("open_cover", "close_cover"),
    }
    selected = allowed if room and domain_hint else candidates
    completed = []
    for item in selected:
        if not item.get("allowed"):
            continue
        service = service_by_domain[item["domain"]][0 if parsed["action"] == "on" else 1]
        call_service({"entity_id": item["entity_id"], "service": service, "service_data": {}})
        completed.append(item["name"])
    if not completed:
        return "Keines der passenden Geräte ist freigegeben."
    if len(completed) == 1:
        return f"{completed[0]} ist {'eingeschaltet' if parsed['action'] == 'on' else 'ausgeschaltet'}."
    return f"{len(completed)} freigegebene Geräte im Bereich {room} wurden {'eingeschaltet' if parsed['action'] == 'on' else 'ausgeschaltet'}."
