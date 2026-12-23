"""SQU-18: does boosting the home's own device names make the Pi's STT model (Fluid Speech Pro) hear them?

Runs on jarvis-node, in-process with sherpa-onnx (venv in HOT, default /mnt/ai/apps/stt-bench-hot), on the
SQU-14 clips and refs (BENCH). The names come from HA's exposed entities and areas, nothing is hand-picked, so
the same code would run in any home. Accuracy only: latency has to be measured on the Pi.

  python3 stt_hot.py names                 # names.json from HA
  python3 stt_hot.py run greedy beam hot-1.5 decoy-1.5 ...   # one process per config, appends results-<config>.jsonl
  python3 stt_hot.py report [--diff A B]

hot-S = phrase boosting with score S. decoy-S = the same plus 100 made-up names: a bigger home, and a check
that names nobody said don't get inserted.
"""
import argparse, asyncio, itertools, json, os, random, re, sys, time
from pathlib import Path

HOT = Path(os.environ.get("HOT", "/mnt/ai/apps/stt-bench-hot"))
sys.path.insert(0, str(Path(__file__).parent))
import stt_ab  # noqa: E402
from stt_ab import BENCH, clips, edits, pcm_float, read_tsv, wav_pcm, words  # noqa: E402

MODEL = HOT / "model"


def cmd_names(a):
    exposed, areas, states = asyncio.run(stt_ab._ha([{"type": "homeassistant/expose_entity/list"},
                                                     {"type": "config/area_registry/list"}, {"type": "get_states"}]))
    on = sorted(e for e, v in exposed["exposed_entities"].items() if v.get("conversation"))
    full, = asyncio.run(stt_ab._ha([{"type": "config/entity_registry/get_entries", "entity_ids": on}]))
    st = {s["entity_id"]: s["attributes"].get("friendly_name") for s in states}
    names = {x["name"] for x in areas}
    for e in on:
        names |= {n for n in [st.get(e), *((full.get(e) or {}).get("aliases") or [])] if n}
    # "Exit Sign Exit Sign": device and entity share a name. Nobody says it twice.
    names = sorted({re.sub(r"^(.+) \1$", r"\1", " ".join(n.split())) for n in names})
    (HOT / "names.json").write_text(json.dumps(names, indent=0))
    print(len(names), names)


def decoys(names, n=100):
    rnd = random.Random(18)
    a = "Hallway Garage Attic Nursery Patio Kitchen Basement Den Pantry Porch Ecobee Nanit Sonos Hue Aqara Kasa Oscar Luna".split()
    b = "Lamp,Sconce,Blinds,Heater,Speaker,Fan,Pendant,Thermostat,Humidifier,Strip,Outlet,Camera,Kettle,Charger".split(",")
    pool = [f"{x} {y}" for x, y in itertools.product(a, b)]
    have = {x.lower() for x in names}
    return [x for x in rnd.sample(pool, n + 20) if x.lower() not in have][:n]


def bpe_vocab():
    """sherpa-onnx wants piece<TAB>score. BPE ids are merge order, so -id ranks them the way the model did."""
    p = HOT / "bpe.vocab"
    if not p.exists():
        rows = [l.rstrip("\n").rsplit(" ", 1) for l in (MODEL / "tokens.txt").open(encoding="utf-8")]
        p.write_text("".join(f"{t}\t{-int(i)}\n" for t, i in rows if t != "<blk>"), encoding="utf-8")
    return str(p)


def one(cfg):
    import sherpa_onnx as so
    kind, _, score = cfg.partition("-")
    kw = {}
    if kind != "greedy":
        kw = {"decoding_method": "modified_beam_search", "max_active_paths": 4}
    if score:
        kw.update(modeling_unit="bpe", bpe_vocab=bpe_vocab(), hotwords_score=float(score))
        names = json.loads((HOT / "names.json").read_text())
        hot = "/".join(names + (decoys(names) if kind == "decoy" else []))
    rec = so.OfflineRecognizer.from_transducer(
        encoder=str(MODEL / "encoder-model.int8.onnx"), decoder=str(MODEL / "decoder.int8.onnx"),
        joiner=str(MODEL / "joiner.int8.onnx"), tokens=str(MODEL / "tokens.txt"), num_threads=3,
        model_type="nemo_transducer", **kw)
    with (HOT / f"results-{cfg}.jsonl").open("w") as f:
        for r, _ref in clips(need_ref=True):
            if os.environ.get("SHORT") and float(r["dur"]) >= 8:  # quick pass: skips the clips TV speech kept open
                continue
            s = rec.create_stream(hotwords=hot) if score else rec.create_stream()
            t0 = time.monotonic()
            s.accept_waveform(16000, pcm_float(wav_pcm(BENCH / "wav" / r["wav"])))
            rec.decode_stream(s)
            f.write(json.dumps({"wav": r["wav"], "text": s.result.text.strip(), "ms": round(1000 * (time.monotonic() - t0))}) + "\n")


