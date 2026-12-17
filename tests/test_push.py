from unittest.mock import patch

from holychat.push import payload
from tests.test_auth import AuthEnvironment


class PushTests(AuthEnvironment):
    def test_optin(self):
        self.assertEqual(
            payload("token"), {"message": {"token": "token", "data": {"event": "sync"}}}
        )
        token = self.login()["access_token"]
        path = "/v1/me/push"
        p = {"fcm_token": "x" * 160}
        self.assertEqual(self.req(path, p, token, "PUT").status_code, 503)
        with patch.dict(
            "os.environ",
            HC_FCM_PROJECT="test",
            GOOGLE_APPLICATION_CREDENTIALS="test",
            HC_PUSH_KEY="6" * 64,
        ):
            self.assertEqual(self.req(path, p, token, "PUT").status_code, 204)
            self.assertEqual(self.req(path, None, token, "DELETE").status_code, 204)
