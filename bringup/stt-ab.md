# STT and end-of-speech A/B (SQU-14)

Offline replay of the audio HA already saved for every Jarvis run (`/share/assist_pipeline/`), on jarvis-node's
CPU, so the latency numbers are the ones the pipeline would see. Nothing in the live pipeline changes until the
results are in and a model is picked.

## Setup (done 2026-12-20)

| What | Where |
|---|---|
| Bench dir | `jarvis-node:/mnt/ai/apps/stt-bench/` (`wav/`, `runs.jsonl`, `refs.tsv`, `results.jsonl`, `eos.jsonl`, `report.md`) |
| venv | `stt-bench/venv`: faster-whisper 1.2.1 + ctranslate2 4.8.1 (= `wyoming-whisper.service`), pymicro-vad 1.0.1 (= HA), wyoming 1.10 |
| Script | `tools/stt_ab.py` (copy in `stt-bench/repo/tools/`), one-shot `tools/stt_ab_run.sh` |
| Models | `/mnt/ai/models/whisper`: small-int8 (prod), tiny.en, base.en, small.en, medium.en, distil-small.en, distil-medium.en, distil-large-v3, large-v3-turbo, large-v3 (references only) |
| Speech-to-Phrase | container `stp-bench` on `127.0.0.1:10301` (stopped; the run script starts it). Trained from HA's exposed entities |
| Initial prompt `ha` | `stt-bench/prompt.txt`, generated from HA's exposed entities, aliases and areas (`stt_ab.py prompt`) |

Smoke-tested on 5 Piper clips: small-int8 runs at 0.9–1.2 s on jarvis-node, which matches the SQU-9 baseline (p50 1.09 s).

## What gets measured

1. **Model × beam × prompt.** Models above × beam 1/5 × prompt `none` / `current` (the bedroom-only prompt in
   `wyoming-whisper.service`) / `ha`. Reported: WER on all clips, on the hard phrases (names, numbers), on the
   TV run, and on the SQU-12 commands; per-clip STT latency p50/p90/max. All int8, 8 threads, VAD filter on.
2. **Speech-to-Phrase** on the same clips. It can only output sentences it was trained on, so it scores well
   on commands and returns nothing for questions or Claude requests. What matters is the Commands column.
3. **End of speech.** HA's `VoiceCommandSegmenter` + MicroVad replayed on each clip for `aggressive` (0.25 s of
   silence), `default` (0.7 s), `relaxed` (1.25 s). The clips were cut live with `default`, so `default` ending
   at the clip end shows the replay is faithful. `aggressive` is then transcribed to check for words lost at
   the end. `relaxed` can only end later than the clip, so it can't cut words off and costs +0.55 s.

**Why the setting can't fix TV bleed (from HA's segmenter code).** Once a command has started, silence only
counts while MicroVad's speech probability is ≤ 0.5. TV dialogue is speech, so the silence counter never runs
out and the turn ends at the **15 s timeout**. That matches the 13–14 s SQU-12 runs (C4, H2, H10). `aggressive`
only shortens the trailing silence once the room goes quiet. The replay shows how many TV clips end on timeout.
Fixes for TV bleed sit elsewhere: the bridge already ignores the TV part, and a directional mic (XVF3800) was
dropped for cost.

**Wake-word cutoff (moved from SQU-9).** Can't be tuned offline: micro_wake_word doesn't log its probabilities,
and the saved audio starts after the wake. The data so far: ~0.33 false wakes/day at 0.85 (SQU-9), 1 missed
wake in 30 in SQU-12 (H6, ~2 m with TV). Proposal: keep 0.85 and revisit only if misses go up at 3 m.

## Running it

1. Copy HA's audio, keeping mtimes (they match WAVs to runs). jarvis-node has an `ha` SSH alias. The HA
   SSH add-on has no SFTP, so stream it with tar:
   ```sh
   ssh jarvis-node 'cd /mnt/ai/apps/stt-bench/wav && ssh ha "tar -C /share -cf - assist_pipeline" | tar -xf -'
   ```
