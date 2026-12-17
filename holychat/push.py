"""Optional notification worker. Run separately. No message fields in FCM."""

import os
import re
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from flask import Blueprint, request
from flask import current_app as app
from sqlalchemy import func, select

from .api import body
from .models import Account, Device, Letter, Push, Session
from .people import actor
from .security import authorized, check
from .store import now, tx

push = Blueprint("push", __name__)


def configured():
    return bool(
        os.getenv("HC_FCM_PROJECT")
        and os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        and re.fullmatch("[0-9a-f]{64}", os.getenv("HC_PUSH_KEY", ""))
    )


def box():
    return AESGCM(bytes.fromhex(os.environ["HC_PUSH_KEY"]))


@push.get("/v1/features")
def features():
    return dict(
        push=configured(),
        ai=bool(os.getenv("HC_OPENAI_KEY") and os.getenv("HC_OPENAI_MODEL")),
        turn=bool(os.getenv("HC_TURN_SECRET") and os.getenv("HC_TURN_HOST")),
    )


@push.route("/v1/me/push", methods=["PUT", "DELETE"])
def token():
    c = actor()
    with tx() as db:
        _, d, _ = authorized(db, c)
        previous = db.get(Push, d.id)
        if request.method == "DELETE":
            if previous:
                db.delete(previous)
        else:
            check(configured(), 503, "push_disabled")
            token = body("fcm_token")["fcm_token"]
            check(
                isinstance(token, str) and token.isascii() and 16 <= len(token) <= 4096
            )
            nonce = secrets.token_bytes(12)
            db.merge(
                Push(
                    device=d.id,
                    wrapped=nonce + box().encrypt(nonce, token.encode(), d.id.encode()),
                    cursor=0,
                )
            )
    return "", 204


def payload(token):
    return {"message": {"token": token, "data": {"event": "sync"}}}


def run():
    if not configured():
        raise SystemExit("FCM is disabled")
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2.service_account import Credentials

    creds = Credentials.from_service_account_file(
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"],
        scopes=["https://www.googleapis.com/auth/firebase.messaging"],
    )
    project = os.environ["HC_FCM_PROJECT"]
    if not re.fullmatch("[a-z0-9-]+", project):
        raise ValueError("Invalid FCM project")
    client = AuthorizedSession(creds)
    with tx() as db:
        pending = db.execute(
            select(Push, func.max(Letter.seq))
            .join(Letter, Letter.target == Push.device)
            .join(Device, Device.id == Push.device)
            .join(Account, Account.id == Device.account_id)
            .where(
                Letter.body.is_not(None),
                Letter.expires_at > now(),
                Letter.seq > Push.cursor,
                Device.status == "active",
                Account.state == "active",
                select(Session.id)
                .where(
                    Session.device_id == Device.id,
                    Session.revoked_at.is_(None),
                    Session.expires_at > now(),
                )
                .exists(),
            )
            .group_by(Push.device)
            .limit(100)
        ).all()
    for p, seq in pending:
        t = box().decrypt(p.wrapped[:12], p.wrapped[12:], p.device.encode()).decode()
        res = client.post(
            f"https://fcm.googleapis.com/v1/projects/{project}/messages:send",
            json=payload(t),
            timeout=8,
        )
        if res.ok:
            with tx() as db:
                row = db.get(Push, p.device, with_for_update=True)
                if row and row.wrapped == p.wrapped:
                    row.cursor = max(seq, row.cursor)
        else:
            app.logger.warning("Wake request failed with HTTP %d", res.status_code)
