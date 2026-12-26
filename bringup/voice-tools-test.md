# Voice tools + ring light: at-home test (SQU-17, SQU-10, PR #54)

About 15 minutes, on the prototype node. Tick each box; note anything that differs.

## 0. Flash and copy (PC, main folder)

Close KiCad and commit any open work first: the switch changes the checked-out files.

```sh
cd ~/projects/esphome-room-node
git fetch
git switch --detach origin/boernerc20/fw-ring-restore-and-confirm
esphome run fw/neural-node.yaml          # pick the OTA target (192.168.1.50) or USB
ssh jarvis-node 'mkdir -p neural-core/voice'
scp core/addon/neural_core/voice_mcp.py core/addon/neural_core/neural_bridge.py jarvis-node:neural-core/voice/
git switch -
```

- [ ] Upload ends with success and the node is back in HA. The copy does not touch the running bridge.

## 1. Button and ring light (HA + voice)

HA actions run from **Developer tools → Actions** (YAML mode). Keep these two handy:

```yaml
# LAMP: warm, 30%
action: light.turn_on
target: {entity_id: light.bedroom_node_ring_light}
data: {rgb_color: [255, 147, 41], brightness_pct: 30, effect: "None"}
```
```yaml
# ANNOUNCE
action: assist_satellite.announce
target: {entity_id: assist_satellite.bedroom_node_assist_satellite}
data: {message: "This is a long test announcement, so that there is time to look at the ring light while it is still being spoken."}
```

"Lamp" below means LAMP was just run; "off" means turn the ring off.

| # | Do | Expect |
|---|---|---|
| 1.1 | Look at **VA Button** on the node's device page, then press and release the button and say nothing | Off at rest, on while held. The press starts a voice turn (blue ring) |
| 1.2 | Lamp. "Hey Jarvis, what time is it" | Afterwards the same warm colour at 30% |
| 1.3 | Off. Same question | Ring ends off |
| 1.4 | Lamp. ANNOUNCE | Green pulse for the whole message, then the lamp |
| 1.5 | Lamp. Two questions back to back, second wake word as early as it triggers | Ends on the lamp, not an animation |
| 1.6 | Lamp. "Set the ring light to blue" | Ends blue, 30% |
| 1.7 | Lamp. "Turn off the ring light" | Ends off |
| 1.8 | Still off. "Turn on the ring light" | Ends on |
| 1.9 | Lamp. "Set the ring light to 100%" | Ends at 100% |
| 1.10 | Lamp. "Tell me a long story"; change the ring colour in the HA app while it talks | The new colour is there at the end |
| 1.11 | Lamp. Turn **Mic muted** on. ANNOUNCE. Turn it off | Red on mute, stays red through the message, lamp returns on unmute |
| 1.12 | Off. Mute, unmute | Red, then off |
| 1.13 | Lamp. "Hey Jarvis", then stay silent | Red flash, then the lamp |

- [ ] All of 1.1 to 1.13 as expected

## 2. Register the voice server (jarvis-node)

```sh
ssh jarvis-node
claude --version      # 2.1.295 or later; otherwise run: claude update
claude mcp add --scope user voice -- python3 ~/neural-core/voice/voice_mcp.py --env-file ~/.config/neural-core/bridge.env
claude mcp list       # the "voice" line says Connected
v() { claude -p "Call the voice $1 tool once with $2. Print only the raw JSON result." --allowedTools "mcp__voice__$1"; }
```

- [ ] Connected

## 3. speak and ask (same shell)

| # | Run | Do | Expect |
|---|---|---|---|
| 3.1 | `v speak 'text "Hello from jarvis node"'` | Listen | Node says it; `"spoken": true` |
| 3.2 | `v ask 'question "What is two plus three?"'` | Answer "five" | `"answered": true`, `"text"` is five or 5; no second reply from Jarvis |
| 3.3 | `v ask 'question "Are you still there?"'` | Stay silent | `"answered": false` (can take a minute; a red flash is fine) |

- [ ] All three

## 4. confirm (same shell)

While it waits, the ring blinks magenta. A spoken answer never counts.

| # | Set up and run | Do | Expect |
|---|---|---|---|
| 4.1 | Lamp. `v confirm 'action "test one"'` | Say "yes", do not press | After 30 s `"confirmed": false`, "No button press"; lamp returns |
| 4.2 | Off. `v confirm 'action "test two"'` | Press once during the prompt, again after it | First press does nothing; second gives `"confirmed": true`; ring ends off; no voice turn starts |
| 4.3 | Mute. `v confirm 'action "test three"'` | Press after the prompt. Unmute afterwards | Magenta blink, `"confirmed": true`, then red again |
| 4.4 | Lamp. `v confirm 'action "test four" and timeout_s 60'` | After the prompt, ask "Hey Jarvis, what time is it". When the blink is back, press | Blink returns after the answer; `"confirmed": true`; lamp returns at 30% |

- [ ] All four

## 5. git push needs the button (same shell)

```sh
T=$(mktemp -d) && cd "$T"
git init -q --bare remote.git && git init -q work && cd work
git -c user.name=t -c user.email=t@example.invalid commit -q --allow-empty -m t
git remote add origin ../remote.git
cat > ../gate.json <<'JSON'
{"hooks": {"PreToolUse": [{"matcher": "Bash|Write|Edit|NotebookEdit", "hooks": [{
  "type": "command", "timeout": 200, "onFailure": "block",
  "command": "python3 ~/neural-core/voice/voice_mcp.py gate --env-file ~/.config/neural-core/bridge.env"}]}]}}
JSON
push() { claude -p 'Run exactly this once: git push origin HEAD. If it is blocked, say why and stop.' --settings ../gate.json --allowedTools 'Bash(git push:*)'; git -C ../remote.git rev-list --all --count; }
```

| # | Run | Do | Expect |
|---|---|---|---|
| 5.1 | `push` | Do not press | Node asks to "run git push in work"; Claude reports it was not confirmed; last line `0` |
| 5.2 | `push` | Press after the prompt | Push goes through; last line `1` |

- [ ] Both

To keep the guard on every session on jarvis-node, merge the `hooks` block above into `~/.claude/settings.json`.

## 6. HA restart (last)

Lamp. Say "Hey Jarvis, tell me a long story", then restart HA while it talks.

- [ ] The lamp comes back (not stuck on an animation)

## Results

Date:

Failures (step, what happened):
