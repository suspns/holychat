import hmac
import secrets
import unicodedata

import phonenumbers
from flask import Blueprint, g, request
from flask import current_app as app
from sqlalchemy import delete, select, update

from .models import Account, Challenge, Deletion, Device, Profile, Refresh, Session
from .security import (
    Denied,
    active,
    authorized,
    check,
    consume,
    credentials,
    digest,
    grant,
    issue,
    limit,
    mac,
    proof,
    seal,
    string,
)
from .sms import dispatch
from .store import now, tx, uid

api = Blueprint("api", __name__)
PRIVACY = ("discoverable", "allow_presence", "allow_read", "allow_typing")


def body(*fields, partial=False):
    data = request.get_json()
    check(
        type(data) is dict
        and data
        and set(data) <= set(fields)
        and (partial or len(data) == len(fields))
    )
    return data


def number(raw):
    check(string(raw, r"\+[1-9][0-9]{7,14}"))
    try:
        parsed = phonenumbers.parse(raw, None)
    except phonenumbers.NumberParseException:
        raise Denied(400, "invalid") from None
    check(
        phonenumbers.is_valid_number(parsed)
        and phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        == raw
    )
    return mac("index", raw)


@api.get("/healthz")
def health():
    return {"status": "ok", "mode": "dev" if app.config["DEV"] else "production"}


@api.post("/v1/auth/otp")
def otp():
    p = body("phone_e164", "proof_jwk", "purpose")
    purpose = p["purpose"]
    check(purpose in ("login", "delete_account", "revoke_device"))
    phone = p["phone_e164"]
    if app.config["DEV"]:
        check(string(phone, r"\+120255501[0-9]{2}"), 400, "use_demo_number")
    tag = number(phone)
    sid = None
    if purpose == "login":
        jkt, jwk = proof()
        check(p["proof_jwk"] == jwk)
    else:
        claims = credentials()
        with tx() as db:
            a, d, s = authorized(db, claims)
            check(a.phone_tag == tag, 403, "unavailable")
            sid, jkt = s.id, d.proof_jkt
        check(p["proof_jwk"] == g.proof_jwk)
    limit("sms-ip", request.remote_addr, 15, 3600)
    limit("sms-key", jkt, 8, 3600)
    limit("cooldown", tag.hex(), 1, 60)
    limit("sms-number", tag.hex(), 5, 3600)
    limit("sms-budget", "all", app.config["DAILY_LIMIT"], 86400)
    cid, code, expires = uid(), f"{secrets.randbelow(1000000):06d}", now() + 180
    with tx() as db:
        db.execute(
            update(Challenge)
            .where(Challenge.phone_tag == tag, Challenge.consumed_at.is_(None))
            .values(consumed_at=now())
        )
        db.add(
            Challenge(
                id=cid,
                phone_tag=tag,
                purpose=purpose,
                session_id=sid,
                proof_jkt=jkt,
                code_mac=mac("otp", cid + code),
                expires_at=expires,
            )
        )
    try:
        dispatch(cid, phone, code, purpose)
    except (Denied, OSError):
        with tx() as db:
            db.execute(delete(Challenge).where(Challenge.id == cid))
        raise Denied(503, "sms_unavailable") from None
    return dict(challenge_id=cid, expires_at=expires, retry_after=60), 202


def login(db, row, phone):
    a = db.scalar(
        select(Account).where(Account.phone_tag == row.phone_tag).with_for_update()
    )
    t = now()
    if a is None:
        if db.scalar(select(Device.id).where(Device.proof_jkt == row.proof_jkt)):
            return {"error": "device_unavailable"}, 403
        aid = uid()
        a = Account(
            id=aid, phone_tag=row.phone_tag, phone_box=seal(phone, aid), created_at=t
        )
        db.add(a)
        db.flush()
        d = Device(id=uid(), account_id=aid, proof_jkt=row.proof_jkt, registered_at=t)
        db.add_all([Profile(account_id=aid), d])
        db.flush()
    else:
        d = db.scalar(
            select(Device)
            .where(
                Device.account_id == a.id,
                Device.proof_jkt == row.proof_jkt,
                Device.status == "active",
            )
            .with_for_update()
        )
        if a.state != "active" or not d:
            return {"error": "trusted_device_required"}, 403
        db.execute(
            update(Session)
            .where(Session.device_id == d.id, Session.revoked_at.is_(None))
            .values(revoked_at=t)
        )
    s = Session(id=uid(), device_id=d.id, created_at=t, expires_at=t + 30 * 86400)
    db.add(s)
    db.flush()
    return issue(db, a, d, s, 0)


@api.post("/v1/auth/verify")
def verify():
    p = body("phone_e164", "challenge_id", "code")
    tag = number(p["phone_e164"])
    check(string(p["code"], r"[0-9]{6}") and string(p["challenge_id"], r"[a-f0-9]{32}"))
    claims = credentials() if "Authorization" in request.headers else None
    jkt = claims["cnf"]["jkt"] if claims else proof()[0]
    limit("verify-ip", request.remote_addr, 60, 600)
    limit("verify-key", jkt, 20, 600)
    with tx() as db:
        if claims:
            authorized(db, claims)
        row = db.get(Challenge, p["challenge_id"], with_for_update=True)
        if (
            not row
            or row.consumed_at is not None
            or row.expires_at <= now()
            or row.tries >= 5
            or row.proof_jkt != jkt
            or row.phone_tag != tag
            or row.session_id != (claims["sid"] if claims else None)
        ):
            raise Denied(401, "invalid_code")
        row.tries += 1
        if not hmac.compare_digest(row.code_mac, mac("otp", row.id + p["code"])):
            if row.tries >= 5:
                row.consumed_at = now()
            # Normal return commits the failed attempt.
            return {"error": "invalid_code"}, 401
        row.consumed_at = now()
        if row.purpose == "login":
            return login(db, row, p["phone_e164"])
        expires = now() + 120
        return dict(
            step_up_token=grant(db, row.session_id, row.purpose, expires),
            expires_at=expires,
        )


