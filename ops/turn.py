"""Generate a private coturn configuration for a single public IPv4 test host."""

import ipaddress
import os
import pathlib
import re
import secrets
import sys

if len(sys.argv) != 3:
    raise SystemExit("Usage: python ops/turn.py TURN_HOST PUBLIC_IPV4")
host = sys.argv[1]
ip = ipaddress.IPv4Address(sys.argv[2])
if not ip.is_global or not re.fullmatch("[a-zA-Z0-9.-]+", host):
    raise SystemExit("Use a public IPv4 address and hostname")
os.umask(0o077)
key = secrets.token_hex(32)
directory = pathlib.Path("instance/turn")
directory.mkdir(parents=True, exist_ok=False)
ranges = [
    "0.0.0.0-0.255.255.255",
    "10.0.0.0-10.255.255.255",
    "100.64.0.0-100.127.255.255",
    "127.0.0.0-127.255.255.255",
    "169.254.0.0-169.254.255.255",
    "172.16.0.0-172.31.255.255",
    "192.168.0.0-192.168.255.255",
    "224.0.0.0-255.255.255.255",
    "::-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff",
    str(ip),
]
(directory / "turnserver.conf").write_text(
    f"""listening-port=3478
listening-ip={ip}
relay-ip={ip}
realm={host}
fingerprint
use-auth-secret
static-auth-secret={key}
min-port=49160
max-port=49200
user-quota=4
total-quota=24
max-bps=300000
no-multicast-peers
no-cli
no-tls
no-dtls
no-software-attribute
"""
    + "".join("denied-peer-ip=" + r + "\n" for r in ranges)
)
(directory / "turn.env").write_text(f"HC_TURN_HOST={host}\nHC_TURN_SECRET={key}\n")
print("Created private lab configuration in instance/turn")
