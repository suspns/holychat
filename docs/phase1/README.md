# HolyChat · Phase 1

**Goal** — Design a low-cost messenger for people who want private one-to-one conversations on Android. Prove the queue and call-state contracts on one phone before adding accounts or real content.

**Files** — Start with `contracts/schema.sql`, `contracts/INDEX.md` and `contracts/catalog.json`. The runnable lab and its tests live under `lab/` and `tests/`. The archive contains the full tree below.

**How to test** — Run the twelve offline tests, then start the loopback service and run the six network checks in a second Termux session. Installation needs internet once. No SMS provider, Redis, TURN, Firebase, VPS, API key or Android build is needed for this phase.

> **Lab boundary** · The lab trusts one of three public device names and accepts only two fixed sample bodies. Anyone who can reach it can impersonate them. Never deploy it, forward its port, enter private information or treat a passing test as evidence of encryption. Nothing here handles real accounts, audio or video.

## 1 · Run first

**1. Termux — download and unpack**

Save the ZIP in Android's Download folder. If shared storage access is already enabled, skip the storage setup command. Keep the project and virtual environment in Termux home.

```bash
pkg update
pkg install python python-pip unzip curl
termux-setup-storage
cd "$HOME"
unzip "$HOME/storage/downloads/HolyChat-Phase1.zip"
cd HolyChat-P1
python --version
```

**2. Termux — requirements.txt and tests/test_lab.py**

Use Python 3.11 or newer. These are the dependency versions used for this lab. They are independent of the production lockfile.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
python -m unittest discover -v
```

Expect `Ran 12 tests` and `OK`. SQLite is created in memory from the SQL file each time. For a standalone schema check with no pip dependencies, run the following from the project root.

**contracts/schema.sql — standalone check**

```bash
python - <<'PY'
import pathlib, sqlite3
db = sqlite3.connect(':memory:')
db.executescript(pathlib.Path('contracts/schema.sql').read_text())
print(db.execute('PRAGMA integrity_check').fetchone()[0])
print('Foreign-key violations', db.execute('PRAGMA foreign_key_check').fetchall())
print('Application tables', db.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()[0])
PY
```

Expected results are `ok`, `[]` and `18`.

**3. Session A — lab/server.py**

```bash
python -m lab.server
```

**4. Session B — lab/probe.py**

```bash
cd "$HOME/HolyChat-P1"
source .venv/bin/activate
curl -fsS http://127.0.0.1:5055/healthz
curl -fsS http://127.0.0.1:5055/contracts | python -m json.tool
python -m lab.probe
```

Expect `{"mode":"contract-lab","status":"ok"}`, the catalog and six PASS lines. The probe uses two real Socket.IO clients over HTTP long polling. Stop session A with Ctrl+C to clear all state.

**5. Inspect what actually works**

Only `GET /healthz` and the lab-only `GET /contracts` are served over HTTP. The latter returns a custom JSON catalog, not an OpenAPI document. Socket handlers implement demo connect/disconnect, message.send, inbox.sync, inbox.ack, call.invite and call.action. They emit message.new, call.ring and call.state. All other catalog entries describe future work. Polling verifies Socket.IO callbacks, not WebSocket upgrades, mobile background behavior or NAT traversal.

## 2 · Project layout

**Delivered archive**

```text
HolyChat-P1/
  README.md
  requirements.txt
  contracts/
    INDEX.md
    catalog.json
    schema.sql
  lab/
    __init__.py
    fixtures.py
    server.py
    probe.py
  tests/
    __init__.py
    test_lab.py
