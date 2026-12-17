# REST and static routes from the running Flask app

| Path | Methods |
|---|---|
| `/` | GET |
| `/<path:path>` | GET |
| `/healthz` | GET |
| `/v1/ai/messages` | POST |
| `/v1/auth/logout` | POST |
| `/v1/auth/otp` | POST |
| `/v1/auth/refresh` | POST |
| `/v1/auth/socket-ticket` | POST |
| `/v1/auth/verify` | POST |
| `/v1/blobs/<item>` | DELETE, GET |
| `/v1/blobs/<target>/<int:ttl>` | POST |
| `/v1/calls/<cid>` | GET |
| `/v1/calls/ice` | POST |
| `/v1/contacts` | GET |
| `/v1/contacts/lookup` | POST |
| `/v1/envelopes` | POST |
| `/v1/features` | GET |
| `/v1/inbox` | GET |
| `/v1/inbox/ack` | POST |
| `/v1/keys/<target>` | GET |
| `/v1/keys/claim` | POST |
| `/v1/keys/self` | PUT |
| `/v1/keys/self/counts` | GET |
| `/v1/me` | DELETE, GET, PATCH |
| `/v1/me/blocks` | GET |
| `/v1/me/blocks/<peer>` | DELETE, PUT |
| `/v1/me/consents/ai_remote` | GET, PUT |
| `/v1/me/consents/discovery` | PUT |
| `/v1/me/devices` | GET |
| `/v1/me/devices/<device_id>` | DELETE |
| `/v1/me/push` | DELETE, PUT |
| `/v1/peers/<peer>` | GET |
| `/v1/reports` | POST |
| `/v1/sealed` | GET, POST |
| `/v1/sealed/ack` | POST |

Use web/src/client.js and tools/client.py for signed requests. Only the static assets, health, feature flags and development sign-in bootstrap are public. OTP login and refresh require a signed proof.
