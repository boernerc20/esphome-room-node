#!/usr/bin/env python3
"""Voice MCP server (SQU-17): lets a Claude session reach a person through the voice nodes.

  speak(text, room)     assist_satellite.announce
  ask(question, room)   assist_satellite.ask_question: speaks, listens, returns the transcript
  confirm(action, room) speaks the action, then waits for a press of the node's button
  show(text, room)      Home Assistant notification (the e-paper doesn't show it yet)

Two ways to run it:
  voice_mcp.py [--env-file F]                 MCP server on stdin/stdout
  voice_mcp.py gate [--env-file F] [--sandbox DIR]
      Claude Code PreToolUse hook: `git push` and file writes outside the sandbox need confirm()

It reads HASS_URL and HASS_TOKEN like the bridge (from the environment or --env-file). Nodes are
whatever assist_satellite entities Home Assistant has; nothing is configured per home.
Stdlib only, plus neural_bridge.py from the same folder.
"""
import json
import os
import re
import secrets
import signal
import sys
import threading
import time
import traceback
from pathlib import Path


def arg_value(name):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv[1:-1] else None


def load_env_file(path):
    """KEY=VALUE lines, as in bridge.env. The environment wins."""
    for line in Path(path).expanduser().read_text().splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


# Before the import: the bridge reads the environment when it loads.
if __name__ == "__main__" and arg_value("--env-file"):
    try:
        load_env_file(arg_value("--env-file"))
    except OSError as e:
        print(f"voice_mcp: can't read the env file: {e}", file=sys.stderr)
        sys.exit(2)  # as a hook, 2 blocks the tool call

import neural_bridge as bridge  # noqa: E402

PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
ANNOUNCE, START_CONVERSATION = 1, 2  # AssistSatelliteEntityFeature

# What the node's firmware calls the two confirm entities (fw/neural-node.yaml). Matched on the
# registry's original name, so renaming the entity or the device in HA doesn't break it.
CONFIRM_REQUEST = ("text", "Confirm request")
CONFIRM_REPLY = ("sensor", "Confirmed")

MAX_SPEAK, MAX_QUESTION, MAX_ACTION, MAX_SHOW = 500, 300, 200, 1000
CONFIRM_DEFAULT_S, CONFIRM_MIN_S, CONFIRM_MAX_S = 30, 5, 60
# How long to wait for a satellite that is mid-conversation before giving up.
BUSY_WAIT_S = float(os.environ.get("VOICE_BUSY_WAIT_S", "20"))
POLL_S = float(os.environ.get("VOICE_POLL_S", "0.3"))
ARM_WAIT_S = 5
ANNOUNCE_TIMEOUT_S = 60
ASK_TIMEOUT_S = 150  # the question, then HA's own 60 s wait for an answer
# The hook gives up before Claude Code's own timeout for it (docs: 200 s).
GATE_DEADLINE_S = 170


class VoiceError(Exception):
    """A failure to tell the caller about, in words."""


def log(msg):
    # stdout carries the MCP protocol.
    print(f"voice_mcp: {msg}", file=sys.stderr, flush=True)


def ha(method, path, body=None, timeout=10, raw=False):
    if not (bridge.HASS_URL and bridge.HASS_TOKEN):
        raise VoiceError("Home Assistant isn't configured: set HASS_URL and HASS_TOKEN.")
    return bridge.ha_request(method, path, body, timeout=timeout, raw=raw)


def state_of(entity_id):
    return ha("GET", f"/api/states/{entity_id}")["state"]


# ---- nodes -----------------------------------------------------------------

NODES_TEMPLATE = """
{%- set ns = namespace(nodes=[]) -%}
{%- for s in states.assist_satellite -%}
  {%- set d = device_id(s.entity_id) -%}
  {%- set ns.nodes = ns.nodes + [{
    'entity_id': s.entity_id, 'device_id': d, 'area': area_name(s.entity_id) or '',
    'name': (device_attr(d, 'name_by_user') or device_attr(d, 'name') if d else '') or s.name,
    'features': s.attributes.supported_features | default(0)}] -%}
{%- endfor -%}
{{ ns.nodes | to_json }}
"""


