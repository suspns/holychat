"""Development mailbox is available only to the local OS user."""

import os
import re

import requests
from flask import current_app as app

from .security import Denied


def dispatch(cid, phone, code, purpose):
    if app.config["DEV"]:
        out = app.config["DIRECTORY"] / "outbox"
        out.mkdir(mode=0o700, exist_ok=True)
        fd = os.open(out / cid, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as file:
            file.write(code)
        return
    sms = app.config["SMS"]
    if not re.fullmatch(r"AC[0-9a-fA-F]{32}", sms["SID"]):
        raise Denied(503, "sms_unavailable")
    action = {
        "login": "sign in",
        "delete_account": "delete account",
        "revoke_device": "remove device",
    }[purpose]
    try:
        response = requests.post(
            "https://api.twilio.com/2010-04-01/Accounts/"
            + sms["SID"]
            + "/Messages.json",
            data={
                "To": phone,
                "From": sms["FROM"],
                "Body": f"HolyChat {action} code {code}. Valid for 3 minutes. Never share it.",
            },
            auth=(sms["KEY"], sms["SECRET"]),
            timeout=(3, 7),
            allow_redirects=False,
        )
        if response.status_code != 201:
            raise Denied(503, "sms_unavailable")
    except requests.RequestException:
        raise Denied(503, "sms_unavailable") from None