def cmd_run(a):
    if len(a.cfg) == 1:
        return one(a.cfg[0])
    import subprocess
    procs = [subprocess.Popen([sys.executable, __file__, "run", c]) for c in a.cfg]
    if any([p.wait() for p in procs]):
        sys.exit("a config failed")


def match(texts):
    texts, out = sorted({t for t in texts if t.strip()}), {}
    for i in range(0, len(texts), 50):
        res, = asyncio.run(stt_ab._ha([{"type": "conversation/agent/homeassistant/debug",
                                         "sentences": texts[i:i + 50], "language": "en"}]))
        for t, r in zip(texts[i:i + 50], res["results"]):
            out[t] = r and r.get("match") and ((r.get("intent") or {}).get("name") or r.get("sentence_template"),
                                               tuple(sorted(r.get("targets") or {})))
    return out


def cmd_report(a):
    refs = {r["wav"]: r["ref"] for r in read_tsv("refs.tsv")}
    short = {r["wav"] for r in read_tsv("index.tsv") if float(r["dur"]) < 8}
    names = json.loads((HOT / "names.json").read_text())
    vocab = [" ".join(words(n)) for n in names + decoys(names)]
    res = {p.stem[8:]: {j["wav"]: j for j in map(json.loads, p.open())} for p in sorted(HOT.glob("results-*.jsonl"))}
    common = set.intersection(*(set(r) for r in res.values()))  # same clips for every config
    res = {c: {w: j for w, j in r.items() if w in common} for c, r in res.items()}
    m = match([refs[w] for r in res.values() for w in r] + [j["text"] for r in res.values() for j in r.values()])
    has = lambda n, t: f" {n} " in f" {' '.join(words(t))} "
    print("| Config | Clips | WER < 8 s % | Hard WER % | Names heard | Names inserted | Same action % | Wrong | Missed | p50 ms (jarvis-node) |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for cfg, rows in res.items():
        def wer(sub):
            e = [edits(refs[w], rows[w]["text"]) for w in rows if w in sub]
            return 100 * sum(x for x, _ in e) / sum(n for _, n in e)
        hard = {w for w in rows if stt_ab.HARD.search(" ".join(words(refs[w])))}
        said = [(w, n) for w in rows for n in vocab if has(n, refs[w])]
        heard = sum(has(n, rows[w]["text"]) for w, n in said)
        extra = sum(has(n, rows[w]["text"]) and not has(n, refs[w]) for w in rows for n in vocab)
        loc = [w for w in rows if m.get(refs[w])]
        got = [(m.get(rows[w]["text"]), m[refs[w]]) for w in loc]
        same, miss = sum(g == r for g, r in got), sum(not g for g, _ in got)
        ms = sorted(j["ms"] for j in rows.values())
        print(f"| {cfg} | {len(rows)} | {wer(short):.1f} | {wer(hard):.1f} | {heard}/{len(said)} | {extra} | "
              f"{100 * same / len(loc):.0f} ({same}/{len(loc)}) | {len(loc) - same - miss} | {miss} | {ms[len(ms) // 2]} |")
    if a.diff:
        x, y = (res[c] for c in a.diff)
        for w in x:
            if words(x[w]["text"]) != words(y[w]["text"]):
                print(f"\nref  {refs[w]!r}\n  {a.diff[0]:9} {x[w]['text']!r}\n  {a.diff[1]:9} {y[w]['text']!r}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("names")
    s = sub.add_parser("run"); s.add_argument("cfg", nargs="+")
    s = sub.add_parser("report"); s.add_argument("--diff", nargs=2)
    a = ap.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
