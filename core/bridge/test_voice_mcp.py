"""voice_mcp.py against a mock Home Assistant (SQU-17). No real HA, no sound.

The server runs as a real subprocess speaking MCP on stdin/stdout. The mock serves the REST
endpoints and the one WebSocket command it uses, and plays the node firmware's part for confirm().

  python3 -m unittest discover -s core/bridge -p 'test_*.py' -v
"""
import base64
import hashlib
import http.server
import json
import os
import queue
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent / "addon" / "neural_core" / "voice_mcp.py"
TOKEN = "test-token"


class Node:
    def __init__(self, key, area, features=3, confirm=True):
        self.key, self.area, self.features, self.confirm = key, area, features, confirm
        self.satellite = f"assist_satellite.{key}"
        # Entity ids deliberately unlike the firmware names: discovery must not rely on them.
        self.request, self.reply = f"text.{key}_renamed_a", f"sensor.{key}_renamed_b"


class MockHA:
    def __init__(self):
        self.reset()

    def reset(self):
        self.nodes = [Node("bed", "Bedroom")]
        self.state = {}
        self.calls = []  # (service, data)
        self.on_announce = None  # called while the node is "speaking"
        self.announce_status = 200
        self.ask_response = (200, {"sentence": "yes please", "id": None, "slots": {}})
        self.arm = True  # False: the node never takes the confirm request
        for n in self.nodes:
            self.add(n)

    def add(self, n):
        self.state.update({n.satellite: "idle", n.request: "", n.reply: "unknown"})

    def press(self, node=None):
        """What the firmware does for a press after the prompt has played."""
        n = node or self.nodes[0]
        if self.state[n.request]:
            self.state[n.reply] = self.state[n.request]
            self.state[n.request] = ""

    def services(self, name):
        return [d for s, d in self.calls if s == name]

    def handle(self, method, path, body):
        if method == "GET" and path.startswith("/api/states/"):
            entity = path.rsplit("/", 1)[1]
            return (200, {"state": self.state[entity]}) if entity in self.state else (404, {})
        if path == "/api/template":
            return 200, [{"entity_id": n.satellite, "device_id": f"dev_{n.key}", "area": n.area,
                          "name": f"{n.key} node", "features": n.features} for n in self.nodes]
        service = path.partition("?")[0].removeprefix("/api/services/")
        self.calls.append((service, body))
        if service == "text/set_value":
            if self.arm or not body["value"]:
                self.state[body["entity_id"]] = body["value"]
            return 200, []
        if service == "assist_satellite/announce":
            if self.announce_status != 200:
                return self.announce_status, {"message": ""}
            if self.on_announce:
                self.on_announce()
            return 200, []
        if service == "assist_satellite/ask_question":
            status, response = self.ask_response
            return status, {"changed_states": [], "service_response": response}
        if service == "persistent_notification/create":
            return 200, []
        return 400, {"message": f"unknown {service}"}

    def registry(self):
        out = []
        for n in self.nodes:
            if n.confirm:
                out += [{"entity_id": n.request, "device_id": f"dev_{n.key}",
                         "original_name": "Confirm request", "disabled_by": None},
                        {"entity_id": n.reply, "device_id": f"dev_{n.key}",
                         "original_name": "Confirmed", "disabled_by": None}]
        return out


HA = MockHA()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/api/websocket":
            return self.websocket()
        self.rest("GET")

    def do_POST(self):
        self.rest("POST")

    def rest(self, method):
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            self.send_response(401)
            self.end_headers()
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"null")
        status, data = HA.handle(method, self.path, body)
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def websocket(self):
        key = self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
        self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Accept: {base64.b64encode(hashlib.sha1(key.encode()).digest()).decode()}"
                          "\r\n\r\n").encode())

        def send(msg):
            data = json.dumps(msg).encode()
            size = bytes([len(data)]) if len(data) < 126 else b"\x7e" + struct.pack(">H", len(data))
            self.wfile.write(b"\x81" + size + data)

        def recv():
            _, size = self.rfile.read(2)
            n = size & 0x7F
            if n == 126:
                n = struct.unpack(">H", self.rfile.read(2))[0]
            mask = self.rfile.read(4)
            return json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(self.rfile.read(n))))

        send({"type": "auth_required"})
        assert recv()["access_token"] == TOKEN
        send({"type": "auth_ok"})
        msg = recv()
        assert msg["type"] == "config/entity_registry/list", msg
        send({"id": msg["id"], "type": "result", "success": True, "result": HA.registry()})
        self.close_connection = True


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.env = {**os.environ, "HASS_URL": f"http://127.0.0.1:{cls.httpd.server_address[1]}",
                   "HASS_TOKEN": TOKEN, "VOICE_BUSY_WAIT_S": "1", "VOICE_POLL_S": "0.05"}
        cls.env.pop("SUPERVISOR_TOKEN", None)
        cls.env.pop("VOICE_ROOM", None)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        HA.reset()