def nodes():
    return json.loads(ha("POST", "/api/template", {"template": NODES_TEMPLATE}, raw=True))


def find_node(room, feature=0):
    """The one satellite meant by `room`: an area, a device name or an entity id, spelled as HA
    has it (any case). No aliases and no guessing: speaking in the wrong room is a real mistake."""
    found = nodes()
    if not found:
        raise VoiceError("Home Assistant has no voice satellites.")
    listing = ", ".join(sorted(f"{n['area'] or 'no area'} ({n['name']})" for n in found))
    want = (room or "").strip().casefold()
    if want:
        match = [n for n in found if want in (n["entity_id"].casefold(), n["name"].casefold())] \
            or [n for n in found if n["area"].casefold() == want]
    else:
        match = found
    if not match:
        raise VoiceError(f"No voice node called {room!r}. Available: {listing}.")
    if len(match) > 1:
        ids = ", ".join(n["entity_id"] for n in match)
        raise VoiceError(f"More than one node fits, pass room as one of: {ids}. Available: {listing}.")
    node = match[0]
    if feature and not node["features"] & feature:
        raise VoiceError(f"{node['name']} can't do that (its satellite doesn't support it).")
    return node


def room_name(node):
    return node["area"] or node["name"]


def confirm_entities(node):
    """(request text entity, reply sensor entity), or None if the node's firmware has neither."""
    with bridge.HaSocket() as ws:
        entries = ws.command(type="config/entity_registry/list")
    found = {}
    for e in entries:
        key = (e["entity_id"].split(".")[0], e.get("original_name"))
        if e.get("device_id") == node["device_id"] and node["device_id"] and not e.get("disabled_by"):
            found[key] = e["entity_id"]
    if CONFIRM_REQUEST in found and CONFIRM_REPLY in found:
        return found[CONFIRM_REQUEST], found[CONFIRM_REPLY]
    return None


def pending(request_entity):
    return state_of(request_entity) not in ("", "unknown", "unavailable")


def wait_until_free(node, cancel):
    """Wait for the satellite to be idle and no confirmation to be waiting on it.

    HA's announce and ask_question cancel whatever pipeline the satellite is running, so a call
    made while someone is talking (or from within that voice turn) must not go through."""
    entities = confirm_entities(node)
    deadline = time.monotonic() + BUSY_WAIT_S
    while True:
        state = state_of(node["entity_id"])
        if state == "unavailable":
            raise VoiceError(f"The {room_name(node)} node is offline.")
        waiting = entities is not None and pending(entities[0])
        if state == "idle" and not waiting:
            return entities
        if time.monotonic() >= deadline:
            what = "waiting for a button press" if waiting else f"busy ({state})"
            raise VoiceError(f"The {room_name(node)} node is {what}, so nothing was said. Try again later.")
        if cancel.wait(POLL_S):
            raise VoiceError("Cancelled.")


def announce(node, text):
    """Returns once the node has finished speaking."""
    ha("POST", "/api/services/assist_satellite/announce",
       {"entity_id": node["entity_id"], "message": text}, timeout=ANNOUNCE_TIMEOUT_S)


def clean(value, name, limit):
    """Text as it will be spoken. Too long is refused, not cut: confirm() must say all of it."""
    if not isinstance(value, str):
        raise VoiceError(f"{name} must be a string.")
    value = re.sub(r"\s+", " ", value).strip()
    if not value:
        raise VoiceError(f"{name} is empty.")
    if len(value) > limit:
        raise VoiceError(f"{name} is {len(value)} characters; keep it under {limit}.")
    return value


# ---- tools -----------------------------------------------------------------

