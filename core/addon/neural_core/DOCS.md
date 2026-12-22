# Neural Core

Sends every voice request that Assist's local intents don't match to Claude, with web search and
control over the devices you've exposed to Assist. Home Assistant treats the add-on as an Ollama
server, so no custom integration is needed.

```
Neural Node ─ wake word, audio ─► Assist pipeline (STT → local intents first)
                                    └─ no match ─► Ollama "Neural Core" agent ─► this add-on ─► Claude
```

## Setup

1. **Credentials.** Set one of:
   - `claude_oauth_token`: run `claude setup-token` on any computer signed in to a Claude
     subscription and paste the token.
   - `anthropic_api_key`: an API key from console.anthropic.com, billed per request.

   When the add-on starts, it moves the secret to its private storage and empties the field. An empty
   field is normal. To replace it, paste the new one and restart. Pasting an API key replaces a token,
   and the other way round. Secrets are left out of backups, so paste them again after a restore.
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
  guessed: if speech recognition keeps mishearing one, add what it hears as an alias on that entity.
- One Claude conversation for the whole household, reset after `session_idle_hours` idle.
- Empty transcripts and STT silence artefacts ("thank you", "you") are dropped without a call.
- One line per request in `/data/runs.jsonl` (latency, turns, tokens, cost).

## Options

| Option | Default | |
|---|---|---|
| `claude_oauth_token` / `anthropic_api_key` | | One is required |
| `model` | `claude-opus-5-5` | |
| `default_satellite` | | Only for requests that carry no device |
| `session_idle_hours` | 12 | |
| `ack_deadline_s` | 4 | |
| `ha_mcp_token` | | Only if device control fails through the Supervisor |

The API port 8651 is not published on your network by default: the bridge has no login of its own.
