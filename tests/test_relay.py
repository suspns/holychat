from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

from holychat.config import home
from holychat.models import Envelope
from holychat.store import clean, now, tx
from tests.test_auth import ME, OTP, TICKET, VERIFY, AuthEnvironment
from tools.client import DeviceClient, mailbox
from tools.outbox import Local, packet

LOOK = "/v1/contacts/lookup"
OPT = "/v1/me/consents/discovery"
POST = "/v1/envelopes"
BOX = "/v1/inbox"
BLOCK = "/v1/me/blocks"


class PeerEnvironment(AuthEnvironment):
    def setUp(self):
        super().setUp()
        self.app.testing = True
        self.a = self.enroll("34")
        self.b = self.enroll("35")

    def enroll(self, suffix):
        key = DeviceClient()
        phone = "+120255501" + suffix
        cid = self.req(OTP, key.start(phone=phone), device=key).json["challenge_id"]
        t = self.req(VERIFY, mailbox(cid, phone), device=key).json
        return SimpleNamespace(
            key=key,
            phone=phone,
            token=t["access_token"],
            aid=t["account_id"],
            did=t["device_id"],
        )

    def call(self, user, path, p=None, method="POST"):
        return self.req(path, p, user.token, method, user.key)

    def opt(self, u, grant=True):
        r = self.call(u, OPT, dict(notice_version="discovery-v1", granted=grant), "PUT")
        self.assertEqual(r.status_code, 204)

    def lookup(self, a, b):
        return self.call(a, LOOK, dict(phone_e164=b.phone)).json["match"]

    def allow(self, u, enabled=True):
        self.assertEqual(
            self.call(
                u,
                ME,
                dict(
                    privacy=dict(
                        allow_read=enabled, allow_presence=enabled, allow_typing=enabled
                    )
                ),
                "PATCH",
            ).status_code,
            200,
        )

    def mutual(self):
        for u, v in ((self.a, self.b), (self.b, self.a)):
            self.opt(v)
            self.allow(v)
            self.assertEqual(self.lookup(u, v)["id"], v.aid)

    def connect(self, u):
        t = self.call(u, TICKET).json["ticket"]
        s = self.app.extensions["socketio"].test_client(self.app, auth={"ticket": t})
        self.assertTrue(s.is_connected())
        self.addCleanup(lambda: s.disconnect() if s.is_connected() else None)
        return s

    def emit(self, s, name, p):
        return s.emit(name, p, callback=True)


