"""Score a SQU-12 voice accuracy session from neural-runlog's runs.jsonl.

Phrases come from the tables in bringup/voice-accuracy.md. Runs in each condition block are aligned to
the 30 phrases in order (missed wakes, retries and false wakes are allowed), then each run gets the first
stage that went wrong. Prints the Results rows and the Failure breakdown as markdown.

  ssh jarvis-node cat /mnt/ai/apps/neural-runlog/runs.jsonl > runs.jsonl
  python3 tools/voice_score.py runs.jsonl --since 2026-12-16T18:00

Blocks are found from the runs: each one starts over at C1, and they are taken as A, B, C, D in order.
To set them by hand instead: A=2026-12-16T19:00 B=19:25 C=19:50 D=20:15 [--end 20:40]. Times are local
unless they carry an offset; a bare HH:MM takes the date of the previous block.
A stage ending in "?" needs a human look (questions, LLM actions that report no targets).
"""
import argparse, difflib, json, re, sys
from datetime import datetime, timedelta
from pathlib import Path

DOC = Path(__file__).resolve().parent.parent / "bringup/voice-accuracy.md"
COND = {"A": "A 1 m quiet", "B": "B 3 m quiet", "C": "C 1 m TV", "D": "D 3 m TV"}
STAGES = ["wake", "eos", "stt", "intent", "agent", "tts", "ok"]

# Target names (lowercase, fullmatch) the HA response must list. Every pattern must match a target and
# every target must match a pattern. Phrases not listed here are checked by hand.
TARGETS = {
    "C1": ["table lamp"], "C2": ["table lamp"], "C3": [".*fan.*"], "C4": [".*fan.*"],
    "C5": [".*bedside.*"], "C6": [".*bedside.*"], "C7": ["lamp"], "C8": ["lamp"], "C9": ["lamp"],
    "H1": ["tron"], "H2": [".*tree.*"], "H3": ["exit sign.*"], "H4": [".*chamber.*"],
    "H5": ["ring light"], "H6": ["ring light"], "H7": ["lamp"], "H9": ["table lamp", ".*fan.*"],
}


def phrases():
    text = DOC.read_text().split("## Phrases", 1)[1].split("\n## ", 1)[0]  # not the Results table
    rows = re.findall(r"^\| ([CQH]\d+) \| ([^|]+?) \|", text, re.M)
    assert len(rows) == 30, f"expected 30 phrases in {DOC}, found {len(rows)}"
    return rows


def norm(s):
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower()).split()


