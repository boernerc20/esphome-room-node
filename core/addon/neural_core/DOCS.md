# Neural Core

Sends every voice request that Assist's local intents don't match to Claude, with web search and
control over the devices you've exposed to Assist. Home Assistant treats the add-on as an Ollama
server, so no custom integration is needed.

```
Neural Node ─ wake word, audio ─► Assist pipeline (STT → local intents first)
                                    └─ no match ─► Ollama "Neural Core" agent ─► this add-on ─► Claude
```

## What needs an account

| Tier | What you get | Account |
|---|---|---|
| 1. Home Assistant local intents | Lights, switches, timers, sensors and other built-in Assist commands | None. This add-on isn't needed |
| 2. Neural Core with an API key | Everything Assist doesn't match: questions, web answers, weather, free-form device control | Your own Anthropic API key, billed to you by Anthropic |
| 3. Neural Core with your Claude subscription | The same, on your own Claude plan | **Not offered.** Only if Anthropic approves it |

## Setup

1. **API key.** Create one at [platform.claude.com](https://platform.claude.com/), add credit, and
   paste it into `anthropic_api_key`. It's yours: Anthropic bills you directly, and setting a monthly
   spend limit there is a good idea.

   When the add-on starts, it moves the key to its private storage and empties the field. An empty
   field is normal. To replace it, paste the new one and restart. Keys are left out of backups, so
   paste it again after a restore.
2. **HA's MCP server.** Settings → Devices & services → Add integration → **Model Context Protocol
   Server**, LLM API **Assist**. Claude gets the same intents and exposed entities that voice
   commands already reach, and nothing more.
3. Start the add-on and note the **Hostname** on its Info page (`xxxxxxxx-neural-core`).
4. **Ollama integration.** Add integration → **Ollama**, URL `http://<hostname>:8651`. Add a
   conversation agent: model `neural-core`, **no** "Control Home Assistant" (the add-on does that
   itself), max history 2, and this exact prompt so late answers go to the room that asked:

   ```
   device_id: {{ llm_context.device_id }}
   ```
5. **Voice assistant.** Settings → Voice assistants → your pipeline: conversation agent
   **Neural Core**, turn on **Prefer handling commands locally**.

## Behaviour

- Answers within `ack_deadline_s` (4 s) are spoken directly. Slower ones (web searches) get
  "On it." and the answer is announced on the satellite that heard the request.
- "the" heard as "a" ("turn on a table lamp") and bare "morning" / "night" are retried through
  Assist first, and only run if Assist matches the corrected sentence exactly. Device names are never
  guessed.
- One Claude conversation for the whole household, reset after `session_idle_hours` idle.
- Empty transcripts and STT silence artefacts ("thank you", "you") are dropped without a call.
- One line per request in `/data/runs.jsonl` (latency, turns, tokens, cost). `cost_usd` and `api_ms`
  there are running totals of the Claude conversation, not of that request.
- The add-on log shows each request's cost and the total for the month, and the month's total again
  at start. These are estimates at list price; the bill is on platform.claude.com.

## What it costs with an API key

Estimated, not measured with an API key: 77 requests to Claude from one home over 4 days
(2026-12-18 to 22, mostly development test runs, which are included), run on a subscription login.
Their token counts were priced at the [API list prices](https://platform.claude.com/docs/en/about-claude/pricing)
of 2026-12-23. Requests that Assist handles locally cost nothing.

The price of a request depends mostly on how long it has been since the last one. With an API key,
Claude Code caches the conversation for 5 minutes. A request inside that time cost about **$0.02**
with the default model; one after a longer pause costs about **$0.11**. Spread over a day, most
requests are the second kind.

| Claude requests per day (30-day month) | 5 | 10 | 20 |
|---|---|---|---|
| `claude-opus-5-5` (default), after pauses | $17 | $33 | $67 |
| `claude-opus-5-5`, all close together | $4 | $7 | $14 |
| `claude-sonnet-5-6`, after pauses | $8 | $17 | $33 |
| `claude-haiku-5-5`, after pauses | $0.45 | $0.90 | $1.75 |

The other models are the same token counts at their prices. That is arithmetic, not a test: their
answer quality, speed and device control haven't been tried here. A shorter `session_idle_hours`
keeps the conversation, and so the cost per request, smaller. A web search adds about $0.08.

## Options

| Option | Default | |
|---|---|---|
| `anthropic_api_key` | | Required |
| `model` | `claude-opus-5-5` | |
| `default_satellite` | | Only for requests that carry no device |
| `session_idle_hours` | 12 | |
| `ack_deadline_s` | 4 | |
| `ha_mcp_token` | | Only if device control fails through the Supervisor |

The API port 8651 is not published on your network by default: the bridge has no login of its own.

## Advanced: subscription token

Not a supported option. `claude_oauth_token` (hidden until **Show unused optional configuration
options** is on) takes the token from `claude setup-token` and uses a Claude subscription instead of
an API key. It exists for the developer's own install. Anthropic's
[published terms for Claude Code](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use)
say developers may not collect or store claude.ai credentials, so don't use it unless Anthropic has
approved it. It is stored like the API key. Pasting one kind replaces the other; if both are pasted
at once, the API key wins. Costs shown in the log are then notional: a subscription isn't billed per
request, and requests count against the plan's limits.
