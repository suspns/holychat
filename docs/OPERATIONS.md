# Private VPS rehearsal · Phase 9

**Goal** — Run one private test instance through a loopback TLS proxy. **Files** — ops/wsgi.py, lab.env, nginx.conf, systemd units, monitor.sh and turn.py. **How to test** — Use a new Linux host or disposable VM and the commands below. Keep the firewall closed to public app traffic. No installation or deployment has been performed on your server.

## 1. Prepare a dedicated Linux host

[PAID] VPS hosting and traffic can cost money. A local Linux VM or Termux-only HTTP pilot avoids the bill. These commands assume Debian with Python 3.11+, sudo, Nginx and systemd, a clean /opt/holychat path and the ZIP extracted in your home. Keep the ZIP free of secrets. Use only a fresh, single-owner lab machine. Other users on the same system can reach loopback.

```bash
sudo apt-get update
sudo apt-get install python3-venv nginx openssl curl
sudo useradd --system --home-dir /var/lib/holychat --shell /usr/sbin/nologin holychat
sudo install -d -m 700 -o holychat -g holychat /var/lib/holychat
sudo install -d -m 755 /etc/holychat
sudo cp -R "$HOME/HolyChat" /opt/holychat
cd /opt/holychat
sudo chown -R root:root .
sudo chmod -R a+rX .
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements-ops.txt
sudo install -m 600 -o holychat ops/lab.env /etc/holychat/lab.env
sudo -u holychat bash -c 'set -a; source /etc/holychat/lab.env; .venv/bin/python -m holychat init && .venv/bin/python -m alembic upgrade head'
```

The default is SQLite. For local PostgreSQL and Redis, provision a dedicated database, role and Redis ACL first. Put HC_DATABASE_URL with driver postgresql+psycopg and host 127.0.0.1, plus HC_REDIS_URL on a private loopback endpoint, in lab.env **before** migration. Use URL-encoded secrets. No service should listen publicly. Redis supports limiting. Live connections and call arbitration use a single worker. Never enable Gunicorn preload.

## 2. Rehearse HTTPS and cleanup

Generate a temporary lab certificate. This example assumes the host's Nginx has no other public listeners. Inspect its default site before starting it. Restrict SSH to your own access.

```bash
sudo openssl req -x509 -newkey rsa:3072 -nodes -days 7 -subj '/CN=127.0.0.1' \
  -addext 'subjectAltName=IP:127.0.0.1' -keyout /etc/holychat/lab.key -out /etc/holychat/lab.pem
sudo chmod 600 /etc/holychat/lab.key
sudo install -m 644 ops/nginx.conf /etc/nginx/conf.d/holychat.conf
sudo nginx -t
sudo install -m 644 ops/holychat*.service ops/holychat-clean.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now holychat.service holychat-clean.timer
sudo systemctl reload-or-restart nginx
sudo bash ops/monitor.sh
sudo systemctl list-timers holychat-clean.timer
```

The timer removes expired data and permanently executes pending account deletions every five minutes. Monitor service health, timer success, disk usage, backup age and certificate expiry. Alert on repeated failures, resource pressure, quota exhaustion or stale cleanup. The health endpoint checks process availability only. Confirm authorization, queue and storage functionality with the synthetic tests in isolation.

## 3. Check the tunnel from Termux

Stop your local server first. Supply your real SSH host at the prompt and verify the SSH host key. Only the public certificate is copied. Use the certificate explicitly with curl. Do not bypass browser warnings, disable certificate validation or install an untrusted root. For browser testing use the default local pilot or a lab certificate trusted by a dedicated test profile.

```bash
pkg install openssh curl
read -r -p 'Your SSH user and host: ' SSH_TARGET
scp "$SSH_TARGET:/etc/holychat/lab.pem" "$HOME/hc-lab.pem"
ssh -fN -o ExitOnForwardFailure=yes -L 127.0.0.1:5056:127.0.0.1:5056 "$SSH_TARGET"
curl --cacert "$HOME/hc-lab.pem" https://127.0.0.1:5056/healthz
```

The development mailbox stays on the server. For a test browser using the trusted proxy, run the next command on the VPS.

```bash
cd /opt/holychat
sudo -u holychat bash -c 'set -a; source /etc/holychat/lab.env; .venv/bin/python -m holychat codes'
```

**Certificate pinning** — A PWA cannot independently pin its delivery server. For a reviewed native release, first use normal platform TLS validation. If pinning is justified, scope it to controlled hosts, include backup public keys, rehearse rotation and expiration, and cover both HTTP and WebSockets. Never embed a private key. See [Android network security configuration](https://developer.android.com/privacy-and-security/security-config).

## 4. Optional coturn lab

[PAID] A public address and relay traffic cost money. First test same-host or same-network calls free. Use a separate disposable host with coturn and an actual public IPv4 address assigned to its interface. Put the test hostname and IP into the generator. Keep both outputs private. This generator deliberately supports only the IPv4 lab case.

```bash
umask 077
read -r -p 'TURN hostname: ' TURN_HOST
read -r -p 'TURN IPv4: ' TURN_IP
python ops/turn.py "$TURN_HOST" "$TURN_IP"
sudo install -o turnserver -g turnserver -m 600 instance/turn/turnserver.conf /etc/turnserver.conf
sudo systemctl enable --now coturn
sudo systemctl restart coturn
```

Review the generated file before installing it on a fresh Debian coturn host. Verify the service user on other distributions. Limit TCP/UDP 3478 and UDP 49160–49200 to test networks. Enforce egress blocks on private, link-local, metadata and internal networks at the firewall. Use a private transfer for turn.env to the application host. Append its two settings to the protected lab.env and restart holychat. In Termux with the same private settings file, run `set -a`, `source instance/turn/turn.env`, then `set +a` before starting the app. Enable Relay-only calls on both devices and verify a selected relay candidate pair in WebRTC diagnostics. Avoid storing raw SDP. The lab has no TURN TLS or port 443 fallback. Renew the secret if exposed.

**Security notes** — Development controls require a single trusted machine and SSH tunnel. Keep instance keys separate from encrypted snapshots. **What can go wrong** — A public reverse proxy can defeat a loopback boundary. A second worker splits the in-memory hub. A stale certificate, skewed clock, buffered WebSocket or restrictive network can interrupt service.
