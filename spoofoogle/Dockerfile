# Debian trixie on GHCR: glibc + Python 3.13 + apt.
# Do not use ARG BUILD_FROM. Supervisor injects the Alpine base otherwise.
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
      procps \
 && rm -rf /var/lib/apt/lists/* \
 && python3 -c 'import sys; assert sys.version_info >= (3, 12), sys.version'

ARG UPSTREAM_REPO=https://github.com/bskrobek/spoofoogle.git
ARG UPSTREAM_REF=v0.8.0-alpha.6

WORKDIR /opt/spoofoogle

RUN git clone --depth 1 --branch "${UPSTREAM_REF}" "${UPSTREAM_REPO}" .

RUN python3 -m venv /opt/spoofoogle/.venv \
 && /opt/spoofoogle/.venv/bin/pip install --no-cache-dir --upgrade pip \
 && /opt/spoofoogle/.venv/bin/pip install --no-cache-dir -r linux/requirements.txt

COPY rootfs /
RUN chmod a+x /run.sh

LABEL \
  io.hass.name="Spoofoogle" \
  io.hass.description="Spoofoogle voice assistant (upstream bskrobek/spoofoogle)" \
  io.hass.type="addon" \
  io.hass.version="0.8.3" \
  maintainer="Qlimuli" \
  org.opencontainers.image.source="https://github.com/Qlimuli/spoofoogle-ha-addon"

CMD [ "/run.sh" ]
