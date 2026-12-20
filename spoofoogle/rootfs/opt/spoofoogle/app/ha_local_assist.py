"""Local Home Assistant Assist routing through Supervisor; no external MCP proxy."""
import json
import logging
from pathlib import Path
import re
import threading
import time

from speech_system_messages import message as system_message

ROOT = Path(__file__).resolve().parent
NATIVE_AGENT = "conversation.home_assistant"
NO_MATCH = {"no_intent_match", "no_valid_targets"}


def diagnostic_hints(question):
    import unicodedata
    folded = "".join(c for c in unicodedata.normalize("NFKD", question.lower().replace("ł", "l"))
                     if not unicodedata.combining(c))
    words = re.findall(r"[a-z0-9]+", folded)
    return {
        "input_word_count": len(words),
        "office_word_seen": any(w.startswith(("gabinet", "gabinec", "biur", "office")) for w in words),
        "light_word_seen": any(w.startswith(("swiatl", "oswietl", "lamp")) for w in words),
    }


def speech(response):
    value = response.get("speech", {}).get("plain", {}).get("speech")
    if isinstance(value, str) and value.strip():
        return value.strip()
    value = response.get("speech", {}).get("ssml", {}).get("speech")
    if isinstance(value, str):
        import html
        return html.unescape(re.sub(r"<[^>]*>", "", value)).strip()
    return ""


def _looks_like_device_command(question, root=ROOT):
    """Fail closed for device-specific phrases rather than handing them to an LLM."""
    import unicodedata
    value = unicodedata.normalize("NFKD", question.casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^a-z0-9]+", " ", value).strip()
    words = set(value.split())
    action = {
        "an", "ein", "aus", "auf", "ab", "zu", "einschalten", "ausschalten",
        "schalte", "schalt", "mach", "mache", "stelle", "stell", "setze",
        "dimme", "dimmen", "offne", "schliesse", "stoppe", "starte",
        "pausiere", "spiele", "aktiviere", "deaktiviere", "verriegle",
        "entriegle", "fahre", "fahr", "hoch", "runter", "heller", "dunkler",
        "warmer", "kalter", "temperature", "temperatur", "turn", "switch",
        "activate", "deactivate", "open", "close", "lock", "unlock", "start",
        "stop", "pause", "play", "dim", "set", "increase", "decrease",
    }
    device = {
        "licht", "lichter", "lampe", "lampen", "beleuchtung", "steckdose",
        "steckdosen", "schalter", "rollo", "rollladen", "jalousie", "jalousien",
        "ventilator", "heizung", "thermostat", "klima", "klimaanlage",
        "staubsauger", "saugroboter", "roboter", "fernseher", "tv", "rollos",
        "tuer", "tur", "schloss", "garage", "markise", "luftung", "rasenmaeher",
        "media", "player", "vacuum", "light", "switch", "fan", "cover",
        "climate", "lock", "curtain", "blind", "shutter", "socket", "outlet",
        "heater", "thermostat", "television", "speaker", "door", "gate",
    }
    if words & action and words & device:
        return True
    # Match the configured HA names too. This covers user-defined names such
    # as "Carportstrahler" or "Luba" which are not part of a static vocabulary.
    try:
        from ha_native import _catalog
        for item in _catalog():
            name = re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize(
                "NFKD", str(item.get("name", "")).casefold()))
            name = "".join(ch for ch in name if not unicodedata.combining(ch)).strip()
            entity = re.sub(r"[^a-z0-9]+", " ", str(item.get("entity_id", "")).casefold())
            for candidate in (name, entity):
                if candidate and len(candidate) >= 3 and candidate in value:
                    return True
    except Exception:
        # Static device/action vocabulary remains as a fail-closed fallback.
        pass
    return False


def _audit(root, question, status, response="", targets=None, route="conversation"):
    try:
        from voice_audit import record
        record(root, question, status=status, response=response, targets=targets or [], route=route)
    except Exception:
        logging.warning("[ha-local] voice audit write failed")
    try:
        from voice_watchdog import record_execution
        record_execution(status in {"success", "query"}, response or status)
    except Exception:
        pass


