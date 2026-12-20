"""Small, bounded audit trail for local voice commands and HA targets."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

_LOCK = threading.RLock()
_MAX_ROWS = 1200
_MAX_BYTES = 16_000_000


def _data_dir():
    return Path(os.environ.get("SPOOFOOGLE_DATA_DIR", "/data/spoofoogle"))


def _speaker(root):
    root = Path(root)
    info = {}
    try:
        info = json.loads((root / "voice_device.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {
        "key": root.parent.name if re.fullmatch(r"[a-f0-9]{16}", root.parent.name) else "primary",
        "name": str(info.get("name") or "Google Home / Voice Hub")[:100],
        "room": str(info.get("room") or "Nicht zugeordnet")[:100],
        "ha_device_id": info.get("ha_device_id") if isinstance(info.get("ha_device_id"), str) else None,
    }


def _clean_targets(targets):
    result = []
    for item in targets if isinstance(targets, list) else []:
        if not isinstance(item, dict):
            continue
        row = {}
        for key in ("entity_id", "name", "device_name", "area", "domain", "state", "service", "result"):
            value = item.get(key)
            if isinstance(value, str):
                row[key] = value[:160]
        if row.get("entity_id"):
            result.append(row)
        if len(result) >= 20:
            break
    return result


def record(root, question, *, status, response="", targets=None, route="conversation"):
    """Append one completed/blocked recognized utterance without storing audio."""
    allowed_status = {"success", "partial", "blocked", "not_matched", "error", "query"}
    if status not in allowed_status:
        status = "error"
    row = {
        "id": f"{int(time.time() * 1000)}-{os.getpid()}-{threading.get_ident()}",
        "timestamp": time.time(),
        "speaker": _speaker(root),
        "command": str(question or "")[:500],
        "status": status,
        "response": str(response or "")[:500],
        "route": str(route or "unknown")[:80],
        "targets": _clean_targets(targets),
    }
    directory = _data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "voice_history.jsonl"
    lock_path = directory / "voice_history.lock"
    with _LOCK:
        with lock_path.open("a+", encoding="utf-8") as lock_file:
            try:
                import fcntl
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            except ImportError:
                pass
            try:
                try:
                    existing = path.read_text(encoding="utf-8").splitlines()
                except OSError:
                    existing = []
                existing = existing[-(_MAX_ROWS - 1):]
                existing.append(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
                payload = "\n".join(existing) + "\n"
                fd, pending = tempfile.mkstemp(prefix=".voice-history-", dir=str(directory))
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as output:
                        output.write(payload)
                    os.chmod(pending, 0o600)
                    os.replace(pending, path)
                finally:
                    if os.path.exists(pending):
                        os.unlink(pending)
            finally:
                try:
                    import fcntl
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
                except ImportError:
                    pass
    return row


def recent(limit=100):
    if type(limit) is not int:
        limit = 100
    limit = max(1, min(500, limit))
    path = _data_dir() / "voice_history.jsonl"
    try:
        if path.stat().st_size > _MAX_BYTES:
            raise OSError("history exceeds size limit")
        lines = path.read_text(encoding="utf-8").splitlines()[-_MAX_ROWS:]
    except OSError:
        return []
    result = []
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and isinstance(row.get("timestamp"), (int, float)):
            result.append(row)
        if len(result) >= limit:
            break
    return result
