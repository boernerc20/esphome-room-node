"""SQU-19: the SQU-14 clips through STT running on the HA box (Pi 5), over Wyoming.

Runs on jarvis-node in the stt-bench venv, against the official Whisper and Speech-to-Phrase add-ons on the HA
box with their Wyoming ports mapped to the host (Whisper 10300, Speech-to-Phrase 10301). Same WAVs, index and
refs as SQU-14: BENCH_PI (default /mnt/ai/apps/stt-bench-pi) links them from stt-bench, so refs that SQU-14
settles later are picked up. Latency is measured on the HA box, the way the pipeline would see it.

  python3 stt_pi.py setup                    # link wav/, index.tsv, refs.tsv, prompt.txt from stt-bench
  python3 stt_pi.py grid                     # every config in CONFIGS: set add-on options, restart, replay
  python3 stt_pi.py grid --only fsp,kroko    # some of them
  python3 stt_pi.py stp                      # Speech-to-Phrase add-on
  python3 stt_pi.py report > report.md
  python3 stt_pi.py intents >> report.md      # does the transcript still trigger the same local action?

`grid` sets the Whisper add-on's options through HA's websocket (supervisor/api, needs an admin token), so it
runs unattended. Configs already in results.jsonl are skipped. ms = AudioStop → Transcript, which is the part
of STT the pipeline waits for (HA streams the audio while the user speaks); total_ms includes the upload.
"""
import argparse, asyncio, json, os, sys, time
from pathlib import Path

PI = Path(os.environ.get("BENCH_PI", "/mnt/ai/apps/stt-bench-pi"))
SRC = Path(os.environ.get("BENCH", "/mnt/ai/apps/stt-bench"))
os.environ["BENCH"] = str(PI)
sys.path.insert(0, str(Path(__file__).parent))
import stt_ab  # noqa: E402  (reads BENCH at import)
from stt_ab import clips, edits, pct, read_tsv, wav_pcm, words  # noqa: E402

HOST = os.environ.get("HA_HOST", "192.168.1.138")
ADDON = "core_whisper"
BASE = {"language": "en", "custom_model_type": "faster-whisper", "whisper_task": "transcribe", "vad_clip": False,
        "local_files_only": False, "debug_logging": False, "sherpa_streaming": False}
FW = {"stt_library": "faster-whisper"}
# label: (model, beam, prompt name, add-on options). Beam 0 = not a beam-search model.
CONFIGS = {
    "fsp":                  ("fluid-speech-pro", 0, "none", {"model": "auto", "stt_library": "auto", "beam_size": 0}),
    "kroko":                ("kroko-streaming", 0, "none", {"model": "auto", "stt_library": "auto", "beam_size": 0,
                                                            "sherpa_streaming": True}),
    "tiny.en-1-ha":         ("tiny.en", 1, "ha", {**FW, "model": "tiny.en", "beam_size": 1}),
    "base.en-1-ha":         ("base.en", 1, "ha", {**FW, "model": "base.en", "beam_size": 1}),
    "base.en-2-ha":         ("base.en", 2, "ha", {**FW, "model": "base.en", "beam_size": 2}),
    "distil-small.en-1-ha": ("distil-small.en", 1, "ha", {**FW, "model": "distil-small.en", "beam_size": 1}),
    "distil-small.en-2-ha": ("distil-small.en", 2, "ha", {**FW, "model": "distil-small.en", "beam_size": 2}),
    "small-int8-1-ha":      ("small-int8", 1, "ha", {**FW, "model": "small-int8", "beam_size": 1}),
    "base.en-1-none":       ("base.en", 1, "none", {**FW, "model": "base.en", "beam_size": 1}),
    "small-int8-1-none":    ("small-int8", 1, "none", {**FW, "model": "small-int8", "beam_size": 1}),
    "small-int8-2-ha":      ("small-int8", 2, "ha", {**FW, "model": "small-int8", "beam_size": 2}),
}
# jarvis-node rows from SQU-14's results.jsonl shown next to the Pi for comparison: production, and the same
# models with the `ha` prompt.
JARVIS = [("small-int8", 2, "current"), ("small-int8", 1, "ha"), ("small-int8", 5, "ha"), ("base.en", 1, "ha"),
          ("distil-small.en", 1, "ha"), ("speech-to-phrase", 0, "none")]