2. Start the run (a few hours, safe to restart; a config cut short is redone):
   ```sh
   ssh jarvis-node 'setsid nohup /mnt/ai/apps/stt-bench/repo/tools/stt_ab_run.sh > /mnt/ai/apps/stt-bench/run.log 2>&1 &'
   ```
   It runs the grid, then the eos replay, then `resolve`, then `report.md`. A model whose beam-1 p50 is over
   2.5 s skips its other configs: it can't meet the target.
3. **References.** SQU-12 runs get the phrase text. The other clips get large-v3's transcript. Where that
   disagrees with the live transcript (`CHECK`, 25 of 159), `resolve` lets the big models vote with no
   prompt (large-v3, large-v3-turbo, distil-large-v3, medium.en, distil-medium.en). 3 agreeing → `auto`,
   otherwise `-` and the clip is left out. To override a row by ear, set its `ref` and `check = hand`.
4. Put `report.md` under Results, pick the config, then (with Chris's OK) update `wyoming-whisper.service`
   (model, beam, prompt) and `select.bedroom_node_finished_speaking_detection` if the eos replay supports it.

The same bench, WAVs and refs are reused on the HA Pi 5 in SQU-19 (customer installs run STT on the HA box).

**Pick rule:** lowest WER with STT p90 ≤ ~1 s on jarvis-node. If two are within 1 point, take the faster one.
Hard WER and the commands decide ties, since those are what local intents act on.

## Results

Run 2026-12-21 on jarvis-node. 159 clips (2026-11-18 → 12-21, mostly ~1 m quiet, plus the 31-clip SQU-12 run at
~2 m with TV). References after `resolve`: 134 as drafted, 11 settled by the vote, 14 left out (`-`).
Full table: `jarvis-node:/mnt/ai/apps/stt-bench/report.md`. Rows that matter:

| Model | Beam | Prompt | WER % | WER < 8 s % | Hard WER % | Clips wrong % | STT p50 ms | p90 ms | max ms |
|---|---|---|---|---|---|---|---|---|---|
| medium.en | 1 | none | 4.5 | 3.9 | 9.0 | 12 | 2497 | 2822 | 3153 |
| small-int8 | 1 | current | 6.3 | 7.2 | 11.1 | 11 | 929 | 1074 | 1471 |
| small-int8 | 2 | short | 6.5 | 7.4 | 4.9 | 9 | 922 | 1062 | 1346 |
| **small-int8** | **2** | **current** (live) | 6.7 | 7.6 | 6.2 | 10 | 913 | 1069 | 1288 |
| small.en | 5 | ha | 7.1 | 7.4 | 6.9 | 14 | 1027 | 1183 | 1379 |
| small-int8 | 1 | ha | 8.3 | 8.4 | 9.7 | 12 | 958 | 1117 | 18999 |
| small-int8 | 1 | none | 11.8 | 8.0 | 9.7 | 15 | 910 | 1055 | 5634 |
| large-v3-turbo | 1 | none | 12.5 | 5.3 | 20.1 | 14 | 3777 | 4176 | 4920 |
| distil-small.en | 1 | none | 32.2 | 16.2 | 29.9 | 34 | 816 | 972 | 1064 |
| base.en | 1 | none | 24.6 | 16.4 | 39.6 | 28 | 349 | 407 | 3012 |
| tiny.en | 1 | none | 60.4 | 27.2 | 60.4 | 41 | 191 | 225 | 3409 |
| speech-to-phrase | - | - | 70.5 | 66.3 | 86.1 | 63 | 819 | 4015 | 12299 |

`short` = the live prompt plus the names it lacks: "Turn on the Table Lamp. Turn off the Bedside Light, Lamp,
Tree, Fan, TRON, Exit Sign, Ring Light, Foundry Chamber Light, Workstation."

**STT**
- **The live config is already the best option under ~1 s.** small-int8, beam 2, short prompt: 6.7 % WER,
  p90 1.07 s. Everything within the latency target is the same model, and the beam/prompt variants differ by
  a clip or two, which is noise on this set.
- medium.en is the only model that's clearly better (4.5 %), but at 2.5 s, 2.5× too slow. It is also one of
  the jury that settled 11 refs, which flatters it a little. distil-medium, distil-large-v3 and large-v3-turbo
  are slower still and no better. The distil models do badly on these short commands (32–35 %).
- **A prompt helps** (none → current: 11.8 → 6.3 % at beam 1). The long `ha` prompt (every exposed name) is
  no better and sometimes gets stuck repeating itself: 19 s and 25 s outliers on small, far worse on
  tiny/distil-small. A short, command-shaped prompt is the safe form. SQU-19 saw the same on the Pi.
- The SQU-12 mishears ("twenty" → "fifty", "humidity" → "humanity", "hot pink" → "top pink") are the same in
  every fast config, so no setting fixes them. They come from the audio: prototype mic at ~2 m with the TV on.
- Speech-to-Phrase: out. It returned nothing for 6 of the 10 SQU-12 commands, and heard "turn off" for
  "turn on" on C1.

**End of speech**
- The replay matches HA: with `default` it ends at the clip end or within 0.1 s of it on 136/159, within 0.4 s on 154/159.
- `aggressive` would answer 0.45 s sooner (median), but it cuts words off in 11/159 clips (7 %): not worth it.
- `relaxed` only adds 0.55 s of waiting. **Keep `default`.**
- TV bleed: once a command starts, HA only counts silence while the VAD's speech probability is ≤ 0.5. TV
  dialogue counts as speech, so the turn runs to the 15 s timeout (5 clips here, all ~15 s). No sensitivity
  setting changes that.

**Wake word:** can't be tuned offline (no probabilities logged, and the audio starts after the wake). Keep
0.85: ~0.33 false wakes/day (SQU-9), 1 missed in 30 at ~2 m with TV (SQU-12).

**Decision:** keep small-int8 / beam 2 / VAD filter / `default` / 0.85. Only change: the prompt → `short`
(adds Lamp, Tree, Foundry Chamber Light; same length class, no loops in 159 clips). For customer installs,
see SQU-19 below.

**Applied 2026-12-21:** `wyoming-whisper.service` on jarvis-node now uses the `short` prompt (backup
`wyoming-whisper.service.bak-squ14`). Checked live over Wyoming: C1, H1, H2, H4 clips transcribe exactly.

## SQU-19: STT on the HA box (Pi 5)

Can a customer with no second box run speech-to-text on the HA box itself? Same 159 clips and refs, replayed
from jarvis-node over Wyoming into the official add-ons on the HA Pi 5 (8 GB, SD card, HA OS), so latency is
the Pi's. `tools/stt_pi.py` (bench dir `jarvis-node:/mnt/ai/apps/stt-bench-pi/`, which links SQU-14's
`wav/`, `index.tsv`, `refs.tsv`, `prompt.txt`), `tools/tts_pi.py` for Piper. Run 2026-12-21.