```

**Planned application layout by responsibility** — create modules when their phase adds working behavior. Keep the lab separate from deployed entry points.

```text
holychat/
  contracts/                     v1 HTTP, socket and database contracts
  server/
    holychat/
      __init__.py                 Flask application factory
      config.py                   environment validation
      extensions.py               SQLAlchemy, Socket.IO, Redis
      models/                     account, device, queue, blob, call
      auth/                       OTP, proof, sessions, refresh, revocation
      people/                     profiles, contact lookup, blocks, reports
      relay/                      device rosters, key directory, inbox, receipts
      media/                      opaque object access and quotas
      calls/                      state, signaling relay, TURN grants
      push/                       wake notifications
      ai/                         isolated opt-in HTTP boundary
      workers/                    outbox, expiry, deletion
    migrations/                   Alembic
    tests/                        database, auth, socket, job integration
    wsgi.py
  client/
    public/                       manifest, own icons, static-only service worker
    src/
      views/                      onboarding, inbox, chat, calls, settings, AI
      styles/                     accessible tokens and motion
      net/                        HTTP, reconnect, sync
      crypto/                     capability checks and native bridge
      store/                      encrypted inbox and outbox
      rtc/                        media devices and peer connection
      ai/                         local inference and separate remote composer
    android/                      Capacitor and native bindings
    tests/
  ops/                            nginx, coturn, systemd, monitoring
  docs/                           privacy, retention, incident response
```

## 3 · Product and deployment

**Assumptions** — One active Android device per account first, local-only history, adults-only pilot subject to review, no billing, one region and no group chat. The PWA provides the shared lightweight interface. A signed Capacitor build with packaged HTML/JS and a small native bridge is the first target for real encrypted chats. A browser-only build stays in demo mode until there is a reviewed interoperable implementation and storage plan. Use a remote Linux build runner for Android SDK work when Termux is insufficient.

**Must have before a private pilot** — device-bound login, controlled number lookup and blocking, verified encrypted text with offline delivery, encrypted local storage and revocation. **Later** — attachments, voice/video and optional AI. Multi-device support requires separate trust and recovery tests. Keep the pilot free, with usage caps instead of introducing ads or message profiling.

| Screen | One job |
|---|---|
| Welcome | Explain phone use and verify the number |
| Device setup | Register this device and show recovery limits |
| Inbox | Open a thread or start a lookup |
| Conversation | Send, retry, verify receipts and start a call |
| Contact safety | Compare a QR or safety number, block or report |
| Call | Answer, decline, mute, change camera or route audio |
| Privacy and devices | Set visibility, revoke, export an encrypted backup or delete |
| HolyChat AI | Send a deliberate, separately consented remote request |

First success is a verified device sending one message to a known contact and seeing a delivered receipt after that contact reconnects. For an empty inbox show “Start a conversation”. Keep unsent text local, surface “Waiting for connection” on network loss and “Verify new key” on a trust change. Never show a green success state for an unacknowledged send.

**Visual direction** — A custom H formed by two upright strokes and a small open halo over the crossbar. Deep ink #102638, light paper #F6FAF8, dark teal #006B60 on light surfaces and mint #65E5CB on ink. Use system fonts with Bengali and Devanagari fallbacks, 48 px controls, text alongside status icons and reduced motion. Load thumbnails on demand, paginate long chats and start calls in audio mode on constrained connections.

### Trust boundaries

```mermaid
flowchart TD
  A["Android client A"] -->|HTTPS and Socket.IO| G["Nginx TLS"]
  B["Android client B"] -->|HTTPS and Socket.IO| G
  G --> S["Flask and Socket.IO"]
  S --> D["PostgreSQL"]
  S --> R["Redis leases and limits"]
  S --> O["Encrypted blob store"]
  D --> W["Worker"]
  W --> F["FCM wake only"]
  S -->|OTP only| T["SMS provider"]
  S -->|Explicit AI chat only| X["AI gateway"]
  A <-->|Direct DTLS-SRTP| B
  A <-->|Relay option| C["coturn"]
  C <-->|Relay option| B
