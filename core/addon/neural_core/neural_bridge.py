#!/usr/bin/env python3
"""Neural Core bridge (SQU-16): HA conversation agent -> headless Claude Code.

HA's built-in Ollama integration talks to this service as if it were an
Ollama server, so HA needs no custom integration. The Jarvis pipeline runs
with prefer_local_intents, so only sentences HA's local intents don't match
reach here.

Per request:
  1. Drop empty transcripts and known Whisper silence hallucinations (false wakes).
  2. Retry common STT slips ("a" for "the") through HA's own intents, strict matches only.
  3. Run `claude -p --resume <session>` with web tools only, in a sandbox dir.
  4. If the answer arrives within ACK_DEADLINE_S, return it to HA directly.
     Otherwise return ACK_TEXT ("On it.") so the pipeline finishes, and speak
     the answer later via assist_satellite.announce.
  5. Append one JSON line per request to RUNLOG (latency, turns, tokens, cost) and log
     what the request cost and the spend so far this month.

One long-lived Claude session for the household, kept in STATE_FILE and
rotated after SESSION_IDLE_H hours of no use. Stdlib only.

Runs two ways: as a systemd user service on jarvis-node (homelab, SQU-16),
and as the Neural Core HA add-on (SQU-18), where DATA_DIR=/data and HA is
reached through the Supervisor proxy with SUPERVISOR_TOKEN.
"""
import base64
import http.server
import json
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path.home()
DATA_DIR = Path(os.environ.get("DATA_DIR", HOME / "neural-core"))
CLAUDE_BIN = os.environ.get("CLAUDE_BIN") or shutil.which("claude") or str(HOME / ".local/bin/claude")
WORK_DIR = Path(os.environ.get("WORK_DIR", DATA_DIR / "work"))
STATE_FILE = Path(os.environ.get("STATE_FILE", DATA_DIR / "session.json"))
RUNLOG = Path(os.environ.get("RUNLOG", DATA_DIR / "runs.jsonl"))
PORT = int(os.environ.get("PORT", "8651"))
MODEL = os.environ.get("MODEL", "claude-opus-5-5")
TOOLS = os.environ.get("TOOLS", "WebSearch,WebFetch")
# HA's own MCP server (mcp_server integration, "Assist" API): the same intents and
# voice-exposed entities as local intents, so Claude can't reach more than voice already can.
MCP_FILE = Path(os.environ.get("MCP_FILE", DATA_DIR / "ha-mcp.json"))
ACK_DEADLINE_S = float(os.environ.get("ACK_DEADLINE_S", "4"))
ACK_TEXT = os.environ.get("ACK_TEXT", "On it.")
EMPTY_TEXT = "Sorry, I didn't get an answer."
# Wait before each announce attempt: first try now, then after the satellite
# has had time to finish what it was saying.
ANNOUNCE_RETRY_S = (0, 3, 8)
CLAUDE_TIMEOUT_S = float(os.environ.get("CLAUDE_TIMEOUT_S", "90"))
SESSION_IDLE_H = float(os.environ.get("SESSION_IDLE_H", "12"))
# In the add-on, HA is the Supervisor's proxy and the token is SUPERVISOR_TOKEN.
SUPERVISOR_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
HASS_URL = (os.environ.get("HASS_URL") or ("http://supervisor/core" if SUPERVISOR_TOKEN else "")).rstrip("/")
HASS_TOKEN = os.environ.get("HASS_TOKEN") or SUPERVISOR_TOKEN
# Separate so MCP can go straight to Core with a long-lived token if the proxy won't carry it.
MCP_URL = os.environ.get("MCP_URL") or (f"{HASS_URL}/api/mcp" if HASS_URL else "")
MCP_TOKEN = os.environ.get("MCP_TOKEN") or HASS_TOKEN
# Fallback announce target when a request carries no device (see DEVICE_RE).
SATELLITE = os.environ.get("SATELLITE", "assist_satellite.bedroom_node_assist_satellite")
# The Neural Core conversation agent's prompt in HA is "device_id: {{ llm_context.device_id }}",
# so each request names the satellite device that heard it.
DEVICE_RE = re.compile(r"device_id:\s*([0-9a-f]{32})")
WEATHER_REFRESH_S = float(os.environ.get("WEATHER_REFRESH_S", "600"))
FAKE_MODEL = "neural-core"
# Which credential Claude Code will use (it prefers the API key when both are set).
# On a subscription the dollar figures are what the API would charge, not a bill.
AUTH = "api_key" if os.environ.get("ANTHROPIC_API_KEY") else "subscription"
# HA's time zone. jarvis-node runs on UTC, so without this every evening reply is a day ahead.
HOME_TZ = {"tz": None}

