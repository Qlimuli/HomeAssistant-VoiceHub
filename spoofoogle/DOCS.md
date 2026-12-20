## Fehlerbehebung: fehlende TLS-Zertifikate (Version 0.9.12)

Wenn im Protokoll `tls_bundle_required` erscheint, ist die lokale Google-Home-Mikrofonstrecke nicht verfügbar. mDNS kann Lautsprecher weiterhin finden und Whisper/Piper können bereit sein; beides beweist keine funktionierende Audioverbindung.

**Wichtige Sicherheitsanalyse:** Der Upstream-Mechanismus zur automatischen TLS-Erstellung leitet einen privaten Schlüssel aus einem öffentlich bekannten, kompromittierten Zwischenzertifikat ab. Das ist keine sichere Zertifikatserstellung. Der Voice Hub sperrt diesen Mechanismus deshalb sowohl beim Start als auch am Vorbereitungs-Endpunkt dauerhaft. Die frühere Konfigurationsoption wurde entfernt.

Es gibt derzeit keinen sicheren Weg, ein neues Zertifikat für die von der Google-Firmware erwarteten Google-Dienstnamen auszustellen. Ein selbst signiertes Zertifikat oder ein normales Zertifikat für die eigene Home-Assistant-Domain wird von den Lautsprechern nicht als Ersatz akzeptiert. Auch ein manuelles Kopieren der alten Schlüsseldateien wäre keine sichere Reparatur. **Der Google-Mikrofontransport bleibt daher deaktiviert, bis die Transportarchitektur ersetzt wurde.**

### Was weiterhin funktioniert

- mDNS-Erkennung der Google-Cast-Geräte im lokalen Netzwerk.
- Lokale Sprachmodelle Whisper und Piper.
- Home-Assistant-Gerätefreigaben, Befehlsverwaltung und Protokolloberfläche.
- Mit der Integration `FaserF/ha-googlehome` zusätzlich lokale Geräteinformationen, Lautstärke, Wecker, Timer und weitere lokale Lautsprecherfunktionen über die Geräte-API auf Port 8443.

Die Integration `FaserF/ha-googlehome` ersetzt **nicht** den Mikrofon-/S3-Audiotransport des Voice Hub. Sie kann lokale Lautsprecherfunktionen bereitstellen, aber nicht die Google-Home-Mikrofonaufnahme in die lokale Whisper-Pipeline umleiten.

### Nächster technischer Entwicklungsschritt

Für eine sichere vollständige Sprachsteuerung muss der Voice Hub den bisherigen S3/TLS-Man-in-the-Middle-Transport ersetzen. Die lokale Google-Home-Geräte-API eignet sich für Status, Lautstärke, Wecker und Timer; für die Mikrofonaufnahme und Rückgabe von Sprachantworten ist jedoch ein anderer, von der Gerätefirmware unterstützter Audiopfad erforderlich. Bis dieser implementiert und auf echten Lautsprechern getestet ist, darf kein Lautsprecher als verbunden angezeigt werden.

# Home Assistant Voice Hub 0.9.10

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

## TLS-Kompatibilitätsmodus und Sicherheit

Der Start prüft Zertifikate, Schlüssel und Hostnamen, bevor der Geräte-Manager gestartet wird. Ein fehlendes oder ungültiges Zertifikat führt zu einer klaren Warnung; der Worker wird nicht mit fehlenden Dateien gestartet.

**Wichtig:** Der optionale Legacy-Bootstrap des Upstream-Projekts verwendet einen ausdrücklich widerrufenen Zwischenzertifikat-Schlüssel. Er ist deshalb standardmäßig deaktiviert. Nur wenn du dieses bekannte Risiko bewusst akzeptierst, kannst du in der Add-on-Konfiguration `allow_legacy_tls_bootstrap` aktivieren. Bevorzugt sollte ein gültiges, bewusst bereitgestelltes TLS-Bundle verwendet werden. Ein erfolgreicher Dateicheck ist kein Nachweis, dass die Firmware das Zertifikat akzeptiert; dafür ist der echte Lautsprecher-Transporttest erforderlich.

