"""TLS ticket endpoint for bd. Only the helper chooses Dolt credentials.

The isolated Dolt listener must enforce per-database grants: a command filter
is not SQL authorization. Neither compression nor local file uploads are
negotiated. Only single-packet commands are supported.
"""

import asyncio
import json
import math
import os
import secrets
import socket
import ssl
import struct
from contextlib import closing
from dataclasses import dataclass

from pymysql._auth import scramble_native_password
from pymysql.constants import CLIENT, COMMAND

HOST = "127.0.0.1"
MAX_CONNECTIONS = 64
MAX_TICKETS = 4096
MAX_LOGIN = 65536
MAX_COMMAND = 4 * 1024 * 1024
CONTROL = bytes(32) + b"control\0"
DENIED = b"\xff\x15\x04#28000denied"
PLUGIN = b"mysql_native_password\0"
HELLO = struct.Struct("<I8sBHBHHB10x12sB")
REQUIRED = CLIENT.PROTOCOL_41 | CLIENT.SSL
BACKEND = (
    CLIENT.LONG_PASSWORD
    | CLIENT.LONG_FLAG
    | CLIENT.PROTOCOL_41
    | CLIENT.SECURE_CONNECTION
    | CLIENT.CONNECT_WITH_DB
    | CLIENT.TRANSACTIONS
    | CLIENT.MULTI_RESULTS
    | CLIENT.PLUGIN_AUTH
)
OFFER = (
    BACKEND
    | CLIENT.SSL
    | CLIENT.PLUGIN_AUTH_LENENC_CLIENT_DATA
    | CLIENT.CONNECT_ATTRS
    | CLIENT.PS_MULTI_RESULTS
)
COMMANDS = {
    COMMAND.COM_QUIT,
    COMMAND.COM_INIT_DB,
    COMMAND.COM_QUERY,
    COMMAND.COM_PING,
    COMMAND.COM_STMT_PREPARE,
    COMMAND.COM_STMT_EXECUTE,
    COMMAND.COM_STMT_SEND_LONG_DATA,
    COMMAND.COM_STMT_CLOSE,
    COMMAND.COM_STMT_RESET,
    COMMAND.COM_STMT_FETCH,
    0x1F,  # COM_RESET_CONNECTION
}


def frame(seq, payload):
    return len(payload).to_bytes(3, "little") + bytes([seq]) + payload


def length(header, seq, maximum):
    size = int.from_bytes(header[:3], "little")
    if header[3] != seq or not 0 < size <= maximum:
        raise ValueError
    return size


async def packet(reader, seq, maximum):
    header = await reader.readexactly(4)
    return await reader.readexactly(length(header, seq, maximum))


def greeting():
    salt = secrets.token_hex(10).encode()
    fields = HELLO.pack(
        secrets.randbits(32),
        salt[:8],
        0,
        OFFER & 0xFFFF,
        45,
        2,
        OFFER >> 16,
        21,
        salt[8:],
        0,
    )
    return b"\x0a8.0.0-gateway\0" + fields + PLUGIN


async def ssl_request(sock):
    loop = asyncio.get_running_loop()
    await loop.sock_sendall(sock, frame(0, greeting()))
    # Read exactly one SSLRequest before transferring ownership to TLS. Never
    # leave pre-upgrade plaintext in the authenticated stream's read buffer.
    data = bytearray()
    while len(data) < 36:
        chunk = await loop.sock_recv(sock, 36 - len(data))
        if not chunk:
            raise EOFError
        data.extend(chunk)
    flags = int.from_bytes(data[4:8], "little")
    if length(data[:4], 1, 32) != 32 or flags & REQUIRED != REQUIRED or any(data[13:]):
        raise ValueError
    return data[4:]


async def upgrade(sock, tls):
    try:
        request = await ssl_request(sock)
    except BaseException:
        sock.close()
        raise
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    transport, _ = await loop.connect_accepted_socket(
        lambda: protocol, sock, ssl=tls, ssl_shutdown_timeout=1
    )
    return reader, asyncio.StreamWriter(transport, protocol, reader, loop), request