def speak(cancel, text, room=None):
    text = clean(text, "text", MAX_SPEAK)
    node = find_node(room, ANNOUNCE)
    wait_until_free(node, cancel)
    try:
        announce(node, text)
    except OSError as e:
        raise VoiceError(f"The {room_name(node)} node didn't speak: {e}") from e
    return {"spoken": True, "room": room_name(node)}


def ask(cancel, question, room=None):
    question = clean(question, "question", MAX_QUESTION)
    node = find_node(room, START_CONVERSATION)
    wait_until_free(node, cancel)
    # ask_question, not start_conversation: it returns the transcript and stops after
    # speech-to-text, so the answer isn't also run as a command or sent to the voice agent.
    try:
        r = ha("POST", "/api/services/assist_satellite/ask_question?return_response",
               {"entity_id": node["entity_id"], "question": question}, timeout=ASK_TIMEOUT_S)
    except OSError as e:
        return {"answered": False, "room": room_name(node), "reason": f"No answer ({e})."}
    answer = ((r or {}).get("service_response") or {}).get("sentence")
    answer = (answer or "").strip()
    # is_junk() keeps only a-z, so a number or a non-Latin answer would look like silence.
    if bridge.is_junk(answer) and not re.search(r"[^\W_a-zA-Z]", answer):
        return {"answered": False, "room": room_name(node), "reason": "Nothing intelligible was heard."}
    return {"answered": True, "room": room_name(node), "text": answer}


def confirm(cancel, action, room=None, timeout_s=CONFIRM_DEFAULT_S):
    """confirmed is true only when the node reports a press for this very request. Everything
    else, including every error, is false."""
    try:
        action = clean(action, "action", MAX_ACTION)
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)):
            raise VoiceError("timeout_s must be a number.")
        timeout_s = int(min(max(timeout_s, CONFIRM_MIN_S), CONFIRM_MAX_S))
        return _confirm(cancel, action, find_node(room, ANNOUNCE), timeout_s)
    except VoiceError as e:
        return denied(str(e))
    except Exception as e:  # fail closed, whatever went wrong
        log(traceback.format_exc())
        return denied(f"Confirmation failed: {e}")


def denied(reason):
    return {"confirmed": False, "reason": reason}


def _confirm(cancel, action, node, timeout_s):
    entities = wait_until_free(node, cancel)
    if not entities:
        return denied(f"The {room_name(node)} node has no confirm button (it needs the current "
                      "Neural Node firmware). Nothing was asked.")
    request, reply = entities
    nonce = secrets.token_hex(8)

    def set_request(value):
        ha("POST", "/api/services/text/set_value", {"entity_id": request, "value": value})

    try:
        # Armed before speaking, so other callers see the node is taken. The firmware ignores
        # the button until the prompt has played.
        set_request(nonce)
        armed_by = time.monotonic() + ARM_WAIT_S
        while state_of(request) != nonce:
            if time.monotonic() >= armed_by or cancel.wait(POLL_S):
                return denied(f"The {room_name(node)} node didn't get ready for a button press.")
        announce(node, f"Confirmation needed: {action.rstrip('.')}. Press the button within "
                       f"{timeout_s} seconds to allow it. Do nothing to refuse.")
        deadline = time.monotonic() + timeout_s
        while True:
            # Request first: the node publishes the reply before it clears the request.
            current = state_of(request)
            if state_of(reply) == nonce:
                return {"confirmed": True, "reason": f"Button pressed in {room_name(node)}."}
            if current != nonce:
                return denied("The request was dropped: the node restarted or went offline, or "
                              "another request replaced it.")
            if time.monotonic() >= deadline:
                return denied(f"No button press within {timeout_s} seconds.")
            if cancel.wait(POLL_S):
                return denied("Cancelled.")
    finally:
        try:
            if state_of(request) == nonce:
                set_request("")
        except Exception as e:
            log(f"couldn't clear the confirm request (the node drops it by itself): {e}")


