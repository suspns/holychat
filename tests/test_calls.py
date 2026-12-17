from unittest.mock import patch

from holychat.store import now, uid
from tests.test_relay import PeerEnvironment


class Calls(PeerEnvironment):
    def setUp(self):
        super().setUp()
        self.mutual()
        self.sa, self.sb = self.connect(self.a), self.connect(self.b)
        self.cid = uid()
        self.assertEqual(self.invite(self.cid)["state"], "ringing")

    def invite(self, cid):
        return self.emit(
            self.sa, "call.invite", dict(call_id=cid, target_device=self.b.did)
        )

    def act(self, s, verb, v=1):
        return self.emit(
            s, "call.action", dict(call_id=self.cid, action=verb, version=v)
        )

    def test_states(self):
        self.assertFalse(self.act(self.sa, "accept")["ok"])
        self.assertEqual(self.invite(uid())["state"], "busy")
        self.assertEqual(self.act(self.sb, "accept")["state"], "accepted")
        self.assertFalse(self.act(self.sa, "end")["ok"])
        with patch.dict(
            "os.environ", HC_TURN_HOST="test.invalid", HC_TURN_SECRET="temporary-test"
        ):
            ice = self.call(self.b, "/v1/calls/ice", dict(call_id=self.cid))
            self.assertTrue(ice.json["ice_servers"][1]["credential"])
        self.assertEqual(self.act(self.sa, "end", 2)["state"], "ended")

    def test_decline(self):
        self.assertEqual(self.act(self.sb, "decline")["state"], "declined")

    def test_missed(self):
        with patch("holychat.calls.now", return_value=now() + 31):
            self.assertEqual(
                self.call(self.a, "/v1/calls/" + self.cid, method="GET").json["state"],
                "missed",
            )
