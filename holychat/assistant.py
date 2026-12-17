"""Separate optional cloud assistant. No private conversation retrieval."""

import os

import requests
from flask import Blueprint

from .api import body, text_field
from .models import Consent
from .people import actor
from .security import Denied, authorized, check, limit
from .store import now, tx

ai = Blueprint("assistant", __name__)
VERSION = "openai-v1"


@ai.put("/v1/me/consents/ai_remote")
def consent():
    c = actor()
    p = body("granted", "notice_version")
    check(type(p["granted"]) is bool and p["notice_version"] == VERSION)
    with tx() as db:
        a, _, _ = authorized(db, c)
        record = db.get(Consent, (a.id, "ai_remote"))
        if p["granted"]:
            if not record:
                record = Consent(account_id=a.id, scope="ai_remote")
                db.add(record)
            record.notice_version = VERSION
            record.granted_at = now()
            record.withdrawn_at = None
        elif record:
            record.withdrawn_at = now()
    return "", 204


@ai.post("/v1/ai/messages")
def message():
    c = actor()
    p = body("text", "notice_version")
    check(p["notice_version"] == VERSION)
    text = text_field(p["text"], 1200, 1)
    with tx() as db:
        a, _, _ = authorized(db, c)
        consent = db.get(Consent, (a.id, "ai_remote"))
        check(
            consent
            and consent.notice_version == VERSION
            and consent.withdrawn_at is None,
            403,
            "opt_in_required",
        )
    limit("cloud", c["sub"], 10, 3600)
    token = os.getenv("HC_OPENAI_KEY")
    model = os.getenv("HC_OPENAI_MODEL")
    check(token and model, 503, "cloud_ai_disabled")
    try:
        response = requests.post(
            "https://api.openai.com/v1/responses",
            headers={"Authorization": "Bearer " + token},
            json=dict(model=model, input=text, store=False, max_output_tokens=450),
            timeout=(3, 14),
            allow_redirects=False,
        )
        if response.status_code != 200:
            raise Denied(503, "provider_unavailable")
        answer = "\n".join(
            part["text"]
            for row in response.json()["output"]
            if row.get("type") == "message"
            for part in row.get("content", [])
            if part.get("type") == "output_text"
        )
        check(answer, 503, "empty_response")
        return dict(reply=answer[:6000])
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        raise Denied(503, "provider_unavailable") from None


@ai.get("/v1/me/consents/ai_remote")
def current_consent():
    c = actor()
    with tx() as db:
        a, _, _ = authorized(db, c)
        r = db.get(Consent, (a.id, "ai_remote"))
        return dict(
            granted=bool(r and r.notice_version == VERSION and r.withdrawn_at is None)
        )