```

Use a modular monolith on one VPS, a separate worker and private PostgreSQL/Redis listeners. Start with one gevent Socket.IO worker behind Nginx, upgrade headers enabled and proxy timeouts above the heartbeat window. Later, balance single-worker instances with sticky sessions and a Redis message queue. Termux tests use threading to avoid gevent native builds. SQLite with foreign keys is for development. Redis holds limits, presence leases, short-lived socket tickets, replay identifiers and cross-worker signals. Permanent queue records belong in SQL. A Redis restart must never erase accepted mail.

| Boundary | Visible or retained |
|---|---|
| Trusted endpoint | Plaintext during display, device secrets, session state, local chat and call history |
| Relay and database | Account linkage, keyed number tags, recoverable encrypted phone fields, public profile metadata, device public keys, routing IDs, times, sizes, encrypted envelopes, transient call states |
| Host or network | IPs, timing and volume. A compromised server can withhold deliveries or misrepresent new identities |
| SMS / push / TURN | SMS provider sees number and code. FCM sees a token and generic wake. TURN sees routing information and encrypted packets |
| Remote AI | Only explicit AI text and necessary transport metadata. The AI gateway can read this text |

“Ciphertext only” applies to private content and media. Names and about text are disclosed profile fields. Avatars are encrypted attachments distributed to approved contacts with the key in a private profile-update envelope. Unknown contacts get initials. No private content in access logs, analytics, notification previews, URLs or traces.

## 4 · Message delivery

```mermaid
sequenceDiagram
  participant A as Sender
  participant S as Relay
  participant D as SQL
  participant B as Recipient
  A->>S: Fetch roster and claim bundle if needed
  S-->>A: Public bundle and version
  A->>A: Check trust, encrypt and persist outbox
  A->>S: message.send per target
  S->>D: Commit envelope and wake job
  S-->>A: Accepted with seq
  alt Connected
    S->>B: message.new
  else Offline
    B->>S: inbox.sync on reconnect
    S-->>B: Pending page
  end
  B->>B: Save authenticated message and ratchet state
  B->>S: inbox.ack
  S->>D: Clear body, keep bounded dedup record
  B->>S: Encrypted delivered receipt
  S->>A: message.new carrying receipt
