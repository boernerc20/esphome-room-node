"""Append every HA Assist pipeline run to a JSONL file.

HA keeps only the last ~10 debug runs per pipeline in memory, so poll and persist.
Env: HA_URL (ws://homeassistant:8123/api/websocket), HA_TOKEN_FILE, OUT, POLL_S.
"""
import asyncio, json, os, time
import websockets

HA_URL = os.environ.get("HA_URL", "ws://homeassistant.local:8123/api/websocket")
TOKEN = open(os.environ["HA_TOKEN_FILE"]).read().strip()
OUT = os.environ.get("OUT", "runs.jsonl")
POLL_S = int(os.environ.get("POLL_S", "20"))


def summarize(pipeline, run, events):
    out = {"pipeline": pipeline["name"], "run_id": run["pipeline_run_id"], "ts": run["timestamp"],
           "stt": pipeline.get("stt_engine"), "agent": pipeline.get("conversation_engine")}
    t = {}
    for ev in events:
        typ, data = ev["type"], ev.get("data") or {}
        t[typ] = ev["timestamp"]
        if typ == "run-start":
            out["satellite"] = data.get("runner_data", {}).get("satellite_id") or data.get("device_id")
        elif typ == "stt-end":
            out["heard"] = (data.get("stt_output") or {}).get("text", "").strip()
        elif typ == "intent-end":
            resp = (data.get("intent_output") or {}).get("response", {})
            out["reply"] = resp.get("speech", {}).get("plain", {}).get("speech")
            out["response_type"] = resp.get("response_type")
            out["error_code"] = resp.get("data", {}).get("code")
            out["targets"] = [s.get("name") for s in resp.get("data", {}).get("success", [])]
            out["local"] = data.get("processed_locally")
        elif typ == "error":
            out["error"] = data
    def ms(a, b):
        if a in t and b in t:
            from datetime import datetime
            f = datetime.fromisoformat
            return round((f(t[b]) - f(t[a])).total_seconds() * 1000)
    out["ms"] = {"stt": ms("stt-vad-end", "stt-end") or ms("stt-start", "stt-end"),
                 "intent": ms("intent-start", "intent-end"),
                 "tts": ms("tts-start", "tts-end"),
                 "total": ms("run-start", "run-end")}
    return out


async def poll(seen):
    async with websockets.connect(HA_URL, max_size=None) as ws:
        await ws.recv()
        await ws.send(json.dumps({"type": "auth", "access_token": TOKEN}))
        assert json.loads(await ws.recv())["type"] == "auth_ok"
        n = 0
        async def call(type_, **kw):
            nonlocal n
            n += 1
            await ws.send(json.dumps({"id": n, "type": type_, **kw}))
            while True:
                r = json.loads(await ws.recv())
                if r.get("id") == n:
                    return r.get("result")
        while True:
            for p in (await call("assist_pipeline/pipeline/list"))["pipelines"]:
                runs = (await call("assist_pipeline/pipeline_debug/list", pipeline_id=p["id"]))["pipeline_runs"]
                for r in runs:
                    rid = r["pipeline_run_id"]
                    if rid in seen:
                        continue
                    d = await call("assist_pipeline/pipeline_debug/get", pipeline_id=p["id"], pipeline_run_id=rid)
                    evs = d.get("events", [])
                    if not any(e["type"] in ("run-end", "error") for e in evs):
                        continue  # still running; pick up next poll
                    seen.add(rid)
                    with open(OUT, "a") as f:
                        f.write(json.dumps(summarize(p, r, evs)) + "\n")
            await asyncio.sleep(POLL_S)


def main():
    seen = set()
    if os.path.exists(OUT):
        for line in open(OUT):
            try:
                seen.add(json.loads(line)["run_id"])
            except Exception:
                pass
    while True:
        try:
            asyncio.run(poll(seen))
        except Exception as e:
            print("reconnect after error:", repr(e), flush=True)
            time.sleep(30)


if __name__ == "__main__":
    main()
