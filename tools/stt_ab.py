"""SQU-14: offline STT and end-of-speech A/B on the audio HA already saved.

Runs on jarvis-node in its own venv (faster-whisper 1.2.1, ctranslate2 4.8.1, the same versions as the
wyoming-whisper service; pymicro-vad 1.0.1 as HA pins it; websockets, wyoming), so latency is measured on the CPU that serves
the Jarvis pipeline. Works in BENCH (default /mnt/ai/apps/stt-bench):

  wav/      copy of HA's /share/assist_pipeline (keep mtimes: the run match uses them)
  runs.jsonl                 neural-runlog output
  index.tsv                  wav ↔ run, written by `index`
  refs.tsv                   reference transcripts, drafted by `refs`, corrected by hand (column `ref`)
  results.jsonl              one line per (config, clip), appended by `run`
  eos.jsonl                  end-of-speech replay, written by `eos`

  python3 stt_ab.py index
  python3 stt_ab.py prompt > prompt.txt            # initial prompt from HA's exposed entities and areas
  python3 stt_ab.py refs                           # large-v3 beam 5 draft; SQU-12 phrases filled in
  python3 stt_ab.py run --models small-int8,distil-small.en --beams 1,5 --prompts none,current,ha
  python3 stt_ab.py stp [--uri 127.0.0.1:10301]    # Speech-to-Phrase on the same clips
  python3 stt_ab.py eos [--model small-int8]
  python3 stt_ab.py resolve                        # settle CHECK refs by a vote of the big models
  python3 stt_ab.py report > report.md

Configs already in results.jsonl are skipped, so `run` can be stopped and restarted.
"""
import argparse, csv, json, os, re, statistics, sys, time, wave
from datetime import datetime, timedelta, timezone
from pathlib import Path

BENCH = Path(os.environ.get("BENCH", "/mnt/ai/apps/stt-bench"))
MODELS_DIR = os.environ.get("MODELS_DIR", "/mnt/ai/models/whisper")
THREADS = int(os.environ.get("THREADS", "8"))  # wyoming-whisper.service: OMP_NUM_THREADS=8
# The prompt wyoming-whisper.service used until 2026-12-21 (`current` in the results).
CURRENT_PROMPT = ("Turn on the Table Lamp. Turn off the Bedside Light, Desk Lights, Fan, TRON, Exit Sign, "
                  "Ring Light, Workstation.")
# Live since 2026-12-21 (SQU-14): `current` plus the names it lacked.
SHORT_PROMPT = ("Turn on the Table Lamp. Turn off the Bedside Light, Lamp, Tree, Fan, TRON, Exit Sign, Ring Light, "
                "Foundry Chamber Light, Workstation.")
ALIAS = {"small-int8": "rhasspy/faster-whisper-small-int8"}  # what wyoming-faster-whisper loads
# SQU-12 acceptance run, ~2 m with the TV on (bringup/voice-accuracy.md). UTC.
TV_RUN = ("2026-12-21T02:09", "2026-12-21T02:22")
HARD = re.compile(r"\b(tron|tree|exit sign|foundry|chamber|ring light|percent|\d+|twenty|fifty|seven|thirty"
                  r"|hot pink|bedside|desk lights|workstation|vacuum|nozzle|humidity)\b")
SENS = {"aggressive": 0.25, "default": 0.7, "relaxed": 1.25}  # VadSensitivity.to_seconds


def norm(s):
    s = (s or "").lower().replace("%", " percent")
    return re.sub(r"[^a-z0-9' ]", " ", s).split()


NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
       "8": "eight", "9": "nine", "10": "ten", "20": "twenty", "30": "thirty", "50": "fifty", "100": "hundred"}
CONTR = {"what's": ["what", "is"], "it's": ["it", "is"], "i'm": ["i", "am"], "don't": ["do", "not"],
         "goodnight": ["good", "night"], "3d": ["three", "d"]}
# No-prompt runs of these vote on refs.tsv rows marked CHECK (`stt_ab.py resolve`).
JURY = ["large-v3", "large-v3-turbo", "distil-large-v3", "medium.en", "distil-medium.en"]