| What | Setting |
|---|---|
| Whisper add-on 3.10.0 | host port 10300. `model: auto` on English = **Fluid Speech Pro** (`rhasspy/fluid-speech-pro-onnx-int8`, a parakeet fine-tune, sherpa-onnx). Takes no initial prompt |
| Speech-to-Phrase add-on 1.4.5 | host port 10301, trained from HA's exposed entities. Stopped after the bench |
| Not in any pipeline | Jarvis still uses Whisper on jarvis-node |

Scored against SQU-14's final refs (after `resolve`: 145 clips with a reference, 14 dropped).

### STT

ms = end of audio → transcript (HA streams audio while the user speaks, so this is the wait). Clips = 40 for
the Whisper rows on the Pi: they were too slow to run the whole set, so they got a 40-clip latency sample of
short clips.

| Host | Model | Beam | Prompt | Clips | WER % | WER < 8 s % | Hard WER % | STT p50 ms | p90 ms | max ms |
|---|---|---|---|---|---|---|---|---|---|---|
| jarvis-node | small-int8 | 2 | current (live) | 145 | 6.7 | 7.6 | 6.2 | 913 | 1069 | 1288 |
| jarvis-node | small-int8 | 1 | ha | 145 | 8.3 | 8.4 | 9.7 | 958 | 1117 | 18999 |
| **Pi 5** | **fluid-speech-pro** | - | none | 145 | 30.6 | 12.5 | 52.8 | **413** | **927** | 1972 |
| Pi 5 | small-int8 | 1 | none | 36 | 24.2 | 24.2 | 0.0 | 5233 | 5980 | 74336 |
| Pi 5 | base.en | 1 | none | 36 | 29.7 | 29.7 | 26.7 | 5675 | 8260 | 9365 |
| Pi 5 | kroko-streaming | - | none | 145 | 58.6 | 28.2 | 89.6 | 239 | 550 | 1136 |
| Pi 5 | speech-to-phrase | - | none | 145 | 70.5 | 66.3 | 86.1 | 1519 | 7037 | 21751 |
| Pi 5 | tiny.en | 1 | ha | 55 | 141.7 | 140.2 | 6.7 | 1544 | 73754 | 95977 |

