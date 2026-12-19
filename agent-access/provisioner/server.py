"""Local authority for Agent access. Run init explicitly on a new installation."""

import argparse
import asyncio
import fcntl
import json
import os
import pwd
import socket
import sqlite3
import struct
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pymysql
from access import SCHEMA, Access, valid
from storage import Storage


def initialize(path):
    path.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(path)) as db:
        db.executescript("BEGIN IMMEDIATE;" + SCHEMA + "PRAGMA user_version=1; COMMIT;")


def connect(path):
    db = sqlite3.connect(
        path.as_uri() + "?mode=rw",
        uri=True,
        isolation_level=None,
        check_same_thread=False,
        timeout=0.25,
    )
    if db.execute("PRAGMA user_version").fetchone() != (1,):
        raise ValueError("Unknown access registry")
    db.execute("PRAGMA synchronous=FULL")
    return db


def dispatch(service, operator, request):
    if not operator:
        return service.agent(request)
    if not all(isinstance(value, str) for value in request.values()):
        raise ValueError
    db = service.db
    db.execute("BEGIN IMMEDIATE")
    try:
        reply = service.operator(request)
        db.execute("COMMIT")
        return reply
    finally:
        if db.in_transaction:
            db.rollback()


async def serve(service, reader_db, peers):
    # One writer owns all Dolt checkpoints. Revocation checks must keep
    # working while the writer waits for bd to build another project's schema.
    loop = asyncio.get_running_loop()
    slots = asyncio.Semaphore(64)

    async def handle(reader, writer, uid, operator):
        with closing(writer):
            sock = writer.get_extra_info("socket")
            if (
                struct.unpack(
                    "3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                )[1]
                != uid
                or slots.locked()
            ):
                return
            async with slots:
                try:
                    async with asyncio.timeout(3):
                        request = json.loads(await reader.readuntil(b"\n"))
                    if (
                        not operator
                        and request.keys() == {"op", "grant"}
                        and request["op"] == "valid"
                    ):
                        reply = {"ok": valid(reader_db, request["grant"])}
                    else:
                        reply = await loop.run_in_executor(
                            pool, dispatch, service, operator, request
                        )
                except (
                    ValueError,
                    LookupError,
                    AttributeError,
                    TypeError,
                    OSError,
                    EOFError,
                    RecursionError,
                    asyncio.LimitOverrunError,
                    sqlite3.Error,
                ):
                    # Driver errors and even malformed input can contain credentials.
                    reply = {"error": "Request denied."}
                try:
                    writer.write(json.dumps(reply).encode() + b"\n")
                    async with asyncio.timeout(3):
                        await writer.drain()
                except (OSError, TimeoutError):
                    return

    with ThreadPoolExecutor(max_workers=1) as pool:
        servers = []
        for path, uid, operator in peers:
            listener = await asyncio.start_unix_server(
                lambda r, w, u=uid, o=operator: handle(r, w, u, o),
                path=path,
                limit=65536,
            )
            os.chmod(path, 0o660)
            servers.append(listener)
        await asyncio.gather(*(listener.serve_forever() for listener in servers))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("init", "serve", "rotate"), default="serve", nargs="?"
    )
    state = Path(os.environ["ACCESS_STATE"])
    action = parser.parse_args().action
    if action == "init":
        initialize(state)
    else:
        with (
            state.open("rb") as lock,
            closing(connect(state)) as db,
            closing(connect(state)) as reader,
        ):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if action == "rotate":
                try:
                    Storage(db).rotate()
                except (OSError, ValueError, sqlite3.Error, pymysql.MySQLError):
                    raise SystemExit(
                        "Rotation incomplete. Keep gateway stopped and check registry and credentials."
                    ) from None
            else:
                config = json.loads(Path(os.environ["ACCESS_CONFIG"]).read_text())
                peers = [
                    (os.environ[key], pwd.getpwnam(user).pw_uid, operator)
                    for key, user, operator in (
                        ("HELPER_SOCKET", "beads-gateway", False),
                        ("OPERATOR_SOCKET", "beads-operator", True),
                    )
                ]
                asyncio.run(serve(Access(db, config, Storage(db)), reader, peers))