def cmd_setup(a):
    PI.mkdir(exist_ok=True)
    for n in ("wav", "index.tsv", "refs.tsv", "prompt.txt"):
        if not (PI / n).exists():
            (PI / n).symlink_to(SRC / n)
    print(f"{PI}: linked to {SRC}", file=sys.stderr)


async def transcribe(uri, pcm):
    from wyoming.asr import Transcribe, Transcript
    from wyoming.audio import AudioChunk, AudioStart, AudioStop
    from wyoming.client import AsyncTcpClient
    host, port = uri.rsplit(":", 1)
    async with AsyncTcpClient(host, int(port)) as c:
        t0 = time.perf_counter()
        await c.write_event(Transcribe(language="en").event())
        await c.write_event(AudioStart(rate=16000, width=2, channels=1).event())
        for i in range(0, len(pcm), 2048):
            await c.write_event(AudioChunk(rate=16000, width=2, channels=1, audio=pcm[i:i + 2048]).event())
        t1 = time.perf_counter()
        await c.write_event(AudioStop().event())
        while (ev := await c.read_event()) and not Transcript.is_type(ev.type):
            pass
        t2 = time.perf_counter()
        return Transcript.from_event(ev).text, round((t2 - t1) * 1000), round((t2 - t0) * 1000)


def done():
    res = PI / "results.jsonl"
    return {(j["model"], j["beam"], j["prompt"]) for j in map(json.loads, res.open())} if res.exists() else set()


def replay(uri, model, beam, pname, short=False, limit=0):
    # --short: only clips under 8 s (the commands). Whisper on the Pi is slow enough that the long TV-held
    # turns cost most of the run time; the report's "< 8 s" column stays comparable.
    rows = [(r, ref) for r, ref in clips(need_ref=True) if not short or float(r["dur"]) < 8]
    rows = rows[:limit] if limit else rows
    with (PI / "results.jsonl").open("a") as f:
        for r, _ in rows:
            text, ms, total = asyncio.run(transcribe(uri, wav_pcm(PI / "wav" / r["wav"])))
            f.write(json.dumps({"model": model, "beam": beam, "prompt": pname, "wav": r["wav"],
                                "dur": float(r["dur"]), "ms": ms, "total_ms": total, "text": text,
                                "host": "pi5"}) + "\n")
    print(f"{model} beam {beam} prompt {pname}: {len(rows)} clips", file=sys.stderr)


def wait_ready(uri, timeout=1800):
    """After a restart the add-on downloads the model; poll with a short clip until it answers. The first
    answer is the warm-up and is not logged."""
    pcm = wav_pcm(PI / "wav" / next(clips(need_ref=True))[0]["wav"])
    t = time.time()
    while time.time() - t < timeout:
        try:
            asyncio.run(asyncio.wait_for(transcribe(uri, pcm), 120))
            return
        except Exception:
            time.sleep(10)
    raise SystemExit(f"{uri} not ready after {timeout} s")


def cmd_grid(a):
    have = done()
    prompt = (PI / "prompt.txt").read_text().strip()
    for label in (a.only.split(",") if a.only else CONFIGS):
        model, beam, pname, opts = CONFIGS[label]
        if (model, beam, pname) in have:
            continue
        options = {**BASE, **opts}
        if pname == "ha":
            options["initial_prompt"] = prompt
        asyncio.run(stt_ab._ha([
            {"type": "supervisor/api", "endpoint": f"/addons/{ADDON}/options", "method": "post",
             "data": {"options": options}},
            {"type": "supervisor/api", "endpoint": f"/addons/{ADDON}/restart", "method": "post", "timeout": None}]))
        time.sleep(5)
        wait_ready(a.uri)
        replay(a.uri, model, beam, pname, a.short, a.limit)


def cmd_stp(a):
    if ("speech-to-phrase", 0, "none") in done():
        return print("speech-to-phrase already in results.jsonl", file=sys.stderr)
    wait_ready(a.uri)
    replay(a.uri, "speech-to-phrase", 0, "none")


def scored():
    """Reference rows, clip subsets and results by (host, model, beam, prompt), Pi rows plus the JARVIS rows."""
    refs = {r["wav"]: r for r in read_tsv("refs.tsv")}
    keep = {w for w, r in refs.items() if r["ref"] not in (None, "-")}
    by = {}
    for host, path in (("Pi 5", PI / "results.jsonl"), ("jarvis-node", SRC / "results.jsonl")):
        for j in map(json.loads, path.open()) if path.exists() else []:
            k = (j["model"], j["beam"], j["prompt"])
            if j["wav"] in keep and (host == "Pi 5" or k in JARVIS):
                by.setdefault((host,) + k, []).append(j)
    return refs, keep, by


