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

Pending: needs step 1.
