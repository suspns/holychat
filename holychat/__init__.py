from flask import Flask, g, jsonify, request, session
from flask_socketio import SocketIO, disconnect
from redis import Redis, RedisError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.exceptions import HTTPException

from .api import api
from .assistant import ai
from .browser import ui
from .calls import calls
from .config import settings
from .media import media
from .people import people
from .push import push
from .realtime import Hub
from .relay import relay
from .sealed import bp as sealed
from .security import Denied, active, check, consume, limit
from .store import now, setup, tx


def create_app():
    app = Flask(__name__, static_folder=None)
    app.config.update(settings())
    setup(app)
    url = app.config["REDIS"]
    app.extensions["redis"] = (
        Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2) if url else None
    )
    app.register_blueprint(api)
    app.register_blueprint(ui)
    app.register_blueprint(push)
    origins = [app.config["ORIGIN"]] + (
        ["http://localhost"] if app.config["DEV"] else []
    )
    app.register_blueprint(ai)
    io = SocketIO(
        app,
        async_mode="gevent"
        if app.config["ORIGIN"] == "https://127.0.0.1:5056"
        else "threading",
        cors_allowed_origins=origins,
        max_http_buffer_size=112000,
        logger=False,
        engineio_logger=False,
    )

    app.register_blueprint(people)
    app.register_blueprint(relay)
    app.register_blueprint(sealed)
    app.register_blueprint(media)
    app.register_blueprint(calls)
    hub = Hub(app, io)
    app.extensions["hub"] = hub

    @app.teardown_request
    def unlock(exc):
        if g.pop("hub_guard", False):
            hub.guard.release()

    @app.before_request
    def boundary():
        if request.blueprint == "sealed":
            request.max_content_length = 112000
        if request.blueprint == "media":
            request.max_content_length = 8388648
        if app.config["DEV"]:
            check(request.remote_addr == "127.0.0.1", 403, "loopback_only")
        check(
            (not request.args or request.endpoint == "relay.inbox")
            and not request.cookies
        )
        if request.blueprint in ("people", "relay", "sealed", "media", "calls") or (
            request.endpoint == "api.me" and request.method == "PATCH"
        ):
            hub.guard.acquire()
            g.hub_guard = True
        if request.headers.get("Origin") not in (None, *origins):
            raise Denied(403, "origin_denied")
        if request.path != "/healthz":
            limit("http", request.remote_addr, 900, 60)

    @app.after_request
    def headers(response):
        if request.endpoint in (
            "api.verify",
            "api.refresh",
            "api.logout",
            "api.revoke",
        ) or (request.endpoint == "api.me" and request.method == "DELETE"):
            hub.sweep()
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": response.headers.get(
                    "Content-Security-Policy",
                    "default-src 'none'; frame-ancestors 'none'",
                ),
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
            }
        )
        if not app.config["DEV"]:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.headers.get("Origin") in origins:
            response.headers["Access-Control-Allow-Origin"] = request.headers["Origin"]
            response.headers["Vary"] = "Origin"
            response.headers["Access-Control-Allow-Headers"] = (
                "Authorization, DPoP, Content-Type, X-Step-Up"
            )
            response.headers["Access-Control-Allow-Methods"] = (
                "GET, POST, PATCH, PUT, DELETE, OPTIONS"
            )
        return response

    @app.errorhandler(Exception)
    def failures(exc):
        if isinstance(exc, Denied):
            r = jsonify(error=exc.code)
            if exc.retry:
                r.headers["Retry-After"] = str(exc.retry)
            return r, exc.status
        if isinstance(exc, HTTPException):
            return dict(error="invalid_request"), exc.code
        if isinstance(exc, IntegrityError):
            return dict(error="conflict"), 409
        if isinstance(exc, (RedisError, SQLAlchemyError)):
            return dict(error="service_unavailable"), 503
        app.logger.error("Unhandled server error class %s", type(exc).__name__)
        return dict(error="internal_error"), 500

    @io.on("connect")
    def connect(auth=None):
        try:
            if (
                app.config["DEV"]
                and not app.testing
                and request.remote_addr != "127.0.0.1"
            ):
                return False
            if type(auth) is not dict or set(auth) != {"ticket"}:
                return False
            limit("socket", request.remote_addr or "unknown", 60, 60)
            with tx() as db:
                sid, deadline = consume(db, auth["ticket"], "socket")
                a, d, s = active(db, sid)
            # Socket-local managed session. No HTTP cookie authentication.
            session["sid"] = sid
            session["deadline"] = deadline
            hub.add(request.sid, a, d, s, deadline)
        except (Denied, SQLAlchemyError, RedisError):
            return False

    @io.on("auth.check")
    def auth_check():
        try:
            if session.get("deadline", 0) <= now():
                raise Denied()
            with tx() as db:
                _, d, _ = active(db, session["sid"])
                return {"ok": True, "device_id": d.id}
        except (Denied, KeyError, SQLAlchemyError):
            disconnect()
            return {"ok": False}

    return app
