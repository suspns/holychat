"""Single-process Socket.IO registry for the local development relay."""

from dataclasses import dataclass, field
from threading import RLock

from flask import request
from redis import RedisError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .calls import action, invite
from .people import identifier, mutual
from .relay import ack, auth, fields, send, sync
from .sealed import submit
from .security import Denied, check, limit
from .store import now, tx


@dataclass
class Link:
    claims: dict
    device: str
    watches: set = field(default_factory=set)
    lease: int = 0

    @property
    def owner(self):
        return self.claims["sub"]


class Hub:
    def __init__(self, application, io):
        self.app = application
        self.io = io
        self.links = {}
        self.guard = RLock()
        io.on_event("disconnect", self.leave)
        for event, handler in (
            ("message.send", send),
            ("sealed.send", submit),
            ("call.invite", invite),
            ("call.action", action),
            ("inbox.sync", sync),
            ("inbox.ack", ack),
            ("typing.set", self.typing),
            ("presence.watch", self.watch),
            ("presence.ping", self.ping),
        ):
            io.on_event(event, self.wrap(handler))

    def add(self, socket_id, a, d, s, deadline):
        with self.guard:
            self.links[socket_id] = Link(
                dict(sid=s.id, sub=a.id, exp=deadline), d.id, lease=now() + 45
            )
            self.publish(a.id)

    def leave(self, reason=None):
        with self.guard:
            link = self.links.pop(request.sid, None)
            if link:
                self.publish(link.owner)

    def forget(self, a, b):
        for link in self.links.values():
            if link.owner in (a, b):
                link.watches.difference_update((a, b))

    def valid(self, link):
        try:
            with tx() as db:
                auth(db, link.claims)
            return True
        except (Denied, SQLAlchemyError):
            return False

    def drop(self, sid):
        old = self.links.pop(sid, None)
        if old:
            self.io.emit("session.revoked", dict(reason_code="reauthenticate"), to=sid)
            self.io.server.disconnect(sid, namespace="/")
            self.publish(old.owner)

    def sweep(self):
        with self.guard:
            for sid, link in list(self.links.items()):
                if not self.valid(link):
                    self.drop(sid)
                elif link.lease and link.lease <= now():
                    link.lease = 0
                    self.publish(link.owner)

    def run(self):
        while True:
            self.io.sleep(5)
            with self.app.app_context():
                try:
                    self.sweep()
                except (SQLAlchemyError, RedisError):
                    self.app.logger.warning("Socket sweep temporarily unavailable")

    def deliver(self, owner, packet):
        for sid, link in list(self.links.items()):
            if (
                link.owner == owner
                and self.valid(link)
                and packet["expires_at"] > now()
            ):
                self.io.emit("message.new", packet, to=sid)

    def visible(self, a, b, flag):
        with tx() as db:
            return mutual(db, a, b, flag)

    def publish(self, owner, only=None):
        if not self.app.config["DEV"]:
            return
        watchers = [
            (sid, link)
            for sid, link in self.links.items()
            if owner in link.watches and (only is None or only == sid)
        ]
        if not watchers:
            return
        deadline = max(
            (
                min(l.lease, l.claims["exp"])
                for l in self.links.values()
                if l.owner == owner and l.lease > now() and self.valid(l)
            ),
            default=0,
        )
        for sid, link in watchers:
            if self.valid(link) and self.visible(link.owner, owner, "allow_presence"):
                self.io.emit(
                    "presence.changed",
                    dict(
                        peer_id=owner,
                        online=bool(deadline),
                        expires_at=deadline or now() + 45,
                    ),
                    to=sid,
                )

    def watch(self, c, p):
        fields(p, "peer_ids")
        ids = p["peer_ids"]
        check(type(ids) is list and len(ids) <= 25)
        peers = {identifier(v) for v in ids}
        link = self.links[request.sid]
        link.watches = {
            v for v in peers if self.visible(link.owner, v, "allow_presence")
        }
        for owner in link.watches:
            self.publish(owner, request.sid)
        return {}

    def ping(self, c, p):
        fields(p, "")
        link = self.links[request.sid]
        link.lease = now() + 45
        self.publish(link.owner)
        return {}

    def typing(self, c, p):
        fields(p, "peer_id active")
        target = identifier(p["peer_id"])
        check(type(p["active"]) is bool)
        limit("typing", c["sub"], 30, 60)
        if self.visible(c["sub"], target, "allow_typing"):
            for sid, link in self.links.items():
                if link.owner == target and self.valid(link):
                    self.io.emit(
                        "typing.changed",
                        dict(
                            peer_id=c["sub"], active=p["active"], expires_at=now() + 5
                        ),
                        to=sid,
                    )
        return {}

    def wrap(self, fn):
        def event(*args):
            with self.guard:
                link = self.links.get(request.sid)
                try:
                    check(self.app.config["DEV"], 403, "phase3_dev_only")
                    check(link and self.valid(link), 401, "unauthorized")
                    limit("socket-events", link.owner, 240, 60)
                    check(len(args) == 1)
                    return dict(ok=True, **fn(link.claims, args[0]))
                except Denied as exc:
                    if exc.status == 401:
                        self.drop(request.sid)
                    result = dict(ok=False, error=exc.code)
                    if exc.retry:
                        result["retry_after"] = exc.retry
                    return result
                except IntegrityError:
                    return dict(ok=False, error="conflict")
                except (SQLAlchemyError, RedisError):
                    return dict(ok=False, error="service_unavailable")

        return event