def sim(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def parse_blocks(specs, end):
    out, last = [], None
    for spec in specs:
        name, t = spec.split("=", 1)
        if re.fullmatch(r"\d{1,2}:\d{2}", t):
            assert last, f"{spec}: first block needs a date"
            t = f"{last.date().isoformat()}T{t}"
        t = datetime.fromisoformat(t).astimezone()
        if last and t < last:  # a bare time past midnight
            t += timedelta(days=1)
        last = t
        out.append([name.upper(), last, None])
    for a, b in zip(out, out[1:]):
        a[2] = b[1]
    if end:
        t = end if "T" in end else f"{last.date().isoformat()}T{end}"
        out[-1][2] = datetime.fromisoformat(t).astimezone()
    else:
        out[-1][2] = out[-1][1] + timedelta(hours=1)
    return out


def align(plist, runs, floor=0.25):
    """Order-preserving alignment of runs to phrases that maximises the summed transcript similarity.

    A phrase with no run is a missed wake. A run left over is a retry when it matches the phrase of the
    run before it, otherwise a stray (false wake, or a transcript too garbled to place)."""
    n, m = len(plist), len(runs)
    S = [[sim(r.get("heard"), t) for r in runs] for _, t in plist]
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            best[i][j] = max(best[i + 1][j], best[i][j + 1],
                             S[i][j] + best[i + 1][j + 1] if S[i][j] >= floor else 0)
    slots, strays, i, j, last = {pid: [] for pid, _ in plist}, [], 0, 0, None
    while j < m:
        if i < n and S[i][j] >= floor and best[i][j] == S[i][j] + best[i + 1][j + 1]:
            slots[plist[i][0]].append(runs[j]); last = i; i += 1; j += 1
        elif i < n and best[i][j] == best[i + 1][j]:
            i += 1
        else:
            if last is not None and S[last][j] >= 0.7:
                slots[plist[last][0]].append(runs[j])
            elif i < n and S[i][j] >= 0.5:  # a failed try before the run that matches phrase i
                slots[plist[i][0]].append(runs[j])
            else:
                strays.append(runs[j])
            j += 1
    return slots, strays


def stage(pid, text, r):
    if r is None:
        return "wake", "no run"
    heard = r.get("heard") or ""
    err = r.get("error") or {}
    if not heard:
        return "eos", "empty transcript"
    s = sim(heard, text)
    if s < 0.85:
        h, e = " ".join(norm(heard)), " ".join(norm(text))
        if len(h) < len(e) and e.startswith(h):
            return "eos", f"cut off after \"{heard}\""
        return "stt", f"sim {s:.2f}"
    if str(err.get("code", "")).startswith("tts"):
        return "tts", err.get("code")
    if r.get("response_type") == "error" or err or r.get("reply") is None:
        return "agent", (r.get("reply") or err.get("code") or "no reply")[:60]
    pats = TARGETS.get(pid)
    if pats is None:
        return "ok?", "check reply"
    names = [n.lower() for n in r.get("targets") or []]
    if not names:
        if r.get("response_type") == "action_done" and not r.get("local"):
            return "ok?", "LLM action, no targets reported"
        return "intent", "no action"
    missing = [p for p in pats if not any(re.fullmatch(p, n) for n in names)]
    extra = [n for n in names if not any(re.fullmatch(p, n) for p in pats)]
    if missing or extra:
        return "intent", f"targets {r.get('targets')}"
    return "ok", ""


def find_blocks(plist, runs, min_gap=20):
    """Split a session where C1 comes round again, at least min_gap runs after the last block start."""
    starts = []
    for i, r in enumerate(runs):
        if sim(r.get("heard"), plist[0][1]) >= 0.85 and (not starts or i - starts[-1] >= min_gap):
            starts.append(i)
    if not starts:
        sys.exit("no run matches C1; pass the block times by hand")
    if starts[0]:
        print(f"skipped {starts[0]} runs before the first C1", file=sys.stderr)
    if len(starts) > len(COND):
        sys.exit(f"found {len(starts)} block starts; narrow --since or pass the block times by hand")
    return [(c, runs[a:b]) for c, a, b in zip(COND, starts, starts[1:] + [len(runs)])]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs")
    ap.add_argument("blocks", nargs="*", help="COND=start, e.g. A=2026-12-16T19:00 B=19:25 (default: find them)")
    ap.add_argument("--since", help="ignore runs before this local time (default: 6 h ago)")
    ap.add_argument("--end", help="end of the last block (default start + 1 h)")
    ap.add_argument("--pipeline", default="Jarvis")
    a = ap.parse_args()

    plist = phrases()
    runs = [json.loads(l) for l in open(a.runs) if l.strip()]
    runs = sorted((r for r in runs if r.get("pipeline") == a.pipeline), key=lambda r: r["ts"])
    rows, counts, stray_n = [], {c: dict.fromkeys(STAGES, 0) for c in COND}, dict.fromkeys(COND, 0)
    if a.blocks:
        blocks = [(c, [r for r in runs if t0 <= datetime.fromisoformat(r["ts"]) < t1])
                  for c, t0, t1 in parse_blocks(a.blocks, a.end)]
    else:
        since = datetime.fromisoformat(a.since).astimezone() if a.since else datetime.now().astimezone() - timedelta(hours=6)
        blocks = find_blocks(plist, [r for r in runs if datetime.fromisoformat(r["ts"]) >= since])
    for cond, block in blocks:
        slots, strays = align(plist, block)
        for pid, text in plist:
            got = slots[pid]
            # A retry that worked counts as the result; the first try's stage is noted.
            st, note = stage(pid, text, got[-1] if got else None)
            if len(got) > 1:
                note = f"{note}; retry, first try {stage(pid, text, got[0])[0]}".lstrip("; ")
            counts.setdefault(cond, dict.fromkeys(STAGES, 0))[st.rstrip("?")] += 1
            r = got[-1] if got else {}
            reply = (r.get("reply") or "").replace("|", "/").replace("\n", " ")[:60]
            rows.append(f"| {cond} | {pid} | {r.get('heard', '')} | {reply} | {st} | "
                        f"{(r.get('ms') or {}).get('total') or ''} | {note} |")
        for r in strays:
            rows.append(f"| {cond} | — | {r.get('heard', '')} | {(r.get('reply') or '')[:60]} | "
                        f"wake? | {(r.get('ms') or {}).get('total') or ''} | stray: false wake or unplaced |")
        stray_n[cond] = len(strays)
        print(f"{cond}: {len(block)} runs, {len(strays)} stray", file=sys.stderr)

    print("| Cond | # | Heard | Reply / action | Stage | Total ms | Note |\n|---|---|---|---|---|---|---|")
    print("\n".join(rows))
    print("\n| Stage | " + " | ".join(COND.values()) + " | Total |\n|---|" + "---|" * (len(COND) + 1))
    for s in STAGES:
        vals = [counts[c][s] for c in COND]
        label = f"**{s}**" if s == "ok" else s
        print(f"| {label} | " + " | ".join(map(str, vals)) + f" | {sum(vals)} |")
    vals = [stray_n[c] for c in COND]
    print("| stray runs (false wake) | " + " | ".join(map(str, vals)) + f" | {sum(vals)} |")


if __name__ == "__main__":
    main()
