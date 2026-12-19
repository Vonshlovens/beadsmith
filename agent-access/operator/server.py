"""Private operator console. Forward the same TCP port over SSH to 127.0.0.1."""

import json
import os
import re
import secrets
import socket
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TTL = 900
COOKIE = "__Host-beadsmith-operator"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/app.css": ("app.css", "text/css"),
}


def credential(path):
    if not os.path.isabs(path):
        raise ValueError("Absolute credential path required")
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        info = os.fstat(f.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_mode & 0o077
            or info.st_uid not in (0, os.geteuid())
        ):
            raise ValueError("Expected private operator credential")
        # Provision with at least 32 random bytes encoded as hex or base64.
        token = f.read(4098)
        if not re.fullmatch(rb"[!-~]{32,4096}\n?", token):
            raise ValueError("Invalid operator credential")
        return token.rstrip(b"\n")


class RequestError(Exception):
    pass


def helper(path, message):
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(15)
            sock.connect(path)
            sock.sendall(json.dumps(message).encode() + b"\n")
            with sock.makefile("rb") as stream:
                line = stream.readline(4 * 1024 * 1024)
        if not line.endswith(b"\n"):
            raise ValueError
        result = json.loads(line)
        if isinstance(result.get("error"), str):
            raise RequestError(409, result["error"])
        if message["op"] == "status":
            for field in ("environments", "bindings"):
                if not isinstance(result[field], list):
                    raise TypeError
        elif result.get("ok") is not True:
            raise ValueError
        return result
    except (OSError, TypeError, ValueError, AttributeError, KeyError, RecursionError):
        raise RequestError(
            502, "No valid reply from the access service. Refresh before retrying."
        )


def action(path, data):
    op = data.get("op")
    invalid = RequestError(400, "Invalid access request.")
    if not data.get("env") or any(not v.isprintable() for v in data.values()):
        raise invalid
    if op in ("approve", "deny", "revoke"):
        if set(data) != {"op", "env", "ref"} or (op != "revoke" and not data["ref"]):
            raise invalid
    elif op == "policy":
        if (
            set(data) != {"op", "env", "create", "attach", "code", "fingerprint"}
            or data["create"] not in ("auto", "approval", "deny")
            or data["attach"] not in ("bound", "approval", "deny")
        ):
            raise invalid
        fingerprint = data.pop("fingerprint")
        status = helper(path, {"op": "status"})
        env = next((e for e in status["environments"] if e["id"] == data["env"]), None)
        if not env or env["status"] not in ("active", "pending"):
            raise RequestError(
                409, "Environment unavailable. Refresh and review access."
            )
        if env["kind"] == "device" and env["status"] == "pending":
            if (
                not fingerprint
                or fingerprint != env["fingerprint"]
                or not data["code"]
                or not secrets.compare_digest(
                    data["code"].encode(), env["code"].encode()
                )
            ):
                raise RequestError(
                    409, "Check the fingerprint and pairing code. Refresh if expired."
                )
        elif data["code"] or fingerprint:
            raise invalid
    else:
        raise invalid
    return helper(path, data)


class Console(ThreadingHTTPServer):
    def __init__(self, port, path, token_file):
        if not os.path.isabs(path):
            raise ValueError("Absolute helper socket path required")
        self.path = path
        self.token = credential(token_file)
        self.sessions = {}
        self.lock = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)
        self.host = "127.0.0.1" + (
            f":{self.server_port}" if self.server_port != 80 else ""
        )


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        # Never log request targets, headers or credentials.
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; "
            "style-src 'self'; connect-src 'self'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'none'",
        )
        super().end_headers()

    def reply(self, status, data, mime="application/json", cookie=None):
        if mime == "application/json":
            data = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        if cookie is not None:
            age = TTL if cookie else 0
            self.send_header(
                "Set-Cookie",
                f"{COOKIE}={cookie}; Path=/; Max-Age={age}; "
                "HttpOnly; SameSite=Strict; Secure",
            )
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if (
            self.headers.get_all("Host") != [self.server.host]
            or self.path not in ASSETS
        ):
            return self.reply(404, {})
        file, mime = ASSETS[self.path]
        self.reply(200, Path(__file__).with_name(file).read_bytes(), mime)

    def do_POST(self):
        try:
            self.api()
        except RequestError as err:
            self.reply(err.args[0], {"error": err.args[1]})
        except (ValueError, RecursionError, KeyError, TypeError, AttributeError):
            self.reply(400, {"error": "Invalid message."})

    def api(self):
        server = self.server
        h = self.headers
        if (
            self.path != "/api"
            or h.get_all("Host") != [server.host]
            or h.get_all("Origin") != ["http://" + server.host]
            or h.get_all("Sec-Fetch-Site", ["same-origin"]) != ["same-origin"]
            or h.get_all("Content-Type") != ["application/json"]
            or "Transfer-Encoding" in h
            or len(h.get_all("Content-Length", [])) != 1
            or not re.fullmatch("[0-9]{1,5}", h["Content-Length"])
            or int(h["Content-Length"]) > 16384
        ):
            raise RequestError(403, "Request refused.")
        data = json.loads(self.rfile.read(int(h["Content-Length"])).decode())
        if not isinstance(data, dict) or not all(
            isinstance(v, str) for v in data.values()
        ):
            raise ValueError
        op = data.get("op")
        token = data.pop("token", "").encode()
        cookies = [
            part.strip().split("=", 1)[1]
            for line in h.get_all("Cookie", [])
            for part in line.split(";")
            if part.strip().startswith(COOKIE + "=")
        ]
        sid = cookies[0] if len(cookies) == 1 else ""
        with server.lock:
            now = time.monotonic()
            for key, (_, expiry) in list(server.sessions.items()):
                if now >= expiry:
                    del server.sessions[key]
            if op == "login" and set(data) == {"op"}:
                if h.get_all("X-CSRF") != ["login"]:
                    raise RequestError(403, "Request refused.")
                if not secrets.compare_digest(token, server.token):
                    raise RequestError(401, "Invalid operator token.")
                server.sessions.pop(sid, None)
                sid = secrets.token_urlsafe(32)
                csrf = secrets.token_urlsafe(32)
                server.sessions[sid] = (csrf, now + TTL)
                return self.reply(200, {"csrf": csrf, "ttl": TTL}, cookie=sid)
            if sid not in server.sessions or h.get_all("X-CSRF") != [
                server.sessions[sid][0]
            ]:
                raise RequestError(401, "Sign in again to continue.")
            if op == "logout":
                del server.sessions[sid]
                return self.reply(200, {"ok": True}, cookie="")
        if data == {"op": "status"}:
            result = helper(server.path, data)
            # The operator must supply the challenge from the pairing terminal.
            for env in result["environments"]:
                env.pop("code", None)
        else:
            if not secrets.compare_digest(token, server.token):
                raise RequestError(403, "Re-enter your operator token to confirm.")
            result = action(server.path, data)
        self.reply(200, result)


if __name__ == "__main__":
    with Console(
        int(os.getenv("OPERATOR_PORT", "8413")),
        os.environ["OPERATOR_SOCKET"],
        os.environ["OPERATOR_TOKEN_FILE"],
    ) as console:
        console.serve_forever()
