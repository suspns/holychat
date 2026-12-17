# HolyChat · Local pilot · Phases 1–10

**Goal** — Run two test profiles on an Android phone, compare safety numbers, exchange encrypted messages and attachments, then try a call. **Files** — The ZIP contains complete project sources, seven Alembic revisions, the prebuilt PWA, Capacitor Android project, tests and operating notes. FILES.txt lists every shipped file. **How to test** — Follow steps 1–4. The default needs no SMS service, Node, cloud account, APK or VPS.

> **Use fictional data only.** This is an evaluation build. Sign-in accepts +12025550100 through +12025550199. Each account trusts one browser installation. The UI and messaging APIs are intentionally unavailable in production mode. No independent security audit, public deployment or native device certification has been done.

![HolyChat interface preview](preview.png)

## 1. Install on Termux

Save HolyChat-Pilot.zip to Android Download. Use a new empty project directory inside Termux home. If you already have a folder named HolyChat, extract to a fresh parent first. Skip termux-setup-storage if permission is already granted.

**requirements-termux.txt · Python 3.11 or newer**

```bash
pkg update
pkg install python python-pip python-cryptography clang make unzip curl
termux-setup-storage
cd "$HOME"
umask 077
unzip "$HOME/storage/downloads/HolyChat-Pilot.zip"
cd HolyChat
python -m venv --system-site-packages .venv
source .venv/bin/activate
python -m pip install -r requirements-termux.txt
python -m pip check
```

Linux alternative after extraction — create a regular virtual environment and install requirements.txt. The phone build uses Termux's cryptography package to avoid building Rust locally. Check that it meets the minimum version. Update the Termux packages if needed.

**Optional upgrade from Phase 3** — Stop the old server. Keep a private backup. For the default SQLite layout only, copy your old test instance into a new empty project before step 2. Leave the original alone. Existing accounts require their original device keys. Use fresh numbers for web tests.

```bash
test -f "$HOME/HolyChat-P3/instance/keys.json" && test ! -e instance && cp -a "$HOME/HolyChat-P3/instance" ./instance
```

## 2. Start the local service

**holychat/__main__.py · alembic.ini**

```bash
python -m holychat init
python -m alembic upgrade head
python -m alembic check
python -m unittest discover
python -m holychat serve
```

