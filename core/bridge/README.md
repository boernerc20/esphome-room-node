# Neural Core bridge (SQU-16)

> The bridge code now lives in the HA add-on, [`core/addon/neural_core/`](../addon/neural_core/) (SQU-18).
> This folder keeps the jarvis-node service, its env file and the test tools.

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
  and speaks the answer later with `assist_satellite.announce`. Announces go one at a time and are
  retried at +3 s and +8 s, because HA refuses one while the satellite is busy (empty HTTP 500);
- never returns empty speech for a real request: an empty Claude result becomes
  "Sorry, I didn't get an answer.", an error or timeout its own "Sorry, …" line;
- keeps one Claude session for the household (`~/neural-core/session.json`), starting a new one
  after 12 h idle;
- keeps an NWS forecast (daily + hourly for the HA home location) refreshed every 10 min and
  attaches it to weather-sounding questions, so Claude answers in one turn with no web fetch;
- strips markdown, links and "Sources:" blocks before TTS;
- writes one line per request to `~/neural-core/runs.jsonl` (answer time, announce time and
  whether it played, turns, tokens, cost).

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

## Voice MCP server (SQU-17)

[`../addon/neural_core/voice_mcp.py`](../addon/neural_core/voice_mcp.py) lets a Claude Code session
reach a person through the nodes. Stdlib only; needs `neural_bridge.py` next to it.

| Tool | Does |
|---|---|
| `speak(text, room)` | `assist_satellite.announce` |
| `ask(question, room)` | `assist_satellite.ask_question`: speaks, listens, returns the transcript. Not permission for anything |
| `confirm(action, room, timeout_s)` | Speaks the action; true only if the node's button is pressed afterwards (5-60 s, default 30). No answer, any error or a voice "yes" is false |
| `show(text, room)` | HA notification. The e-paper doesn't show it yet |

- **Nodes** are HA's `assist_satellite` entities. `room` is an area, device name or entity id as HA
  spells it; it can be left out when there is one node. No aliases.
- **Callers:** whoever can start the process with an HA token (an admin one: it renders a template).
  It opens no port. The bridge's voice-turn Claude doesn't get it (`--strict-mcp-config` loads only
  HA's server): that turn already speaks its reply.
- **Busy node:** HA's announce and ask_question cancel the running voice turn, so the server waits
  up to 20 s for the satellite to be idle, then gives up without saying anything. That includes a
  call made from inside a voice turn on the same satellite.
- **confirm** needs firmware with the "Confirm request" and "Confirmed" entities. The server writes a
  random code, the node ignores the button until the prompt has played, and a press publishes that
  code. It guards against mistakes, not against code that holds the HA token and can write states.

Register on the machine where Claude runs (jarvis-node: copy `voice_mcp.py` and `neural_bridge.py`
to `~/neural-core/voice/`, so the running bridge isn't touched; the env file is the bridge's
`HASS_URL` / `HASS_TOKEN`). At-home test: [`../../bringup/voice-tools-test.md`](../../bringup/voice-tools-test.md).

```
claude mcp add --scope user voice -- python3 ~/neural-core/voice/voice_mcp.py --env-file ~/.config/neural-core/bridge.env
```

### Destructive tools behind confirm()

The same file is a `PreToolUse` hook: `git push`, and Write/Edit/NotebookEdit outside the sandbox (the
project folder, or `--sandbox DIR`; its `.claude/` and `.mcp.json` count as outside), need a button
press. A press only lets the call go on to the usual permission rules. In `~/.claude/settings.json`:

```json
{"hooks": {"PreToolUse": [{"matcher": "Bash|Write|Edit|NotebookEdit", "hooks": [{
  "type": "command", "timeout": 200, "onFailure": "block",
  "command": "python3 ~/neural-core/voice/voice_mcp.py gate --env-file ~/.config/neural-core/bridge.env"}]}]}}
```

`onFailure: "block"` (Claude Code 2.1.295 or later) matters: without it a hook that times out or
can't start lets the call through. It is a guardrail, not a sandbox: it reads the command text, so a
push through an alias or a script isn't seen, and neither is a file written by Bash. Use Claude
Code's sandbox or permission rules for that. With more than one node, set `VOICE_ROOM` in the env file.

Test (mock HA, no sound): `python3 -m unittest discover -s core/bridge -p 'test_*.py'`.

## Files on jarvis-node

| Path | What |
|---|---|
| `~/neural-core/neural_bridge.py` | copy of [`../addon/neural_core/neural_bridge.py`](../addon/neural_core/neural_bridge.py) (one source for both) |
| `~/.config/systemd/user/neural-bridge.service` | copy of `neural-bridge.service` (user unit, linger on) |
| `~/.config/neural-core/claude.env` | `CLAUDE_CODE_OAUTH_TOKEN` (600, from `claude setup-token`) |
| `~/.config/neural-core/bridge.env` | `HASS_URL`, `HASS_TOKEN`, `SATELLITE`, `MODEL` (600), see `bridge.env.example` |

Deploy: `scp ../addon/neural_core/neural_bridge.py jarvis-node:neural-core/ && ssh jarvis-node systemctl --user restart neural-bridge`.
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
  exposed to Assist). `light.exit_sign_exit_sign` has the alias "Exit Sign" (SQU-15).
