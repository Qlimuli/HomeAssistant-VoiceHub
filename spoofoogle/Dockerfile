ARG BUILD_FROM=python:3.12-slim-bookworm
FROM ${BUILD_FROM}

ENV LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# System libraries required by upstream (audio, capture, network tools)
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates \
      curl \
      git \
      build-essential \
      libsndfile1 \
      ffmpeg \
      libpcap0.8 \
      iproute2 \
      procps \
 && rm -rf /var/lib/apt/lists/*

ARG UPSTREAM_REPO=https://github.com/bskrobek/spoofoogle.git
ARG UPSTREAM_REF=v0.8.0-alpha.6

WORKDIR /opt/spoofoogle

RUN git clone --depth 1 --branch "${UPSTREAM_REF}" "${UPSTREAM_REPO}" .

# venv with Python 3.12 from the base image
RUN python3 -m venv /opt/spoofoogle/.venv \
 && /opt/spoofoogle/.venv/bin/pip install --no-cache-dir --upgrade pip \
 && /opt/spoofoogle/.venv/bin/pip install --no-cache-dir -r linux/requirements.txt

COPY rootfs /
RUN chmod a+x /run.sh

LABEL \
  io.hass.name="Spoofoogle" \
  io.hass.description="Spoofoogle voice assistant (upstream bskrobek/spoofoogle)" \
  io.hass.type="addon" \
  io.hass.version="0.8.0-alpha.6.2" \
  maintainer="Qlimuli" \
  org.opencontainers.image.source="https://github.com/Qlimuli/spoofoogle-ha-addon"

CMD [ "/run.sh" ]