Leave Termux running in the foreground if Android suspends it. Open [HolyChat on this phone](http://127.0.0.1:5056) in a current browser. Use exactly that address. The browser needs WebCrypto, Web Locks and IndexedDB. Do not expose the port.

## 3. Sign into two profiles

1. In Chrome, choose a unique local passphrase of at least 12 characters. Create the vault, enter **+12025550141** and request a test code.
2. In a second Termux session run the commands below. Enter the six digits whose label matches the six-character prefix on screen. The code expires in three minutes. No SMS is sent.
3. Pick a test display name and enable discovery. Repeat with **+12025550142** in a separate browser with separate persistent storage. Run the codes command again. Two tabs in one profile share one vault and are deliberately locked out.
4. Tap **+** and enter the other person's number. Have both users do this for mutual presence and read receipts. Open a chat and tap the contact name to compare the entire safety number or scan the other person's QR. Avoid sending any sensitive information even after verification.
5. Enable the desired privacy controls in both profiles. Tap a message to reply, forward regular text, translate or delete. Use chat controls for the timer. Use the microphone twice to record and stop, then confirm. Test calls with headphones. Android may pause one browser or deny a second microphone while both profiles use one phone.

**Session 2 · holychat/__main__.py**

```bash
cd "$HOME/HolyChat"
source .venv/bin/activate
curl -fsS http://127.0.0.1:5056/healthz
python -m holychat codes
```

## 4. Verify the server and restart later

**tools/demo.py · tools/chat_demo.py** — Run once against a fresh local instance. The second command exercises the earlier fixed-sample transport. Browser tests exercise the actual encrypted path.

```bash
python -m tools.demo
python -m tools.chat_demo
curl -fsS http://127.0.0.1:5056/v1/features
```

After a restart, return to the project, activate .venv and run `python -m holychat serve`. Run `python -m holychat clean` on a schedule to purge expired rows and **permanently process pending account deletions**. The default Termux server has no automatic cleanup timer. Never put instance/, real environment settings, keys or backups in a repository or shared Android storage.

## Phase 1 · Architecture

**Goal** — Inspect the implemented flows and compare them with the original isolated lab. **Files** — docs/ARCHITECTURE.md, SCHEMA.sql, ROUTES.md, docs/phase1. **How to test** — Run the 12 original tests in a subshell.

```bash
(cd docs/phase1 && python -m unittest discover)
```

- **Security notes** — The original lab trusts synthetic identities. Use the main project for every other phase.
- **What can go wrong** — The old lab schema and current service schema differ. Never import that lab database into the service.

## Phase 2 · Accounts

**Goal** — Exercise OTP, ES256 device proofs, short-lived JWTs, rotating refresh tokens and step-up deletion. **Files** — holychat/api.py, security.py, sms.py, store.py, config.py and models.py. **How to test** — Run the auth tests below.

```bash
python -m unittest tests.test_auth -v
```

- **Security notes** — Local codes are sensitive. DPoP proves access to a device signing key. OTP alone cannot authorize a different device. Real SMS through Twilio is [PAID]. Use the test mailbox for free.
- **What can go wrong** — Wait at least 60 seconds between OTP requests for a number. Check the clock on both ends. Clearing browser data loses the device key. Use another fictional number. There is no account takeover shortcut.

## Phase 3 · Discovery and delivery

**Goal** — Verify lookup, contacts, blocking, reports, privacy toggles, offline receipts and reconnect. **Files** — holychat/people.py, realtime.py, relay.py, tools/outbox.py. **How to test** — Run the isolated suite and the step 4 socket demo.

```bash
python -m unittest tests.test_relay -v
```

- **Security notes** — One-number lookups use server-keyed tags. The service sees the searched number. No address book upload or private set intersection. The original Phase 3 route accepts only six fixed public samples.
- **What can go wrong** — Discovery is off by default. Mutual presence, typing and read settings require both contacts to save each other. Repeated demos can hit rate limits.

## Phase 4 · Encrypted sessions

**Goal** — Exchange encrypted messages and detect tampering, replay, identity replacement and incorrect recovery keys. **Files** — holychat/sealed.py, web/src/secure.js, client.js and check.js. **How to test** — Python tests cover the directory and mailbox. For the JS checks, use Linux with Node 24 and npm. The prebuilt PWA is already in web/dist.

```bash
python -m unittest tests.test_secure -v
(cd web && npm ci --ignore-scripts && npm test && npm run build)
```

- **Security notes** — The browser uses the third-party @privacyresearch/libsignal-protocol-typescript 0.0.16 legacy Signal session implementation. This is outside the official native libsignal distribution. No post-quantum or interoperability claim. [LEGAL] Review GPL-3.0-only and transitive licensing before distribution. The encrypted IndexedDB snapshot uses libsodium secretbox and a passphrase-derived Argon2id key. Export encrypted history and keep its random recovery key separate. Restore is a read-only view of regular text, excluding disappearing messages, files and sessions.
- **What can go wrong** — Verify first contact independently. A changed key blocks the session. The initial exchange and reopening the app require connectivity. Already-open established chats queue ciphertext offline. Pending retries back off. Losing a passphrase, browser data or backup key can lose history. An unlocked or compromised browser can read it.

## Phase 5 · Attachments

**Goal** — Protect files, images and voice notes with fresh per-file keys. **Files** — holychat/media.py and web/src/media.js. **How to test** — Test limits, access and expiry. Send an image through the UI and select Decrypt attachment on the other profile.

```bash
python -m unittest tests.test_media -v
```

- **Security notes** — The file key, name and MIME type travel inside the encrypted message. The server stores opaque blobs up to 8 MiB of input plus overhead, with a 64 MiB live quota per sender device and up to seven days of availability. Voice recording stops at two minutes.
- **What can go wrong** — Uploads require connectivity. Encryption uses memory proportional to file size. Try a small image first. Downloaded files remain outside HolyChat. A failed message can leave an encrypted upload until expiry.

## Phase 6 · Voice and video

**Goal** — Test authenticated call states, sealed SDP and ICE, mute, camera switch and reconnection. **Files** — holychat/calls.py, web/src/rtc.js, ops/turn.py. **How to test** — Run the state tests, then make a call. For the real browser transport test see Phase 9. Relay instructions are in docs/OPERATIONS.md.

```bash
python -m unittest tests.test_calls -v
```

- **Security notes** — Direct WebRTC can reveal peer IPs. The relay-only option requires a configured TURN service. [PAID] Relay bandwidth may cost money. Use direct local calls first.
- **What can go wrong** — Restrictive NAT, permission prompts, unsupported audio output selection and background suspension affect calls. Use the Android output selector where browser controls are unavailable. Offline missed-call history is incomplete. The connected-call limit is 30 minutes.

## Phase 7 · Local assistance and HolyChat AI

**Goal** — Keep private assistance on the device and require independent consent for cloud text. **Files** — web/src/local.js, Android LocalTranslatePlugin.java and holychat/assistant.py. **How to test** — Enable local suggestions under Privacy. Send “Hello” and try Hindi and Bengali translations. Open Highlights. Verify the cloud screen remains disabled on a fresh server.

```bash
python -m unittest tests.test_assistant -v
(cd web && npm test)
```

- **Security notes** — Suggestions use templates and summaries select up to three relevant lines from 30 recent text messages. Browser translation covers 18 phrases. Android includes an ML Kit model adapter with a Wi-Fi download. Cloud AI is a separate screen marked **Not end-to-end encrypted**. The service forwards only the submitted text after explicit consent. Disable it from the same screen.
- **What can go wrong** — Model downloads need space and Wi-Fi. Local suggestions are simple heuristics. [PAID] Optional OpenAI API use requires HC_OPENAI_KEY and HC_OPENAI_MODEL in the private server environment. Use the local tools for free. The automated provider test uses a mock.

## Phase 8 · PWA and Android

**Goal** — Install the light/dark PWA or build an Android debug wrapper. **Files** — web/public, web/src/app.js, web/android, web/capacitor.config.json, holychat/push.py and .github/workflows/android.yml. **How to test** — Use the browser's install action and reopen the app. Confirm the shell and icons load, the lock works, and no API response is cached by the service worker.

```bash
python -m unittest tests.test_push -v
(cd web && npm ci --ignore-scripts && npm run android)
(cd web/android && bash gradlew assembleDebug)
```

The last command requires a Linux build machine with JDK 21 and Android SDK 36. Alternatively, put the clean source tree in your own private repository and run the manual **HolyChat local Android debug** workflow. Only install debug builds you trust. [PAID] Hosted runner minutes may cost money after the allowance. Use the prebuilt PWA for free. The wrapper calls the Termux server on the same phone. Start that server first.

- **Security notes** — The halo and bridge-shaped H mark, navigation icons, mint, ink and amber palette are local assets. The service worker caches only the web shell. The FCM payload contains a generic sync event only. For optional Android push, add the matching Firebase app configuration at web/android/app/google-services.json before the build. Install requirements-push.txt on the server. Set HC_FCM_PROJECT, GOOGLE_APPLICATION_CREDENTIALS pointing to the private server credential file and HC_PUSH_KEY as an independent 64-character hex secret. Run `python -m holychat wake` per worker cycle after opt-in. Keep service account material out of the app.
- **What can go wrong** — Data-only pushes do not guarantee a wake after Android kills the process. Opening the app resynchronizes. Token refresh and native permissions require device testing. [PAID] Associated hosting, data transfer and quota increases may cost money. Leave Firebase off for foreground sockets and periodic sync.

## Phase 9 · Testing and deployment

**Goal** — Run repeatable regression, smoke load, dependency and private deployment checks. **Files** — ops/check.sh, tools/load.py, tools/test_postgres.py, docs/OPERATIONS.md, ops/nginx.conf, systemd units. **How to test** — Stop the local server first. From an active Linux virtual environment, with Node 24 and Chromium installed, run the following. The browser suites use simulated camera and microphone devices.

```bash
(cd web && npm ci --ignore-scripts)
CHROME="$(command -v chromium)" bash ops/check.sh
(cd web && npm audit)
python -m pip install pip-audit
python -m pip_audit -r requirements-ops.txt -r requirements-push.txt
```

For a separate PostgreSQL and Redis pass, use dedicated disposable loopback services. Supply a PostgreSQL URL using postgresql+psycopg with schema creation privileges and a Redis URL starting with redis://127.0.0.1: including an isolated database. The suite creates and drops its own random schemas.

```bash
read -rs -p 'Test PostgreSQL URL: ' HC_TEST_DATABASE_URL
read -rs -p 'Test Redis URL: ' HC_TEST_REDIS_URL
export HC_TEST_DATABASE_URL HC_TEST_REDIS_URL
python -m tools.test_postgres
unset HC_TEST_DATABASE_URL HC_TEST_REDIS_URL
```

- **Security notes** — Run browser automation only on an isolated local test host. The Termux server uses threading for portability. Private HTTPS rehearsal uses Gunicorn with one gevent worker. [PAID] Use a VPS only if needed. See docs/OPERATIONS.md for Nginx, TLS, systemd, monitoring and TURN.
- **What can go wrong** — A port conflict, missing Chromium, expired certificate, multiple workers or missing DB privileges can fail the tests. The 40-request load check measures a small authenticated empty inbox. It cannot predict user capacity.

## Phase 10 · Privacy and launch

**Goal** — Review the pilot's retention, security gaps and release criteria. **Files** — docs/PRIVACY.md, TERMS.md, LAUNCH.md and RESULTS.md. **How to test** — Run the following, review the data map and verify that the documented open items are still blocked for public rollout.

```bash
python -m unittest tests.test_auth.AuthTests.test_delete tests.test_assistant tests.test_push -v
```

- **Security notes** — [LEGAL] Seek India-specific review of the operator's duties, data map, licences and processor agreements before collecting real information. The roadmap includes trusted multi-device linking, native key protection and independent review.
- **What can go wrong** — Tests cannot establish regulatory compliance. Timed messages and deletion requests cannot remove screenshots or backups held elsewhere. Never use the development server as a public messenger.
