# Implemented architecture · pilot revision 0007

**Goal** — Follow data from one phone to another. **Files** — holychat/models.py, migrations/versions, web/src, ROUTES.md. **How to test** — Run ops/check.sh on Linux or use the Termux commands in README.md. The phase1 subfolder preserves the standalone design experiment. Its proposed contract is historical. Use the live routes and Alembic revisions here for this build.

```mermaid
flowchart TD
    A[Device A vault] -->|DPoP and encrypted data| F[Flask and Socket.IO]
    B[Device B vault] -->|DPoP and encrypted data| F
    F --> D[(SQLite or PostgreSQL)]
    F --> R[(Optional Redis counters)]
    F --> W[Optional FCM worker]
    F -->|Only explicit AI requests| AI[Cloud AI]
    A <-->|WebRTC| B
    A <-->|Relay path| T[coturn]
    T <--> B
```

## 1. Login and delivery

```mermaid
sequenceDiagram
    participant A as Sending client
    participant S as Relay
    participant B as Receiving client
    B->>S: Publish public device bundle
    A->>S: Look up opted-in peer
    A->>S: Claim one-time prekey
    S-->>A: Return public bundle
    A->>A: Pin identity and check signature
    A->>A: Encrypt and persist session with outbox
    A->>S: sealed.send
    S-->>A: Accept new or identical retry
    S-->>B: inbox.ready when online
    B->>S: Fetch sealed mail
    B->>B: Verify and commit to encrypted vault
    B->>S: Acknowledge sequence
    B->>S: Send encrypted delivery receipt
    S-->>A: Wake for receipt
```

An ES256 WebCrypto key binds the login challenge and DPoP proofs. Access tokens use short expiries. Refresh is single-use with family revocation on reuse. Signatures bind method and canonical target. Access proofs also bind a token digest. The design assumes authenticated transport for a real network. Server-side lookup uses a keyed number tag. A registered client can still guess numbers within quotas.

The JS library creates and manages session keys. The application authenticates inner sender, recipient, message ID and expiry against outer routing fields after decryption. Receipt and deletion requests use the same encrypted path. One encrypted snapshot serializes ratchet updates and the outbox in a single browser profile. Local history has a 150-message view window. Media uploads precede their encrypted key messages, so a failed send can leave an orphan until expiry.

## 2. Voice and video

```mermaid
sequenceDiagram
    participant A as Caller
    participant S as Relay
    participant B as Callee
    participant T as Optional TURN
    A->>S: call.invite
    S-->>A: Busy or ringing
    A->>S: Encrypted invitation
    S-->>B: Wake for invitation
    B->>S: call.action accept
    S-->>A: call.state
    B->>S: Encrypted ready
    A->>S: Request ICE configuration
    B->>S: Request ICE configuration
    A->>S: Encrypted offer with ICE
    S-->>B: Sealed offer
    B->>S: Encrypted answer with ICE
    S-->>A: Sealed answer
    alt Direct allowed and reachable
        A->>B: DTLS-SRTP
    else Relay path
        A->>T: Encrypted packets
        T->>B: Encrypted packets
    end
    A->>S: call.action end
    S-->>B: call.state ended
```

Non-trickle ICE gathers candidates for up to six seconds and sends them in SDP. There is no separate plaintext ICE event. Ringing expires after 30 seconds. Calls have a 30-minute ceiling. The caller coordinates up to two ICE restarts. The server knows participants, deadlines and status. WebRTC media bypasses Flask.

## 3. Database and events

The complete generated SQLite DDL is in SCHEMA.sql. Use Alembic to create tables on both engines. IDs and foreign keys route data. Unique sender, recipient and client ID combinations support retry. One active device per account is the application policy.

| Revision | Responsibility |
|---|---|
| 0001 | accounts, profiles, devices, OTP challenges, sessions, refresh tokens, grants, proof replay protection, budgets and deletion jobs |
| 0002 | contacts, consent, reports, blocks and legacy fixed sample envelopes |
| 0003 | device public identities, prekey inventory and sealed mail |
| 0004 | expiring encrypted blobs |
| 0005 | call state and version |
| 0006 | encrypted push token and wake cursor |
| 0007 | profile emblem |

Connect to /socket.io with a one-time ticket in the auth object. Obtain a fresh ticket after reconnect. Acknowledgement data carries ok and error or event-specific results. Authoritative account and device identity comes from the session.

| Direction | Events and meaning |
|---|---|
| Client to server | auth.check, presence.ping, presence.watch, typing.set |
| Client to server | sealed.send with target, cid, flavor, body and expires. Body is base64 ciphertext. |
| Client to server | call.invite with call_id and target_device, call.action with call_id, action and version |
| Server to client | inbox.ready, session.revoked, presence.changed, typing.changed, call.state |
| Isolated Phase 3 sample path | message.send, inbox.sync, inbox.ack and message.new. These accept only fixed samples. The mobile client uses sealed mail. |

## 4. Threat model

| Threat | Implemented control | Remaining risk |
|---|---|---|
| Lost token or OTP | DPoP, proof replay tracking, capped OTP attempts and budgets, rotating refresh, dedicated step-up tokens | Unlocked browser, SIM fraud, stolen local operator files and clock drift |
| Malicious relay | Encrypted bodies and files, pinned device identities, signed prekeys, safety number and QR | First-use substitution, modified JS, device roster changes, metadata, denial of service |
| Lost phone | Argon2id and libsodium secretbox for the snapshot, separate backup key | Browser eviction, malware, weak passwords, rollback and no secure memory erasure |
| Abusive peer | Blocking, category reports, quotas, schema and size checks, text rendering | A recipient can save plaintext, send a malicious file or exhaust resources |
| Browser injection or forgery | No cookie auth, origin checks, DPoP, CSP on served UI, text nodes and SQLAlchemy parameters | Compromised dependencies or WebView. Recheck native CSP and plugin permissions before release. |
| Network observer | Encrypted signaling, WebRTC transport encryption, private TLS rehearsal | Traffic analysis, direct peer addresses and untested relay policies |
| Secondary use | Opt-in local features and separate consent-gated cloud endpoint | Deliberate pasting, processor retention, network metadata |

**Security notes** — [Signal X3DH](https://signal.org/docs/specifications/x3dh/), [Double Ratchet](https://signal.org/docs/specifications/doubleratchet/), [implemented TypeScript library](https://github.com/privacyresearchgroup/libsignal-protocol-typescript), [libsodium secretbox](https://doc.libsodium.org/secret-key_cryptography/secretbox) and [DPoP](https://www.rfc-editor.org/rfc/rfc9449) are references. No Signal service interoperability or security certification is claimed.

**What can go wrong** — The application cannot force a recipient to erase data or prevent malicious changes to server-delivered code. A malformed first inbox page can stall later delivery. See LAUNCH.md before testing outside the lab.