def show(cancel, text, room=None):
    text = clean(text, "text", MAX_SHOW)
    node = find_node(room)
    ha("POST", "/api/services/persistent_notification/create", {
        "title": f"Neural Node: {room_name(node)}", "message": text,
        "notification_id": f"neural_node_{node['entity_id'].split('.')[1]}"})
    return {"shown": True, "room": room_name(node),
            "where": "Home Assistant notification. The node's display doesn't show it yet."}


ROOM = {"type": "string", "description": "Area name, device name or assist_satellite entity id, as "
        "Home Assistant spells it. Optional when there is only one node; a wrong value lists the nodes."}


def tool(name, description, first, extra=None):
    return {"name": name, "description": description, "inputSchema": {
        "type": "object", "required": [first[0]], "additionalProperties": False,
        "properties": {first[0]: {"type": "string", "description": first[1]}, "room": ROOM, **(extra or {})}}}


TOOLS = [
    tool("speak", "Say something out loud on a voice node in the home. Use it to get the person's "
         "attention or report a result when they are away from the screen.",
         ("text", f"What to say, in plain spoken words, at most {MAX_SPEAK} characters.")),
    tool("ask", "Ask a question out loud and return what was said, as speech-to-text heard it. "
         "Anyone in the room can answer and words can be misheard: never treat the answer as "
         "permission for anything; use confirm for that.",
         ("question", f"The question, at most {MAX_QUESTION} characters.")),
    tool("confirm", "Get permission for an action by a physical button press on a node. Says the "
         "action out loud and waits. Only confirmed=true means yes; a spoken yes doesn't count. "
         "Don't retry after a refusal or a timeout unless the person asks.",
         ("action", f"What will happen if allowed, concrete and complete, at most {MAX_ACTION} "
                    "characters, e.g. 'push three commits to the main branch'."),
         {"timeout_s": {"type": "integer", "minimum": CONFIRM_MIN_S, "maximum": CONFIRM_MAX_S,
                        "default": CONFIRM_DEFAULT_S, "description": "Seconds to wait for the press."}}),
    tool("show", "Leave a short written message for a room. Today it appears as a Home Assistant "
         "notification, silently.", ("text", f"The message, at most {MAX_SHOW} characters.")),
]
HANDLERS = {"speak": speak, "ask": ask, "confirm": confirm, "show": show}


# ---- MCP over stdio --------------------------------------------------------

def call_tool(cancel, name, args):
    try:
        result = HANDLERS[name](cancel, **args)
        error = False
    except VoiceError as e:
        result, error = {"error": str(e)}, True
    except TypeError as e:
        log(traceback.format_exc())
        result, error = {"error": f"Bad arguments: {e}"}, True
    except Exception as e:
        log(traceback.format_exc())
        result, error = {"error": f"Home Assistant call failed: {e}"}, True
    log(f"{name} -> {'error: ' + result['error'] if error else 'ok'}")
    return {"content": [{"type": "text", "text": json.dumps(result)}],
            "structuredContent": result, "isError": error}


