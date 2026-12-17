"""ES256 DPoP proof profile and HS256 server-only access JWTs."""

import base64
import hashlib
import hmac
import json
import re
import secrets

import jwt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from flask import current_app as app
from flask import g, request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .models import Account, Budget, Device, Grant, Refresh, Replay, Session
from .store import now, tx, uid


class Denied(Exception):
    def __init__(self, status=401, code="unauthorized", retry=None):
        self.status, self.code, self.retry = status, code, retry


def check(ok, status=400, code="invalid"):
    if not ok:
        raise Denied(status, code)


def digest(value):
    return hashlib.sha256(value.encode()).digest()


def mac(key, value):
    return hmac.digest(app.config["KEYS"][key], value.encode(), "sha256")


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def seal(phone, account):
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(app.config["KEYS"]["phone"]).encrypt(
        nonce, phone.encode(), account.encode()
    )


def string(value, pattern):
    return isinstance(value, str) and bool(re.fullmatch(pattern, value))


def limit(kind, subject, maximum, seconds):
    key = mac("limits", kind + "|" + subject)
    cache = app.extensions["redis"]
    if cache is not None:
        count, wait = cache.eval(
            """
        local n=redis.call('INCR',KEYS[1])
        if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end
        return {n,redis.call('TTL',KEYS[1])}
        """,
            1,
            "hc:" + key.hex(),
            seconds,
        )
    else:
        with tx() as db:
            row = db.get(Budget, key, with_for_update=True)
            if row is None:
                row = Budget(bucket=key, count=0, expires_at=now() + seconds)
                db.add(row)
            elif row.expires_at <= now():
                row.count, row.expires_at = 0, now() + seconds
            row.count = min(maximum + 1, row.count + 1)
            count, wait = row.count, row.expires_at - now()
    if count > maximum:
        raise Denied(429, "rate_limited", max(1, wait))


def proof(access=None):
    encoded = request.headers.get("DPoP", "")
    if not encoded.isascii() or not 1 <= len(encoded) <= 2500:
        raise Denied()
    try:
        header = jwt.get_unverified_header(encoded)
        if (
            set(header) != {"alg", "typ", "jwk"}
            or header["alg"] != "ES256"
            or header["typ"] != "dpop+jwt"
        ):
            raise Denied()
        jwk = header["jwk"]
        if (
            type(jwk) is not dict
            or set(jwk) != {"kty", "crv", "x", "y"}
            or jwk["kty"] != "EC"
            or jwk["crv"] != "P-256"
            or not all(string(jwk[k], r"[a-zA-Z0-9_-]{43}") for k in ("x", "y"))
        ):
            raise Denied()
        public = jwt.PyJWK.from_dict(jwk, algorithm="ES256").key
        if jwt.algorithms.ECAlgorithm.to_jwk(public, as_dict=True) != jwk:
            raise Denied()
        p = jwt.decode(
            encoded,
            public,
            algorithms=["ES256"],
            leeway=5,
            options={"require": ["jti", "htm", "htu", "iat"]},
        )
        if (
            p["htm"] != request.method
            or p["htu"] != app.config["ORIGIN"] + request.path
            or type(p["iat"]) is not int
            or not -5 <= now() - p["iat"] <= 60
            or not string(p["jti"], r"[a-zA-Z0-9_-]{22,128}")
        ):
            raise Denied()
        if access and p.get("ath") != b64(digest(access)):
            raise Denied()
        if not access and "ath" in p:
            raise Denied()
        jkt = b64(digest(json.dumps(jwk, sort_keys=True, separators=(",", ":"))))
    except (
        jwt.PyJWTError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        RecursionError,
        AttributeError,
    ):
        raise Denied() from None
    try:
        with tx() as db:
            db.add(Replay(digest=digest(jkt + "|" + p["jti"]), expires_at=now() + 120))
    except IntegrityError:
        raise Denied() from None
    g.proof_jwk = jwk
    return jkt, jwk


def issue(db, a, d, s, generation):
    t = now()
    exp = min(t + 300, s.expires_at)
    claims = dict(
        iss=app.config["ORIGIN"],
        aud="holychat-api",
        sub=a.id,
        sid=s.id,
        did=d.id,
        cnf={"jkt": d.proof_jkt},
        iat=t,
        exp=exp,
        jti=uid(),
    )
    access = jwt.encode(
        claims, app.config["KEYS"]["jwt"], algorithm="HS256", headers={"typ": "at+jwt"}
    )
    raw = secrets.token_urlsafe(32)
    db.add(
        Refresh(
            digest=digest(raw),
            session_id=s.id,
            generation=generation,
            expires_at=s.expires_at,
        )
    )
    return dict(
        access_token=access,
        refresh_token=raw,
        token_type="DPoP",
        expires_at=exp,
        session_expires_at=s.expires_at,
        device_id=d.id,
        account_id=a.id,
    )


def credentials():
    value = request.headers.get("Authorization", "")
    if not value.isascii() or not value.startswith("DPoP ") or len(value) > 2500:
        raise Denied()
    token = value[5:]
    jkt, _ = proof(token)
    try:
        result = jwt.decode_complete(
            token,
            app.config["KEYS"]["jwt"],
            algorithms=["HS256"],
            issuer=app.config["ORIGIN"],
            audience="holychat-api",
            options={
                "require": [
                    "iat",
                    "exp",
                    "sub",
                    "sid",
                    "did",
                    "cnf",
                    "jti",
                    "iss",
                    "aud",
                ]
            },
        )
        c = result["payload"]
        if result["header"]["typ"] != "at+jwt" or c["cnf"]["jkt"] != jkt:
            raise Denied()
    except (
        jwt.PyJWTError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        RecursionError,
    ):
        raise Denied() from None
    return c


def active(db, sid, jkt=None):
    # Lock account before device and session, including rotation and revocation.
    ids = db.execute(
        select(Device.account_id, Device.id)
        .join(Session, Session.device_id == Device.id)
        .where(Session.id == sid)
    ).first()
    if not ids:
        raise Denied()
    a = db.get(Account, ids[0], with_for_update=True)
    d = db.get(Device, ids[1], with_for_update=True)
    s = db.get(Session, sid, with_for_update=True)
    if (
        not a
        or a.state != "active"
        or not d
        or d.status != "active"
        or not s
        or s.revoked_at is not None
        or s.expires_at <= now()
        or (jkt and jkt != d.proof_jkt)
    ):
        raise Denied()
    return a, d, s


def authorized(db, claims):
    a, d, s = active(db, claims["sid"], claims["cnf"]["jkt"])
    if claims["sub"] != a.id or claims["did"] != d.id or claims["exp"] <= now():
        raise Denied()
    return a, d, s


def grant(db, sid, purpose, expires, access_exp=None):
    token = secrets.token_urlsafe(32)
    db.add(
        Grant(
            digest=digest(token),
            session_id=sid,
            purpose=purpose,
            expires_at=expires,
            access_exp=access_exp,
        )
    )
    return token


def consume(db, token, purpose, sid=None):
    if not string(token, r"[A-Za-z0-9_-]{43}"):
        raise Denied(403, "grant_required")
    row = db.get(Grant, digest(token), with_for_update=True)
    if (
        not row
        or row.purpose != purpose
        or row.expires_at <= now()
        or (sid and row.session_id != sid)
    ):
        raise Denied(403, "grant_required")
    db.delete(row)
    return row.session_id, row.access_exp