def login(data, request):
    flags = int.from_bytes(data[:4], "little")
    required = REQUIRED | CLIENT.CONNECT_WITH_DB | CLIENT.SECURE_CONNECTION
    if data[:32] != request or flags & required != required or flags & CLIENT.COMPRESS:
        raise ValueError
    token, tail = data[32:].split(b"\0", 1)
    # Ticket is the username; both length-encoded and secure auth must be empty.
    if not tail.startswith(b"\0"):
        raise ValueError
    database, tail = tail[1:].split(b"\0", 1)
    if flags & CLIENT.PLUGIN_AUTH:
        if not tail.startswith(PLUGIN):
            raise ValueError
        tail = tail[len(PLUGIN) :]
    if flags & CLIENT.CONNECT_ATTRS:
        # Skip the bounded, length-prefixed attribute block, never relay it.
        if not tail:
            raise ValueError
        width = {252: 2, 253: 3, 254: 8}.get(tail[0], 0)
        if tail[0] in (251, 255) or len(tail) < 1 + width:
            raise ValueError
        size = int.from_bytes(tail[1 : 1 + width], "little") if width else tail[0]
        if len(tail) != 1 + width + size:
            raise ValueError
    elif tail:
        raise ValueError
    return token.decode("ascii"), database


@dataclass(frozen=True, repr=False)
class Ticket:
    db: str
    user: str
    password: str
    grant: str
    expires: float


def backend_login(hello, ticket):
    version, body = hello.split(b"\0", 1)
    if not version.startswith(b"\x0a") or body[HELLO.size :] != PLUGIN:
        raise ValueError
    _, first, filler, low, _, _, high, size, last, end = HELLO.unpack_from(body)
    flags = (low | high << 16) & BACKEND
    required = CLIENT.PROTOCOL_41 | CLIENT.SECURE_CONNECTION | CLIENT.CONNECT_WITH_DB
    if filler or end or size != 21 or flags & required != required:
        raise ValueError
    auth = scramble_native_password(ticket.password.encode(), first + last)
    return (
        struct.pack("<IIB23x", flags, MAX_COMMAND, 45)
        + ticket.user.encode()
        + b"\0"
        + bytes([len(auth)])
        + auth
        + ticket.db.encode()
        + b"\0"
        + PLUGIN
    )


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def decode(data):
    obj = json.loads(data.decode(), object_pairs_hook=unique)
    if not isinstance(obj, dict):
        raise TypeError
    return obj


def strings(obj, fields):
    return obj.keys() == fields and all(isinstance(v, str) for v in obj.values())


async def rpc(path, request):
    async with asyncio.timeout(0.9 if request["op"] == "valid" else 60):
        reader, writer = await asyncio.open_unix_connection(path, limit=MAX_LOGIN)
        with closing(writer):
            writer.write(json.dumps(request, ensure_ascii=False).encode() + b"\n")
            await writer.drain()
            return decode(await reader.readuntil(b"\n"))


async def commands(reader, backend, database):
    while True:
        async with asyncio.timeout(120):
            header = await reader.readexactly(4)
        size = length(header, 0, MAX_COMMAND)
        async with asyncio.timeout(10):
            data = await reader.readexactly(size)
            if data[0] not in COMMANDS:
                raise ValueError
            if data[0] == COMMAND.COM_INIT_DB and data[1:] != database:
                raise ValueError
            backend.write(header)
            backend.write(data)
            await backend.drain()


async def results(reader, client):
    while data := await reader.read(65536):
        async with asyncio.timeout(10):
            client.write(data)
            await client.drain()
    raise EOFError  # stop the other direction and validation task too


