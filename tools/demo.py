"""Run only with the local simulated provider and fictional test number."""

import os

import requests
import socketio

from .client import ORIGIN, DeviceClient, load_key, mailbox


def main():
    if os.getenv("HC_MODE", "dev") != "dev":
        raise SystemExit("Dev only")
    client = DeviceClient(load_key())
    http = requests.Session()
    http.trust_env = False

    def call(method, path, payload=None, token=None, expected=200):
        r = http.request(
            method,
            ORIGIN + path,
            json=payload,
            headers=client.headers(method, path, token),
            timeout=8,
            allow_redirects=False,
        )
        if r.status_code != expected:
            raise SystemExit(
                f"{path} returned {r.status_code} ({r.json().get('error')}). "
                f"Retry after {r.headers.get('Retry-After', 'checking configuration')} seconds."
            )
        print("PASS", method, path, r.status_code)
        return r.json() if r.content else {}

    challenge = call("POST", "/v1/auth/otp", client.start(), expected=202)
    tokens = call("POST", "/v1/auth/verify", mailbox(challenge["challenge_id"]))
    access = tokens["access_token"]
    call(
        "PATCH",
        "/v1/me",
        {"display_name": "HolyChat Demo", "privacy": {"allow_read": False}},
        access,
    )
    call("GET", "/v1/me", token=access)
    call("GET", "/v1/me/devices", token=access)
    rotated = call(
        "POST", "/v1/auth/refresh", {"refresh_token": tokens["refresh_token"]}
    )
    access = rotated["access_token"]
    ticket = call("POST", "/v1/auth/socket-ticket", token=access, expected=201)
    sock = socketio.Client(reconnection=False, http_session=http)
    try:
        sock.connect(ORIGIN, auth={"ticket": ticket["ticket"]}, transports=["polling"])
        if sock.call("auth.check", timeout=5) != {
            "ok": True,
            "device_id": rotated["device_id"],
        }:
            raise SystemExit("Socket identity check failed")
        print("PASS Socket.IO auth.check")
    finally:
        if sock.connected:
            sock.disconnect()
    call("POST", "/v1/auth/logout", token=access, expected=204)
    call("GET", "/v1/me", token=access, expected=401)


if __name__ == "__main__":
    main()
