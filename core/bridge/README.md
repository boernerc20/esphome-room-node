# Neural Core bridge (SQU-16)

Homelab prototype: anything HA's local intents don't match goes to headless Claude Code
(subscription OAuth) on jarvis-node. **Not for a sold node**, because it can't ship a claude.ai login.

```
node ─ wake/STT ─► HA Jarvis pipeline (prefer_local_intents)
                     ├─ local intent matched ─► done
                     └─ else ─► conversation.neural_core (HA Ollama integration)
                                  └─► http://192.168.1.30:8651/api/chat  (this bridge)
                                        └─► claude -p --resume <session> (Opus, WebSearch/WebFetch only)
```

HA thinks the bridge is an Ollama server, so it needs no custom integration. The bridge:

- drops empty transcripts and Whisper silence hallucinations ("you", "thank you", …) so false
  wakes don't reach Claude;
- answers directly if Claude finishes within `ACK_DEADLINE_S` (4 s). Otherwise it says "On it."
  and speaks the answer later with `assist_satellite.announce`;
- keeps one Claude session for the household (`~/neural-core/session.json`), starting a new one
  after 12 h idle;
- keeps an NWS forecast (daily + hourly for the HA home location) refreshed every 10 min and
  attaches it to weather-sounding questions, so Claude answers in one turn with no web fetch;
- strips markdown, links and "Sources:" blocks before TTS;
- writes one line per request to `~/neural-core/runs.jsonl` (answer time, announce time, turns,
  tokens, cost).

## Permissions

`--tools WebSearch,WebFetch --permission-mode dontAsk --setting-sources "" --strict-mcp-config`,
cwd `~/neural-core/work`. No Bash, file edits or user settings/hooks from jarvis-node.

Device control (added 2026-12-18): Claude also gets HA's own MCP server (`mcp_server`
integration, Assist API) as `mcp__ha`, loaded from `~/neural-core/ha-mcp.json` (600, written by the
bridge at startup from `HASS_URL`/`HASS_TOKEN`). That's the same intents and voice-exposed entities
local intents already reach, so Claude handles what HA's sentence matching misses
("make the living room lamp hot pink": HA only knows basic color names). The Pi-hole and
Workstation switches are exposed, so Claude can reach them too; unexpose them if that's unwanted.
Cost: about 0.5 s more per request for the MCP connection. Colour changes take ~2.5 s.

## Files on jarvis-node

| Path | What |
|---|---|
| `~/neural-core/neural_bridge.py` | copy of `neural_bridge.py` |
| `~/.config/systemd/user/neural-bridge.service` | copy of `neural-bridge.service` (user unit, linger on) |
| `~/.config/neural-core/claude.env` | `CLAUDE_CODE_OAUTH_TOKEN` (600, from `claude setup-token`) |
| `~/.config/neural-core/bridge.env` | `HASS_URL`, `HASS_TOKEN`, `SATELLITE`, `MODEL` (600), see `bridge.env.example` |

Deploy: `scp neural_bridge.py jarvis-node:neural-core/ && ssh jarvis-node systemctl --user restart neural-bridge`.
Logs: `journalctl --user -u neural-bridge -f`.

## HA side

- Ollama entry `http://192.168.1.30:8651`, conversation subentry **Neural Core**
  (model `neural-core`, no AI tools, max history 2) → `conversation.neural_core`.
- Jarvis pipeline: `conversation_engine: conversation.neural_core`, `prefer_local_intents: true`.
- It is the only pipeline. Cleaned up 2026-12-18: the OpenRouter agent (Ollama entry on :8650,
  `conversation.jarvis_standalone`) and its `jarvis-fallback-agent` service on jarvis-node
  (disabled, code still in `~/projects/jarvis-standalone`); the "Home Commands" pipeline
  (speech-to-phrase STT, Piper `en_US-lessac-high`, wake word 2 "Okay Nabu"); the speech-to-phrase
  Wyoming entry and app. Node: wake word 2 = `no_wake_word`, assistant 2 = Jarvis.
- Light names (2026-12-18): `light.living_room_lamp` "Living Room Lamp" (alias "Lamp"),
  `light.bedroom_node_ring_light` "Ring Light", `light.bedroom_node_status_led` "Status LED" (not
  exposed to Assist). From a satellite, HA's local intents read "make the lamp …" as "the lights in
  this area", so say "living room lamp".
- Hermes voice leftovers removed 2026-12-18: `intent_script: HermesAsk` and
  `rest_command.hermes_voice_escalate` (via ha-mcp's YAML tool, config check OK) and the HermesAsk
  file in `custom_sentences/en/` (Chris, File editor). "Ask hermes …" now falls through to Claude.
  `rest_command.hermes_notify` stays for the watchdog automations, but it posts to the disabled
  Hermes service on :8646, so those alerts are probably going nowhere (follow-up, not SQU-16).

## Model choice (2026-12-18, 3 prompts × 2 runs, same flags)

| Model | Simple Q (s) | Weather via NWS (s, 3 turns) |
|---|---|---|
| Haiku 4.5 | 1.6–2.0 | 7.4–8.6 |
| Sonnet 5 | 1.1–1.6 | 7.9–10.1 |
| **Opus 5.5** | **0.7–1.0** | **6.4–6.6** |

Opus was fastest and its quota use was about the same, so `MODEL=claude-opus-5-5`.

## Latency after tuning (2026-12-18, Opus, through the bridge)

| Change | Effect |
|---|---|
| `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` | CLI overhead outside the API call ~350 → ~80 ms |
| NWS forecast cache attached to weather questions | weather 5–8 s (2–3 turns) → 1.3–2.0 s (1 turn) |

General questions take 0.9–1.3 s, weather 1.3–2.0 s, both under the 4 s ack deadline, so they
come back directly with no "On it.". Only questions that need a web search get the ack/announce path.

Tried and rejected: exposing `weather.forecast_home` to Assist. HA's weather intent answers
"tomorrow", "this weekend" and "forecast for tomorrow" with *current* conditions, so it would
trade accuracy for speed.

## Measuring

`python3 ~/neural-core/runs_report.py [--since YYYY-MM-DD]` on jarvis-node summarises
`runs.jsonl`: direct vs deferred, answer-time p50/p90, turns, API-equivalent cost per day.

First day (2026-12-18, 11 real requests, 0 errors): direct answers p50 1.8 s / p90 2.2 s. The 3
deferred ones were weather, all from before the forecast cache. Cached steady state is
about $0.006–0.02 API-equivalent per simple question (~8k input tokens, mostly tool schemas);
the day's $0.15 mean is inflated by test-time cache misses. Replacing Claude Code's system prompt
with ours saved only ~2.2k tokens and no time, so the default stays.
