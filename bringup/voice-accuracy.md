# Voice accuracy: test set and failure triage (SQU-12)

Acceptance test for the voice pipeline: HA local intents first, anything they don't match falls through to Claude
Code (SQU-15, SQU-16). Run it after those two land. Re-planned 2026-12-18: the SQU-9 data already showed ~0 STT
mishears and agent-side failures, so the agent was replaced before this full recording. Score each failure by path
(local intent vs Claude); the largest bucket picks the next ticket.

**Setup at test time**
- Node: prototype (SPH0645), `gain_factor: 4`, `auto_gain: 31dBFS`, `noise_suppression_level: 2`, wake cutoff 0.85
- Pipeline "Jarvis": `stt.faster_whisper_2` (small-int8, beam 2) → `prefer_local_intents: true`, else
  `conversation.neural_core_add_on` (Claude in the HA add-on, `core/addon/`, since 2026-12-22; before that
  `conversation.neural_core` on jarvis-node) → Piper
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

**Run 2026-12-20, 21:09–21:21 EST.** Chris ran one condition instead of A–D: **~2 m, TV on at medium volume**
(harder than A/C, between B and D). It went well enough that the other conditions were not recorded. Scored with
`voice_score.py`, then every row checked by hand against the reply, the Claude log and HA state. The script's
`stt` flags on "50%" vs "fifty percent" and "What is" vs "What's" are wording only and count as ok here.

Stage = the first stage that went wrong. Outcome = what the user got.

| # | Heard | Reply / action | Path | Stage | Outcome | Note |
|---|---|---|---|---|---|---|
| C1 | Turn on the Table Lamp. | Turned on the switch | local | ok | ✓ | |
| C2 | Turn off the Table Lamp. | Turned off the switch | local | ok | ✓ | |
| C3 | Turn on the Fan. | Turned on the switch | local | ok | ✓ | |
| C4 | Well, turn off the fan. The light, creature behind me, … | On it. → fan off | Claude | eos | ✓ | TV speech kept the turn open and went into the transcript |
| C5 | Turn off the Bedside Light. | Turned off the switch | local | ok | ✓ | |
| C6 | Turn on the Bedside Light. | Turned on the switch | local | ok | ✓ | |
| C7 | Set the lamp to 50%. | Brightness set | local | ok | ✓ | |
| C8 | Make the lamp blue. | Done, the lamp is blue. | local | ok | ✓ | "Voice: the lamp" automation |
| C9 | Make the lamp white. | Done, the lamp is white. | local | ok | ✓ | fixed in SQU-15 |
| C10 | Add Milk to my Shopping List. | Added Milk | local | ok | ✓ | |
| Q1 | What's the temperature in here? | unknown degrees | local | data | ✗ | node temperature `unknown`: fw is `sht4x` (v1), prototype has an AHT20 |
| Q2 | What is the Humanity in the Bedroom? | can't, sensor reports unknown | Claude | stt | ✓ | Claude read through the mishear; same sensor problem as Q1 |
| Q3 | Is the fan on? | No, off | local | ok | ✓ | |
| Q4 | What time is it? | 9:15 PM | local | ok | ✓ | |
| Q5 | What's on my shopping list? | empty | Claude | ok | ✓ | milk deleted 21:13, before Q5 |
| Q6 | Which lights are on in the living room? | Exit Sign Exit Sign and Living Room Lamp | local | ok | ✓ | |
| Q7 | What is the nozzle temperature on the foundry? | 26 °C, idle | Claude | ok | ✓ | |
| Q8 | This is the Vacuum Dock. | not docked, out cleaning | Claude | stt | ✓ | correct, vacuum was cleaning; "No." = Chris answering its follow-up |
| Q9 | How many days until Christmas? | four days | Claude | agent | ✗ | **wrong, it is 5.** jarvis-node is on UTC, so after 19:00 EST Claude thought it was Dec 21. Fixed, see below |
| Q10 | What is the capital of Australia? | Canberra | Claude | ok | ✓ | |
| H1 | Turn on TRON. | Turned on the switch | local | ok | ✓ | |
| H2 | Turn off the Tree. If you were still able to hang in there … | Done, the tree is off. | Claude | eos | ✓ | TV in transcript, as C4 |
| H3 | Turn off the Exit Sign. | Turned off the light | local | ok | ✓ | |
| H4 | Turn on the Foundry Chamber Light. | Turned on the light | local | ok | ✓ | |
| H5 | Set the Ring Light to 50%. | Brightness set | local | stt | ✗ | twenty → fifty |
| H6 | — | — | — | wake | ✗ | no run |
| H7 | Make the lamp top pink. | Done, hot pink | Claude | stt | ✓ | Claude read through the mishear |
| H8 | Remind me to take the trash out tomorrow at 7.30 … | added for **Tuesday** 7:30 | Claude | agent | ✗ | same UTC bug; after the fix Claude moved it to Monday by itself |
| H9 | Turn the Table Lamp on and the Fan off. | On it. → both done | Claude | ok | ✓ | checked in HA |
| H10 | Good morning. | Done | local | eos | ✓ | first try "Good morning, Tampa Bay. …" (TV); the bridge refused it as TV, retry worked |

## Failure breakdown

Run 2026-12-20, ~2 m with TV. 30 phrases, **25 right first time (83 %)**, 18 local, 11 Claude, 1 no run.

| First stage wrong | Runs | User-visible failures | Phrases |
|---|---|---|---|
| wake | 1 | 1 | H6 |
| eos (TV kept the turn open) | 3 | 0 | C4, H2, H10 (first try). Claude acted on the command part and ignored the rest |
| stt | 4 | 1 | H5 (number). Q2, Q8, H7 recovered by Claude |
| intent (local) | 0 | 0 | |
| agent | 2 | 2 | Q9, H8: one cause (UTC date), fixed |
| data (sensor) | 1 | 1 | Q1 (fw/prototype mismatch, not the voice path) |
| tts | 0 | 0 | |
| **ok** | 19 | | |
| stray runs (false wake) | 0 | | "No." was a follow-up answer, "Good morning, Tampa Bay" was H10's first try |

**Agent fix (2026-12-20):** the bridge now stamps every request with HA-local time
(`[Local time: Sunday December 20 2026, 9:24 PM]`), not the system prompt, because a session resumes for 12 h.
Retested through the pipeline: "What day is tomorrow?" → Monday, Christmas → five days.

**What this says**
- The largest bucket (agent) had one cause and is fixed. After it: 27/30.
- The audio pattern that remains is TV bleed: end-of-speech doesn't trigger while the TV talks, and Whisper
  transcribes the TV. Claude has absorbed it every time so far, but it adds 5–8 s and depends on the agent
  guessing. → **SQU-14** (end-of-speech sensitivity, VAD, initial prompt), now with this TV audio to replay.
- STT mishears are mostly harmless when Claude handles them; numbers (H5) are the exception, since local
  intents take "50%" literally.
- Not voice: Q1/Q2 fail because `fw/neural-node.yaml` targets the v1 SHT40 and the prototype has an AHT20.
