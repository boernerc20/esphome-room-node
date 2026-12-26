"""SQU-21: time STT models on the HA box, inside the Whisper app's own image.

Reads /share/squ21/manifest.json and wav/, writes /share/squ21/results-<model>.jsonl and summary.json. One model per
process, so peak RAM is per model. The log gets numbers only, never transcripts. A watchdog ends the run if the box
runs short of memory or gets hot. `tools/stt_pi_app/` is the whole app; see bringup/stt-ab.md for how it was run.
"""
import json, os, resource, subprocess, sys, threading, time
from pathlib import Path

WORK = Path("/share/squ21")
DATA = Path("/data")
THREADS = 4
MIN_AVAILABLE_MB = 1200
MAX_TEMP_C = 82
# The revisions the jarvis-node bench ran (the 0.6B one is also the server's own pin).
QWEN = {"0.6b": ("rhasspy/qwen3-asr-0.6b-onnx-int4-merged", "ec5f412eea0d323cd598382c9396a7aaf67149a3"),
        "1.7b": ("craigandrews/qwen3-asr-1.7b-onnx-int4-merged", "53a0e329002df640ef95e069ac1d21c877bd02d7")}
MODELS = ["fsp", "0.6b", "1.7b"]


def meminfo():
    return {k: int(v.split()[0]) // 1024 for k, v in (l.split(":") for l in open("/proc/meminfo"))}


def sys_int(path, default=0):
    try:
        return int(Path(path).read_text())
    except (OSError, ValueError):
        return default


def temp():
    return sys_int("/sys/class/thermal/thermal_zone0/temp") / 1000


def mhz():
    return sys_int("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq") // 1000


def undervolt():
    for h in Path("/sys/class/hwmon").glob("hwmon*"):
        if (h / "name").read_text().strip() == "rpi_volt":
            return sys_int(h / "in0_lcrit_alarm")
    return None


class Watch(threading.Thread):
    """Samples once a second; `busy` marks samples taken while a clip is decoding."""

    def __init__(self):
        super().__init__(daemon=True)
        self.busy, self.freq, self.temps, self.avail, self.under = False, [], [], [], 0

    def run(self):
        while True:
            a, t = meminfo()["MemAvailable"], temp()
            self.avail.append(a)
            self.temps.append(t)
            self.under |= undervolt() or 0
            if self.busy:
                self.freq.append(mhz())
            if a < MIN_AVAILABLE_MB or t > MAX_TEMP_C:
                print(f"ABORT: {a} MB available, {t:.0f} C", flush=True)
                os._exit(3)
            time.sleep(1)


def build(model):
    """The server's own transcriber classes, constructed as its model loader does."""
    if model == "fsp":
        from wyoming_faster_whisper.const import FLUID_MODEL, FLUID_REVISION
        from wyoming_faster_whisper.sherpa_handler import SherpaTranscriber
        return SherpaTranscriber(FLUID_MODEL, DATA, cpu_threads=THREADS, revision=FLUID_REVISION)
    from wyoming_faster_whisper.qwen3_asr_handler import Qwen3AsrTranscriber
    name, rev = QWEN[model]
    return Qwen3AsrTranscriber(name, DATA, cpu_threads=THREADS, revision=rev)


def one(model, phase):
    if phase == "fetch":  # download (and load once) in its own process, so load time and peak RAM exclude it
        build(model)
        return
    watch = Watch()
    watch.start()
    before = meminfo()["MemAvailable"]
    t0 = time.monotonic()
    t = build(model)
    load = time.monotonic() - t0
    clips = json.loads((WORK / "manifest.json").read_text())
    path = lambda c: WORK / "wav" / c["wav"]
    t0 = time.monotonic()
    t.transcribe(path(clips[0]), "en")  # first command after a start, not counted below
    first = time.monotonic() - t0
    out_file = WORK / f"results-{model}.jsonl"
    done = [json.loads(l) for l in out_file.open()] if out_file.exists() else []  # a run the watchdog ended resumes
    dur = {c["wav"]: c["dur"] for c in clips}
    ms = [(j["ms"], dur[j["wav"]]) for j in done]
    have = {j["wav"] for j in done}
    with out_file.open("a") as f:
        for i, c in enumerate((c for c in clips if c["wav"] not in have), len(have)):
            watch.busy = True
            t0 = time.monotonic()
            text = t.transcribe(path(c), "en")
            d = time.monotonic() - t0
            watch.busy = False
            ms.append((round(1000 * d), c["dur"]))
            f.write(json.dumps({"wav": c["wav"], "text": text.strip(), "ms": ms[-1][0]}) + "\n")
            f.flush()
            if i % 25 == 24:
                print(f"{model}: {i + 1}/{len(clips)}, {temp():.0f} C, {meminfo()['MemAvailable']} MB free", flush=True)

    def pct(xs, q):
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(q * len(xs)))]

    out = {"model": model, "clips": len(ms), "resumed_after": len(have), "load_s": round(load, 1), "first_s": round(first, 2)}
    for label, sub in (("all", ms), ("under8", [x for x in ms if x[1] < 8])):
        out[label] = {"n": len(sub), "p50": pct([m for m, _ in sub], .5), "p90": pct([m for m, _ in sub], .9),
                      "max": max(m for m, _ in sub), "rtf": round(sum(m for m, _ in sub) / 1000 / sum(d for _, d in sub), 3),
                      "rtf_p50": round(pct([m / 1000 / d for m, d in sub], .5), 3)}
    out.update(peak_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
               available_before_mb=before, available_min_mb=min(watch.avail), temp_max_c=round(max(watch.temps), 1),
               mhz_p50=pct(watch.freq or [0], .5), mhz_p10=pct(watch.freq or [0], .1), undervolt=watch.under)
    (WORK / f"summary-{model}.json").write_text(json.dumps(out))
    print("RESULT " + json.dumps(out), flush=True)


def main():
    if len(sys.argv) > 1:
        return one(sys.argv[1], sys.argv[2])
    os.nice(5)  # the live box comes first
    only = WORK / "models"  # e.g. "1.7b", to resume one model
    for model in only.read_text().split() if only.exists() else MODELS:
        print(f"{model}: {temp():.0f} C, {meminfo()['MemAvailable']} MB free, fetching", flush=True)
        for phase in ("fetch", "run"):
            code = subprocess.run([sys.executable, "-u", __file__, model, phase]).returncode
            if code:
                print(f"ABORT: {model} {phase} exit {code}", flush=True)
                return
        time.sleep(30)  # let it cool between models
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
