# Spoofoogle Home Assistant Add-on

This add-on wraps the upstream project **[Spoofoogle](https://github.com/bskrobek/spoofoogle)**.

## What it does

Spoofoogle turns supported Google Home Mini (Gen1) and Nest Mini (Gen2) speakers into a local voice assistant:

- Keeps the native "Hey Google" wake word
- Local speech recognition (Whisper) and synthesis (Piper)
- Optional Home Assistant control via a compatible MCP server
- AI backends: Codex CLI (default), OpenAI API or DeepSeek API

## Prerequisites

- Speakers already set up in the Google Home app on the same LAN
- Compatible firmware (**3.78.540761** at the time of writing)
- Home Assistant with enough resources (Whisper models need RAM)
- For full HA control: a compatible HA-MCP server exposing the `ha_*` tools listed in the upstream README

## Configuration options

| Option | Description |
|--------|-------------|
| `upstream_ref` | Git tag / branch / commit of the upstream Spoofoogle repo to use at build time |
| `speech_language` | Default response / speech language (en, pl, de, …) |
| `whisper_model` | Whisper model size (tiny → medium) |
| `panel_password` | Initial dashboard password (min. 12 characters recommended). Leave empty after first setup. |
| `log_level` | Logging verbosity |

## First start

1. Install and start the add-on.
2. Open the Web UI (port 8088).
3. Follow the upstream first-run wizard (Google Home pairing → AI → speakers → optional HA rooms → prepare each speaker).

## Limitations of the add-on packaging

The original Spoofoogle installer installs systemd services and expects a full Linux host with host networking and certain capabilities. The add-on therefore runs with `host_network: true` and elevated privileges. Even then, some parts of speaker preparation / interception may behave differently inside a container. If you encounter problems, fall back to a native install on a dedicated Linux machine as documented upstream.

## Updates

When a new upstream release appears:

1. Bump `version` in `config.yaml`.
2. Update `UPSTREAM_REF` in the Dockerfile (or the `upstream_ref` option).
3. Rebuild / reinstall the add-on.

A workflow in this repository can automate watching upstream releases.

## Support

- Upstream documentation & issues: https://github.com/bskrobek/spoofoogle
- Packaging issues: https://github.com/Qlimuli/spoofoogle-ha-addon/issues
