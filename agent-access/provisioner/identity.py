"""Authenticate a provisioner request. The caller authorizes operations and devices."""

import base64
import json
import re
import sqlite3
import time
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection

import jwt
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

SCHEMA = """
CREATE TABLE IF NOT EXISTS device_nonces (
    environment TEXT NOT NULL,
    nonce TEXT NOT NULL,
    expires INTEGER NOT NULL,
    PRIMARY KEY (environment, nonce)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS device_nonces_expiry ON device_nonces(expires);
"""

ISSUER = "https://ampcode.com/api/workload-identity"


def _require(condition):
    if not condition:
        raise ValueError


@lru_cache(maxsize=1)
def _amp_keys(minute: int) -> dict:
    # Cache the issuer's set, never a key or URL selected by an untrusted header.
    # HTTPSConnection verifies TLS and does not follow redirects.
    with closing(HTTPSConnection("ampcode.com", timeout=5)) as client:
        client.request("GET", "/api/workload-identity/jwks.json")
        with client.getresponse() as response:
            _require(response.status == 200)
            data = response.read(65537)
            _require(len(data) <= 65536)
    keys = {}
    for key in json.loads(data)["keys"]:
        if (key["kty"], key["alg"], key["use"]) == ("RSA", "RS256", "sig"):
            _require(key["kid"] not in keys)
            public = jwt.PyJWK.from_dict(key).key
            _require(public.key_size >= 2048)
            keys[key["kid"]] = public
    return keys


def _amp(token: str, config: dict) -> tuple[str, str]:
    audience = config["audience"]
    _require(isinstance(audience, str) and audience.strip())
    _require(isinstance(config["amp"], list) and config["amp"])
    _require(re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token))
    header = jwt.get_unverified_header(token)
    _require(header["alg"] == "RS256" and "crit" not in header)
    _require(isinstance(header["kid"], str) and header["kid"])
    key = _amp_keys(int(time.monotonic() // 60))[header["kid"]]
    claims = jwt.decode(
        token,
        key,
        algorithms=["RS256"],
        issuer=ISSUER,
        audience=audience,
        options={"strict_aud": True, "require": ["iat", "exp", "sub", "jti"]},
    )
    _require(claims["iss"] == ISSUER and claims["aud"] == audience)
    _require(type(claims["iat"]) is int and type(claims["exp"]) is int)
    # Collaboration state is a snapshot. Never accept longer than the CLI default.
    _require(0 < claims["exp"] - claims["iat"] <= 600)
    _require(claims["token_use"] == "exchanged")
    _require(claims["thread_non_owner_can_influence"] is False)
    _require(claims["thread_multiplayer"] is False)
    _require(claims["thread_visibility"] == "private")
    for name in ("workspace_id", "user_id", "project_id", "thread_id", "jti"):
        _require(re.fullmatch(r"[A-Za-z0-9._-]{1,256}", claims[name]))

    workspace, user, project = (
        claims["workspace_id"],
        claims["user_id"],
        claims["project_id"],
    )
    owner, separator, subject_project = claims["sub"].partition(":project:")
    _require(separator and subject_project == project)
    _require(re.fullmatch(r"(?:user|workspace):[A-Za-z0-9._-]{1,256}", owner))
    rule = {"workspace_id": workspace, "user_id": user, "owner": owner}
    _require(rule in config["amp"])
    # Scope the environment to the entire matched rule, independent of list order.
    digest = sha256(f"{workspace}:{user}:{owner}".encode()).hexdigest()
    return "amp:" + digest, project


def _decode(part: str) -> bytes:
    raw = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
    _require(base64.urlsafe_b64encode(raw).rstrip(b"=").decode() == part)
    return raw


def _device(request: dict, host: str, conn: sqlite3.Connection) -> tuple[str, str]:
    op, ref = request["op"], request["ref"]
    _require(
        ref == "" if op == "pair" else re.fullmatch(r"(?:project:)?[a-f0-9]{32}", ref)
    )
    _require(isinstance(host, str) and host.strip())
    public, raw, signature = map(_decode, request["identity"].split(".")[1:])
    Ed25519PublicKey.from_public_bytes(public).verify(signature, raw)
    payload = json.loads(raw.decode("utf-8"))
    _require(isinstance(payload, list) and len(payload) == 6)
    _require(payload[:3] == [op, ref, request["label"]] and payload[5] == host)
    timestamp, nonce = payload[3:5]
    _require(type(timestamp) is int and re.fullmatch(r"[A-Za-z0-9_-]{22,128}", nonce))
    _require(
        raw == json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    )
    environment = "device:" + sha256(public).hexdigest()
    now = int(time.time())
    _require(now - 60 <= timestamp <= now + 10)
    # Let the unique constraint arbitrate concurrent requests. Keep each nonce
    # through the last second its signed timestamp is accepted, including skew.
    conn.execute("DELETE FROM device_nonces WHERE expires < ?", (now,))
    conn.execute(
        "INSERT INTO device_nonces VALUES (?, ?, ?)",
        (environment, nonce, timestamp + 60),
    )
    return environment, ref


def verify(
    request: dict, config: dict, conn: sqlite3.Connection
) -> tuple[str, str, str]:
    """Return environment, project and untrusted display text; caller owns the transaction."""
    try:
        _require(
            isinstance(request, dict)
            and request.keys() == {"op", "identity", "ref", "label"}
        )
        _require(all(isinstance(value, str) for value in request.values()))
        _require(request["op"] in ("pair", "ensure", "lookup", "ticket"))
        token = request["identity"]
        _require(0 < len(token) <= 16384 and len(request["label"]) <= 256)
        label = re.sub(r"[^A-Za-z0-9._ -]+", " ", request["label"])
        label = " ".join(label.split())[:80].strip()
        if token.startswith("device."):
            environment, ref = _device(request, config["host"], conn)
        else:
            _require(request["op"] != "pair" and request["ref"] == "")
            environment, ref = _amp(token, config)
        return environment, ref, label
    except (
        ValueError,
        TypeError,
        LookupError,
        AttributeError,
        RecursionError,
        OSError,
        HTTPException,
        InvalidSignature,
        jwt.PyJWTError,
        sqlite3.IntegrityError,
    ):
        # Neither library diagnostics nor the original request belong in logs.
        raise ValueError("identity denied") from None
