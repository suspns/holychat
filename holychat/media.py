from flask import Blueprint, Response, request
from sqlalchemy import func, select

from .models import Account, Blob, Device
from .people import actor, available, blocked, identifier
from .sealed import recipient
from .security import authorized, check, limit
from .store import now, tx, uid

media = Blueprint("media", __name__)
MAX = 8 * 1024 * 1024 + 40


@media.post("/v1/blobs/<target>/<int:ttl>")
def upload(target, ttl):
    c = actor()
    check(request.mimetype == "application/octet-stream", 415, "binary_required")
    check(1 <= ttl <= 604800)
    check(request.content_length and 41 <= request.content_length <= MAX, 413, "size")
    limit("blob", c["sub"], 20, 3600)
    data = request.get_data(cache=False)
    check(41 <= len(data) <= MAX, 413, "size")
    with tx() as db:
        a, d, _ = authorized(db, c)
        other = recipient(db, a, target)
        total = (
            db.scalar(
                select(func.sum(func.length(Blob.data))).where(
                    Blob.owner == d.id, Blob.expires_at > now()
                )
            )
            or 0
        )
        check(total + len(data) <= 64 * 1024 * 1024, 429, "quota")
        item = Blob(
            id=uid(), owner=d.id, target=other.id, data=data, expires_at=now() + ttl
        )
        db.add(item)
    return dict(id=item.id, expires=item.expires_at), 201


@media.route("/v1/blobs/<item>", methods=["GET", "DELETE"])
def download(item):
    c = actor()
    with tx() as db:
        a, d, _ = authorized(db, c)
        r = db.scalar(
            select(Blob).where(
                Blob.id == identifier(item),
                Blob.expires_at > now(),
                (Blob.owner == d.id) | (Blob.target == d.id),
            )
        )
        available(r)
        if request.method == "DELETE":
            available(r.owner == d.id)
            db.delete(r)
            return "", 204
        peer = db.get(Device, r.owner if r.owner != d.id else r.target)
        available(
            peer
            and peer.status == "active"
            and db.get(Account, peer.account_id).state == "active"
            and not blocked(db, a.id, peer.account_id)
        )
        return Response(
            r.data,
            mimetype="application/octet-stream",
            headers={"Content-Disposition": "attachment"},
        )