class Server:
    def __init__(self, out):
        self.out = out
        self.lock = threading.Lock()
        self.calls = {}  # request id -> (thread, cancel event)

    def send(self, mid, result=None, error=None):
        msg = {"jsonrpc": "2.0", "id": mid, **({"error": error} if error else {"result": result})}
        with self.lock:
            self.out.write(json.dumps(msg) + "\n")
            self.out.flush()

    def handle(self, msg):
        method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
        if method == "notifications/cancelled":
            if call := self.calls.get(params.get("requestId")):
                call[1].set()
        elif mid is None:
            return  # other notifications, e.g. notifications/initialized
        elif method == "initialize":
            wanted = params.get("protocolVersion")
            self.send(mid, {
                "protocolVersion": wanted if wanted in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "neural-node-voice", "version": "0.1.0"}})
        elif method == "ping":
            self.send(mid, {})
        elif method == "tools/list":
            self.send(mid, {"tools": TOOLS})
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if name not in HANDLERS or not isinstance(args, dict):
                self.send(mid, error={"code": -32602, "message": f"Unknown tool or bad arguments: {name}"})
                return
            cancel = threading.Event()
            thread = threading.Thread(target=self.run, args=(mid, cancel, name, args), daemon=True)
            self.calls[mid] = (thread, cancel)
            thread.start()
        else:
            # Includes server/discover: newer clients then fall back to initialize.
            self.send(mid, error={"code": -32601, "message": f"Method not found: {method}"})

    def run(self, mid, cancel, name, args):
        try:
            result = call_tool(cancel, name, args)
            if not cancel.is_set():
                self.send(mid, result)
        finally:
            self.calls.pop(mid, None)

    def serve(self, lines):
        try:
            for line in lines:
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line)
                    if not isinstance(msg, dict):
                        raise ValueError
                except ValueError:
                    self.send(None, error={"code": -32700, "message": "Parse error"})
                    continue
                self.handle(msg)
        finally:
            # Let a waiting confirm() withdraw its request before the process goes.
            calls = list(self.calls.values())
            for _, cancel in calls:
                cancel.set()
            for thread, _ in calls:
                thread.join(2)


# ---- PreToolUse hook -------------------------------------------------------

GIT_PUSH = re.compile(r"\bgit\b[^;&|\n]*?\bpush\b")


def needs_confirm(tool_name, tool_input, sandbox):
    """What to say if this tool call needs a button press, else None."""
    if tool_name == "Bash":
        command = (tool_input.get("command") or "").replace("\\\n", " ")
        # `git stash push` sends nothing anywhere.
        if GIT_PUSH.search(re.sub(r"\bstash\s+push\b", "stash", command)):
            return f"run git push in {sandbox.name}"
        return None
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if tool_name not in ("Write", "Edit", "NotebookEdit") or not path:
        return None
    target = (sandbox / os.path.expanduser(path)).resolve()
    # Claude's own settings count as outside: editing them could remove this hook.
    # Only .claude below the sandbox counts: a worktree project itself lives in .claude/worktrees/.
    if target.is_relative_to(sandbox) and target.name != ".mcp.json" and sandbox.name != ".claude" \
            and ".claude" not in target.relative_to(sandbox).parts:
        return None
    return f"write the file {target.name} in the folder {target.parent.name or 'root'}"


def gate(stdin):
    """Exit status for the hook. Prints a deny decision, or nothing to leave the call to Claude
    Code's usual permission rules: a button press never grants more than those do."""
    event = json.load(stdin)
    sandbox = Path(arg_value("--sandbox") or os.environ.get("CLAUDE_PROJECT_DIR") or event["cwd"])
    action = needs_confirm(event["tool_name"], event.get("tool_input") or {}, sandbox.expanduser().resolve())
    if not action:
        return 0
    answer = confirm(threading.Event(), action[:MAX_ACTION], os.environ.get("VOICE_ROOM"))
    if answer["confirmed"]:
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": f"Not confirmed on the voice node. {answer['reason']} "
                                    "Don't retry or work around it; tell the person."}}))
    return 0


def main():
    if sys.argv[1:2] == ["gate"]:
        def give_up(*_):
            print("voice_mcp: confirmation took too long", file=sys.stderr, flush=True)
            os._exit(2)
        signal.signal(signal.SIGALRM, give_up)
        signal.alarm(GATE_DEADLINE_S)
        try:
            return gate(sys.stdin)
        except BaseException:
            log(traceback.format_exc())
            return 2  # blocks the tool call
    out, sys.stdout = sys.stdout, sys.stderr  # nothing but MCP messages on stdout

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        Server(out).serve(sys.stdin)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