## Google Home speaker management

Use **Voice Hub → Google-Home-Lautsprecher** for the complete speaker onboarding sequence:

1. Under **Netzwerk für lokale Lautsprecher**, select **Netzwerk automatisch erkennen** and verify the host interface, IPv4 address, subnet, router IP and router MAC. Save the settings before discovering speakers.
2. Select **Lautsprecher suchen**. Voice Hub discovers Google Home Mini and Nest Mini devices on the configured IPv4 LAN using mDNS.
3. For each new device, choose **Profil anlegen / Verbindung prüfen**. This verifies that the speaker responds on its Cast port and that the observed MAC address matches the discovered speaker.
4. Choose **HA-Gerät und Raum binden**. The speaker must also exist in Home Assistant's Google Cast integration and its Cast device must be assigned to a Home Assistant area. Voice Hub matches the Cast UUID to the Home Assistant device registry and stores that exact source device ID.
5. Choose **Lokalen Transport testen**. The speaker must successfully establish the local S3/TLS session and receive a local response.
6. Only after the transport test is confirmed will **Lokalen Agent starten** become available.

A speaker is shown as **Lokaler Sprachpfad aktiv** only when its managed agent is running and its voice connection is confirmed. A running process alone is not proof that its audio is intercepted. If the device is unavailable or has a changed identity, the manager disables unsafe actions until it is checked again.

The network settings are used for IPv4 discovery and local traffic redirection. They do not configure an IPv6 router firewall. The required IPv6 WAN block must be configured separately on the router/VLAN for every managed speaker.

## Local speech and return audio

For an onboarded and managed speaker, the supported local S3 speech endpoint is handled by the Voice Hub worker. Recognized text is processed by Home Assistant's native conversation agent through the Supervisor WebSocket command conversation/process. Home Assistant's spoken response is returned in the same local speaker audio session.

The current implementation uses the Home Assistant native conversation agent, not an external MCP proxy. The command history stores the recognized phrase, timestamp, speaker and configured room, result, and resolved successful/failed HA targets. It does not store raw microphone audio.

The user-defined exact-phrase editor can route exact phrases to a particular allowlisted entity and supported service. Normal Home Assistant Assist requests are also processed by the native local conversation route, subject to the same exposed-entity allowlist. Ambiguous or unrecognized device intents are failed closed instead of being sent to the configured general LLM backend as a device-control request.

## Google Assistant Cloud Bridge (ohne Nabu Casa)

Voice Hub enthält unter **Google Assistant Cloud** einen YAML-Generator für die offizielle Home-Assistant-Integration `google_assistant`. Er exportiert ausschließlich die in Voice Hub gespeicherten, unterstützten Entity-Freigaben und übernimmt den HA-Raumnamen als Google-Raumhinweis. `expose_by_default: false` sorgt dafür, dass neue Entitäten nicht automatisch an Google gehen.

Diese Bridge nutzt die native Google-Assistant-Cloud: Die Google-Home-Mikrofone und das Aktivierungswort bleiben erhalten, Google führt Spracherkennung und Assistant-Verarbeitung aus und ruft anschließend Home Assistant auf. **Sie überträgt kein Mikrofon-Audio lokal an Whisper/Piper und ersetzt nicht den Spoofoogle-S3-Mikrofontransport.**

Voraussetzungen für den Betrieb ohne Nabu Casa:
- Eine öffentlich erreichbare Home-Assistant-URL mit Hostnamen und gültigem TLS-Zertifikat. Die internen URLs `homeassistant.local`, `homeassistant.fritz.box` und `192.168.178.7` sind für Googles Cloud-Aufruf nicht ausreichend.
- Ein Google-Home-Developer-Console-Projekt mit Cloud-to-Cloud-Integration.
- Ein Google-Cloud-Servicekonto mit Rolle **Service Account Token Creator**, heruntergeladener JSON-Schlüssel und aktivierter HomeGraph API.
- Die Datei `SERVICE_ACCOUNT.json` liegt im HA-Konfigurationsordner neben `configuration.yaml`.

