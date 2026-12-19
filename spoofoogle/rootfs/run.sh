#!/usr/bin/env bash
set -uo pipefail

echo "[spoofoogle] 0.8.6 starting ($(python3 --version 2>&1))"
cd /opt/spoofoogle || { echo "[spoofoogle] FATAL: /opt/spoofoogle missing"; sleep infinity; }

mkdir -p /data/spoofoogle /opt/spoofoogle/runtime
export HOME=/data/spoofoogle
export PYTHONDONTWRITEBYTECODE=1

SPEECH_LANG=de
WHISPER_MODEL=base
PANEL_PASSWORD="spoofoogle-local"
if [[ -f /data/options.json ]]; then
  SPEECH_LANG=$(python3 -c "import json;print(json.load(open('/data/options.json')).get('speech_language') or 'de')" 2>/dev/null || echo de)
  WHISPER_MODEL=$(python3 -c "import json;print(json.load(open('/data/options.json')).get('whisper_model') or 'base')" 2>/dev/null || echo base)
  PANEL_PASSWORD=$(python3 -c "import json;print(json.load(open('/data/options.json')).get('panel_password') or 'spoofoogle-local')" 2>/dev/null || echo spoofoogle-local)
fi
if [[ ${#PANEL_PASSWORD} -lt 12 ]]; then
  echo "[spoofoogle] panel_password too short, using spoofoogle-local"
  PANEL_PASSWORD="spoofoogle-local"
fi
export SPOOFOOGLE_PANEL_PASSWORD="${PANEL_PASSWORD}"

if [[ ! -x .venv/bin/python ]]; then
  echo "[spoofoogle] FATAL: .venv missing"
  sleep infinity
fi

echo "[spoofoogle] writing dashboard password"
.venv/bin/python - <<'PY'
import os, sys
from pathlib import Path
sys.path.insert(0, "/opt/spoofoogle/app")
from panel_server import password_record
from panel_data import atomic_json
p = Path("/opt/spoofoogle/runtime/panel_auth.json")
p.parent.mkdir(parents=True, exist_ok=True)
atomic_json(p, password_record(os.environ["SPOOFOOGLE_PANEL_PASSWORD"]))
p.chmod(0o600)
print("panel_auth ok", p, "bytes", p.stat().st_size)
PY

# Configure in the background. It must not delay the GUI.
(
  .venv/bin/python linux/configure_install.py \
    --speech-language "${SPEECH_LANG}" \
    --whisper-model "${WHISPER_MODEL}" \
    --yes || true
) >/tmp/configure.log 2>&1 &

cd /opt/spoofoogle/app
echo "[spoofoogle] device_manager in background"
../.venv/bin/python -u -B device_manager.py >/tmp/device_manager.log 2>&1 &

echo "[spoofoogle] panel listening on 0.0.0.0:8088"
echo "[spoofoogle] browse http://<home-assistant-ip>:8088"
if [[ "${PANEL_PASSWORD}" == "spoofoogle-local" ]]; then
  echo "[spoofoogle] password: spoofoogle-local"
fi
exec ../.venv/bin/python -u -B panel_server.py --host 0.0.0.0 --port 8088
