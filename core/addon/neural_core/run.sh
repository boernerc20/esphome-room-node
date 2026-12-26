#!/usr/bin/with-contenv bashio
# Add-on options -> the bridge's environment. Everything persistent lives in /data.
set -e

# HA hands an add-on's options, passwords included, in plain text to anything that can read its
# details. So a secret pasted there moves to /data/secrets and the option is cleared.
SECRETS=/data/secrets
mkdir -p "${SECRETS}"
chmod 700 "${SECRETS}"

take_secret() {
    local key=${1}
    bashio::config.has_value "${key}" || return 1
    (umask 077; bashio::config "${key}" > "${SECRETS}/${key}.new")
    [ -s "${SECRETS}/${key}.new" ] || bashio::exit.nok "Could not save ${key}; it is still in the options."
    mv "${SECRETS}/${key}.new" "${SECRETS}/${key}"
    if bashio::app.option "${key}"; then
        bashio::log.info "${key}: saved to private storage, cleared from the options."
    else
        bashio::log.warning "${key}: saved, but clearing the option failed. Clear it by hand."
    fi
}

# The newest credential wins: pasting one kind drops the other. If both are pasted at once, the
# API key wins (it is taken last).
if take_secret 'claude_oauth_token'; then rm -f "${SECRETS}/anthropic_api_key"; fi
if take_secret 'anthropic_api_key'; then rm -f "${SECRETS}/claude_oauth_token"; fi
take_secret 'ha_mcp_token' || true

if [ -s "${SECRETS}/anthropic_api_key" ]; then
    export ANTHROPIC_API_KEY="$(cat "${SECRETS}/anthropic_api_key")"
    bashio::log.info "Claude auth: API key, billed per request."
elif [ -s "${SECRETS}/claude_oauth_token" ]; then
    export CLAUDE_CODE_OAUTH_TOKEN="$(cat "${SECRETS}/claude_oauth_token")"
    bashio::log.info "Claude auth: subscription token (advanced)."
else
    bashio::exit.nok "Set anthropic_api_key (see the Documentation tab)."
fi

export MODEL="$(bashio::config 'model')"
export SESSION_IDLE_H="$(bashio::config 'session_idle_hours')"
export ACK_DEADLINE_S="$(bashio::config 'ack_deadline_s')"
if bashio::config.has_value 'default_satellite'; then
    export SATELLITE="$(bashio::config 'default_satellite')"
else
    export SATELLITE=""
fi
# Only if HA's MCP server refuses the Supervisor token: go straight to Core instead.
if [ -s "${SECRETS}/ha_mcp_token" ]; then
    export MCP_URL="http://homeassistant:8123/api/mcp"
    export MCP_TOKEN="$(cat "${SECRETS}/ha_mcp_token")"
fi

export DATA_DIR=/data
# Claude Code's own state (sessions to --resume) survives restarts and updates.
export CLAUDE_CONFIG_DIR=/data/claude
# Skips the CLI's telemetry/update checks: ~270 ms less startup per request.
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 DISABLE_AUTOUPDATER=1
mkdir -p /data/claude

exec python3 -u /neural_bridge.py