class McpTest(Base):
    def setUp(self):
        super().setUp()
        self.proc = subprocess.Popen([sys.executable, str(SERVER)], env=self.env, text=True,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.out = queue.Queue()
        threading.Thread(target=lambda: [self.out.put(line) for line in self.proc.stdout], daemon=True).start()
        self.mid = 0

    def tearDown(self):
        self.proc.stdin.close()
        self.proc.wait(10)
        self.proc.stdout.close()

    def send(self, method, params=None, mid=None):
        msg = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})}
        if mid is not None:
            msg["id"] = mid
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def request(self, method, params=None):
        self.mid += 1
        self.send(method, params, self.mid)
        reply = json.loads(self.out.get(timeout=30))
        self.assertEqual(reply["id"], self.mid)
        return reply

    def call(self, name, **args):
        result = self.request("tools/call", {"name": name, "arguments": args})["result"]
        self.assertEqual(json.loads(result["content"][0]["text"]), result["structuredContent"])
        return result["structuredContent"], result["isError"]

    # -- protocol

    def test_initialize_and_list(self):
        r = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}})["result"]
        self.assertEqual(r["protocolVersion"], "2025-06-18")
        self.assertIn("tools", r["capabilities"])
        self.send("notifications/initialized")
        tools = self.request("tools/list")["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["speak", "ask", "confirm", "show"])
        self.assertEqual(self.request("ping")["result"], {})

    def test_unknown_version_and_methods(self):
        r = self.request("initialize", {"protocolVersion": "2099-01-01"})["result"]
        self.assertEqual(r["protocolVersion"], "2025-11-25")
        self.assertEqual(self.request("server/discover")["error"]["code"], -32601)
        self.assertEqual(self.request("tools/call", {"name": "nope"})["error"]["code"], -32602)
        self.proc.stdin.write("not json\n")
        self.proc.stdin.flush()
        self.assertEqual(json.loads(self.out.get(timeout=10))["error"]["code"], -32700)

    # -- speak, show, rooms

    def test_speak(self):
        self.assertEqual(self.call("speak", text="Build  finished."), ({"spoken": True, "room": "Bedroom"}, False))
        self.assertEqual(HA.services("assist_satellite/announce"),
                         [{"entity_id": "assist_satellite.bed", "message": "Build finished."}])

    def test_bad_input_and_unknown_tool_argument(self):
        for args in ({"text": "  "}, {"text": "x" * 501}, {"text": 5}, {"text": "hi", "volume": 3}):
            with self.subTest(args=args):
                self.assertTrue(self.call("speak", **args)[1])
        self.assertEqual(HA.calls, [])

    def test_rooms(self):
        office = Node("office", "Office")
        HA.nodes.append(office)
        HA.add(office)
        result, error = self.call("speak", text="hi")
        self.assertTrue(error)
        self.assertIn("Office", result["error"])
        self.assertIn("No voice node", self.call("speak", text="hi", room="Kitchen")[0]["error"])
        self.assertIn("No voice node", self.call("speak", text="hi", room="Bed")[0]["error"])  # no guessing
        for room in ("office", "Office Node", "assist_satellite.office"):
            self.assertFalse(self.call("speak", text="hi", room=room)[1])
        self.assertEqual({d["entity_id"] for d in HA.services("assist_satellite/announce")},
                         {"assist_satellite.office"})

    def test_offline_and_busy_nodes_say_nothing(self):
        for state, word in (("unavailable", "offline"), ("processing", "busy"), ("listening", "busy")):
            with self.subTest(state=state):
                HA.state["assist_satellite.bed"] = state  # processing: a voice turn waiting on its answer
                result, error = self.call("speak", text="hi")
                self.assertTrue(error)
                self.assertIn(word, result["error"])
                self.assertIn("error", self.call("ask", question="ok?")[0])
                self.assertFalse(self.call("confirm", action="push")[0]["confirmed"])
        self.assertEqual(HA.calls, [])

    def test_waits_for_a_busy_node(self):
        HA.state["assist_satellite.bed"] = "responding"
        threading.Timer(0.3, HA.state.__setitem__, ("assist_satellite.bed", "idle")).start()
        self.assertFalse(self.call("speak", text="hi")[1])

    def test_announce_failure(self):
        HA.announce_status = 500
        result, error = self.call("speak", text="hi")
        self.assertTrue(error)
        self.assertIn("didn't speak", result["error"])

    def test_show(self):
        result, error = self.call("show", text="Dinner at 7")
        self.assertFalse(error)
        self.assertIn("notification", result["where"])
        self.assertEqual(HA.services("persistent_notification/create")[0]["message"], "Dinner at 7")
        self.assertEqual(HA.services("assist_satellite/announce"), [])

    # -- ask

    def test_ask(self):
        self.assertEqual(self.call("ask", question="Tea or coffee?")[0],
                         {"answered": True, "room": "Bedroom", "text": "yes please"})
        self.assertEqual(HA.services("assist_satellite/ask_question")[0]["question"], "Tea or coffee?")
        self.assertEqual(HA.services("assist_satellite/start_conversation"), [])

    def test_ask_no_answer(self):
        for response in ((500, None), (200, {"sentence": ""}), (200, {"sentence": " Thank you. "}),
                         (200, {"sentence": None}), (200, None)):
            with self.subTest(response=response):
                HA.ask_response = response
                result, error = self.call("ask", question="Still there?")
                self.assertFalse(result["answered"])
                self.assertNotIn("text", result)

    def test_ask_numbers_and_other_scripts_are_answers(self):
        for sentence in ("5", "42.", "да"):
            with self.subTest(sentence=sentence):
                HA.ask_response = (200, {"sentence": sentence})
                self.assertEqual(self.call("ask", question="How many?")[0]["text"], sentence)

    # -- confirm

    def test_confirm_pressed(self):
        HA.on_announce = lambda: threading.Timer(0.2, HA.press).start()
        result, error = self.call("confirm", action="push to main.")
        self.assertEqual((result["confirmed"], error), (True, False))
        said = HA.services("assist_satellite/announce")[0]["message"]
        self.assertIn("push to main. Press the button within 30 seconds", said)
        # Armed before speaking.
        self.assertEqual([s for s, _ in HA.calls][:2], ["text/set_value", "assist_satellite/announce"])

    def test_confirm_times_out(self):
        result, error = self.call("confirm", action="push", timeout_s=1)  # clamped up to 5
        self.assertFalse(result["confirmed"])
        self.assertIn("within 5 seconds", result["reason"])
        self.assertEqual(HA.state["text.bed_renamed_a"], "")

    def test_confirm_old_press_doesnt_count(self):
        HA.state["sensor.bed_renamed_b"] = "0123456789abcdef"
        self.assertFalse(self.call("confirm", action="push", timeout_s=5)[0]["confirmed"])

    def test_confirm_voice_yes_doesnt_count(self):
        # There is no microphone in this path at all.
        self.assertFalse(self.call("confirm", action="push", timeout_s=5)[0]["confirmed"])
        self.assertEqual(HA.services("assist_satellite/ask_question"), [])

    def test_confirm_dropped_requests(self):
        for value in ("", "someone-elses-code", "unavailable"):
            with self.subTest(value=value):
                HA.on_announce = lambda: HA.state.__setitem__("text.bed_renamed_a", value)
                result = self.call("confirm", action="push")[0]
                self.assertFalse(result["confirmed"])
                self.assertIn("dropped", result["reason"])
                # Someone else's request is left alone.
                self.assertEqual(HA.state["text.bed_renamed_a"], value)
                HA.reset()

    def test_confirm_not_armed_or_not_spoken(self):
        HA.arm = False
        result = self.call("confirm", action="push")[0]
        self.assertFalse(result["confirmed"])
        self.assertEqual(HA.services("assist_satellite/announce"), [])
        HA.reset()
        HA.announce_status = 500
        self.assertFalse(self.call("confirm", action="push")[0]["confirmed"])
        self.assertEqual(HA.state["text.bed_renamed_a"], "")

    def test_confirm_without_firmware_support(self):
        HA.nodes[0].confirm = False
        result = self.call("confirm", action="push")[0]
        self.assertFalse(result["confirmed"])
        self.assertIn("no confirm button", result["reason"])
        self.assertEqual(HA.calls, [])

    def test_confirm_bad_input(self):
        for args in ({"action": ""}, {"action": "x" * 201}, {"action": "push", "timeout_s": "60"},
                     {"action": "push", "timeout_s": True}, {"action": "push", "room": "Attic"}):
            with self.subTest(args=args):
                self.assertFalse(self.call("confirm", **args)[0]["confirmed"])
        self.assertEqual(HA.calls, [])

    def test_pending_confirm_holds_the_node(self):
        HA.state["text.bed_renamed_a"] = "another-sessions-code"
        self.assertIn("waiting for a button press", self.call("speak", text="hi")[0]["error"])
        self.assertFalse(self.call("confirm", action="push")[0]["confirmed"])
        self.assertEqual(HA.calls, [])

    def test_confirm_cancelled(self):
        self.send("tools/call", {"name": "confirm", "arguments": {"action": "push"}}, mid=99)
        for _ in range(100):
            if HA.services("assist_satellite/announce"):
                break
            time.sleep(0.05)
        self.send("notifications/cancelled", {"requestId": 99})
        for _ in range(100):
            if not HA.state["text.bed_renamed_a"]:
                break
            time.sleep(0.05)
        self.assertEqual(HA.state["text.bed_renamed_a"], "")
        self.mid = 99
        self.assertEqual(self.request("ping")["result"], {})  # no reply was sent for 99

    def test_closing_the_client_withdraws_the_request(self):
        self.send("tools/call", {"name": "confirm", "arguments": {"action": "push"}}, mid=1)
        for _ in range(100):
            if HA.services("assist_satellite/announce"):
                break
            time.sleep(0.05)
        self.proc.stdin.close()
        self.proc.wait(10)
        self.assertEqual(HA.state["text.bed_renamed_a"], "")


class GateTest(Base):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sandbox = Path(tmp.name).resolve() / "work"
        self.sandbox.mkdir()
        (self.sandbox / "out").symlink_to(self.sandbox.parent)

    def gate(self, tool_name, env=None, stdin=None, **tool_input):
        event = {"tool_name": tool_name, "tool_input": tool_input, "cwd": str(self.sandbox)}
        env = {**self.env, **(env or {})}
        env.pop("CLAUDE_PROJECT_DIR", None)
        return subprocess.run([sys.executable, str(SERVER), "gate"], env=env, capture_output=True,
                              text=True, input=stdin if stdin is not None else json.dumps(event), timeout=60)

    def assertDenied(self, run):
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_harmless_calls_pass_without_a_word(self):
        for tool_name, args in (("Bash", {"command": "git status && git log"}), ("Bash", {"command": "ls"}),
                                ("Bash", {"command": "git stash push -u -m wip"}),
                                ("Write", {"file_path": str(self.sandbox / "a.txt")}),
                                ("Edit", {"file_path": "sub/a.txt"}), ("Read", {"file_path": "/etc/hosts"})):
            with self.subTest(tool_name=tool_name, **args):
                run = self.gate(tool_name, **args)
                self.assertEqual((run.returncode, run.stdout), (0, ""))
        self.assertEqual(HA.calls, [])

    def test_destructive_calls_need_the_button(self):
        for tool_name, args in (("Bash", {"command": "git push origin main"}),
                                ("Bash", {"command": "cd x && git -C /r push --force"}),
                                ("Bash", {"command": "git -C /r \\\n  push"}),
                                ("Bash", {"command": "git stash push && git push"}),
                                ("Write", {"file_path": "/etc/hosts"}),
                                ("Edit", {"file_path": "../up.txt"}),
                                ("Write", {"file_path": "out/through-a-link.txt"}),
                                ("Write", {"file_path": ".claude/settings.json"}),
                                ("NotebookEdit", {"notebook_path": "/tmp/n.ipynb"})):
            with self.subTest(tool_name=tool_name, **args):
                HA.calls.clear()
                HA.on_announce = lambda: threading.Timer(0.1, HA.press).start()
                run = self.gate(tool_name, **args)
                self.assertEqual((run.returncode, run.stdout), (0, ""), run.stderr)
                self.assertEqual(len(HA.services("assist_satellite/announce")), 1)

    def test_project_inside_a_claude_folder(self):
        worktree = self.sandbox / ".claude" / "worktrees" / "x"
        worktree.mkdir(parents=True)
        self.sandbox = worktree
        run = self.gate("Write", file_path="a.txt")
        self.assertEqual((run.returncode, run.stdout), (0, ""), run.stderr)
        self.assertEqual(HA.calls, [])
        HA.nodes[0].confirm = False
        self.assertDenied(self.gate("Write", file_path=".claude/settings.json"))
        self.sandbox = worktree.parent.parent  # .claude itself as the project
        self.assertDenied(self.gate("Write", file_path="settings.json"))

    def test_no_press_denies(self):
        HA.nodes[0].confirm = False
        self.assertDenied(self.gate("Bash", command="git push"))

    def test_unreachable_or_unconfigured_ha_denies(self):
        self.assertDenied(self.gate("Bash", env={"HASS_URL": "http://127.0.0.1:1"}, command="git push"))
        self.assertDenied(self.gate("Bash", env={"HASS_URL": "", "HASS_TOKEN": ""}, command="git push"))

    def test_broken_input_blocks(self):
        self.assertEqual(self.gate("Bash", stdin="not json").returncode, 2)

    def test_missing_env_file_blocks(self):
        run = subprocess.run([sys.executable, str(SERVER), "gate", "--env-file", "/nonexistent"],
                             env=self.env, input="{}", capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 2)


if __name__ == "__main__":
    unittest.main()
