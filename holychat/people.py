"""One-number opt-in discovery and contact policy."""

from flask import Blueprint, request
from flask import current_app as app
from sqlalchemy import select, update

from .api import body, number
from .models import Account, Block, Consent, Contact, Device, Envelope, Profile, Report
from .security import authorized, check, credentials, limit, string
from .store import now, tx, uid

people = Blueprint("people", __name__)
ID = r"[0-9a-f]{32}"
NOTICE = "discovery-v1"


def available(ok):
    check(ok, 404, "unavailable")


def identifier(value):
    check(string(value, ID))
    return value


def blocked(db, one, two):
    return bool(db.get(Block, (one, two)) or db.get(Block, (two, one)))


def discoverable(db, owner):
    consent = db.get(Consent, (owner, "discovery"))
    profile = db.get(Profile, owner)
    return bool(
        profile
        and profile.discoverable
        and consent
        and consent.notice_version == NOTICE
        and consent.withdrawn_at is None
    )


def allowed(db, one, two):
    link = db.get(Contact, (one, two))
    peer = db.get(Account, two)
    return bool(
        link
        and peer
        and peer.state == "active"
        and not blocked(db, one, two)
        and (link.conversation or (link.saved and discoverable(db, two)))
    )


def mutual(db, one, two, flag):
    if blocked(db, one, two):
        return False
    for owner, peer in ((one, two), (two, one)):
        a = db.get(Account, owner)
        link = db.get(Contact, (owner, peer))
        if not (
            a
            and a.state == "active"
            and link
            and link.saved
            and getattr(db.get(Profile, owner), flag)
        ):
            return False
    return True


def entry(db, owner, peer):
    row = db.get(Contact, (owner, peer))
    if not row:
        row = Contact(owner_id=owner, peer_id=peer, created_at=now())
        db.add(row)
    return row


def card(db, peer, owner):
    d = db.scalar(
        select(Device).where(Device.account_id == peer.id, Device.status == "active")
    )
    available(d)
    p = db.get(Profile, peer.id)
    return dict(
        id=peer.id,
        read_ok=mutual(db, owner, peer.id, "allow_read"),
        display_name=p.display_name,
        about=p.about,
        avatar=p.avatar,
        devices=[dict(id=d.id)],
        roster_version=peer.roster_version,
    )


def actor():
    check(app.config["DEV"], 403, "phase3_dev_only")
    return credentials()


@people.put("/v1/me/consents/discovery")
def consent():
    c = actor()
    p = body("notice_version", "granted")
    check(p["notice_version"] == NOTICE and type(p["granted"]) is bool)
    with tx() as db:
        a, _, _ = authorized(db, c)
        prior = db.get(Consent, (a.id, "discovery"))
        if p["granted"]:
            if not prior:
                prior = Consent(account_id=a.id, scope="discovery")
                db.add(prior)
            prior.notice_version = NOTICE
            prior.granted_at = now()
            prior.withdrawn_at = None
        elif prior:
            prior.withdrawn_at = now()
        db.get(Profile, a.id).discoverable = p["granted"]
    return "", 204


@people.post("/v1/contacts/lookup")
def lookup():
    c = actor()
    p = body("phone_e164")
    check(string(p["phone_e164"], r"\+120255501[0-9]{2}"), 400, "use_demo_number")
    tag = number(p["phone_e164"])
    limit("lookup", c["sub"], 20, 3600)
    with tx() as db:
        a, _, _ = authorized(db, c)
        peer = db.scalar(
            select(Account).where(Account.phone_tag == tag, Account.state == "active")
        )
        if (
            not peer
            or peer.id == a.id
            or not discoverable(db, peer.id)
            or blocked(db, a.id, peer.id)
        ):
            return {"match": None}
        entry(db, a.id, peer.id).saved = True
        return {"match": card(db, peer, a.id)}


@people.get("/v1/peers/<peer>")
def profile(peer):
    c = actor()
    with tx() as db:
        a, _, _ = authorized(db, c)
        available(allowed(db, a.id, identifier(peer)))
        return card(db, db.get(Account, peer), a.id)


@people.get("/v1/me/blocks")
def list_blocks():
    c = actor()
    with tx() as db:
        a, _, _ = authorized(db, c)
        return dict(
            peer_ids=list(
                db.scalars(select(Block.peer_id).where(Block.owner_id == a.id))
            )
        )


@people.route("/v1/me/blocks/<peer>", methods=["PUT", "DELETE"])
def block(peer):
    c = actor()
    identifier(peer)
    with tx() as db:
        a, _, _ = authorized(db, c)
        available(db.get(Contact, (a.id, peer)))
        row = db.get(Block, (a.id, peer))
        if request.method == "DELETE":
            if row:
                db.delete(row)
        else:
            if not row:
                db.add(Block(owner_id=a.id, peer_id=peer, created_at=now()))
            from sqlalchemy import delete

            from .models import Blob, Call, Letter

            ids = select(Device.id).where(Device.account_id.in_([a.id, peer]))
            db.execute(
                update(Call)
                .where(
                    Call.caller.in_([a.id, peer]),
                    Call.callee.in_([a.id, peer]),
                    Call.state.in_(["ringing", "accepted"]),
                )
                .values(state="ended", version=Call.version + 1)
            )
            db.execute(
                delete(Blob)
                .where(Blob.owner.in_(ids), Blob.target.in_(ids))
                .execution_options(synchronize_session=False)
            )
            db.execute(
                update(Letter)
                .where(Letter.sender.in_(ids), Letter.target.in_(ids))
                .values(body=None)
                .execution_options(synchronize_session=False)
            )
            db.execute(
                update(Envelope)
                .where(
                    Envelope.sender_device.in_(ids),
                    Envelope.target_device.in_(ids),
                    Envelope.removed_at.is_(None),
                )
                .values(body=None, removed_at=now())
                .execution_options(synchronize_session=False)
            )
    app.extensions["hub"].forget(a.id, peer)
    return "", 204


@people.post("/v1/reports")
def report():
    c = actor()
    p = body("peer_id", "reason")
    peer = identifier(p["peer_id"])
    check(p["reason"] in ("spam", "abuse", "impersonation", "other"))
    limit("reports", c["sub"], 10, 86400)
    with tx() as db:
        a, _, _ = authorized(db, c)
        available(db.get(Contact, (a.id, peer)))
        rid = uid()
        db.add(
            Report(
                id=rid,
                reporter_id=a.id,
                peer_id=peer,
                reason=p["reason"],
                created_at=now(),
                expires_at=now() + 30 * 86400,
            )
        )
    return {"report_id": rid}, 202


@people.get("/v1/contacts")
def contacts():
    c = actor()
    with tx() as db:
        a, _, _ = authorized(db, c)
        links = db.scalars(
            select(Contact)
            .where(Contact.owner_id == a.id)
            .order_by(Contact.created_at, Contact.peer_id)
        ).all()
        items = []
        for link in links:
            if allowed(db, a.id, link.peer_id):
                items.append(
                    dict(
                        **card(db, db.get(Account, link.peer_id), a.id),
                        saved=link.saved,
                        conversation=link.conversation,
                    )
                )
        return dict(items=items)
