# Spoofoogle Add-on

Wrapper around [bskrobek/spoofoogle](https://github.com/bskrobek/spoofoogle).

## After updating this repository

1. In Home Assistant: **Settings → Apps → Repositories** (three-dot menu).
2. Refresh / re-check the repository `https://github.com/Qlimuli/spoofoogle-ha-addon`.
3. Install or rebuild **Spoofoogle**.

Local builds can take several minutes (Python deps + optional model download).

## Limitations

Spoofoogle expects a full Linux host with systemd, host networking and elevated capabilities. This add-on runs with `host_network: true` and elevated privileges, but speaker interception may still need a native install. Check the add-on logs if the UI does not appear on port 8088.
