"""SQU-18: replay saved SQU-12 clips through the live Jarvis pipeline, one at a time, then put devices back.

Really switches devices, and late answers are spoken in the bedroom. HASS_URL and HASS_TOKEN come from the
environment; DIR holds one 16 kHz mono wav per phrase, named C1.wav ... H9.wav.

  uv run --with websockets python tools/voice_replay.py DIR > replay.log
"""
import asyncio, json, os, sys, time, urllib.request as u, wave, websockets
D=sys.argv[1]; URL=os.environ["HASS_URL"]; TOK=os.environ["HASS_TOKEN"]
H={"Authorization":"Bearer "+TOK,"Content-Type":"application/json"}
DEV="860c217df2cf76c7fd77e5cfad2c5ce8"
SW={"mini_smart_wi_fi_plug":"Bedside","mini_smart_wi_fi_plug_2":"TRON","mini_smart_wi_fi_plug_3":"Tree","mini_smart_wi_fi_plug_4":"Fan","mini_smart_wi_fi_plug_5":"TableLamp"}
E={**{"switch."+k:v for k,v in SW.items()},"light.living_room_lamp":"Lamp","light.exit_sign_exit_sign":"ExitSign","light.bedroom_node_ring_light":"Ring","light.the_foundry_chamber_light":"Chamber"}
ORDER=[f"C{i}" for i in range(1,11)]+[f"Q{i}" for i in range(1,11)]+["H1","H2","H3","H4","H5","H7","H8","H9"]
def api(p,b=None): return json.loads(u.urlopen(u.Request(URL+"/api/"+p,headers=H,data=json.dumps(b).encode() if b is not None else None),timeout=30).read())
def snap():
    o={}
    for e in E:
        s=api("states/"+e); a=s["attributes"]; o[e]=(s["state"],a.get("brightness"),tuple(a.get("rgb_color") or ()),tuple(a.get("xy_color") or ()))
    return o
def todo(l): return {i["uid"]:i for i in api("services/todo/get_items?return_response",{"entity_id":l,"status":["needs_action","completed"]})["service_response"][l]["items"]}
def show(s): return s[0]+(f"/{round(s[1]/2.55)}%{s[2]}" if s[1] else "")
async def run(tag):
    with wave.open(f"{D}/{tag}.wav") as w: pcm=w.readframes(w.getnframes()); dur=w.getnframes()/w.getframerate(); assert w.getframerate()==16000
    r={"tag":tag,"dur":round(dur,1)}
    async with websockets.connect(URL.replace("http","ws",1)+"/api/websocket",max_size=None) as ws:
        await ws.recv(); await ws.send(json.dumps({"type":"auth","access_token":TOK})); assert "auth_ok" in await ws.recv()
        await ws.send(json.dumps({"id":1,"type":"assist_pipeline/run","pipeline":"01ktcnd06fcs50smtjc7mfk0t8","start_stage":"stt","end_stage":"tts","device_id":DEV,"timeout":60,"input":{"sample_rate":16000,"no_vad":True}}))
        t0=None
        while True:
            m=json.loads(await asyncio.wait_for(ws.recv(),60))
            if m["type"]=="result":
                if not m["success"]: r["err"]=m["error"]; return r
                continue
            ev=m["event"]; t,d=ev["type"],ev.get("data") or {}
            if t=="run-start": hid=d["runner_data"]["stt_binary_handler_id"]; r["pipe"]=d.get("pipeline")
            elif t=="stt-start":
                for i in range(0,len(pcm),3200): await ws.send(bytes([hid])+pcm[i:i+3200])
                await ws.send(bytes([hid])); t0=time.monotonic()
            elif t=="stt-end": r["heard"]=d["stt_output"]["text"].strip(); r["stt"]=round(time.monotonic()-t0,2)
            elif t=="intent-start": r["engine"]=d.get("engine")
            elif t=="intent-end": r["local"]=d.get("processed_locally"); r["say"]=d["intent_output"]["response"]["speech"].get("plain",{}).get("speech"); r["done"]=round(time.monotonic()-t0,2)
            elif t=="error": r["err"]=d
            elif t=="run-end": return r
async def main():
    s0=snap(); t0={l:todo(l) for l in("todo.shopping_list","todo.reminders")}
    json.dump(s0,open(D+"/before.json","w")); prev=s0
    try:
        for tag in ORDER:
            r=await run(tag); await asyncio.sleep(18 if r.get("say")=="On it." else 1)
            now=snap(); r["change"]=[f"{E[e]}: {show(prev[e])} -> {show(now[e])}" for e in E if now[e]!=prev[e]]; prev=now
            print(json.dumps(r,ensure_ascii=False),flush=True)
            if tag=="C10": print("  list:",[i["summary"] for i in todo("todo.shopping_list").values()])
            if tag=="H8": print("  new reminders:",[i for k,i in todo("todo.reminders").items() if k not in t0["todo.reminders"]])
    finally:
        for l in t0:
            for k,i in todo(l).items():
                if k not in t0[l]: api("services/todo/remove_item",{"entity_id":l,"item":k}); print("removed",l,i["summary"])
        for e,(st,br,rgb,xy) in s0.items():
            b={"entity_id":e}
            if st=="on" and br: b.update(brightness=br,xy_color=list(xy))
            if snap()[e]!=s0[e] or br: api(f"services/{e.split('.')[0]}/turn_{st}",b)
        await asyncio.sleep(3); n=snap()
        for e in E: print(E[e],"before",show(s0[e]),"after",show(n[e]))
asyncio.run(main())
