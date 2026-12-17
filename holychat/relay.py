"""Phase 3 fixed samples. Never accept user text or arbitrary bytes in this phase."""

import base64
import hashlib

from flask import Blueprint, request
from flask import current_app as app
from sqlalchemy import func, select

from .models import Account, Device, Envelope
from .people import actor, allowed, available, entry, identifier, mutual
from .security import active, authorized, check, limit, string
from .store import now, tx

relay = Blueprint("relay", __name__)
KINDS = ("sample", "reply", "forward", "delivered", "read", "delete")
BODIES = {k: base64.b64encode(bytes([i]) * 32).decode() for i, k in enumerate(KINDS, 1)}
CONTENT = ("sample", "reply", "forward")
MAX_SEQ = 2**53 - 1


def integer(n, lo=1, hi=MAX_SEQ):
    check(type(n) is int and lo <= n <= hi)
    return n


def fields(p, names):
    check(type(p) is dict and set(p) == set(names.split()))


def wire(row, sender_id):
    return dict(
        seq=row.seq,
        sender_id=sender_id,
        sender_device=row.sender_device,
        client_id=row.client_id,
        kind=row.kind,
        ref_seq=row.ref_seq,
        expires_at=row.expires_at,
        body=base64.b64encode(row.body).decode(),
    )


def auth(db, c):
    if "cnf" in c:
        return authorized(db, c)
    check(c["exp"] > now(), 401, "unauthorized")
    return active(db, c["sid"])


def parse(p):
    check(type(p) is dict)
    kind = p.get("kind", "sample")
    check(kind in KINDS)
    keys = "client_id target_device roster_version ttl_s body"
    if "kind" in p:
        keys += " kind"
    if kind not in ("sample", "forward"):
        keys += " ref_seq"
        integer(p.get("ref_seq"))
    fields(p, keys)
    identifier(p["client_id"])
    identifier(p["target_device"])
    integer(p["roster_version"])
    integer(p["ttl_s"], 1, 604800)
    check(p["body"] == BODIES[kind], 400, "samples_only")
    return kind, base64.b64decode(p["body"], validate=True)


def original(db, seq, kind, me, other, t):
    row = db.get(Envelope, seq, with_for_update=True)
    available(
        row and row.kind in CONTENT and row.expires_at > t and row.removed_at is None
    )
    direction = (row.sender_device, row.target_device)
    if kind == "delete":
        available(direction == (me, other))
        row.removed_at = t
        row.body = None
    elif kind == "reply":
        available(direction in ((other, me), (me, other)))
    else:
        available(direction == (other, me) and row.acked_at is not None)
        if kind == "read":
            prior = db.scalar(
                select(Envelope.seq).where(
                    Envelope.sender_device == me,
                    Envelope.ref_seq == row.seq,
                    Envelope.kind == "delivered",
                )
            )
            check(prior, 409, "delivery_required")
    return row


def send(c, p):
    check(app.config["DEV"], 403, "phase3_dev_only")
    kind, data = parse(p)
    target = p["target_device"]
    limit("send", c["sub"], 120, 60)
    with tx() as db:
        other = db.scalar(select(Device.account_id).where(Device.id == target))
        available(other and other != c["sub"])
        # In addition to the single-process guard, lock both accounts in stable order.
        db.scalars(
            select(Account)
            .where(Account.id.in_([c["sub"], other]))
            .order_by(Account.id)
            .with_for_update()
        ).all()
        a, d, _ = auth(db, c)
        available(
            allowed(db, a.id, other) and db.get(Device, target).status == "active"
        )
        check(
            db.get(Account, other).roster_version == p["roster_version"],
            409,
            "roster_changed",
        )
        if kind == "read":
            check(mutual(db, a.id, other, "allow_read"), 403, "privacy")
        h = hashlib.sha256(data).digest()
        old = db.scalar(
            select(Envelope).where(
                Envelope.sender_device == d.id,
                Envelope.target_device == target,
                Envelope.client_id == p["client_id"],
            )
        )
        t = now()
        if old:
            check(
                old.expires_at > t and old.removed_at is None, 409, "expired_or_removed"
            )
            check(
                (old.kind, old.body_hash, old.ref_seq, old.ttl_s)
                == (kind, h, p.get("ref_seq"), p["ttl_s"]),
                409,
                "conflict",
            )
            return dict(seq=old.seq, duplicate=True)
        expires = t + p["ttl_s"]
        if "ref_seq" in p:
            ref = original(db, p["ref_seq"], kind, d.id, target, t)
            if kind != "reply":
                expires = min(expires, ref.expires_at)
        count = db.scalar(
            select(func.count())
            .select_from(Envelope)
            .where(
                Envelope.target_device == target,
                Envelope.body.is_not(None),
                Envelope.expires_at > t,
            )
        )
        check(count < 1000, 429, "mailbox_full")
        row = Envelope(
            sender_device=d.id,
            target_device=target,
            client_id=p["client_id"],
            kind=kind,
            ref_seq=p.get("ref_seq"),
            body=data,
            body_hash=h,
            created_at=t,
            ttl_s=p["ttl_s"],
            expires_at=expires,
        )
        db.add(row)
        for owner, peer in ((a.id, other), (other, a.id)):
            entry(db, owner, peer).conversation = True
        db.flush()
        packet = wire(row, a.id)
    # Commit first. Recovery always reads the SQL mailbox if live emit fails.
    app.extensions["hub"].deliver(other, packet)
    return dict(seq=row.seq, duplicate=False)


def sync(c, p):
    fields(p, "after limit")
    after = integer(p["after"], 0)
    size = integer(p["limit"], 1, 50)
    with tx() as db:
        _, d, _ = auth(db, c)
        rows = db.execute(
            select(Envelope, Device.account_id)
            .join(Device, Device.id == Envelope.sender_device)
            .join(Account, Account.id == Device.account_id)
            .where(
                Envelope.target_device == d.id,
                Envelope.seq > after,
                Envelope.body.is_not(None),
                Envelope.expires_at > now(),
                Device.status == "active",
                Account.state == "active",
            )
            .order_by(Envelope.seq)
            .limit(size + 1)
        ).all()
        items = [wire(r, owner) for r, owner in rows[:size]]
        return dict(
            items=items,
            next_after=items[-1]["seq"] if items else after,
            more=len(rows) > size,
        )


def ack(c, p):
    fields(p, "seq")
    seq = integer(p["seq"])
    with tx() as db:
        _, d, _ = auth(db, c)
        row = db.scalar(
            select(Envelope)
            .where(
                Envelope.target_device == d.id,
                Envelope.seq == seq,
                Envelope.expires_at > now(),
                Envelope.removed_at.is_(None),
            )
            .with_for_update()
        )
        available(row)
        if row.acked_at is None:
            row.acked_at = now()
            row.body = None
    return {}


@relay.post("/v1/envelopes")
def post():
    result = send(actor(), request.get_json())
    return result, 200 if result["duplicate"] else 201


@relay.get("/v1/inbox")
def inbox():
    c = actor()
    params = {"after": 0, "limit": 25}
    for k in request.args:
        check(
            k in params
            and len(request.args.getlist(k)) == 1
            and string(request.args[k], r"[0-9]{1,16}")
        )
        params[k] = int(request.args[k])
    return sync(c, params)


@relay.post("/v1/inbox/ack")
def acknowledge():
    ack(actor(), request.get_json())
    return "", 204
