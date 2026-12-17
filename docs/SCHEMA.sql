-- Reference SQLite schema. Migrate with Alembic.
CREATE TABLE accounts (
	id VARCHAR(32) NOT NULL, 
	phone_tag BLOB NOT NULL, 
	phone_box BLOB NOT NULL, 
	phone_key_version INTEGER NOT NULL, 
	state VARCHAR(12) NOT NULL, 
	roster_version INTEGER NOT NULL, 
	created_at BIGINT NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (state IN ('active','deleting','locked')), 
	CHECK (length(phone_tag)=32 AND roster_version>0), 
	UNIQUE (phone_tag)
);
CREATE TABLE alembic_version (
	version_num VARCHAR(32) NOT NULL, 
	CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);
CREATE TABLE blocks (
	owner_id VARCHAR(32) NOT NULL, 
	peer_id VARCHAR(32) NOT NULL, 
	created_at BIGINT NOT NULL, 
	PRIMARY KEY (owner_id, peer_id), 
	CHECK (owner_id<>peer_id), 
	FOREIGN KEY(owner_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(peer_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE calls (
	id VARCHAR(32) NOT NULL, 
	caller VARCHAR(32) NOT NULL, 
	callee VARCHAR(32) NOT NULL, 
	state VARCHAR(10) NOT NULL, 
	version INTEGER NOT NULL, 
	created_at BIGINT NOT NULL, 
	deadline BIGINT NOT NULL, 
	expires_at BIGINT NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (state in ('ringing','accepted','declined','busy','missed','ended')), 
	CHECK (caller<>callee), 
	FOREIGN KEY(callee) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(caller) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE consents (
	account_id VARCHAR(32) NOT NULL, 
	scope VARCHAR(20) NOT NULL, 
	notice_version VARCHAR(20) NOT NULL, 
	granted_at BIGINT NOT NULL, 
	withdrawn_at BIGINT, 
	PRIMARY KEY (account_id, scope), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE contacts (
	owner_id VARCHAR(32) NOT NULL, 
	peer_id VARCHAR(32) NOT NULL, 
	created_at BIGINT NOT NULL, 
	saved BOOLEAN NOT NULL, 
	conversation BOOLEAN NOT NULL, 
	PRIMARY KEY (owner_id, peer_id), 
	CHECK (owner_id<>peer_id), 
	FOREIGN KEY(owner_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(peer_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE deletion_jobs (
	id VARCHAR(32) NOT NULL, 
	account_id VARCHAR(32), 
	requested_at BIGINT NOT NULL, 
	due_at BIGINT NOT NULL, 
	completed_at BIGINT, 
	PRIMARY KEY (id), 
	CHECK (due_at>=requested_at), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE SET NULL, 
	UNIQUE (account_id)
);
CREATE TABLE device_identities (
	device VARCHAR(32) NOT NULL, 
	identity VARCHAR(44) NOT NULL, 
	registration INTEGER NOT NULL, 
	signed VARCHAR(44) NOT NULL, 
	signature VARCHAR(88) NOT NULL, 
	signed_id INTEGER NOT NULL, 
	expires_at BIGINT NOT NULL, 
	PRIMARY KEY (device), 
	FOREIGN KEY(device) REFERENCES devices (id) ON DELETE CASCADE
);
CREATE TABLE devices (
	id VARCHAR(32) NOT NULL, 
	account_id VARCHAR(32) NOT NULL, 
	slot INTEGER NOT NULL, 
	proof_jkt VARCHAR(43) NOT NULL, 
	status VARCHAR(10) NOT NULL, 
	registered_at BIGINT NOT NULL, 
	revoked_at BIGINT, 
	PRIMARY KEY (id), 
	CHECK ((status='revoked')=(revoked_at IS NOT NULL)), 
	CHECK (status IN ('active','revoked')), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	UNIQUE (account_id, slot), 
	UNIQUE (proof_jkt)
);
CREATE TABLE encrypted_blobs (
	id VARCHAR(32) NOT NULL, 
	owner VARCHAR(32) NOT NULL, 
	target VARCHAR(32) NOT NULL, 
	expires_at BIGINT NOT NULL, 
	data BLOB NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (length(data) between 41 and 8388648), 
	FOREIGN KEY(owner) REFERENCES devices (id) ON DELETE CASCADE, 
	FOREIGN KEY(target) REFERENCES devices (id) ON DELETE CASCADE
);
CREATE TABLE envelopes (
	seq INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	sender_device VARCHAR(32) NOT NULL, 
	target_device VARCHAR(32) NOT NULL, 
	client_id VARCHAR(32) NOT NULL, 
	kind VARCHAR(12) NOT NULL, 
	ref_seq BIGINT, 
	body BLOB, 
	body_hash BLOB NOT NULL, 
	created_at BIGINT NOT NULL, 
	expires_at BIGINT NOT NULL, 
	ttl_s INTEGER NOT NULL, 
	acked_at BIGINT, 
	removed_at BIGINT, 
	CHECK (((kind IN ('sample','forward')) AND ref_seq IS NULL) OR ((kind NOT IN ('sample','forward')) AND ref_seq IS NOT NULL)), 
	CHECK (kind IN ('sample','reply','forward','delete','delivered','read')), 
	CHECK (((acked_at IS NULL AND removed_at IS NULL) AND body IS NOT NULL AND length(body)=32) OR ((acked_at IS NOT NULL OR removed_at IS NOT NULL) AND body IS NULL)), 
	CHECK (sender_device<>target_device), 
	CHECK (ttl_s BETWEEN 1 AND 604800 AND expires_at>created_at AND expires_at<=created_at+ttl_s), 
	FOREIGN KEY(sender_device) REFERENCES devices (id) ON DELETE CASCADE, 
	FOREIGN KEY(target_device) REFERENCES devices (id) ON DELETE CASCADE, 
	UNIQUE (sender_device, client_id, target_device)
);
CREATE TABLE one_time_grants (
	access_exp BIGINT, 
	digest BLOB NOT NULL, 
	session_id VARCHAR(32) NOT NULL, 
	purpose VARCHAR(20) NOT NULL, 
	expires_at BIGINT NOT NULL, 
	PRIMARY KEY (digest), 
	FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE
);
CREATE TABLE otp_challenges (
	id VARCHAR(32) NOT NULL, 
	phone_tag BLOB NOT NULL, 
	proof_jkt VARCHAR(43) NOT NULL, 
	purpose VARCHAR(20) NOT NULL, 
	session_id VARCHAR(32), 
	code_mac BLOB NOT NULL, 
	tries INTEGER NOT NULL, 
	expires_at BIGINT NOT NULL, 
	consumed_at BIGINT, 
	PRIMARY KEY (id), 
	CHECK ((purpose='login')=(session_id IS NULL)), 
	CHECK (purpose IN ('login','revoke_device','delete_account')), 
	CHECK (tries BETWEEN 0 AND 5), 
	FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE
);
CREATE TABLE prekeys (
	device VARCHAR(32) NOT NULL, 
	number INTEGER NOT NULL, 
	public VARCHAR(44) NOT NULL, 
	claimed BIGINT, 
	expires_at BIGINT NOT NULL, 
	PRIMARY KEY (device, number), 
	FOREIGN KEY(device) REFERENCES devices (id) ON DELETE CASCADE
);
CREATE TABLE profiles (
	account_id VARCHAR(32) NOT NULL, 
	display_name VARCHAR(60) NOT NULL, 
	about VARCHAR(160) NOT NULL, 
	discoverable BOOLEAN NOT NULL, 
	allow_presence BOOLEAN NOT NULL, 
	allow_typing BOOLEAN NOT NULL, 
	allow_read BOOLEAN NOT NULL, avatar VARCHAR(16) DEFAULT 'initial' NOT NULL, 
	PRIMARY KEY (account_id), 
	CHECK (length(display_name) BETWEEN 1 AND 60 AND length(about)<=160), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE proof_replays (
	digest BLOB NOT NULL, 
	expires_at BIGINT NOT NULL, 
	PRIMARY KEY (digest)
);
CREATE TABLE push_tokens (
	device VARCHAR(32) NOT NULL, 
	wrapped BLOB NOT NULL, 
	cursor BIGINT NOT NULL, 
	PRIMARY KEY (device), 
	FOREIGN KEY(device) REFERENCES devices (id) ON DELETE CASCADE
);
CREATE TABLE rate_limits (
	bucket BLOB NOT NULL, 
	count INTEGER NOT NULL, 
	expires_at BIGINT NOT NULL, 
	PRIMARY KEY (bucket)
);
CREATE TABLE refresh_tokens (
	digest BLOB NOT NULL, 
	session_id VARCHAR(32) NOT NULL, 
	generation INTEGER NOT NULL, 
	expires_at BIGINT NOT NULL, 
	used_at BIGINT, 
	PRIMARY KEY (digest), 
	CHECK (generation>=0), 
	FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE, 
	UNIQUE (session_id, generation)
);
CREATE TABLE reports (
	id VARCHAR(32) NOT NULL, 
	reporter_id VARCHAR(32), 
	peer_id VARCHAR(32), 
	reason VARCHAR(20) NOT NULL, 
	created_at BIGINT NOT NULL, 
	expires_at BIGINT NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (reason IN ('spam','abuse','impersonation','other')), 
	FOREIGN KEY(peer_id) REFERENCES accounts (id) ON DELETE SET NULL, 
	FOREIGN KEY(reporter_id) REFERENCES accounts (id) ON DELETE SET NULL
);
CREATE TABLE sealed_mail (
	seq INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	sender VARCHAR(32) NOT NULL, 
	target VARCHAR(32) NOT NULL, 
	cid VARCHAR(32) NOT NULL, 
	flavor INTEGER NOT NULL, 
	body BLOB, 
	digest BLOB NOT NULL, 
	expires_at BIGINT NOT NULL, 
	CHECK (flavor in (1,3)), 
	FOREIGN KEY(sender) REFERENCES devices (id) ON DELETE CASCADE, 
	FOREIGN KEY(target) REFERENCES devices (id) ON DELETE CASCADE, 
	UNIQUE (sender, target, cid)
);
CREATE TABLE sessions (
	id VARCHAR(32) NOT NULL, 
	device_id VARCHAR(32) NOT NULL, 
	created_at BIGINT NOT NULL, 
	expires_at BIGINT NOT NULL, 
	revoked_at BIGINT, 
	PRIMARY KEY (id), 
	CHECK (expires_at>created_at), 
	FOREIGN KEY(device_id) REFERENCES devices (id) ON DELETE CASCADE
);
CREATE INDEX block_peer ON blocks (peer_id);
CREATE INDEX contact_peer ON contacts (peer_id);
CREATE INDEX inbox_pending ON envelopes (target_device, seq) WHERE body IS NOT NULL;
CREATE INDEX ix_calls_callee ON calls (callee);
CREATE INDEX ix_calls_caller ON calls (caller);
CREATE INDEX ix_calls_expires_at ON calls (expires_at);
CREATE INDEX ix_devices_account_id ON devices (account_id);
CREATE INDEX ix_encrypted_blobs_expires_at ON encrypted_blobs (expires_at);
CREATE INDEX ix_encrypted_blobs_owner ON encrypted_blobs (owner);
CREATE INDEX ix_encrypted_blobs_target ON encrypted_blobs (target);
CREATE INDEX ix_envelopes_expires_at ON envelopes (expires_at);
CREATE INDEX ix_one_time_grants_expires_at ON one_time_grants (expires_at);
CREATE INDEX ix_one_time_grants_session_id ON one_time_grants (session_id);
CREATE INDEX ix_otp_challenges_expires_at ON otp_challenges (expires_at);
CREATE INDEX ix_otp_challenges_phone_tag ON otp_challenges (phone_tag);
CREATE INDEX ix_proof_replays_expires_at ON proof_replays (expires_at);
CREATE INDEX ix_rate_limits_expires_at ON rate_limits (expires_at);
CREATE INDEX ix_reports_expires_at ON reports (expires_at);
CREATE INDEX ix_sealed_mail_expires_at ON sealed_mail (expires_at);
CREATE INDEX ix_sealed_mail_target ON sealed_mail (target);
CREATE INDEX ix_sessions_device_id ON sessions (device_id);
CREATE INDEX ix_sessions_expires_at ON sessions (expires_at);
CREATE UNIQUE INDEX one_active_device ON devices (account_id) WHERE status='active';
CREATE UNIQUE INDEX one_live_refresh ON refresh_tokens (session_id) WHERE used_at IS NULL;
CREATE UNIQUE INDEX receipt_once ON envelopes (sender_device, kind, ref_seq) WHERE kind IN ('delivered','read','delete');
