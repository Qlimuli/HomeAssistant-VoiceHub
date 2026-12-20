"""Background integrity monitor for local Assist permissions, speakers and command dispatch."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path

_lock = threading.RLock()
_state = {
    "running": False, "healthy": False, "ha_connected": False,
    "config_valid": False, "assist_policy_sync": False, "speaker_manager_ready": False, "tls_setup_ready": False,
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
    try:
        from device_onboarding import manager_ready
        manager_ok = bool(manager_ready(root))
    except Exception:
        manager_ok = False
    try:
        from setup_tls import audit as audit_tls
        tls = audit_tls(root)
        tls_ok = bool(tls.get("ready"))
        tls_code = tls.get("code", "")
    except Exception as error:
        tls_ok = False
        tls_code = type(error).__name__
    manager_ok = manager_ok and tls_ok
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
    healthy = policy_ok and manager_ok
    failures = 0 if healthy else 1
    now = int(time.time())
    if not connected:
        message = "Home Assistant ist nicht erreichbar."
    elif not tls_ok:
        message = "Lautsprecher deaktiviert: TLS-Zertifikatsbundle fehlt oder ist ungültig (" + str(tls_code or "TLS-Prüfung") + "). Bitte unter Einrichtung → TLS ein gültiges Bundle bereitstellen."
    elif not manager_ok:
        message = "Die Lautsprecherverwaltung läuft nicht oder ihr Heartbeat ist veraltet."
    elif not valid:
        message = "Direktbefehls-Konfiguration ist fehlerhaft."
    elif policy_error:
        message = "Die Assist-Freigaben konnten nicht geprüft oder angewendet werden."
    elif not policy.get("synchronized"):
        message = "Die HA-Assist-Freigaben stimmen nicht mit der Voice-Hub-Gerätefreigabe überein."
    else:
        message = "Home Assistant verbunden · Assist-Freigaben synchron · Google-Home-Gerätemanager aktiv · Google-Cloud-Freigabe deaktiviert."

    with _lock:
        previous = _state["consecutive_failures"]
        _state.update({
            "running": True,
            "healthy": failures == 0,
            "speaker_manager_ready": manager_ok,
            "tls_setup_ready": tls_ok,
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
        print("[Sprachwächter] WARNUNG:", message)
    elif previous:
        print("[Sprachwächter] OK: Home Assistant und Assist-Freigaben wiederhergestellt.")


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
                print("[Sprachwächter] FEHLER:", type(error).__name__)
            time.sleep(max(10, int(interval)))

    threading.Thread(target=worker, name="voice-watchdog", daemon=True).start()


def snapshot():
    with _lock:
        result = dict(_state)
        try:
            shared = json.loads(_runtime_path().read_text(encoding="utf-8"))
            for key in ("last_command_at", "last_command_ok", "command_failures", "last_command_message"):
                if key in shared:
                    result[key] = shared[key]
        except (OSError, ValueError):
            pass
    checked = result["checked_at"]
    if checked and int(time.time()) - checked > 90:
        result.update(healthy=False, message="Watchdog-Prüfung ist überfällig.")
    return result


def _runtime_path():
    return Path(os.environ.get("SPOOFOOGLE_DATA_DIR", "/data/spoofoogle")) / "voice_watchdog_runtime.json"


def record_execution(ok, message=""):
    """Persist execution telemetry so isolated per-speaker workers share one dashboard."""
    path = _runtime_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(".lock")
    with _lock, lock_path.open("a+", encoding="utf-8") as lock_file:
        try:
            import fcntl
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        except ImportError:
            pass
        try:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            failures = int(data.get("command_failures", 0) or 0)
            if not ok:
                failures += 1
            data.update({
                "last_command_at": int(time.time()),
                "last_command_ok": bool(ok),
                "command_failures": failures,
                "last_command_message": str(message)[:160],
            })
            fd, pending = tempfile.mkstemp(prefix=".voice-watchdog-", dir=str(path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as output:
                    json.dump(data, output, ensure_ascii=False)
                    output.write("\n")
                os.chmod(pending, 0o600)
                os.replace(pending, path)
            finally:
                if os.path.exists(pending):
                    os.unlink(pending)
            _state.update({key: data[key] for key in (
                "last_command_at", "last_command_ok", "command_failures", "last_command_message"
            ) if key in data})
        finally:
            try:
                import fcntl
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            except ImportError:
                pass
