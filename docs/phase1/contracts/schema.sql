-- Phase 1 SQLite reference. UTC epoch seconds. Use BIGINT times on PostgreSQL.
-- Opaque IDs are random in production. No server-side chat history table.
PRAGMA foreign_keys=ON;

CREATE TABLE accounts (
 id TEXT PRIMARY KEY NOT NULL,
 phone_tag BLOB NOT NULL UNIQUE CHECK(length(phone_tag)=32),
 phone_box BLOB NOT NULL, phone_key_version INTEGER NOT NULL,
 state TEXT NOT NULL DEFAULT 'active' CHECK(state IN ('active','deleting','locked')),
 roster_version INTEGER NOT NULL DEFAULT 1 CHECK(roster_version>0),
 created_at INTEGER NOT NULL
);
CREATE TABLE profiles (
 account_id TEXT PRIMARY KEY NOT NULL REFERENCES accounts ON DELETE CASCADE,
 display_name TEXT NOT NULL CHECK(length(display_name) BETWEEN 1 AND 60),
 about TEXT NOT NULL DEFAULT '' CHECK(length(about)<=160),
 discoverable INTEGER NOT NULL DEFAULT 0 CHECK(discoverable IN (0,1)),
 allow_presence INTEGER NOT NULL DEFAULT 0 CHECK(allow_presence IN (0,1)),
 allow_typing INTEGER NOT NULL DEFAULT 0 CHECK(allow_typing IN (0,1)),
 allow_read INTEGER NOT NULL DEFAULT 0 CHECK(allow_read IN (0,1))
);
CREATE TABLE devices (
 id TEXT PRIMARY KEY NOT NULL, account_id TEXT NOT NULL REFERENCES accounts ON DELETE CASCADE,
 slot INTEGER NOT NULL CHECK(slot>0), proof_jkt TEXT UNIQUE NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('pending','active','revoked')),
 registered_at INTEGER NOT NULL, revoked_at INTEGER, approval_box BLOB, device_label_box BLOB,
 UNIQUE(account_id,slot), CHECK((status='revoked')=(revoked_at IS NOT NULL))
);
CREATE TABLE otp_challenges (
 id TEXT PRIMARY KEY NOT NULL, phone_tag BLOB NOT NULL, proof_jkt TEXT NOT NULL,
 purpose TEXT NOT NULL CHECK(purpose IN ('login','delete_account','revoke_device','approve_device')),
 code_mac BLOB NOT NULL, tries INTEGER NOT NULL DEFAULT 0 CHECK(tries BETWEEN 0 AND 5),
 expires_at INTEGER NOT NULL, consumed_at INTEGER
);
CREATE INDEX otp_expiry ON otp_challenges(expires_at);
CREATE TABLE sessions (
 id TEXT PRIMARY KEY NOT NULL, device_id TEXT NOT NULL REFERENCES devices ON DELETE CASCADE,
 created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, revoked_at INTEGER,
 CHECK(expires_at>created_at)
);
CREATE INDEX sessions_by_device ON sessions(device_id);
CREATE TABLE refresh_tokens (
 digest BLOB PRIMARY KEY NOT NULL, session_id TEXT NOT NULL REFERENCES sessions ON DELETE CASCADE,
 generation INTEGER NOT NULL CHECK(generation>=0), expires_at INTEGER NOT NULL,
 used_at INTEGER, UNIQUE(session_id,generation)
);
CREATE UNIQUE INDEX one_live_refresh ON refresh_tokens(session_id) WHERE used_at IS NULL;
CREATE TABLE push_tokens (
 device_id TEXT PRIMARY KEY NOT NULL REFERENCES devices ON DELETE CASCADE,
 token_box BLOB NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE device_identities (
 device_id TEXT PRIMARY KEY NOT NULL REFERENCES devices ON DELETE CASCADE,
 registration_id INTEGER NOT NULL, identity_public BLOB NOT NULL, suite TEXT NOT NULL,
 published_at INTEGER NOT NULL
);
CREATE TABLE prekeys (
 device_id TEXT NOT NULL REFERENCES device_identities ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN ('signed','one_time','pq_one_time','pq_last_resort')),
 key_id INTEGER NOT NULL, public_key BLOB NOT NULL, signature BLOB,
 expires_at INTEGER NOT NULL, claimed_at INTEGER,
 PRIMARY KEY(device_id,kind,key_id),
 CHECK(kind='one_time' OR signature IS NOT NULL),
 CHECK(claimed_at IS NULL OR kind IN ('one_time','pq_one_time'))
);
CREATE INDEX key_pool ON prekeys(device_id,kind,expires_at) WHERE claimed_at IS NULL;
CREATE TABLE blocks (
 owner_id TEXT NOT NULL REFERENCES accounts ON DELETE CASCADE,
 peer_id TEXT NOT NULL REFERENCES accounts ON DELETE CASCADE,
 created_at INTEGER NOT NULL, PRIMARY KEY(owner_id,peer_id), CHECK(owner_id<>peer_id)
);
CREATE INDEX block_peer ON blocks(peer_id);
CREATE TABLE reports (
 id TEXT PRIMARY KEY NOT NULL, reporter_id TEXT REFERENCES accounts ON DELETE SET NULL,
 peer_id TEXT REFERENCES accounts ON DELETE SET NULL,
 reason TEXT NOT NULL CHECK(reason IN ('spam','abuse','impersonation','other')),
 created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL
);
-- Persist idempotency after ciphertext is cleared. One row per target device.
CREATE TABLE envelopes (
 seq INTEGER PRIMARY KEY AUTOINCREMENT, sender_device TEXT NOT NULL REFERENCES devices ON DELETE CASCADE,
 client_id TEXT NOT NULL, target_device TEXT NOT NULL REFERENCES devices ON DELETE CASCADE,
 body_hash BLOB NOT NULL CHECK(length(body_hash)=32), body BLOB,
 created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, acked_at INTEGER,
 UNIQUE(sender_device,client_id,target_device), CHECK(sender_device<>target_device),
 CHECK(expires_at>created_at AND expires_at<=created_at+604800),
 CHECK((acked_at IS NULL AND body IS NOT NULL AND length(body) BETWEEN 1 AND 65536)
       OR (acked_at IS NOT NULL AND body IS NULL))
);
CREATE INDEX mailbox ON envelopes(target_device,seq) WHERE acked_at IS NULL;
CREATE INDEX queue_expiry ON envelopes(expires_at);
CREATE INDEX queue_sender ON envelopes(sender_device,client_id);
CREATE TABLE blobs (
 id TEXT PRIMARY KEY NOT NULL, owner_device TEXT NOT NULL REFERENCES devices ON DELETE CASCADE,
 object_key TEXT UNIQUE NOT NULL, size_bytes INTEGER NOT NULL CHECK(size_bytes BETWEEN 1 AND 26214400),
 digest BLOB NOT NULL CHECK(length(digest)=32), created_at INTEGER NOT NULL,
 expires_at INTEGER NOT NULL, ready_at INTEGER,
 CHECK(expires_at>created_at AND expires_at<=created_at+604800)
);
CREATE TABLE blob_grants (
 blob_id TEXT NOT NULL REFERENCES blobs ON DELETE CASCADE,
 device_id TEXT NOT NULL REFERENCES devices ON DELETE CASCADE,
 PRIMARY KEY(blob_id,device_id)
);
CREATE TABLE calls (
 id TEXT PRIMARY KEY NOT NULL, caller_device TEXT NOT NULL REFERENCES devices ON DELETE CASCADE,
 callee_device TEXT NOT NULL REFERENCES devices ON DELETE CASCADE,
 state TEXT NOT NULL CHECK(state IN ('ringing','accepted','declined','busy','missed','ended')),
 version INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL, accepted_at INTEGER,
 finished_at INTEGER, expires_at INTEGER NOT NULL,
 CHECK(caller_device<>callee_device),
 CHECK((state IN ('ringing','accepted'))=(finished_at IS NULL))
);
CREATE UNIQUE INDEX one_outgoing ON calls(caller_device) WHERE finished_at IS NULL;
CREATE UNIQUE INDEX one_incoming ON calls(callee_device) WHERE finished_at IS NULL;
CREATE INDEX call_expiry ON calls(expires_at);
-- Lock device rows in sorted order as well, to exclude opposite-role races.
CREATE TABLE consents (
 account_id TEXT NOT NULL REFERENCES accounts ON DELETE CASCADE,
 scope TEXT NOT NULL CHECK(scope IN ('ai_remote','discovery','push')),
 notice_version TEXT NOT NULL, granted_at INTEGER NOT NULL, withdrawn_at INTEGER,
 PRIMARY KEY(account_id,scope)
);
CREATE TABLE deletion_jobs (
 id TEXT PRIMARY KEY NOT NULL, account_id TEXT UNIQUE REFERENCES accounts ON DELETE SET NULL,
 requested_at INTEGER NOT NULL, due_at INTEGER NOT NULL,
 stage TEXT NOT NULL CHECK(stage IN ('queued','objects','account','completed','review')),
 completed_at INTEGER
);
-- Durable work holds references only. Insert in same transaction as source.
CREATE TABLE jobs (
 id TEXT PRIMARY KEY NOT NULL, task TEXT NOT NULL CHECK(task IN ('wake','purge_blob','expire_call')),
 ref TEXT NOT NULL, run_at INTEGER NOT NULL, lease_until INTEGER,
 attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts>=0), UNIQUE(task,ref)
);
CREATE INDEX due_jobs ON jobs(run_at,lease_until);
