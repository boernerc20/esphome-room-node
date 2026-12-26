"""SQU-19: Piper synthesis time on the HA box, through HA's own TTS API (the add-on the pipeline uses).

Runs on jarvis-node with the neural-runlog token. For each sentence: ask HA for a TTS URL with cache off, then
fetch it; the fetch is when Piper synthesises. Reports ms to the first byte (when the speaker could start
if HA streams) and to the whole file.

  python3 tts_pi.py [--voice en_US-lessac-high] [--n 5]
"""
import argparse, json, os, time, urllib.request
from pathlib import Path

HA = os.environ.get("HA_HTTP", "http://192.168.1.138:8123")
TOKEN = Path(os.environ.get("HA_TOKEN_FILE", "/mnt/ai/apps/neural-runlog/ha.token")).read_text().strip()
# A local-intent reply, a short Claude reply, and the first sentence of a long one (HA streams LLM replies
# to TTS sentence by sentence, so the first sentence sets when the speaker starts).
SENTENCES = [
    "Turned on the lamp.",
    "The bedroom is at twenty-one degrees and forty percent humidity.",
    "If you meant the Foundry, it's warming up for a print, and the bed has reached its target of seventy degrees Celsius.",
]


def call(path, body=None):
    """Returns (body, ms to the first byte of the body)."""
    req = urllib.request.Request(HA + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    t = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as r:
        first = r.read(1)
        ttfb = round((time.perf_counter() - t) * 1000)
        return first + r.read(), ttfb


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="tts.piper")
    ap.add_argument("--voice", default="en_US-lessac-high")
    ap.add_argument("--n", type=int, default=5)
    a = ap.parse_args()
    print(f"| Voice | Chars | First byte p50 ms | Whole file p50 ms | max ms |\n|---|---|---|---|---|")
    for s in SENTENCES:
        ms, first = [], []
        for i in range(a.n):
            # A distinct message each time so HA's TTS cache can't answer (it strips whitespace, so flip the case
            # of one letter instead: same audio, new cache key). The nonce keeps re-runs uncached too.
            k = (i + int(time.time())) % len(s)
            msg = s[:k] + s[k].swapcase() + s[k + 1:]
            url = json.loads(call("/api/tts_get_url", {"engine_id": a.engine, "message": msg, "cache": False,
                                                        "language": "en_US", "options": {"voice": a.voice}})[0])["path"]
            t = time.perf_counter()
            _, ttfb = call(url)
            ms.append(round((time.perf_counter() - t) * 1000))
            first.append(ttfb)
        ms.sort(), first.sort()
        print(f"| {a.voice} | {len(s)} | {first[len(first) // 2]} | {ms[len(ms) // 2]} | {ms[-1]} |")


if __name__ == "__main__":
    main()
