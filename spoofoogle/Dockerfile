ARG BUILD_FROM=ghcr.io/home-assistant/amd64-base-debian:bookworm
FROM $BUILD_FROM

# Spoofoogle needs a relatively recent Python and a number of system libraries.
# We deliberately use a Debian-based HA image so apt packages are available.

ENV LANG=C.UTF-8 \
    S6_SERVICES_GRACETIME=30000 \
    S6_CMD_WAIT_FOR_SERVICES_MAXTIME=0

# System dependencies (mirrors what install.sh installs via apt)
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      python3 \
      python3-venv \
      python3-dev \
      python3-pip \
      build-essential \
      git \
      curl \
      ca-certificates \
      iproute2 \
      nftables \
      libsndfile1 \
      ffmpeg \
      libpcap0.8 \
      polkitd \
      sudo \
 && rm -rf /var/lib/apt/lists/*

# Upstream source will be cloned at build time (or can be overridden).
# Default to a known good tag; change via build-arg or the add-on option.
ARG UPSTREAM_REPO=https://github.com/bskrobek/spoofoogle.git
ARG UPSTREAM_REF=v0.8.0-alpha.6

WORKDIR /opt/spoofoogle

RUN git clone --depth 1 --branch "${UPSTREAM_REF}" "${UPSTREAM_REPO}" . \
 || (git clone --depth 1 "${UPSTREAM_REPO}" . && git checkout "${UPSTREAM_REF}")

# Create venv and install Python requirements from upstream
RUN python3 -m venv /opt/spoofoogle/.venv \
 && /opt/spoofoogle/.venv/bin/pip install --upgrade pip \
 && /opt/spoofoogle/.venv/bin/pip install -r linux/requirements.txt \
 && /opt/spoofoogle/.venv/bin/pip check

# Copy our entrypoint
COPY run.sh /
RUN chmod a+x /run.sh

# Data directory for persistent config, models, credentials
RUN mkdir -p /data/spoofoogle \
 && ln -sf /data/spoofoogle /opt/spoofoogle/runtime || true

LABEL \
  io.hass.name="Spoofoogle" \
  io.hass.description="Local voice assistant for Google Home Mini / Nest Mini (upstream: bskrobek/spoofoogle)" \
  io.hass.type="addon" \
  io.hass.version="0.8.0-alpha.6" \
  maintainer="Qlimuli" \
  org.opencontainers.image.source="https://github.com/Qlimuli/spoofoogle-ha-addon" \
  org.opencontainers.image.upstream="https://github.com/bskrobek/spoofoogle"

CMD [ "/run.sh" ]
