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


## Configurable direct voice commands

Open the authenticated dashboard and select **Direktbefehle**. Add exact German phrases and map each phrase to a Home Assistant entity and supported service. Commands are only accepted for entities already enabled in **Home-Assistant-Geräte**; permissions are rechecked when saving and again immediately before execution. The configuration is stored in the add-on runtime data directory.

Direct phrases are processed as soon as the existing speech pipeline receives recognized text. This removes a second Spoofoogle-specific activation phrase, but does not bypass the Google Home wake word. Google Home does not expose its continuously captured raw microphone stream to this add-on, so a custom wake word cannot be implemented for ordinary Google Home Mini/Nest Mini microphones.

Speaker-specific room context is not yet attached to the current speech-pipeline request. Until that is wired through and verified, configured commands target an explicit entity rather than guessing a room from the speaker.