```

1. Normalize numbers to E.164. Ask for a single number over TLS using POST. The server derives a keyed HMAC-SHA-256 lookup tag, with its secret outside the database, and checks discoverability and both block directions. Never upload an address book or use plain SHA-256 as privacy protection. This still reveals the query to the server. Require opt-in, throttle by account/device/IP and use generic unmatched replies. A reviewed private set intersection service is a future option.
2. Each device holds its own identity, signed key, one-time keys, any required post-quantum keys and session records. Only publish the public bundle. Claim one available key per required pool inside one transaction using row locks and a guarded update. Reject expired, invalidly signed or incompatible bundles. Replenish before depletion. Never silently downgrade. Use the pinned library's supported handshake and ratchet suite. No handwritten X3DH, Double Ratchet or hybrid construction.
3. Use library fingerprints and QR comparison via an independent channel. First contact is unverified until compared. Pin verified identities locally. On key replacement, new device or roster mismatch, pause delivery and prompt for review. An SMS reset cannot inherit prior trust. A malicious directory remains a risk before verification.
4. Encrypt separately for each destination device, including linked sender devices when enabled. Put message ID, author, recipient, content type, reply references, timer and payload inside authenticated content. Match the decrypted context to the envelope. Store ciphertext and updated ratchet state atomically before transmitting. Retry with the same bytes and ID, exponential backoff and jitter. Recheck the roster before any fresh encryption.
5. Validate authorization, active session, block state, roster version and budget again on every send. Persist before acknowledging. The client maps the commit to **sent**. The queue ACK only clears a stored envelope. An authenticated encrypted receipt after durable local processing means **delivered**. Send **read** only after display and if allowed. Never acknowledge a receipt with another receipt. Report delivered/read when at least one intended peer device confirms. Mark sent only after the current target set is queued.
6. Sync pending rows in ascending sequence at connection and periodically while active. Start each recovery scan at zero, page using next_after within that scan and resume from zero after interruption. Never use the largest live event as a permanent watermark. Deduplicate by sender device plus authenticated message ID. Re-ACK known duplicates. Bound skipped keys and quarantine invalid ciphertext with a size/time limit. Never display rejected content. Queue ACK after durable quarantine is allowed without a delivered receipt.
7. A reply refers to the original ID. Forwarding creates a new encrypted message after explicit selection. Delete for me removes local state. Delete for everyone sends an authenticated author-only tombstone, retained locally across late delivery. Clients check author, conversation and message ID. This cannot erase screenshots, exports or previously saved copies. Disappearing messages carry an authenticated absolute expiry. Devices purge on startup, unlock and timer events. Relay TTL may be shorter. Exclude expiring content from backups.

### Local security and attachments

Use a native encrypted database such as SQLCipher with its random database key wrapped under Android Keystore. Tables hold indexed conversations, messages, outbox ciphertext, dedup IDs, identity pins, protocol state and call history. Keep key material and protocol transactions behind a narrow native bridge. Lock on inactivity. Disable OS auto-backup for sensitive state. Browser storage and non-exportable Web Crypto keys cannot protect against malicious same-origin code executing during an unlocked session.

Use a reviewed streaming API such as libsodium secretstream for files and voice notes. Generate a fresh random file key per object on the device. Validate final authentication before exposing decrypted files. Only encrypted bytes and their digest leave the upload path. Keep key, file name, media type, plaintext length and object ID inside the E2EE envelope. Disable active file rendering. Cap ciphertext at 25 MiB, enforce authorization on every download and expire within seven days or the shorter message lifetime. Ignore incomplete uploads after one hour.

Export encrypted history locally using a reviewed backup format and a high-entropy user-held recovery key. Never back up live ratchets, pending outboxes, device credentials or identity private keys. Restore history into a freshly registered device. Losing the recovery key means losing the backup. A server reset cannot recover it.

## 5 · Voice and video

```mermaid
sequenceDiagram
  participant A as Caller
  participant S as Signaling relay
  participant B as Callee
  participant T as coturn
  A->>S: call.invite with encrypted context
  S->>B: call.ring or content-free wake
  B->>B: Verify caller and invite
  B->>S: call.action accept
  S-->>A: call.state accepted
  A->>S: Encrypted offer with fingerprint
  S->>B: call.signal offer
  B->>S: Encrypted answer with fingerprint
  S->>A: call.signal answer
  A->>S: Encrypted ICE
  S->>B: Forward ICE
  B->>S: Encrypted ICE
  S->>A: Forward ICE
  alt Direct path permitted and available
    A->>B: Encrypted media
    B->>A: Encrypted media
  else Relay required
    A->>T: Encrypted media
    T->>B: Encrypted media
    B->>T: Encrypted media
    T->>A: Encrypted media
  end
  A->>S: call.action end
  S-->>B: call.state ended