class Router:
    def __init__(self):
        self.lock = threading.RLock()
        self.conversation_id = None
        self.last_local = 0
        self.policy_checked_at = 0

    def clear_context(self):
        self.conversation_id = None
        self.last_local = 0

    def ensure_policy(self):
        # Check the live registry before every Assist conversation. HA's
        # conversation agent performs service calls internally, so the policy
        # cannot be checked only at our separate service-call endpoint.
        from ha_native import verify_voice_assistant_policy
        result = verify_voice_assistant_policy()
        if not result.get("synchronized"):
            raise RuntimeError("Die Assist-Freigaben sind nicht sicher synchronisiert.")
        self.policy_checked_at = time.monotonic()

    def warm(self, root):
        try:
            policy = json.loads((Path(root) / "ha_local_assist.json").read_text(encoding="utf-8-sig"))
            if policy.get("enabled", True) is False:
                return
            from ha_native import _websocket_commands
            from speech_languages import selected
            _websocket_commands([("conversation/prepare", {
                "language": policy.get("language", selected(root)),
                "agent_id": NATIVE_AGENT,
            })])
        except FileNotFoundError:
            return
        except Exception as error:
            logging.info("[ha-local] warm error_type=%s", type(error).__name__)

    def handle(self, question, history=None, root=ROOT, outcome=None):
        if not isinstance(question, str) or not question.strip():
            return None
        path = Path(root) / "ha_local_assist.json"
        if path.exists():
            try:
                policy = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                return "Die lokale Home-Assistant-Konfiguration ist fehlerhaft. Es wurde kein Gerät gesteuert."
        else:
            policy = {}
        # The local HA route is on by default for managed speaker agents.
        if policy.get("enabled", True) is False:
            self.clear_context()
            return None
        if policy.get("enabled", True) is not True:
            return "Die lokale Home-Assistant-Steuerung ist falsch konfiguriert."
        if policy.get("agent_id", NATIVE_AGENT) != NATIVE_AGENT:
            return "Der lokale Sprachpfad darf nur den Home-Assistant-Konversationsagenten verwenden."
        from speech_languages import selected
        language = policy.get("language", selected(root))
        if not isinstance(language, str) or not re.fullmatch(r"[a-z]{2}(?:-[A-Za-z]{2})?", language):
            return "Die Spracheinstellung für Home Assistant ist ungültig."
        started = time.monotonic()
        route, response_type, error_code, target_count = "error", None, None, 0
        with self.lock:
            try:
                if not history or time.monotonic() - self.last_local > 300:
                    self.clear_context()
                self.ensure_policy()
                data = {"text": question, "language": language, "agent_id": NATIVE_AGENT}
                if self.conversation_id:
                    data["conversation_id"] = self.conversation_id
                device = policy.get("device_id")
                if device:
                    if not isinstance(device, str) or not re.fullmatch(r"[a-f0-9]{32}", device):
                        raise ValueError("Invalid HA source device")
                    data["device_id"] = device
                from ha_native import conversation_process, resolve_conversation_targets
                conversation = conversation_process(data)
                response = conversation.get("response")
                response_type = response.get("response_type")
                details = response.get("data") or {}
                success = details.get("success", [])
                failures = details.get("failed", [])
                targets = resolve_conversation_targets(success) if success else []
                failed_targets = resolve_conversation_targets(failures) if failures else []
                for item in failed_targets:
                    item["result"] = "failed"
                target_count = len(targets)
                audit_targets = targets + failed_targets
                if response_type == "error":
                    code = details.get("code")
                    error_code = code if code in NO_MATCH | {"failed_to_handle", "unknown"} else "other"
                    self.clear_context()
                    if code == "no_valid_targets":
                        route = "blocked"
                        answer = speech(response) or "Das angefragte Gerät ist nicht für Voice Hub freigegeben oder nicht eindeutig. Es wurde nichts gesteuert."
                        _audit(root, question, "blocked", answer, audit_targets, route)
                        return answer
                    if code == "no_intent_match":
                        if _looks_like_device_command(question, root):
                            route = "blocked"
                            answer = "Diesen Smart-Home-Befehl konnte Home Assistant nicht eindeutig zuordnen. Es wurde kein Gerät gesteuert."
                            _audit(root, question, "not_matched", answer, [], route)
                            return answer
                        route = "fallback"
                        _audit(root, question, "not_matched", speech(response), [], route)
                        return None
                    route = "handled_error"
                    answer = speech(response) or system_message(root, "ha_action_unconfirmed")
                    _audit(root, question, "error", answer, audit_targets, route)
                    return answer
                if response_type not in ("action_done", "query_answer"):
                    raise ValueError("Unexpected native response type")
                route = "handled_partial" if failures else "handled"
                self.conversation_id = conversation.get("conversation_id")
                self.last_local = time.monotonic()
                answer = speech(response)
                if response_type == "action_done":
                    _audit(root, question, "partial" if failures else "success", answer, audit_targets, route)
                elif response_type == "query_answer":
                    _audit(root, question, "query", answer, audit_targets, route)
                if answer:
                    if response_type == "query_answer":
                        try:
                            from assistant_presentation import format_temperatures
                            return format_temperatures(answer, root)
                        except Exception:
                            return answer
                    return answer
                if failures:
                    return system_message(root, "ha_action_partial")
                return system_message(root, "ha_action_done") if response_type == "action_done" else system_message(root, "ha_no_spoken_response")
            except Exception as error:
                self.clear_context()
                logging.warning("[ha-local] failed error_type=%s", type(error).__name__)
                route = "unavailable"
                answer = "Home Assistant ist lokal nicht erreichbar oder die Gerätefreigabe konnte nicht geprüft werden. Es wurde kein Gerät gesteuert."
                _audit(root, question, "error", answer, [], route)
                return answer
            finally:
                if outcome is not None:
                    outcome["route"] = route
                elapsed = round(time.monotonic() - started, 3)
                logging.info("[ha-local] route=%s response_type=%s elapsed_seconds=%s", route, response_type, elapsed)
                try:
                    from privacy import metric
                    metric(root, "local_ha", {
                        "route": route,
                        "response_type": response_type if response_type in ("action_done", "query_answer", "error") else None,
                        "error_code": error_code,
                        "elapsed_seconds": elapsed,
                        "target_count": target_count,
                        **diagnostic_hints(question),
                    })
                except OSError:
                    pass
                try:
                    from privacy import transcript_diagnostic
                    transcript_diagnostic(root, question, {
                        "route": route, "response_type": response_type,
                        "error_code": error_code, "elapsed_seconds": elapsed,
                    })
                except (OSError, ValueError, TypeError):
                    logging.warning("[ha-local] transcript diagnostic unavailable")


_router = Router()


def handle(question, history=None, root=ROOT, outcome=None):
    return _router.handle(question, history=history, root=root, outcome=outcome)


def warm(root=ROOT):
    threading.Thread(target=_router.warm, args=(root,), name="ha-local-warm", daemon=True).start()


def clear_context():
    _router.clear_context()
