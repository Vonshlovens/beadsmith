"""Single-writer provisioning. Checkpoint before and after non-transactional Dolt work."""

import hmac
import json
import os
import re
import secrets
import subprocess
import tempfile
import uuid
from pathlib import Path

import pymysql


def secret(name):
    path = Path(os.environ[name])
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError("Expected private credential file")
    value = path.read_text().strip()
    if not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("Expected a private 32-byte hex credential")
    return value


class Storage:
    def __init__(self, registry):
        self.registry = registry
        self.port = int(os.environ.get("DOLT_PORT", "16307"))
        if self.port == 3306:
            raise ValueError("Do not share the dashboard database server")
        self.root = secret("DOLT_PASSWORD_FILE")
        self.master = bytes.fromhex(secret("RUNTIME_KEY_FILE"))
        if self.root == self.master.hex():
            raise ValueError("Use separate credentials")

    def sql(self, statement, params=(), user="root", password=None):
        with (
            pymysql.connect(
                host="127.0.0.1",
                port=self.port,
                user=user,
                password=self.root if password is None else password,
                autocommit=True,
                connect_timeout=3,
                read_timeout=10,
                ssl_disabled=True,
            ) as db,
            db.cursor() as cursor,
        ):
            cursor.execute(statement, params)
            return cursor.fetchall()

    def init(self, name, prefix):
        # Never give a checkout, its hooks, or ambient Git configuration the
        # provisioning password. Only the pinned binary and an empty repo run.
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                "PATH": os.environ["PATH"],
                "HOME": tmp,
                "BD_DISABLE_METRICS": "1",
                "GIT_CONFIG_NOSYSTEM": "1",
                "DO_NOT_TRACK": "1",
                "GIT_CEILING_DIRECTORIES": tmp,
            }
            repo = Path(tmp) / "project"
            subprocess.run(
                ["git", "init", "-q", str(repo)], env=env, check=True, timeout=5
            )
            subprocess.run(
                [
                    "bd",
                    "init",
                    "--server",
                    "--external",
                    "--server-host",
                    "127.0.0.1",
                    "--server-user",
                    "root",
                    "--server-port",
                    str(self.port),
                    "--database",
                    name,
                    "-p",
                    prefix,
                    "--skip-hooks",
                    "--skip-agents",
                    "--non-interactive",
                ],
                cwd=repo,
                check=True,
                timeout=45,
                env=env | {"BEADS_DOLT_PASSWORD": self.root},
                capture_output=True,
            )
            meta = json.loads((repo / ".beads/metadata.json").read_text())
            return str(uuid.UUID(meta["project_id"]))

    def credentials(self, name):
        return "u" + name, hmac.digest(self.master, name.encode(), "sha256").hex()

    def scoped(self, name, user):
        account = f"`{user}`@`localhost`"
        grants = self.sql("SHOW GRANTS FOR %s@'localhost'", (user,))
        return set(grants) == {
            (f"GRANT USAGE ON *.* TO {account}",),
            (
                f"GRANT SELECT, INSERT, UPDATE, DELETE, EXECUTE ON `{name}`.* TO {account}",
            ),
        }

    def rotate(self):
        # Run offline with the replacement key. Repeating a partial rotation
        # produces the same credentials without retaining any old passwords.
        accounts = []
        for name, stage in self.registry.execute("SELECT name,stage FROM projects"):
            if not re.fullmatch("p[0-9a-f]{24}", name) or stage not in (
                "ready",
                "quarantine",
                "revoked",
            ):
                raise ValueError("Resolve incomplete reservations before rotation")
            user, password = self.credentials(name)
            if not self.scoped(name, user):
                raise ValueError("Unexpected grants")
            accounts.append((user, password))
        self.registry.execute("UPDATE bindings SET token=NULL")
        for user, password in accounts:
            self.sql("ALTER USER %s@'localhost' IDENTIFIED BY %s", (user, password))
            self.sql("SELECT 1", user=user, password=password)

    def open(self, project, ensure, env):
        reg = self.registry
        row = reg.execute(
            "SELECT name,stage,anchor,pid,prefix FROM projects WHERE project=?",
            (project,),
        ).fetchone()
        if not row:
            if not ensure:
                return {"error": "Run bd init first."}
            name = "p" + secrets.token_hex(12)
            prefix = "b" + secrets.token_hex(3)
            stage = "reserved"
            anchor = pid = None
            reg.execute(
                "INSERT INTO projects(project,name,stage,prefix,creator) VALUES(?,?,?,?,?)",
                (project, name, stage, prefix, env),
            )
        else:
            name, stage, anchor, pid, prefix = row
        if not re.fullmatch("p[0-9a-f]{24}", name) or not re.fullmatch(
            "b[0-9a-f]{6}", prefix
        ):
            raise ValueError("Invalid project record")

        def advance(new):
            nonlocal stage
            changed = reg.execute(
                "UPDATE projects SET stage=?,anchor=?,pid=? WHERE project=? AND stage=?",
                (new, anchor, pid, project, stage),
            ).rowcount
            if changed != 1:
                raise RuntimeError("Concurrent registry modification")
            stage = new

        def stop():
            advance("quarantine")
            return {"error": "Project needs recovery. Do not reinitialize."}

        if stage in ("revoked", "quarantine") or (not ensure and stage != "ready"):
            return {"error": "Project unavailable. Check Agent access."}
        exists = (name,) in self.sql("SHOW DATABASES")
        if stage == "reserved":
            if exists:
                return stop()
            self.sql(f"CREATE DATABASE `{name}`")
            anchor = self.sql(f"SELECT commit_hash FROM {name}.dolt_log")[0][0]
            advance("owned")
        elif not exists:
            return stop()
        if stage == "owned":
            if (
                self.sql(f"SHOW TABLES FROM {name}")
                or self.sql(f"SELECT * FROM {name}.dolt_status")
                or self.sql(f"SELECT commit_hash FROM {name}.dolt_log") != ((anchor,),)
            ):
                return stop()
            advance("initializing")
            pid = self.init(name, prefix)
            advance("initialized")
        if stage not in ("initialized", "granted", "ready"):
            return stop()
        user, password = self.credentials(name)
        if stage == "initialized":
            if self.sql("SELECT User FROM mysql.user WHERE User=%s", (user,)):
                return stop()
            advance("granting")
            self.sql("CREATE USER %s@'localhost' IDENTIFIED BY %s", (user, password))
            self.sql(
                f"GRANT SELECT,INSERT,UPDATE,DELETE,EXECUTE ON `{name}`.* TO %s@'localhost'",
                (user,),
            )
            advance("granted")
        if not self.scoped(name, user):
            return stop()

        # Read tenant data only as the runtime principal, including after restart.
        def read(statement, params=()):
            return self.sql(statement, params, user, password)

        if (
            read(f"SELECT value FROM {name}.metadata WHERE `key`='_project_id'")
            != ((pid,),)
            or read(f"SELECT value FROM {name}.config WHERE `key`='issue_prefix'")
            != ((prefix,),)
            or read(
                f"SELECT COUNT(*),MIN(version),MAX(version) FROM {name}.schema_migrations"
            )
            != ((74, 1, 74),)
            or not read(
                f"SELECT commit_hash FROM {name}.dolt_log WHERE commit_hash=%s",
                (anchor,),
            )
        ):
            return stop()
        if stage == "granted":
            advance("ready")
        return {"db": name, "id": pid, "prefix": prefix}
