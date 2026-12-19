import json
import secrets
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from socketserver import StreamRequestHandler, UnixStreamServer

from server import Console, credential


class Fixture(StreamRequestHandler):
    def handle(self):
        request = json.loads(self.rfile.readline())
        self.server.messages.append(request)
        reply = self.server.status if request["op"] == "status" else self.server.result
        self.wfile.write(json.dumps(reply).encode() + b"\n")


class OperatorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "token"
        self.token = secrets.token_urlsafe(32)
        self.file.touch(mode=0o600)
        self.file.write_text(self.token + "\n")
        path = tmp.name + "/socket"
        self.helper = UnixStreamServer(path, Fixture)
        self.helper.messages = []
        self.helper.status = {
            "host": "example.test",
            "audience": "test",
            "bindings": [],
            "environments": [
                {
                    "id": "device1",
                    "kind": "device",
                    "label": "Laptop",
                    "status": "pending",
                    "code": "123456",
                    "fingerprint": "AB:CD",
                    "create": "deny",
                    "attach": "deny",
                }
            ],
        }
        self.helper.result = {"ok": True}
        self.console = Console(0, path, self.file)
        for server in (self.helper, self.console):
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            threading.Thread(
                target=server.serve_forever, args=(0.01,), daemon=True
            ).start()
        self.headers = {
            "Origin": "http://" + self.console.host,
            "X-CSRF": "login",
            "Content-Type": "application/json",
        }

    def post(self, data, expected=200, **headers):
        conn = HTTPConnection(self.console.host, timeout=3)
        try:
            conn.request("POST", "/api", json.dumps(data), self.headers | headers)
            response = conn.getresponse()
            self.assertEqual(response.status, expected)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertIn(
                "frame-ancestors 'none'", response.headers["Content-Security-Policy"]
            )
            self.cookie = response.headers.get("Set-Cookie")
            return json.loads(response.read())
        finally:
            conn.close()

    def login(self):
        self.headers["X-CSRF"] = "login"
        result = self.post({"op": "login", "token": self.token})
        for flag in ("HttpOnly", "Secure", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, self.cookie)
        self.headers.update(
            {"Cookie": self.cookie.split(";")[0], "X-CSRF": result["csrf"]}
        )

    def test_protected_file(self):
        self.file.chmod(0o644)
        with self.assertRaises(ValueError):
            credential(self.file)
        self.file.chmod(0o600)
        self.file.write_text("short")
        with self.assertRaises(ValueError):
            credential(self.file)

    def test_boundary(self):
        self.assertEqual(self.console.server_address[0], "127.0.0.1")
        self.post({"op": "status"}, 401)
        self.post({"op": "login", "token": "wrong"}, 401)
        login = {"op": "login", "token": self.token}
        for headers in [
            {"Host": "evil.test"},
            {"Origin": "null"},
            {"Origin": "http://127.0.0.1:2"},
            {"Content-Type": "text/plain"},
            {"Sec-Fetch-Site": "cross-site"},
            {"X-CSRF": ""},
        ]:
            self.post(login, 403, **headers)
        self.login()
        self.post({"op": "status"}, 401, **{"X-CSRF": "wrong"})
        self.post({"op": "logout"})
        self.assertIn("Max-Age=0", self.cookie)
        self.post({"op": "status"}, 401)
        self.login()
        sid = next(iter(self.console.sessions))
        self.console.sessions[sid] = (self.headers["X-CSRF"], 0)
        self.post({"op": "status"}, 401)
        self.assertFalse(self.helper.messages)

    def test_pairing(self):
        self.login()
        self.assertNotIn("code", self.post({"op": "status"})["environments"][0])
        policy = {
            "op": "policy",
            "env": "device1",
            "code": "123456",
            "fingerprint": "AB:CD",
            "create": "auto",
            "attach": "bound",
            "token": self.token,
        }
        self.post(policy | {"create": "override"}, 400)
        self.post(policy | {"fingerprint": "wrong"}, 409)
        self.post(policy | {"code": ""}, 409)
        self.assertTrue(all(m == {"op": "status"} for m in self.helper.messages))
        self.post(policy)
        self.assertEqual(
            self.helper.messages[-1],
            {
                "op": "policy",
                "env": "device1",
                "create": "auto",
                "attach": "bound",
                "code": "123456",
            },
        )
        self.helper.status["environments"][0]["status"] = "active"
        self.post(policy, 400)
        self.post(policy | {"code": "", "fingerprint": ""})
        self.assertEqual(self.helper.messages[-1]["code"], "")

    def test_actions(self):
        self.login()
        for op, ref in [
            ("approve", "p"),
            ("deny", "p"),
            ("revoke", "p"),
            ("revoke", ""),
        ]:
            msg = {"op": op, "ref": ref, "env": "device1"}
            self.post(msg, 403)
            self.post(msg | {"token": "wrong"}, 403)
            self.post(msg | {"token": self.token, "extra": "ignored"}, 400)
            self.post(msg | {"token": self.token})
            self.assertEqual(self.helper.messages, [msg])
            self.helper.messages.clear()
        self.post(
            {"op": "approve", "env": "device1", "ref": "", "token": self.token}, 400
        )
        self.post(
            {"op": "admin", "env": "device1", "ref": "p", "token": self.token}, 400
        )
        self.assertFalse(self.helper.messages)
        self.helper.result = {"error": "Request expired"}
        self.assertEqual(
            self.post(msg | {"token": self.token}, 409), self.helper.result
        )
        self.helper.result = {}
        self.post(msg | {"token": self.token}, 502)
