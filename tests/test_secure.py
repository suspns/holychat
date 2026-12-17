import base64
from concurrent.futures import ThreadPoolExecutor

from holychat.models import Letter
from holychat.store import now, tx, uid

from .test_relay import PeerEnvironment


def encoded(n, first=5):
    return base64.b64encode(bytes([first]) + bytes(n - 1)).decode()


def bundle():
    return dict(
        identity=encoded(33),
        registration=34,
        signed=dict(id=1, key=encoded(33), signature=encoded(64)),
        one_time=[dict(id=i, key=encoded(33)) for i in (2, 3)],
    )


class SecureTests(PeerEnvironment):
    def setUp(self):
        super().setUp()
        self.mutual()
        for u in (self.a, self.b):
            self.assertEqual(
                self.call(u, "/v1/keys/self", bundle(), "PUT").status_code, 200
            )

    def test_atomic_prekeys(self):
        def claim(i):
            return self.call(self.a, "/v1/keys/claim", dict(target_device=self.b.did))

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(claim, range(2)))
        self.assertEqual({r.json["one_time"]["id"] for r in results}, {2, 3})
        self.call(self.b, "/v1/keys/self", bundle(), "PUT")
        self.assertEqual(claim(3).status_code, 409)

    def test_identity_immutable(self):
        b = bundle()
        b["registration"] = 42
        self.assertEqual(self.call(self.a, "/v1/keys/self", b, "PUT").status_code, 409)

    def test_mailbox(self):
        data = dict(
            target=self.b.did,
            cid=uid(),
            flavor=3,
            expires=now() + 600,
            body=encoded(100, 51),
        )
        path = "/v1/sealed"
        self.assertEqual(
            self.call(self.a, path, dict(data, text="hello")).status_code, 400
        )
        result = self.call(self.a, path, data).json
        self.assertTrue(self.call(self.a, path, data).json["duplicate"])
        self.assertFalse(self.call(self.a, path, method="GET").json["items"])
        ack = dict(seqs=[result["seq"]])
        self.assertEqual(self.call(self.a, path + "/ack", ack).status_code, 404)
        self.assertEqual(
            self.call(self.b, path, method="GET").json["items"][0]["body"], data["body"]
        )
        self.assertEqual(self.call(self.b, path + "/ack", ack).status_code, 204)
        with self.app.app_context(), tx() as db:
            self.assertIsNone(db.get(Letter, result["seq"]).body)
