# Spoofoogle Home Assistant Add-on Repository

This repository packages **[Spoofoogle](https://github.com/bskrobek/spoofoogle)** as a Home Assistant Add-on so you can install it from the HA App Store / Supervisor.

> **Upstream project:** [bskrobek/spoofoogle](https://github.com/bskrobek/spoofoogle)  
> Local voice assistant for Google Home Mini (Gen1) and Nest Mini (Gen2). Native "Hey Google", local Whisper/Piper, optional Home Assistant control via MCP, Codex CLI / OpenAI / DeepSeek backends.

## Important warnings

- Spoofoogle is **experimental alpha** and currently only supports firmware **3.78.540761** (3.79.x is not supported).
- The original software is designed for a full Linux host (Ubuntu 24.04+ / Debian 13) with systemd, host networking, nftables, libpcap, mDNS and certain capabilities.
- Running it as a Home Assistant add-on is therefore **best-effort**. You will almost certainly need:
  - `host_network: true`
  - elevated privileges / capabilities (`NET_ADMIN`, `NET_RAW`, etc.)
  - enough RAM/CPU for Whisper + Piper models
- A native install on a dedicated Linux machine is still the most reliable way. This add-on is provided so you can try the integration path from Home Assistant.

## Installation

1. In Home Assistant go to **Settings → Apps** (or **Add-ons**).
2. Click the three-dot menu → **Repositories**.
3. Add this repository URL:

   ```
   https://github.com/Qlimuli/spoofoogle-ha-addon
   ```

4. Find **Spoofoogle** in the store, install it, configure options and start it.
5. Open the Web UI (port 8088 by default) and follow the first-run wizard of the upstream project.

You can also use a My Home Assistant link once the repository is public:

[![Open your Home Assistant instance and show the add add-on repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FQlimuli%2Fspoofoogle-ha-addon)

## Keeping up to date with upstream

- The add-on version is intentionally tied to upstream releases of Spoofoogle.
- When a new version is published on the original repository, update the `version` in `spoofoogle/config.yaml` and the `UPSTREAM_REF` (tag or commit) in the Dockerfile / build args, then push a new tag/release here.
- A GitHub Action (see `.github/workflows/sync-upstream.yml`) can be enabled to watch upstream releases and open a PR or bump the version automatically.

## Structure

```
repository.yaml          # Makes this a valid HA add-on repository
spoofoogle/
  config.yaml            # Add-on metadata & options
  Dockerfile             # Builds the container (clones upstream)
  run.sh                 # Entrypoint that starts Spoofoogle processes
  DOCS.md                # Shown in the HA UI
  build.yaml             # Optional build overrides
```

## License & attribution

- This packaging repository: MIT (same spirit as upstream).
- Spoofoogle itself: MIT – see [upstream LICENSE](https://github.com/bskrobek/spoofoogle/blob/main/LICENSE).
- No affiliation with Google. Use only on devices and networks you own/administer.

## Support

- Upstream issues / discussion: https://github.com/bskrobek/spoofoogle/issues
- Packaging issues: open an issue in this repository.
