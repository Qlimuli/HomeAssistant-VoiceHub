# Spoofoogle Add-on

Upstream: [bskrobek/spoofoogle](https://github.com/bskrobek/spoofoogle)

## Version 0.8.2

Fixes the aarch64 build. The previous image fell back to Alpine (`apt-get: not found`). This version builds on Debian Python 3.12 directly.

1. Stop the add-on if it is running.
2. Settings → Apps → ⋮ → Repositories → reload.
3. Update or reinstall. Latest version must be **0.8.2**.
4. Start, then open the web UI on port 8088.

The local build downloads Python packages and can take several minutes.