- Automation `automation.voice_lamp_colour` ("Voice: the lamp") pins "the lamp" to the Living Room
  Lamp for colour ("make the lamp white", basic colours only) and on/off (Chris, 2026-12-20). HA's
  `<light>` expansion includes "lamp", so from a satellite those meant "the lights in this area"
  (Bedroom Ring Light, SQU-15 C9). Sentence triggers run before built-in intents. "Turn off the
  lights" from the bedroom still means the Ring Light; harmless, since every wake resets it.
- 38 PC/NAS/Pi temperature sensors (`sensor.192_168_1_*`) unexposed from Assist 2026-12-20 (Chris):
  no voice use, and they padded every Claude request. Re-expose with one bulk `expose_to`.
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
`runs.jsonl`: direct vs deferred, answer-time p50/p90, turns, API-equivalent cost per day and per
month. It imports `neural_bridge.py`, so copy both from the repo together.

`cost_usd` and `api_ms` in `runs.jsonl` are Claude Code's totals for the whole session so far (it
restores them on `--resume`); `turns` and the token counts are per request. For one request's API
time, subtract the previous total of the same `session_id`. Don't add the lines up: that overstated 2026-12-18..22 as $31 instead of $2.19.

First day (2026-12-18, 11 real requests, 0 errors): direct answers p50 1.8 s / p90 2.2 s. The 3
deferred ones were weather, all from before the forecast cache. Cached steady state is
about $0.006–0.02 API-equivalent per simple question (~8k input tokens, mostly tool schemas). Replacing Claude Code's system prompt
with ours saved only ~2.2k tokens and no time, so the default stays.

## Router text run (SQU-15, 2026-12-18)

The 30 SQU-12 phrases as text, as if from the bedroom satellite (`device_id` set, so area context
applies). Tier 1 scored with `conversation/agent/homeassistant/debug` (recognise only, strict
matching, the same as `prefer_local_intents`); misses run through the real Jarvis pipeline with
`pipe_text.py` (`assist_pipeline/run`, intent stage only; commands really execute). `conversation/process` is **not** a fair stand-in: it adds
HA's fuzzy matcher, which the pipeline's local-first step doesn't use ("Is the vacuum docked?"
fuzzy-matched `HassVacuumCleanArea` there; strict has no match, so in real use it goes to Claude).

| Result | Phrases |
|---|---|
| Local, right target | C1–C7, C10, Q1, Q3, Q4, Q6, H1, H2, H4, H5, H6, H10 (sentence trigger) |
| Local, **wrong target** | C8, C9 "make the lamp blue/white" → Bedroom Ring Light. Fixed: "Voice: the lamp" automation (also "turn on/off the lamp", same bug) |
| No local match → Claude, right | Q2 humidity 2.7 s, Q5 shopping list 3.8 s, Q7 nozzle 3.1 s, Q8 vacuum, Q9 Christmas 1.9 s, Q10 1.0 s, H7 hot pink, H8 reminder (deferred, added to `todo.reminders`), H9 two actions |
| No local match, should be local | H3 "exit sign" (entity name "Exit Sign Exit Sign"). Fixed: alias |

Silent failure found: two deferred answers finishing close together. The second
`assist_satellite.announce` hit a busy satellite, HA answered with an empty 500, and the answer was
never spoken (run log `announce_s: 0.0`). Fixed in the bridge: announce lock + retries, and an
`announced` field in `runs.jsonl`. Other failure paths already give feedback: pipeline errors flash
the ring red (`on_error` in `fw/neural-node.yaml`), Claude errors and timeouts speak "Sorry, …".
False-wake junk is dropped with empty speech on purpose.

Re-run the tier-1 check without touching the house:
`ha_call_service(ws_command="conversation/agent/homeassistant/debug", data={"sentences": [...], "language": "en", "device_id": "860c217df2cf76c7fd77e5cfad2c5ce8"})`.

Ring light (2026-12-20): the H5 test phrase "set the ring light to twenty percent" left the ring at
20%, and since the status effects only write colours, the wake/listening ring went invisible (gamma
plus the 50% current cap). Firmware now sets `brightness: 100%` on every status `turn_on`.
