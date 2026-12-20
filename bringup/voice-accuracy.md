# Voice accuracy: test set and failure triage (SQU-12)

Acceptance test for the voice pipeline: HA local intents first, anything they don't match falls through to Claude
Code (SQU-15, SQU-16). Run it after those two land. Re-planned 2026-12-18: the SQU-9 data already showed ~0 STT
mishears and agent-side failures, so the agent was replaced before this full recording. Score each failure by path
(local intent vs Claude); the largest bucket picks the next ticket.

**Setup at test time**
- Node: prototype (SPH0645), `gain_factor: 4`, `auto_gain: 31dBFS`, `noise_suppression_level: 2`, wake cutoff 0.85
- Pipeline "Jarvis": `stt.faster_whisper_2` (small-int8, beam 2) → `prefer_local_intents: true`, else
  `conversation.neural_core` (Claude via the bridge, `core/bridge/`) → Piper
- Claude path logs: `~/neural-core/runs.jsonl` on jarvis-node (`runs_report.py`)
- Logging: `neural-runlog.service` on jarvis-node → `/mnt/ai/apps/neural-runlog/runs.jsonl`
- Audio: HA saves every run's STT input to `/share/assist_pipeline/<id>/Jarvis/<run>/01_stt-*.wav`

## Baseline from real use (SQU-9, 2026-11-18 → 12-15, 78 runs)

| Metric | Value |
|---|---|
| False wakes | ~0.33 / day (5 garbage transcripts + ~4 empty runs in 27 days) |
| STT mishears on intended commands | ~0 |
| STT latency | p50 1.09 s, max 1.38 s |
| Intent, local / LLM | p50 89 ms / 1.09 s (p90 2.15 s) |
| Total run, local / LLM | p50 3.7 s / 5.9 s |
| Top failure | "Turn on the Table Lamp" 9/11 failed: agent, not STT. The alias list had dropped the entity's own name. Fixed 2026-12-14 |

Already failing before the test (from `runs.jsonl`):
- **C9** "Make the lamp white" (12-04, 12-15): local intent set the colour on `Bedroom` + `Ring Light` +
  the node status LED, not `Lamp`. Fixed in SQU-15 by the "Voice: the lamp" automation, so C8/C9 should now pass.
- 12-14 "Turn on the Table Lamp" fell through to the LLM and failed with `upstream (OpenRouter) error 502`:
  the "Ollama" agent goes out to OpenRouter. That is the "does nothing" case → SQU-15 (agent replaced by Claude).

SQU-15 text run (2026-12-18, results in `core/bridge/README.md`): with text input, every phrase now lands on
the right target, locally or through Claude. So any failure in this recording is audio-side (wake, end-of-speech,
STT) or a deferred answer. The PC/NAS temperature sensors were unexposed from Assist 2026-12-20.

## Procedure

1. Say "Hey Jarvis", wait for the ring, then read the phrase. One phrase per wake.
2. Four conditions: **A** 1 m quiet, **B** 3 m quiet, **C** 1 m with TV at normal volume, **D** 3 m with TV.
   That is 30 × 4 = 120 runs. Do condition A first: if a phrase fails there, it fails for a reason other than the audio.
3. Read the blocks in the order A, B, C, D, each one from C1 to H10. No notes needed: `tools/voice_score.py`
   finds where each block starts (C1 comes round again) and matches runs to phrases by order and transcript.
   Don't use the node for anything else during the session.
4. Commands really execute. Every one here can be reversed, and the set leaves the house as it found it (on → off pairs).
5. If nothing happens after the wake word, say the phrase once more, then mark it **wake** and move on.

Expected transcript = the phrase text, case and punctuation ignored.

## Phrases

### Commands (local intents should handle these)

| # | Phrase | Expected result |
|---|---|---|
| C1 | Turn on the table lamp | `switch.mini_smart_wi_fi_plug_5` on |
| C2 | Turn off the table lamp | … off |
| C3 | Turn on the fan | `switch.mini_smart_wi_fi_plug_4` on |
| C4 | Turn off the fan | … off |
| C5 | Turn off the bedside light | `switch.mini_smart_wi_fi_plug` off |
| C6 | Turn on the bedside light | … on |
| C7 | Set the lamp to fifty percent | `light.living_room_lamp` brightness 50 % |
| C8 | Make the lamp blue | `light.living_room_lamp` blue |
| C9 | Make the lamp white | `light.living_room_lamp` white |
| C10 | Add milk to my shopping list | `todo.shopping_list` + "milk" (delete it afterwards) |

### Questions (answers come from state or the LLM)

| # | Phrase | Expected answer |
|---|---|---|
| Q1 | What's the temperature in here? | Bedroom node temperature (~°F) |
| Q2 | What's the humidity in the bedroom? | Bedroom node humidity % |
| Q3 | Is the fan on? | Fan state |
| Q4 | What time is it? | Correct time |
| Q5 | What's on my shopping list? | List contents |
| Q6 | Which lights are on in the living room? | Lamp / TRON / Tree / Exit Sign states |
| Q7 | What's the nozzle temperature on the Foundry? | `sensor.the_foundry_nozzle_temperature` |
| Q8 | Is the vacuum docked? | `vacuum.qrevo_s_pro_series` state |
| Q9 | How many days until Christmas? | Correct count (LLM) |
| Q10 | What's the capital of Australia? | Canberra (LLM, general knowledge) |

### Hard (names, numbers, long sentences)

| # | Phrase | What it tests |
|---|---|---|
| H1 | Turn on TRON | Short all-caps name, sounds like "turn"/"Ron" |
| H2 | Turn off the tree | "tree" vs "three" |
| H3 | Turn off the exit sign | Entity name is "Exit Sign Exit Sign" (alias "Exit Sign" since SQU-15); earlier runs replied with empty speech |
| H4 | Turn on the Foundry chamber light | Uncommon device name |
| H5 | Set the ring light to twenty percent | Node's own ring, number |
| H6 | Turn off the ring light | Undo H5 |
| H7 | Make the lamp hot pink | LLM refused this on 11-18 |
| H8 | Remind me to take the trash out tomorrow at seven thirty in the morning | Long sentence with a time, `todo.reminders` (delete it afterwards) |
| H9 | Turn the table lamp on and the fan off | Two actions in one sentence (put both back afterwards) |
| H10 | Good morning | Routine sentence trigger; "Morning." and doubled forms fell through to the LLM |

## Results

Scoring:

```sh
ssh jarvis-node cat /mnt/ai/apps/neural-runlog/runs.jsonl > /tmp/runs.jsonl
python3 tools/voice_score.py /tmp/runs.jsonl --since 2026-12-16T18:00   # any time before the session
```

It prints both tables below. A stage ending in `?` (questions, LLM actions with no reported targets) gets a
human check against the reply and the house. Stray runs that match no phrase count as false wakes.

One row for each phrase. Stage = the first stage that went wrong: `ok`, `wake`, `eos` (cut off / never ended),
`stt`, `intent` (right transcript, wrong or no action), `agent` (error / timeout / silent), `tts`.

| Cond | # | Heard | Reply / action | Stage | Total ms | Note |
|---|---|---|---|---|---|---|
| | | | | | | |

## Failure breakdown

| Stage | A 1 m quiet | B 3 m quiet | C 1 m TV | D 3 m TV | Total |
|---|---|---|---|---|---|
| wake | | | | | |
| eos | | | | | |
| stt | | | | | |
| intent | | | | | |
| agent | | | | | |
| tts | | | | | |
| **ok** | | | | | |
| stray runs (false wake) | | | | | |
