"""Authority and recovery contracts using the real SQLite registry."""

import contextlib
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

import access
import recovery
import server


class Registry(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "source"
        self.source.mkdir()
        self.state = self.source / "state"
        server.initialize(self.state)
        self.db = self.enterContext(contextlib.closing(server.connect(self.state)))
        self.storage = Mock()
        self.service = access.Access(self.db, {"amp": []}, self.storage)
        self.principal = self.enterContext(patch("identity.verify"))
        self.env = "device:" + "a" * 64
        self.ref = "c" * 32
        self.pid = uuid.uuid4()
        self.storage.open.return_value = {
            "db": "sample",
            "id": str(self.pid),
            "prefix": "test",
        }
        self.storage.credentials.return_value = ("sample", "fixture")

    def call(self, op):
        self.principal.return_value = self.env, self.ref, "Display label"
        return server.dispatch(self.service, False, {"op": op})

    def operator(self, op, **kwargs):
        return server.dispatch(self.service, True, dict(op=op, env=self.env, **kwargs))

    def pair(self, create="auto"):
        code = self.call("pair")["code"]
        args = {"code": code, "create": create, "attach": "bound"}
        self.assertEqual(self.operator("policy", **args), {"ok": True})
        self.assertIn("error", self.operator("policy", **args))

    def project(self, name, creator):
        self.db.execute(
            "INSERT INTO projects VALUES(?, 'sample','ready','anchor',?,'test',?)",
            (name, str(self.pid), creator),
        )

    def test_link_is_never_create_authority(self):
        self.pair()
        self.ref = "project:" + self.pid.hex
        self.assertIn("error", self.call("ensure"))
        self.project("amp:other:project", "amp:other")
        self.assertIn("error", self.call("ensure"))
        self.assertIn("error", self.call("ticket"))
        self.storage.open.assert_not_called()
        self.operator("approve", ref=self.ref)
        grant = self.call("ticket")["grant"]
        self.assertTrue(access.valid(self.db, grant))
        self.operator("revoke", ref=self.ref)
        self.assertFalse(access.valid(self.db, grant))
        self.assertIn("error", self.call("ensure"))

    def test_pending_creation_cannot_turn_into_attachment(self):
        self.pair("approval")
        self.assertIn("error", self.call("lookup"))
        self.assertIn("error", self.call("ensure"))
        self.project("local:" + self.ref, "device:other")
        self.operator("approve", ref=self.ref)
        self.assertIn("error", self.call("ensure"))
        self.storage.open.assert_not_called()

    def test_restore_cannot_resurrect_grants(self):
        self.pair()
        self.project("local:" + self.ref, "device:other")
        self.call("ensure")
        self.operator("approve", ref=self.ref)
        grant = self.call("ticket")["grant"]
        self.assertTrue(access.valid(self.db, grant))
        (self.source / "db").mkdir()
        (self.source / "db/data").write_bytes(b"paired")
        backup = self.root / "backup"
        digest = recovery.snapshot(self.source, backup)
        self.operator("revoke", ref="")
        dest = self.root / "restore"
        recovery.stage(backup, dest, digest)
        with contextlib.closing(server.connect(dest / "locked/state")) as db:
            self.assertFalse(access.valid(db, grant))
            self.assertEqual(
                db.execute("SELECT stage FROM projects").fetchone(), ("quarantine",)
            )
            self.assertEqual(
                db.execute("SELECT status,token FROM bindings").fetchone(),
                ("revoked", None),
            )
        with self.assertRaises(ValueError):
            recovery.stage(backup, dest, digest)
        (backup / "data/db/data").write_bytes(b"different")
        with self.assertRaises(ValueError):
            recovery.stage(backup, self.root / "other", digest)
        with self.assertRaises(FileExistsError):
            server.initialize(self.state)
