# Spoofoogle Add-on

Upstream: [bskrobek/spoofoogle](https://github.com/bskrobek/spoofoogle)

## Rebuild after this update

Version **0.8.0-alpha.6.2** switches to **Python 3.12** (required by upstream) and starts:

- `panel_server.py --port 8088` (dashboard)
- `device_manager.py` (speaker supervisor)

1. Settings → Apps → three-dot menu → Repositories → reload this repo
2. On the Spoofoogle card: **Rebuild** (or uninstall + install)
3. Start the add-on and open the Web UI (port 8088)

First start can take several minutes (pip already done at build time; models may still download).

## Limitations

Host networking + elevated privileges are enabled. Full speaker interception is still best-effort inside a container; a native Linux install remains the most reliable path for production use.
