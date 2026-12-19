"""The two callers have disjoint operations. Never execute a caller's SQL."""

import hashlib
import secrets
import sqlite3
import subprocess
import time
import uuid

import identity
import pymysql

SCHEMA = (
    identity.SCHEMA
    + """
CREATE TABLE environments (
 id TEXT PRIMARY KEY, label TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL,
 creation TEXT NOT NULL DEFAULT 'deny', attachment TEXT NOT NULL DEFAULT 'deny',
 code TEXT NOT NULL DEFAULT '', expires INTEGER NOT NULL DEFAULT 0);
CREATE TABLE projects (
 project TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, stage TEXT NOT NULL,
 anchor TEXT, pid TEXT UNIQUE, prefix TEXT UNIQUE NOT NULL, creator TEXT NOT NULL);
CREATE TABLE bindings (
 env TEXT NOT NULL, ref TEXT NOT NULL, project TEXT NOT NULL, label TEXT NOT NULL,
 status TEXT NOT NULL, reason TEXT NOT NULL, updated INTEGER NOT NULL,
 token TEXT UNIQUE, PRIMARY KEY(env,ref));
CREATE TABLE audit (at INTEGER NOT NULL, action TEXT NOT NULL, env TEXT NOT NULL, ref TEXT);
"""
)


def environment(rule):
    key = ":".join(rule[k] for k in ("workspace_id", "user_id", "owner"))
    return "amp:" + hashlib.sha256(key.encode()).hexdigest()


def valid(db, token):
    return bool(
        db.execute(
            """SELECT 1 FROM bindings b
        JOIN environments e ON b.env=e.id JOIN projects p ON b.project=p.project
        WHERE b.token=? AND b.status='ready' AND e.status='active'
        AND e.attachment!='deny' AND p.stage='ready' """,
            (token,),
        ).fetchone()
    )


