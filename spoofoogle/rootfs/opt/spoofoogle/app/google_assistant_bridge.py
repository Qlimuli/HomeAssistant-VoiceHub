"""Generate a least-privilege YAML bridge for the manual Home Assistant Google Assistant integration.

This does not proxy microphone audio. Google Assistant performs speech recognition on Google's
service; this module only exports Voice Hub's explicit entity allowlist to HA's integration.
"""
from __future__ import annotations

import json
import re

PROJECT_ID_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")


def _yaml(value: str) -> str:
    """JSON strings are valid YAML scalars and safely quote user/device names."""
    return json.dumps(str(value), ensure_ascii=False)


def generate(project_id: str) -> dict:
    if not isinstance(project_id, str) or not PROJECT_ID_RE.fullmatch(project_id):
        raise ValueError("Ungültige Google-Cloud-Projekt-ID (6–30 Zeichen, Kleinbuchstaben, Zahlen und Bindestriche).")

    from ha_native import _catalog, _load_permissions, voice_entity_supported

    allowed = set(_load_permissions()["entity_ids"])
    catalog = _catalog()
    by_id = {row["entity_id"]: row for row in catalog
             if isinstance(row, dict) and isinstance(row.get("entity_id"), str)}
    missing = sorted(allowed - set(by_id))
    if missing:
        raise ValueError("Die Voice-Hub-Freigabeliste enthält nicht mehr vorhandene Entitäten. Bitte Geräte neu laden und Freigaben speichern.")

    selected = [by_id[entity_id] for entity_id in sorted(allowed)
                if voice_entity_supported(entity_id)]
    lines = [
        "google_assistant:",
        f"  project_id: {_yaml(project_id)}",
        "  service_account: !include SERVICE_ACCOUNT.json",
        "  report_state: true",
        "  expose_by_default: false",
        "  entity_config:",
    ]
    if not selected:
        lines[-1] = "  # Noch keine Entitäten in Voice Hub freigegeben."
    for row in selected:
        entity_id = row["entity_id"]
        lines.append(f"    {_yaml(entity_id)}:")
        name = row.get("name")
        if isinstance(name, str) and name.strip():
            lines.append(f"      name: {_yaml(name.strip())}")
        room = row.get("area")
        if isinstance(room, str) and room.strip() and room.strip().casefold() not in ("nicht zugeordnet", "unassigned"):
            lines.append(f"      room: {_yaml(room.strip())}")
        lines.append("      expose: true")
    return {
        "project_id": project_id,
        "entity_count": len(selected),
        "yaml": "\n".join(lines) + "\n",
        "external_url_required": True,
        "message": "Google Assistant verwendet die native Google-Cloud-Spracherkennung. Voice Hub verwaltet hier nur die freigegebenen Home-Assistant-Entitäten.",
    }
