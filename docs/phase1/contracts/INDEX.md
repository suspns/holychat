# HolyChat v1 · interface index

Target contracts. The phase column indicates planned implementation. Only the local demo subset described in the guide runs now. See the guide for trust, error and retry rules.

## HTTP

| Method | Path | Auth | Input | Output | Phase |
|---|---|---|---|---|---|
| `GET` | `/healthz` | `public` | `-` | `200 status,mode` | `1` |
| `POST` | `/v1/auth/otp` | `public` | `phone_e164,proof_jwk,purpose` | `202 challenge_id,expires_at,retry_after` | `2` |
| `POST` | `/v1/auth/verify` | `proof` | `challenge_id,phone_e164,code,device_label_box?` | `200 session or one-use step_up_token or 202 approval_id` | `2` |
| `POST` | `/v1/auth/approval/redeem` | `proof` | `approval_id` | `200 session or 202 pending` | `4` |
| `POST` | `/v1/auth/refresh` | `proof` | `refresh credential` | `200 rotated session` | `2` |
| `POST` | `/v1/auth/logout` | `session` | `-` | `204` | `2` |
| `POST` | `/v1/auth/socket-ticket` | `session` | `-` | `201 ticket,expires_at` | `3` |
| `GET` | `/v1/me` | `session` | `-` | `200 id,profile,privacy` | `2` |
| `PATCH` | `/v1/me` | `session` | `display_name?,about?,privacy?` | `200 profile,privacy` | `2` |
| `DELETE` | `/v1/me` | `step-up` | `deletion_confirmation` | `202 job_id,due_at` | `2` |
| `GET` | `/v1/me/devices` | `session` | `-` | `200 devices,roster_version` | `2` |
| `POST` | `/v1/me/devices/{id}/approve` | `step-up` | `approval_box,roster_version` | `200 roster_version` | `4` |
| `DELETE` | `/v1/me/devices/{id}` | `step-up` | `-` | `204` | `2` |
| `PUT` | `/v1/me/push` | `session` | `fcm_token` | `204` | `8` |
| `DELETE` | `/v1/me/push` | `session` | `-` | `204` | `8` |
| `PUT` | `/v1/me/consents/{scope}` | `session` | `notice_version,granted` | `204` | `3` |
| `POST` | `/v1/contacts/lookup` | `session` | `phone_e164` | `200 match or null` | `3` |
| `GET` | `/v1/peers/{id}` | `session` | `-` | `200 id,display_name,about,privacy_filtered_devices,roster_version` | `3` |
| `GET` | `/v1/me/blocks` | `session` | `-` | `200 peer_ids` | `3` |
| `PUT` | `/v1/me/blocks/{id}` | `session` | `-` | `204` | `3` |
| `DELETE` | `/v1/me/blocks/{id}` | `session` | `-` | `204` | `3` |
| `POST` | `/v1/reports` | `session` | `peer_id,reason` | `202 report_id` | `3` |
| `PUT` | `/v1/keys/self` | `session` | `registration_id,identity_public,suite,signed,pq_last_resort?,one_time[],pq_one_time[]` | `200 pool_counts` | `4` |
| `GET` | `/v1/keys/self/counts` | `session` | `-` | `200 pool_counts` | `4` |
| `POST` | `/v1/keys/claim` | `session` | `peer_id,target_device,roster_version` | `200 identity,registration_id,suite,signed,one_time?,pq_key?` | `4` |
| `POST` | `/v1/envelopes` | `session` | `send payload` | `201 seq,duplicate or 200 retry` | `3` |
| `GET` | `/v1/inbox` | `session` | `after?,limit? in query` | `200 items,next_after,more` | `3` |
| `POST` | `/v1/inbox/ack` | `session` | `seq` | `204` | `3` |
| `POST` | `/v1/blobs` | `session` | `size_bytes,digest,target_devices[],ttl_s` | `201 id,expires_at` | `5` |
| `PUT` | `/v1/blobs/{id}` | `session` | `application/octet-stream encrypted bytes` | `204` | `5` |
| `GET` | `/v1/blobs/{id}` | `session` | `-` | `200 application/octet-stream` | `5` |
| `DELETE` | `/v1/blobs/{id}` | `session` | `-` | `204` | `5` |
| `POST` | `/v1/calls/ice` | `session` | `call_id` | `200 ice_servers,expires_at` | `6` |
| `GET` | `/v1/calls/{id}` | `session` | `-` | `200 call_id,state,version,expires_at` | `6` |
| `POST` | `/v1/ai/messages` | `opt-in` | `text,notice_version` | `200 reply` | `7` |

## Socket.IO

| Event | Direction | Payload | Result | Phase |
|---|---|---|---|---|
| `connect` | `C→S` | `auth.ticket` | `accept or connect_error` | `3` |
| `message.send` | `C→S` | `client_id,target_device,roster_version,ttl_s,body` | `seq,duplicate` | `3` |
| `message.new` | `S→C` | `seq,sender_device,client_id,body,expires_at` | `persist then inbox.ack` | `3` |
| `inbox.sync` | `C→S` | `after,limit` | `items,next_after,more` | `3` |
| `inbox.ack` | `C→S` | `seq` | `ok` | `3` |
| `typing.set` | `C→S` | `peer_id,active` | `ok` | `3` |
| `typing.changed` | `S→C` | `peer_id,active,expires_at` | `auto-clear` | `3` |
| `presence.watch` | `C→S` | `peer_ids[]` | `ok` | `3` |
| `presence.changed` | `S→C` | `peer_id,online,expires_at` | `auto-clear` | `3` |
| `session.revoked` | `S→C` | `reason_code` | `clear auth and close` | `3` |
| `keys.low` | `S→C` | `kind,remaining` | `replenish` | `4` |
| `roster.changed` | `S→C` | `account_id,roster_version` | `invalidate roster and verify` | `4` |
| `call.invite` | `C→S` | `call_id,target_device,box` | `state,version` | `6` |
| `call.ring` | `S→C` | `call_id,caller_device,box,version,expires_at` | `verify before ringing` | `6` |
| `call.action` | `C→S` | `call_id,action,version` | `state,version` | `6` |
| `call.state` | `S→C` | `call_id,state,version` | `ignore older versions` | `6` |
| `call.signal` | `C→S` | `call_id,version,kind,signal_id,box` | `ok` | `6` |
| `call.signal` | `S→C` | `call_id,version,kind,signal_id,box,sender_device` | `verify and deduplicate` | `6` |
| `disconnect` | `both` | `transport reason` | `expire presence lease` | `3` |
