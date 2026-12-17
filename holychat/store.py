import secrets
import time
from contextlib import contextmanager

from flask import current_app as app
from sqlalchemy import create_engine, delete, event, select
from sqlalchemy.orm import sessionmaker

from .models import (
    Account,
    Blob,
    Budget,
    Call,
    Challenge,
    Deletion,
    Envelope,
    Grant,
    Letter,
    Prekey,
    Replay,
    Report,
    Session,
)


def now():
    return int(time.time())


def uid():
    return secrets.token_hex(16)


def setup(application):
    engine = create_engine(
        application.config["DB"], pool_pre_ping=True, hide_parameters=True
    )
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def configure(conn, record):
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=8000")

    application.extensions["engine"] = engine
    application.extensions["sessions"] = sessionmaker(engine, expire_on_commit=False)


@contextmanager
def tx():
    with app.extensions["sessions"]() as db, db.begin():
        if db.get_bind().dialect.name == "sqlite":
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        yield db


def clean():
    t = now()
    with tx() as db:
        for model in (
            Challenge,
            Replay,
            Grant,
            Budget,
            Session,
            Report,
            Envelope,
            Letter,
            Prekey,
            Blob,
            Call,
        ):
            db.execute(delete(model).where(model.expires_at <= t))
        jobs = db.scalars(
            select(Deletion).where(Deletion.completed_at.is_(None)).with_for_update()
        ).all()
        for job in jobs:
            a = db.get(Account, job.account_id, with_for_update=True)
            if a and a.state == "deleting":
                db.execute(delete(Challenge).where(Challenge.phone_tag == a.phone_tag))
                db.delete(a)
                job.completed_at = t
        db.execute(delete(Deletion).where(Deletion.completed_at < t - 30 * 86400))
