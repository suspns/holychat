# Verification record · 14 December 2026

**Goal** — Identify which claims are supported by this build's tests. **Files** — ops/check.sh, web/tests, tests and tools/test_postgres.py. **How to test** — See README Phase 9.

| Check | Observed result |
|---|---|
| Phase 1 isolated lab | 12 tests passed |
| Alembic upgrade and drift | Clean SQLite upgrade to revision 0007, no new operations detected |
| Python backend | 49 tests passed on SQLite, same 49 passed on temporary local PostgreSQL with Redis |
| Socket.IO demos | Session proof, rotation, revocation and all 13 synthetic delivery checks passed |
| JS tests | Bad signature, incorrect identity, modified ciphertext, replay, QR fingerprint symmetry, backup recovery, wrong backup key, media integrity and offline language helpers passed |
| Chromium mobile layout | Two independent 390 × 820 profiles, onboarding, discovery, chat, QR display, lock and unlock, cached icon verified |
| Browser integration | Signed prekey claim, encrypted send, delivered and read receipts, offline queue, retry, file transfer and encrypted delete request passed |
| WebRTC | Audio and video tracks received in two connected Chromium peer connections using synthetic devices over loopback. Hangup passed. |
| Server data check | Five known test strings absent in raw SQLite database and captured local server log after browser checks. Narrow regression check only. |
| Load smoke | 40 signed empty inbox reads with four threads. One local run averaged 26.4 ms with 69.7 ms p95. Environment-specific. |
| HTTPS | Direct local Gunicorn/gevent with a disposable certificate passed health and both browser suites. The automated browser trusted the test endpoint for this isolated run. |
| Dependencies | npm audit and pip-audit on server, operations and push requirements reported no known issues at test time. Native Gradle dependencies were outside these checks. |
| Packaging | Web build and Capacitor Android sync succeeded. Gradle distribution download failed. No APK was compiled or signed. |

**Unverified** — Physical Termux, Android WebView and ML Kit, Firebase delivery, live SMS and cloud AI, NAT traversal and coturn, Nginx and systemd on a VPS, sustained load and external audits. The draft legal documents require professional review.
