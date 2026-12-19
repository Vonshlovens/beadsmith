"""Synthetic keys and tokens only; no network or real credentials."""

import json
import sqlite3
import time
import unittest
from base64 import urlsafe_b64encode
from hashlib import sha256
from unittest.mock import patch

import identity
import jwt
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa


class IdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.signer = rsa.generate_private_key(65537, 2048)

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(identity.SCHEMA)
        self.config = {
            "host": "example.invalid",
            "audience": "urn:test",
            "amp": [{"workspace_id": "w", "user_id": "u", "owner": "workspace:w"}],
        }
        self.now = int(time.time())
        self.device_key = ed25519.Ed25519PrivateKey.generate()
        self.public = self.device_key.public_key().public_bytes_raw()
        self.claims = {
            "iss": "https://ampcode.com/api/workload-identity",
            "aud": "urn:test",
            "sub": "workspace:w:project:p",
            "iat": self.now,
            "exp": self.now + 300,
            "jti": "unique",
            "token_use": "exchanged",
            "workspace_id": "w",
            "project_id": "p",
            "user_id": "u",
            "thread_id": "t",
            "thread_non_owner_can_influence": False,
            "thread_multiplayer": False,
            "thread_visibility": "private",
        }
        self.https = self.enterContext(patch.object(identity, "HTTPSConnection"))
        self.response = (
            self.https.return_value.getresponse.return_value.__enter__.return_value
        )
        self.response.status = 200
        key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.signer.public_key()))
        key.update(kid="test", alg="RS256", use="sig")
        self.response.read.return_value = json.dumps({"keys": [key]}).encode()
        self.addCleanup(identity._amp_keys.cache_clear)

    def verify(self, request):
        return identity.verify(request, self.config, self.db)

    def denied(self, request):
        with self.assertRaisesRegex(ValueError, "^identity denied$"):
            self.verify(request)

    def amp(self, *, omit=None, signer=None, kid="test", **changes):
        claims = self.claims | changes
        if omit:
            del claims[omit]
        token = jwt.encode(
            claims, signer or self.signer, algorithm="RS256", headers={"kid": kid}
        )
        return {"op": "lookup", "identity": token, "ref": "", "label": "Sample"}

    def test_amp_rule_and_project_scope(self):
        env, ref, label = self.verify(self.amp())
        self.assertTrue(env.startswith("amp:"))
        self.assertEqual((ref, label), ("p", "Sample"))
        self.https.assert_called_once_with("ampcode.com", timeout=5)
        self.https.return_value.request.assert_called_once_with(
            "GET", "/api/workload-identity/jwks.json"
        )
        self.config["amp"].insert(
            0, {"workspace_id": "w", "user_id": "u", "owner": "user:u"}
        )
        self.assertEqual(
            self.verify(self.amp(thread_id="other", jti="new"))[:2], (env, ref)
        )
        other = self.amp(project_id="q", sub="workspace:w:project:q")
        self.assertEqual(self.verify(other)[:2], (env, "q"))
        self.assertNotEqual(self.verify(self.amp(sub="user:u:project:p"))[0], env)

    def test_amp_requires_all_security_claims(self):
        for claim in self.claims:
            with self.subTest(missing=claim):
                self.denied(self.amp(omit=claim))
        for changes in [
            {"iss": "https://example.invalid"},
            {"aud": "other"},
            {"aud": ["urn:test"]},
            {"iat": self.now + 120},
            {"exp": self.now - 5},
            {"exp": self.now + 3600},
            {"token_use": "mcp"},
            {"thread_non_owner_can_influence": True},
            {"thread_non_owner_can_influence": 0},
            {"thread_multiplayer": True},
            {"thread_visibility": "thread_workspace_shared"},
            {"thread_visibility": "public_unlisted"},
            {"user_id": "other"},
            {"workspace_id": "other"},
            {"project_id": "other"},
            {"sub": "workspace:w:project:p:user:u"},
            {"sub": "project:p"},
            {"sub": "user:u:project:p"},
            {"sub": "workspace:other:project:p"},
        ]:
            with self.subTest(changes=changes):
                self.denied(self.amp(**changes))
        self.denied(self.amp() | {"op": "pair"})
        self.denied(self.amp() | {"ref": "a" * 32})

    def test_amp_signature_and_key_source(self):
        self.response.status = 302
        self.denied(self.amp())
        self.response.status = 200
        self.denied(self.amp(kid="unknown"))
        self.denied(self.amp(signer=rsa.generate_private_key(65537, 2048)))
        token = jwt.encode(
            self.claims, b"x" * 32, algorithm="HS256", headers={"kid": "test"}
        )
        self.denied(self.amp() | {"identity": token})

    def device(
        self,
        op="lookup",
        ref="a" * 32,
        label="sample",
        timestamp=None,
        nonce="b" * 32,
        host="example.invalid",
    ):
        payload = [
            op,
            ref,
            label,
            self.now if timestamp is None else timestamp,
            nonce,
            host,
        ]
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        parts = [self.public, raw, self.device_key.sign(raw)]
        token = "device." + ".".join(
            urlsafe_b64encode(p).decode().rstrip("=") for p in parts
        )
        return {"op": op, "identity": token, "ref": ref, "label": label}

    def test_pair_and_nonce_transaction(self):
        request = self.device(op="pair", ref="", label=" My\n<device> 🎉")
        env = "device:" + sha256(self.public).hexdigest()
        self.assertEqual(self.verify(request), (env, "", "My device"))
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.verify(request)
        self.db.commit()
        self.denied(request)
        self.denied(self.device())  # same key and nonce, different operation
        self.assertEqual(
            self.verify(self.device(nonce="c" * 32)), (env, "a" * 32, "sample")
        )

    def test_device_payload_and_request_shape(self):
        request = self.device()
        for changes in [
            {"op": "ticket"},
            {"ref": "b" * 32},
            {"label": "sample "},
            {"label": None},
            {"extra": "field"},
        ]:
            self.denied(request | changes)
        self.denied({k: v for k, v in request.items() if k != "label"})
        parts = request["identity"].split(".")
        for bad in [
            parts + [""],
            parts[:3],
            parts[:3] + [parts[3] + "="],
            parts[:3] + ["A" * 86],
            ["device", parts[1] + "=", *parts[2:]],
        ]:
            self.denied(request | {"identity": ".".join(bad)})
        for changes in [
            {"host": "other"},
            {"timestamp": self.now - 120},
            {"timestamp": self.now + 120},
            {"timestamp": float(self.now)},
            {"nonce": "short"},
            {"ref": ""},
            {"ref": "A" * 32},
            {"op": "pair"},
        ]:
            with self.subTest(changes=changes):
                self.denied(self.device(**changes))
        self.verify(request)  # denials did not consume the nonce
