# HolyChat privacy notice for the local pilot · [LEGAL]

**Goal** — Understand each data flow before trying HolyChat. **Files** — This notice, TERMS.md and LAUNCH.md. **How to test** — Try discovery, withdrawal and deletion using fictional test accounts. Run the checks in the README.

**14 December 2026 · Draft for private evaluation only.** The person operating this copy controls its test server. No public service or support desk is operating under this draft. Use invented data. Keep personal numbers, photos, sensitive information and real conversations out of the pilot.

## Account and contacts

A fictional phone number and one-time code let you create one account tied to a browser key. The server receives the number, stores an encrypted copy and a separately keyed lookup tag, and uses temporary rate and replay records to limit misuse. It holds the keys for the phone field. Your phone number is not end-to-end encrypted. The default mailbox is a private server folder accessible to the operator.

You can enter a display name, built-in avatar and about text. The server and eligible contacts can see these. Find me by number is optional. If you turn it on, anyone who knows your test number and has a test account may find your profile and contact you. Searching sends one number to the server. The service does not upload your address book. Switching discovery off stops new searches. Existing conversations remain. Block a person to prevent further delivery through the service. Reporting sends a category and account references without message text.

## Messages, calls and local copies

The client encrypts ordinary messages, attachments, receipts, invitations and WebRTC descriptions before relay. The server can see account and device relationships, public keys, encrypted sizes, routing, IP connections, timestamps, expiry and call status. It handles presence and typing as separate optional events. These indicators and read receipts depend on both contacts' settings and mutual saving. Calls exchange media directly or through a configured relay. Direct connections can disclose a network address to the other participant. The pilot does not record calls.

Compare safety numbers in person. A compromised server could replace the browser code or substitute first-contact keys. Anyone with access to an unlocked device can see content. The browser encrypts a local snapshot using your passphrase. A separate browser signing key and a theme preference live outside it. Backups export ordinary text only under a separate key. Losing credentials, clearing site data or losing the device can permanently remove access.

## Optional processors

- Enable local suggestions, highlights and translation in Privacy. These read decrypted content on your device. The Android translation option may contact Google for model downloads and SDK operation. The translation input is processed on the device. The web phrasebook works locally.
- **HolyChat AI is not end-to-end encrypted.** When configured, only your explicit submission in the separate AI screen is sent through the operator's server to OpenAI. Requests use store=false. Provider safety retention and processing outside India may apply. Withdrawal in AI stops new submissions. It cannot recall earlier submissions.
- If configured and enabled on Android, Google Firebase receives a registration token, device and network data and a generic sync event. Turn it off under Privacy. A relay operator may observe IP addresses and bandwidth. The loopback pilot never sends an SMS. A live SMS adapter would disclose the number and OTP to its provider. No advertising or analytics service is intentionally included.

## Current retention in the pilot

| Data | Actual behaviour |
|---|---|
| OTP | Valid up to three minutes. Development code files remain until removed or cleaned after expiry. |
| Credentials | Access up to five minutes, rotating refresh credentials within a 30-day session. Socket tickets last at most 30 seconds. Proof replay entries last two minutes. |
| Profile, tags, graph, consent state, device identity | Held until account cleanup or feature-specific removal. A withdrawn record may be retained with its timestamp. The public signed bundle and unused one-time prekeys have 30-day usability windows. |
| Sealed messages | The acknowledged ciphertext body is cleared after device receipt. Delivery records, digests and unacknowledged ciphertext expire in up to seven days plus clock tolerance. Attachment ciphertext separately expires after at most seven days, even for untimed messages. |
| Calls and reports | Server call state expires after a day. Reports expire after 30 days. The local call list keeps up to 80 entries. |
| Push token | Stored encrypted until disabled, logout or account cleanup. Invalid sessions are excluded from the worker. |
| Local history | Regular history remains until removed locally. Timed entries are hidden on expiry and filtered during client activity. A recipient may have made copies. |
| Deletion | A fresh code and explicit confirmation suspend access immediately. The next cleanup removes queued accounts and dependent active rows. The seven-day due field is an operator target, with no waiting period. The detached job receipt is cleaned after 30 days. |

Expiry controls availability. Run the cleanup job regularly for physical row removal. Rows can persist in journals, storage media, exports and backups. No forensic erasure is promised. A deletion request to another device is best effort. Screenshots, forwards, saved files and disconnected copies may remain.

## Your controls

Use Privacy to update your profile, withdraw discovery, change visibility, lock, export eligible text or delete the account. Turn off AI consent on its own screen. Deleting your account also requests deletion of the current browser vault. Verify it and clear site storage if necessary. Keep independent downloads under your control. Signing out retains the encrypted vault.

**[LEGAL] Before collecting real information**, identify the operating entity and processors, publish working contact and grievance channels, provide accessible notices, document applicable legal grounds, transfers and mandatory holds, and implement verified access, correction, erasure, nomination, appeal and incident handling. The pilot has no public rights desk or child safeguards. These pilot durations require a separate legal retention decision before launch.
