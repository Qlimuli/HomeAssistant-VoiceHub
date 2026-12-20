#!/usr/bin/env bash
set -uo pipefail

echo "[spoofoogle] 0.9.12 startet ($(python3 --version 2>&1))"
cd /opt/spoofoogle || { echo "[spoofoogle] FATAL: /opt/spoofoogle fehlt"; sleep infinity; }

mkdir -p /data/spoofoogle /opt/spoofoogle/runtime
export HOME=/data/spoofoogle
export PYTHONDONTWRITEBYTECODE=1

# Always use the virtual environment created in the image. Set this before
# the first Python check; an unset PYTHON previously caused startup failures.
PYTHON=/opt/spoofoogle/.venv/bin/python
if [[ ! -x "${PYTHON}" ]]; then
  echo "[spoofoogle] FEHLER: Python-Umgebung fehlt: ${PYTHON}"
  echo "[spoofoogle] FEHLER: Add-on-Image neu bauen; ein einfacher Neustart reicht nicht."
  exit 1
fi
export PYTHON

SPEECH_LANG=de
WHISPER_MODEL=base
PANEL_PASSWORD=""
if [[ -f /data/options.json ]]; then
  SPEECH_LANG=$(python3 -c "import json;print(json.load(open('/data/options.json')).get('speech_language') or 'de')" 2>/dev/null || echo de)
  WHISPER_MODEL=$(python3 -c "import json;print(json.load(open('/data/options.json')).get('whisper_model') or 'base')" 2>/dev/null || echo base)
  PANEL_PASSWORD=$(python3 -c "import json;print(json.load(open('/data/options.json')).get('panel_password') or '')" 2>/dev/null || echo "")
fi

