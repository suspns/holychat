import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import func, select

from holychat import create_app
from holychat.config import init, settings
from holychat.models import Account, Challenge, Deletion, Device, Refresh, Session
from holychat.security import digest
from holychat.store import clean, now, tx
from tools.client import PHONE, DeviceClient, mailbox

OTP = "/v1/auth/otp"
VERIFY = "/v1/auth/verify"
REFRESH = "/v1/auth/refresh"
ME = "/v1/me"
TICKET = "/v1/auth/socket-ticket"
DEVICES = ME + "/devices"


def isolated_config(directory):
    return {"HC_HOME": directory, "HC_MODE": "dev"}


class AuthEnvironment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if not k.startswith("HC_")}
        env.update(isolated_config(tmp.name))
        envpatch = patch.dict(os.environ, env, clear=True)
        envpatch.start()
        self.addCleanup(envpatch.stop)
        init()
        self.ale = Config("alembic.ini")
        command.upgrade(self.ale, "head")
        self.app = create_app()
        self.app.config["SERVER_NAME"] = "127.0.0.1:5056"
        self.addCleanup(self.app.extensions["engine"].dispose)
        self.dev = DeviceClient()

    def req(
        self, path, payload=None, token=None, method="POST", device=None, extra=None
    ):
        headers = (device or self.dev).headers(method, path, token)
        headers.update(extra or {})
        return self.app.test_client().open(
            path, method=method, json=payload, headers=headers
        )

    def code(self, purpose="login", token=None, dev=None):
        dev = dev or self.dev
        r = self.req(OTP, dev.start(purpose), token, device=dev)
        self.assertEqual(r.status_code, 202, r.json)
        self.assertNotIn("code", r.json)
        return mailbox(r.json["challenge_id"])

    def login(self):
        r = self.req(VERIFY, self.code())
        self.assertEqual(r.status_code, 200, r.json)
        return r.json

    def me(self, tokens):
        return self.req(ME, token=tokens["access_token"], method="GET")

    def rotate(self, tokens, device=None):
        return self.req(
            REFRESH, dict(refresh_token=tokens["refresh_token"]), device=device
        )

    def step(self, tokens, purpose):
        t = tokens["access_token"]
        with patch("holychat.api.limit"):
            code = self.code(purpose, t)
        return {"X-Step-Up": self.req(VERIFY, code, t).json["step_up_token"]}


