# Spoofoogle 0.8.8

## Access the dashboard

Open `http://<Home-Assistant-IP>:8088` from a device on your LAN.
Password: `spoofoogle-local` unless you changed `panel_password` in the add-on options.

`homeassistant.local:8088` and other `.local` hostnames on private networks are allowed.
Access from the public internet is still blocked.

## Notes

0.8.5 used an invalid `watchdog` URL, so the Supervisor dropped the app from the store.
0.8.6 set `stage: stable` and a valid web UI URL.
0.8.7 relaxes the upstream LAN-only Host/peer check so the panel is reachable in Home Assistant before network onboarding is complete.
0.8.8 fixes the `/api/codex/models` crash (missing Codex CLI now returns a normal error instead of a traceback), downloads speech models over plain HTTPS with retries (Hugging Face Xet CDN errors) and keeps them in `/data` across updates.
