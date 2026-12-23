"""Run sentences through the Jarvis pipeline (intent stage only) as if from the bedroom satellite (SQU-15).

This is the real local-first path: prefer_local_intents, then the bridge. Commands really execute.
Usage: HASS_URL=... HASS_TOKEN=... uv run --with websockets core/bridge/pipe_text.py "sentence" ...
Prints one JSON line per sentence: processed_locally, response_type, error code, speech, targets, ms.
"""
import asyncio, json, os, sys, time
import websockets

PIPELINE = os.environ.get("PIPELINE", "01ktcnd06fcs50smtjc7mfk0t8")  # Jarvis; "Jarvis (all on Pi)" = 01madx93pyknyhr31frzs889e5
DEVICE = "860c217df2cf76c7fd77e5cfad2c5ce8"


async def run(ws, mid, text):
    t0 = time.monotonic()
    await ws.send(json.dumps({
        "id": mid, "type": "assist_pipeline/run", "start_stage": "intent", "end_stage": "intent",
        "input": {"text": text}, "pipeline": PIPELINE, "device_id": DEVICE, "timeout": 60,
    }))
    out = {"text": text}
    while True:
        msg = json.loads(await asyncio.wait_for(ws.recv(), 90))
        if msg.get("id") != mid:
            continue
        if msg["type"] == "result" and not msg["success"]:
            out["ws_error"] = msg["error"]
            break
        ev = msg.get("event") or {}
        t = ev.get("type")
        if t == "intent-end":
            io = ev["data"]["intent_output"]
            r = io["response"]
            out.update(
                local=ev["data"].get("processed_locally"),
                type=r["response_type"],
                code=r.get("data", {}).get("code"),
                speech=r["speech"].get("plain", {}).get("speech"),
                targets=[s["id"] for s in r.get("data", {}).get("success", [])],
            )
        elif t == "error":
            out["error"] = ev["data"]
        elif t == "run-end":
            break
    out["ms"] = round((time.monotonic() - t0) * 1000)
    return out


async def main():
    url = os.environ["HASS_URL"].rstrip("/").replace("http", "ws", 1) + "/api/websocket"
    async with websockets.connect(url, max_size=None) as ws:
        await ws.recv()
        await ws.send(json.dumps({"type": "auth", "access_token": os.environ["HASS_TOKEN"]}))
        assert json.loads(await ws.recv())["type"] == "auth_ok"
        for i, text in enumerate(sys.argv[1:], start=1):
            print(json.dumps(await run(ws, i, text)), flush=True)


asyncio.run(main())
