"""Local media controls through the same HA allowlist as every other device action."""
import logging
import time
from agent_context import device
from music_intents import artist_request, control_request, response as localized_response
from speech_preferences import load as load_speech


def _audit(root, question, status, response, entity, service=None):
    target = []
    if isinstance(entity, str) and entity:
        target = [{
            "entity_id": entity,
            "name": entity,
            "domain": "media_player",
            "service": service or "",
        }]
    try:
        from voice_audit import record
        record(root, question, status=status, response=response,
               targets=target, route="local_media")
    except Exception:
        logging.warning("[local-media] audit write failed")
    try:
        from voice_watchdog import record_execution
        record_execution(status in {"success", "query"}, response)
    except Exception:
        pass


def handle(question, root):
    policy_path = __import__("pathlib").Path(root) / "ha_local_assist.json"
    try:
        import json
        policy = json.loads(policy_path.read_text(encoding="utf-8-sig")) if policy_path.exists() else {}
    except (OSError, ValueError):
        return "Die lokale Home-Assistant-Konfiguration ist fehlerhaft. Es wurde kein Media-Player gesteuert."
    if policy.get("enabled", True) is not True:
        return None

    settings = load_speech(root)
    language = settings["music_language"]
    if language == "auto":
        from local_voice_commands import for_root
        language = for_root(root)["base_language"]
        from music_intents import supported_languages
        if language not in supported_languages():
            language = "en"

    action = control_request(question, language, settings["music_aliases"])
    artist = artist_request(question, language, settings["music_aliases"]) if action is None else None
    if action is None and artist is None:
        return None

    from speech_languages import selected
    response_language = selected(root)
    say = lambda key, **values: localized_response(response_language, key, **values)

    target = device(root)
    entity = target.get("music_assistant_entity_id") or target.get("cast_entity_id")
    entry = target.get("music_assistant_config_entry_id")
    if not entity:
        answer = say("control_missing")
        _audit(root, question, "blocked", answer, None)
        return answer

    started = time.monotonic()
    service_name = None

    def finish(answer, status, service=None):
        _audit(root, question, status, answer, entity, service or service_name)
        try:
            from privacy import metric, transcript_diagnostic
            metric(root, "local_ha", {
                "route": "handled" if status in {"success", "query"} else "handled_error",
                "response_type": "action_done" if status == "success" else "query_answer" if status == "query" else "error",
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "target_count": 1 if status in {"success", "partial"} else 0,
            })
            transcript_diagnostic(root, question, {
                "route": "handled" if status in {"success", "query"} else "handled_error",
                "response_type": "action_done" if status == "success" else "query_answer" if status == "query" else "error",
                "elapsed_seconds": round(time.monotonic() - started, 3),
            })
        except (OSError, ValueError, TypeError):
            logging.warning("[local-media] diagnostic write failed")
        return answer

    try:
        from ha_native import authorized_entity_state, call_service, music_assistant_call
        if action is not None:
            current = authorized_entity_state(entity)
            before = current.get("state")
            if before in ("unavailable", "unknown") or before is None:
                return finish(say("control_unavailable"), "error")
            if before in ("idle", "off") or (action == "pause" and before == "paused"):
                return finish(say("inactive"), "query")
            service_name = "media_stop" if action == "stop" else "media_pause"
            call_service({"entity_id": entity, "service": service_name, "service_data": {}})
            after = authorized_entity_state(entity).get("state")
            if (action == "stop" and after in ("idle", "off", "paused")) or (action == "pause" and after == "paused"):
                return finish(say("stopped" if action == "stop" else "paused"), "success")
            return finish(say("control_unconfirmed"), "error")

        if not isinstance(entry, str) or not entry:
            return finish(say("control_missing"), "blocked")
        service_name = "music_assistant.search"
        found = music_assistant_call(entity, "search", {
            "config_entry_id": entry, "name": artist,
            "media_type": ["artist"], "limit": 5,
        })
        artists = found.get("service_response", {}).get("artists", [])
        exact = {
            item["uri"]: item for item in artists
            if isinstance(item, dict)
            and isinstance(item.get("uri"), str)
            and _fold(item.get("name", "")) == _fold(artist)
        }
        if not exact:
            return finish(say("search_error"), "query")
        if len(exact) != 1:
            return finish(say("ambiguous"), "blocked")
        selected_artist = next(iter(exact.values()))
        service_name = "music_assistant.play_media"
        music_assistant_call(entity, "play_media", {
            "media_id": selected_artist["uri"],
            "media_type": "artist",
            "enqueue": "play",
        })
        after = authorized_entity_state(entity).get("state")
        if after == "playing":
            return finish(say("playing", artist=selected_artist["name"]), "success")
        return finish(say("unconfirmed"), "error")
    except PermissionError:
        answer = "Dieser Media-Player ist in Voice Hub nicht freigegeben. Es wurde nichts gesteuert."
        return finish(answer, "blocked")
    except Exception as error:
        logging.warning("[local-media] failed type=%s elapsed_seconds=%.3f",
                        type(error).__name__, time.monotonic() - started)
        return finish(say("control_error"), "error")


def _fold(value):
    import unicodedata
    value = unicodedata.normalize("NFKC", str(value)).casefold()
    return " ".join("".join(char if char.isalnum() else " " for char in value).split())
