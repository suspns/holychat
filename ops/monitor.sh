#!/usr/bin/env bash
set -eu
systemctl is-active --quiet holychat.service holychat-clean.timer
curl -fsS --max-time 5 --noproxy '*' --cacert /etc/holychat/lab.pem https://127.0.0.1:5056/healthz | grep -q '"ok"'
test "$(systemctl show holychat-clean.service --property=Result --value)" = success
echo "Service and cleanup checks passed"
df -h /var/lib/holychat
