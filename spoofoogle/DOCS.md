# Home Assistant Voice Hub 0.9.5

## Open the interface

Install or update the add-on from the Home Assistant App Store and open **Open Web UI**. The Home Assistant Ingress panel is titled **Voice Hub** and opens the management interface inside Home Assistant. The former standalone mini-dashboard is no longer the main interface.

## Add and authorize smart-home devices

1. Add each physical light, switch, cover, vacuum, media player, lock, sensor or other product to Home Assistant using its supported integration or protocol.
2. Open **Voice Hub → Geräte & Freigaben**.
3. Search by entity name, entity ID, room, manufacturer or device model.
4. Select only the individual entities that the local speaker agents may control. You can enable all entities for a device or choose them individually.
5. Save the list. Voice Hub writes the exposure policy to Home Assistant and reads it back before reporting success.

A Home Assistant device integration must already exist. Voice Hub does not pair arbitrary Zigbee, Z-Wave, Matter, Wi-Fi or vendor devices by itself; it controls the entities created by Home Assistant.

**Default deny:** new HA entities are not automatically allowed. Only the stored Voice Hub allowlist is exposed to Home Assistant's local conversation assistant. The watchdog checks for drift and attempts to reapply that list. Before a native service call, Voice Hub checks the entity allowlist and the live HA Assist/Google Assistant exposure policy again. If the policy cannot be verified, the command is denied.

## Google Home speaker management

Use **Voice Hub → Google-Home-Lautsprecher** to discover Mini/Nest Mini devices via mDNS. The speaker must also exist in Home Assistant's Google Cast integration. Add/bind the discovered speaker to its HA Cast device, assign or verify its Home Assistant area, and complete the available transport/setup checks before starting its managed local agent.

A speaker is considered locally active only when its managed agent is running and its voice connection is confirmed. An active process alone is not proof that audio is being intercepted.

## Local speech and return audio

For an onboarded and managed speaker, the supported local S3 speech endpoint is handled by the Voice Hub worker. Recognized text is processed by Home Assistant's native conversation agent through the Supervisor WebSocket command conversation/process. Home Assistant's spoken response is returned in the same local speaker audio session.

The current implementation uses the Home Assistant native conversation agent, not an external MCP proxy. The command history stores the recognized phrase, timestamp, speaker and configured room, result, and resolved successful/failed HA targets. It does not store raw microphone audio.

The user-defined exact-phrase editor can route exact phrases to a particular allowlisted entity and supported service. Normal Home Assistant Assist requests are also processed by the native local conversation route, subject to the same exposed-entity allowlist. Ambiguous or unrecognized device intents are failed closed instead of being sent to the configured general LLM backend as a device-control request.

## Home Assistant Google Assistant exposure

Voice Hub disables automatic exposure for both the local conversation assistant and Home Assistant's cloud.google_assistant assistant. It clears existing exposure entries and exposes the locally approved entities only to conversation. This changes Home Assistant's global Google Assistant Cloud exposure configuration; it is not limited to one speaker. Do not separately re-expose entities to that HA cloud assistant if you want to keep this policy.

This policy does not disable vendor cloud connections already configured directly in the Google Home app or third-party cloud integrations. Such integrations are separate from Home Assistant's cloud.google_assistant exposure registry.

## Network and wake-word limits

**IPv4:** the inherited managed-speaker forwarding rules redirect supported local speech traffic and block IPv4 WAN forwarding while the local agent is running.

**IPv6:** IPv6 WAN isolation is not yet implemented or verified by the inherited speaker network manager. A speaker that still has IPv6 Internet access may retain a Google Cloud route. Until IPv6 is disabled for these speakers or blocked at the router/VLAN and independently verified, Voice Hub must not be treated as a guaranteed complete cloud bypass. The dashboard warns about this condition.

The Google Home firmware wake phrase **Hey Google** remains required. An ordinary Google Home Mini/Nest Mini does not expose its continuously captured raw microphone stream to this add-on. A custom wake word therefore cannot be installed on that microphone path. Custom wake-word detection requires a separate compatible local microphone/satellite.

## Watchdog and history

The watchdog checks HA connectivity, command configuration and the live HA exposure policy every 30 seconds. A policy mismatch triggers a best-effort reapplication of the stored deny-by-default allowlist. A failure to verify the policy is shown as unhealthy and native service dispatch is blocked. Command execution telemetry is stored centrally so isolated per-speaker worker processes appear in the same dashboard.

The dashboard history is bounded and stored under /data/spoofoogle/voice_history.jsonl. It records text and target metadata, not audio.

## Operational notes

- The add-on needs Supervisor API access and elevated network privileges for managed speaker networking.
- The add-on uses host networking. Keep Home Assistant and the add-on updated and do not expose its management interface to the public Internet.
- GitHub CI validates Python compilation, unit/security tests and JavaScript syntax. A live test with the user's HA instance and physical Google Home speakers is still required.
