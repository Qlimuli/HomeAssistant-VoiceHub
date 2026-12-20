# Spoofoogle Home Assistant Add-on Repository

**Repository URL to add in Home Assistant:**

```
https://github.com/Qlimuli/spoofoogle-ha-addon
```

Upstream project: [bskrobek/spoofoogle](https://github.com/bskrobek/spoofoogle)

## If the add-on does not appear or install

1. Open **Settings → Apps** → three-dot menu → **Repositories**.
2. Make sure `https://github.com/Qlimuli/spoofoogle-ha-addon` is listed.
3. Tap the three dots next to it and choose **Reload** / **Update** (wording depends on HA version).
4. Go back to the store and search for **Spoofoogle**.
5. Install. The first build is local and can take several minutes – watch the progress / logs.

If it still fails silently:

- Check **Settings → System → Logs** (Supervisor / Core) for messages containing `spoofoogle` or the repository URL.
- Ensure your machine architecture is `amd64` or `aarch64`.
- Try removing and re-adding the repository.

## Important

This is an experimental packaging. Spoofoogle is alpha software and designed for a dedicated Linux host. The add-on uses host networking and elevated privileges; full speaker preparation may still require the native installer from the upstream project.


## Native Home Assistant device control

The custom development branch adds a direct Supervisor/Core API integration, an entity-level permission page and local German on/off voice intents. No external HA-MCP server is required for this native path. See [add-on documentation](spoofoogle/DOCS.md) for setup, permission boundaries and current intent coverage.