# A private panel-auth record is retained for legacy internal routes. The main
# interface is authenticated by Home Assistant Ingress; no LAN password is logged.
PASSWORD_FILE=/data/spoofoogle/panel_password
PASSWORD_GENERATED=0
if [[ ${#PANEL_PASSWORD} -lt 12 || "${PANEL_PASSWORD}" == "spoofoogle-local" ]]; then
  if [[ -s "${PASSWORD_FILE}" ]]; then
    PANEL_PASSWORD=$(cat "${PASSWORD_FILE}")
  else
    PANEL_PASSWORD=$(python3 -c "import secrets;print(secrets.token_urlsafe(18))")
    ( umask 077; printf '%s' "${PANEL_PASSWORD}" > "${PASSWORD_FILE}" )
  fi
  PASSWORD_GENERATED=1
fi
export SPOOFOOGLE_PANEL_PASSWORD="${PANEL_PASSWORD}"

if ! "${PYTHON}" -c "import sys; assert sys.version_info >= (3, 12); import cryptography, zeroconf" >/dev/null 2>&1; then
  echo "[spoofoogle] FEHLER: Python-Umgebung ist beschädigt oder zu alt."
  exit 1
fi

echo "[spoofoogle] Bereite internen Panel-Zugriff vor"
${PYTHON} - <<'PY'
import os, sys
from pathlib import Path
sys.path.insert(0, "/opt/spoofoogle/app")
from panel_server import password_record
from panel_data import atomic_json
p = Path("/opt/spoofoogle/runtime/panel_auth.json")
p.parent.mkdir(parents=True, exist_ok=True)
atomic_json(p, password_record(os.environ["SPOOFOOGLE_PANEL_PASSWORD"]))
p.chmod(0o600)
print("Panel-Anmeldung bereit:", p, "Bytes", p.stat().st_size)
PY

# HA add-on: relax panel_access so the dashboard is reachable on the LAN
# before network onboarding and with Host headers like HA IP / *.local.
echo "[spoofoogle] Aktiviere Home-Assistant-Panelzugriff"
${PYTHON} - <<'PY'
from pathlib import Path
path = Path("/opt/spoofoogle/app/network_environment.py")
text = path.read_text(encoding="utf-8")
marker = "# HA_ADDON_PANEL_ACCESS_PATCH"
if marker in text:
    print("Zugriffsregel für die Oberfläche bereits angepasst")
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
        print("Zugriffsregel ergänzt; automatischer Austausch war nicht möglich")
    else:
        print("Zugriffsregel für die Oberfläche angepasst")
    path.write_text(new_text, encoding="utf-8")
PY

# The Codex CLI is not part of this add-on. Upstream only catches ValueError in
# /api/codex/models, so the missing CLI (RuntimeError) killed the request thread
# with a traceback on every poll. Turn it into a regular 400 JSON error instead.
echo "[spoofoogle] Prüfe Codex-Modellkatalog"
${PYTHON} - <<'PY'
from pathlib import Path
path = Path("/opt/spoofoogle/app/codex_model_catalog.py")
marker = "HA_ADDON_CODEX_PATCH"
try:
    text = path.read_text(encoding="utf-8")
except OSError as error:
    print("Codex-Anpassung übersprungen:", error)
else:
    old = "        from codex_backend import executable\n"
    new = (
        "        from codex_backend import executable as _codex_executable  # " + marker + "\n"
        "        def executable():\n"
        "            try:return _codex_executable()\n"
        "            except (RuntimeError,OSError):raise ValueError('Codex CLI ist in diesem Add-on nicht installiert.') from None\n"
    )
    if marker in text:
        print("Codex-Anpassung bereits vorhanden")
    elif old in text:
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        print("Codex-Anpassung angewendet")
    else:
        print("Codex-Anpassung übersprungen (Quellcode wurde geändert)")
PY

# Keep downloaded speech models across restarts and add-on updates.
mkdir -p /data/spoofoogle/models
if [[ ! -L /opt/spoofoogle/models ]]; then
  if [[ -d /opt/spoofoogle/models ]]; then
    cp -a /opt/spoofoogle/models/. /data/spoofoogle/models/ 2>/dev/null || true
    rm -rf /opt/spoofoogle/models
  fi
  ln -s /data/spoofoogle/models /opt/spoofoogle/models
fi

# Hugging Face's Xet CDN (cas-server.xethub.hf.co) often fails behind home
# routers / DNS filters. Fall back to plain HTTPS downloads and use sane timeouts.
export HF_HUB_DISABLE_XET=1
export HF_HUB_DOWNLOAD_TIMEOUT=60
export HF_HUB_ETAG_TIMEOUT=30
export HF_HUB_DISABLE_PROGRESS_BARS=1
export HF_HUB_DISABLE_TELEMETRY=1

# Configure, then fetch speech models (with retries) in the background.
# It must not delay the GUI.
(
  ${PYTHON} linux/configure_install.py \
    --speech-language "${SPEECH_LANG}" \
    --whisper-model "${WHISPER_MODEL}" \
    --yes || true

  PIPER_VOICE=$(${PYTHON} -I -c "import json;print(json.load(open('/opt/spoofoogle/app/speech_preferences.json')).get('piper_voice',''))" 2>/dev/null || true)
  for attempt in 1 2 3 4 5 6; do
    ok=1
    echo "[Sprachmodelle] Versuch ${attempt}: Spracherkennung '${WHISPER_MODEL}'"
    ${PYTHON} app/speech_models.py --whisper "${WHISPER_MODEL}" || ok=0
    if [[ -n "${PIPER_VOICE}" ]]; then
      echo "[Sprachmodelle] Versuch ${attempt}: Piper-Stimme '${PIPER_VOICE}'"
      ${PYTHON} app/speech_models.py --piper "${PIPER_VOICE}" || ok=0
    fi
    if [[ ${ok} -eq 1 ]]; then
      echo "[Sprachmodelle] Sprachmodelle bereit"
      break
    fi
    if [[ ${attempt} -eq 6 ]]; then
      echo "[models] Herunterladen fehlgeschlagen; installiere die Sprachmodelle später über die Oberfläche"
      break
    fi
    echo "[models] Herunterladen fehlgeschlagen, neuer Versuch in $((attempt * 20))s"
    sleep $((attempt * 20))
  done
) 2>&1 | sed -u \
  -e 's/^/[Einrichtung] /' \
  -e 's/\[models\]/[Sprachmodelle]/g' \
  -e 's/whisper/Spracherkennung/g' \
  -e 's/piper voice/Piper-Sprachstimme/g' \
  -e 's/speech_language/Sprache/g' \
  -e 's/whisper_model/Spracherkennungsmodell/g' \
  -e 's/piper_voice/Sprachausgabestimme/g' \
  -e 's/configured/eingerichtet/g' \
  -e 's/downloaded/heruntergeladen/g' \
  -e 's/"status"/"Status"/g' \
  -e 's/"ready"/"bereit"/g' \
  -e 's/"model"/"Modell"/g' \
  -e 's/"voice_id"/"Stimmenkennung"/g' &

# Diagnostics: browse Google Cast (mDNS) from inside the container and log what
# is found, so "no speakers found" can be traced to the network vs. the panel.
(
  sleep 5
  ${PYTHON} -I - <<'PY'
import socket, time
try:
    from zeroconf import ServiceBrowser, Zeroconf
except Exception as error:
    print("mdns probe: Zeroconf-Bibliothek nicht verfügbar:", error); raise SystemExit
found = {}
class Listener:
    def add_service(self, zc, type_, name):
        info = zc.get_service_info(type_, name, 3000)
        if info:
            props = {k.decode(): (v.decode(errors="replace") if v else "") for k, v in info.properties.items()}
            found[name] = (info.parsed_addresses(), props.get("fn", ""), props.get("md", ""), props.get("ve", ""))
    def update_service(self, *a): pass
    def remove_service(self, *a): pass
try:
    zc = Zeroconf()
    ServiceBrowser(zc, "_googlecast._tcp.local.", Listener())
    time.sleep(12)
    zc.close()
except Exception as error:
    print("mDNS-Prüfung: Fehler:", repr(error)); raise SystemExit
print("mDNS-Prüfung: Host", socket.gethostname(), "- _googlecast._tcp-Geräte gefunden:", len(found))
for name, (addrs, fn, md, ve) in sorted(found.items()):
    print("mDNS-Gerät: ", fn or name, md, addrs, "ve=" + ve)
PY
) 2>&1 | sed -u 's/^/[mDNS-Prüfung] /' &

cd /opt/spoofoogle/app
# The upstream device worker requires a validated TLS bundle. Previously the
# manager started unconditionally and each speaker worker crashed with
# FileNotFoundError when assets/certs/leaf_chain_new3.pem was absent.
echo "[spoofoogle] Prüfe TLS-Zertifikate und Python-Abhängigkeiten für den Lautsprechertransport"
TLS_READY=0
TLS_ERROR="tls_check_failed"
if timeout 120 "${PYTHON}" - <<'PY'
import os
from pathlib import Path
from setup_tls import ensure
root = Path("/opt/spoofoogle/app")
try:
    result = ensure(root, automatic=False)
    if not result.get("ready"):
        raise SystemExit("tls_check_failed")
    print("TLS-Prüfung erfolgreich:", result.get("host_count", 0), "Dienste")
except Exception as error:
    code = getattr(error, "code", None) or type(error).__name__
    labels = {"tls_bundle_required": "Zertifikatsbundle fehlt", "invalid_tls_material": "Zertifikatsdaten sind ungültig", "tls_expired_or_not_yet_valid": "Zertifikat ist abgelaufen oder noch nicht gültig", "s3_certificate_name_mismatch": "Zertifikat passt nicht zum Google-Dienstnamen"}\n    print("TLS-Prüfung fehlgeschlagen:", labels.get(code, code))
    raise SystemExit(2)
PY
then
  TLS_READY=1
  echo "[spoofoogle] TLS-Prüfung erfolgreich; Geräteverwaltung wird gestartet"
  "${PYTHON}" -u -B device_manager.py 2>&1 | sed -u 's/^/[Geräteverwaltung] /' &
else
  echo "[spoofoogle] FEHLER: Lautsprecherverwaltung deaktiviert – TLS-Zertifikatsbundle fehlt oder ist ungültig."
  echo "[spoofoogle] HINWEIS: Die TLS-Zertifikate fehlen. Es gibt derzeit keinen sicheren Weg, die von der Google-Firmware erwartete Zertifikatskette neu auszustellen. Die alte, kompromittierte Zertifikatskette wird nicht erzeugt."
  echo "[spoofoogle] SICHERHEIT: Der unsichere Legacy-Bootstrap mit kompromittiertem CA-Schlüssel ist vollständig gesperrt."
fi
"${PYTHON}" - <<PY
import json,time
from pathlib import Path
Path("/opt/spoofoogle/runtime").mkdir(parents=True,exist_ok=True)
Path("/opt/spoofoogle/runtime/speaker_manager_status.json").write_text(json.dumps({
 "tls_ready": bool(int("${TLS_READY}")),
 "checked_at": time.time(),
 "reason": "ready" if "${TLS_READY}" == "1" else "tls_bundle_required"
},ensure_ascii=False)+"\\n",encoding="utf-8")
PY

# Host-network add-ons must use the dynamic port allocated for Ingress.
# The port is provided by the Supervisor's own add-on info endpoint.
echo "[spoofoogle] Ermittle den von Supervisor zugewiesenen Ingress-Port"
INGRESS_PORT=$(${PYTHON} - <<'PY'
import json
import os
import sys
import urllib.request

token = os.environ.get("SUPERVISOR_TOKEN", "").strip()
if not token:
    print("SUPERVISOR_TOKEN fehlt", file=sys.stderr)
    raise SystemExit(2)
request = urllib.request.Request(
    "http://supervisor/addons/self/info",
    headers={"Authorization": "Bearer " + token},
)
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    with opener.open(request, timeout=8) as response:
        payload = json.loads(response.read(1_000_000).decode("utf-8"))
    data = payload.get("data", payload)
    port = data.get("ingress_port")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Supervisor hat keinen gültigen Ingress-Port geliefert")
    print(port)
except Exception as error:
    print("Ingress-Port konnte nicht ermittelt werden:", type(error).__name__, file=sys.stderr)
    raise SystemExit(2)
PY
)
if [[ ! "${INGRESS_PORT}" =~ ^[0-9]{1,5}$ ]] || (( INGRESS_PORT < 1 || INGRESS_PORT > 65535 )); then
  echo "[spoofoogle] FEHLER: Supervisor hat keinen gültigen Ingress-Port geliefert; es wird kein Ersatz-Port im LAN geöffnet"
  exit 1
fi

echo "[spoofoogle] Voice-Hub-Ingress lauscht auf 0.0.0.0:${INGRESS_PORT}"
exec ${PYTHON} -u -B panel_server.py --host 0.0.0.0 --port "${INGRESS_PORT}"
