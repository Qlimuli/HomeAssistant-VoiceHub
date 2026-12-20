# Home Assistant Voice Hub 0.9.1

## Access the dashboard

Open `http://<Home-Assistant-IP>:8088` from a device on your LAN.
Password: the `panel_password` option (at least 12 characters). If it is empty, a random password is generated on first start, kept in `/data` and printed in the add-on log.

`homeassistant.local:8088` and other `.local` hostnames on private networks are allowed.
Access from the public internet is still blocked.

## Notes

0.8.5 used an invalid `watchdog` URL, so the Supervisor dropped the app from the store.
0.8.6 set `stage: stable` and a valid web UI URL.
0.8.7 relaxes the upstream LAN-only Host/peer check so the panel is reachable in Home Assistant before network onboarding is complete.
0.8.8 fixes the `/api/codex/models` crash (missing Codex CLI now returns a normal error instead of a traceback), downloads speech models over plain HTTPS with retries (Hugging Face Xet CDN errors) and keeps them in `/data` across updates.
0.8.9 removes the well-known default password (a random one is generated when `panel_password` is empty or still the old default) and shows the `device_manager` output in the add-on log.
0.8.10 logs a Google Cast mDNS probe at startup (`[mdns-probe]`) to help diagnose speaker discovery.
0.8.11 installs `nftables`/`iptables` in the image: `device_manager` crashed with `FileNotFoundError: /usr/sbin/nft`.


## Native Home Assistant integration (0.9.0)

The add-on can access Home Assistant Core directly through the Supervisor API. No separately hosted HA-MCP server is required for the native device-control path.

1. Open the Spoofoogle dashboard and select **Home-Assistant-Geräte** in the sidebar.
2. Load the entity list. Areas and entity names are read from Home Assistant's registries.
3. Explicitly select each entity that Spoofoogle may control and save the allowlist.
4. Use unambiguous German commands such as **„Schalte das Licht im Wohnzimmer ein“** or **„Schalte Stehlampe aus“**.

New entities are denied by default. Every native service call is checked against the saved allowlist on the server. The current voice parser intentionally supports explicit German on/off commands for lights, switches, fans and covers; ambiguous requests are not executed. The backend service allowlist additionally defines supported service calls for other entity domains in `ha_native.py`.

The add-on option `homeassistant_api: true` enables the Supervisor-provided Core API token. The token is not displayed in the dashboard and is not stored in the allowlist file. The permission file is stored in `/data/spoofoogle/ha_native_permissions.json` with restrictive file permissions.

**Scope:** This removes the external MCP requirement for entity discovery and the native, allowlist-enforced commands implemented here. Other upstream features that use the optional MCP connection remain separate. Google Home's Gemini is not exposed as a public, unlimited developer API; this add-on does not claim to call such an API.


## Configurable direct commands

Open the dashboard and select **Direktbefehle**. Create an exact spoken phrase, select an already-authorized Home Assistant entity, and choose a supported service. For example, map `Staubsaugroboter heimfahren` to `vacuum.<entity>` with `return_to_base`, or `Fernseher aus` to a `media_player` entity with `turn_off`. Save only succeeds for entities already allowed in **Home-Assistant-Geräte**. The permission is checked again for every execution.

These phrases are handled directly after speech recognition and do not require a second Voice Hub activation phrase. Google Home's own wake word is still required. A custom wake word cannot be substituted on Google Home Mini/Nest Mini because the raw always-on microphone stream is not exposed to this add-on.

Room selection by the Google Home speaker is not yet enabled in this release: the speech pipeline currently does not receive a verified speaker identity with each recognized phrase. Commands therefore target the explicitly selected entity and never guess a room.
