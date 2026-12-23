# Neural Core add-on on the HA Pi 5 (SQU-18)

Add-on: [`core/addon/neural_core/`](../core/addon/neural_core/), decision
[0006](../docs/decisions/0006-neural-core-ha-addon.md). Installed 2026-12-21 on the HA Pi 5 (HAOS 18.5,
Supervisor 2026.12.4, Core 2026.12.3) from the SQU-18 branch: repository
`https://github.com/boernerc20/esphome-room-node#boernerc20/squ-18-neural-core-as-a-home-assistant-add-on`,
slug `6612f9fe_neural_core`, hostname `6612f9fe-neural-core`.

## HA side (test setup, live pipeline untouched)

| What | Value |
|---|---|
| Ollama entry | `http://6612f9fe-neural-core:8651` (HA Core reaches the add-on by hostname; port 8651 not published) |
| Conversation agent | "Neural Core (add-on)" → `conversation.neural_core_add_on`, model `neural-core`, no AI tools, max history 2, prompt `device_id: {{ llm_context.device_id }}` |
| Pipeline | "Jarvis (all on Pi)" `01madx93pyknyhr31frzs889e5`: Pi Whisper add-on (FSP), add-on agent, Piper lessac-medium, prefer local intents |
| Token | jarvis-node's `CLAUDE_CODE_OAUTH_TOKEN`, copied into the add-on options over HA's websocket (`supervisor/api`) |

## Open questions from 0006, answered

- **Supervisor token and HA MCP: works.** `http://supervisor/core/api/mcp` with `SUPERVISOR_TOKEN`
  answers device questions with the right values (bedroom humidity 28 % = `sensor.bedroom_node_jarvis_room_node_humidity`).
  No long-lived token needed; `ha_mcp_token` stays as an escape hatch.
- **Claude Code on Alpine/musl: works.** Native installer 2.1.353 with `bash curl libgcc libstdc++`,
  image 411 MB (amd64 local build), built on the Pi by the Supervisor.
- **Per-room announce.** HA renders the agent prompt with `llm_context.device_id`, so the bridge learns the
  device, looks up its `assist_satellite` and area with one template call (cached), announces late answers
  there and tells Claude the room ("What's the humidity in here?" → bedroom). The `SATELLITE` option is only
  a fallback now.

## Measured (2026-12-21, text through "Jarvis (all on Pi)" as the bedroom satellite, `pipe_text.py`)

Q1–Q10 of the SQU-12 set, twice each. All local ones stayed local; all Claude ones were answered right
and directly (no "On it.").

| | n | p50 | max |
|---|---|---|---|
| Local intents (Q1, Q3, Q4, Q6) | 8 | 7 ms | 17 ms |
| Claude, general (Q9, Q10) | 4 | 1.5 s | 1.5 s |
| Claude via HA MCP (Q2, Q5, Q7, Q8) | 8 | 2.4 s | 3.8 s |

For comparison, jarvis-node's bridge on real traffic 2026-12-19..22: direct p50 2.6 s (different mix).

**Resources.** Add-on idle 18–50 MB. Each request starts one `claude` process: peak RSS 153–156 MB,
0.41–0.50 CPU-s (logged per request as `claude_rss_mb` / `claude_cpu_s`). Peak for the whole add-on is
about 0.2 GB. The box today: Core 1.0 GB, Whisper/FSP 0.9–1.15 GB, Piper 0.5 GB, Matter 0.2 GB, others
0.2 GB, so about 3.3 GB of 8 GB with a request running. Fits a 4 GB box.

## FSP habits (SQU-19 carry-over), first look

Strict local matching (`conversation/agent/homeassistant/debug`) misses all of these, so they reach Claude:

| Sentence | Claude's answer | |
|---|---|---|
| "Is a table lamp on?" | the table lamp is on | right, 2.9 s instead of ~10 ms |
| "Is the table van on?" | guessed the fan | **wrong** |
| "Is Sean on?" (TRON) | guessed the fan | **wrong** |
| "morning" / "night" | not tried (routines execute) | "Good Night" matches its sentence trigger; bare words don't |

**0.1.2 (same day): exact slips are fixed in the add-on, mishears are not.**

- "a" for "the" and bare "morning"/"night" are rewritten, checked with the strict `debug` command, and only
  then run through HA's own agent. "Is a table lamp on?" and "Is a fan on?": 42-48 ms, answered locally.
  The routines were only checked for a strict match, not run.