# What faster-whisper produces on silence or noise. A false wake that reaches
# here must not turn into a Claude call.
HALLUCINATIONS = {"", "you", "thank you", "thanks for watching", "bye", "so", "uh", "um", "hmm"}

SYSTEM_PROMPT = """You are Jarvis, the voice assistant for a household, reached through a speaker.
Your reply is read aloud by text-to-speech:
- Answer in at most two short spoken sentences.
- No markdown, lists, links, URLs, source citations or emoji.
- Write numbers and units the way they are spoken.
- If a full answer needs more, give the short version.
Home Assistant already tried the request with its simple local commands and didn't match it.
For device requests, use the Home Assistant tools (mcp__ha__*). Light colors are CSS color names
without spaces (hotpink, skyblue, warmwhite is not one: use a color temperature instead).
Requests come from speech recognition, which can mishear device names. If no device clearly has the
name you were given, don't act on a guess: say which name you heard and ask which device was meant.
After acting, confirm in a few words ("Done, the living room lamp is hot pink.").
{location}"""


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def ha_request(method, path, body=None, timeout=10, raw=False):
    req = urllib.request.Request(
        f"{HASS_URL}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {HASS_TOKEN}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
        return data.decode() if raw else json.loads(data or b"null")


class HaSocket:
    """Just enough of a WebSocket client for one HA command: the strict sentence check
    has no REST endpoint, and the bridge is stdlib only."""

    def __init__(self, timeout=5):
        u = urllib.parse.urlsplit(HASS_URL)
        tls = u.scheme == "https"
        self.sock = socket.create_connection((u.hostname, u.port or (443 if tls else 80)), timeout)
        try:
            if tls:
                self.sock = ssl.create_default_context().wrap_socket(self.sock, server_hostname=u.hostname)
            # The Supervisor's proxy serves the socket at /core/websocket, Core itself at /api/websocket.
            path = u.path + ("/websocket" if u.path else "/api/websocket")
            self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\n"
                               "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                               f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n\r\n").encode())
            self.f = self.sock.makefile("rb")
            status = self.f.readline()
            if b" 101 " not in status:
                raise OSError(f"websocket refused: {status!r}")
            while self.f.readline() not in (b"\r\n", b""):
                pass
            self.recv()  # auth_required
            self.send({"type": "auth", "access_token": HASS_TOKEN})
            if self.recv().get("type") != "auth_ok":
                raise OSError("websocket auth failed")
        except BaseException:
            self.sock.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.sock.close()

    def _frame(self, opcode, data):
        n, mask = len(data), os.urandom(4)
        size = bytes([0x80 | n]) if n < 126 else b"\xfe" + struct.pack(">H", n) if n < 65536 \
            else b"\xff" + struct.pack(">Q", n)
        self.sock.sendall(bytes([0x80 | opcode]) + size + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self, n):
        data = self.f.read(n)
        if len(data) < n:
            raise OSError("websocket closed")
        return data

    def send(self, msg):
        self._frame(1, json.dumps(msg).encode())

    def recv(self):
        data = b""
        while True:
            head, size = self._read(2)
            n = size & 0x7F
            if n > 125:
                n = struct.unpack(">H", self._read(2))[0] if n == 126 else struct.unpack(">Q", self._read(8))[0]
            payload, opcode = self._read(n), head & 0x0F
            if opcode == 9:
                self._frame(10, payload)
            elif opcode == 8:
                raise OSError("websocket closed")
            elif opcode in (0, 1):
                data += payload
                if head & 0x80:
                    return json.loads(data)

    def command(self, **msg):
        self.send({"id": 1, **msg})
        while (r := self.recv()).get("id") != 1 or r.get("type") != "result":
            pass
        if not r["success"]:
            raise OSError(r["error"])
        return r["result"]


