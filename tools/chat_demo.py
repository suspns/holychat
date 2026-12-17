"""Network demonstration. Uses two fictional phones and public fixtures."""

import os
import queue
import time

import requests
import socketio

from holychat.config import home

from .client import ORIGIN, DeviceClient, load_key, mailbox
from .outbox import Local, packet


def expect(value, description):
    if not value:
        raise RuntimeError(description)
    print("PASS", description, flush=True)


class Phone:
    def __init__(self, label, number):
        self.number = number
        self.label = label
        self.signer = DeviceClient(load_key(label))
        self.http = requests.Session()
        self.http.trust_env = False
        self.token = None
        self.socket = None
        self.local = Local(home() / (label + "-synthetic.sqlite"))

    def call(self, method, path, data=None):
        r = self.http.request(
            method,
            ORIGIN + path,
            headers=self.signer.headers(method, path, self.token),
            json=data,
            timeout=8,
            allow_redirects=False,
        )
        if r.status_code >= 300:
            raise RuntimeError(
                (
                    path,
                    r.status_code,
                    r.json().get("error"),
                    r.headers.get("Retry-After"),
                )
            )
        return r.json() if r.content else None

    def login(self):
        ch = self.call("POST", "/v1/auth/otp", self.signer.start(phone=self.number))
        session = self.call(
            "POST", "/v1/auth/verify", mailbox(ch["challenge_id"], self.number)
        )
        self.token = session["access_token"]
        self.aid = session["account_id"]
        self.did = session["device_id"]
        self.call(
            "PATCH",
            "/v1/me",
            dict(
                display_name=self.label.title(),
                privacy=dict(allow_presence=True, allow_read=True, allow_typing=True),
            ),
        )
        self.call(
            "PUT",
            "/v1/me/consents/discovery",
            dict(notice_version="discovery-v1", granted=True),
        )

    def connect(self):
        ticket = self.call("POST", "/v1/auth/socket-ticket")["ticket"]
        self.events = queue.Queue()
        self.socket = socketio.Client(reconnection=False, http_session=self.http)
        self.socket.on("*", lambda event, data: self.events.put((event, data)))
        self.socket.connect(ORIGIN, auth=dict(ticket=ticket), transports=["websocket"])

    def until(self, name, condition=lambda data: True):
        end = time.monotonic() + 6
        while time.monotonic() < end:
            try:
                kind, data = self.events.get(timeout=max(0.01, end - time.monotonic()))
            except queue.Empty:
                break
            if kind == name and condition(data):
                return data
        raise TimeoutError(name)

    def emit(self, event, data):
        r = self.socket.call(event, data, timeout=5)
        if not r["ok"]:
            raise RuntimeError((event, r["error"]))
        return r

    def push(self, p):
        try:
            return self.socket.call("message.send", p, timeout=5)
        except socketio.exceptions.SocketIOError as exc:
            raise TimeoutError("Socket delivery uncertain") from exc

    def accept(self, m):
        self.local.save(m)
        self.emit("inbox.ack", dict(seq=m["seq"]))

    def close(self):
        if self.socket and self.socket.connected:
            self.socket.disconnect()
        if self.token:
            self.call("POST", "/v1/auth/logout")
        self.http.close()
        self.local.close()


def main():
    if os.getenv("HC_MODE", "dev") != "dev":
        raise SystemExit("Development only")
    a, b = Phone("alpha", "+12025550131"), Phone("beta", "+12025550132")
    try:
        a.login()
        b.login()
        for one, other in ((a, b), (b, a)):
            result = one.call(
                "POST", "/v1/contacts/lookup", {"phone_e164": other.number}
            )
            expect(
                result["match"]["devices"][0]["id"] == other.did,
                one.label + " discovers peer",
            )
        a.connect()
        first = packet(b.did)
        a.local.queue(first)
        a.local.close()
        a.local = Local(home() / "alpha-synthetic.sqlite")
        a.local.flush(a.push)
        retry = a.emit("message.send", first)
        seq = retry["seq"]
        expect(
            retry["duplicate"] and a.local.status(seq) == "sent",
            "durable outbox and idempotent retry",
        )
        b.connect()
        page = b.emit("inbox.sync", {"after": 0, "limit": 50})
        messages = [m for m in page["items"] if m["seq"] == seq]
        expect(len(messages) == 1, "offline sync")
        b.accept(messages[0])
        expect(not b.local.save(messages[0]), "duplicate suppressed after local commit")
        for status in ("delivered", "read"):
            b.emit("message.send", packet(a.did, status, seq))
            receipt = a.until("message.new", lambda m: m["kind"] == status)
            a.accept(receipt)
            expect(a.local.status(seq) == status, status + " receipt")
        a.emit("presence.watch", {"peer_ids": [b.aid]})
        expect(a.until("presence.changed")["online"], "mutual presence")
        b.emit("typing.set", dict(peer_id=a.aid, active=True))
        expect(a.until("typing.changed")["active"], "typing")
        r = a.emit("message.send", packet(b.did, "reply", seq))
        msg = b.until("message.new", lambda m: m["seq"] == r["seq"])
        b.accept(msg)
        expect(msg["ref_seq"] == seq, "live reply")
        b.socket.disconnect()
        later = a.emit("message.send", packet(b.did, "forward"))
        b.connect()
        tail = b.emit("inbox.sync", dict(after=0, limit=50))
        item = next(m for m in tail["items"] if m["seq"] == later["seq"])
        b.accept(item)
        expect(item["kind"] == "forward", "reconnect and forward")
        a.emit("message.send", packet(b.did, "delete", seq))
        b.accept(b.until("message.new", lambda m: m["kind"] == "delete"))
        expect(b.local.status(seq) is None, "delete for everyone")
        path = "/v1/me/blocks/" + a.aid
        b.call("PUT", path)
        try:
            result = a.push(packet(b.did))
            expect(result.get("error") == "unavailable", "block enforced")
        finally:
            b.call("DELETE", path)
        print("Demo complete. Synthetic data only.")
    finally:
        try:
            a.close()
        finally:
            b.close()


if __name__ == "__main__":
    main()
