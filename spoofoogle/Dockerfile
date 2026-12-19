ARG BUILD_FROM
FROM ${BUILD_FROM}

# Use the architecture-specific base image supplied by the Supervisor / builder.
# build.yaml maps amd64/aarch64 to the official Debian bookworm bases.

ENV LANG=C.UTF-8

# Minimal system packages needed to clone + run the upstream Python app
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
      libpcap0.8 \
      iproute2 \
 && rm -rf /var/lib/apt/lists/*

ARG UPSTREAM_REPO=https://github.com/bskrobek/spoofoogle.git
ARG UPSTREAM_REF=v0.8.0-alpha.6

WORKDIR /opt/spoofoogle

# Shallow clone of a known upstream tag
RUN git clone --depth 1 --branch "${UPSTREAM_REF}" "${UPSTREAM_REPO}" .

# Python venv + requirements from upstream
RUN python3 -m venv /opt/spoofoogle/.venv \
 && /opt/spoofoogle/.venv/bin/pip install --no-cache-dir --upgrade pip \
 && /opt/spoofoogle/.venv/bin/pip install --no-cache-dir -r linux/requirements.txt

COPY rootfs /
RUN chmod a+x /run.sh

LABEL \
  io.hass.name="Spoofoogle" \
  io.hass.description="Spoofoogle voice assistant (upstream bskrobek/spoofoogle)" \
  io.hass.type="addon" \
  io.hass.version="0.8.0-alpha.6.1" \
  maintainer="Qlimuli" \
  org.opencontainers.image.source="https://github.com/Qlimuli/spoofoogle-ha-addon"

CMD [ "/run.sh" ]
