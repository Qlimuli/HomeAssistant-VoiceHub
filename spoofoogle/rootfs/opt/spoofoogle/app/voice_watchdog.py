"""Background integrity monitor for local Assist permissions, speakers and command dispatch."""
from __future__ import annotations

import threading
import time

_lock = threading.RLock()
_state = {
    "running": False, "healthy": False, "ha_connected": False,
    "config_valid": False, "assist_policy_sync": False,
    "google_cloud_exposed_count": None, "checked_at": None,
    "last_success_at": None, "consecutive_failures": 0,
    "last_command_at": None, "last_command_ok": None,
    "command_failures": 0, "last_command_message": "",
    "message": "Watchdog startet noch nicht.",
}
_started = False


def _check(root):
    from ha_native import status, verify_voice_assistant_policy, apply_voice_assistant_policy
    from voice_commands import load

    ha = status()
    connected = bool(ha.get("connected"))
    commands = load(root)
    valid = isinstance(commands, list)
    policy = {"synchronized": False, "google_cloud_exposed_count": None}
    policy_error = None

    if connected and valid:
        try:
            policy = verify_voice_assistant_policy()
            if not policy.get("synchronized"):
                # Re-apply the stored allowlist. New entities are never granted
                # implicitly; a missing/invalid allowlist means deny all.
                apply_voice_assistant_policy()
                policy = verify_voice_assistant_policy()
        except Exception as error:
            policy_error = type(error).__name__

    policy_ok = connected and valid and bool(policy.get("synchronized"))
    failures = 0 if policy_ok else 1
    now = int(time.time())
    if not connected:
        message = "Home Assistant ist nicht erreichbar."
    elif not valid:
        message = "Direktbefehls-Konfiguration ist fehlerhaft."
    elif policy_error:
        message = "Die Assist-Freigaben konnten nicht geprüft oder angewendet werden."
    elif not policy.get("synchronized"):
        message = "Die HA-Assist-Freigaben stimmen nicht mit der Voice-Hub-Gerätefreigabe überein."
    else:
        message = "Home Assistant verbunden · Assist-Freigaben synchron · Google-Cloud-Freigabe deaktiviert."

    with _lock:
        previous = _state["consecutive_failures"]
        _state.update({
            "running": True,
            "healthy": failures == 0,
            "ha_connected": connected,
            "config_valid": valid,
            "assist_policy_sync": bool(policy.get("synchronized")),
            "google_cloud_exposed_count": policy.get("google_cloud_exposed_count"),
            "checked_at": now,
            "last_success_at": now if failures == 0 else _state["last_success_at"],
            "consecutive_failures": 0 if failures == 0 else previous + 1,
            "message": message,
            "policy_error": policy_error,
        })
    if failures:
        print("[voice-watchdog] WARNING:", message)
    elif previous:
        print("[voice-watchdog] OK: HA-Assist-Policy und Home Assistant wiederhergestellt.")


def start(root, interval=30):
    global _started
    with _lock:
        if _started:
            return
        _started = True

    def worker():
        while True:
            try:
                _check(root)
            except Exception as error:
                with _lock:
                    _state["running"] = True
                    _state["healthy"] = False
                    _state["consecutive_failures"] += 1
                    _state["checked_at"] = int(time.time())
                    _state["message"] = "Watchdog-Prüfung fehlgeschlagen: " + type(error).__name__
                print("[voice-watchdog] ERROR:", type(error).__name__)
            time.sleep(max(10, int(interval)))

    threading.Thread(target=worker, name="voice-watchdog", daemon=True).start()


def snapshot():
    with _lock:
        result = dict(_state)
    checked = result["checked_at"]
    if checked and int(time.time()) - checked > 90:
        result.update(healthy=False, message="Watchdog-Prüfung ist überfällig.")
    return result


def record_execution(ok, message=""):
    with _lock:
        _state["last_command_at"] = int(time.time())
        _state["last_command_ok"] = bool(ok)
        if not ok:
            _state["command_failures"] += 1
        _state["last_command_message"] = str(message)[:160]