class AuthTests(AuthEnvironment):
    def test_login_and_encrypted_storage(self):
        t = self.login()
        self.assertEqual(self.me(t).status_code, 200)
        with self.app.app_context(), tx() as db:
            a = db.get(Account, t["account_id"])
            self.assertNotIn(PHONE.encode(), a.phone_box)
            blob = a.phone_box
            self.assertEqual(
                AESGCM(self.app.config["KEYS"]["phone"])
                .decrypt(blob[:12], blob[12:], a.id.encode())
                .decode(),
                PHONE,
            )
            self.assertIsNotNone(db.get(Refresh, digest(t["refresh_token"])))
            self.assertTrue(db.get(Device, t["device_id"]).proof_jkt)

    def test_profile(self):
        t = self.login()["access_token"]
        response = self.req(
            ME,
            {"display_name": "জয়", "avatar": "star", "privacy": {"allow_read": True}},
            t,
            "PATCH",
        )
        self.assertEqual(response.json["profile"]["display_name"], "জয়")
        self.assertEqual(response.json["profile"]["avatar"], "star")
        self.assertTrue(response.json["privacy"]["allow_read"])
        for bad in (
            {"avatar": "invalid"},
            {"about": "x" * 161},
            {"privacy": {"allow_read": 1}},
            {"admin": True},
        ):
            self.assertEqual(self.req(ME, bad, t, "PATCH").status_code, 400)
        self.assertEqual(
            len(self.req(DEVICES, token=t, method="GET").json["devices"]), 1
        )

    def test_replay_and_expiry(self):
        code = self.code()
        self.assertEqual(self.req(VERIFY, code).status_code, 200)
        self.assertEqual(self.req(VERIFY, code).status_code, 401)
        with patch("holychat.api.limit"):
            p = self.code()
        with self.app.app_context(), tx() as db:
            db.get(Challenge, p["challenge_id"]).expires_at = now() - 1
        self.assertEqual(self.req(VERIFY, p).status_code, 401)

    def test_attempts_and_cooldown(self):
        p = self.code()
        r = self.req(OTP, self.dev.start())
        self.assertEqual(r.status_code, 429)
        self.assertIn("Retry-After", r.headers)
        wrong = dict(p, code="000000" if p["code"] != "000000" else "111111")
        for _ in range(5):
            self.assertEqual(self.req(VERIFY, wrong).status_code, 401)
        self.assertEqual(self.req(VERIFY, p).status_code, 401)

    def test_dpop_validation(self):
        token = self.login()["access_token"]
        headers = self.dev.headers("GET", ME, token)
        c = self.app.test_client()
        self.assertEqual(c.get(ME, headers=headers).status_code, 200)
        self.assertEqual(c.get(ME, headers=headers).status_code, 401)
        for bad in [
            self.dev.headers("GET", DEVICES, token),
            self.dev.headers("POST", ME, token),
            self.dev.headers("GET", ME, token, -90),
            DeviceClient().headers("GET", ME, token),
            {"Authorization": "DPoP " + token},
            dict(self.dev.headers("GET", ME, "bad"), Authorization="DPoP " + token),
        ]:
            self.assertEqual(c.get(ME, headers=bad).status_code, 401)

    def test_changed_device(self):
        t = self.login()
        other = DeviceClient()
        with patch("holychat.api.limit"):
            p = self.code(dev=other)
        self.assertEqual(self.req(VERIFY, p, device=other).status_code, 403)
        self.assertEqual(self.rotate(t, other).status_code, 401)
        self.assertEqual(self.me(t).status_code, 200)

    def test_rotation_and_reuse(self):
        t = self.login()
        fresh = self.rotate(t).json
        self.assertNotEqual(t["refresh_token"], fresh["refresh_token"])
        self.assertEqual(self.me(fresh).status_code, 200)
        self.assertEqual(self.rotate(t).status_code, 401)
        self.assertEqual(self.me(fresh).status_code, 401)
        self.assertEqual(self.rotate(fresh).status_code, 401)

    def test_concurrent_rotation(self):
        t = self.login()
        with ThreadPoolExecutor(2) as pool:
            res = list(pool.map(self.rotate, [t, t]))
        self.assertEqual(sorted(r.status_code for r in res), [200, 401])
        self.assertEqual(
            self.me(next(r.json for r in res if r.status_code == 200)).status_code, 401
        )

    def test_concurrent_verification(self):
        code = self.code()
        with ThreadPoolExecutor(2) as pool:
            res = list(pool.map(lambda p: self.req(VERIFY, p), [code, code]))
        self.assertEqual(sorted(r.status_code for r in res), [200, 401])

    def test_logout(self):
        t = self.login()
        self.assertEqual(
            self.req("/v1/auth/logout", token=t["access_token"]).status_code, 204
        )
        self.assertEqual(self.me(t).status_code, 401)
        self.assertEqual(self.rotate(t).status_code, 401)

    def test_revoke(self):
        t = self.login()
        path = DEVICES + "/" + t["device_id"]
        self.assertEqual(
            self.req(path, None, t["access_token"], "DELETE").status_code, 403
        )
        grant = self.step(t, "revoke_device")
        self.assertEqual(
            self.req(path, None, t["access_token"], "DELETE", extra=grant).status_code,
            204,
        )
        self.assertEqual(self.me(t).status_code, 401)
        with self.app.app_context(), tx() as db:
            self.assertEqual(db.get(Account, t["account_id"]).state, "locked")

    def test_delete(self):
        t = self.login()
        token = t["access_token"]
        grant = self.step(t, "delete_account")
        wrong = self.req(
            DEVICES + "/" + t["device_id"], None, token, "DELETE", extra=grant
        )
        self.assertEqual(wrong.status_code, 403)
        r = self.req(
            ME, dict(deletion_confirmation="DELETE"), token, "DELETE", extra=grant
        )
        self.assertEqual(r.status_code, 202)
        self.assertEqual(self.me(t).status_code, 401)
        with self.app.app_context():
            clean()
            with tx() as db:
                for model in (Account, Device, Session, Refresh, Challenge):
                    self.assertEqual(
                        db.scalar(select(func.count()).select_from(model)), 0
                    )
                self.assertIsNotNone(db.get(Deletion, r.json["job_id"]).completed_at)

    def test_input_and_security_headers(self):
        c = self.app.test_client()
        self.assertEqual(c.get(ME).status_code, 401)
        self.assertEqual(
            c.get(ME, headers={"Origin": "https://example.invalid"}).status_code, 403
        )
        self.assertEqual(self.req(OTP, self.dev.start(phone="1234")).status_code, 400)
        self.assertEqual(c.post(OTP, json={"a": "x" * 9000}).status_code, 413)
        self.assertEqual(c.get("/healthz").headers["Cache-Control"], "no-store")
        self.assertEqual(
            self.req(OTP, self.dev.start(), extra={"DPoP": "invalid"}).status_code, 401
        )

    def test_ticket_single_use(self):
        t = self.login()
        ticket = self.req(TICKET, token=t["access_token"]).json["ticket"]
        io = self.app.extensions["socketio"]

        def connect():
            return io.test_client(self.app, auth={"ticket": ticket})

        with patch("holychat.limit"), patch.dict(self.app.config, DEV=False):
            sock = connect()
            self.assertTrue(sock.is_connected())
            self.assertFalse(connect().is_connected())
            self.assertTrue(sock.emit("auth.check", callback=True)["ok"])
            self.req("/v1/auth/logout", token=t["access_token"])
            self.assertFalse(sock.is_connected())

    def test_production_guard(self):
        with patch.dict(os.environ, HC_MODE="production"):
            with self.assertRaises(ValueError):
                settings()

    def test_migration(self):
        command.downgrade(self.ale, "base")
        command.upgrade(self.ale, "head")
        command.check(self.ale)

    def test_delivery_failure(self):
        with patch("holychat.api.dispatch", side_effect=OSError):
            r = self.req(OTP, self.dev.start())
        self.assertEqual(r.status_code, 503)
        with self.app.app_context(), tx() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(Challenge)), 0)

    def test_sms_adapter_mock(self):
        from holychat.security import Denied
        from holychat.sms import dispatch

        sms = {"SID": "AC" + "0" * 32, "KEY": "test", "SECRET": "test", "FROM": PHONE}
        with (
            self.app.app_context(),
            patch.dict(self.app.config, DEV=False, SMS=sms),
            patch("holychat.sms.requests.post") as send,
        ):
            send.return_value.status_code = 201
            dispatch("local", PHONE, "123456", "login")
            self.assertEqual(send.call_args.kwargs["data"]["To"], PHONE)
            send.return_value.status_code = 503
            with self.assertRaises(Denied):
                dispatch("local", PHONE, "123456", "login")

    def test_expired_session_and_access(self):
        import jwt

        t = self.login()
        with self.app.app_context(), tx() as db:
            key = self.app.config["KEYS"]["jwt"]
            claims = jwt.decode(
                t["access_token"], key, algorithms=["HS256"], audience="holychat-api"
            )
            claims["exp"] = now() - 10
            expired = jwt.encode(
                claims, key, algorithm="HS256", headers={"typ": "at+jwt"}
            )
        self.assertEqual(self.me(dict(access_token=expired)).status_code, 401)
        with self.app.app_context(), tx() as db:
            s = db.get(Session, claims["sid"])
            s.created_at = now() - 100
            s.expires_at = now() - 1
        self.assertEqual(self.rotate(t).status_code, 401)
        self.assertEqual(self.me(t).status_code, 401)

    def test_returning_device(self):
        old = self.login()
        with patch("holychat.api.limit"):
            fresh = self.login()
        self.assertEqual(old["device_id"], fresh["device_id"])
        self.assertEqual(self.me(old).status_code, 401)
        self.assertEqual(self.me(fresh).status_code, 200)

    def test_redis_error_fails_closed(self):
        from unittest.mock import Mock

        from redis import RedisError

        cache = Mock()
        cache.eval.side_effect = RedisError()
        with patch.dict(self.app.extensions, redis=cache):
            self.assertEqual(self.req(OTP, self.dev.start()).status_code, 503)