class Access:
    def __init__(self, db, config, storage):
        self.db, self.config, self.storage = db, config, storage
        self.rules = {environment(rule): rule for rule in config["amp"]}

    def agent(self, request):
        db = self.db
        env, ref, label = identity.verify(request, self.config, db)
        op = request["op"]
        now = int(time.time())
        if op == "pair":
            db.execute(
                "DELETE FROM environments WHERE kind='device' AND status='pending' AND expires<=?",
                (now,),
            )
            if db.execute("SELECT COUNT(*) FROM environments").fetchone()[0] < 256:
                db.execute(
                    """INSERT OR IGNORE INTO environments(id,label,kind,status,code,expires)
                    VALUES(?,?,'device','pending',?,?)""",
                    (env, "Device " + env[7:19], secrets.token_hex(5), now + 300),
                )
        elif env in self.rules:
            rule = self.rules[env]
            title = f"{rule['user_id']} / {rule['workspace_id']} / {rule['owner']}"
            db.execute(
                "INSERT OR IGNORE INTO environments(id,label,kind,status) VALUES(?,?,'amp','pending')",
                (env, title),
            )
        row = db.execute(
            "SELECT status,creation,attachment,code FROM environments WHERE id=?",
            (env,),
        ).fetchone()
        if not row or row[0] == "revoked":
            return {"error": "Access denied."}
        state, create, attach, code = row
        if op == "pair":
            return {
                "code": code,
                "fingerprint": env[7:],
                "status": "approved" if state == "active" else "pending",
            }
        if state != "active":
            return {"error": "Environment requires approval."}
        if attach == "deny":
            return {"error": "Attachment denied."}
        # A device ref only locates a project. A second key needs an explicit
        # grant even when both devices can create new projects automatically.
        if env.startswith("device:") and ref.startswith("project:"):
            # An explicit link is lookup-only, even on a device with automatic creation.
            target = db.execute(
                "SELECT project FROM projects WHERE pid=? AND stage='ready' AND project LIKE 'amp:%'",
                (str(uuid.UUID(ref[8:])),),
            ).fetchone()
            if not target:
                return {"error": "Project unavailable."}
            project = target[0]
        else:
            project = "local:" + ref if env.startswith("device:") else env + ":" + ref
        binding = db.execute(
            "SELECT status,token,project,reason FROM bindings WHERE env=? AND ref=?",
            (env, ref),
        ).fetchone()
        exists = db.execute(
            "SELECT stage,creator FROM projects WHERE project=?", (project,)
        ).fetchone()
        if not exists and (op != "ensure" or create == "deny"):
            return {"error": "Project not initialized or creation denied."}
        if not binding:
            if op != "ensure":
                return {"error": "Run bd init to request access."}
            if (
                db.execute(
                    "SELECT count(*) FROM bindings WHERE env=?", (env,)
                ).fetchone()[0]
                >= 100
            ):
                return {"error": "Environment limit reached."}
            pending = bool(exists) or create == "approval" or attach == "approval"
            reason = (
                "Attach to existing project" if exists else "Create private project"
            )
            state = "pending" if pending else "approved"
            token = None
            db.execute(
                "INSERT INTO bindings VALUES(?,?,?,?,?,?,?,?)",
                (env, ref, project, label or ref, state, reason, now, None),
            )
        else:
            state, token, bound_project, reason = binding
            if bound_project != project or state not in (
                "pending",
                "approved",
                "failed",
                "ready",
            ):
                return {"error": "Access denied."}
            if exists and exists[0] != "ready" and exists[1] != env:
                return {"error": "Project not ready."}
            if not exists and state == "ready":
                return {"error": "Missing binding. Recovery required."}
            if state == "approved" and (
                (exists and exists[1] != env and reason == "Create private project")
                or (not exists and reason != "Create private project")
            ):
                return {"error": "Project changed. Review required."}
            if state == "failed" and not exists:
                return {"error": "Recovery required."}
        if state == "pending":
            return {"error": "Approval required. Retry bd init after review."}
        try:
            info = self.storage.open(project, op == "ensure", env)
        except (
            OSError,
            ValueError,
            LookupError,
            RuntimeError,
            sqlite3.Error,
            subprocess.SubprocessError,
            pymysql.MySQLError,
        ):
            info = {"error": "Storage unavailable. Check provisioner health."}
        if "error" in info:
            current = db.execute(
                "SELECT stage FROM projects WHERE project=?", (project,)
            ).fetchone()
            status = "quarantine" if current == ("quarantine",) else "failed"
            db.execute(
                "UPDATE bindings SET status=?,reason=?,updated=?,token=NULL WHERE env=? AND ref=?",
                (status, info["error"], now, env, ref),
            )
            return info
        token = token or secrets.token_hex(24)
        db.execute(
            "UPDATE bindings SET status='ready',reason='',updated=?,token=? WHERE env=? AND ref=?",
            (now, token, env, ref),
        )
        if op == "ticket":
            user, password = self.storage.credentials(info["db"])
            return {
                "db": info["db"],
                "user": user,
                "password": password,
                "grant": token,
                "ttl": 60,
            }
        return info

    def operator(self, req):
        db = self.db
        now = int(time.time())
        if req == {"op": "status"}:
            envs = [
                {
                    "id": i,
                    "label": l,
                    "kind": k,
                    "status": s,
                    "create": c,
                    "attach": a,
                    "code": code,
                    "fingerprint": i[7:] if k == "device" else "",
                }
                for i, l, k, s, c, a, code in db.execute(
                    "SELECT id,label,kind,status,creation,attachment,code FROM environments ORDER BY label"
                )
            ]
            bindings = [
                {
                    "env": e,
                    "ref": r,
                    "label": l,
                    "status": "pending" if s == "approved" else s,
                    "reason": "Approved. Retry bd init." if s == "approved" else reason,
                    "updated": u,
                }
                for e, r, l, s, reason, u in db.execute(
                    "SELECT env,ref,label,status,reason,updated FROM bindings ORDER BY updated DESC"
                )
            ]
            return {
                "host": self.config["host"],
                "audience": self.config["audience"],
                "environments": envs,
                "bindings": bindings,
            }
        op, env, ref = req["op"], req["env"], req.get("ref", "")
        row = db.execute(
            "SELECT status,code,expires FROM environments WHERE id=?", (env,)
        ).fetchone()
        if not row or row[0] == "revoked":
            return {"error": "Environment unavailable."}
        if op == "policy" and req.keys() == {"op", "env", "create", "attach", "code"}:
            if (
                req["create"] not in ("auto", "approval", "deny")
                or req["attach"] not in ("bound", "approval", "deny")
                or not secrets.compare_digest(row[1], req["code"])
                or (row[1] and row[2] <= now)
            ):
                return {"error": "Invalid or expired policy request."}
            db.execute(
                "UPDATE environments SET status='active',creation=?,attachment=?,code='',expires=0 WHERE id=?",
                (req["create"], req["attach"], env),
            )
            db.execute("UPDATE bindings SET token=NULL WHERE env=?", (env,))
        elif op == "revoke" and not ref:
            db.execute(
                "UPDATE environments SET status='revoked',code='' WHERE id=?", (env,)
            )
            db.execute(
                "UPDATE bindings SET status='revoked',reason='Environment revoked',token=NULL,updated=? WHERE env=?",
                (now, env),
            )
        elif op in ("approve", "deny", "revoke") and ref:
            if op == "approve":
                changed = db.execute(
                    "UPDATE bindings SET status='approved',updated=? WHERE env=? AND ref=? AND status='pending' AND updated>?",
                    (now, env, ref, now - 86400),
                )
            else:
                changed = db.execute(
                    "UPDATE bindings SET status='revoked',reason='Access revoked',updated=?,token=NULL WHERE env=? AND ref=?",
                    (now, env, ref),
                )
            if changed.rowcount != 1:
                return {"error": "Request expired or already resolved."}
        else:
            raise ValueError
        db.execute("INSERT INTO audit VALUES(?,?,?,?)", (now, op, env, ref))
        return {"ok": True}
