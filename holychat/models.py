"""Phase 3. Times are UTC epoch seconds, including on PostgreSQL."""

from sqlalchemy import BigInteger as T
from sqlalchemy import Boolean, ForeignKey, Index, UniqueConstraint, text
from sqlalchemy import CheckConstraint as Check
from sqlalchemy import Column as C
from sqlalchemy import Integer as I
from sqlalchemy import LargeBinary as B
from sqlalchemy import String as S
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def uid():
    return C(S(32), primary_key=True)


def ref(table, **kw):
    return C(S(32), ForeignKey(table + ".id", ondelete="CASCADE"), nullable=False, **kw)


class Account(Base):
    __tablename__ = "accounts"
    id = uid()
    phone_tag = C(B, unique=True, nullable=False)
    phone_box = C(B, nullable=False)
    phone_key_version = C(I, nullable=False, default=1)
    state = C(S(12), nullable=False, default="active")
    roster_version = C(I, nullable=False, default=1)
    created_at = C(T, nullable=False)
    __table_args__ = (
        Check("state IN ('active','deleting','locked')"),
        Check("length(phone_tag)=32 AND roster_version>0"),
    )


class Profile(Base):
    __tablename__ = "profiles"
    account_id = ref("accounts", primary_key=True)
    display_name = C(S(60), nullable=False, default="HolyChat user")
    avatar = C(S(16), nullable=False, default="initial", server_default="initial")
    about = C(S(160), nullable=False, default="")
    discoverable = C(Boolean, nullable=False, default=False)
    allow_presence = C(Boolean, nullable=False, default=False)
    allow_typing = C(Boolean, nullable=False, default=False)
    allow_read = C(Boolean, nullable=False, default=False)
    __table_args__ = (
        Check("length(display_name) BETWEEN 1 AND 60 AND length(about)<=160"),
    )


class Device(Base):
    __tablename__ = "devices"
    id = uid()
    account_id = ref("accounts", index=True)
    slot = C(I, nullable=False, default=1)
    proof_jkt = C(S(43), unique=True, nullable=False)
    status = C(S(10), nullable=False, default="active")
    registered_at = C(T, nullable=False)
    revoked_at = C(T)
    __table_args__ = (
        UniqueConstraint("account_id", "slot"),
        Check("status IN ('active','revoked')"),
        Check("(status='revoked')=(revoked_at IS NOT NULL)"),
        Index(
            "one_active_device",
            "account_id",
            unique=True,
            sqlite_where=text("status='active'"),
            postgresql_where=text("status='active'"),
        ),
    )


class Session(Base):
    __tablename__ = "sessions"
    id = uid()
    device_id = ref("devices", index=True)
    created_at = C(T, nullable=False)
    expires_at = C(T, nullable=False, index=True)
    revoked_at = C(T)
    __table_args__ = (Check("expires_at>created_at"),)


class Challenge(Base):
    __tablename__ = "otp_challenges"
    id = uid()
    phone_tag = C(B, nullable=False, index=True)
    proof_jkt = C(S(43), nullable=False)
    purpose = C(S(20), nullable=False)
    session_id = C(S(32), ForeignKey("sessions.id", ondelete="CASCADE"))
    code_mac = C(B, nullable=False)
    tries = C(I, nullable=False, default=0)
    expires_at = C(T, nullable=False, index=True)
    consumed_at = C(T)
    __table_args__ = (
        Check("tries BETWEEN 0 AND 5"),
        Check("purpose IN ('login','revoke_device','delete_account')"),
        Check("(purpose='login')=(session_id IS NULL)"),
    )


class Refresh(Base):
    __tablename__ = "refresh_tokens"
    digest = C(B, primary_key=True)
    session_id = ref("sessions")
    generation = C(I, nullable=False)
    expires_at = C(T, nullable=False)
    used_at = C(T)
    __table_args__ = (
        UniqueConstraint("session_id", "generation"),
        Check("generation>=0"),
        Index(
            "one_live_refresh",
            "session_id",
            unique=True,
            sqlite_where=text("used_at IS NULL"),
            postgresql_where=text("used_at IS NULL"),
        ),
    )


class Grant(Base):
    __tablename__ = "one_time_grants"
    access_exp = C(T)
    digest = C(B, primary_key=True)
    session_id = ref("sessions", index=True)
    purpose = C(S(20), nullable=False)
    expires_at = C(T, nullable=False, index=True)


class Replay(Base):
    __tablename__ = "proof_replays"
    digest = C(B, primary_key=True)
    expires_at = C(T, nullable=False, index=True)


class Budget(Base):
    __tablename__ = "rate_limits"
    bucket = C(B, primary_key=True)
    count = C(I, nullable=False)
    expires_at = C(T, nullable=False, index=True)


class Deletion(Base):
    __tablename__ = "deletion_jobs"
    id = uid()
    account_id = C(S(32), ForeignKey("accounts.id", ondelete="SET NULL"), unique=True)
    requested_at = C(T, nullable=False)
    due_at = C(T, nullable=False)
    completed_at = C(T)
    __table_args__ = (Check("due_at>=requested_at"),)


class Contact(Base):
    __tablename__ = "contacts"
    owner_id = ref("accounts", primary_key=True)
    peer_id = ref("accounts", primary_key=True)
    created_at = C(T, nullable=False)
    saved = C(Boolean, nullable=False, default=False)
    conversation = C(Boolean, nullable=False, default=False)
    __table_args__ = (Check("owner_id<>peer_id"), Index("contact_peer", "peer_id"))


