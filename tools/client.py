"""Local-only DPoP client. Never writes access or refresh tokens to disk."""

import base64
import hashlib
import os
import secrets
import time

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from holychat.config import home

ORIGIN = "http://127.0.0.1:5056"
PHONE = "+12025550123"


def load_key(label="demo"):
    if label not in ("demo", "alpha", "beta"):
        raise ValueError("Unknown demo key")
    path = home() / (label + "-device.pem")
    if not path.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
    return serialization.load_pem_private_key(path.read_bytes(), password=None)


class DeviceClient:
    def __init__(self, key=None):
        self.key = key or ec.generate_private_key(ec.SECP256R1())
        self.jwk = jwt.algorithms.ECAlgorithm.to_jwk(
            self.key.public_key(), as_dict=True
        )

    def headers(self, method, path, access=None, offset=0):
        claims = dict(
            jti=secrets.token_urlsafe(20),
            htm=method,
            htu=ORIGIN + path.split("?", 1)[0],
            iat=int(time.time()) + offset,
        )
        headers = {}
        if access:
            claims["ath"] = (
                base64.urlsafe_b64encode(hashlib.sha256(access.encode()).digest())
                .rstrip(b"=")
                .decode()
            )
            headers["Authorization"] = "DPoP " + access
        headers["DPoP"] = jwt.encode(
            claims,
            self.key,
            algorithm="ES256",
            headers={"typ": "dpop+jwt", "jwk": self.jwk},
        )
        return headers

    def start(self, purpose="login", phone=PHONE):
        return dict(proof_jwk=self.jwk, phone_e164=phone, purpose=purpose)


def mailbox(cid, phone=PHONE):
    import re

    if not re.fullmatch("[a-f0-9]{32}", cid):
        raise ValueError("Bad challenge")
    path = home() / "outbox" / cid
    code = path.read_text()
    path.unlink()
    return dict(challenge_id=cid, phone_e164=phone, code=code)