```

**Call control** — Choose one trusted target device initially. In a single transaction lock both device records in sorted order, check blocks and existing calls in either role, create ringing or busy, then notify. The two partial indexes alone cannot enforce cross-role exclusion. Apply actions only for a participant and current version. Update with a compare-and-swap and increment version. A stale action triggers a state refresh. A call ID is unique and never reusable for a new attempt.

| Current state | Actor and event | Next state |
|---|---|---|
| New | Caller invites available peer | ringing |
| New | Either participant occupied | busy |
| ringing | Callee accepts or declines | accepted or declined |
| ringing | Caller cancels | ended |
| ringing | Worker reaches 30 seconds | missed |
| accepted | Either hangs up, or liveness expires | ended |
| Terminal | Late or conflicting action | Reject with conflict |

**Media authentication** — Server call state is a routing hint. Require explicit user acceptance and a verified E2EE exchange before opening media. Inside each protected signal include the call ID, sender/target devices, signal ID, kind, negotiation generation, expiry and offer/answer SDP including DTLS fingerprints or the ICE candidate. Reject context mismatch, replay, substituted fingerprints or identity changes. Offer only after acceptance. Buffer bounded ICE until remote description is set. Never put SDP in push or durable call history. Send media directly between peers or through coturn. TURN must never terminate the peer media encryption.

**Recovery** — On wake, recover an unexpired encrypted invite via the recipient inbox using a short-lived encrypted invite copy queued by the caller. Deduplicate by call ID and check authoritative state before ringing. A missed wake can still mean a missed call. Reconnect the authenticated socket, fetch current call state and retry with an ICE restart and new negotiation generation. End after a bounded 20 second grace. Keep mute, camera switch and audio route local. Use the native audio route API where WebView cannot select a speaker. Store detailed call history only on the device.

**Relay policy** — Direct paths can expose peer IP addresses. Offer relay-only mode before gathering candidates, especially for unfamiliar contacts. Issue short-lived TURN credentials only to participants, renew for long calls, limit allocation rates and bandwidth, and deny internal/loopback peer destinations. No shared TURN secret in JavaScript. Test Wi-Fi ↔ cellular changes and relay-only networks in Phase 6.

## 6 · Data model and interface rules

The executable SQLite schema is the reference. It uses UTC epoch seconds, BLOBs for binary values and foreign keys with explicit deletion actions. For PostgreSQL use Alembic, SQLAlchemy, BIGINT identity sequences, BYTEA, timezone-aware timestamps or consistently mapped BIGINT epoch seconds, and equivalent checks. Test atomic claims, rotation and concurrent call admission against PostgreSQL before deployment. Never run the SQLite script against production.

| Area | Tables and key relationships |
|---|---|
| Accounts | accounts → profiles, devices, consents. Unique keyed phone tag. Unique per-account device slot |
| Login | otp_challenges bind phone tag to proof key. devices → sessions → refresh_tokens with one current digest per session. push_tokens belong to devices |
| Key directory | devices → device_identities → prekeys indexed by device, kind and key ID. Replacing identity requires a new device record |
| Safety | blocks uses an ordered account pair. reports stores reason codes and nullable references only |
| Delivery | envelopes has one row per sender device, client ID and target device. An ACK clears body, retaining hash and ID until expiry |
| Files | blobs → blob_grants. Only the owner and active granted devices can read finalized objects. Store bytes outside the public web root |
| Calls | calls holds two device IDs, state, version and timing. No SDP or recording |
| Operations | jobs stores references and bounded leases. deletion_jobs survives account deletion without an account link |

**Contract index** — See `contracts/INDEX.md` for every method, path, field list, response and phase. `contracts/catalog.json` contains the same rows in machine-readable form. Phase numbers indicate the first intended work on a contract. Production activation also depends on the security gates below.

### Authentication and number ownership

- **public** permits health and OTP start. Return a uniform 202 even for unknown numbers. Use a cryptographically random six-digit code, three-minute lifetime, at most five attempts, 60-second resend cooldown and per-number, IP, device and daily spend limits. Store an HMAC of the challenge and code using a separate server secret. Consume once atomically. Refreshing challenges must not reset the broader abuse budget. Never print real OTPs.
- **proof** requires an RFC 9449 DPoP proof from the enrolled key, separate from chat identity. Bind the OTP request to its public key thumbprint. Verify code, phone tag and proof together. One first device may activate. Existing accounts require trusted-device approval. Keep additional registration disabled until approval and recovery are complete. Never let possession of a recycled number silently reassign an existing account.
- **session** uses a short-lived JWT access token with a pinned algorithm, issuer, audience, subject, session, device, expiry, unique ID and confirmation thumbprint. Verify DPoP method, URI, time, unique proof ID, token hash where applicable and bound key. Reject replay. Check active device and session state. Use a maintained implementation and published test vectors. A device ID alone proves nothing.
- **Rotation** — Five-minute access tokens, 30-day absolute session maximum as initial policy. Generate random opaque refresh credentials. Store only digests. Lock the session, check the presented token and proof, mark used, insert one successor and commit. Reuse revokes the family and closes its sockets. Serialize client refreshes. An ambiguous lost response can force login again. Keep spent digests until family expiry or revocation cleanup.
- **step-up** requires an active session plus fresh proof of account control, including a fresh purpose-bound OTP challenge for destructive changes. **opt-in** additionally checks the current AI consent version. Consent is revocable independently.
- Native tokens live in protected storage. For a web client keep access in memory, refresh in a Secure, HttpOnly, SameSite=Strict host-only cookie, enforce exact origins and CSRF tokens on cookie-authenticated mutations. Restrict CORS to explicit app origins. Never put credentials in URLs.
- **Purpose binding** — Use login, delete_account, revoke_device or approve_device. For step-up require the current session on start and verification, bind the challenge to its enrolled key and number and consume a one-use, 120-second step_up_token in a dedicated header. Keep token digests and purpose in Redis with expiry. For later device linking use the pending device ID as approval_id. The pending device redeems only after trusted approval, proving possession of its registered key. Atomically consume the approval and issue one session. Expire abandoned pending devices after ten minutes.
- **Socket.IO** — Obtain a 30-second single-use socket ticket via the proof-bound HTTP route. Atomically consume the ticket during connect. Bind the server socket to the session and device, join only that device room, expire authorization with the access token and recheck revocation and membership on every action. Reissue a ticket for reconnect. Disable anonymous room joins. Redis failure closes sensitive flows.

### Transport conventions

JSON over HTTPS, Socket.IO default namespace over TLS, opaque random 128-bit IDs in production, UTC seconds, strict fields and bounded integers. Encode binary fields as canonical base64 except raw blob uploads. Reject any plaintext alternative field. A base64 check cannot establish encryption. Enforce approved clients, protocol parsing at the endpoint and independent interoperability tests before launch. Never introduce a plaintext fallback in Phase 3.

**Example lab packet — lab/fixtures.py** · synthetic bytes only

```json
{
  "client_id": "sample-1",
  "target_device": "dev-b",
  "roster_version": 1,
  "ttl_s": 3600,
  "body": "AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQE="
}
```

- REST and socket send use the same validator and idempotency scope. Retries never extend TTL. Reject changed contents for the same key. Clients stop retrying at original expiry. The application filters expired rows on every read regardless of worker progress.
- Target limits are 64 KiB decoded per envelope, up to 50 rows per page with a 512 KiB encoded response budget, and up to 128 KiB per normal inbound frame. Page again when either limit is reached. The lab caps inbound frames at 8 KiB and uses tiny fixed bodies. A production global sequence leaks approximate traffic volume. Use opaque per-device cursors before public deployment if this matters.
- Socket callbacks return `ok` plus result fields or `{"ok":false,"error":"conflict"}`. Production HTTP errors use a stable code and random request ID. Use 400 invalid, 401 expired session, 403 insufficient proof, 404 unavailable, 409 conflict or changed roster, 413 size, 429 throttled with Retry-After and 503 retryable outage. Do not disclose block status. Back off with jitter on temporary failures. Avoid automatic retries of a spent refresh token.
- End-to-end message subtypes include text, reply, forward, attachment, delivered, read, delete, avatar and expiring invite. Keep these subtypes inside the envelope. Typing expires in five seconds and presence leases in 45 seconds. Enforce both parties' privacy settings and block status on subscriptions and emits. No persistent last-seen history.
- Call action verbs are accept, decline and end. Signal kinds are offer, answer and ice. ICE restart is a new offer generation. The production call relay never persists signal boxes. The lab implements only state transitions, with lazy timeout sweeps on the next valid event and a synthetic one-hour active deadline.

## 7 · Threat model and launch gates

| Threat | Required control | Remaining exposure or release test |
|---|---|---|
| SIM swap or stolen OTP | Existing-device approval, cooldowns, notifications, separate recovery review | Test that a new SIM cannot recover keys or silently join |
| Database theft | Encrypt phone fields with managed AEAD, separate lookup, OTP and wrapping secrets, hash tokens, purge bodies | Graph, dates, sizes and field tags remain visible |
| Compromised relay | Verify identity QR, pin roster, authenticate call signaling, reject key changes | Can deny service or manipulate first contact before comparison |
| Lost device or malicious JS | Device lock, key wrapping, signed bundled assets, no remote script execution, restrictive bridge | An unlocked or rooted endpoint can reveal plaintext |
| XSS, CSRF, SQL injection | Render text via textContent, CSP with no inline script or eval, origin checks, CSRF, SQLAlchemy bound parameters | Exercise stored profile text, cookies and socket origin tests |
| Forged or replayed events | Derive actor from session, validate target, check blocks, replay IDs, state versions, short tickets | Test stale and cross-account actions with real credentials |
| Enumeration, spam, cost abuse | Quotas on OTP, prekey claims, contacts, media, calls, TURN and AI. Generic responses and spending cutoff | Targeted membership guesses still possible |
| Push or AI disclosure | Blank wake events, local opt-in inference, isolated AI endpoint, no content logging | External providers see minimum routing metadata and explicit AI input |
| Worker crash or Redis outage | SQL outbox with expiring leases, polling recovery, fail closed on abuse checks | Test commit-before-notify failure, duplicate jobs and restored backups |

**Headers and secrets** — Deploy HSTS after HTTPS verification, CSP with self-hosted scripts, narrow connect-src and frame-ancestors none, nosniff, no-referrer, no-store on private APIs and camera/microphone limited to the app origin. Never cache private API or socket responses in a service worker. Keep keys outside source, enforce least privilege, rotate by key version and redact proxy, exception and provider logs. Use standard platform TLS verification. Android pinning can strand clients during certificate rotation. If policy requires it, plan backup pins, expiry and tested rotation. A normal browser PWA has no app-controlled TLS pin set.

**Dependency gate** — Pin direct and transitive dependencies, verify package sources and hashes before release, run pip-audit, npm audit and Android dependency review in CI, and review native bridge changes. The Phase 1 version list is a reproducibility aid. A pip consistency check is not a vulnerability assessment.

**Crypto decision** — Investigate a pinned Android libsignal Java binding first. Upstream explicitly treats third-party use as unsupported. [LEGAL] Review AGPLv3 obligations and distribution before adoption. Run Android build, bundle interoperability, concurrent receive, crash recovery and key-change tests. If this fails, keep real messaging disabled and evaluate a maintained, reviewed end-to-end messaging SDK. Libsodium alone is a primitives library and cannot replace protocol session management. Require an independent review before advertising secure messaging.

**AI isolation** — Offer local smart replies, summaries and Bengali/Hindi/English translation only after user opt-in and device capability checks. No background cloud fallback. On low-memory phones hide unavailable features or offer local templates. Label the separate contact “HolyChat AI · Not end-to-end encrypted” above the composer. Explain the provider, purpose and retention before consent. Send only deliberately typed AI text. No private chat history, automatic forwarding, contacts or training by default. Do not enable an external provider until its retention and training terms have been checked. Use a separate service credential with no access to mailboxes. Avoid storing prompts or responses server-side.

### Retention and India review

These are proposed engineering defaults. They are not statutory retention periods. **[LEGAL]** Check the DPDP Act, notified Rules, staged commencement, subsequent changes, child-user obligations, security incident rules, telecom/SMS requirements and applicable intermediary obligations with Indian counsel before pilot and launch.

| Record | Initial expiry or removal rule |
|---|---|
| OTP | Invalid after three minutes or use. Purge promptly. Separate short-lived abuse counters |
| Queue | Clear body on durable ACK. Remove unacked body and dedup record by seven days or earlier expiry |
| Attachments | Delete incomplete objects after one hour and finalized objects within seven days or earlier expiry |
| Call routing | Ring 30 seconds. Terminal metadata purged within 24 hours. No call recording |
| Auth and push | Revoke on logout or device removal. Expire spent digests with family. Remove invalid push tokens |
| Reports and security logs | Proposed 30 days for reason-only reports. [LEGAL] Determine required security-log retention separately, restrict access and omit content |
| Live account deletion | Disable immediately, target purge within seven days, encrypted backup rollover within 30 days subject to lawful holds |

Deletion sequence is reauthentication → mark deleting and revoke all access → remove lookup visibility → purge external objects before cascading SQL deletes → remove tokens, keys, queues, pending jobs and profile → retain only necessary restricted records → finish the deletion job. Reapply deletion records after backup restores. Notify users that other devices, recipients, exported backups and screenshots can retain copies. Purging a column does not instantly erase WAL, snapshots or storage media.

**[LEGAL] Privacy notice outline** — Identify operator and grievance contact, data categories and purposes, processors and transfers, separate optional consents, retention, access/correction/erasure channels, withdrawal, complaints, security incidents and age policy. Provide an understandable notice in supported languages. **[LEGAL] Terms outline** — eligibility, number ownership, acceptable use, spam rules, blocking and reporting, moderation, suspension, deletion, changes, limitations and dispute handling. No claim of legal compliance from this design.

### Cost controls

| Item | Cheap starting choice |
|---|---|
| [PAID] Production SMS and possible India registration charges | Local fake provider for development, capped pilot and daily spend stop |
| [PAID] VPS, domain, backups and object storage | One small instance with separate service accounts, encrypted disk backups and quotas. Local Termux lab costs no hosting |
| [PAID] TURN traffic | Self-host coturn and cap relay bandwidth. Prefer direct connections when users allow them |
| FCM | Cloud Messaging itself is currently no-cost, with quotas and throttling. [PAID] Related compute or networking can cost money. Recover with inbox sync |
| [PAID] External AI, possible CI overages and independent audit | Keep remote AI off, use a free build allowance where available and defer public launch until reviewed |

## 8 · Security notes

- Verify real users only after Phase 2. Lab identities and data are public fixtures.
- Keep Phase 3 synthetic until the Phase 4 crypto checks pass. Protect calls with authenticated signaling before releasing Phase 6.
- Stop rollout if a fresh install can access old keys or if private content reaches logs, push or the AI gateway.

## 9 · What can go wrong

| Symptom | Action |
|---|---|
| Android denies access to the ZIP | Allow storage access, check the download name and extract into Termux home |
| Pip cannot build a dependency | Update Termux packages, install clang and make if a native extension needs them, then retry inside the virtual environment |
| Connection refused | Keep session A awake and verify the health check on port 5055 |
| Probe sees busy after interruption | Restart the disposable lab to reset state. A production worker must enforce deadlines |
| Duplicate events after reconnect | Deduplicate before display and replay ACKs. Never derive read status from transport ACKs |
| Device swap, failed library build or missing AI model | Pause the affected capability. Never silently weaken encryption or send plaintext to a cloud fallback |

## 10 · Engineering references

- [Signal protocol specifications](https://signal.org/docs/) and [libsignal compatibility and license](https://github.com/signalapp/libsignal)
- [Phone-number hash limitations](https://signal.org/blog/private-contact-discovery/) and [libsodium authenticated streams](https://doc.libsodium.org/secret-key_cryptography/secretstream)
- [OAuth security practice, RFC 9700](https://www.rfc-editor.org/rfc/rfc9700.html), [DPoP, RFC 9449](https://www.rfc-editor.org/rfc/rfc9449.html) and [NIST authenticator guidance](https://pages.nist.gov/800-63-4/sp800-63b.html)
- [WebRTC security, RFC 8827](https://www.rfc-editor.org/rfc/rfc8827.html), [Socket.IO delivery semantics](https://socket.io/docs/v4/delivery-guarantees/) and [Flask-SocketIO deployment](https://flask-socketio.readthedocs.io/en/latest/deployment.html)
- [OWASP WebSocket security](https://cheatsheetseries.owasp.org/cheatsheets/WebSocket_Security_Cheat_Sheet.html) and [Android TLS guidance](https://developer.android.com/privacy-and-security/security-ssl)
- [Firebase pricing](https://firebase.google.com/pricing) and [FCM throttling](https://firebase.google.com/docs/cloud-messaging/throttling-and-quotas)
- [MeitY rules, corrigendum and timeline](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa?pageTitle=Digital-Personal-Data-Protection-Rules-2025%3B)

**Phase boundary** — Phase 2 starts after “continue”. Its scope is Termux setup, configuration, SQLAlchemy, Alembic, OTP and device-bound token rotation.