def rewrite(text):
    """The sentence HA would have matched, for two habits of the Pi's STT (Fluid Speech Pro):
    "a" for "the", and bare "morning"/"night" for the routines. None if neither applies.
    Device names are never guessed: a near miss could switch the wrong device."""
    t = re.sub(r"[^\w\s'%-]", "", text).strip()
    if m := re.fullmatch(r"(morning|night)", t, re.I):
        return f"good {m[1].lower()}"
    if re.match(r"(turn|switch|is)\b", t, re.I):
        fixed = re.sub(r"\ban?\b", "the", t, flags=re.I)
        if fixed != t:
            return fixed
    return None


def local_retry(text, device_id):
    """Run the rewritten sentence through HA's own intents. Returns its reply, or None for Claude.

    /api/conversation/process also matches loosely ("Is the vacuum docked?" starts a clean), so
    the sentence only runs if HA's strict check matches it. HA tries that same match first."""
    sentence = rewrite(text) if HASS_URL and HASS_TOKEN else None
    if not sentence:
        return None
    ctx = {"language": "en", **({"device_id": device_id} if device_id else {})}
    try:
        with HaSocket() as ws:
            found = ws.command(type="conversation/agent/homeassistant/debug", sentences=[sentence], **ctx)["results"][0]
    except Exception as e:
        log(f"strict check failed: {e}")
        return None
    if not (found and found.get("match")):
        return None
    try:
        r = ha_request("POST", "/api/conversation/process",
                       {"text": sentence, "agent_id": "conversation.home_assistant", **ctx}, timeout=30)["response"]
    except Exception as e:
        # It may have run, so Claude must not do it a second time.
        log(f"local retry of {sentence!r} failed: {e}")
        return "Sorry, I'm not sure that worked."
    if r.get("response_type") == "error":
        return None
    log(f"local retry: {text!r} -> {sentence!r}")
    return r.get("speech", {}).get("plain", {}).get("speech") or "Done."


ROOMS = {}


def room_of(device_id):
    """(assist_satellite entity, area name) of the device that heard the request, cached.
    ("", "") if unknown, so the caller falls back to SATELLITE."""
    if not (device_id and HASS_URL):
        return "", ""
    if device_id not in ROOMS:
        tpl = (f"{{% set d = '{device_id}' %}}"
               "{{ device_entities(d) | select('match', 'assist_satellite\\\\.') | first | default('') }}"
               "|{{ area_name(d) or '' }}")
        try:
            sat, _, area = ha_request("POST", "/api/template", {"template": tpl}, raw=True).partition("|")
        except Exception as e:
            log(f"room lookup for {device_id} failed: {e}")
            return "", ""
        ROOMS[device_id] = (sat.strip(), area.strip())
    return ROOMS[device_id]