class Gateway:
    def __init__(self, helper, dolt_port):
        self.helper = helper
        self.dolt_port = dolt_port
        self.tickets = {}

    async def control(self, data):
        request = decode(data)
        if not strings(request, {"op", "identity", "ref", "label"}):
            raise ValueError
        op = request["op"]
        if op not in ("ensure", "lookup", "ticket", "pair"):
            raise ValueError
        reply = await rpc(self.helper, request)
        if strings(reply, {"error"}):
            return reply
        if op != "ticket":
            fields = (
                {"code", "fingerprint", "status"}
                if op == "pair"
                else {"db", "id", "prefix"}
            )
            if not strings(reply, fields):
                raise ValueError
            return reply
        ttl = reply.pop("ttl", None)
        if (
            not strings(reply, {"db", "user", "password", "grant"})
            or any(not v or "\0" in v for v in reply.values())
            or reply["user"].casefold() == "root"
            or type(ttl) not in (int, float)
            or not math.isfinite(ttl)
            or ttl <= 0
            or len(self.tickets) >= MAX_TICKETS
        ):
            raise ValueError
        loop = asyncio.get_running_loop()
        token = secrets.token_urlsafe(24)
        ticket = Ticket(**reply, expires=loop.time() + ttl)
        self.tickets[token] = ticket
        loop.call_at(ticket.expires, self.tickets.pop, token, None)
        return {"ticket": token}

    async def validate(self, token, ticket):
        try:
            reply = await rpc(self.helper, {"op": "valid", "grant": ticket.grant})
            if (
                reply.keys() != {"ok"}
                or reply["ok"] is not True
                or self.tickets.get(token) is not ticket
                or asyncio.get_running_loop().time() >= ticket.expires
            ):
                raise ValueError
        except Exception:
            self.tickets.pop(token, None)
            raise

    async def watch(self, token, ticket):
        while True:
            await asyncio.sleep(1)
            await self.validate(token, ticket)

    async def session(self, reader, client, data, request):
        try:
            token, database = login(data, request)
            ticket = self.tickets[token]
            if (
                database != ticket.db.encode()
                or asyncio.get_running_loop().time() >= ticket.expires
            ):
                raise ValueError
            await self.validate(token, ticket)
        except (
            ValueError,
            LookupError,
            TypeError,
            OSError,
            EOFError,
            asyncio.LimitOverrunError,
        ):
            client.write(frame(3, DENIED))
            await client.drain()
            return

        async with asyncio.timeout_at(ticket.expires), asyncio.TaskGroup() as group:
            group.create_task(self.watch(token, ticket))
            async with asyncio.timeout(10):
                db, backend = await asyncio.open_connection(HOST, self.dolt_port)
            try:
                async with asyncio.timeout(10):
                    hello = await packet(db, 0, 4096)
                    backend.write(frame(1, backend_login(hello, ticket)))
                    await backend.drain()
                    ok = await packet(db, 2, 4096)
                    if not ok.startswith(b"\0") or len(ok) < 7:
                        raise ValueError
                    client.write(frame(3, ok))
                    await client.drain()
                group.create_task(commands(reader, backend, database))
                await results(db, client)
            finally:
                backend.transport.abort()
                client.transport.abort()

    async def handle(self, sock, tls):
        try:
            async with asyncio.timeout(10):
                reader, client, request = await upgrade(sock, tls)
            with closing(client):
                async with asyncio.timeout(10):
                    data = await packet(reader, 2, MAX_LOGIN)
                if data.startswith(CONTROL):
                    try:
                        reply = await self.control(data[len(CONTROL) :])
                    except (
                        ValueError,
                        LookupError,
                        TypeError,
                        OSError,
                        EOFError,
                        asyncio.LimitOverrunError,
                    ):
                        reply = {"error": "unavailable"}
                    client.write(frame(3, json.dumps(reply).encode()))
                    async with asyncio.timeout(10):
                        await client.drain()
                else:
                    await self.session(reader, client, data, request)
            await client.wait_closed()
        except (
            OSError,
            EOFError,
            ValueError,
            TypeError,
            LookupError,
            RecursionError,
            struct.error,
            ExceptionGroup,
        ):
            # Do not log packet contents, driver errors, tokens or identities.
            return

    async def serve(self, listener, tls):
        loop = asyncio.get_running_loop()
        slots = asyncio.Semaphore(MAX_CONNECTIONS)

        async def run(sock):
            try:
                await self.handle(sock, tls)
            except (RuntimeError, ArithmeticError, asyncio.LimitOverrunError) as exc:
                # Isolate unexpected failures to this connection, without
                # sending driver or packet contents to the service journal.
                print("Gateway connection failed:", type(exc).__name__, flush=True)
            finally:
                slots.release()

        listener.setblocking(False)
        async with asyncio.TaskGroup() as group:
            while True:
                await slots.acquire()
                sock, _ = await loop.sock_accept(listener)
                sock.setblocking(False)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                group.create_task(run(sock))


if __name__ == "__main__":
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(os.environ["TLS_CERT_FILE"], os.environ["TLS_KEY_FILE"])
    gateway = Gateway(os.environ["HELPER_SOCKET"], int(os.getenv("DOLT_PORT", "16307")))
    with socket.create_server(
        (HOST, int(os.getenv("GATEWAY_PORT", "16306")))
    ) as listener:
        asyncio.run(gateway.serve(listener, tls))
