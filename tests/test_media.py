from unittest.mock import patch

from holychat.store import now
from tests.test_relay import BLOCK, PeerEnvironment


class MediaTests(PeerEnvironment):
    def setUp(self):
        super().setUp()
        self.mutual()

    def upload(self, data=b"x" * 101):
        path = "/v1/blobs/" + self.b.did + "/60"
        return self.app.test_client().post(
            path,
            headers=self.a.key.headers("POST", path, self.a.token),
            data=data,
            content_type="application/octet-stream",
        )

    def test_acl(self):
        c = self.enroll("55")
        url = "/v1/blobs/" + self.upload().json["id"]
        self.assertEqual(self.call(c, url, method="GET").status_code, 404)
        self.assertEqual(self.call(self.b, url, method="GET").data, b"x" * 101)
        self.assertEqual(self.call(self.b, url, method="DELETE").status_code, 404)
        self.call(self.b, BLOCK + "/" + self.a.aid, method="PUT")
        self.assertEqual(self.call(self.b, url, method="GET").status_code, 404)

    def test_limits(self):
        self.assertEqual(self.upload(b"x").status_code, 413)
        self.assertEqual(self.upload(bytes(8388649)).status_code, 413)
        url = "/v1/blobs/" + self.upload().json["id"]
        with patch("holychat.media.now", return_value=now() + 61):
            self.assertEqual(self.call(self.b, url, method="GET").status_code, 404)