- **Whisper on the Pi misses the target.** small-int8 and base.en take 5–6 s per command, and tiny.en with
  the `ha` prompt takes 1.6 s. With the prompt, 8 of 62 tiny.en clips (13 %) got stuck repeating the prompt's
  last sentence ("Good morning. Good morning. …") for 40–96 s. small-int8 without a prompt looped once too (74 s).
- **Fluid Speech Pro is the only model that fits.** 0.42 s p50, 0.96 s p90, 2.5× faster than jarvis-node's
  small-int8. On short clips its WER is 12.5 vs 7–8 %, and on names and numbers it's much worse
  (hard WER 53 vs 10 %): "TRON" → "Sean", "twenty percent" → "fifty percent", "Good night" → "Gene".
  It takes no prompt, so the home's names can't be fed to it. Its overall WER is high because it transcribes
  the TV after the command; Whisper drops that.
- Kroko streaming is faster still, but loses too much. Speech-to-Phrase is slower than FSP on the Pi and
  only knows the sentences it was trained on.

### What a mis-heard word costs (local intents)

Ref and transcript through HA's built-in intent matcher (`stt_pi.py intents`, debug command, nothing runs).
87 clips whose ref triggers a local action. *Missed* turns fall through to the Neural Core, which usually
still gets them right (slower). *Wrong* turns run a different local action.

| Host | Model | Prompt | Clips | Same action % | Wrong | Missed |
|---|---|---|---|---|---|---|
| jarvis-node | small-int8 b1 / b5 | ha | 87 | 95 | 0 | 4 |
| **Pi 5** | **fluid-speech-pro** | none | 87 | **80** | **0** | 17 |
| Pi 5 | small-int8 b1 | none | 29 | 90 | 0 | 3 |
| Pi 5 | kroko-streaming | none | 87 | 66 | 0 | 30 |
| Pi 5 | speech-to-phrase | none | 87 | 56 | 7 | 31 |

FSP's 17 misses: **7** are TV bleed (command + TV dialogue; the Neural Core already ignores the TV part), **~7** can be fixed with custom
sentences ("turn on **a** table lamp" ×3; bare "Morning." / "Night." / "The night" ×4), **~3** are real
mishears ("bloom", "Sean", "table van", "Gene").

### TTS (Piper add-on, already on the Pi)

Uncached synthesis through HA's TTS API (`tts_pi.py`, 5 runs each). The first byte arrives with the whole
file, so the speaker can't start before the sentence is fully synthesised.

