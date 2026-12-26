"""SQU-21: Qwen3-ASR as wyoming-faster-whisper runs it, with and without the HA name prompt.

Runs on jarvis-node, in-process with the server's own transcriber and name prompt code (venv in QWEN, default
/mnt/ai/apps/stt-bench-qwen: wyoming-faster-whisper[sherpa,hass,qwen3-asr]==3.13.0, websockets, piper-tts), on the SQU-14
clips and refs (BENCH). Needs stt_ab.py and stt_hot.py next to it, and HOT's names.json (`stt_hot.py names`).
Latency here is not the Pi's.

  python3 stt_qwen.py prompts                     # prompts.json: the automatic HA prompt and the made-up homes
  python3 stt_qwen.py run 0.6b:none 0.6b:ha ...   # one config per model:prompt, appends results-<config>.jsonl
  python3 stt_qwen.py report [--diff A B]         # includes the FSP rows from HOT for comparison
  python3 stt_qwen.py time                        # decode time, idle machine: FSP greedy/beam, Qwen3-ASR
  python3 stt_qwen.py synth                       # Piper clips of commands for a made-up home
  python3 stt_qwen.py names-run fsp 0.6b:none 0.6b:home 0.6b:foreign ...
  python3 stt_qwen.py names-report
"""
import argparse, asyncio, json, os, random, sys, time, wave
from pathlib import Path

QWEN = Path(os.environ.get("QWEN", "/mnt/ai/apps/stt-bench-qwen"))
sys.path.insert(0, str(Path(__file__).parent))
import stt_ab  # noqa: E402
import stt_hot  # noqa: E402
from stt_ab import BENCH, clips, edits, read_tsv, words  # noqa: E402

HOT = stt_hot.HOT
MODELS = {"0.6b": "rhasspy/qwen3-asr-0.6b-onnx-int4-merged", "1.7b": "craigandrews/qwen3-asr-1.7b-onnx-int4-merged"}
THREADS = int(os.environ.get("THREADS", "4"))  # Pi 5 core count
MADE_UP_AREAS = ["Hallway", "Garage", "Attic", "Nursery", "Patio", "Basement", "Den", "Pantry", "Porch"]
# Command shapes for the synthetic clips: the words around the name are what any home says.
SHAPES = ["Turn on the {}.", "Turn off the {}.", "Is the {} on?", "Switch off the {}."]
VOICES = ["en_US-lessac-medium", "en_US-ryan-medium", "en_GB-alba-medium", "en_US-amy-medium"]


def token_count():
    from tokenizers import Tokenizer
    from huggingface_hub import hf_hub_download
    tok = Tokenizer.from_file(hf_hub_download(MODELS["0.6b"], "tokenizer.json", cache_dir=str(QWEN / "models")))
    return lambda t: len(tok.encode(t, add_special_tokens=False).ids)


def real_names():
    return json.loads((HOT / "names.json").read_text())


def made_up():
    """100 names no home here has: the same pool and seed as the SQU-18 boosting test."""
    return stt_hot.decoys(real_names())


def cmd_prompts(a):
    from wyoming_faster_whisper.hass_api import HomeAssistant
    from wyoming_faster_whisper.vocabulary import RecognitionContext
    token = Path(os.environ.get("HA_TOKEN_FILE", "/mnt/ai/apps/neural-runlog/ha.token")).read_text().strip()
    url = os.environ.get("HA_API", "http://192.168.1.138:8123/api")
    ctx = asyncio.run(HomeAssistant(token, url).get_context())  # read-only, what --hass-token does
    count = token_count()
    fake = made_up()
    big = ctx.priority_entities + fake
    random.Random(21).shuffle(big)
    other = RecognitionContext(used_areas=MADE_UP_AREAS[:5], priority_entities=fake)
    out = {
        "none": None,
        "ha": ctx.whisper_prompt(count),  # server default: 200-token budget
        # This home grown by 100 devices, budget raised so the real names are not simply cut off.
        "big": RecognitionContext(used_areas=ctx.used_areas, priority_entities=big,
                                  other_entities=ctx.other_entities).whisper_prompt(count, max_tokens=900),
        "other": other.whisper_prompt(count),  # someone else's home: every name in it is wrong for these clips
    }
    (QWEN / "prompts.json").write_text(json.dumps(out, indent=1))
    for k, v in out.items():
        print(f"{k}: {count(v) if v else 0} tokens\n  {v}")


def load(model):
    from wyoming_faster_whisper.qwen3_asr_handler import Qwen3AsrTranscriber
    return Qwen3AsrTranscriber(MODELS[model], cache_dir=QWEN / "models", cpu_threads=THREADS)


def decode(t, path, prompt):
    t0 = time.monotonic()
    text = t.transcribe(path, "en", initial_prompt=prompt)
    return text, round(1000 * (time.monotonic() - t0))


