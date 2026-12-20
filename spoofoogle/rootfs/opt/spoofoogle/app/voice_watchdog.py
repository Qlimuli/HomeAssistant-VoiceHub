"""Background health monitor for direct voice-command execution."""
from __future__ import annotations
import threading
import time

_lock = threading.RLock()
_state = {
    "running": False, "healthy": False, "ha_connected": False,
    "config_valid": False, "checked_at": None, "last_success_at": None,
    "consecutive_failures": 0, "last_command_at": None, "last_command_ok": None, "command_failures": 0, "message": "Watchdog startet noch nicht.",
}
_started = False

def _check(root):
    from ha_native import status
    from voice_commands import load
    ha = status()
    commands = load(root)
    connected = bool(ha.get("connected"))
    valid = isinstance(commands, list)
    failures = 0 if connected and valid else 1
    now = int(time.time())
    with _lock:
        previous = _state["consecutive_failures"]
        _state.update({
            "running": True, "healthy": failures == 0,
            "ha_connected": connected, "config_valid": valid,
            "checked_at": now,
            "last_success_at": now if failures == 0 else _state["last_success_at"],
            "consecutive_failures": 0 if failures == 0 else previous + 1,
            "message": "Sprachsteuerung und Home Assistant erreichbar." if failures == 0
                       else ("Home Assistant nicht erreichbar." if not connected
                             else "Direktbefehls-Konfiguration fehlerhaft."),
        })
    if failures:
        print("[voice-watchdog] WARNING:", _state["message"])
    elif _state["consecutive_failures"] == 0 and previous:
        print("[voice-watchdog] OK: Verbindung und Konfiguration wiederhergestellt.")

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
            except Exception:
                with _lock:
                    _state["running"] = True
                    _state["healthy"] = False
                    _state["consecutive_failures"] += 1
                    _state["checked_at"] = int(time.time())
                    _state["message"] = "Watchdog-Prüfung fehlgeschlagen. Details stehen im Add-on-Protokoll."
                print("[voice-watchdog] ERROR: health check failed")
            time.sleep(max(10, int(interval)))
    threading.Thread(target=worker, name="voice-watchdog", daemon=True).start()

def snapshot():
    with _lock:
        result = dict(_state)
    if result["checked_at"] and int(time.time()) - result["checked_at"] > 90:
        result.update(healthy=False, message="Watchdog-Prüfung ist überfällig.")
    return result

def record_execution(ok, message=""):
    with _lock:
        _state["last_command_at"] = int(time.time())
        _state["last_command_ok"] = bool(ok)
        if not ok:
            _state["command_failures"] += 1
        _state["last_command_message"] = str(message)[:160]