def cmd_report(a):
    refs, keep, by = scored()
    hard = {w for w in keep if stt_ab.HARD.search(" ".join(words(refs[w]["ref"])))}
    cmds = {w for w in keep if refs[w]["phrase"].startswith("C")}
    short = {r["wav"] for r in read_tsv("index.tsv") if float(r["dur"]) < 8}

    def wer(rows, sub=None):
        e = n = 0
        for j in rows:
            if sub is None or j["wav"] in sub:
                de, dn = edits(refs[j["wav"]]["ref"], j["text"])
                e, n = e + de, n + dn
        return 100 * e / n if n else float("nan")

    print(f"Clips with a reference: {len(keep)} ({len(hard)} hard, {len(cmds)} SQU-12 commands). "
          f"Pi 5 = HA box, official add-ons over Wyoming, ms = end of audio → transcript. "
          f"jarvis-node = SQU-14 rows, in-process.\n")
    print("| Host | Model | Beam | Prompt | Clips | WER % | WER < 8 s % | Hard WER % | Commands WER % | STT p50 ms | p90 ms | max ms |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for (host, model, beam, pname), rows in sorted(by.items(), key=lambda kv: wer(kv[1])):
        ms = [j["ms"] for j in rows]
        print(f"| {host} | {model} | {beam or '-'} | {pname} | {len(rows)} | {wer(rows):.1f} | {wer(rows, short):.1f} | "
              f"{wer(rows, hard):.1f} | {wer(rows, cmds):.1f} | {pct(ms, .5)} | {pct(ms, .9)} | {max(ms)} |")


def cmd_intents(a):
    """What a mis-heard word costs: the ref and each transcript through HA's built-in intent matcher (the debug
    command matches without executing). Only clips whose ref matches a local intent count. same = same intent
    and targets; wrong = a different local action (the bad case); missed = no local match, so the turn falls
    through to the Neural Core, which may still get it right."""
    refs, keep, by = scored()

    def match(texts):
        texts = sorted(set(texts))
        out = {}
        for i in range(0, len(texts), 50):
            chunk = texts[i:i + 50]
            res, = asyncio.run(stt_ab._ha([{"type": "conversation/agent/homeassistant/debug",
                                             "sentences": chunk, "language": "en"}]))
            for t, r in zip(chunk, res["results"]):
                # A sentence trigger (automation) has no intent; its template is the action.
                out[t] = r and r.get("match") and ((r.get("intent") or {}).get("name") or r.get("sentence_template"),
                                                   tuple(sorted(r.get("targets") or {})))
        return out

    texts = [refs[w]["ref"] for w in keep] + [j["text"] for rows in by.values() for j in rows]
    m = match([t for t in texts if t.strip()])
    local = {w for w in keep if m.get(refs[w]["ref"])}
    print(f"Clips whose reference matches a local intent: {len(local)}.\n")
    print("| Host | Model | Beam | Prompt | Clips | Same action % | Wrong action | Missed (→ Neural Core) |")
    print("|---|---|---|---|---|---|---|---|")
    for (host, model, beam, pname), rows in sorted(by.items()):
        rows = [j for j in rows if j["wav"] in local]
        if not rows:
            continue
        same = wrong = miss = 0
        for j in rows:
            got, want = m.get(j["text"]), m[refs[j["wav"]]["ref"]]
            same, wrong, miss = same + (got == want), wrong + bool(got and got != want), miss + (not got)
        print(f"| {host} | {model} | {beam or '-'} | {pname} | {len(rows)} | {100 * same / len(rows):.0f} | {wrong} | {miss} |")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup")
    s = sub.add_parser("grid"); s.add_argument("--uri", default=f"{HOST}:10300"); s.add_argument("--only")
    s.add_argument("--short", action="store_true")
    s.add_argument("--limit", type=int, default=0, help="first N clips only: a latency sample")
    s = sub.add_parser("stp"); s.add_argument("--uri", default=f"{HOST}:10301")
    sub.add_parser("report")
    sub.add_parser("intents")
    a = ap.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
