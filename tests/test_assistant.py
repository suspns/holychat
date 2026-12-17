from unittest.mock import patch

from .test_auth import AuthEnvironment


class CloudTests(AuthEnvironment):
    def test_isolated_opt_in(self):
        token = self.login()["access_token"]
        notice = "openai-v1"
        data = {"text": "Translate a greeting", "notice_version": notice}
        path = "/v1/ai/messages"

        def opt(yes):
            return self.req(
                "/v1/me/consents/ai_remote",
                dict(granted=yes, notice_version=notice),
                token,
                "PUT",
            )

        with (
            patch.dict("os.environ", HC_OPENAI_KEY="test", HC_OPENAI_MODEL="test"),
            patch("holychat.assistant.requests.post") as mock,
        ):
            self.assertEqual(self.req(path, data, token).status_code, 403)
            self.assertEqual(opt(True).status_code, 204)
            self.assertTrue(
                self.req("/v1/me/consents/ai_remote", None, token, "GET").json[
                    "granted"
                ]
            )
            self.assertEqual(
                self.req(path, dict(data, chat_id="forbidden"), token).status_code, 400
            )
            mock.assert_not_called()
            mock.return_value.status_code = 200
            mock.return_value.json.return_value = {
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": "Hello"}],
                    }
                ]
            }
            self.assertEqual(self.req(path, data, token).json, {"reply": "Hello"})
            self.assertEqual(
                mock.call_args.kwargs["json"],
                dict(
                    model="test", input=data["text"], store=False, max_output_tokens=450
                ),
            )
            opt(False)
            self.assertFalse(
                self.req("/v1/me/consents/ai_remote", None, token, "GET").json[
                    "granted"
                ]
            )
            self.assertEqual(self.req(path, data, token).status_code, 403)
            self.assertEqual(mock.call_count, 1)
