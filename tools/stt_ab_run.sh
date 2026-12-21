#!/usr/bin/env bash
# SQU-14: full offline STT / end-of-speech A/B on jarvis-node. Run after HA's WAVs are in $BENCH/wav.
#   ssh jarvis-node 'nohup /mnt/ai/apps/stt-bench/repo/tools/stt_ab_run.sh > /mnt/ai/apps/stt-bench/run.log 2>&1 &'
# Takes a few hours (the grid is ~50 configs over every clip). Safe to re-run: finished configs are skipped.
# The report reads refs.tsv each time, so after correcting refs only the last line needs re-running.
set -euo pipefail
export BENCH=${BENCH:-/mnt/ai/apps/stt-bench}
cd "$BENCH"
S="venv/bin/python repo/tools/stt_ab.py"

cp /mnt/ai/apps/neural-runlog/runs.jsonl runs.jsonl
$S index
[[ -s prompt.txt ]] || $S prompt > prompt.txt
[[ -s refs.tsv ]] || $S refs                    # never overwrite hand-corrected refs
if ! grep -q speech-to-phrase results.jsonl 2>/dev/null; then
  docker start stp-bench >/dev/null && sleep 30   # retrains on start
  $S stp
  docker stop stp-bench >/dev/null
fi
$S run                                         # grid first: eos would skew its latency
$S eos
$S resolve
$S report > report.md
echo "done: $BENCH/report.md"
