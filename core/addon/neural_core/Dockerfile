FROM ghcr.io/home-assistant/base:latest

# Pinned: the add-on version moves when this does. Same as jarvis-node (2026-12-21).
ARG CLAUDE_VERSION=2.1.353

# The Claude Code installer and CLI need bash, curl, libgcc and libstdc++ on Alpine.
RUN apk add --no-cache bash curl libgcc libstdc++ ripgrep python3 tzdata \
    && curl -fsSL https://claude.ai/install.sh | bash -s "${CLAUDE_VERSION}" \
    && cp -L /root/.local/bin/claude /usr/local/bin/claude \
    && rm -rf /root/.local /root/.cache \
    && claude --version

COPY neural_bridge.py run.sh /
RUN chmod a+x /run.sh

LABEL \
    io.hass.version="0.2.0" \
    io.hass.type="app" \
    io.hass.arch="aarch64|amd64"

CMD [ "/run.sh" ]