def location_context():
    """Home location from HA, so weather/time questions need no follow-up."""
    if not HASS_URL:
        return ""
    try:
        c = ha_request("GET", "/api/config")
    except Exception as e:
        log(f"HA /api/config failed: {e}")
        return ""
    try:
        HOME_TZ["tz"] = ZoneInfo(c.get("time_zone") or "UTC")
    except Exception as e:
        log(f"bad time zone {c.get('time_zone')!r}: {e}")
    lat, lon = round(c.get("latitude", 0), 4), round(c.get("longitude", 0), 4)
    units = "imperial (Fahrenheit, miles)" if c.get("unit_system", {}).get("temperature") == "°F" else "metric"
    ctx = (f"The household is at latitude {lat}, longitude {lon} ({c.get('location_name')}), "
           f"time zone {c.get('time_zone')}. Use {units} units.\n")
    # The NWS points lookup never changes for a fixed location; resolving it
    # here saves Claude one WebFetch round trip (~2 s) on every weather question.
    points = f"https://api.weather.gov/points/{lat},{lon}"
    try:
        p = nws_get(points)["properties"]
        WEATHER.start(p["forecast"], p["forecastHourly"])
        return ctx + (f"Weather questions come with a current NWS forecast attached; answer from it. "
                      f"If it is missing, WebFetch {p['forecast']} (daily) or {p['forecastHourly']} "
                      "(hourly). Don't use web search for weather.")
    except Exception as e:
        log(f"NWS points lookup failed ({e}), Claude will look it up")
        return ctx + (f"For weather, WebFetch {points} and then the forecast or forecastHourly URL it "
                      "returns; don't use web search for weather.")


def nws_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "neural-core-bridge",
                                               "Accept": "application/geo+json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())


class Weather:
    """NWS forecast kept fresh in the background and attached to weather questions,
    so Claude answers in one turn instead of fetching (~5 s -> ~1.5 s)."""

    WORDS = re.compile(r"\b(weather|forecast|rain\w*|snow\w*|sunny|cloudy|wind\w*|storm\w*|"
                       r"temperature|degrees|cold\w*|hot\w*|warm\w*|freez\w*|umbrella|jacket|coat|humid\w*)\b", re.I)

    def __init__(self):
        self.text = ""
        self.fetched = 0.0

    def start(self, daily_url, hourly_url):
        self.urls = (daily_url, hourly_url)
        self.refresh()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            time.sleep(WEATHER_REFRESH_S)
            self.refresh()

    def refresh(self):
        try:
            daily = nws_get(self.urls[0])["properties"]["periods"][:8]
            hourly = nws_get(self.urls[1])["properties"]["periods"][:12]
        except Exception as e:
            log(f"NWS refresh failed: {e}")
            return
        lines = [f"Hourly (first line = now): " + "; ".join(
                     f"{h['startTime'][11:16]} {h['temperature']}{h['temperatureUnit']} {h['shortForecast']}, "
                     f"rain {(h.get('probabilityOfPrecipitation') or {}).get('value') or 0}%" for h in hourly)]
        lines += [f"{d['name']}: {d['detailedForecast']}" for d in daily]
        self.text, self.fetched = "\n".join(lines), time.time()

    def attach(self, text):
        if not self.text or not self.WORDS.search(text) or time.time() - self.fetched > 3 * WEATHER_REFRESH_S:
            return text
        age = int((time.time() - self.fetched) / 60)
        return f"{text}\n\n[NWS forecast for home, fetched {age} min ago]\n{self.text}"


WEATHER = Weather()


ANNOUNCE_LOCK = threading.Lock()


def announce(text, satellite=None):
    """Blocks until the satellite has finished speaking. Returns False if it never spoke.

    HA refuses an announce while the satellite is busy (another announce, or a
    pipeline run) with an empty HTTP 500, so announces go one at a time and a
    refused one is retried."""
    satellite = satellite or SATELLITE
    if not (HASS_URL and satellite and text):
        return False
    with ANNOUNCE_LOCK:
        for delay in ANNOUNCE_RETRY_S:
            time.sleep(delay)
            try:
                ha_request("POST", "/api/services/assist_satellite/announce",
                           {"entity_id": satellite, "message": text, "preannounce": False}, timeout=60)
                return True
            except Exception as e:
                log(f"announce failed: {e}")
    return False