def cmd_run(a):
    pr = json.loads((QWEN / "prompts.json").read_text())
    rows = [r for r, _ in clips(need_ref=True)]
    models = {}
    for cfg in a.cfg:
        model, pname = cfg.split(":")
        t = models.get(model) or models.setdefault(model, load(model))
        decode(t, BENCH / "wav" / rows[0]["wav"], pr[pname])  # warm-up, fills the prompt cache
        out = QWEN / f"results-{model}-{pname}.jsonl"
        with out.open("w") as f:
            for r in rows:
                text, ms = decode(t, BENCH / "wav" / r["wav"], pr[pname])
                f.write(json.dumps({"wav": r["wav"], "text": text, "ms": ms}) + "\n")
                f.flush()
        print(f"{cfg}: done", file=sys.stderr)


def has(name, text):
    return f" {' '.join(words(name))} " in f" {' '.join(words(text))} "


def cmd_report(a):
    refs = {r["wav"]: r["ref"] for r in read_tsv("refs.tsv")}
    short = {r["wav"] for r in read_tsv("index.tsv") if float(r["dur"]) < 8}
    vocab = sorted({" ".join(words(n)) for n in real_names() + made_up()})
    files = {"fsp greedy": HOT / "results-greedy.jsonl", "fsp beam": HOT / "results-beam.jsonl"}
    files.update({p.stem[8:]: p for p in sorted(QWEN.glob("results-*.jsonl"))})
    res = {c: {j["wav"]: j for j in map(json.loads, p.open())} for c, p in files.items()}
    want = {w for w, _ in ((r["wav"], 0) for r, _ in clips(need_ref=True))}
    for c in [c for c, r in res.items() if not want <= set(r)]:
        print(f"# {c}: {len(want & set(res[c]))}/{len(want)} clips, left out", file=sys.stderr)
        del res[c]
    m = stt_hot.match([refs[w] for w in want] + [r[w]["text"] for r in res.values() for w in want])
    loc = [w for w in want if m.get(refs[w])]
    other = [w for w in want if not m.get(refs[w])]
    print(f"{len(want)} clips, {len(loc)} with a local action.\n")
    print("| Config | WER % | WER < 8 s % | Hard WER % | Names heard | Names inserted | Same action % | Wrong | Missed "
          "| Action on other clips | p50 / p90 ms (jarvis-node) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for cfg, rows in res.items():
        def wer(sub):
            e = [edits(refs[w], rows[w]["text"]) for w in want & sub]
            return 100 * sum(x for x, _ in e) / sum(n for _, n in e)
        hard = {w for w in want if stt_ab.HARD.search(" ".join(words(refs[w])))}
        said = [(w, n) for w in want for n in vocab if has(n, refs[w])]
        heard = sum(has(n, rows[w]["text"]) for w, n in said)
        extra = sum(has(n, rows[w]["text"]) and not has(n, refs[w]) for w in want for n in vocab)
        got = [(m.get(rows[w]["text"]), m[refs[w]]) for w in loc]
        same, miss = sum(g == r for g, r in got), sum(not g for g, _ in got)
        false = sum(bool(m.get(rows[w]["text"])) for w in other)
        ms = sorted(rows[w]["ms"] for w in want)
        print(f"| {cfg} | {wer(want):.1f} | {wer(short):.1f} | {wer(hard):.1f} | {heard}/{len(said)} | {extra} | "
              f"{100 * same / len(loc):.0f} ({same}/{len(loc)}) | {len(loc) - same - miss} | {miss} | {false}/{len(other)} | "
              f"{stt_ab.pct(ms, .5)} / {stt_ab.pct(ms, .9)} |")
    if a.diff:
        x, y = (res[c] for c in a.diff)
        for w in sorted(loc):
            gx, gy = (m.get(r[w]["text"]) == m[refs[w]] for r in (x, y))
            if gx != gy:
                print(f"\nref  {refs[w]!r}\n  {a.diff[0]} {'ok ' if gx else 'BAD'} {x[w]['text']!r}"
                      f"\n  {a.diff[1]} {'ok ' if gy else 'BAD'} {y[w]['text']!r}")


def cmd_time(a):
    """Decode time per clip on an idle machine, the configs interleaved so they see the same conditions."""
    pr = json.loads((QWEN / "prompts.json").read_text())
    go = {"fsp greedy": fsp(), "fsp beam 4": fsp(4)}
    for model, p in (("0.6b", "none"), ("0.6b", "ha"), ("1.7b", "none")):
        t = load(model)  # one transcriber per config: its prompt cache holds one prompt
        go[f"qwen {model} {p}"] = lambda path, t=t, p=p: decode(t, path, pr[p])
    rows = [r for r, _ in clips(need_ref=True) if float(r["dur"]) < 8]
    ms = {k: [] for k in go}
    for r in rows:
        for k, f in go.items():
            t0 = time.monotonic()
            f(BENCH / "wav" / r["wav"])
            ms[k].append(round(1000 * (time.monotonic() - t0)))
    print(f"{len(rows)} clips under 8 s, {THREADS} threads\n| Config | p50 ms | p90 ms |\n|---|---|---|")
    for k, v in ms.items():
        print(f"| {k} | {stt_ab.pct(v, .5)} | {stt_ab.pct(v, .9)} |")


# ---------------------------------------------------------------- made-up home, synthetic speech

def home():
    """40 of the made-up devices: the home the synthetic clips are spoken in."""
    return random.Random(21).sample(made_up(), 40)


def cmd_synth(a):
    from huggingface_hub import hf_hub_download
    from piper import PiperVoice
    import numpy as np
    out = QWEN / "synth"
    out.mkdir(exist_ok=True)
    voices = []
    for v in VOICES:
        lang, name, q = v.split("-")
        base = f"{lang[:2]}/{lang}/{name}/{q}/{v}.onnx"
        onnx, _ = (hf_hub_download("rhasspy/piper-voices", p, cache_dir=str(QWEN / "models")) for p in (base, base + ".json"))
        voices.append(PiperVoice.load(onnx))
    refs = []
    for i, n in enumerate(home()):
        text, v = SHAPES[i % len(SHAPES)].format(n), (i + i // len(VOICES)) % len(VOICES)
        chunks = list(voices[v].synthesize(text))
        rate = chunks[0].sample_rate
        x = np.concatenate([c.audio_float_array for c in chunks])
        x = np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x)  # to HA's 16 kHz
        pcm = np.concatenate([np.zeros(4800), x * 32767, np.zeros(11200)]).astype(np.int16)
        with wave.open(str(out / f"{i:02}.wav"), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000), w.writeframes(pcm.tobytes())
        refs.append({"wav": f"{i:02}.wav", "name": n, "ref": text, "voice": VOICES[v]})
    (out / "refs.json").write_text(json.dumps(refs, indent=1))
    print(f"{len(refs)} clips in {out}")


def fsp(beam=0):
    """Fluid Speech Pro as the add-on runs it (greedy), or with `beam` paths."""
    import sherpa_onnx as so
    d = HOT / "model"
    kw = {"decoding_method": "modified_beam_search", "max_active_paths": beam} if beam else {}
    rec = so.OfflineRecognizer.from_transducer(
        encoder=str(d / "encoder-model.int8.onnx"), decoder=str(d / "decoder.int8.onnx"),
        joiner=str(d / "joiner.int8.onnx"), tokens=str(d / "tokens.txt"), num_threads=THREADS,
        model_type="nemo_transducer", **kw)

    def run(path):
        s = rec.create_stream()
        s.accept_waveform(16000, stt_ab.pcm_float(stt_ab.wav_pcm(path)))
        rec.decode_stream(s)
        return s.result.text.strip()
    return run


def cmd_names_run(a):
    pr = json.loads((QWEN / "prompts.json").read_text())
    from wyoming_faster_whisper.vocabulary import RecognitionContext
    pr["home"] = RecognitionContext(used_areas=MADE_UP_AREAS, priority_entities=home()).whisper_prompt(token_count(), 900)
    # `other` shares names with the synthetic home (same pool); `foreign` has none of them.
    pr["foreign"] = RecognitionContext(used_areas=MADE_UP_AREAS[:5], priority_entities=[
        n for n in made_up() if n not in home()]).whisper_prompt(token_count())
    refs = json.loads((QWEN / "synth" / "refs.json").read_text())
    models = {}
    for cfg in a.cfg:
        if cfg == "fsp":
            go = fsp()
        else:
            model, pname = cfg.split(":")
            t = models.get(model) or models.setdefault(model, load(model))
            go = lambda p, t=t, pname=pname: decode(t, p, pr[pname])[0]
        out = {r["wav"]: go(QWEN / "synth" / r["wav"]) for r in refs}
        (QWEN / "synth" / f"out-{cfg.replace(':', '-')}.json").write_text(json.dumps(out, indent=1))
        print(f"{cfg}: done", file=sys.stderr)


def cmd_names_report(a):
    refs = json.loads((QWEN / "synth" / "refs.json").read_text())
    vocab = sorted({" ".join(words(n)) for n in real_names() + made_up()})
    # Exact words, so "hall way lamp" counts as a miss, as HA's matcher would.
    print("| Config | Clips | Name heard | Whole sentence right | Names inserted | WER % |\n|---|---|---|---|---|---|")
    for p in sorted((QWEN / "synth").glob("out-*.json")):
        out = json.loads(p.read_text())
        heard = sum(has(r["name"], out[r["wav"]]) for r in refs)
        sent = sum(words(r["ref"]) == words(out[r["wav"]]) for r in refs)
        extra = sum(has(n, out[r["wav"]]) and not has(n, r["ref"]) for r in refs for n in vocab)
        e = [edits(r["ref"], out[r["wav"]]) for r in refs]
        print(f"| {p.stem[4:]} | {len(refs)} | {heard} | {sent} | {extra} | {100 * sum(x for x, _ in e) / sum(n for _, n in e):.1f} |")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prompts")
    s = sub.add_parser("run"); s.add_argument("cfg", nargs="+")
    s = sub.add_parser("report"); s.add_argument("--diff", nargs=2)
    sub.add_parser("time")
    sub.add_parser("synth")
    s = sub.add_parser("names-run"); s.add_argument("cfg", nargs="+")
    sub.add_parser("names-report")
    a = ap.parse_args()
    globals()["cmd_" + a.cmd.replace("-", "_")](a)


if __name__ == "__main__":
    main()
