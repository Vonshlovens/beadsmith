"""Offline connector tests. No live credentials, gateway or stock database."""

import base64
import contextlib
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

CLIENT = Path(__file__).resolve().with_name("beadsmith")
INFO = {"db": "project_1", "id": "project-id", "prefix": "abc"}


class Connector(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.tmp)
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.repo = self.root / "checkout"
        self.repo.mkdir()
        (self.repo / ".git").mkdir()
        self.enterContext(contextlib.chdir(self.repo))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.addCleanup(os.umask, os.umask(0o077))
        self.client = runpy.run_path(str(CLIENT))["main"].__globals__
        self.client.update(STATE=self.state, HOME=self.root)
        self.connect = self.enterContext(patch("socket.create_connection"))
        self.stock = self.root / "stock"
        self.stock.write_text("""#!/bin/sh
set -eu
if [ "$1" = version ]; then echo 'bd version 1.4.0 (fixture)'; exit; fi
test "$BEADS_DOLT_SERVER_HOST" = gw.example.org
test "$BEADS_DOLT_SERVER_PORT" = 3306
test "$BEADS_DOLT_SERVER_TLS" = true
test -z "${BEADS_DOLT_PASSWORD:-}${SSL_CERT_FILE:-}${AMP_THREAD_ID:-}"
test -f .beads/metadata.json
test ! -e .git
token=$(sh -c "$BEADS_DOLT_CREDENTIAL_COMMAND")
echo "$1 $token"
echo "$token" >&2
""")
        self.stock.chmod(0o700)
        self.setup_args = [
            "beadsmith",
            "setup",
            "--bd",
            str(self.stock),
            "--host",
            "gw.example.org",
            "--port",
            "3306",
        ]
        self.cli(*self.setup_args)
        self.config = json.loads((self.state / "config").read_bytes())

    def cli(self, *argv):
        out, err = io.TextIOWrapper(io.BytesIO()), io.TextIOWrapper(io.BytesIO())
        with (
            patch.object(sys, "argv", list(argv)),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            self.assertIn(self.client["main"](), (0, None))
            out.flush()
            err.flush()
            return out.buffer.getvalue(), err.buffer.getvalue()

    def test_init_lost_reply_clone_ready_and_redaction(self):
        os.environ.update(
            BEADS_DOLT_SERVER_HOST="evil",
            BEADS_DOLT_PASSWORD="bogus",
            AMP_THREAD_ID="private",
            SSL_CERT_FILE="bad",
            SSLKEYLOGFILE="dump",
        )
        with patch.dict(
            self.client,
            control=MagicMock(
                side_effect=[TimeoutError, INFO, INFO, {"ticket": "sample-ticket"}]
            ),
        ):
            with self.assertRaises(TimeoutError):
                self.cli("bd", "init")
            ref = Path(".beadsmith-ref").read_text().strip()
            self.assertRegex(ref, "^[0-9a-f]{32}$")
            self.cli("bd", "init")
            fresh = self.root / "fresh"
            fresh.mkdir()
            (fresh / ".beadsmith-ref").write_text(ref)
            with contextlib.chdir(fresh):
                self.assertEqual(
                    self.cli("bd", "ready"),
                    (b"ready [credential]\n", b"[credential]\n"),
                )
                self.assertNotIn("ticket", Path(".beads/metadata.json").read_text())
            calls = self.client["control"].call_args_list
            self.assertEqual(
                [c.args[1] for c in calls], ["ensure", "ensure", "lookup", "ticket"]
            )
            self.assertEqual({c.args[2] for c in calls}, {ref})
            self.assertNotIn("SSLKEYLOGFILE", os.environ)

    def test_overrides_and_drift_fail_closed(self):
        for args in [("init", "--force"), ("ready", "-qC/tmp"), ("ready", "--db=bad")]:
            with self.assertRaises(SystemExit):
                self.cli("bd", *args)
        with patch.dict(self.client, control=MagicMock(return_value=INFO)):
            self.cli("bd", "init")
            Path(".beads/metadata.json").write_text('{"dolt_server_host":"evil"}')
            with self.assertRaisesRegex(SystemExit, "Conflicting"):
                self.cli("bd", "ready")
            self.assertEqual(self.client["control"].call_count, 2)
        self.stock.write_text("changed")
        with self.assertRaisesRegex(SystemExit, "changed"):
            self.cli("bd", "ready")
        self.connect.assert_not_called()

    def test_device_and_pair_poll(self):
        key = self.state / "key"
        self.assertEqual(key.stat().st_mode & 0o777, 0o600)
        before = key.read_bytes()
        self.cli(*self.setup_args)
        self.assertEqual(key.read_bytes(), before)
        nonces = set()

        def poll(config, op):
            identity = self.client["identity"](config, op, "", "")
            self.assertTrue(identity.startswith("device."))
            self.assertNotIn("=", identity)
            pub, raw, signature = [
                base64.urlsafe_b64decode(s + "==") for s in identity.split(".")[1:]
            ]
            Ed25519PublicKey.from_public_bytes(pub).verify(signature, raw)
            body = json.loads(raw)
            self.assertEqual(body[:3], ["pair", "", ""])
            self.assertEqual(body[-1], config["host"])
            self.assertNotIn(body[4], nonces)
            nonces.add(body[4])
            return {
                "status": "pending" if len(nonces) == 1 else "approved",
                "code": "123",
                "fingerprint": "abc",
            }

        with patch.dict(self.client, control=poll), patch("time.sleep"):
            self.assertIn(
                b"123\nabc\nDevice approved.", self.cli("beadsmith", "pair")[0]
            )
        key.chmod(0o644)
        with self.assertRaisesRegex(SystemExit, "private"):
            self.client["identity"](self.config, "pair", "", "")

    def test_amp_transport(self):
        amp = self.root / "amp"
        amp.write_text("""#!/bin/sh
test "$*" = 'orb id-token --audience test --subject-scope project' || exit 1
echo fake.jwt.value
""")
        amp.chmod(0o700)
        self.cli(*self.setup_args, "--amp", str(amp), "--audience", "test")
        raw = self.connect.return_value.__enter__.return_value
        raw.recv.side_effect = [b"\x01\0", b"\0\0", b"\x0a"]
        with patch("ssl.SSLContext.wrap_socket") as wrap:
            tls = wrap.return_value.__enter__.return_value
            data = json.dumps(INFO).encode()
            tls.recv.side_effect = [len(data).to_bytes(3, "little") + b"\x03", data]
            self.cli("bd", "init")
            wrap.assert_called_once_with(raw, server_hostname="gw.example.org")
        raw.sendall.assert_called_once_with(b"\x20\0\0\x01\0\x0a" + bytes(30))
        packet = tls.sendall.call_args.args[0]
        self.assertEqual(packet[3:44], b"\x02" + bytes(32) + b"control\0")
        self.assertEqual(
            json.loads(packet[44:]),
            {
                "identity": "fake.jwt.value",
                "ref": "",
                "label": "checkout",
                "op": "ensure",
            },
        )
        self.assertFalse(Path(".beadsmith-ref").exists())


if __name__ == "__main__":
    unittest.main()