class RelayTests(PeerEnvironment):
    def test_discovery(self):
        a, b = self.a, self.b
        self.assertIsNone(self.lookup(a, b))
        self.assertEqual(
            self.call(b, ME, {"privacy": {"discoverable": True}}, "PATCH").status_code,
            400,
        )
        self.opt(b)
        self.assertEqual(self.lookup(a, b)["id"], b.aid)
        self.assertEqual(
            self.call(a, "/v1/peers/" + b.aid, method="GET").status_code, 200
        )
        self.opt(b, False)
        self.assertIsNone(self.lookup(a, b))
        self.assertEqual(self.call(a, POST, packet(b.did)).status_code, 404)

    def test_first_contact_and_reply(self):
        a, b = self.a, self.b
        self.opt(b)
        self.lookup(a, b)
        seq = self.call(a, POST, packet(b.did)).json["seq"]
        self.assertEqual(
            self.call(b, POST, packet(a.did, "reply", seq)).status_code, 201
        )
        self.assertEqual(
            self.call(b, POST, packet(a.did, "reply", seq + 1000)).status_code, 404
        )

    def test_cross_transport_retry(self):
        self.mutual()
        a, b = self.a, self.b
        sa, sb = self.connect(a), self.connect(b)
        p = packet(b.did)
        result = self.emit(sa, "message.send", p)
        self.assertTrue(result["ok"])
        seq = result["seq"]
        self.assertEqual(self.call(a, POST, p).json, dict(seq=seq, duplicate=True))
        self.assertEqual(len(sb.get_received()), 1)
        self.assertEqual(self.call(a, POST, dict(p, ttl_s=7)).status_code, 409)
        self.assertEqual(self.call(b, BOX, method="GET").json["items"][0]["seq"], seq)
        self.assertEqual(self.call(b, BOX + "/ack", dict(seq=seq)).status_code, 204)
        self.assertTrue(self.emit(sb, "inbox.ack", dict(seq=seq))["ok"])
        self.assertTrue(self.emit(sa, "message.send", p)["duplicate"])
        self.assertFalse(self.call(b, BOX, method="GET").json["items"])
        with self.app.app_context(), tx() as db:
            self.assertIsNone(db.get(Envelope, seq).body)

    def test_paged_recovery(self):
        self.mutual()
        a, b = self.a, self.b
        for _ in range(3):
            self.call(a, POST, packet(b.did))
        page = self.call(b, BOX + "?limit=2", method="GET").json
        self.assertTrue(page["more"])
        last = self.call(
            b, BOX + "?after=" + str(page["next_after"]), method="GET"
        ).json
        self.assertEqual(len(last["items"]), 1)
        self.assertFalse(last["more"])
        for bad in ("limit=51", "limit=2&limit=1", "after=-1", "device=x"):
            self.assertEqual(
                self.call(b, BOX + "?" + bad, method="GET").status_code, 400
            )

    def test_third_party_and_spoof(self):
        self.mutual()
        a, b, c = self.a, self.b, self.enroll("36")
        sc = self.connect(c)
        seq = self.call(a, POST, packet(b.did)).json["seq"]
        self.assertFalse(sc.get_received())
        self.assertEqual(self.call(c, BOX, method="GET").json["items"], [])
        self.assertEqual(self.call(c, BOX + "/ack", dict(seq=seq)).status_code, 404)
        self.assertEqual(self.call(c, POST, packet(b.did)).status_code, 404)
        self.lookup(c, b)
        self.assertEqual(
            self.call(c, POST, packet(b.did, "delete", seq)).status_code, 404
        )
        self.assertEqual(
            self.call(a, POST, dict(packet(b.did), sender_device=c.did)).status_code,
            400,
        )

    def test_concurrent_duplicate(self):
        self.mutual()
        p = packet(self.b.did)
        with ThreadPoolExecutor(2) as pool:
            res = list(pool.map(lambda item: self.call(self.a, POST, item), [p, p]))
        self.assertEqual(sorted(r.status_code for r in res), [200, 201])
        self.assertEqual(res[0].json["seq"], res[1].json["seq"])

    def test_receipt_order_and_privacy(self):
        self.mutual()
        a, b = self.a, self.b
        seq = self.call(a, POST, packet(b.did)).json["seq"]
        delivered = packet(a.did, "delivered", seq)
        read = packet(a.did, "read", seq)
        self.assertEqual(self.call(b, POST, delivered).status_code, 404)
        self.call(b, BOX + "/ack", dict(seq=seq))
        self.assertEqual(self.call(b, POST, read).status_code, 409)
        self.assertEqual(self.call(b, POST, delivered).status_code, 201)
        self.allow(a, False)
        self.assertEqual(self.call(b, POST, read).status_code, 403)
        self.allow(a)
        self.assertEqual(self.call(b, POST, read).status_code, 201)
        self.allow(b, False)
        self.assertEqual(
            [m["kind"] for m in self.call(a, BOX, method="GET").json["items"]],
            ["delivered"],
        )

    def test_tombstone(self):
        self.mutual()
        a, b = self.a, self.b
        p = packet(b.did)
        seq = self.call(a, POST, p).json["seq"]
        self.assertEqual(
            self.call(b, POST, packet(a.did, "delete", seq)).status_code, 404
        )
        self.assertEqual(
            self.call(a, POST, packet(b.did, "delete", seq)).status_code, 201
        )
        self.assertEqual(self.call(a, POST, p).status_code, 409)
        self.assertEqual(
            [m["kind"] for m in self.call(b, BOX, method="GET").json["items"]],
            ["delete"],
        )

    def test_block_report_and_unblock(self):
        self.mutual()
        a, b = self.a, self.b
        self.call(a, POST, packet(b.did))
        path = BLOCK + "/" + a.aid
        for _ in range(2):
            self.assertEqual(self.call(b, path, method="PUT").status_code, 204)
        self.assertEqual(self.call(b, BLOCK, method="GET").json["peer_ids"], [a.aid])
        self.assertIsNone(self.lookup(a, b))
        self.assertEqual(self.call(a, POST, packet(b.did)).status_code, 404)
        self.assertEqual(self.call(b, POST, packet(a.did)).status_code, 404)
        self.assertEqual(
            self.call(
                b, "/v1/reports", dict(peer_id=a.aid, reason="abuse")
            ).status_code,
            202,
        )
        self.assertEqual(
            self.call(
                b, "/v1/reports", dict(peer_id=a.aid, reason="abuse", text="x")
            ).status_code,
            400,
        )
        self.call(b, path, method="DELETE")
        self.assertFalse(self.call(b, BOX, method="GET").json["items"])
        self.assertEqual(self.call(a, POST, packet(b.did)).status_code, 201)

    def test_typing_presence(self):
        self.mutual()
        a, b = self.a, self.b
        sa, sb = self.connect(a), self.connect(b)
        self.emit(sa, "presence.watch", {"peer_ids": [b.aid]})
        self.assertTrue(sa.get_received()[0]["args"][0]["online"])
        self.emit(sb, "typing.set", dict(peer_id=a.aid, active=True))
        self.assertEqual(sa.get_received()[0]["name"], "typing.changed")
        self.allow(b, False)
        self.emit(sb, "typing.set", dict(peer_id=a.aid, active=True))
        self.emit(sb, "presence.ping", {})
        self.assertFalse(sa.get_received())
        self.allow(b)
        self.call(b, BLOCK + "/" + a.aid, method="PUT")
        self.emit(sb, "typing.set", dict(peer_id=a.aid, active=True))
        self.emit(sb, "presence.ping", {})
        self.assertFalse(sa.get_received())

    def test_expiry_and_clean(self):
        self.mutual()
        seq = self.call(self.a, POST, packet(self.b.did, ttl=5)).json["seq"]
        with patch("holychat.relay.now", return_value=now() + 6):
            self.assertFalse(self.call(self.b, BOX, method="GET").json["items"])
        with (
            self.app.app_context(),
            patch("holychat.store.now", return_value=now() + 6),
        ):
            clean()
            with tx() as db:
                self.assertIsNone(db.get(Envelope, seq))

    def test_socket_expiry(self):
        self.mutual()
        sock = self.connect(self.b)
        hub = self.app.extensions["hub"]
        for link in hub.links.values():
            link.claims["exp"] = now() - 1
        with self.app.app_context():
            hub.sweep()
        self.assertFalse(sock.is_connected())

    def test_offline_retry(self):
        f = home() / "persist.sqlite"
        local = Local(f)
        p = packet(self.b.did)
        local.queue(p)
        local.flush(lambda item: dict(ok=False, error="network"))
        local.close()
        local = Local(f)
        self.addCleanup(local.close)
        self.assertEqual(local.flush(lambda item: self.fail("early")), [])
        with patch("tools.outbox.time.time", return_value=now() + 30):
            local.flush(
                lambda item: (
                    dict(ok=True, seq=77) if item == p else self.fail("changed packet")
                )
            )
            self.assertEqual(local.status(77), "sent")
            local.hide(77)
            self.assertIsNone(local.status(77))

    def test_validation_and_gate(self):
        self.mutual()
        a, b = self.a, self.b
        sock = self.connect(a)
        for bad in (
            None,
            [],
            {"text": "test"},
            dict(packet(b.did), body="YQ=="),
            dict(packet(b.did), ttl_s=True),
            dict(packet(b.did), ttl_s=604801),
            dict(packet(b.did), roster_version=2),
        ):
            self.assertFalse(self.emit(sock, "message.send", bad)["ok"])
        with patch.dict(self.app.config, DEV=False):
            self.assertEqual(self.call(a, POST, packet(b.did)).status_code, 403)
            self.assertFalse(self.emit(sock, "message.send", packet(b.did))["ok"])

    def test_restart(self):
        from holychat import create_app

        self.mutual()
        first = self.call(self.a, POST, packet(self.b.did)).json["seq"]
        other = create_app()
        other.config["SERVER_NAME"] = "127.0.0.1:5056"
        self.addCleanup(other.extensions["engine"].dispose)
        with patch.object(self, "app", other):
            self.assertEqual(
                self.call(self.b, BOX, method="GET").json["items"][0]["seq"], first
            )

    def test_contacts_and_identity(self):
        a, b = self.a, self.b
        self.opt(b)
        self.lookup(a, b)
        self.call(a, POST, packet(b.did))
        msg = self.call(b, BOX, method="GET").json["items"][0]
        self.assertEqual(msg["sender_id"], a.aid)
        listing = self.call(b, "/v1/contacts", method="GET").json["items"]
        self.assertEqual(listing[0]["id"], a.aid)
        self.assertFalse(listing[0]["saved"])
        self.assertTrue(listing[0]["conversation"])
        self.assertNotIn("phone_e164", listing[0])
        self.call(b, BLOCK + "/" + a.aid, method="PUT")
        self.assertFalse(self.call(b, "/v1/contacts", method="GET").json["items"])

    def test_receipt_before_send_callback(self):
        local = Local(home() / "ordering.sqlite")
        self.addCleanup(local.close)
        local.queue(packet(self.b.did))
        for kind, seq in (("read", 15), ("delivered", 14)):
            local.save(
                dict(**packet(self.a.did, kind, 12), seq=seq, expires_at=now() + 60)
            )
        local.flush(lambda p: dict(ok=True, seq=12))
        self.assertEqual(local.status(12), "read")

    def test_disappearing_and_lease(self):
        self.mutual()
        sa, sb = self.connect(self.a), self.connect(self.b)
        self.emit(sa, "presence.watch", {"peer_ids": [self.b.aid]})
        self.assertTrue(sa.get_received()[0]["args"][0]["online"])
        with (
            self.app.app_context(),
            patch("holychat.realtime.now", return_value=now() + 47),
        ):
            self.app.extensions["hub"].sweep()
        self.assertFalse(sa.get_received()[-1]["args"][0]["online"])
        self.emit(sb, "presence.ping", {})
        self.assertTrue(sa.get_received()[0]["args"][0]["online"])
        local = Local(home() / "expiry.sqlite")
        self.addCleanup(local.close)
        local.save(dict(**packet(self.b.did), seq=22, expires_at=now() + 2))
        with patch("tools.outbox.time.time", return_value=now() + 3):
            self.assertIsNone(local.status(22))
