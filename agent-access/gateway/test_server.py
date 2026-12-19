"""Disposable socket peers only. OpenSSL CLI generates a test certificate."""

import asyncio
import json
import socket
import ssl
import subprocess
import tempfile
import unittest
from contextlib import closing, suppress
from pathlib import Path

import pymysql
import server as gw

REQUEST = {
    "op": "ticket",
    "identity": "example\nidentity",
    "ref": "",
    "label": "example",
}
OK = b"\0\0\0\x02\0\0\0"
SSL_REQUEST = (0xA00).to_bytes(4, "little") + bytes(28)


class GatewayTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        directory = Path(cls.temp.name)
        cls.path = str(directory / "helper.sock")
        cert, key = directory / "cert", directory / "key"
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "ec",
                "-pkeyopt",
                "ec_paramgen_curve:P-256",
                "-nodes",
                "-keyout",
                key,
                "-out",
                cert,
                "-subj",
                "/CN=localhost",
                "-addext",
                "subjectAltName=IP:127.0.0.1",
            ],
            stderr=subprocess.PIPE,
            check=True,
        )
        cls.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cls.tls.load_cert_chain(cert, key)
        cls.trust = ssl.create_default_context(cafile=cert)

    async def helper(self, reader, writer):
        with closing(writer):
            data = json.loads(await reader.readline())
            self.requests.append(data)
            reply = self.replies[data["op"]]
            if reply is not None:
                writer.write(json.dumps(reply).encode() + b"\n")

    async def dolt(self, reader, writer):
        with closing(writer), suppress(EOFError, ConnectionError):
            writer.write(gw.frame(0, gw.greeting()))
            self.logins.append(await gw.packet(reader, 1, 4096))
            writer.write(gw.frame(2, OK))
            while True:
                self.commands.append(await gw.packet(reader, 0, gw.MAX_COMMAND))
                writer.write(gw.frame(1, OK))

    async def asyncSetUp(self):
        self.requests, self.logins, self.commands = [], [], []
        info = {"db": "project", "id": "id", "prefix": "test"}
        self.replies = {
            "ticket": {
                "db": "project",
                "user": "scoped",
                "password": "fixture",
                "ttl": 10,
                "grant": "g",
            },
            "valid": {"ok": True},
            "ensure": info,
            "lookup": info,
            "pair": {"code": "123", "fingerprint": "sample", "status": "pending"},
        }
        await self.enterAsyncContext(
            await asyncio.start_unix_server(self.helper, self.path)
        )
        db = await self.enterAsyncContext(
            await asyncio.start_server(self.dolt, gw.HOST, 0)
        )
        self.gateway = gw.Gateway(self.path, db.sockets[0].getsockname()[1])
        listener = self.enterContext(socket.create_server((gw.HOST, 0)))
        self.port = listener.getsockname()[1]
        self.task = asyncio.create_task(self.gateway.serve(listener, self.tls))

    async def asyncTearDown(self):
        self.task.cancel()
        with suppress(asyncio.CancelledError):
            await self.task

    async def connect(self, request=SSL_REQUEST):
        reader, writer = await asyncio.open_connection(gw.HOST, self.port)
        self.addCleanup(writer.close)
        await gw.packet(reader, 0, 4096)
        if request:
            writer.write(gw.frame(1, request))
            await writer.start_tls(self.trust, server_hostname=gw.HOST)
        return reader, writer

    async def control(self, obj):
        reader, writer = await self.connect()
        data = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        writer.write(gw.frame(2, gw.CONTROL + data))
        reply = json.loads(await gw.packet(reader, 3, gw.MAX_LOGIN))
        writer.close()
        return reply

    async def data(self, token, expected=OK):
        request = (0x8A08).to_bytes(4, "little") + bytes(28)
        reader, writer = await self.connect(request)
        writer.write(gw.frame(2, request + token.encode() + b"\0\0project\0"))
        self.assertEqual(await gw.packet(reader, 3, 4096), expected)
        return reader, writer

    async def test_control(self):
        for op in ("ensure", "lookup", "pair"):
            request = dict(REQUEST, op=op)
            self.assertEqual(await self.control(request), self.replies[op])
            self.assertEqual(self.requests[-1], request)
        self.replies["lookup"] = {"error": "not initialized"}
        self.assertEqual(
            await self.control(dict(REQUEST, op="lookup")), self.replies["lookup"]
        )
        self.replies["ensure"]["password"] = "private"
        self.assertEqual(
            await self.control(dict(REQUEST, op="ensure")), {"error": "unavailable"}
        )
        self.assertEqual((await self.control(REQUEST)).keys(), {"ticket"})

    async def test_reject_before_helper(self):
        for obj in (
            dict(REQUEST, op="valid"),
            dict(REQUEST, extra="x"),
            dict(REQUEST, ref=1),
            {},
            [],
            b'{"op":"ensure",' + json.dumps(REQUEST).encode()[1:],
        ):
            self.assertIn("error", await self.control(obj))
        reader, writer = await self.connect(None)
        writer.write(gw.frame(1, bytes(32)))
        self.assertEqual(await reader.read(1), b"")
        self.assertEqual(self.requests, [])

    async def test_pymysql_and_reconnect(self):
        token = (await self.control(REQUEST))["ticket"]

        def query(user, database, password=""):
            with pymysql.connect(
                host=gw.HOST,
                port=self.port,
                user=user,
                database=database,
                password=password,
                ssl=self.trust,
                read_timeout=3,
            ) as db:
                db.ping(reconnect=False)

        for args in [
            ("invalid", "project"),
            (token, "other"),
            (token, "project", "secret"),
        ]:
            with self.assertRaises(pymysql.OperationalError) as err:
                await asyncio.to_thread(query, *args)
            self.assertEqual(err.exception.args[0], 1045)
        self.assertFalse(self.logins)
        for _ in range(2):
            await asyncio.to_thread(query, token, "project")
        self.assertEqual(self.requests[1:], [{"op": "valid", "grant": "g"}] * 2)
        self.assertEqual(len(self.logins), 2)
        for login in self.logins:
            self.assertTrue(login[32:].startswith(b"scoped\0\x14"))
            self.assertEqual(login[60:], b"project\0mysql_native_password\0")
            self.assertNotIn(token.encode(), login)
        self.assertIn(b"\x0e", self.commands)

    async def test_command_boundary(self):
        token = (await self.control(REQUEST))["ticket"]
        for bad in (
            gw.frame(0, b"\x11other"),
            gw.frame(0, b"\x02other"),
            gw.frame(1, b"\x03query"),
            bytes(4),
            b"\xff\xff\xff\0",
        ):
            reader, writer = await self.data(token)
            writer.write(bad)
            self.assertEqual(await asyncio.wait_for(reader.read(1), 2), b"")
        self.assertEqual(self.commands, [])

    async def test_revoke_while_partial_command(self):
        token = (await self.control(REQUEST))["ticket"]
        reader, writer = await self.data(token)
        writer.write(b"\x40\0\0\0\x03")
        self.replies["valid"] = {"error": "revoked"}
        self.assertEqual(await asyncio.wait_for(reader.read(1), 2), b"")
        self.assertNotIn(token, self.gateway.tickets)
        self.assertEqual(self.commands, [])
        await self.data(token, gw.DENIED)
        self.assertEqual(len(self.logins), 1)

    async def test_expiry_and_validation_failure(self):
        self.replies["ticket"]["ttl"] = 0.5
        token = (await self.control(REQUEST))["ticket"]
        reader, _ = await self.data(token)
        self.assertEqual(await asyncio.wait_for(reader.read(1), 2), b"")
        self.assertNotIn(token, self.gateway.tickets)
        await self.data(token, gw.DENIED)
        for malformed in ({"ok": 1}, None):
            self.replies["valid"] = malformed
            token = (await self.control(REQUEST))["ticket"]
            await self.data(token, gw.DENIED)
            self.assertNotIn(token, self.gateway.tickets)
        self.assertEqual(len(self.logins), 1)


if __name__ == "__main__":
    unittest.main()
