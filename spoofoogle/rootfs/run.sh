#!/usr/bin/env bash
set -euo pipefail

echo "[spoofoogle] Starting add-on entrypoint..."

cd /opt/spoofoogle

# Persistent data lives under /data (Supervisor always mounts this)
mkdir -p /data/spoofoogle
export SPOOFOOGLE_DATA="/data/spoofoogle"

# Optional first-run password from add-on options (if the Supervisor injects options.json)
OPTIONS_FILE="/data/options.json"
if [[ -f "${OPTIONS_FILE}" ]]; then
  # Very light parsing – avoid depending on jq being present
  PANEL_PASSWORD=$(python3 -c "import json,sys; print(json.load(open('${OPTIONS_FILE}')).get('panel_password') or '')" 2>/dev/null || true)
  SPEECH_LANG=$(python3 -c "import json,sys; print(json.load(open('${OPTIONS_FILE}')).get('speech_language') or 'en')" 2>/dev/null || echo en)
  WHISPER_MODEL=$(python3 -c "import json,sys; print(json.load(open('${OPTIONS_FILE}')).get('whisper_model') or 'base')" 2>/dev/null || echo base)
  if [[ -n "${PANEL_PASSWORD}" ]]; then
    export SPOOFOOGLE_PANEL_PASSWORD="${PANEL_PASSWORD}"
  fi
else
  SPEECH_LANG=en
  WHISPER_MODEL=base
fi

echo "[spoofoogle] speech_language=${SPEECH_LANG} whisper_model=${WHISPER_MODEL}"

if [[ ! -x .venv/bin/python ]]; then
  echo "[spoofoogle] ERROR: venv missing – image build incomplete"
  sleep infinity
fi

# Best-effort upstream configure (non-fatal)
if [[ -f linux/configure_install.py ]]; then
  .venv/bin/python linux/configure_install.py \
    --speech-language "${SPEECH_LANG}" \
    --whisper-model "${WHISPER_MODEL}" \
    --yes 2>/dev/null || echo "[spoofoogle] configure_install skipped/failed (ok on re-run)"
fi

# Try to locate a long-running process. Upstream is systemd-oriented;
# we keep the container alive and surface a clear message.
echo "[spoofoogle] Looking for panel / device-manager entrypoints..."

if [[ -f app/device_manager.py ]]; then
  echo "[spoofoogle] Starting device_manager (background)..."
  .venv/bin/python -m app.device_manager &
fi

# Common patterns; fall through to keep-alive if none match
if [[ -f app/panel_server.py ]]; then
  exec .venv/bin/python -m app.panel_server
elif [[ -f app/panel.py ]]; then
  exec .venv/bin/python -m app.panel
elif [[ -d app ]] && .venv/bin/python -c "import app" 2>/dev/null; then
  # Last resort: try module-style start documented by upstream later
  echo "[spoofoogle] No known panel entrypoint found."
  echo "[spoofoogle] Upstream is designed for systemd on a full Linux host."
  echo "[spoofoogle] Container stays running so you can inspect with 'ha addons logs spoofoogle'."
  exec sleep infinity
else
  echo "[spoofoogle] Source tree incomplete."
  exec sleep infinity
fi
