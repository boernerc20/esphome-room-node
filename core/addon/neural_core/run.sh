#!/usr/bin/with-contenv bashio
# Add-on options -> the bridge's environment. Everything persistent lives in /data.
set -e

if bashio::config.has_value 'claude_oauth_token'; then
    export CLAUDE_CODE_OAUTH_TOKEN="$(bashio::config 'claude_oauth_token')"
elif bashio::config.has_value 'anthropic_api_key'; then
    export ANTHROPIC_API_KEY="$(bashio::config 'anthropic_api_key')"
else
    bashio::exit.nok "Set claude_oauth_token (from 'claude setup-token') or anthropic_api_key."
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
if bashio::config.has_value 'ha_mcp_token'; then
    export MCP_URL="http://homeassistant:8123/api/mcp"
    export MCP_TOKEN="$(bashio::config 'ha_mcp_token')"
fi

export DATA_DIR=/data
# Claude Code's own state (sessions to --resume) survives restarts and updates.
export CLAUDE_CONFIG_DIR=/data/claude
# Skips the CLI's telemetry/update checks: ~270 ms less startup per request.
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 DISABLE_AUTOUPDATER=1
mkdir -p /data/claude

exec python3 -u /neural_bridge.py
