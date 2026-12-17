"""Opaque mail and device public keys. No private keys or receipt types on this API."""

import base64
import binascii
import hashlib

from flask import Blueprint, request
from flask import current_app as app
from sqlalchemy import func, select

from .api import body
from .models import Account, Device, Identity, Letter, Prekey
from .people import actor, allowed, available, entry, identifier
from .relay import auth, fields, integer
from .security import Denied, authorized, check, limit
from .store import now, tx

bp = Blueprint("sealed", __name__)


def binary(s, lo, hi):
    check(isinstance(s, str) and len(s) <= 4 * ((hi + 2) // 3))
    try:
        raw = base64.b64decode(s, validate=True)
    except (ValueError, binascii.Error):
        raise Denied(400, "invalid_binary") from None
    check(lo <= len(raw) <= hi and base64.b64encode(raw).decode() == s)
    return raw


def public(s):
    check(binary(s, 33, 33)[0] == 5)
    return s


def recipient(db, a, target):
    d = db.get(Device, identifier(target))
    available(d and d.status == "active" and allowed(db, a.id, d.account_id))
    return d


def pool(d):
    return select(Prekey).where(
        Prekey.device == d, Prekey.claimed.is_(None), Prekey.expires_at > now()
    )


@bp.put("/v1/keys/self")
def upload():
    c = actor()
    p = body("identity", "registration", "signed", "one_time")
    public(p["identity"])
    integer(p["registration"], 0, 16383)
    s = p["signed"]
    fields(s, "id key signature")
    integer(s["id"], 1, 2147483647)
    public(s["key"])
    binary(s["signature"], 64, 64)
    keys = p["one_time"]
    check(type(keys) is list and len(keys) <= 50)
    limit("publish", c["sub"], 30, 3600)
    with tx() as db:
        a, d, _ = authorized(db, c)
        row = db.get(Identity, d.id)
        if not row:
            row = Identity(
                device=d.id, identity=p["identity"], registration=p["registration"]
            )
            db.add(row)
        check(
            row.identity == p["identity"] and row.registration == p["registration"],
            409,
            "identity_change",
        )
        if row.signed_id == s["id"]:
            check(
                (row.signed, row.signature) == (s["key"], s["signature"]),
                409,
                "key_reuse",
            )
        else:
            check(not row.signed_id or s["id"] > row.signed_id, 409, "stale")
            row.signed_id, row.signed, row.signature = s["id"], s["key"], s["signature"]
            row.expires_at = now() + 30 * 86400
        for item in keys:
            fields(item, "id key")
            n = integer(item["id"], 1, 2147483647)
            k = public(item["key"])
            prior = db.get(Prekey, (d.id, n))
            if prior:
                check(prior.public == k, 409, "key_reuse")
            else:
                db.add(
                    Prekey(
                        device=d.id, number=n, public=k, expires_at=now() + 30 * 86400
                    )
                )
        return dict(available=len(db.scalars(pool(d.id)).all()))


@bp.get("/v1/keys/self/counts")
def counts():
    c = actor()
    with tx() as db:
        _, d, _ = authorized(db, c)
        return dict(available=len(db.scalars(pool(d.id)).all()))


@bp.get("/v1/keys/<target>")
def identity(target):
    c = actor()
    with tx() as db:
        a, _, _ = authorized(db, c)
        d = recipient(db, a, target)
        row = db.get(Identity, d.id)
        available(row)
        return dict(identity=row.identity, account=d.account_id)


@bp.post("/v1/keys/claim")
def claim():
    c = actor()
    p = body("target_device")
    limit("claim", c["sub"], 50, 3600)
    with tx() as db:
        a, _, _ = authorized(db, c)
        d = recipient(db, a, p["target_device"])
        row = db.get(Identity, d.id)
        available(row and row.expires_at > now())
        k = db.scalar(
            pool(d.id)
            .order_by(Prekey.number)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        check(k, 409, "no_prekeys")
        k.claimed = now()
        return dict(
            identity=row.identity,
            registration=row.registration,
            signed=dict(id=row.signed_id, key=row.signed, signature=row.signature),
            one_time=dict(id=k.number, key=k.public),
        )


def notify(owner, event, p):
    hub = app.extensions["hub"]
    with hub.guard:
        for sid, link in list(hub.links.items()):
            if link.owner == owner and hub.valid(link):
                hub.io.emit(event, p, to=sid)


def submit(c, p):
    fields(p, "target cid flavor body expires")
    identifier(p["cid"])
    integer(p["flavor"], 1, 3)
    check(p["flavor"] in (1, 3))
    integer(p["expires"], now() + 1, now() + 604830)
    raw = binary(p["body"], 48, 65536)
    check(raw[0] == 0x33)
    h = hashlib.sha256(raw).digest()
    limit("sealed", c["sub"], 180, 60)
    with tx() as db:
        a, d, _ = auth(db, c)
        dest = recipient(db, a, p["target"])
        available(db.get(Identity, d.id) and db.get(Identity, dest.id))
        prev = db.scalar(
            select(Letter).where(
                Letter.sender == d.id, Letter.target == dest.id, Letter.cid == p["cid"]
            )
        )
        if prev:
            check(
                (prev.digest, prev.flavor, prev.expires_at)
                == (h, p["flavor"], p["expires"]),
                409,
                "conflict",
            )
            return dict(seq=prev.seq, duplicate=True)
        count = db.scalar(
            select(func.count())
            .select_from(Letter)
            .where(
                Letter.target == dest.id,
                Letter.body.is_not(None),
                Letter.expires_at > now(),
            )
        )
        check(count < 1000, 429, "mailbox_full")
        row = Letter(
            sender=d.id,
            target=dest.id,
            cid=p["cid"],
            flavor=p["flavor"],
            body=raw,
            digest=h,
            expires_at=p["expires"],
        )
        db.add(row)
        for x, y in ((a.id, dest.account_id), (dest.account_id, a.id)):
            entry(db, x, y).conversation = True
        db.flush()
    notify(dest.account_id, "inbox.ready", {})
    return dict(seq=row.seq, duplicate=False)


@bp.post("/v1/sealed")
def post():
    return submit(actor(), request.get_json())


@bp.get("/v1/sealed")
def read():
    c = actor()
    with tx() as db:
        _, d, _ = authorized(db, c)
        rows = db.execute(
            select(Letter, Device.account_id)
            .join(Device, Device.id == Letter.sender)
            .join(Account, Account.id == Device.account_id)
            .where(
                Letter.target == d.id,
                Letter.body.is_not(None),
                Letter.expires_at > now(),
                Device.status == "active",
                Account.state == "active",
            )
            .order_by(Letter.seq)
            .limit(8)
        ).all()
        return dict(
            items=[
                dict(
                    seq=r.seq,
                    cid=r.cid,
                    sender=r.sender,
                    account=owner,
                    flavor=r.flavor,
                    body=base64.b64encode(r.body).decode(),
                    expires=r.expires_at,
                )
                for r, owner in rows
            ]
        )


@bp.post("/v1/sealed/ack")
def ack():
    c = actor()
    seqs = body("seqs")["seqs"]
    check(type(seqs) is list and 1 <= len(seqs) <= 8)
    with tx() as db:
        _, d, _ = authorized(db, c)
        for n in seqs:
            r = db.get(Letter, integer(n))
            available(r and r.target == d.id)
            r.body = None
    return "", 204