def speakable(text):
    """Strip what TTS would read literally: sources blocks, links, markdown."""
    text = re.split(r"\n\s*Sources?:", text, maxsplit=1)[0]
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s*(#+|[-*•]|\d+\.)\s+", "", text, flags=re.M)
    text = re.sub(r"[*_`#]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def is_junk(text):
    return re.sub(r"[^a-z ]", "", text.lower()).strip() in HALLUCINATIONS


class Session:
    """The one Claude session. Calls are serialised: a session can't resume twice at once."""

    def __init__(self):
        self.lock = threading.Lock()

    def _load(self):
        try:
            s = json.loads(STATE_FILE.read_text())
        except (OSError, ValueError):
            return None
        if time.time() - s.get("last_used", 0) > SESSION_IDLE_H * 3600:
            return None
        return s.get("session_id")

    def _save(self, sid):
        STATE_FILE.write_text(json.dumps({"session_id": sid, "last_used": time.time()}))

    def ask(self, text, system_prompt):
        with self.lock:
            sid = self._load()
            res = self._run(text, system_prompt, sid)
            if res.get("is_error") and sid:
                log(f"resume of {sid} failed ({res.get('result')!r}), starting a new session")
                res = self._run(text, system_prompt, None)
            if res.get("session_id") and not res.get("is_error"):
                self._save(res["session_id"])
            return res

    def _run(self, text, system_prompt, sid):
        cmd = [CLAUDE_BIN, "-p", text, "--model", MODEL,
               "--tools", TOOLS, "--allowedTools", TOOLS, "--permission-mode", "dontAsk",
               "--setting-sources", "", "--strict-mcp-config",
               *(["--mcp-config", str(MCP_FILE), "--allowedTools", "mcp__ha"] if MCP_FILE.exists() else []),
               "--append-system-prompt", system_prompt,
               "--output-format", "stream-json", "--verbose"]
        if sid:
            cmd += ["--resume", sid]
        t0 = time.monotonic()
        first_text = None
        result = {"is_error": True, "result": "no result event"}
        proc = subprocess.Popen(cmd, cwd=WORK_DIR, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True)
        timer = threading.Timer(CLAUDE_TIMEOUT_S, proc.kill)
        timer.start()
        try:
            for line in proc.stdout:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("type") == "assistant" and first_text is None and any(
                        c.get("type") == "text" for c in ev.get("message", {}).get("content", [])):
                    first_text = time.monotonic() - t0
                elif ev.get("type") == "result":
                    result = ev
        finally:
            timer.cancel()
            # wait4 instead of wait: the child's peak RSS and CPU time, for sizing the HA box.
            _, status, ru = os.wait4(proc.pid, 0)
            proc.returncode = os.waitstatus_to_exitcode(status)
        if proc.returncode and proc.returncode < 0:
            result = {"is_error": True, "result": "timeout"}
        result["_wall_s"] = time.monotonic() - t0
        result["_first_text_s"] = first_text
        result["_rss_mb"] = ru.ru_maxrss // 1024
        result["_cpu_s"] = ru.ru_utime + ru.ru_stime
        return result


SESSION = Session()
SYSTEM = {"prompt": SYSTEM_PROMPT.format(location="")}


def read_runs(path=None):
    try:
        lines = (path or RUNLOG).read_text().splitlines()
    except OSError:
        return []
    runs = []
    for line in lines:
        try:
            runs.append(json.loads(line))
        except ValueError:
            pass  # a line cut short by a power cut
    return runs


def request_costs(runs):
    """USD per request, in the order of `runs`.

    cost_usd in the log is Claude Code's estimate for the whole session so far (--resume
    restores the earlier total), so a request cost the step up from the previous total.
    Sorting by total, because deferred answers are logged late."""
    costs, last = [0.0] * len(runs), {}
    for i in sorted(range(len(runs)), key=lambda i: runs[i].get("cost_usd") or 0):
        total, sid = runs[i].get("cost_usd"), runs[i].get("session_id")
        if total is None:
            continue
        costs[i] = total - last.get(sid, 0)
        if sid:
            last[sid] = total
    return costs


def month_spend(runs, month):
    """(USD, Claude requests) for a month given as YYYY-MM."""
    mine = [c for r, c in zip(runs, request_costs(runs)) if r["ts"].startswith(month) and not r.get("local")]
    return sum(mine), len(mine)


def spend_note():
    return "API estimate" if AUTH == "api_key" else "notional: a subscription isn't billed per request"


class Job:
    def __init__(self, text, device_id=""):
        self.id = uuid.uuid4().hex[:8]
        self.text = text
        self.device_id = device_id
        self.local = False
        self.satellite, self.area = room_of(device_id)
        self.t0 = time.monotonic()
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.deferred = False
        self.answer = ""
        self.res = {}
        self.answer_s = None
        self.announce_s = None
        self.announced = None

    def run(self):
        reply = local_retry(self.text, self.device_id)
        self.local = reply is not None
        res = {"result": reply} if self.local else self.ask_claude()
        if res.get("is_error"):
            answer = "Sorry, that took too long." if res.get("result") == "timeout" \
                else "Sorry, I couldn't get an answer."
        else:
            # An empty reply would end the pipeline in silence.
            answer = speakable(res.get("result") or "") or EMPTY_TEXT
        with self.lock:
            self.answer, self.res = answer, res
            self.answer_s = time.monotonic() - self.t0
            self.done.set()
            deferred = self.deferred
        if deferred:
            t = time.monotonic()
            self.announced = announce(answer, self.satellite)
            self.announce_s = time.monotonic() - t
        self.record(deferred)

    def ask_claude(self):
        # Stamped on every request, not in the system prompt: a session resumes for hours.
        now = datetime.now(HOME_TZ["tz"]).strftime("%A %B %-d %Y, %-I:%M %p")
        # The room lets "turn off the lights in here" work through HA's MCP tools.
        room = f", heard in the {self.area}" if self.area else ""
        return SESSION.ask(f"[Local time: {now}{room}]\n{WEATHER.attach(self.text)}", SYSTEM["prompt"])

    def record(self, deferred):
        r, u = self.res, self.res.get("usage") or {}
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "id": self.id, "model": MODEL,
            "text": self.text, "answer": self.answer, "deferred": deferred, "local": self.local,
            "satellite": self.satellite or None, "area": self.area or None,
            "ack_s": round(ACK_DEADLINE_S, 2) if deferred else None,
            "answer_s": round(self.answer_s, 2),
            "announce_s": self.announce_s and round(self.announce_s, 2),
            "announced": self.announced,
            "claude_wall_s": round(r.get("_wall_s", 0), 2),
            "first_text_s": r.get("_first_text_s") and round(r["_first_text_s"], 2),
            "claude_rss_mb": r.get("_rss_mb"), "claude_cpu_s": r.get("_cpu_s") and round(r["_cpu_s"], 2),
            "api_ms": r.get("duration_api_ms"), "turns": r.get("num_turns"),
            "is_error": r.get("is_error"), "error": r.get("result") if r.get("is_error") else None,
            "session_id": r.get("session_id"), "cost_usd": r.get("total_cost_usd"),
            "auth": AUTH,
            "in_tok": u.get("input_tokens"), "out_tok": u.get("output_tokens"),
            "cache_read_tok": u.get("cache_read_input_tokens"),
            "cache_write_tok": u.get("cache_creation_input_tokens"),
        }
        with RUNLOG.open("a") as f:
            f.write(json.dumps(entry) + "\n")
        # Turns and tokens are this request's own (unlike cost_usd and api_ms): they explain a slow answer.
        how = "local" if self.local else (
            f"{entry['claude_rss_mb']} MB, {entry['claude_cpu_s']} CPU-s, {entry['turns']} turns, tokens: "
            f"{entry['in_tok']} in, {entry['cache_read_tok']} cache read, {entry['cache_write_tok']} cache write, "
            f"{entry['out_tok']} out")
        log(f"{self.id} {'deferred' if deferred else 'direct'} {entry['answer_s']}s ({how}): {self.answer[:80]!r}")
        if r.get("is_error"):
            # The spoken line is generic; a bad key or an empty balance only shows here.
            log(f"{self.id} Claude error: {str(r.get('result'))[:200]}")
        if not self.local:
            runs, month = read_runs(), entry["ts"][:7]
            cost = next((c for x, c in zip(runs, request_costs(runs)) if x.get("id") == self.id), 0)
            log(f"{self.id} cost ${cost:.4f}, {month} so far ${month_spend(runs, month)[0]:.2f} ({spend_note()})")


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path == "/health":
            self._json(200, {"status": "ok", "model": MODEL})
        elif self.path == "/api/tags":
            # HA's Ollama config flow validates the URL with this and fills its
            # model dropdown from it. The real model is MODEL, server-side.
            self._json(200, {"models": [{
                "name": FAKE_MODEL, "model": FAKE_MODEL, "modified_at": "2026-01-01T00:00:00Z",
                "size": 0, "digest": "0" * 64,
                "details": {"parent_model": "", "format": "gguf", "family": "proxy",
                            "families": ["proxy"], "parameter_size": "n/a",
                            "quantization_level": "n/a"}}]})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self.path.rstrip("/").endswith("/api/chat"):
            self._json(404, {"error": "not found"})
            return
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except ValueError:
            self._json(400, {"error": "invalid JSON body"})
            return
        users = [m for m in body.get("messages", []) if m.get("role") == "user"]
        text = (users[-1].get("content") or "").strip() if users else ""
        if is_junk(text):
            log(f"dropped {text!r}")
            self._chat_reply(body, "")
            return
        # HA resends the whole conversation each turn; Claude's own session
        # already has it, so only the newest user message goes over.
        system = " ".join(m.get("content") or "" for m in body.get("messages", []) if m.get("role") == "system")
        device = DEVICE_RE.search(system)
        job = Job(text, device.group(1) if device else "")
        log(f"{job.id} <- {text!r} ({job.area or 'no room'})")
        threading.Thread(target=job.run, daemon=True).start()
        job.done.wait(ACK_DEADLINE_S)
        with job.lock:
            if job.done.is_set():
                reply = job.answer
            else:
                job.deferred = True
                reply = ACK_TEXT
        self._chat_reply(body, reply)

    def _chat_reply(self, req, content):
        # One NDJSON line with done:true is a complete reply whether or not HA
        # asked for streaming. done_reason must be "stop" (no tool calls) or
        # HA's chat log rejects it.
        chunk = {"model": req.get("model", FAKE_MODEL), "created_at": "2026-01-01T00:00:00Z",
                 "message": {"role": "assistant", "content": content},
                 "done": True, "done_reason": "stop", "total_duration": 0, "load_duration": 0,
                 "prompt_eval_count": 0, "prompt_eval_duration": 0, "eval_count": 0,
                 "eval_duration": 0}
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        self.wfile.write((json.dumps(chunk) + "\n").encode())

    def _json(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    if not (os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY")):
        raise SystemExit("set CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY")
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    if MCP_URL and MCP_TOKEN:
        # Written 600 so the token never shows on a command line.
        MCP_FILE.touch(mode=0o600, exist_ok=True)
        MCP_FILE.write_text(json.dumps({"mcpServers": {"ha": {
            "type": "http", "url": MCP_URL,
            "headers": {"Authorization": f"Bearer {MCP_TOKEN}"}}}}))
    SYSTEM["prompt"] = SYSTEM_PROMPT.format(location=location_context())
    log(f"neural bridge on :{PORT}, model {MODEL}, tools {TOOLS}, HA {HASS_URL or 'none'}, "
        f"MCP {MCP_URL or 'none'}, fallback satellite {SATELLITE}")
    month = time.strftime("%Y-%m")
    usd, n = month_spend(read_runs(), month)
    log(f"spend {month}: ${usd:.2f} over {n} Claude requests ({spend_note()})")
    Server(("0.0.0.0", PORT), Handler).serve_forever()
