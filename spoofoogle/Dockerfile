FROM ghcr.io/home-assistant/base-debian:trixie

ENV LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates \
      curl \
      git \
      python3 \
      python3-venv \
      python3-dev \
      python3-pip \
      build-essential \
      libsndfile1 \
      ffmpeg \
      libpcap0.8t64 \
      iproute2 \
      nftables \
      iptables \
      procps \
 && rm -rf /var/lib/apt/lists/* \
 && python3 -c 'import sys; assert sys.version_info >= (3, 12), sys.version'

ARG UPSTREAM_REPO=https://github.com/bskrobek/spoofoogle.git
ARG UPSTREAM_REF=v0.8.0-alpha.6

WORKDIR /opt/spoofoogle

RUN git clone --depth 1 --branch "${UPSTREAM_REF}" "${UPSTREAM_REPO}" . \
 && test -f app/setup_tls.py \
 && test -f app/automatic_tls.py \
 && test -f app/device_manager.py \
 && test -f app/device_test_worker.py


RUN python3 -m venv /opt/spoofoogle/.venv \
 && /opt/spoofoogle/.venv/bin/pip install --no-cache-dir --upgrade pip \
 && /opt/spoofoogle/.venv/bin/pip install --no-cache-dir -r linux/requirements.txt 'websocket-client>=1.8,<2'

COPY rootfs /
RUN chmod a+x /run.sh

LABEL \
  io.hass.version="0.9.10" \
  io.hass.type="addon" \
  io.hass.name="Home Assistant Voice Hub" \
  maintainer="Qlimuli" \
  org.opencontainers.image.source="https://github.com/Qlimuli/HomeAssistant-VoiceHub"

ENTRYPOINT []
CMD ["/run.sh"]