@api.post("/v1/auth/refresh")
def refresh():
    raw = body("refresh_token")["refresh_token"]
    check(string(raw, r"[a-zA-Z0-9_-]{43}"))
    jkt, _ = proof()
    key = digest(raw)
    with tx() as db:
        sid = db.scalar(select(Refresh.session_id).where(Refresh.digest == key))
        if not sid:
            raise Denied()
        a, d, s = active(db, sid, jkt)
        old = db.get(Refresh, key, with_for_update=True)
        if old.used_at is not None:
            s.revoked_at = now()
            return {"error": "reauthenticate"}, 401
        if old.expires_at <= now():
            raise Denied()
        old.used_at = now()
        db.flush()
        return issue(db, a, d, s, old.generation + 1)


@api.post("/v1/auth/logout")
def logout():
    claims = credentials()
    with tx() as db:
        _, d, session = authorized(db, claims)
        session.revoked_at = now()
        from .models import Push

        db.execute(delete(Push).where(Push.device == d.id))
    return "", 204


@api.post("/v1/auth/socket-ticket")
def ticket():
    claims = credentials()
    with tx() as db:
        a, d, s = authorized(db, claims)
        expiry = min(now() + 30, claims["exp"])
        return dict(
            ticket=grant(db, s.id, "socket", expiry, claims["exp"]), expires_at=expiry
        ), 201


def text_field(value, maximum, minimum=0):
    check(isinstance(value, str) and len(value) <= maximum)
    value = unicodedata.normalize("NFC", value.strip())
    check(
        minimum <= len(value) <= maximum
        and all(unicodedata.category(c) not in ("Cc", "Cs") for c in value)
    )
    return value


@api.route("/v1/me", methods=["GET", "PATCH", "DELETE"])
def me():
    claims = credentials()
    with tx() as db:
        a, d, s = authorized(db, claims)
        if request.method == "DELETE":
            check(body("deletion_confirmation")["deletion_confirmation"] == "DELETE")
            consume(db, request.headers.get("X-Step-Up"), "delete_account", s.id)
            a.state = "deleting"
            t = now()
            db.execute(
                update(Session).where(Session.device_id == d.id).values(revoked_at=t)
            )
            job = Deletion(
                id=uid(), account_id=a.id, requested_at=t, due_at=t + 7 * 86400
            )
            db.add(job)
            return dict(job_id=job.id, due_at=job.due_at), 202
        profile = db.get(Profile, a.id)
        if request.method == "PATCH":
            p = body("display_name", "about", "privacy", "avatar", partial=True)
            if "avatar" in p:
                check(p["avatar"] in ("initial", "sun", "leaf", "star", "moon"))
                profile.avatar = p["avatar"]
            if "display_name" in p:
                profile.display_name = text_field(p["display_name"], 60, 1)
            if "about" in p:
                profile.about = text_field(p["about"], 160)
            if "privacy" in p:
                privacy = p["privacy"]
                check(
                    type(privacy) is dict and privacy and set(privacy) <= set(PRIVACY)
                )
                for k, v in privacy.items():
                    check(type(v) is bool)
                    if k == "discoverable":
                        check(not v, 400, "use_discovery_consent")
                        from .models import Consent

                        record = db.get(Consent, (a.id, "discovery"))
                        if record:
                            record.withdrawn_at = now()
                    if k == "allow_read" and not v:
                        from sqlalchemy import or_

                        from .models import Envelope

                        db.execute(
                            update(Envelope)
                            .where(
                                Envelope.kind == "read",
                                Envelope.body.is_not(None),
                                or_(
                                    Envelope.sender_device == d.id,
                                    Envelope.target_device == d.id,
                                ),
                            )
                            .values(removed_at=now(), body=None)
                        )
                    setattr(profile, k, v)
        return dict(
            id=a.id,
            profile=dict(
                display_name=profile.display_name,
                about=profile.about,
                avatar=profile.avatar,
            ),
            privacy={k: getattr(profile, k) for k in PRIVACY},
        )


@api.get("/v1/me/devices")
def devices():
    claims = credentials()
    with tx() as db:
        a, d, s = authorized(db, claims)
        return dict(
            roster_version=a.roster_version,
            devices=[
                dict(
                    id=d.id,
                    registered_at=d.registered_at,
                    current=True,
                    status=d.status,
                )
            ],
        )


@api.delete("/v1/me/devices/<device_id>")
def revoke(device_id):
    claims = credentials()
    with tx() as db:
        a, d, s = authorized(db, claims)
        check(device_id == d.id, 404, "unavailable")
        consume(db, request.headers.get("X-Step-Up"), "revoke_device", s.id)
        d.status, d.revoked_at = "revoked", now()
        a.state = "locked"
        a.roster_version += 1
        db.execute(
            update(Session).where(Session.device_id == d.id).values(revoked_at=now())
        )
    return "", 204