class Block(Base):
    __tablename__ = "blocks"
    owner_id = ref("accounts", primary_key=True)
    peer_id = ref("accounts", primary_key=True)
    created_at = C(T, nullable=False)
    __table_args__ = (Check("owner_id<>peer_id"), Index("block_peer", "peer_id"))


class Report(Base):
    __tablename__ = "reports"
    id = uid()
    reporter_id = C(S(32), ForeignKey("accounts.id", ondelete="SET NULL"))
    peer_id = C(S(32), ForeignKey("accounts.id", ondelete="SET NULL"))
    reason = C(S(20), nullable=False)
    created_at = C(T, nullable=False)
    expires_at = C(T, nullable=False, index=True)
    __table_args__ = (Check("reason IN ('spam','abuse','impersonation','other')"),)


class Consent(Base):
    __tablename__ = "consents"
    account_id = ref("accounts", primary_key=True)
    scope = C(S(20), primary_key=True)
    notice_version = C(S(20), nullable=False)
    granted_at = C(T, nullable=False)
    withdrawn_at = C(T)


class Envelope(Base):
    __tablename__ = "envelopes"
    seq = C(T().with_variant(I, "sqlite"), primary_key=True, autoincrement=True)
    sender_device = ref("devices")
    target_device = ref("devices")
    client_id = C(S(32), nullable=False)
    kind = C(S(12), nullable=False)
    ref_seq = C(T)
    body = C(B)
    body_hash = C(B, nullable=False)
    created_at = C(T, nullable=False)
    expires_at = C(T, nullable=False, index=True)
    ttl_s = C(I, nullable=False)
    acked_at = C(T)
    removed_at = C(T)
    __table_args__ = (
        UniqueConstraint("sender_device", "client_id", "target_device"),
        Check("sender_device<>target_device"),
        Check(
            "ttl_s BETWEEN 1 AND 604800 AND expires_at>created_at AND expires_at<=created_at+ttl_s"
        ),
        Check("kind IN ('sample','reply','forward','delete','delivered','read')"),
        Check(
            "((kind IN ('sample','forward')) AND ref_seq IS NULL) OR ((kind NOT IN ('sample','forward')) AND ref_seq IS NOT NULL)"
        ),
        Check(
            "((acked_at IS NULL AND removed_at IS NULL) AND body IS NOT NULL AND length(body)=32) OR ((acked_at IS NOT NULL OR removed_at IS NOT NULL) AND body IS NULL)"
        ),
        Index(
            "inbox_pending",
            "target_device",
            "seq",
            sqlite_where=text("body IS NOT NULL"),
            postgresql_where=text("body IS NOT NULL"),
        ),
        Index(
            "receipt_once",
            "sender_device",
            "kind",
            "ref_seq",
            unique=True,
            sqlite_where=text("kind IN ('delivered','read','delete')"),
            postgresql_where=text("kind IN ('delivered','read','delete')"),
        ),
        {"sqlite_autoincrement": True},
    )


class Identity(Base):
    __tablename__ = "device_identities"
    device = ref("devices", primary_key=True)
    identity = C(S(44), nullable=False)
    registration = C(I, nullable=False)
    signed = C(S(44), nullable=False)
    signature = C(S(88), nullable=False)
    signed_id = C(I, nullable=False)
    expires_at = C(T, nullable=False)


class Prekey(Base):
    __tablename__ = "prekeys"
    device = ref("devices", primary_key=True)
    number = C(I, primary_key=True)
    public = C(S(44), nullable=False)
    claimed = C(T)
    expires_at = C(T, nullable=False)


class Letter(Base):
    __tablename__ = "sealed_mail"
    seq = C(T().with_variant(I, "sqlite"), primary_key=True, autoincrement=True)
    sender = ref("devices")
    target = ref("devices", index=True)
    cid = C(S(32), nullable=False)
    flavor = C(I, nullable=False)
    body = C(B)
    digest = C(B, nullable=False)
    expires_at = C(T, index=True, nullable=False)
    __table_args__ = (
        UniqueConstraint("sender", "target", "cid"),
        Check("flavor in (1,3)"),
        {"sqlite_autoincrement": True},
    )


class Blob(Base):
    __tablename__ = "encrypted_blobs"
    id = uid()
    owner = ref("devices", index=True)
    target = ref("devices", index=True)
    expires_at = C(T, index=True, nullable=False)
    data = C(B, nullable=False)
    __table_args__ = (Check("length(data) between 41 and 8388648"),)


class Call(Base):
    __tablename__ = "calls"
    id = uid()
    caller = ref("accounts", index=True)
    callee = ref("accounts", index=True)
    state = C(S(10), nullable=False)
    version = C(I, nullable=False)
    created_at = C(T, nullable=False)
    deadline = C(T, nullable=False)
    expires_at = C(T, index=True, nullable=False)
    __table_args__ = (
        Check("state in ('ringing','accepted','declined','busy','missed','ended')"),
        Check("caller<>callee"),
    )


class Push(Base):
    __tablename__ = "push_tokens"
    device = ref("devices", primary_key=True)
    wrapped = C(B, nullable=False)
    cursor = C(T, nullable=False, default=0)
