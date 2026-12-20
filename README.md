# Home Assistant Voice Hub

Home Assistant add-on for locally processing Google Home Mini / Nest Mini voice requests and controlling explicitly approved Home Assistant entities.

**Repository:** https://github.com/Qlimuli/HomeAssistant-VoiceHub

## Home Assistant installation

1. Open **Settings → Apps → App store → ⋮ → Repositories**.
2. Add https://github.com/Qlimuli/HomeAssistant-VoiceHub.
3. Reload the app store and install **Home Assistant Voice Hub**.
4. Open the add-on and use **Open Web UI** / the **Voice Hub** sidebar entry.

The add-on uses Home Assistant Ingress. The management dashboard is served inside Home Assistant; the former standalone port 8088 dashboard is not the primary UI.

## What the Voice Hub manages

The dashboard contains:

- **Overview:** Home Assistant connection, Assist exposure policy, active speakers, watchdog and recent activity.
- **Devices & permissions:** device groups from Home Assistant's device/entity registries, areas, floors, state and per-entity allow/deny switches.
- **Voice commands:** exact phrases mapped to an allowed HA entity and a supported service.
- **History:** timestamp, recognized phrase, speaker/room, result and the exact affected/failed HA entities.
- **Google Home speakers:** mDNS discovery, native Google Cast device binding, room assignment and speaker lifecycle controls.

Physical smart-home products must first be added to Home Assistant through their supported integration, Matter, Zigbee, Z-Wave or other supported connection. Voice Hub then reads those existing HA devices and decides which entities its local Assist route is allowed to see. It does not replace the device's Home Assistant integration or perform vendor pairing on its own.

## How local device control works

When a Google Home Mini/Nest Mini has been successfully onboarded and its local voice agent is active, its voice traffic for the local S3 speech endpoint is handled by the Voice Hub. Recognized speech is sent to Home Assistant's native conversation/process WebSocket API through the Supervisor connection. The Home Assistant response is returned through the speaker's local S3 audio session.

The Voice Hub stores an entity allowlist in /data/spoofoogle/ha_native_permissions.json and synchronizes it with Home Assistant's voice exposure settings:

- Only allowed entities are exposed to the local conversation assistant.
- Automatic exposure of new entities is disabled.
- Entities exposed to Home Assistant's cloud.google_assistant assistant are removed.
- The watchdog checks the policy every 30 seconds and attempts to restore the saved allowlist if it drifts.
- The service-dispatch boundary checks the policy again before a Voice Hub native service call.

The policy changes Home Assistant's global Google Assistant exposure list. This means entities are no longer available to Home Assistant's Google Assistant Cloud integration unless explicitly re-exposed elsewhere. It does not disconnect third-party cloud integrations already configured directly in the Google Home app.

## Important limits before relying on cloud isolation

A speaker must be fully onboarded, bound to its Home Assistant Cast device/area, pass the transport test, and show **Lokaler Sprachpfad aktiv** before its speech traffic can be treated as locally handled.

The currently inherited speaker network rules block IPv4 WAN forwarding and redirect the supported local speech traffic. IPv6 WAN isolation is **not yet implemented or verified**. A speaker with IPv6 Internet access may therefore still have a cloud route. Until IPv6 is disabled for these speakers or blocked at the router/VLAN and the result is verified, this add-on must not be described as a complete Google Cloud bypass.

Google Home's own **Hey Google** wake phrase remains required. Google does not expose the continuously captured raw microphone stream from an ordinary Mini/Nest Mini to this add-on, so a custom wake word cannot be substituted on that hardware. A separate local microphone/satellite is required for custom wake-word detection.

## Checks and development

The CI workflow compiles the add-on's Python modules, runs Home Assistant/voice-command/security regression tests and validates the dashboard JavaScript. GitHub CI does not replace end-to-end testing against a physical Google Home speaker and a live Home Assistant instance.

Upstream project: https://github.com/bskrobek/spoofoogle