| Voice | 19 chars ("Turned on the lamp.") | 64 chars | 117 chars |
|---|---|---|---|
| en_US-lessac-high (**Jarvis today**) | 730 ms | 2495 ms | 4607 ms |
| en_US-lessac-medium | 211 ms | 489 ms | 730 ms |

lessac-high is 5–6× slower and costs about 2–4 s on every Claude reply. The live pipeline already pays this
today: the runlog's `tts` stage reads ~1 ms because HA only hands out the URL there, and the synthesis happens
when the node fetches it.

### Memory (Pi 5, add-on stats)

| | RAM |
|---|---|
| Whisper add-on with FSP loaded | 1.15 GB |
| Piper | 0.50 GB |
| Claude Code CLI, per turn (spawned per request, ~4 s; measured on jarvis-node) | ~0.16 GB peak |
| HA box before the bench | 2.2 GB used of 7.9 GB |

### Recommendation

**Customer default (HA box does everything, decision 0007, accepted 2026-12-21):**

- STT: Whisper add-on with its defaults (`model: auto` → Fluid Speech Pro). No prompt, beam 0.
- TTS: Piper `en_US-lessac-medium` (not `-high`).
- Custom sentences for FSP's habits: "a" in place of "the", and bare "morning" / "night" for the routines.
  Ship them with the Neural Core add-on (SQU-18).
- Budget about 2 GB RAM for STT + TTS + Neural Core, so a 4 GB box or larger.

**Slower boxes (fallback):** not measured, no hardware here.

- **N100 / x86 mini PC:** faster than a Pi 5 per core, so same default.
- **Pi 4 / HA Green (4 GB):** FSP should still fit in RAM. Expect roughly 2–3× the Pi 5 latency, so about
  1 s p50 (estimate). If that's too slow, use HA Cloud STT (Nabu Casa, not measured: no subscription here).
  Speech-to-Phrase only if commands are all they need: it can't do Claude requests, and on these clips it ran
  a different action 7 times in 87.
- **2 GB boxes:** not supported with local STT; HA Cloud STT.

**Homelab (Jarvis):** prompted small-int8 on jarvis-node is still the most accurate (95 vs 80 % same action)
at 1.0 s, so Jarvis stays on it. Done 2026-12-21 (Chris):

- Jarvis TTS switched to `en_US-lessac-medium`.
- Speech-to-Phrase add-on uninstalled.
- Pi Whisper (FSP) added as `stt.faster_whisper` with a test pipeline **Jarvis (Pi STT)**, identical to Jarvis except
  for STT. Try it by setting `select.bedroom_node_assistant` to it; set it back to `Jarvis` to return.

**Still open:**