Den YAML-Block im Voice-Hub-Tab erzeugen und in `configuration.yaml` übernehmen. Die Google-Developer-Console benötigt:
- OAuth Client ID: `https://oauth-redirect.googleusercontent.com/r/PROJECT_ID`
- Client Secret: beliebiger nicht leerer Wert ohne Sonderzeichen (Home Assistant verwendet ihn nicht).
- Authorization URL: `https://DEINE-EXTERNE-HA-DOMAIN/auth/authorize`
- Token URL: `https://DEINE-EXTERNE-HA-DOMAIN/auth/token`
- Cloud fulfillment URL: `https://DEINE-EXTERNE-HA-DOMAIN/api/google_assistant`

Nach einem HA-Neustart in der Google-Home-App unter **Works with Google** die Testintegration verknüpfen und Geräte synchronisieren. Die Konfiguration und Zugangsdaten werden nicht vom Add-on gespeichert oder an Voice Hub übertragen.

## Home Assistant Google Assistant exposure

Voice Hub disables automatic exposure for both the local conversation assistant and Home Assistant's cloud.google_assistant assistant. It clears existing exposure entries and exposes the locally approved entities only to conversation. This changes Home Assistant's global Google Assistant Cloud exposure configuration; it is not limited to one speaker. Do not separately re-expose entities to that HA cloud assistant if you want to keep this policy.

This policy does not disable vendor cloud connections already configured directly in the Google Home app or third-party cloud integrations. Such integrations are separate from Home Assistant's cloud.google_assistant exposure registry.

## Network and wake-word limits

**IPv4:** the inherited managed-speaker forwarding rules redirect supported local speech traffic and block IPv4 WAN forwarding while the local agent is running.

**IPv6:** IPv6 WAN isolation is not yet implemented or verified by the inherited speaker network manager. A speaker that still has IPv6 Internet access may retain a Google Cloud route. Until IPv6 is disabled for these speakers or blocked at the router/VLAN and independently verified, Voice Hub must not be treated as a guaranteed complete cloud bypass. The dashboard warns about this condition.

The Google Home firmware wake phrase **Hey Google** remains required. An ordinary Google Home Mini/Nest Mini does not expose its continuously captured raw microphone stream to this add-on. A custom wake word therefore cannot be installed on that microphone path. Custom wake-word detection requires a separate compatible local microphone/satellite.

## Protokoll- und Verbindungsprüfung

Unter **Übersicht → Protokoll- und Verbindungsprüfung** kann die Protokollierung manuell geprüft werden. Der Check kontrolliert den Heartbeat der Geräteverwaltung sowie Sprachverlauf, nativen Sprachtransport, STT-Diagnose und vorhandene Lautsprecher-Transportprotokolle. Fehlende Dateien sind nicht automatisch ein Fehler: Ein Transportprotokoll wird erst nach einem gestarteten Lautsprechertest angelegt.

Auf den Lautsprecherkarten werden zusätzlich die gezählten lokalen S3-Audioanfragen, eingereichten Antworten sowie die Zeitpunkte der letzten Ereignisse angezeigt. Ein aktiver Prozess allein gilt weiterhin nicht als bestätigter Sprachpfad.

## Watchdog and history

The watchdog checks HA connectivity, command configuration and the live HA exposure policy every 30 seconds. A policy mismatch triggers a best-effort reapplication of the stored deny-by-default allowlist. A failure to verify the policy is shown as unhealthy and native service dispatch is blocked. Command execution telemetry is stored centrally so isolated per-speaker worker processes appear in the same dashboard.

The dashboard history is bounded and stored under /data/spoofoogle/voice_history.jsonl. It records text and target metadata, not audio.

## Operational notes

- The add-on needs Supervisor API access and elevated network privileges for managed speaker networking.
- The add-on uses host networking. Keep Home Assistant and the add-on updated and do not expose its management interface to the public Internet.
- GitHub CI validates Python compilation, unit/security tests and JavaScript syntax. A live test with the user's HA instance and physical Google Home speakers is still required.
