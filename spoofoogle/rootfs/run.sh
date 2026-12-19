#!/usr/bin/env bash
set -euo pipefail

echo "[spoofoogle] entrypoint starting (Python $(python3 --version 2>&1))"

cd /opt/spoofoogle

mkdir -p /data/spoofoogle
export HOME=/data/spoofoogle
export SPOOFOOGLE_DATA=/data/spoofoogle
export PYTHONDONTWRITEBYTECODE=1

# Read add-on options if present
OPTIONS_FILE="/data/options.json"
SPEECH_LANG=en
WHISPER_MODEL=base
PANEL_PASSWORD=""
if [[ -f "${OPTIONS_FILE}" ]]; then
  SPEECH_LANG=$(python3 -c "import json; print(json.load(open('${OPTIONS_FILE}')).get('speech_language') or 'en')" 2>/dev/null || echo en)
  WHISPER_MODEL=$(python3 -c "import json; print(json.load(open('${OPTIONS_FILE}')).get('whisper_model') or 'base')" 2>/dev/null || echo base)
  PANEL_PASSWORD=$(python3 -c "import json; print(json.load(open('${OPTIONS_FILE}')).get('panel_password') or '')" 2>/dev/null || true)
fi

if [[ -n "${PANEL_PASSWORD}" ]]; then
  export SPOOFOOGLE_PANEL_PASSWORD="${PANEL_PASSWORD}"
fi

echo "[spoofoogle] speech_language=${SPEECH_LANG} whisper_model=${WHISPER_MODEL}"

if [[ ! -x .venv/bin/python ]]; then
  echo "[spoofoogle] FATAL: .venv missing"
  sleep infinity
fi

# Best-effort first-run config (non-interactive)
if [[ -f linux/configure_install.py ]]; then
  .venv/bin/python linux/configure_install.py \
    --speech-language "${SPEECH_LANG}" \
    --whisper-model "${WHISPER_MODEL}" \
    --yes 2>&1 || echo "[spoofoogle] configure_install exited non-zero (may be ok)"
fi

# Ensure models exist (can take time / disk)
if [[ -f app/speech_models.py ]]; then
  echo "[spoofoogle] ensuring Whisper model '${WHISPER_MODEL}' ..."
  .venv/bin/python app/speech_models.py --root app --whisper "${WHISPER_MODEL}" 2>&1 || echo "[spoofoogle] model download skipped/failed"
fi

# Upstream services (from install_generic.py):
#   panel:  python -u -B app/panel_server.py --port 8088   (cwd = app)
#   manager: python -u -B app/device_manager.py             (cwd = app)

cd /opt/spoofoogle/app

echo "[spoofoogle] starting device_manager ..."
../.venv/bin/python -u -B device_manager.py &
MANAGER_PID=$!

echo "[spoofoogle] starting panel_server on :8088 ..."
exec ../.venv/bin/python -u -B panel_server.py --port 8088
