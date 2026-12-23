# 0007 — Speech-to-text on the HA box: Fluid Speech Pro, not Whisper (2026-12-21)

**Decision (Chris, 2026-12-21).** A customer's HA box runs STT and TTS itself, with the official
add-ons. STT is the Whisper add-on with its defaults, which on English loads **Fluid Speech Pro** (a parakeet
fine-tune on sherpa-onnx). TTS is Piper with `en_US-lessac-medium`. This closes the "STT on the HA box" open
item in decision 0006: everything can live on the HA box, on a 4 GB+ box.

**Why (SQU-19, `bringup/stt-ab.md`).** Measured on the HA Pi 5:

| | Pi 5 | Target |
|---|---|---|
| FSP STT p50 / p90 | 0.41 s / 0.93 s | p50 ≤ 1.5 s |
| Whisper small-int8 / base.en / tiny.en | 5.3 s / 5.7 s / 1.6 s p50 | misses |
| Same local action as the ref (FSP vs jarvis-node prompted small-int8) | 80 % vs 95 % (0 wrong actions either way) | no worse than jarvis-node: **missed** |
| Piper medium vs high, 64-char sentence | 0.49 s vs 2.5 s | |
| Extra RAM (FSP + Piper + Claude Code) | ~1.8 GB | |

FSP misses the accuracy target. It takes no initial prompt, so it gets names and numbers wrong more often.
Most of its misses either fall through to the Neural Core (TV bleed) or can be fixed with custom sentences;
about 3 in 87 are real mishears; it never ran a wrong local action. Whisper on the Pi is 5× too slow, so FSP is the only local option.

**Alternatives rejected.**

| Option | Why not |
|---|---|
| Whisper add-on on the Pi (any size) | 1.6–5.7 s p50; with the home-names prompt it loops for up to 96 s on 13 % of clips |
| Speech-to-Phrase | Commands only (no Claude requests); 56 % same action, 7 wrong actions in 87 |
| Kroko streaming (Whisper add-on `sherpa_streaming`) | 0.24 s but 66 % same action |
| A second box for STT (jarvis-node today) | What 0006 set out to avoid |
| HA Cloud STT as the default | A subscription per customer; kept as the fallback for slow boxes. Not measured |

**Live times** with the Neural Core add-on running (SQU-18, 7 voice turns): STT median 0.42 s, max 0.57 s
([`bringup/neural-core-addon.md`](../../bringup/neural-core-addon.md)).

**Open.** Pi 4 / HA Green latency. The custom sentences for FSP ship with the SQU-18 add-on.

**Hardware impact.** None.

## Proposed update (SQU-21, 2026-12-23): not accepted, Chris decides

The decision above stands until then. Numbers: [`bringup/stt-ab.md`](../../bringup/stt-ab.md), SQU-21.

1. **No name prompt on the customer box, with any model.** It did not improve same-action on 0.6B, gave 1.7B 2 clips
   that made-up names gave too, and made Qwen recite the list on up to 9 of 145 clips.
2. **Keep Fluid Speech Pro for now.** Qwen3-ASR 0.6B is no better than Fluid Speech Pro with beam search (83 %), and
   the add-on cannot run either of the Qwen models today.
3. **Time Qwen3-ASR 1.7B and 0.6B on the Pi 5** with a throwaway local app (official image, one extra option value).
   1.7B is the only candidate near jarvis-node (92 % vs 95 %, 0 wrong), but is estimated at ~1.8 s p50 against a
   1.5 s target, and 2.5 GB RAM. If it is too slow, stay on Fluid Speech Pro.
4. **Offer the `beam_size` fix upstream** (draft in `stt-ab.md`). It is worth 4 clips in 87 at about twice the
   decode time.
