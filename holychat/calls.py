"""Server arbitration only. SDP, ICE and invitation context use sealed mail."""

import base64
import hmac
import os

from flask import Blueprint
from sqlalchemy import or_, select, update

from .api import body
from .models import Call
from .people import actor, available, blocked, identifier
from .relay import auth, fields, integer
from .sealed import notify, recipient
from .security import authorized, check, limit
from .store import now, tx

calls = Blueprint("calls", __name__)
LIVE = ("ringing", "accepted")


def expire(db):
    for old, new in zip(LIVE, ("missed", "ended")):
        db.execute(
            update(Call)
            .where(Call.state == old, Call.deadline <= now())
            .values(state=new, version=Call.version + 1)
        )


def view(r):
    return dict(
        call_id=r.id,
        caller=r.caller,
        callee=r.callee,
        state=r.state,
        version=r.version,
        deadline=r.deadline,
    )


def checked(db, user, cid):
    r = db.get(Call, identifier(cid), with_for_update=True)
    available(
        r and user in (r.caller, r.callee) and not blocked(db, r.caller, r.callee)
    )
    return r


def invite(c, p):
    fields(p, "call_id target_device")
    limit("calls", c["sub"], 20, 3600)
    with tx() as db:
        a, d, _ = auth(db, c)
        other = recipient(db, a, p["target_device"])
        expire(db)
        cid = identifier(p["call_id"])
        check(not db.get(Call, cid), 409, "conflict")
        ids = [a.id, other.account_id]
        busy = db.scalar(
            select(Call.id)
            .where(
                Call.state.in_(LIVE), or_(Call.caller.in_(ids), Call.callee.in_(ids))
            )
            .limit(1)
        )
        r = Call(
            id=cid,
            caller=a.id,
            callee=other.account_id,
            state="busy" if busy else "ringing",
            created_at=now(),
            version=1,
            deadline=now() + 30,
            expires_at=now() + 86400,
        )
        db.add(r)
        return view(r)


def action(c, p):
    fields(p, "call_id action version")
    integer(p["version"])
    with tx() as db:
        a, d, _ = auth(db, c)
        r = checked(db, a.id, p["call_id"])
        check(
            r.deadline > now() and p["version"] == r.version and r.state in LIVE,
            409,
            "conflict",
        )
        verb = p["action"]
        choices = (
            ["accept", "decline"]
            if r.state == "ringing" and a.id == r.callee
            else ["end"]
        )
        check(verb in choices, 403, "forbidden")
        r.state = {"accept": "accepted", "decline": "declined", "end": "ended"}[verb]
        r.version += 1
        r.deadline = now() + 1800 if verb == "accept" else now()
        data = view(r)
    notify(r.caller if r.callee == a.id else r.callee, "call.state", data)
    return data


@calls.get("/v1/calls/<cid>")
def state(cid):
    c = actor()
    with tx() as db:
        a, _, _ = authorized(db, c)
        expire(db)
        return view(checked(db, a.id, cid))


@calls.post("/v1/calls/ice")
def ice():
    c = actor()
    p = body("call_id")
    with tx() as db:
        a, d, _ = authorized(db, c)
        r = checked(db, a.id, p["call_id"])
        check(r.state == "accepted" and r.deadline > now(), 409, "not_accepted")
    servers = []
    host = os.environ.get("HC_TURN_HOST")
    secret = os.environ.get("HC_TURN_SECRET")
    expiry = now() + 1900
    if host and secret:
        user = f"{expiry}:{d.id}"
        # coturn REST temporary credentials, per upstream TURN REST API.
        token = base64.b64encode(
            hmac.digest(secret.encode(), user.encode(), "sha1")
        ).decode()
        servers = [
            dict(urls=["stun:" + host + ":3478"]),
            dict(
                urls=[
                    "turn:" + host + ":3478?transport=udp",
                    "turn:" + host + ":3478?transport=tcp",
                ],
                username=user,
                credential=token,
            ),
        ]
    return dict(ice_servers=servers, expires_at=expiry)
