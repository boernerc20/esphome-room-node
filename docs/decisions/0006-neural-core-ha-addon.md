# 0006 — Neural Core runs as a Home Assistant add-on (2026-12-20)

**Decision (Chris).** A customer's Neural Core runs as an add-on on their Home Assistant box. The node
stays an ESP32-S3 audio endpoint, and no second machine is needed. The homelab bridge on jarvis-node
(SQU-16) is the prototype; SQU-18 packages it as an add-on.

```
node (ESP32-S3) ─ wake word, audio ─► HA box
                                       ├─ STT: Whisper add-on (or HA Cloud)          SQU-19
                                       ├─ Assist: local intents first
                                       ├─ else ► Neural Core add-on                  SQU-18
                                       │          bridge + Claude Code CLI, HA MCP
                                       └─ TTS: Piper add-on ─► node speaker
```

**Why.** Every customer already runs HA, so an add-on adds no hardware and installs from a repo URL.
The bridge is stdlib-only Python plus the Claude Code CLI, which supports arm64. HA talks to it as an
Ollama server, so it needs no custom integration. One add-on also means one session, one login and
one set of MCP servers for every room.

**Alternatives rejected.**

| Option | Why not |
|---|---|
| Claude Code on the node | The ESP32-S3 has no OS and only a few MB of RAM; Claude Code is a Node.js CLI that needs hundreds of MB |
| Linux SoC node running Claude Code | Roughly +$15–40 BOM per node, a full OS to patch on every sold unit, one login and session per room. STT still can't run on a cheap SoC, so it moves to a box or the cloud anyway |
| Separate Neural Core box (jarvis-node today) | Fine for the homelab, but a second machine for customers to buy and run |

**Open items.**

- ~~**STT on the HA box.**~~ Settled by [0007](0007-stt-on-ha-box.md). Today Whisper runs on jarvis-node (small-int8, about 1.1 s on x86 CPU); the
  HA Pi 5 runs only Piper. Pi 5 latency is not measured yet. SQU-19 picks a model, or HA Cloud STT.
- **Customer auth.** As far as we know, a sold product can't offer claude.ai login without
  Anthropic's approval. The add-on ships with API-key mode; customer subscription login waits for
  Anthropic's answer (SQU-20). Product tiers: 1) HA local intents, no account; 2) API key;
  3) the customer's own Claude login, if approved.
- ~~**Supervisor token and HA MCP.**~~ Works: `http://supervisor/core/api/mcp` accepts `SUPERVISOR_TOKEN`
  (SQU-18, 2026-12-21, [`bringup/neural-core-addon.md`](../../bringup/neural-core-addon.md)).

**Hardware impact.** None for v1.