- Live STT/TTS times with the Neural Core add-on running on the Pi (SQU-18 isn't built yet).
- FSP on a Pi 4 or Green, if one turns up.

## Boosting the home's own names in Fluid Speech Pro (SQU-18, 2026-12-21)

**Doesn't work.** `tools/stt_hot.py` on jarvis-node, sherpa-onnx 2.0.4, the same int8 model as the Pi. 48 names taken
automatically from HA (exposed entities, aliases, areas). `decoy-4` adds 100 made-up names. Speed is not comparable
with the Pi.

All 145 clips (87 with a local action):

| Config | WER < 8 s % | Names inserted | Same action | Wrong |
|---|---|---|---|---|
| greedy (what the Whisper add-on does) | 12.7 | 0 | 78 % (68/87) | 0 |
| **beam search, 4 paths, no names** | **8.8** | 0 | **83 % (72/87)** | 0 |
| beam + boost 1 | 8.6 | 0 | 83 % (72/87) | 0 |
| beam + boost 2 | 9.8 | 0 | 82 % (71/87) | 0 |

The 130 clips under 8 s (79 with a local action):

| Config | WER % | Names heard | Names inserted | Same action |
|---|---|---|---|---|
| greedy | 12.7 | 57/65 | 0 | 82 % |
| beam | 8.8 | 56/65 | 0 | 85 % |
| boost 4 | 21.9 | 54/65 | 14 | 77 % |
| boost 4 + 100 decoys | 20.7 | 54/65 | 12 | 77 % |
| boost 8 | 218.6 | 52/65 | 373 | 9 % |

- No boost recovers a missed name, and strong ones insert names nobody said.
- Beam search is a small gain (4 more of 87, so a thin margin) at about 1.6x the decode time here. The Whisper add-on
  can't use it: 3.10.0 ignores `beam_size` for this model (`SherpaTranscriber` always decodes greedily).
- Upstream already biases Whisper and Qwen3-ASR with HA's names (`--hass-token`), but the add-on doesn't expose it, and
  Whisper is too slow on the Pi. Qwen3-ASR's speed on the Pi is unknown.

## SQU-21: Qwen3-ASR, and what a name prompt does (2026-12-23)

**Qwen3-ASR-1.7B with no name prompt is the only candidate that gets close to jarvis-node: 92 % same action, 0 wrong,
on the Pi too. It is too slow there: 2.0 s p50 against a 1.5 s target (Pi timing added 2026-12-25). The name prompt does
not help, and it makes Qwen recite the prompt.**

`tools/stt_qwen.py` on jarvis-node (bench dir `/mnt/ai/apps/stt-bench-qwen`), in-process with wyoming-faster-whisper's
own transcriber and name-prompt code, on the 145 SQU-14 clips (87 with a local action). Library 3.13.0 and 3.10.0:
**the Pi's Whisper add-on 3.10.0 is wyoming-faster-whisper 3.13.0** (the two version numbers are unrelated).
The prompts are built the way `--hass-token` builds them, from HA's exposed entities and areas, nothing hand-picked.

| Model | Name prompt | Same action | Wrong | Names inserted | Prompt recited (clips) | WER < 8 s % |
|---|---|---|---|---|---|---|
| Fluid Speech Pro, greedy (today; 80 % measured on the Pi) | - | 78 % (68/87) | 0 | 0 | 0 | 12.7 |
| Fluid Speech Pro, beam 4 | - | 83 % (72/87) | 0 | 0 | 0 | 8.8 |
| Qwen3-ASR 0.6B | none | 83 % (72/87) | 0 | 0 | 0 | 14.5 |
| Qwen3-ASR 0.6B | this home | 83 % (72/87) | 0 | 360 | 9 | 135 |
| Qwen3-ASR 0.6B | this home + 100 made-up | 80 % (70/87) | 0 | 488 | 8 | 121 |
| Qwen3-ASR 0.6B | a made-up home only | 79 % (69/87) | 0 | 298 | 6 | 57 |
| **Qwen3-ASR 1.7B** | **none** | **92 % (80/87)** | 0 | 0 | 1 | 11.9 |
| Qwen3-ASR 1.7B | this home | 94 % (82/87) | 0 | 165 | 4 | 79 |
| Qwen3-ASR 1.7B | this home + 100 made-up | 94 % (82/87) | 0 | 44 | 3 | 28 |
| Qwen3-ASR 1.7B | a made-up home only | 93 % (81/87) | 0 | 160 | 6 | 69 |

(3.10.0 runs shown. 3.13.0 ran 0.6B only: 84 / 83 / 80 / 79 %, 9–11 of 145 transcripts worded differently, same
prompt-reciting. The `+100 made-up` prompt has a raised 900-token budget; the others use the default 200.)

- **Recited prompt:** on some clips with TV speech or trailing noise Qwen outputs the whole name list after, or instead
  of, what was said. No wrong action came of it here, but the Neural Core would be handed that text.
- The 1.7B prompt's 2-clip gain also appears with a made-up home's names (93 %), so it is not from knowing the names.
- "Wrong" counts the 87 clips with a local action. On the other 58, each config triggers one or two actions; for the
  no-prompt configs they are a clip with an empty ref that all models hear as "Good morning", and one ref that says "a table lamp".

**Names no home here has.** 40 made-up devices ("Aqara Pendant", "Nursery Blinds"), one command each, spoken by four
Piper voices. Clean synthetic speech and 40 clips, so differences of 2–3 are noise.

| Model | Prompt: none | that home's names | names with none of them |
|---|---|---|---|
| Qwen3-ASR 0.6B, names right of 40 | 29 | 37 | 34 |
| Qwen3-ASR 1.7B, names right of 40 | 32 | 34 | 36 |
| Fluid Speech Pro, names right of 40 | 29 | - | - |

A list with none of the home's names helps almost as much (it shares words like "Pendant", "Porch", "Ecobee"), so this
is mostly general vocabulary, not the names. On unfamiliar names, Qwen 1.7B without a prompt is only a little ahead of
Fluid Speech Pro (32 vs 29): **its 92 % on the real clips is evidence about this home's kind of names, not every home's.**

### Speed and accuracy on the Pi 5 (measured 2026-12-25)

A temporary local app, `tools/stt_pi_app/`, on the official Whisper app image (3.10.0), timing the server's own
transcriber classes on the same 145 clips (633 s of audio), 4 threads, no prompt, one model at a time, niced. Time =
audio file in to text out. The live apps, including Whisper with Fluid Speech Pro loaded, kept running. Chris approved
the install; the app, its image, models and the copied recordings were removed afterwards.

| | Fluid Speech Pro (greedy) | Qwen3-ASR 0.6B | Qwen3-ASR 1.7B |
|---|---|---|---|
| p50 / p90, all 145 clips | 0.45 / 1.02 s | 1.09 / 2.16 s | **1.99 / 3.93 s** |
| p50 / p90, 130 clips under 8 s | 0.43 / 0.70 s | 1.04 / 1.60 s | 1.95 / 2.98 s |
| p50 / p90, 99 clips under 4 s | 0.39 / 0.49 s | 0.93 / 1.22 s | 1.67 / 2.23 s |
| Slowest clip | 2.1 s | 6.2 s | 37 s |
| Real-time factor (total decode / total audio) | 0.13 | 0.30 | 0.59 |
| Model load | 11.7 s | 7.3 s | 30.1 s |
| Peak RAM (process) | 1.18 GB | 1.58 GB | 2.58 GB |
| Lowest free RAM on the box | 3.6 GB | 3.3 GB | 2.4 GB |
| Hottest | 74 C | 77 C | over 82 C |
| Same action / wrong (87 clips) | 80 % (70) / 0 | 84 % (73) / 0 | **92 % (80) / 0** |
| Words differ from jarvis-node, same library (of 145) | 5 | 9 | 9 |
| Clips whose local action differs from jarvis-node | 2 | 1 | 2 |

- **1.7B misses the 1.5 s p50 target**, also on the short commands.
- **Heat:** decoding back to back, 1.7B passed 82 C after 119 clips and the test's watchdog stopped it. The other 26
  clips, the load time and the peak RAM come from a second start after cooling (55 C). The CPU stayed at 2.4 GHz at
  the 10th percentile wherever it was recorded, which does not include the 119-clip run. No undervoltage. Single
  commands would heat the box far less.
- **RAM:** nothing ran short, but the Pi had 0.5 GB in swap afterwards (none before). The app config has no memory
  limit; the watchdog would have stopped below 1.2 GB free.
- HA's API answered throughout (checked every 10 s, slowest reply 1.1 s).
- jarvis-node reference: Fluid Speech Pro greedy 68/87; Qwen with library 3.13.0 73/87 (0.6B) and 79/87 (1.7B), with
  3.10.0 72/87 and 80/87. Accuracy carries over to the Pi to within 2 clips.
- Fluid Speech Pro with beam search was not timed on the Pi: **estimate** 0.8 s p50, from the jarvis-node ratio
  (215 to 428 ms, 4 threads).
- Streaming (`--qwen3-asr-streaming`) and `--vad-clip` were not tested. Upstream reports that they cut the wait after
  the user stops speaking; whether that brings 1.7B under 1.5 s on a Pi is unknown.

To repeat: copy `tools/stt_pi_app/` to `/addons/squ21_stt_test/` on the HA box, put `manifest.json`
(`[{"wav": name, "dur": seconds}]`) and `wav/` in `/share/squ21/`, then `ha store reload`, install and start
`local_squ21_stt_test`, read its log, uninstall it and delete both folders.

### Upstream draft: `beam_size` for Fluid Speech Pro (not posted, needs Chris's OK)

Repo `rhasspy/wyoming-faster-whisper`. Still true in 3.13.0; no existing issue or PR found by searching "beam".

> **sherpa: `--beam-size` is ignored for offline (non-streaming) models**
>
> `SherpaStreamingTranscriber` passes `decoding_method` and `max_active_paths` from `beam_size`, but
> `SherpaTranscriber` (Fluid Speech Pro, the `auto` default for English and others) is built without them, so it
> always decodes greedily. `--beam-size` and the Home Assistant app's "Beam size" option silently do nothing.
>
> On 145 recorded voice commands from one home (int8 model, sherpa-onnx 2.0.4), beam 4 lowered word error rate on
> clips under 8 s from 12.7 % to 8.8 %, and 72 instead of 68 of 87 commands matched the right intent. Decode time
> roughly doubled (p50 215 → 428 ms, i9-9900K, 4 threads). Beam search was not timed on a Pi.
>
> The fix passes `beam_size` to the constructor, as the streaming class does. Note that `--beam-size 0` (auto) resolves
> to 5 on x86 and 1 on ARM, so this would turn beam search on by default on x86. If that is unwanted, beam search
> could require an explicit `--beam-size`.

Patch (against 3.13.0; checked by loading the patched `SherpaTranscriber` with beam 1 and 4: 8 of 130 transcripts
differ; upstream's tests not run):

```diff
--- a/wyoming_faster_whisper/sherpa_handler.py
+++ b/wyoming_faster_whisper/sherpa_handler.py
@@ -309,12 +309,18 @@
         cpu_threads: int = 4,
         device: str = "cpu",
         revision: Optional[str] = None,
+        beam_size: int = 1,
     ) -> None:
         """Initialize model."""
         model_dir = _ensure_model(model_id, cache_dir, local_files_only, revision)
         provider = _resolve_provider(device)
         prefer_int8 = provider == "cpu"
 
+        # As in SherpaStreamingTranscriber: a beam size > 1 enables beam search.
+        # The decoding method is fixed when the recognizer is created, so the
+        # beam_size argument of transcribe() cannot change it.
+        decoding_method = "modified_beam_search" if beam_size > 1 else "greedy_search"
+
         # Load model. Locate the files by prefix so that both the int8-only
         # releases and model directories that ship an fp32 graph work.
         self.recognizer = so.OfflineRecognizer.from_transducer(
@@ -325,6 +331,8 @@
             tokens=f"{model_dir}/tokens.txt",
             provider=sherpa_session_provider(provider),
             model_type="nemo_transducer",
+            decoding_method=decoding_method,
+            max_active_paths=max(beam_size, 1),
         )
 
         # Prime model so that the first transcription will be fast
--- a/wyoming_faster_whisper/models.py
+++ b/wyoming_faster_whisper/models.py
@@ -353,6 +353,7 @@
                 self.download_dir,
                 local_files_only=local_files_only,
                 cpu_threads=self.cpu_threads,
+                beam_size=self.beam_size,
                 device=self.device,
                 revision=FLUID_REVISION if model == FLUID_MODEL else None,
             )
```