- Names are never guessed. "table van" is only 0.74 similar to "Table Lamp" and may be "table fan"; a rule that
  loose would also turn "dining room lamp" into "Living Room Lamp". Claude is told not to act on a guess and to ask
  which device was meant. For the two questions above it still suggests the fan, but as an "if you meant".
  Commands with misheard names ("turn on Sean") are untested. The fix for known mishears is an entity alias in HA.
- After an update or restart the add-on refuses connections for a few seconds (weather lookup before the port opens).

**0.1.3 (same day): secrets leave the options.** HA returns an add-on's options in plain text to any tool that
can read its details, and that printed the OAuth token in a Claude Code session. At start the add-on now moves
pasted secrets to `/data/secrets` (600) and clears the options; they are excluded from HA backups. Checked on the
Pi: no token in the add-on's details, and Claude still answers after a restart.

**Voice test 2026-12-21, 23:23.** The node was still set to "Jarvis", so this tested jarvis-node, not the Pi. All 8 requests
got a usable answer: STT 1.07-1.16 s, local commands 0.03 s, Claude 1.0-2.7 s, one device command through Claude 3.1 s ("the
Troller" taken as TRON), the web question "On it." then spoken after 12.3 s. The node was then set to "Jarvis (all on Pi)".

**Voice test on the Pi, 2026-12-21, 23:36** ("Jarvis (all on Pi)", bedroom node, 7 turns, no errors).

| | Result |
|---|---|
| Heard right | 6 of 7. "Turn off TRON" probably became "Turn up Tron"; Claude asked instead of guessing, and "Yes" turned it off |
| STT, end of speech to text | median 0.42 s, max 0.57 s (jarvis-node, same phrases, 13 minutes earlier: 1.10 s) |
| Local commands | 0.03 s |
| Claude, HA device | 3.1-3.5 s |
| Web question | "On it.", answer after 13.5 s, announced on the bedroom node |

Piper lessac-medium, uncached, 5 runs, median: 19 characters 275 ms idle, 280 ms with Claude requests running (max 606);
66 characters 584 / 600 ms (max 1010). This closes the 0007 open item on live times.

**Cutover 2026-12-22, 00:20.** The live "Jarvis" pipeline's agent is now `conversation.neural_core_add_on`; STT stays on
jarvis-node. Four read-only questions as text all right: Claude 1.6-2.8 s, local 16 ms. **Rollback:** set the Jarvis
pipeline's conversation agent to `conversation.neural_core`. Keep the jarvis-node bridge running until 2027-01-05.

**SQU-12 phrases on the live add-on, 2026-12-23.** Chris's 2026-12-20 recordings (~2 m, TV on) replayed through the live
Jarvis pipeline with `tools/voice_replay.py`, not spoken again. So this tests STT, intents, agent and actions, not the mic
or wake word, which the cutover didn't change. Not replayed: H6 (never recorded) and H10 (runs the morning routine).

- **27 of 28 right (96 %).** 18 local, 10 Claude. The miss is H5: "twenty percent" heard as 50 %, as on 12-20. In H9 the fan
  was already off, so only the table lamp half was really tested. Devices and lists were restored.
- Claude, end of recording to full answer ready: p50 5.5 s, max 10.4 s (H7). Measured this way the 6 s target passes.
  **As logged by HA (whole run, including the time spent talking) p50 is 12.5 s**, and it was 11.6 s on 12-20, because the
  clips are long: 6 s was never met on that measure.
- **Claude was slower than on 12-20:** 6 of 10 answers passed the 4 s limit and came as "On it." plus an announcement,
  against 2 of 13. Cause not known (one run; the same kind of question took 1.6-2.8 s at night). Watch `runs.jsonl`.
- Found: an announcement turns the ring light off if it was on as a lamp (node firmware, `light.turn_off: ring`).

## Still to do

- Rollback until 2027-01-05: keep the jarvis-node bridge.
- HA still installs the add-on from the SQU-18 branch, so **don't delete that branch**. Supervisor derives the add-on's ID from
  the repo URL: on `main` it's a new add-on (`5bcb5f00_neural_core`) that needs the token pasted again and a new Ollama
  URL. Move it at the next add-on update.
- Speech recognition accuracy on the Pi: SQU-21.
