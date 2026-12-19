#!/usr/bin/env bash
set -uo pipefail

echo "[spoofoogle] 0.8.7 starting ($(python3 --version 2>&1))"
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

# HA add-on: relax panel_access so the dashboard is reachable on the LAN
# before network onboarding and with Host headers like HA IP / *.local.
echo "[spoofoogle] applying HA panel access patch"
.venv/bin/python - <<'PY'
from pathlib import Path
path = Path("/opt/spoofoogle/app/network_environment.py")
text = path.read_text(encoding="utf-8")
marker = "# HA_ADDON_PANEL_ACCESS_PATCH"
if marker in text:
    print("panel access patch already present")
else:
    patch = '''

''' + marker + '''
def panel_access(peer, host, root):
    """HA add-on: allow private LAN clients; still block public internet."""
    import ipaddress, socket
    try:
        ip = ipaddress.ip_address(peer)
    except ValueError:
        return False
    private = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    if not (ip.is_loopback or ip.is_link_local or any(ip in net for net in private)):
        return False
    if not host:
        return False
    host = host.split("%", 1)[0].lower().rstrip(".")
    names = {"localhost", "127.0.0.1", "::1", socket.gethostname().lower(), socket.gethostname().lower() + ".local"}
    names |= {"homeassistant", "homeassistant.local", "hassio", "hassio.local"}
    try:
        c = load(root)
        names |= {str(c.get("local_ip", "")).lower(), *(str(h).lower() for h in c.get("panel_hosts", []))}
    except Exception:
        c = None
    if host in names:
        return True
    try:
        hip = ipaddress.ip_address(host)
        if hip.is_loopback or hip.is_link_local or any(hip in net for net in private):
            return True
    except ValueError:
        if host.endswith(".local") or host.endswith(".lan") or host.endswith(".home"):
            return True
    return False
'''
    # Replace the upstream panel_access definition with the HA-friendly one.
    import re
    new_text, n = re.subn(
        r"\ndef panel_access\(peer,host,root\):\n.*?(?=\n\ndef )",
        patch + "\n",
        text,
        count=1,
        flags=re.S,
    )
    if n != 1:
        # Fallback: append override at end of module
        new_text = text.rstrip() + "\n" + patch + "\n"
        print("panel access patch appended (regex replace missed)")
    else:
        print("panel access patch applied")
    path.write_text(new_text, encoding="utf-8")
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
