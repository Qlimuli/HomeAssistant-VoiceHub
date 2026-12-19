# Spoofoogle 0.8.11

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
