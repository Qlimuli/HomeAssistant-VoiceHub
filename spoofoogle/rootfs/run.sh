#!/usr/bin/env bash
set -uo pipefail

echo "[spoofoogle] entrypoint starting ($(python3 --version 2>&1))"
cd /opt/spoofoogle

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
  echo "[spoofoogle] panel_password shorter than 12 chars, using default"
  PANEL_PASSWORD="spoofoogle-local"
fi
export SPOOFOOGLE_PANEL_PASSWORD="${PANEL_PASSWORD}"

if [[ ! -x .venv/bin/python ]]; then
  echo "[spoofoogle] FATAL: .venv missing"
  sleep infinity
fi

echo "[spoofoogle] configure (language=${SPEECH_LANG} whisper=${WHISPER_MODEL})"
.venv/bin/python linux/configure_install.py \
  --speech-language "${SPEECH_LANG}" \
  --whisper-model "${WHISPER_MODEL}" \
  --yes || echo "[spoofoogle] configure_install returned non-zero"

# Panel refuses to start without this file. Write it even if configure failed.
if [[ ! -f /opt/spoofoogle/runtime/panel_auth.json ]]; then
  echo "[spoofoogle] writing panel_auth.json"
  .venv/bin/python - <<'PY'
import os
from pathlib import Path
import sys
sys.path.insert(0, "/opt/spoofoogle/app")
from panel_server import password_record
from panel_data import atomic_json
p = Path("/opt/spoofoogle/runtime/panel_auth.json")
p.parent.mkdir(parents=True, exist_ok=True)
atomic_json(p, password_record(os.environ["SPOOFOOGLE_PANEL_PASSWORD"]))
p.chmod(0o600)
print("panel_auth written")
PY
fi

# Do not block the GUI on model download.
if [[ -f app/speech_models.py ]]; then
  echo "[spoofoogle] whisper download in background"
  .venv/bin/python app/speech_models.py --root app --whisper "${WHISPER_MODEL}" >/tmp/whisper.log 2>&1 &
fi

cd /opt/spoofoogle/app
echo "[spoofoogle] starting device_manager"
../.venv/bin/python -u -B device_manager.py >/tmp/device_manager.log 2>&1 &

echo "[spoofoogle] panel listening on 0.0.0.0:8088"
echo "[spoofoogle] open http://<HA-IP>:8088  (not the ingress button if that returns 403)"
if [[ "${PANEL_PASSWORD}" == "spoofoogle-local" ]]; then
  echo "[spoofoogle] dashboard password: spoofoogle-local  (change the panel_password option)"
fi
exec ../.venv/bin/python -u -B panel_server.py --host 0.0.0.0 --port 8088