def words(s):
    """Normalise for WER: case, punctuation, contractions and the few numbers the phrases use."""
    out = []
    for w in norm(s):
        w = w.strip("'")
        if w in CONTR:
            out += CONTR[w]
        elif re.fullmatch(r"\d+", w):
            out.append(NUM.get(w, w))
        elif w:
            out.append(w)
    return out


def edits(ref, hyp):
    r, h = words(ref), words(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
    return d[len(h)], len(r)


def wav_pcm(path):
    with wave.open(str(path)) as w:
        assert w.getframerate() == 16000 and w.getsampwidth() == 2 and w.getnchannels() == 1, path
        return w.readframes(w.getnframes())


def pcm_float(pcm):
    import numpy as np
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def read_tsv(name):
    p = BENCH / name
    return list(csv.DictReader(p.open(), delimiter="\t")) if p.exists() else []


def write_tsv(name, rows, cols):
    with (BENCH / name).open("w", newline="") as f:
        w = csv.DictWriter(f, cols, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# ---------------------------------------------------------------- index

def cmd_index(a):
    runs = [json.loads(l) for l in (BENCH / "runs.jsonl").open()]
    for r in runs:
        r["_t"] = datetime.fromisoformat(r["ts"])
    wavs = sorted((BENCH / "wav").rglob("01_stt*.wav"), key=lambda p: p.stat().st_mtime)
    used, rows = set(), []
    for p in wavs:
        end = datetime.fromtimestamp(p.stat().st_mtime, timezone.utc)
        # The file closes at stt-end. The run started before that, on wake, at most the 15 s VAD timeout + slack.
        cand = [r for r in runs if r["run_id"] not in used and timedelta(0) <= end - r["_t"] <= timedelta(seconds=25)]
        r = max(cand, key=lambda r: r["_t"]) if cand else None
        if r:
            used.add(r["run_id"])
        dur = len(wav_pcm(p)) / 32000
        rows.append({"wav": str(p.relative_to(BENCH / "wav")), "end": end.isoformat(timespec="seconds"),
                     "dur": f"{dur:.2f}", "run_id": r and r["run_id"], "ts": r and r["ts"],
                     "heard": r and r.get("heard"), "prod_stt_ms": r and r.get("ms", {}).get("stt")})
    write_tsv("index.tsv", rows, ["wav", "end", "dur", "run_id", "ts", "heard", "prod_stt_ms"])
    n = sum(1 for r in rows if r["run_id"])
    print(f"{len(rows)} wavs, {n} matched to a run, {len(runs) - n} runs without audio", file=sys.stderr)


# ---------------------------------------------------------------- prompt

async def _ha(msgs):
    import websockets
    url = os.environ.get("HA_URL", "ws://192.168.1.138:8123/api/websocket")
    token = Path(os.environ.get("HA_TOKEN_FILE", "/mnt/ai/apps/neural-runlog/ha.token")).read_text().strip()
    async with websockets.connect(url, max_size=None) as ws:
        await ws.recv()
        await ws.send(json.dumps({"type": "auth", "access_token": token}))
        assert json.loads(await ws.recv())["type"] == "auth_ok"
        out = []
        for i, m in enumerate(msgs, 1):
            await ws.send(json.dumps({"id": i, **m}))
            while True:
                r = json.loads(await ws.recv())
                if r.get("id") == i:
                    assert r.get("success"), r
                    out.append(r["result"])
                    break
        return out


def cmd_prompt(a):
    import asyncio
    exposed, ents, areas, states = asyncio.run(_ha([
        {"type": "homeassistant/expose_entity/list"}, {"type": "config/entity_registry/list"},
        {"type": "config/area_registry/list"}, {"type": "get_states"}]))
    on = sorted(e for e, v in exposed["exposed_entities"].items() if v.get("conversation"))
    keep = ("light.", "switch.", "fan.", "cover.", "lock.", "climate.", "vacuum.", "media_player.")
    on = [e for e in on if e.startswith(keep)]
    full, = asyncio.run(_ha([{"type": "config/entity_registry/get_entries", "entity_ids": on}]))
    st = {s["entity_id"]: s for s in states}
    names = set()
    for e in on:
        al = [x for x in (full.get(e) or {}).get("aliases") or [] if x]
        for n in al + [st.get(e, {}).get("attributes", {}).get("friendly_name") or ""]:
            n = re.sub(r"^the ", "", re.sub(r"\s+", " ", n).strip(), flags=re.I)
            # Skip doubled device+entity names ("Exit Sign Exit Sign"), IPs and config switches.
            if n and len(n) < 30 and not re.fullmatch(r"(.+) \1", n) and not re.search(r"\d|muted|pi-hole", n, re.I):
                names.add(n)
    low = {n.lower(): n for n in sorted(names)}
    names = sorted(low.values(), key=str.lower)
    area = sorted({x["name"].title() for x in areas}, key=str.lower)
    # Sentences in the style of real commands bias Whisper better than a bare list. It keeps the last 223
    # prompt tokens; this stays well under that.
    print(f"Turn on the {', the '.join(names)}. Turn off the lights in the {', the '.join(area)}. "
          f"Set the ring light to twenty percent. Good morning. Good night.")


# ---------------------------------------------------------------- transcribe

def load(model):
    from faster_whisper import WhisperModel
    return WhisperModel(ALIAS.get(model, model), device="cpu", compute_type="int8", cpu_threads=THREADS,
                        download_root=MODELS_DIR)


def transcribe(m, audio, beam, prompt):
    t = time.perf_counter()
    segs, _ = m.transcribe(audio, language="en", beam_size=beam, initial_prompt=prompt or None, vad_filter=True)
    text = " ".join(s.text.strip() for s in segs)  # the generator runs the decode
    return text, round((time.perf_counter() - t) * 1000)


def clips(need_ref=False):
    refs = {r["wav"]: r for r in read_tsv("refs.tsv")}
    for r in read_tsv("index.tsv"):
        ref = refs.get(r["wav"], {}).get("ref")
        if need_ref and ref in (None, "-"):  # "-": no agreed reference, left out of scoring
            continue
        yield r, ref


def prompts():
    p = BENCH / "prompt.txt"
    out = {"none": "", "current": CURRENT_PROMPT, "short": SHORT_PROMPT, "ha": p.read_text().strip() if p.exists() else None}
    out.update({f.stem[7:]: f.read_text().strip() for f in BENCH.glob("prompt-*.txt")})  # prompt-<name>.txt
    return out


def cmd_refs(a):
    """Draft references: SQU-12 phrase text where the run was one, else large-v3 beam 5, no prompt."""
    phr = squ12_phrases()
    m = load(a.model)
    rows = []
    for r, _ in clips():
        draft, _ms = transcribe(m, pcm_float(wav_pcm(BENCH / "wav" / r["wav"])), 5, "")
        pid, ref = phr.get(r["run_id"], (None, None))
        rows.append({**r, "phrase": pid or "", "large_v3": draft, "ref": ref or draft,
                     "check": "" if ref or words(draft) == words(r["heard"]) else "CHECK"})
        print(f"{r['wav'][-40:]:40} {rows[-1]['check']:5} {draft}", file=sys.stderr)
    write_tsv("refs.tsv", rows, ["wav", "run_id", "ts", "phrase", "check", "heard", "large_v3", "ref"])


def squ12_phrases():
    """run_id → (phrase id, intended text) for the SQU-12 acceptance run, via tools/voice_score.py."""
    here = Path(__file__).resolve().parent
    try:
        sys.path.insert(0, str(here))
        import voice_score as vs
    except Exception as e:  # voice_score needs the repo's doc next to it; skip on a bare copy
        print(f"no SQU-12 phrase match ({e})", file=sys.stderr)
        return {}
    runs = [json.loads(l) for l in (BENCH / "runs.jsonl").open()]
    runs = [r for r in runs if TV_RUN[0] <= r["ts"][:16] <= TV_RUN[1]]
    plist = vs.phrases()
    slots, _strays = vs.align(plist, runs)
    # Retries get the phrase too: what was said is the same, the TV just talked over it.
    return {r["run_id"]: (pid, dict(plist)[pid]) for pid, got in slots.items() for r in got}


def cmd_run(a):
    pr = prompts()
    data = [(r, pcm_float(wav_pcm(BENCH / "wav" / r["wav"]))) for r, _ in clips(need_ref=True)]
    res = BENCH / "results.jsonl"
    rows = [json.loads(l) for l in res.open()] if res.exists() else []
    n = {}
    for j in rows:
        k = (j["model"], j["beam"], j["prompt"])
        n[k] = n.get(k, 0) + 1
    # A config cut short by a restart is dropped and run again.
    done = {k for k, c in n.items() if c >= len(data) or k[0] == "speech-to-phrase"}
    if len(done) < len(n):
        res.write_text("".join(json.dumps(j) + "\n" for j in rows if (j["model"], j["beam"], j["prompt"]) in done))
    assert data, "no clips with a reference; run index and refs first"
    for model in a.models.split(","):
        todo = [(b, p) for b in map(int, a.beams.split(",")) for p in a.prompts.split(",")
                if (model, b, p) not in done]
        if not todo:
            continue
        m = load(model)
        transcribe(m, data[0][1], 1, "")  # warm-up
        for beam, pname in todo:
            assert pr[pname] is not None, "prompt 'ha' needs prompt.txt (stt_ab.py prompt > prompt.txt)"
            with res.open("a") as f:
                for r, audio in data:
                    text, ms = transcribe(m, audio, beam, pr[pname])
                    f.write(json.dumps({"model": model, "beam": beam, "prompt": pname, "wav": r["wav"],
                                        "dur": float(r["dur"]), "ms": ms, "text": text}) + "\n")
            print(f"{model} beam {beam} prompt {pname}: done", file=sys.stderr)
            ms = sorted(json.loads(l)["ms"] for l in res.open() if f'"model": "{model}", "beam": {beam}, "prompt": "{pname}"' in l)
            if ms and ms[len(ms) // 2] > a.max_p50:  # far past the ~1 s target: other beams/prompts won't save it
                print(f"{model}: p50 {ms[len(ms) // 2]} ms > {a.max_p50}, skipping its other configs", file=sys.stderr)
                break
        del m


def cmd_stp(a):
    """Same clips through Speech-to-Phrase (Wyoming), logged as model 'speech-to-phrase'."""
    import asyncio
    from wyoming.asr import Transcribe, Transcript
    from wyoming.audio import AudioChunk, AudioStart, AudioStop
    from wyoming.client import AsyncTcpClient

    async def one(pcm):
        host, port = a.uri.rsplit(":", 1)
        async with AsyncTcpClient(host, int(port)) as c:
            t = time.perf_counter()
            await c.write_event(Transcribe(language="en").event())
            await c.write_event(AudioStart(rate=16000, width=2, channels=1).event())
            for i in range(0, len(pcm), 2048):
                await c.write_event(AudioChunk(rate=16000, width=2, channels=1, audio=pcm[i:i + 2048]).event())
            await c.write_event(AudioStop().event())
            while (ev := await c.read_event()) and not Transcript.is_type(ev.type):
                pass
            return Transcript.from_event(ev).text, round((time.perf_counter() - t) * 1000)

    res = BENCH / "results.jsonl"
    if res.exists() and any(json.loads(l)["model"] == "speech-to-phrase" for l in res.open()):
        return print("speech-to-phrase already in results.jsonl", file=sys.stderr)
    with res.open("a") as f:
        for r, _ in clips(need_ref=True):
            text, ms = asyncio.run(one(wav_pcm(BENCH / "wav" / r["wav"])))
            f.write(json.dumps({"model": "speech-to-phrase", "beam": 0, "prompt": "none", "wav": r["wav"],
                                "dur": float(r["dur"]), "ms": ms, "text": text}) + "\n")


def cmd_resolve(a):
    """Rows marked CHECK get the transcript at least 3 of the jury agree on (no prompt, so no bias toward the
    entity names), else "-" and are left out. Rows a human edited (check = "hand") are kept."""
    votes = {}
    res = BENCH / "results.jsonl"
    for j in map(json.loads, res.open()) if res.exists() else []:
        if j["model"] in JURY and j["prompt"] == "none" and j["beam"] == 1:
            votes.setdefault(j["wav"], []).append(j["text"])
    rows = read_tsv("refs.tsv")
    for r in rows:
        if r["check"] not in ("CHECK", "auto", "drop"):
            continue
        texts = votes.get(r["wav"], []) + [r["large_v3"]]
        best = max(texts, key=lambda t: sum(words(t) == words(u) for u in texts))
        n = sum(words(best) == words(u) for u in texts)
        r["ref"], r["check"] = (best, "auto") if n >= 3 else ("-", "drop")
        print(f"{r['check']:5} {n}/{len(texts)} {r['heard'][:40]!r:44} -> {r['ref'][:50]!r}", file=sys.stderr)
    write_tsv("refs.tsv", rows, ["wav", "run_id", "ts", "phrase", "check", "heard", "large_v3", "ref"])


# ---------------------------------------------------------------- end of speech

class Segmenter:
    """HA's assist_pipeline/vad.py VoiceCommandSegmenter, 2026.12 defaults."""

    def __init__(self, silence):
        self.speech_s, self.command_s, self.silence_s, self.reset_s = 0.3, 1.0, silence, 1.0
        self.timeout_left, self.in_command = 15.0, False
        self.speech_left, self.reset_left = self.speech_s, self.reset_s

    def process(self, sec, p):
        self.timeout_left -= sec
        if self.timeout_left <= 0:
            return "timeout"
        if p < 0:
            return None
        if not self.in_command:
            if p > 0.2:
                self.reset_left = self.reset_s
                self.speech_left -= sec
                if self.speech_left <= 0:
                    self.in_command = True
                    self.command_left = self.command_s - self.speech_s
                    self.silence_left = self.silence_s
            else:
                self.reset_left -= sec
                if self.reset_left <= 0:
                    self.speech_left, self.reset_left = self.speech_s, self.reset_s
        elif p <= 0.5:
            self.reset_left = self.reset_s
            self.silence_left -= sec
            self.command_left -= sec
            if self.silence_left <= 0 and self.command_left <= 0:
                return "end"
        else:
            self.reset_left -= sec
            self.command_left -= sec
            if self.reset_left <= 0:
                self.silence_left, self.reset_left = self.silence_s, self.reset_s
        return None


def vad_end(pcm, silence):
    """Seconds into the clip where HA would stop listening, or None if the clip ran out first."""
    from pymicro_vad import MicroVad
    vad, seg = MicroVad(), Segmenter(silence)
    for i in range(0, len(pcm) - 319, 320):
        why = seg.process(0.01, vad.Process10ms(pcm[i:i + 320]))
        if why:
            return round((i + 320) / 32000, 2), why
    return None, "clip ended"


def cmd_eos(a):
    m = load(a.model)
    refs = {r["wav"]: r["ref"] for r in read_tsv("refs.tsv")}
    with (BENCH / "eos.jsonl").open("w") as f:
        for r, _ in clips():
            pcm = wav_pcm(BENCH / "wav" / r["wav"])
            out = {"wav": r["wav"], "dur": float(r["dur"]), "ref": refs.get(r["wav"]), "heard": r["heard"]}
            # Same model, beam and prompt as the live service for both, so only the cut differs.
            out["full"], _ = transcribe(m, pcm_float(pcm), a.beam, CURRENT_PROMPT)
            for name, sil in SENS.items():
                end, why = vad_end(pcm, sil)
                out[name] = {"end": end, "why": why}
                if name == "aggressive" and end:  # what Whisper hears if HA stops there
                    out[name]["text"], _ = transcribe(m, pcm_float(pcm[:int(end * 32000) & ~1]), a.beam, CURRENT_PROMPT)
            f.write(json.dumps(out) + "\n")
            print(r["wav"][-40:], {k: out[k]["end"] for k in SENS}, out["dur"], file=sys.stderr)


# ---------------------------------------------------------------- report

def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else float("nan")


def cmd_report(a):
    refs = {r["wav"]: r for r in read_tsv("refs.tsv")}
    tv = {r["wav"] for r in refs.values() if TV_RUN[0] <= (r["ts"] or "")[:16] <= TV_RUN[1]}
    hard = {w for w, r in refs.items() if HARD.search(" ".join(words(r["ref"])))}
    cmds = {w for w, r in refs.items() if r["phrase"].startswith("C")}  # the 10 SQU-12 commands
    # Clips of 8 s or more are turns the TV kept open: their WER is mostly TV words, an eos problem.
    short = {r["wav"] for r in read_tsv("index.tsv") if float(r["dur"]) < 8}
    by = {}
    for j in map(json.loads, (BENCH / "results.jsonl").open()):
        if j["wav"] in refs and refs[j["wav"]]["ref"] != "-":
            by.setdefault((j["model"], j["beam"], j["prompt"]), []).append(j)

    def wer(rows, keep=None):
        e = n = 0
        for j in rows:
            if keep is None or j["wav"] in keep:
                de, dn = edits(refs[j["wav"]]["ref"], j["text"])
                e, n = e + de, n + dn
        return 100 * e / n if n else float("nan")

    def sent(rows):
        return 100 * sum(words(refs[j["wav"]]["ref"]) != words(j["text"]) for j in rows) / len(rows)

    print(f"Clips with a reference: {len(refs)} ({len(hard)} hard, {len(tv)} from the TV run). "
          f"jarvis-node i9-9900K, {THREADS} threads, int8, VAD filter on. Commands = SQU-12 C1–C10 runs ({len(cmds)}).\n")
    print("| Model | Beam | Prompt | WER % | WER < 8 s % | Hard WER % | TV WER % | Commands WER % | Clips wrong % | STT p50 ms | p90 ms | max ms |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for (model, beam, pname), rows in sorted(by.items(), key=lambda kv: wer(kv[1])):
        ms = [j["ms"] for j in rows]
        print(f"| {model} | {beam} | {pname} | {wer(rows):.1f} | {wer(rows, short):.1f} | {wer(rows, hard):.1f} | {wer(rows, tv):.1f} | {wer(rows, cmds):.1f} | "
              f"{sent(rows):.0f} | {pct(ms, .5)} | {pct(ms, .9)} | {max(ms)} |")
    eos = BENCH / "eos.jsonl"
    if eos.exists():
        rows = [json.loads(l) for l in eos.open()]
        print("\nEnd of speech, HA's segmenter replayed on each clip. The clips were cut with `default`, so `default`"
              " should end at about the clip end (that checks the replay); `relaxed` can only run past it.\n")
        print("| Setting | Silence s | Ends before clip end | Median s earlier | Aggressive drops words |")
        print("|---|---|---|---|---|")
        for name, sil in SENS.items():
            early = [r["dur"] - r[name]["end"] for r in rows if r[name]["end"]]
            drop = ""
            if name == "aggressive":
                drop = sum(1 for r in rows if r["ref"] and r[name].get("text") is not None
                           and "full" in r and edits(r["ref"], r[name]["text"])[0] > edits(r["ref"], r["full"])[0])
            print(f"| {name} | {sil} | {len(early)}/{len(rows)} | "
                  f"{statistics.median(early) if early else 0:.2f} | {drop} |")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("index")
    sub.add_parser("prompt")
    s = sub.add_parser("refs"); s.add_argument("--model", default="large-v3")
    s = sub.add_parser("run")
    s.add_argument("--models", default="small-int8,tiny.en,base.en,small.en,distil-small.en,medium.en,"
                                       "distil-medium.en,distil-large-v3,large-v3-turbo")
    s.add_argument("--beams", default="1,5")
    s.add_argument("--prompts", default="none,current,ha")
    s.add_argument("--max-p50", type=int, default=2500)
    s = sub.add_parser("stp"); s.add_argument("--uri", default="127.0.0.1:10301")
    s = sub.add_parser("eos"); s.add_argument("--model", default="small-int8"); s.add_argument("--beam", type=int, default=2)
    sub.add_parser("resolve")
    sub.add_parser("report")
    a = ap.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
