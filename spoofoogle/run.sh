#!/usr/bin/with-contenv bashio
# ============================================================================
# Spoofoogle Home Assistant Add-on entrypoint
# Tries to start the upstream application in a container-friendly way.
# Because the original design relies on systemd units, this is best-effort.
# ============================================================================

set -euo pipefail

UPSTREAM_REF=$(bashio::config 'upstream_ref')
SPEECH_LANG=$(bashio::config 'speech_language')
WHISPER_MODEL=$(bashio::config 'whisper_model')
PANEL_PASSWORD=$(bashio::config 'panel_password')
LOG_LEVEL=$(bashio::config 'log_level')

bashio::log.info "Spoofoogle HA add-on starting (upstream ref: ${UPSTREAM_REF})"
bashio::log.info "Speech language: ${SPEECH_LANG}, Whisper model: ${WHISPER_MODEL}"

cd /opt/spoofoogle

# Ensure data directory exists and is writable
mkdir -p /data/spoofoogle
export SPOOFOOGLE_DATA=/data/spoofoogle

# If a panel password was supplied via options, export it for the first-run path
if [[ -n "${PANEL_PASSWORD}" ]]; then
  export SPOOFOOGLE_PANEL_PASSWORD="${PANEL_PASSWORD}"
fi

# The upstream installer expects to be run as a normal user and installs
# systemd units. Inside the add-on we skip system services and try to
# launch the processes ourselves.
#
# This is deliberately conservative: we prepare the environment and then
# start the panel. Full device-manager / interception support may need
# further adaptation of the upstream code for container use.

if [[ ! -d .venv ]]; then
  bashio::log.warning "Virtualenv missing – recreating"
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r linux/requirements.txt
fi

# Optionally re-configure with the chosen language/model (non-interactive)
if [[ -f linux/configure_install.py ]]; then
  bashio::log.info "Running upstream configure_install (best-effort)"
  .venv/bin/python linux/configure_install.py \
    --speech-language "${SPEECH_LANG}" \
    --whisper-model "${WHISPER_MODEL}" \
    --yes || bashio::log.warning "configure_install returned non-zero (may be expected on re-run)"
fi

# Download models if missing (can take time / disk space)
if [[ -f app/speech_models.py ]]; then
  bashio::log.info "Ensuring speech models are present …"
  .venv/bin/python app/speech_models.py --root app --whisper "${WHISPER_MODEL}" || true
fi

bashio::log.info "Starting Spoofoogle panel on port 8088 …"
bashio::log.info "Open the Web UI from the add-on page or http://<HA-IP>:8088"
bashio::log.warning "Device interception / speaker preparation may require additional privileges or a native install."

# Try common entry points of the upstream project.
# Adjust once the exact long-running process is identified from upstream docs.
if [[ -f app/panel.py ]]; then
  exec .venv/bin/python -m app.panel
elif [[ -f linux/run_panel.py ]]; then
  exec .venv/bin/python linux/run_panel.py
else
  # Fallback: keep the container alive and let the user inspect logs / shell
  bashio::log.error "Could not locate a clear panel entrypoint in the upstream tree."
  bashio::log.info "Container will stay running so you can investigate with 'ha addons logs' / SSH."
  exec sleep infinity
fi
